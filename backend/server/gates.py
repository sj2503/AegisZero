"""Async gate registry for human approval steps.

A "gate" is a point where the pipeline pauses until a human decides (PR
approval, deploy approval). The decisions happen in Slack, but the pipeline
runs on the server's asyncio loop, so we need a loop-native way to block a
coroutine and wake it from an HTTP callback on a Flask worker thread.

Each gate is an :class:`asyncio.Event` plus its resolution. The orchestrator
``await``s the event; ``POST /api/gate/<id>`` calls :meth:`resolve` (bridged
onto the loop with ``run_coroutine_threadsafe`` in app.py) to set it.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger("aegiszero.server.gates")


@dataclass
class Gate:
    gate_id: str
    event: asyncio.Event = field(default_factory=asyncio.Event)
    approved: Optional[bool] = None
    actor: Optional[str] = None


class GateRegistry:
    """Tracks the currently open human-approval gates, keyed by id."""

    def __init__(self) -> None:
        self._gates: dict[str, Gate] = {}

    def open(self, gate_id: str) -> Gate:
        gate = Gate(gate_id=gate_id)
        self._gates[gate_id] = gate
        logger.info(f"🔒 Gate opened: {gate_id}")
        return gate

    def resolve(self, gate_id: str, approved: bool, actor: Optional[str] = None) -> bool:
        """Resolve an open gate. Returns False if no such gate is waiting.

        Safe to call more than once; only the first resolution takes effect.
        """
        gate = self._gates.get(gate_id)
        if gate is None or gate.event.is_set():
            logger.warning(f"⚠️ Gate '{gate_id}' not open or already resolved")
            return False
        gate.approved = approved
        gate.actor = actor
        gate.event.set()
        logger.info(
            f"🔓 Gate '{gate_id}' {'approved' if approved else 'denied'}"
            + (f" by {actor}" if actor else "")
        )
        return True

    async def wait(self, gate: Gate) -> bool:
        """Block until the gate is resolved; returns the approval decision."""
        await gate.event.wait()
        return bool(gate.approved)

    def clear(self) -> None:
        # Unblock anything still waiting (as denied) so a reset can't deadlock.
        for gate in self._gates.values():
            if not gate.event.is_set():
                gate.approved = False
                gate.event.set()
        self._gates.clear()
