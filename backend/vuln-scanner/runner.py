"""Nightly vulnerability scan — pipeline runner.

Invoked by the AegisZero server orchestrator as the first phase. Emits progress
through ``ctx.emitter`` and returns/records the detected CVE for downstream
phases.

This is an indeterminate "wait" phase: it emits ``progress=None`` so the
dashboard shows a pulse rather than a bar.

┌─────────────────────────────────────────────────────────────────────────┐
│ HOOK YOUR FLOW HERE                                                        │
│ Replace the simulated section below with the real vuln-scanner run:        │
│   - kick off / read the nightly scan against the PAN-OS repo,              │
│   - map its top finding into the `cve` dict shape used below,              │
│   - keep the emitter calls so the dashboard stays live.                    │
│ The returned dict is merged into ctx.summary and consumed by patch-gen,    │
│ knowledge-graph, publish, resolve and notify.                              │
└─────────────────────────────────────────────────────────────────────────┘
"""

from __future__ import annotations

import asyncio

# ``Phase`` is provided by the server; import is resolved at runtime because the
# server puts its own directory on sys.path before importing these runners.
from state import Phase

PHASE = Phase.SCAN


async def run(ctx) -> dict:
    e = ctx.emitter
    e.phase_started(PHASE, detail="Scanning PAN-OS repository...")

    # --- BEGIN simulated work (replace with real vuln-scanner) -------------
    await asyncio.sleep(1.5)
    e.phase_update(PHASE, detail="Analyzing source for known-bad patterns...")
    await asyncio.sleep(1.5)

    cve = {
        "cve": "CVE-2026-31337",
        "title": "GlobalProtect gateway pre-auth command injection",
        "severity": "critical",
        "cvss": "9.8",
        "kev": True,
        "affected_version": "11.1.2",
        "feature_xpath": "/config/devices/entry/vsys/entry/global-protect",
    }
    # --- END simulated work ------------------------------------------------

    ctx.summary.update(cve)
    e.phase_completed(PHASE, detail=f"Detected {cve['cve']} ({cve['severity']})", summary=cve)
    return cve
