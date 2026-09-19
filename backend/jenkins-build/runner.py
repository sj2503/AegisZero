"""Jenkins patch-publish — pipeline runner.

An indeterminate "wait" phase: Jenkins doesn't give us granular progress, so it
emits progress=None with descriptive detail while the build runs, then records
the published patch version.

┌─────────────────────────────────────────────────────────────────────────┐
│ HOOK YOUR FLOW HERE                                                        │
│ Replace the simulated section with the real Jenkins integration:           │
│   - trigger the patch-publish job with the patch-generator artifact,       │
│   - poll the build until it finishes (emit phase_update with the build #), │
│   - set build_number / patch_version from the completed build.             │
│ patch_version feeds the deploy phase's install/version checks.             │
└─────────────────────────────────────────────────────────────────────────┘
"""

from __future__ import annotations

import asyncio

from state import Phase

PHASE = Phase.PUBLISH


async def run(ctx) -> dict:
    e = ctx.emitter
    e.phase_started(PHASE, detail="Triggering Jenkins patch-publish pipeline...")

    # --- BEGIN simulated work (replace with real Jenkins integration) ------
    await asyncio.sleep(1.5)
    e.phase_update(PHASE, detail="Build running (#4821)...")
    await asyncio.sleep(2.0)
    e.phase_update(PHASE, detail="Signing and publishing official patch...")
    await asyncio.sleep(1.5)

    publish = {"build_number": 4821, "patch_version": "11.1.2-h3"}
    # --- END simulated work ------------------------------------------------

    ctx.summary.update(publish)
    e.phase_completed(PHASE, detail=f"Published patch {publish['patch_version']}", **publish)
    return publish
