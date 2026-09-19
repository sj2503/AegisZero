"""In-memory event bus bridging the async orchestrator to SSE clients.

The orchestrator runs on a background asyncio loop; Flask serves SSE responses
on WSGI worker threads. The bus is the thread-safe seam between them:

  * The orchestrator calls :meth:`publish` (from the async loop) to record a
    state change and fan it out.
  * Each connected dashboard holds a plain ``queue.Queue`` registered via
    :meth:`subscribe`; the SSE generator blocks on ``queue.get()`` on its worker
    thread. ``queue.Queue`` is thread-safe, so no extra locking is needed to
    hand events across the loop/thread boundary.

The bus also owns the single :class:`PipelineState` so ``publish`` can apply the
event to the snapshot before broadcasting — keeping ``GET /api/state`` and the
SSE stream consistent.
"""

from __future__ import annotations

import logging
import queue
import threading
from typing import Any, Optional

from state import (
    Event,
    EventType,
    Perimeter,
    Phase,
    PhaseState,
    PhaseStatus,
    PipelineState,
    PipelineStatus,
    _now_iso,
)

logger = logging.getLogger("aegiszero.server.events")

# Sentinel pushed to a subscriber queue to tell its SSE generator to close.
_CLOSE = object()


class EventBus:
    """Holds pipeline state and broadcasts events to all connected dashboards."""

    def __init__(self) -> None:
        self.state = PipelineState()
        self._subscribers: set[queue.Queue] = set()
        # Guards the subscriber set and the state snapshot. publish() may be
        # called from the async loop while subscribe()/unsubscribe() run on
        # Flask worker threads, so mutations are serialized here.
        self._lock = threading.Lock()

    # -- subscription (called from Flask worker threads) --------------------

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue()
        with self._lock:
            self._subscribers.add(q)
        logger.info(f"📡 SSE client subscribed ({len(self._subscribers)} total)")
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            self._subscribers.discard(q)
        logger.info(f"📴 SSE client left ({len(self._subscribers)} remaining)")

    def close_all(self) -> None:
        """Signal every SSE generator to terminate (used on reset/shutdown)."""
        with self._lock:
            subs = list(self._subscribers)
        for q in subs:
            q.put(_CLOSE)

    # -- publishing (called from the async orchestrator loop) ---------------

    def publish(self, event: Event) -> Event:
        """Apply ``event`` to the state snapshot, then fan it out to all clients."""
        with self._lock:
            self._apply(event)
            # Stamp the event with the authoritative post-apply status/perimeter
            # so every client sees a consistent headline state on every event.
            event.perimeter = self.state.perimeter
            event.pipeline_status = self.state.status
            subs = list(self._subscribers)

        # Log every event here — this is the single point every state change
        # flows through, so the server stays fully debuggable from the console /
        # log file regardless of whether any UI (SSE client) is connected.
        self._log(event, subscriber_count=len(subs))

        payload = event.to_dict()
        for q in subs:
            q.put(payload)
        return event

    @staticmethod
    def _log(event: Event, subscriber_count: int) -> None:
        phase = f"[{event.phase.value}] " if event.phase else ""
        pct = "" if event.progress is None else f" ({event.progress * 100:.0f}%)"
        detail = f" — {event.detail}" if event.detail else ""
        sinks = "" if subscriber_count else " (no UI connected)"
        msg = f"📊 {event.type.value} {phase}{event.perimeter.value}{pct}{detail}{sinks}"

        # Failures are errors; per-item progress is noisy so it's DEBUG; the
        # meaningful milestones (start/complete/gate/perimeter/pipeline) are INFO.
        if event.type in (EventType.PHASE_FAILED,):
            logger.error(msg)
        elif event.type == EventType.PHASE_UPDATE:
            logger.debug(msg)
        else:
            logger.info(msg)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return self.state.to_dict()

    # -- internal: fold an event into the state snapshot --------------------

    def _apply(self, event: Event) -> None:
        s = self.state
        s.updated_at = _now_iso()

        if event.type == EventType.PIPELINE_STARTED:
            s.status = PipelineStatus.RUNNING
            s.started_at = event.ts
        elif event.type == EventType.PIPELINE_COMPLETED:
            s.status = PipelineStatus.COMPLETED
        elif event.type == EventType.PIPELINE_RESET:
            s.reset()
            return

        # Perimeter changes may accompany any event; apply if provided as data.
        new_perimeter = event.data.get("perimeter")
        if new_perimeter:
            s.perimeter = Perimeter(new_perimeter)
        if event.type == EventType.PERIMETER_CHANGED and event.data.get("value"):
            s.perimeter = Perimeter(event.data["value"])

        # Per-phase folding.
        if event.phase is not None:
            ps: PhaseState = s.phases[event.phase]
            if event.status is not None:
                ps.status = event.status
            if event.progress is not None or event.type == EventType.PHASE_STARTED:
                ps.progress = event.progress
            if event.detail:
                ps.detail = event.detail
            if event.data:
                # Merge phase payload (CVE info, device list, etc.).
                ps.data.update({k: v for k, v in event.data.items()
                                if k not in ("perimeter", "value")})

        # A failed phase fails the pipeline.
        if event.type == EventType.PHASE_FAILED:
            s.status = PipelineStatus.FAILED

        # Merge any run-level summary the event carries.
        summary = event.data.get("summary")
        if isinstance(summary, dict):
            s.summary.update(summary)


class Emitter:
    """Convenience helper the phases use to publish well-formed events.

    Wraps an :class:`EventBus` so phase code reads declaratively
    (``emitter.phase_update(Phase.DEPLOY, progress=0.4, detail=...)``) instead
    of constructing :class:`Event` objects by hand.
    """

    def __init__(self, bus: EventBus) -> None:
        self.bus = bus

    def _emit(self, **kwargs: Any) -> Event:
        return self.bus.publish(Event(**kwargs))

    def pipeline_started(self) -> Event:
        return self._emit(
            type=EventType.PIPELINE_STARTED,
            detail="Remediation pipeline started",
            data={"perimeter": Perimeter.RED.value},
        )

    def pipeline_completed(self, detail: str = "Perimeter secured") -> Event:
        return self._emit(type=EventType.PIPELINE_COMPLETED, detail=detail)

    def pipeline_reset(self) -> Event:
        return self._emit(type=EventType.PIPELINE_RESET, detail="Pipeline reset")

    def perimeter(self, value: Perimeter, detail: str = "") -> Event:
        return self._emit(
            type=EventType.PERIMETER_CHANGED,
            detail=detail,
            data={"value": value.value},
        )

    def phase_started(self, phase: Phase, detail: str = "",
                      progress: Optional[float] = None, **data: Any) -> Event:
        return self._emit(
            type=EventType.PHASE_STARTED,
            phase=phase,
            status=PhaseStatus.RUNNING,
            progress=progress,
            detail=detail,
            data=data,
        )

    def phase_update(self, phase: Phase, detail: str = "",
                     progress: Optional[float] = None, **data: Any) -> Event:
        return self._emit(
            type=EventType.PHASE_UPDATE,
            phase=phase,
            status=PhaseStatus.RUNNING,
            progress=progress,
            detail=detail,
            data=data,
        )

    def phase_completed(self, phase: Phase, detail: str = "", **data: Any) -> Event:
        return self._emit(
            type=EventType.PHASE_COMPLETED,
            phase=phase,
            status=PhaseStatus.COMPLETED,
            progress=1.0,
            detail=detail,
            data=data,
        )

    def phase_failed(self, phase: Phase, detail: str = "", **data: Any) -> Event:
        return self._emit(
            type=EventType.PHASE_FAILED,
            phase=phase,
            status=PhaseStatus.FAILED,
            detail=detail,
            data=data,
        )

    def gate_waiting(self, phase: Phase, gate_id: str, detail: str = "") -> Event:
        return self._emit(
            type=EventType.GATE_WAITING,
            phase=phase,
            status=PhaseStatus.WAITING,
            detail=detail,
            data={"gate_id": gate_id},
        )

    def gate_resolved(self, phase: Phase, gate_id: str, approved: bool,
                      detail: str = "") -> Event:
        return self._emit(
            type=EventType.GATE_RESOLVED,
            phase=phase,
            status=PhaseStatus.RUNNING if approved else PhaseStatus.FAILED,
            detail=detail,
            data={"gate_id": gate_id, "approved": approved},
        )
