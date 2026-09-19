# server

Central Dashboard API / orchestration gateway.

Runs the AegisZero remediation pipeline and streams live progress to the `ui`.
Built as a **Flask (WSGI) HTTP layer over an asyncio orchestrator**: Flask serves
the REST + SSE endpoints on worker threads, while the pipeline runs on a
dedicated asyncio event loop in a background thread (the same pattern as
`backend/slackbot`). The two are bridged with `asyncio.run_coroutine_threadsafe`
one way and a thread-safe `EventBus` (queues) the other.

## Control model

The server boots **idle**. Bring things up in this order:

1. Start the server (below).
2. Open the `ui`; it connects to `GET /api/events` (SSE).
3. Confirm the SSE connection is established.
4. `POST /api/pipeline/start` (script/Postman) to begin the auto-run.

From there the pipeline runs itself and pushes progress; the only human input is
the two Slack approval gates. There is no snapshot/replay logic — the UI is
expected to be connected before Start.

## Running without the UI (standalone)

The server does **not** depend on any client being connected — it runs the full
pipeline whether or not a UI is attached. For a headless run:

```bash
python app.py                                   # start the server
curl -X POST localhost:5001/api/pipeline/start  # kick off the pipeline
# optional: watch the live event stream in another terminal
curl -N localhost:5001/api/events
```

Everything the pipeline does is **logged to the console** (and to `LOG_FILE` if
set) regardless of the UI — every phase start/complete, gate open/resolve,
perimeter change, MCP call, slackbot call, and error. Each event line flags
`(no UI connected)` when nothing is subscribed. Set `LOG_LEVEL=DEBUG` to also
see per-item progress (e.g. each device during deploy). This is the primary way
to see what went wrong, with or without a dashboard.

Approval gates are **still real** in standalone mode: the pipeline blocks at each
gate until the decision arrives, either from the Slack button click (forwarded
by the slackbot) or a manual POST:

```bash
curl -X POST localhost:5001/api/gate/pr     -H 'content-type: application/json' -d '{"approved": true}'
curl -X POST localhost:5001/api/gate/deploy -H 'content-type: application/json' -d '{"approved": true}'
```

## Run

```bash
cd backend/server
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # adjust ports / URLs if needed
python app.py               # serves on SERVER_PORT (default 5001)
```

`fastmcp` is optional: if it isn't installed (or the MCP is unreachable), the
resolve/deploy phases emulate MCP calls and fall back to a demo fleet, so the
dashboard still runs end to end.

## Pipeline

```
scan
  -> [patch_gen || knowledge_graph]   (run in parallel; barrier waits for both)
  -> gate: PR approval (Slack)
  -> publish (Jenkins)
  -> resolve (fleet via PAN-OS MCP)
  -> gate: deploy approval (Slack)
  -> deploy (per-device fan-out, bounded by a semaphore; barrier on all devices)
  -> notify (slackbot remediation)
  -> perimeter GREEN, pipeline.completed
```

Phase transitions are explicit: every phase emits `phase.started` then
`phase.completed`, and the next phase never starts until the previous one has
completed (both must complete for the parallel patch-gen + KG group). This is
what lets the UI render each phase separately with a clean handoff.

## Where each phase lives (hook your flow here)

The phase runners live in each component's own directory so teams own their
flow. Each exposes an `async` entry point and a clearly marked
`HOOK YOUR FLOW HERE` block where the real integration replaces the simulation:

| Phase | File | Entry point |
| --- | --- | --- |
| scan | `backend/vuln-scanner/runner.py` | `run(ctx)` |
| patch_gen | `backend/patch-generator/runner.py` | `run(ctx)` |
| knowledge_graph | `backend/knowledge-graph/runner.py` | `run(ctx)` |
| publish | `backend/jenkins-build/runner.py` | `run(ctx)` |
| resolve + deploy | `backend/deployment-orchestrator/runner.py` | `run_resolve(ctx)`, `run_deploy(ctx)` |
| notify | driven from `orchestrator._notify` via the slackbot client | — |

`runners.py` loads these by file path (the directory names contain hyphens).
Each runner receives a shared `PipelineContext` with:
- `ctx.emitter` — publish progress/status events to the dashboard.
- `ctx.mcp` — call real PAN-OS MCP tools (`ctx.mcp.call(tool, args, note=...)`).
- `ctx.slackbot` — trigger Slack workflows.
- `ctx.summary` — accumulating run facts (CVE, patch, publish, KG, counts).
- `ctx.devices` — resolved impacted fleet (set by resolve, used by deploy).

## Integrations

- **PAN-OS MCP** (`clients/mcp.py`): wraps `fastmcp.Client` against the live
  `panos-mcp` (streamable-http, `PANOS_MCP_URL`, default
  `http://127.0.0.1:8000/mcp`). The resolve/deploy phases call real tools
  (`show_devices_connected`, `show_system_info`, `patch_install`, ...).
- **Slackbot** (`clients/slackbot.py`): integrates the real Slack **Socket Mode**
  bot (`backend/slackbot`) **in-process** — same pattern as
  `backend/slackbot/test_flows.py`. When `ENABLE_SLACK=1`, the server runs the
  bot's Socket Mode connection on its own asyncio loop and calls the bot's send
  functions (`send_pr_approval`, `send_deploy_approval`, `send_remediation_notice`)
  directly with real pipeline data. The bot has **no HTTP port** — it's a
  WebSocket to Slack. When `ENABLE_SLACK=0` (default), sends are logged as mock
  and gates are resolved via `POST /api/gate/<id>`.

### Approval gates (closing the loop)

At each gate the server opens a gate (`pr` / `deploy`), sends the Slack approval
request, and blocks the phase until the decision arrives.

- **With `ENABLE_SLACK=1`:** the reviewer clicks Approve/Deny in Slack; the
  bot's `hooks.py` emits `pr.approved` / `deploy.approved` (etc.), and the server
  binds those events to the gate directly (in-process, no HTTP). The pipeline
  resumes automatically.
- **Any time (mock or real):** you can resolve a gate manually:

```bash
curl -X POST localhost:5001/api/gate/pr     -H 'content-type: application/json' -d '{"approved": true}'
curl -X POST localhost:5001/api/gate/deploy  -H 'content-type: application/json' -d '{"approved": true}'
```

> Running the slackbot as a **separate process** instead? Its `hooks.py` also has
> an optional HTTP forwarder (enable by setting `SERVER_URL` in the slackbot's
> env) that POSTs the decision to `/api/gate/<id>`. Leave `SERVER_URL` unset for
> the in-process setup.

## HTTP surface

| Method + path | Purpose |
| --- | --- |
| `GET /api/health` | Liveness + pipeline/perimeter summary. |
| `GET /api/state` | Current pipeline snapshot (JSON) — convenience for UI mount. |
| `GET /api/events` | SSE stream (`text/event-stream`); one long-lived response per dashboard. |
| `POST /api/pipeline/start` | Begin the auto-run (409 if already running). |
| `POST /api/pipeline/reset` | Reset to idle for a re-demo. |
| `POST /api/gate/<gate_id>` | Resolve a waiting human gate: `{"approved": bool, "actor": str}`. |

## Event schema (SSE)

On connect the stream first sends a `snapshot` frame with the full current state,
then individual events. Each event is JSON:

```json
{
  "type": "phase.update",
  "phase": "deploy",
  "status": "running",
  "progress": 0.42,
  "detail": "PA-3220-02: installing patch...",
  "perimeter": "red",
  "pipeline_status": "running",
  "data": {},
  "ts": "2026-09-17T00:00:00+00:00"
}
```

- **Event types:** `pipeline.started`, `phase.started`, `phase.update`,
  `phase.completed`, `phase.failed`, `gate.waiting`, `gate.resolved`,
  `perimeter.changed`, `pipeline.completed`, `pipeline.reset`.
- **`progress`:** `0.0`–`1.0` for phases with countable work (deploy, patch-gen);
  `null` for indeterminate "wait" phases (scan, publish) — the UI shows a
  spinner/pulse instead of a bar.
- **`perimeter`** (`unknown`/`red`/`green`) and **`pipeline_status`** ride along
  on every event so the UI drives the RED -> GREEN transition without extra
  bookkeeping.

The phase/status/perimeter vocabulary is defined in `state.py` (the shared
contract with the UI).
