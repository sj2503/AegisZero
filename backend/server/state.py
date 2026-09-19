"""Shared state contract for the AegisZero central dashboard.

This module defines the vocabulary shared between the server and the UI (and,
eventually, the other backend services): the ordered pipeline *phases*, the
*status* a phase can be in, the *perimeter* state that drives the dashboard's
RED -> GREEN transition, and the JSON shape of the events streamed over SSE.

Keep the ``to_dict`` shapes stable: the UI codes directly against them. If
``backend/shared`` later grows a real module, these enums should move there
unchanged.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any, Optional


# ---------------------------------------------------------------------------
# Enums — the shared vocabulary
# ---------------------------------------------------------------------------


class Phase(str, enum.Enum):
    """Ordered stages of the remediation pipeline.

    ``str`` mixin so the values serialize directly to their string form in JSON
    (e.g. ``Phase.SCAN`` -> ``"scan"``).
    """

    SCAN = "scan"
    PATCH_GEN = "patch_gen"
    KNOWLEDGE_GRAPH = "knowledge_graph"
    PUBLISH = "publish"
    RESOLVE = "resolve"
    DEPLOY = "deploy"
    NOTIFY = "notify"


# The canonical display order for the dashboard. patch_gen and knowledge_graph
# run in parallel but are listed in a stable order for rendering.
PHASE_ORDER: list[Phase] = [
    Phase.SCAN,
    Phase.PATCH_GEN,
    Phase.KNOWLEDGE_GRAPH,
    Phase.PUBLISH,
    Phase.RESOLVE,
    Phase.DEPLOY,
    Phase.NOTIFY,
]

# Human-readable labels for the UI (kept here so the contract stays in one file).
PHASE_LABELS: dict[Phase, str] = {
    Phase.SCAN: "Vulnerability Scan",
    Phase.PATCH_GEN: "Fix Generation",
    Phase.KNOWLEDGE_GRAPH: "Knowledge Graph",
    Phase.PUBLISH: "Jenkins Publish",
    Phase.RESOLVE: "Fleet Resolution",
    Phase.DEPLOY: "Device Deployment",
    Phase.NOTIFY: "Customer Notification",
}


class PhaseStatus(str, enum.Enum):
    PENDING = "pending"      # not started yet
    RUNNING = "running"      # actively working
    WAITING = "waiting"      # blocked on a human gate (Slack approval)
    COMPLETED = "completed"  # finished successfully
    FAILED = "failed"        # errored out


class Perimeter(str, enum.Enum):
    """The dashboard's headline state. Starts RED (exposed), ends GREEN."""

    UNKNOWN = "unknown"  # idle, no run yet
    RED = "red"          # a CVE is live / remediation in progress
    GREEN = "green"      # perimeter secured


class PipelineStatus(str, enum.Enum):
    IDLE = "idle"            # booted, nothing running
    RUNNING = "running"      # a run is in flight
    COMPLETED = "completed"  # last run finished successfully
    FAILED = "failed"        # last run errored


class EventType(str, enum.Enum):
    PIPELINE_STARTED = "pipeline.started"
    PHASE_STARTED = "phase.started"
    PHASE_UPDATE = "phase.update"
    PHASE_COMPLETED = "phase.completed"
    PHASE_FAILED = "phase.failed"
    GATE_WAITING = "gate.waiting"
    GATE_RESOLVED = "gate.resolved"
    PERIMETER_CHANGED = "perimeter.changed"
    PIPELINE_COMPLETED = "pipeline.completed"
    PIPELINE_RESET = "pipeline.reset"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Per-phase state
# ---------------------------------------------------------------------------


@dataclass
class PhaseState:
    """Tracked state for a single pipeline phase."""

    phase: Phase
    status: PhaseStatus = PhaseStatus.PENDING
    # None => indeterminate ("just wait", UI shows a spinner). 0.0-1.0 => a bar.
    progress: Optional[float] = None
    detail: str = ""
    # Free-form payload a phase can attach (e.g. CVE details, device list).
    data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "phase": self.phase.value,
            "label": PHASE_LABELS.get(self.phase, self.phase.value),
            "status": self.status.value,
            "progress": self.progress,
            "detail": self.detail,
            "data": self.data,
        }


# ---------------------------------------------------------------------------
# Whole-pipeline state
# ---------------------------------------------------------------------------


@dataclass
class PipelineState:
    """The complete, current state of the dashboard.

    A fresh snapshot is sent to a UI on ``GET /api/state``; individual mutations
    are streamed as :class:`Event` objects over SSE.
    """

    status: PipelineStatus = PipelineStatus.IDLE
    perimeter: Perimeter = Perimeter.UNKNOWN
    phases: dict[Phase, PhaseState] = field(default_factory=dict)
    # CVE / run summary populated as the pipeline discovers it.
    summary: dict[str, Any] = field(default_factory=dict)
    started_at: Optional[str] = None
    updated_at: Optional[str] = None

    def __post_init__(self) -> None:
        if not self.phases:
            self.phases = {p: PhaseState(phase=p) for p in PHASE_ORDER}

    def reset(self) -> None:
        self.status = PipelineStatus.IDLE
        self.perimeter = Perimeter.UNKNOWN
        self.phases = {p: PhaseState(phase=p) for p in PHASE_ORDER}
        self.summary = {}
        self.started_at = None
        self.updated_at = _now_iso()

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status.value,
            "perimeter": self.perimeter.value,
            "phases": [self.phases[p].to_dict() for p in PHASE_ORDER],
            "summary": self.summary,
            "started_at": self.started_at,
            "updated_at": self.updated_at,
        }


# ---------------------------------------------------------------------------
# Events (streamed over SSE)
# ---------------------------------------------------------------------------


@dataclass
class Event:
    """A single change streamed to connected dashboards.

    The wire shape (see :meth:`to_dict`) is the SSE contract. ``perimeter`` and
    ``pipeline_status`` ride along on every event so the UI never has to track
    them separately.
    """

    type: EventType
    phase: Optional[Phase] = None
    status: Optional[PhaseStatus] = None
    progress: Optional[float] = None
    detail: str = ""
    perimeter: Perimeter = Perimeter.UNKNOWN
    pipeline_status: PipelineStatus = PipelineStatus.IDLE
    data: dict[str, Any] = field(default_factory=dict)
    ts: str = field(default_factory=_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type.value,
            "phase": self.phase.value if self.phase else None,
            "status": self.status.value if self.status else None,
            "progress": self.progress,
            "detail": self.detail,
            "perimeter": self.perimeter.value,
            "pipeline_status": self.pipeline_status.value,
            "data": self.data,
            "ts": self.ts,
        }
