"""Knowledge-graph (impact) generation — pipeline runner.

Runs in parallel with patch generation. AST-parses the change to map its blast
radius; the resulting impacted surfaces later scope the per-device post-checks
in the deployment phase. Emits determinate progress and records a URL to the
standalone HTML view the dashboard opens in a new tab.

┌─────────────────────────────────────────────────────────────────────────┐
│ HOOK YOUR FLOW HERE                                                        │
│ Replace the simulated section with the real knowledge-graph run:           │
│   - AST-parse the patch, build the impact graph,                           │
│   - render the standalone HTML and set graph_url to where it's served,     │
│   - fill impacted_surfaces (consumed by the deploy post-check scoping).    │
└─────────────────────────────────────────────────────────────────────────┘
"""

from __future__ import annotations

import asyncio

from state import Phase

PHASE = Phase.KNOWLEDGE_GRAPH


async def run(ctx) -> dict:
    e = ctx.emitter
    e.phase_started(PHASE, detail="Building impact graph...", progress=0.0)

    # --- BEGIN simulated work (replace with real knowledge-graph) ----------
    steps = [
        (0.25, "AST-parsing changed functions..."),
        (0.55, "Tracing call graph / blast radius..."),
        (0.85, "Rendering impact map..."),
    ]
    for progress, detail in steps:
        await asyncio.sleep(1.3)
        e.phase_update(PHASE, detail=detail, progress=progress)

    kg = {
        "graph_url": "http://localhost:5001/artifacts/knowledge-graph.html",
        "impacted_surfaces": [
            "globalprotect.gateway.auth",
            "session.decrypt",
            "mgmt.api.handler",
        ],
    }
    # --- END simulated work ------------------------------------------------

    ctx.summary.update({"knowledge_graph": kg})
    e.phase_completed(
        PHASE,
        detail=f"Impact map ready ({len(kg['impacted_surfaces'])} surfaces)",
        **kg,
    )
    return kg
