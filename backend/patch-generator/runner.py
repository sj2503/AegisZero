"""Patch (fix) generation — pipeline runner.

Runs in parallel with the knowledge-graph phase (the orchestrator gathers both
and waits for both before the PR-approval gate).

Takes the raw finding the scan phase left in ``ctx.summary["finding"]``, runs
the real patch-generator over it — an agent reads the affected PAN-OS source,
writes a fix, and a second agent reviews it — then commits the result to a
branch and records it back into ``ctx.summary``.

**The flat keys matter.** The PR, deploy and notify cards read ``ctx.summary``
with flat lookups (``cve``, ``title``, ``severity``, ``cvss``, ``patch_type``,
``commit_id``) and fall back to generic placeholders when they are absent. The
scan phase only publishes the nested raw ``finding``, so this phase is what
turns that into the values those cards display.

Resilience: if the patch-generator package or its optional LLM dependencies
are unavailable, or generation fails, the phase degrades to reporting what it
knows from the finding rather than failing the run — the cards still show the
real title and weakness, just without a commit.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import sys

# This file is loaded by path, so its own package isn't importable by default.
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_SRC_DIR = os.path.join(_THIS_DIR, "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from state import Phase  # noqa: E402  (provided by the server)

logger = logging.getLogger(__name__)

PHASE = Phase.PATCH_GEN

# Stage -> progress, so the dashboard bar tracks the real pipeline rather than
# a timer. Names come from patch_generator.vulnfix.STAGE_NAMES.
_STAGE_PROGRESS = {
    "resolve version": 0.10,
    "generate fix": 0.70,
    "prepare worktree": 0.78,
    "create branch": 0.84,
    "apply patch": 0.90,
    "write patchinfo.py": 0.92,
    "commit changes": 0.96,
    "push branch": 0.99,
}


def _card_fields(finding) -> dict:
    """The values the Slack/dashboard cards read out of ``ctx.summary``.

    ``cve`` carries the CWE id: these are pre-CVE findings, so ``cve_id`` is
    null in the report and the weakness id is the meaningful identifier.

    ``version`` is the PAN-OS release the finding affects and the fix was built
    against (e.g. "12.2.3"). Not to be confused with ``patch_version``, which
    the publish phase sets to the version of the patch it built.
    """
    guidance = finding.guidance
    return {
        "cve": finding.cwe or finding.finding_id,
        "title": finding.title,
        "version": finding.version,
        "severity": finding.severity or "",
        "cvss": (guidance.cvss_vector if guidance else "") or "",
    }


async def run(ctx) -> dict:
    e = ctx.emitter
    e.phase_started(PHASE, detail="Reading finding from scan...", progress=0.0)

    record = ctx.summary.get("finding") or {}
    scan = ctx.summary.get("scan") or {}

    try:
        from patch_generator.config import resolve_panos_dir
        from patch_generator.fixgen import DEFAULT_MAX_ATTEMPTS, DEFAULT_MODEL, generate_fix
        from patch_generator.jsonreport import finding_from_record
        from patch_generator.vulnfix import apply_fix
    except ImportError as exc:
        logger.warning("patch-generator unavailable (%s) — reporting finding only", exc)
        return _degraded(ctx, record, scan, f"patch-generator unavailable: {exc}")

    try:
        finding = finding_from_record(record, run=scan.get("run"))
    except Exception as exc:
        logger.warning("could not read the finding (%s)", exc)
        return _degraded(ctx, record, scan, f"unreadable finding: {exc}")

    # Publish the card fields immediately: even if generation fails below, the
    # PR/notify cards should name the real vulnerability rather than fall back.
    fields = _card_fields(finding)
    ctx.summary.update(fields)
    e.phase_update(
        PHASE,
        detail=f"Generating fix for {fields['cve']} in {finding.file}...",
        progress=0.05,
        summary=fields,
        **fields,
    )

    def _on_stage(event) -> None:
        """Bridge the pipeline's stage events onto the dashboard progress bar."""
        if event.status != "finished":
            return
        progress = _STAGE_PROGRESS.get(event.name)
        if progress is not None:
            e.phase_update(PHASE, detail=f"{event.name.capitalize()}...", progress=progress)

    model = (os.environ.get("PATCHGEN_MODEL") or DEFAULT_MODEL).split("/", 1)[-1]

    def _generate(f, repo, ref, note):
        return generate_fix(
            f,
            repo,
            ref,
            model=model,
            api_key=os.environ.get("PATCHGEN_API_KEY") or None,
            api_base=os.environ.get("PATCHGEN_API_BASE") or None,
            max_attempts=DEFAULT_MAX_ATTEMPTS,
            on_event=note,
        )

    try:
        # apply_fix is synchronous and slow (git + two LLM agents) — keep it off
        # the event loop so other phases and the SSE stream stay responsive.
        result = await asyncio.to_thread(
            apply_fix,
            finding,
            resolve_panos_dir(),
            fix_generator=_generate,
            on_stage=_on_stage,
            force=True,
        )
    except Exception as exc:
        logger.warning("fix generation failed (%s)", exc)
        return _degraded(ctx, record, scan, f"fix generation failed: {exc}", fields=fields)

    patch = {
        **fields,
        "commit_id": (result.commit or "")[:12],
        "patch_type": result.patchinfo.patch_type.capitalize(),
        "branch": result.branch,
        "patch_files": result.changed_files,
        "pushed": result.pushed,
    }
    ctx.summary.update(patch)
    # `summary=` is what the server merges into the run state the dashboard and
    # API read (events.py merges event.data["summary"]). The flat kwargs are for
    # the phase card on the event itself — passing only those leaves the run
    # state without them, which is how the cards ended up on fallbacks.
    where = f"pushed to {result.remote}" if result.pushed else "local only"
    e.phase_completed(
        PHASE,
        detail=f"Patch generated and reviewed — {result.branch} ({where})",
        summary=patch,
        **patch,
    )
    logger.info("🛠  PATCH_GEN complete: %s on %s", patch["commit_id"], result.branch)
    return patch


def _degraded(ctx, record: dict, scan: dict, reason: str, fields: dict | None = None) -> dict:
    """Finish the phase without a patch, still naming the real vulnerability.

    The orchestrator's next step is a human PR-approval gate, so a card reading
    "a security vulnerability / CVE-UNKNOWN" is worse than one that names the
    finding and says no patch was produced.
    """
    if fields is None:
        cwe = (record.get("cwe") or {}).get("id") or ""
        paths = record.get("paths") or [{}]
        # The release comes from the scan's repo_id (e.g. "panos-release-12.2.3")
        # since there is no parsed Finding to read it off.
        match = re.search(r"(\d+\.\d+\.\d+)", str((scan.get("run") or {}).get("repo_id", "")))
        fields = {
            "cve": cwe or record.get("id", ""),
            "title": record.get("title", ""),
            "version": match.group(1) if match else "",
            "severity": (paths[0].get("severity") or "").lower(),
            "cvss": (paths[0].get("cvss") or [{}])[0].get("vector") or "",
        }
    out = {**fields, "commit_id": "", "patch_type": "", "patch_error": reason}
    ctx.summary.update(out)
    ctx.emitter.phase_completed(
        PHASE, detail=f"No patch produced — {reason}", summary=out, **out
    )
    return out
