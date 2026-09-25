"""Jenkins patch-publish — pipeline runner.

Triggers the real ``PanOS-Patch-Debug-Build`` job with parameters derived from
the fix-generation phase, then polls the pipeline stage-view and streams each
stage's live status to the dashboard over SSE. When the build finishes it
extracts the published patch version (e.g. ``12.2.3-cp1.SS_287``) and records it
into ``ctx.summary["patch_version"]`` — the deploy phase reads that and installs
it on the fleet.

Two modes:
  * real (default): trigger + poll ``wfapi/describe`` until the build finishes.
  * simulation (``JENKINS_SIMULATE=1``): skip the ~2hr build, emit the same
    stage sequence as fake events with a preset patch version, so the pipeline
    proceeds instantly for demos / off-VPN runs.

Parameter mapping (dynamic from fix-gen where available, env defaults otherwise;
reference: build #286):
  SOURCE_BRANCH      <- ctx.summary["branch"]      (fix-gen fix branch)
  GIT_SHA            <- ctx.summary["commit_id"]   (fix-gen fix commit)
  BUILD_VERSION      <- ctx.summary["version"]     (e.g. "12.2.3")
  PATCH_BASE_VERSION <- ctx.summary["version"]     (same as build_version on release)
  ROLE               <- PATCH_JOB_ROLE             (default "releng")
  BTYPE              <- PATCH_JOB_BTYPE            (default "PATCH_RELEASE")
  IMAGE_PLATFORMS    <- PATCH_JOB_IMAGE_PLATFORMS  (default "PanOS: vm")
  IMAGE_IMA          <- PATCH_JOB_IMAGE_IMA        (default "ima")
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys

# This file is loaded by path (see backend/server/runners.py), so its own
# directory isn't on sys.path by default — add it so ``jenkins_client`` imports.
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

import jenkins_client  # noqa: E402
from jenkins_client import JenkinsBuildError  # noqa: E402

from state import Phase  # noqa: E402  (provided by the server)

logger = logging.getLogger("aegiszero.server.publish")

PHASE = Phase.PUBLISH

# Reference values from build #286, used when fix-gen didn't produce them (e.g.
# degraded patch-gen run) so the demo still triggers a valid build.
_FALLBACK_BRANCH = "test_patch_hackathon/12.2.3"
_FALLBACK_SHA = "66891b5249c3ccb33b1d71f0d12505624aba96bd"
_FALLBACK_VERSION = "12.2.3"

# The stage sequence a real build produces (matches build #286), used by the
# simulation path so the UI stage list is identical to a live run.
_SIM_STAGE_NAMES = [
    "Check Out Source",
    "Build Setup",
    "Build and Publish",
    "any",
    "pc-mp",
    "pc-dp",
    "vm-mp",
    "vm-dp",
    "Generate Images",
    "__PATCH_VERSION__",  # replaced with the patch version at runtime
    "Declarative: Post Actions",
]

# Jenkins run/stage statuses that mean "done, no more polling".
_TERMINAL_RUN_STATUS = {"SUCCESS", "FAILED", "ABORTED", "NOT_EXECUTED", "UNSTABLE"}
_DONE_STAGE_STATUS = {"SUCCESS", "FAILED", "ABORTED", "NOT_EXECUTED", "UNSTABLE"}


def _job_params(ctx) -> dict:
    """Build the flat Jenkins job parameter dict from fix-gen + env defaults."""
    s = ctx.summary
    version = s.get("version") or _FALLBACK_VERSION
    platforms_env = os.environ.get("PATCH_JOB_IMAGE_PLATFORMS", "PanOS: vm")
    # Comma-separated env -> list, so each is sent as a repeated IMAGE_PLATFORMS.
    platforms = [p.strip() for p in platforms_env.split(",") if p.strip()]
    return {
        "SOURCE_BRANCH": s.get("branch") or _FALLBACK_BRANCH,
        "GIT_SHA": s.get("commit_id") or _FALLBACK_SHA,
        "BUILD_VERSION": version,
        "PATCH_BASE_VERSION": version,
        "ROLE": os.environ.get("PATCH_JOB_ROLE", "releng"),
        "BTYPE": os.environ.get("PATCH_JOB_BTYPE", "PATCH_RELEASE"),
        "IMAGE_PLATFORMS": platforms,
        "IMAGE_IMA": os.environ.get("PATCH_JOB_IMAGE_IMA", "ima"),
    }


def _running_stage_name(stages: list[dict]) -> str:
    for st in stages:
        if st.get("status") == "IN_PROGRESS":
            return st.get("name", "")
    return ""


def _progress(stages: list[dict]) -> float | None:
    if not stages:
        return None
    done = sum(1 for st in stages if st.get("status") in _DONE_STAGE_STATUS)
    return done / len(stages)


async def run(ctx) -> dict:
    e = ctx.emitter
    params = _job_params(ctx)

    if os.environ.get("JENKINS_SIMULATE") == "1":
        return await _run_simulated(ctx, params)

    e.phase_started(PHASE, detail="Triggering Jenkins patch-publish build...")

    try:
        build_number = await asyncio.to_thread(jenkins_client.trigger_patch_job, params)
    except JenkinsBuildError as exc:
        logger.error("Jenkins trigger failed: %s", exc)
        e.phase_failed(PHASE, detail=f"Jenkins trigger failed: {exc}")
        raise

    build_link = jenkins_client.build_url(build_number)
    e.phase_update(
        PHASE,
        detail=f"Build #{build_number} queued — waiting for stages...",
        progress=None,
        build_number=build_number,
        build_url=build_link,
        stages=[],
    )

    poll_interval = float(os.environ.get("JENKINS_POLL_SECONDS", "15"))
    last_stages: list[dict] = []

    while True:
        await asyncio.sleep(poll_interval)
        try:
            info = await asyncio.to_thread(jenkins_client.get_stages, build_number)
        except JenkinsBuildError as exc:
            logger.warning("wfapi/describe poll failed (retrying): %s", exc)
            continue

        stages = info.get("stages", [])
        run_status = info.get("status", "")

        if stages != last_stages:
            last_stages = stages
            running = _running_stage_name(stages)
            detail = (
                f"Build #{build_number}: {running}..."
                if running
                else f"Build #{build_number} running ({run_status or 'in progress'})..."
            )
            e.phase_update(
                PHASE,
                detail=detail,
                progress=_progress(stages),
                build_number=build_number,
                build_url=build_link,
                stages=stages,
            )

        if run_status in _TERMINAL_RUN_STATUS:
            if run_status in ("FAILED", "ABORTED"):
                e.phase_failed(
                    PHASE,
                    detail=f"Build #{build_number} {run_status.lower()}",
                    build_number=build_number,
                    build_url=build_link,
                    stages=stages,
                )
                raise JenkinsBuildError(f"Build #{build_number} finished {run_status}")
            break

    # Build finished — extract the published patch version.
    result = await asyncio.to_thread(jenkins_client.get_build_result, build_number)
    patch_version = result.get("patch_version")
    if not patch_version:
        logger.warning(
            "Build #%d succeeded but no patch version parsed from '%s'",
            build_number,
            result.get("name", ""),
        )

    publish = {
        "build_number": build_number,
        "build_url": build_link,
        "patch_version": patch_version or "",
        "stages": last_stages,
    }
    ctx.summary.update(publish)
    e.phase_completed(
        PHASE,
        detail=f"Published patch {patch_version}" if patch_version
        else f"Build #{build_number} complete",
        summary=publish,
        **publish,
    )
    logger.info("📦 PUBLISH complete: build #%d -> %s", build_number, patch_version)
    return publish


async def _run_simulated(ctx, params: dict) -> dict:
    """Simulation path: emit the #286 stage sequence without running the build.

    Uses a preset patch version and short per-stage delays. The emitted event
    shape (``data.stages``) is identical to the real path, so the UI renders it
    the same way.
    """
    e = ctx.emitter
    patch_version = os.environ.get("SIMULATED_PATCH_VERSION", "12.2.3-cp1")
    stage_delay = float(os.environ.get("SIM_STAGE_SECONDS", "0.8"))
    build_number = "SIM"
    build_link = jenkins_client.build_url(build_number)

    stage_names = [
        patch_version if name == "__PATCH_VERSION__" else name
        for name in _SIM_STAGE_NAMES
    ]
    # Start all stages as not-yet-run.
    stages = [
        {"id": str(i), "name": name, "status": "NOT_EXECUTED"}
        for i, name in enumerate(stage_names)
    ]

    e.phase_started(
        PHASE,
        detail=f"[SIMULATION] Building patch {patch_version}...",
        progress=None,
        build_number=build_number,
        build_url=build_link,
        stages=[dict(s) for s in stages],
    )

    for i, name in enumerate(stage_names):
        stages[i]["status"] = "IN_PROGRESS"
        e.phase_update(
            PHASE,
            detail=f"[SIMULATION] {name}...",
            progress=_progress(stages),
            build_number=build_number,
            build_url=build_link,
            stages=[dict(s) for s in stages],
        )
        await asyncio.sleep(stage_delay)
        stages[i]["status"] = "SUCCESS"
        e.phase_update(
            PHASE,
            detail=f"[SIMULATION] {name} done",
            progress=_progress(stages),
            build_number=build_number,
            build_url=build_link,
            stages=[dict(s) for s in stages],
        )

    publish = {
        "build_number": build_number,
        "build_url": build_link,
        "patch_version": patch_version,
        "stages": [dict(s) for s in stages],
    }
    ctx.summary.update(publish)
    e.phase_completed(
        PHASE,
        detail=f"[SIMULATION] Published patch {patch_version}",
        summary=publish,
        **publish,
    )
    logger.info("📦 PUBLISH (simulated) complete -> %s", patch_version)
    return publish
