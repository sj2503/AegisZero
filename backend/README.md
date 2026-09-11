# Backend

All backend services for AegisZero. Each subdirectory is an independently owned service so multiple people can work in parallel without conflicts.

| Directory | Component (README §) | Responsibility |
| --- | --- | --- |
| `server` | Central Dashboard API | Aggregates status from every stage; serves state to the `ui`. Orchestration/API gateway. |
| `vuln-scanner` | Nightly Vulnerability Scanner | Scans the PAN-OS repo nightly and surfaces CVEs in source. |
| `patch-generator` | Patch Generator | Generates the validated PAN-OS code patch for each confirmed vulnerability. |
| `knowledge-graph` | Knowledge Graph Engine | AST-based impact mapping; drives post-upgrade regression checks; renders the standalone HTML view. |
| `jenkins-build` | Jenkins Patch-Publish Pipeline | Publishes the validated patch as an official PAN-OS device patch. |
| `panos-mcp` | PAN-OS MCP (XML API) | Control plane wrapping the PAN-OS XML API: fetch details, trigger op commands, resolve impacted devices. |
| `deployment-orchestrator` | Deployment Orchestrator | Per-device safe-deploy loop: pre-check → install → post-check → rollback on failure. |
| `slackbot` | Slack Bot | Customer-facing notifications (CVE + secured confirmation) to a fixed audience. |
| `shared` | — | Cross-service contracts: status event schemas, CVE/patch/device models shared by services and the dashboard. |

See the root [`README.md`](../README.md) for the full architecture and end-to-end flow.
