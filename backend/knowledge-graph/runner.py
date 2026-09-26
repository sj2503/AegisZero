"""Knowledge-graph (impact) generation — pipeline runner.

Runs in parallel with patch generation. AST-parses the change to map its blast
radius; the resulting impacted surfaces later scope the per-device post-checks
in the deployment phase. Emits determinate progress and records a URL to the
standalone HTML view the dashboard opens in a new tab.

For this run we are fixing the ``shell_exec`` command-injection vulnerability.
The blast radius (the classes whose code reaches the ``Util`` exec layer) is
served straight from the pre-built knowledge graph bundled under ``out/``:

  * ``graph_url`` points at the standalone HTML the server serves at
    ``/artifacts/knowledge-graph.html`` (override via ``KG_GRAPH_URL``).
  * ``impacted_surfaces`` are the six shell_exec blast-radius surfaces the
    deploy phase scopes its post-upgrade regression checks to.

The generation itself is simulated with a short (5-10s) delay so the dashboard
shows the graph being built rather than appearing instantly.
"""

from __future__ import annotations

import asyncio
import os
import random

from state import Phase

PHASE = Phase.KNOWLEDGE_GRAPH

# Where the server serves the bundled graph.html (see backend/server/app.py).
DEFAULT_GRAPH_URL = "http://localhost:5001/artifacts/knowledge-graph.html"

# The shell_exec blast radius: the exec sink (Util.pan_shell_exec) plus the
# classes whose code invokes it. These scope the deploy post-checks.
IMPACTED_SURFACES = [
    "Util.pan_shell_exec",
    "Report.runReportRequest",
    "PredefinedPDF.build",
    "ReportReader.reportDate",
    "Runtime.sdb",
    "Backend.processResponse",
]


async def run(ctx) -> dict:
    e = ctx.emitter
    e.phase_started(PHASE, detail="Building impact graph...", progress=0.0)

    # --- BEGIN simulated work ----------------------------------------------
    # Stretch the total over a randomized 5-10s so the graph is not "ready
    # immediately" — the dashboard shows generation progress, then the graph.
    steps = [
        (0.20, "AST-parsing Util.pan_shell_exec / exec sinks..."),
        (0.45, "Tracing shell_exec call graph / blast radius..."),
        (0.70, "Scoping impacted surfaces for post-checks..."),
        (0.90, "Rendering impact map..."),
    ]
    total = random.uniform(5.0, 10.0)
    per_step = total / len(steps)
    for progress, detail in steps:
        await asyncio.sleep(per_step)
        e.phase_update(PHASE, detail=detail, progress=progress)

    kg = {
        "graph_url": os.environ.get("KG_GRAPH_URL", DEFAULT_GRAPH_URL),
        "impacted_surfaces": list(IMPACTED_SURFACES),
    }
    # --- END simulated work ------------------------------------------------

    ctx.summary.update({"knowledge_graph": kg})
    e.phase_completed(
        PHASE,
        detail=f"Impact map ready ({len(kg['impacted_surfaces'])} surfaces)",
        **kg,
    )
    return kg
