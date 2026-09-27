"""The async pipeline orchestrator.

Defines the run: which phases execute, which run in parallel, and where the
pipeline blocks on a human gate. It runs as a single coroutine on the server's
background asyncio loop (started by app.py) and drives everything through the
:class:`~events.Emitter` so the dashboard sees live progress.

Phase transitions are explicit: each runner emits ``phase.started`` when it
begins and ``phase.completed`` when it finishes, and the orchestrator never
starts the next phase until the previous one has completed (or, for the
parallel patch-gen + knowledge-graph group, until both complete). This is what
lets the UI render each phase separately and show a clean "previous done ->
next running" handoff.

Flow:

    scan
      -> [patch_gen || knowledge_graph]         (asyncio.gather barrier)
      -> gate: PR approval                        (await asyncio.Event)
      -> publish
      -> resolve
      -> gate: deploy approval                    (await asyncio.Event)
      -> deploy (semaphore-bounded fan-out)       (asyncio.gather barrier)
      -> notify (slackbot remediation)
      -> perimeter GREEN, pipeline.completed

The phase runners live in the sibling backend/ component directories and are
loaded via runners.py; the MCP and slackbot integrations are threaded through
the shared PipelineContext.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any, Optional

import runners
from clients.mcp import MCPClient
from clients.slackbot import SlackbotClient
from events import Emitter, EventBus
from gates import GateRegistry
from state import Perimeter, Phase

logger = logging.getLogger("aegiszero.server.orchestrator")

# Gate identifiers used both here and by POST /api/gate/<id>.
GATE_PR = "pr"
GATE_DEPLOY = "deploy"


@dataclass
class PipelineContext:
    """Shared state threaded through every phase runner.

    Runners receive this and use:
      * ``emitter``  — publish progress/status events to the dashboard.
      * ``mcp``      — call real PAN-OS MCP tools (resolve/deploy).
      * ``slackbot`` — trigger Slack workflows (notify; approvals via orchestrator).
      * ``summary``  — accumulating run facts (CVE, patch, publish, KG, counts).
      * ``devices``  — resolved impacted fleet (populated by resolve, used by deploy).
    """

    emitter: Emitter
    mcp: MCPClient
    slackbot: SlackbotClient
    gates: GateRegistry
    summary: dict[str, Any] = field(default_factory=dict)
    devices: list[dict] = field(default_factory=list)
    # Deploy progress bookkeeping (updated by the deploy phase's tasks).
    deploy_total: int = 0
    deploy_done: int = 0

    def deploy_progress(self) -> float:
        if self.deploy_total <= 0:
            return 0.0
        return self.deploy_done / self.deploy_total


class Orchestrator:
    """Owns the single in-flight pipeline run."""

    def __init__(self, bus: EventBus,
                 slackbot: Optional[SlackbotClient] = None,
                 mcp: Optional[MCPClient] = None) -> None:
        self.bus = bus
        self.emitter = Emitter(bus)
        self.slackbot = slackbot or SlackbotClient()
        self.mcp = mcp or MCPClient()
        self.gates = GateRegistry()
        self._task: Optional[asyncio.Task] = None

    @property
    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    # -- lifecycle (called via run_coroutine_threadsafe from Flask) ---------

    async def start(self) -> bool:
        """Kick off a run. Returns False if one is already in flight."""
        if self.is_running:
            return False
        self._task = asyncio.create_task(self._run())
        return True

    async def reset(self) -> None:
        """Cancel any running pipeline and clear state back to idle."""
        if self.is_running and self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self.gates.clear()
        self.emitter.pipeline_reset()

    def resolve_gate(self, gate_id: str, approved: bool, actor: Optional[str] = None) -> bool:
        return self.gates.resolve(gate_id, approved, actor)

    # -- the run ------------------------------------------------------------

    async def _run(self) -> None:
        ctx = PipelineContext(
            emitter=self.emitter,
            mcp=self.mcp,
            slackbot=self.slackbot,
            gates=self.gates,
        )
        try:
            self.emitter.pipeline_started()

            # 1. Scan (wait) — detects the CVE.
            await runners.run_scan(ctx)

            # 2. Patch generation and knowledge graph in parallel. The gather is
            #    the barrier: both must finish (each emits phase.completed)
            #    before we ask for PR approval.
            await asyncio.gather(
                runners.run_patch_gen(ctx),
                runners.run_knowledge_graph(ctx),
            )

            # 3. Human gate: PR approval (Slack). Block until resolved.
            if not await self._await_gate(
                gate_id=GATE_PR,
                phase=Phase.PATCH_GEN,
                trigger=self.slackbot.request_pr_approval,
                payload=self._pr_payload(ctx),
                waiting_detail="Awaiting PR approval in Slack...",
            ):
                return  # denied — pipeline halted (event already emitted)

            # 4. Publish (Jenkins, wait).
            await runners.run_publish(ctx)

            # 5. Resolve impacted fleet (MCP).
            await runners.run_resolve(ctx)

            # 6. Human gate: deploy approval (Slack).
            if not await self._await_gate(
                gate_id=GATE_DEPLOY,
                phase=Phase.DEPLOY,
                trigger=self.slackbot.request_deploy_approval,
                payload=self._deploy_payload(ctx),
                waiting_detail="Awaiting deploy approval in Slack...",
            ):
                return

            # 7. Deploy (parallel fan-out, barrier on all devices).
            await runners.run_deploy(ctx)

            # 8. Notify + perimeter GREEN.
            await self._notify(ctx)
            self.emitter.perimeter(Perimeter.GREEN, detail="Perimeter secured")
            self.emitter.pipeline_completed()
            logger.info("✅ Pipeline completed — perimeter secured")

        except asyncio.CancelledError:
            logger.info("🛑 Pipeline cancelled")
            raise
        except Exception as e:  # noqa: BLE001 - surface any failure to the dashboard
            logger.exception(f"❌ Pipeline failed: {e}")
            self.emitter.phase_failed(Phase.SCAN, detail=f"Pipeline error: {e}")

    # -- gates --------------------------------------------------------------

    async def _await_gate(self, *, gate_id, phase, trigger, payload,
                          waiting_detail) -> bool:
        """Open a gate, fire the Slack trigger, and block until resolved.

        Returns the approval decision. On denial, marks the phase failed and the
        run stops. The decision arrives via POST /api/gate/<gate_id> — either
        from the slackbot's button-click hook or directly (Postman) for demos.
        """
        gate = self.gates.open(gate_id)
        self.emitter.gate_waiting(phase, gate_id, detail=waiting_detail)
        await trigger(payload)  # best-effort Slack ask; decision returns via HTTP

        approved = await self.gates.wait(gate)
        self.emitter.gate_resolved(
            phase, gate_id, approved,
            detail="Approved" if approved else "Denied — pipeline halted",
        )
        if not approved:
            self.emitter.phase_failed(phase, detail="Denied by approver")
        return approved

    # -- notify -------------------------------------------------------------

    async def _notify(self, ctx: PipelineContext) -> None:
        """Fire the slackbot customer remediation notice (Phase.NOTIFY)."""
        e = self.emitter
        s = ctx.summary
        e.phase_started(Phase.NOTIFY, detail="Notifying customer...")
        info = {
            "cve": s.get("cve", "CVE-UNKNOWN"),
            "title": s.get("title", "a security vulnerability"),
            "severity": s.get("severity", "critical"),
            "cvss": s.get("cvss", ""),
            "kev": s.get("kev", False),
        }
        sent = await self.slackbot.send_remediation(info)
        detail = "Customer notified — perimeter secured" if sent else \
            "Remediation notice logged (Slack disabled / mock mode)"
        e.phase_completed(Phase.NOTIFY, detail=detail, notified=sent)

    # -- dummy per-phase Slack payloads -------------------------------------

    @staticmethod
    def _pr_payload(ctx: PipelineContext) -> dict[str, Any]:
        s = ctx.summary
        return {
            "id": GATE_PR,
            "title": "AegisZero patch for " + s.get("cve", ""),
            "vulnerability": s.get("title", ""),
            "cve": s.get("cve", ""),
            "severity": s.get("severity", ""),
            "commit_id": s.get("commit_id", ""),
            "commit_url": s.get("commit_url", ""),
        }

    @staticmethod
    def _deploy_payload(ctx: PipelineContext) -> dict[str, Any]:
        s = ctx.summary
        return {
            "id": GATE_DEPLOY,
            "title": s.get("title", ""),
            "cve": s.get("cve", ""),
            "patch_type": s.get("patch_type", "Hot"),
            "patch_version": s.get("patch_version", ""),
            "impacted_devices": [d["serial"] for d in ctx.devices],
            "device_count": len(ctx.devices),
        }
