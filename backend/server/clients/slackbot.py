"""In-process integration with the AegisZero slackbot.

The slackbot (``backend/slackbot``) is a real, working Slack **Socket Mode** bot
— it does not listen on a port. It receives button clicks over an outbound
WebSocket to Slack and exposes three async send functions:

  * ``send_pr_approval(pr)``          — ask reviewers to approve the patch PR.
  * ``send_deploy_approval(dep)``     — ask approvers to authorize the rollout.
  * ``send_remediation_notice(info)`` — post the customer "perimeter secured" note.

We integrate it the same way ``backend/slackbot/test_flows.py`` does: run the
Socket Mode handler on the server's own asyncio loop and call those send
functions directly with real pipeline data. This means:

  * Flow A (server -> Slack): we call the slackbot's send functions in-process.
    No HTTP hop, no second web server.
  * Flow B (Slack -> server): when a reviewer clicks Approve/Deny, the slackbot
    emits ``pr.approved`` / ``deploy.approved`` (etc.) through its ``hooks.py``.
    We register handlers for those events that resolve the orchestrator's gate
    directly (see :meth:`SlackbotClient.bind_gates`).

Enablement:
  * Set ``ENABLE_SLACK=1`` (and valid ``SLACK_BOT_TOKEN`` / ``SLACK_APP_TOKEN``
    in the environment) to connect the real bot.
  * If disabled or the slackbot package can't be imported, this degrades to a
    logging no-op so the server still runs a fully mocked demo. Gates are then
    resolved via ``POST /api/gate/<id>``.

Where the real "send" code lives: entirely in ``backend/slackbot``. This module
only wires it in and forwards the per-phase params the orchestrator builds.
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
from typing import Any, Callable, Optional

logger = logging.getLogger("aegiszero.server.slackbot")

# Path to the slackbot package so we can import its send functions + hooks.
_SLACKBOT_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "slackbot",
)


def _slack_enabled() -> bool:
    return os.environ.get("ENABLE_SLACK", "0") == "1"


class SlackbotClient:
    """Drives the slackbot in-process; falls back to a logging no-op when off."""

    def __init__(self) -> None:
        self._enabled = _slack_enabled()
        self._connected = False
        self._handler = None  # AsyncSocketModeHandler when connected
        # slackbot module handles (populated on connect).
        self._slack_bot = None
        self._hooks = None

    # -- connection lifecycle (runs on the server's asyncio loop) -----------

    async def connect(self) -> None:
        """Import the slackbot, register gate hooks, and start Socket Mode.

        Best-effort: any failure (missing tokens, import error, no network)
        disables the integration and logs, leaving the mocked flow intact.
        """
        if not self._enabled:
            logger.info("💤 Slack integration disabled (ENABLE_SLACK != 1); using mock flow")
            return
        try:
            if _SLACKBOT_DIR not in sys.path:
                sys.path.insert(0, _SLACKBOT_DIR)
            import slack_bot  # type: ignore
            import hooks as slackbot_hooks  # type: ignore
            from slack_bolt.adapter.socket_mode.async_handler import (  # type: ignore
                AsyncSocketModeHandler,
            )

            self._slack_bot = slack_bot
            self._hooks = slackbot_hooks

            # The slackbot schedules Slack API coroutines onto BOT_LOOP; point it
            # at the loop we're currently running on (the server's async loop).
            slack_bot.BOT_LOOP = asyncio.get_running_loop()

            self._handler = AsyncSocketModeHandler(
                slack_bot.app, os.environ["SLACK_APP_TOKEN"]
            )
            # Start the WebSocket connection in the background.
            asyncio.create_task(self._handler.start_async())
            await asyncio.sleep(1)  # let the socket establish before first send
            self._connected = True
            logger.info("🔌 Slack Socket Mode connected (in-process)")
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"⚠️ Could not connect slackbot ({e}); falling back to mock flow. "
                f"Set ENABLE_SLACK=1 with valid SLACK_BOT_TOKEN/SLACK_APP_TOKEN to enable."
            )
            self._enabled = False
            self._connected = False

    def bind_gates(self, resolve: Callable[[str, bool, Optional[str]], bool]) -> None:
        """Register slackbot hooks that resolve orchestrator gates on button click.

        ``resolve`` is ``orchestrator.resolve_gate(gate_id, approved, actor)``.
        Maps the slackbot's decision events to the two gates the server opens.
        """
        if not self._enabled or self._hooks is None:
            return

        hooks = self._hooks

        @hooks.hooks.on("pr.approved")
        async def _pr_ok(event):  # noqa: ANN001
            resolve("pr", True, event.actor_name or event.actor_id)

        @hooks.hooks.on("pr.denied")
        async def _pr_no(event):  # noqa: ANN001
            resolve("pr", False, event.actor_name or event.actor_id)

        @hooks.hooks.on("deploy.approved")
        async def _dep_ok(event):  # noqa: ANN001
            resolve("deploy", True, event.actor_name or event.actor_id)

        @hooks.hooks.on("deploy.denied")
        async def _dep_no(event):  # noqa: ANN001
            resolve("deploy", False, event.actor_name or event.actor_id)

        logger.info("🪝 Bound slackbot decision hooks to orchestrator gates")

    # -- send functions (Flow A) --------------------------------------------

    async def request_pr_approval(self, pr: dict[str, Any]) -> bool:
        return await self._send("send_pr_approval", pr, what="PR approval")

    async def request_deploy_approval(self, dep: dict[str, Any]) -> bool:
        return await self._send("send_deploy_approval", dep, what="deploy approval")

    async def send_remediation(self, info: dict[str, Any]) -> bool:
        return await self._send("send_remediation_notice", info, what="remediation notice")

    async def _send(self, fn_name: str, payload: dict[str, Any], *, what: str) -> bool:
        if not self._connected or self._slack_bot is None:
            logger.info(f"🧪 (mock) would send Slack {what}: {payload}")
            return False
        try:
            fn = getattr(self._slack_bot, fn_name)
            await fn(payload)
            logger.info(f"📨 Sent Slack {what}")
            return True
        except Exception as e:  # noqa: BLE001 - never break the pipeline
            logger.warning(f"⚠️ Slack {what} failed ({e}); continuing")
            return False
