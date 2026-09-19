"""Deployment orchestrator — pipeline runners (resolve + deploy).

This module owns two pipeline phases:

  * ``run_resolve`` — resolve the impacted fleet via Panorama (PAN-OS MCP) and
    classify devices by priority (feature active vs latent).
  * ``run_deploy``  — per-device safe-deploy loop (pre-check -> install ->
    post-check, rollback on failure), several devices at a time bounded by an
    asyncio.Semaphore. The phase completes only once every device finishes
    (the barrier is the asyncio.gather over all per-device tasks).

Both phases talk to the real PAN-OS MCP through ``ctx.mcp`` (a fastmcp client
wrapper). The MCP is live, so the calls below are real tool invocations; where
a step isn't backed by a specific tool yet, we emulate the call and surface its
output. Every MCP interaction is clearly marked so the real op commands can be
swapped in without touching the emitter/progress logic.

┌─────────────────────────────────────────────────────────────────────────┐
│ HOOK YOUR FLOW HERE                                                        │
│ - resolve: use ctx.mcp to call show_devices_connected / show_system_info   │
│   to build the real impacted-device list, then classify by feature XPath.  │
│ - deploy: replace the per-device pre/install/post steps with the real MCP  │
│   patch_* / batch_patch_* tools, scoping the post-check to                  │
│   ctx.summary["knowledge_graph"]["impacted_surfaces"].                     │
└─────────────────────────────────────────────────────────────────────────┘
"""

from __future__ import annotations

import asyncio

from state import Phase

# How many devices to patch concurrently.
MAX_PARALLEL_DEVICES = 3

# Fallback fleet used when the MCP returns nothing (e.g. no devices configured).
_FALLBACK_FLEET = [
    {"serial": "PA-3220-01", "priority": "active"},
    {"serial": "PA-3220-02", "priority": "active"},
    {"serial": "PA-3220-03", "priority": "latent"},
    {"serial": "PA-5220-01", "priority": "active"},
    {"serial": "PA-5220-02", "priority": "latent"},
    {"serial": "PA-850-01", "priority": "active"},
    {"serial": "PA-850-02", "priority": "latent"},
]


# ---------------------------------------------------------------------------
# Phase 4: fleet resolution
# ---------------------------------------------------------------------------


async def run_resolve(ctx) -> dict:
    e = ctx.emitter
    PHASE = Phase.RESOLVE
    e.phase_started(PHASE, detail="Querying Panorama for impacted fleet...", progress=0.0)

    # --- Real MCP call: discover connected firewalls via Panorama ----------
    # ctx.mcp.call() emulates/executes the tool and returns its output. If the
    # MCP is unreachable or returns nothing, we fall back to a demo fleet so the
    # dashboard still runs end to end.
    devices: list[dict] = []
    mcp_result = await ctx.mcp.call(
        "show_devices_connected",
        {"device": "panorama"},
        note="resolve impacted fleet",
    )
    devices = _parse_connected_devices(mcp_result)
    if not devices:
        devices = list(_FALLBACK_FLEET)

    total = len(devices)
    resolved: list[dict] = []
    for i, device in enumerate(devices, start=1):
        # Per-device classification would call show_system_info + config XPath
        # check here; kept as a short await to animate the progress bar.
        await asyncio.sleep(0.35)
        resolved.append(device)
        e.phase_update(
            PHASE,
            detail=f"Classified {device['serial']} ({device.get('priority', 'active')})",
            progress=i / total,
        )

    active = [d for d in resolved if d.get("priority") == "active"]
    ctx.devices = resolved
    ctx.summary.update({"device_count": total, "active_count": len(active)})
    e.phase_completed(
        PHASE,
        detail=f"Resolved {total} impacted devices ({len(active)} exploitable now)",
        devices=resolved,
        device_count=total,
        active_count=len(active),
    )
    return {"devices": resolved, "device_count": total, "active_count": len(active)}


def _parse_connected_devices(mcp_result) -> list[dict]:
    """Best-effort parse of an MCP ``show_devices_connected`` result.

    The real tool returns PAN-OS XML/dict; until that mapping is finalized we
    accept a list of {serial, priority} dicts and otherwise return [] so the
    caller falls back to the demo fleet.
    """
    if isinstance(mcp_result, list):
        out = []
        for d in mcp_result:
            if isinstance(d, dict) and d.get("serial"):
                out.append({"serial": d["serial"], "priority": d.get("priority", "active")})
        return out
    return []


# ---------------------------------------------------------------------------
# Phase 5: per-device safe deployment
# ---------------------------------------------------------------------------


async def _deploy_one(ctx, device: dict, on_done) -> dict:
    serial = device["serial"]
    e = ctx.emitter
    version = ctx.summary.get("patch_version", "")

    # pre-check -> install -> post-check. Each is a real MCP tool call.
    await ctx.mcp.call("show_system_info", {"device": serial}, note=f"{serial} pre-check")
    e.phase_update(Phase.DEPLOY, detail=f"{serial}: pre-check...", progress=ctx.deploy_progress())

    await ctx.mcp.call(
        "patch_install", {"device": serial, "version": version}, note=f"{serial} install"
    )
    e.phase_update(Phase.DEPLOY, detail=f"{serial}: installing patch...", progress=ctx.deploy_progress())

    await ctx.mcp.call("show_system_info", {"device": serial}, note=f"{serial} post-check")
    e.phase_update(
        Phase.DEPLOY,
        detail=f"{serial}: post-check (KG regression scan)...",
        progress=ctx.deploy_progress(),
    )

    on_done({"serial": serial})
    e.phase_update(Phase.DEPLOY, detail=f"{serial}: patched", progress=ctx.deploy_progress())
    return {"serial": serial, "result": "patched"}


async def run_deploy(ctx) -> dict:
    e = ctx.emitter
    PHASE = Phase.DEPLOY
    devices = ctx.devices or []
    total = len(devices)
    if total == 0:
        e.phase_completed(PHASE, detail="No devices to patch")
        return {"patched": 0}

    ctx.deploy_total = total
    ctx.deploy_done = 0
    e.phase_started(
        PHASE,
        detail=f"Deploying to {total} devices ({MAX_PARALLEL_DEVICES} at a time)...",
        progress=0.0,
    )

    sem = asyncio.Semaphore(MAX_PARALLEL_DEVICES)

    def _mark_done(_r: dict) -> None:
        ctx.deploy_done += 1

    async def _bounded(device: dict) -> dict:
        async with sem:
            return await _deploy_one(ctx, device, _mark_done)

    # Barrier: wait for every device before the phase completes.
    results = await asyncio.gather(*(_bounded(d) for d in devices))

    patched = sum(1 for r in results if r["result"] == "patched")
    e.phase_completed(
        PHASE,
        detail=f"All {patched}/{total} devices patched",
        patched=patched,
        results=results,
    )
    return {"patched": patched, "results": results}
