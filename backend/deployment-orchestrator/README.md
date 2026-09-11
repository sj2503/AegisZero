# deployment-orchestrator

Deployment Orchestrator.

Drives the per-device safe-deploy loop: **pre-check → install → post-check → (rollback on failure)**. Combines `panos-mcp` device targeting with the `knowledge-graph` impact map so verification is always scoped to what actually changed. Reports per-device state to `server`.
