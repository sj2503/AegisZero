"""AegisZero Central Dashboard API.

A Flask (WSGI) HTTP layer over an asyncio orchestrator. Flask serves the REST +
SSE endpoints on worker threads; the pipeline runs on a dedicated asyncio loop
in a background thread (the same pattern as ``backend/slackbot``). The two are
bridged with ``asyncio.run_coroutine_threadsafe`` so HTTP handlers can drive the
loop, and the :class:`~events.EventBus` (thread-safe queues) carries live
progress the other way, out to connected dashboards over SSE.

Run:
    pip install -r requirements.txt
    python app.py

Demo order: start this server, open the UI (which connects to /api/events),
confirm the SSE connection, then POST /api/pipeline/start.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
from typing import Optional

from dotenv import load_dotenv
from flask import Flask, Response, jsonify, request, send_from_directory
from flask_cors import CORS

from events import EventBus, _CLOSE
from orchestrator import Orchestrator

load_dotenv()


def _log_handlers() -> list[logging.Handler]:
    """Console handler, plus an optional file handler when LOG_FILE is set.

    Ensures the server's own logging is always on (independent of any UI), so
    every phase transition, gate, integration call, and error is captured for
    debugging whether or not a dashboard is connected. Set LOG_FILE to also
    persist logs to disk; set LOG_LEVEL=DEBUG to include per-item progress.
    """
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    log_file = os.environ.get("LOG_FILE")
    if log_file:
        handlers.append(logging.FileHandler(log_file))
    return handlers


logging.basicConfig(
    level=getattr(logging, os.environ.get("LOG_LEVEL", "INFO").upper(), logging.INFO),
    format="%(asctime)s - [AEGISZERO-API] - %(levelname)s - %(name)s - %(message)s",
    datefmt="%d-%m-%Y %H:%M:%S",
    handlers=_log_handlers(),
)
logger = logging.getLogger("aegiszero.server")

# Heartbeat interval (seconds) for idle SSE connections, to keep proxies from
# closing the stream and to let the client notice a dead server promptly.
SSE_HEARTBEAT_SECONDS = 15

# ---------------------------------------------------------------------------
# Background asyncio loop (the orchestrator lives here)
# ---------------------------------------------------------------------------

# Populated in _start_background_loop(). Flask handlers schedule coroutines onto
# this loop from their worker threads.
LOOP: Optional[asyncio.AbstractEventLoop] = None

bus = EventBus()
orchestrator = Orchestrator(bus)


def _start_background_loop() -> None:
    """Run a dedicated asyncio event loop forever on a daemon thread.

    Also connects the in-process slackbot (Socket Mode) on this same loop and
    binds its decision hooks to the orchestrator's gates, so approving/denying
    in Slack resumes the paused pipeline directly.
    """
    global LOOP
    loop = asyncio.new_event_loop()
    LOOP = loop
    asyncio.set_event_loop(loop)
    logger.info("🌀 Orchestrator event loop started")

    async def _bootstrap() -> None:
        # Connect Slack (no-op if ENABLE_SLACK != 1) and wire button clicks to
        # the orchestrator gates.
        await orchestrator.slackbot.connect()
        orchestrator.slackbot.bind_gates(orchestrator.resolve_gate)

    loop.create_task(_bootstrap())
    loop.run_forever()


def _run_on_loop(coro):
    """Schedule ``coro`` on the orchestrator loop and block for its result.

    Flask handlers run on WSGI worker threads; all orchestrator/asyncio work
    must happen on the background loop, so we bridge with run_coroutine_threadsafe.
    """
    if LOOP is None:
        raise RuntimeError("Orchestrator loop not running yet")
    future = asyncio.run_coroutine_threadsafe(coro, LOOP)
    return future.result(timeout=30)


# ---------------------------------------------------------------------------
# Flask app
# ---------------------------------------------------------------------------

app = Flask("aegiszero-server")

# Directory holding the bundled knowledge-graph artifacts (graph.html etc.),
# served read-only so the dashboard can open the impact graph in a new tab.
KG_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "knowledge-graph", "out",
)

# Allow the dashboard origin to hit the API + SSE stream from the browser.
_ui_origin = os.environ.get("UI_ORIGIN", "*")
CORS(app, resources={
    r"/api/*": {"origins": _ui_origin},
    r"/artifacts/*": {"origins": _ui_origin},
})


@app.get("/api/health")
def health():
    snap = bus.snapshot()
    return jsonify(
        status="ok",
        pipeline=snap["status"],
        perimeter=snap["perimeter"],
        running=orchestrator.is_running,
    )


# ---------------------------------------------------------------------------
# Knowledge-graph artifacts (served read-only; opened by the UI in a new tab)
# ---------------------------------------------------------------------------


@app.get("/artifacts/knowledge-graph.html")
def kg_html():
    """The standalone impact-graph HTML the dashboard opens in a new tab."""
    return send_from_directory(KG_DIR, "graph.html")


@app.get("/artifacts/knowledge-graph/<path:fname>")
def kg_asset(fname: str):
    """Any sibling artifact (graph.json, GRAPH_REPORT.md, ...) by name."""
    return send_from_directory(KG_DIR, fname)


@app.get("/api/state")
def state():
    """Current pipeline snapshot — convenience for UI mount (not for replay)."""
    return jsonify(bus.snapshot())


@app.get("/api/events")
def events():
    """Server-Sent Events stream. One long-lived response per dashboard."""

    def stream():
        q = bus.subscribe()
        try:
            # Prime the stream so the client's EventSource fires 'open' promptly
            # and gets the current snapshot without a separate /api/state call.
            snapshot = {"type": "snapshot", "state": bus.snapshot()}
            yield f"data: {json.dumps(snapshot)}\n\n"

            while True:
                try:
                    item = q.get(timeout=SSE_HEARTBEAT_SECONDS)
                except Exception:
                    # Timed out waiting — send an SSE comment as a heartbeat.
                    yield ": keep-alive\n\n"
                    continue
                if item is _CLOSE:
                    break
                yield f"data: {json.dumps(item)}\n\n"
        finally:
            bus.unsubscribe(q)

    headers = {
        "Content-Type": "text/event-stream",
        "Cache-Control": "no-cache",
        "Connection": "keep-alive",
        # Disable proxy buffering (nginx) so events flush immediately.
        "X-Accel-Buffering": "no",
    }
    return Response(stream(), headers=headers)


@app.post("/api/pipeline/start")
def start_pipeline():
    started = _run_on_loop(orchestrator.start())
    if not started:
        return jsonify(ok=False, error="pipeline already running"), 409
    return jsonify(ok=True, status="started")


@app.post("/api/pipeline/reset")
def reset_pipeline():
    _run_on_loop(orchestrator.reset())
    return jsonify(ok=True, status="reset")


@app.post("/api/gate/<gate_id>")
def resolve_gate(gate_id: str):
    """Resolve a waiting human-approval gate.

    Body: {"approved": true|false, "actor": "optional name"}. Callable from the
    slackbot hook once a decision is made, or directly via Postman for the demo.
    """
    body = request.get_json(force=True, silent=True) or {}
    approved = bool(body.get("approved", False))
    actor = body.get("actor")

    # Must run ON the orchestrator loop, like start/reset above. resolve_gate
    # ends in asyncio.Event.set(), which is not thread-safe: called from this
    # WSGI worker thread it schedules the waiter with call_soon without waking
    # an idle loop, so the gate flips, this returns 200, and the pipeline never
    # resumes. Only visible with ENABLE_SLACK=0 (the Slack hook path already
    # runs on the loop), which is exactly the dashboard-driven demo path.
    async def _resolve() -> bool:
        return orchestrator.resolve_gate(gate_id, approved, actor)

    ok = _run_on_loop(_resolve())
    if not ok:
        return jsonify(ok=False, error=f"no open gate '{gate_id}'"), 404
    return jsonify(ok=True, gate=gate_id, approved=approved)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> None:
    # Start the orchestrator loop before Flask so the loop is ready to accept
    # scheduled coroutines as soon as the first request lands.
    threading.Thread(target=_start_background_loop, daemon=True, name="orchestrator-loop").start()

    host = os.environ.get("SERVER_HOST", "0.0.0.0")
    port = int(os.environ.get("SERVER_PORT", "5002"))
    logger.info(f"🚀 AegisZero Central Dashboard API on http://{host}:{port}")
    logger.info("   SSE stream:   GET  /api/events")
    logger.info("   Start run:    POST /api/pipeline/start")
    logger.info("   No UI? Watch the stream:  curl -N http://localhost:%s/api/events", port)
    logger.info("   Approve gates:  POST /api/gate/pr  and  POST /api/gate/deploy  {\"approved\": true}")
    # threaded=True so SSE long-poll responses don't block other requests.
    # use_reloader=False so the background loop thread isn't duplicated.
    app.run(host=host, port=port, threaded=True, use_reloader=False)


if __name__ == "__main__":
    main()
