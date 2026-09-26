# knowledge-graph

Knowledge Graph Engine.

Builds a knowledge graph of PAN-OS changes via **AST parsing** to map the blast radius of each patch. Drives the **post-upgrade regression checks** (verify exactly the impacted surfaces) and renders a standalone **HTML view** that the dashboard opens in a new tab.

## Bundled artifacts (`out/`)

The pre-built graph for the `shell_exec` command-injection fix lives in `out/`:

- `graph.html` — standalone interactive impact graph. Served by `backend/server` at `/artifacts/knowledge-graph.html` and opened by the dashboard in a new tab.
- `graph.json` — the raw node/edge graph (650 nodes, 879 edges).
- `GRAPH_REPORT.md` — human-readable summary (communities, god nodes, blast radius).
- `analysis.json`, `labels.json`, `manifest.json` — supporting metadata.

## Runner

`runner.py` simulates generation with a short (5-10s) delay, then emits:

- `graph_url` — from `KG_GRAPH_URL` (default `http://localhost:5001/artifacts/knowledge-graph.html`).
- `impacted_surfaces` — the six shell_exec blast-radius surfaces the deploy phase scopes its post-checks to:
  `Util.pan_shell_exec`, `Report.runReportRequest`, `PredefinedPDF.build`, `ReportReader.reportDate`, `Runtime.sdb`, `Backend.processResponse`.
