"""Patch (fix) generation — pipeline runner.

Runs in parallel with the knowledge-graph phase (the orchestrator gathers both
and waits for both before the PR-approval gate). Emits a determinate progress
bar and records the produced commit artifact into ctx.summary.

┌─────────────────────────────────────────────────────────────────────────┐
│ HOOK YOUR FLOW HERE                                                        │
│ Replace the simulated section with the real patch-generator run:           │
│   - generate + validate the PAN-OS patch for ctx.summary["cve"],           │
│   - push a branch/commit and fill commit_id / commit_url / patch_type,     │
│   - emit phase_update() as your stages progress so the bar advances.       │
│ commit_id / commit_url / patch_type are surfaced in the Slack PR-approval  │
│ card, so keep those keys populated.                                        │
└─────────────────────────────────────────────────────────────────────────┘
"""

from __future__ import annotations

import asyncio

from state import Phase

PHASE = Phase.PATCH_GEN


async def run(ctx) -> dict:
    e = ctx.emitter
    e.phase_started(PHASE, detail="Generating fix...", progress=0.0)

    # --- BEGIN simulated work (replace with real patch-generator) ----------
    steps = [
        (0.2, "Contextualizing finding with surrounding code..."),
        (0.5, "Drafting candidate patch..."),
        (0.75, "Validating patch against test suite..."),
    ]
    for progress, detail in steps:
        await asyncio.sleep(1.2)
        e.phase_update(PHASE, detail=detail, progress=progress)

    patch = {
        "commit_id": "a1b9f2e",
        "commit_url": "https://gitlab.example.com/pan-os/-/commit/a1b9f2e",
        "patch_type": "Hot",
    }
    # --- END simulated work ------------------------------------------------

    ctx.summary.update(patch)
    e.phase_completed(PHASE, detail="Patch generated and validated", **patch)
    return patch
