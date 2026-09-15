"""Pluggable event interface for the AegisZero Slackbot.

The Slackbot is responsible only for the Slack interaction layer: rendering
messages, transitioning approval buttons to a resolved state, and recording who
took each action. Any downstream side effect that should occur after a decision
-- triggering a build or deployment, persisting state, or notifying another
service -- is delegated to this module. This keeps the bot decoupled from the
systems it drives and makes those integrations independently testable.

Handlers may be registered in two ways:

    from hooks import hooks, EventHook

    # 1. Decorate an async function to handle a specific event type.
    @hooks.on("pr.approved")
    async def kickoff_build(event):
        ...

    # 2. Register a class implementing EventHook to receive every event.
    hooks.register(MyHook())

For each meaningful action, the bot calls ``await hooks.emit(event_type,
payload)``. Registered handlers are awaited concurrently, and any handler that
raises is logged and isolated so that a failing integration cannot break the
Slack interaction.

Event types emitted by the bot:

    pr.approved         A pull request review was approved by a reviewer.
    pr.denied           A pull request review was denied by a reviewer.
    deploy.approved     A pre-deployment patch rollout was approved.
    deploy.denied       A pre-deployment patch rollout was denied.
    deploy.scheduled    Reserved for the (currently inert) Schedule action.
    patch.remediated    A remediation notification was sent to customers.
"""

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Awaitable, Callable, Dict, List, Protocol, runtime_checkable

logger = logging.getLogger("aegiszero.hooks")

# ---------------------------------------------------------------------------
# Event object
# ---------------------------------------------------------------------------


@dataclass
class Event:
    """An action taken within the bot that downstream integrations may react to."""

    type: str
    payload: Dict[str, Any] = field(default_factory=dict)
    actor_id: str | None = None          # Slack user ID that triggered the event, if any.
    actor_name: str | None = None        # Display name of the actor, if resolved.
    created_at: datetime = field(default_factory=datetime.utcnow)

    def __getitem__(self, key: str) -> Any:
        return self.payload[key]

    def get(self, key: str, default: Any = None) -> Any:
        return self.payload.get(key, default)


# A handler may be either a plain async callable or an EventHook instance.
AsyncHandler = Callable[[Event], Awaitable[None]]


@runtime_checkable
class EventHook(Protocol):
    """Interface for class-based handlers that receive every emitted event."""

    async def handle(self, event: Event) -> None:  # pragma: no cover - interface
        ...


# ---------------------------------------------------------------------------
# Registry / dispatcher
# ---------------------------------------------------------------------------


class HookRegistry:
    """Stores registered handlers and dispatches events to them."""

    def __init__(self) -> None:
        # Maps an event type to its handlers. The "*" key is a wildcard bucket
        # whose handlers receive every event regardless of type.
        self._by_type: Dict[str, List[AsyncHandler]] = {}
        self._hooks: List[EventHook] = []

    # -- registration -------------------------------------------------------

    def on(self, event_type: str) -> Callable[[AsyncHandler], AsyncHandler]:
        """Return a decorator that registers an async handler for an event type.

        Pass ``event_type="*"`` to receive every event.
        """

        def decorator(fn: AsyncHandler) -> AsyncHandler:
            self._by_type.setdefault(event_type, []).append(fn)
            logger.info(f"🔌 Registered handler '{getattr(fn, '__name__', fn)}' for '{event_type}'")
            return fn

        return decorator

    def register(self, hook: EventHook) -> EventHook:
        """Register a class-based hook that receives every event."""
        if not isinstance(hook, EventHook):
            raise TypeError("hook must implement EventHook (async def handle(self, event))")
        self._hooks.append(hook)
        logger.info(f"🔌 Registered EventHook '{type(hook).__name__}'")
        return hook

    # -- dispatch -----------------------------------------------------------

    async def emit(self, event_type: str, payload: Dict[str, Any] | None = None,
                   *, actor_id: str | None = None, actor_name: str | None = None) -> Event:
        """Construct an Event and dispatch it to all interested handlers.

        Handlers run concurrently. Individual failures are logged and
        suppressed so that a downstream error never interrupts the Slack
        interaction. Returns the constructed Event for convenience.
        """
        event = Event(
            type=event_type,
            payload=payload or {},
            actor_id=actor_id,
            actor_name=actor_name,
        )

        targets: List[AsyncHandler] = []
        targets.extend(self._by_type.get(event_type, []))
        targets.extend(self._by_type.get("*", []))
        targets.extend(hook.handle for hook in self._hooks)

        if not targets:
            logger.debug(f"No handlers registered for event '{event_type}'")
            return event

        logger.info(f"📣 Emitting '{event_type}' to {len(targets)} handler(s)")
        results = await asyncio.gather(
            *(self._safe_call(fn, event) for fn in targets),
            return_exceptions=True,
        )
        for fn, res in zip(targets, results):
            if isinstance(res, Exception):
                name = getattr(fn, "__name__", repr(fn))
                logger.error(f"❌ Hook '{name}' failed for '{event_type}': {res}")
        return event

    @staticmethod
    async def _safe_call(fn: AsyncHandler, event: Event) -> None:
        result = fn(event)
        if asyncio.iscoroutine(result):
            await result


# Module-level singleton so the bot and any plugins share a single registry.
hooks = HookRegistry()


# ---------------------------------------------------------------------------
# Default logging hook.
#
# Registered against the wildcard event type so that every emitted event is
# recorded on the terminal out of the box. Downstream integrations can add
# their own handlers without modifying the bot.
# ---------------------------------------------------------------------------


@hooks.on("*")
async def _log_every_event(event: Event) -> None:
    actor = f" by {event.actor_name}" if event.actor_name else ""
    logger.info(f"🪝 EVENT [{event.type}]{actor} :: {event.payload}")
