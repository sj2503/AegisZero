# UI

Frontend for AegisZero — the funky, cybersecurity-themed **central dashboard**.

Visualizes the end-to-end flow in real time (perimeter **RED → GREEN**): vulnerability scan, CVE detection & details, fix generation, patch publish, impacted-device resolution, per-device patching, pre/post checks (with rollback state), and notification-sent confirmation. Includes the button that opens the [Knowledge Graph](../backend/knowledge-graph) HTML view in a new tab.

## Talks to
- `backend/server` — reads pipeline/flow status and device state.
