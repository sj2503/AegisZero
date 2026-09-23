"""Nightly vulnerability scan — pipeline runner.

Invoked by the AegisZero server orchestrator as the first (SCAN) phase. It
fetches the nightly Halo/NFAID scan report artifact from Jenkins, selects the
single target finding, and hands that finding's *entire* JSON record to the
downstream fix-generation phase via ``ctx.summary``.

This phase does **no** interpretation — it's a pure selector. The fix-generation
phase runs an LLM over the raw finding to produce the title, severity, fix, and
the human-readable header for the dashboard / Slack cards.

Flow:
  1. Fetch the report artifact from Jenkins (authenticated REST call).
  2. Select the target finding.
  3. Pass the raw finding (+ minimal scan context) into ``ctx.summary`` and emit.

Resilience: if Jenkins is unreachable (e.g. off-VPN) the fetch falls back to a
bundled copy of the report checked into the repo, so the demo always runs.

┌─────────────────────────────────────────────────────────────────────────┐
│ Config (backend/server/.env):                                              │
│   JENKINS_USERNAME / JENKINS_API_TOKEN   — Basic-auth creds (required)     │
│   HALO_SCAN_ARTIFACT_URL                 — override the artifact to fetch  │
│   HALO_SCAN_REPORT_FALLBACK              — path to a local report to use   │
│                                            when Jenkins is unreachable     │
└─────────────────────────────────────────────────────────────────────────┘
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys

# This runner is loaded by the server's runners.py via file path (module name
# ``az_scan_runner``), so its own directory isn't automatically importable.
# Add it to sys.path so the sibling helpers below resolve.
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

import jenkins_artifact  # noqa: E402  (path set above)
import report_parser  # noqa: E402

# ``Phase`` is provided by the server; import is resolved at runtime because the
# server puts its own directory on sys.path before importing these runners.
from state import Phase  # noqa: E402

logger = logging.getLogger("aegiszero.server.scan")

PHASE = Phase.SCAN

# Where to look for a bundled report if Jenkins can't be reached. Checked in
# order; first existing file wins. Overridable via HALO_SCAN_REPORT_FALLBACK.
_REPO_ROOT = os.path.dirname(os.path.dirname(_THIS_DIR))  # .../swiftpatch
_FALLBACK_CANDIDATES = [
    os.environ.get("HALO_SCAN_REPORT_FALLBACK"),
    os.path.join(_REPO_ROOT, "reports", "report-release-12.2.3.json"),
]


def _load_fallback_report() -> tuple[dict, str] | tuple[None, None]:
    """Load a bundled report from disk, returning (report, path) or (None, None)."""
    for candidate in _FALLBACK_CANDIDATES:
        if candidate and os.path.isfile(candidate):
            try:
                with open(candidate, "r", encoding="utf-8") as fh:
                    return json.load(fh), candidate
            except (OSError, ValueError) as exc:
                logger.warning("Fallback report %s unreadable: %s", candidate, exc)
    return None, None


def _fetch_report(url: str | None = None) -> tuple[dict, str]:
    """Fetch the report from Jenkins, falling back to a bundled copy.

    Returns ``(report, source)`` where ``source`` describes where it came from
    (for the dashboard detail line).
    """
    try:
        report = jenkins_artifact.fetch_artifact_json(url)
        return report, "Jenkins"
    except jenkins_artifact.JenkinsArtifactError as exc:
        logger.warning("Jenkins fetch failed (%s); trying local fallback report", exc)
        report, path = _load_fallback_report()
        if report is None:
            # Re-raise so the phase fails loudly if there's no way to proceed.
            raise
        logger.info("📄 Using bundled fallback report: %s", path)
        return report, f"local fallback ({os.path.basename(path)})"


async def run(ctx) -> dict:
    e = ctx.emitter
    e.phase_started(PHASE, detail="Fetching nightly scan report from Jenkins...")

    url = jenkins_artifact.artifact_url()

    # 1. Fetch the artifact (network I/O -> run off the event loop).
    report, source = await asyncio.to_thread(_fetch_report, url)
    e.phase_update(
        PHASE,
        detail=f"Report retrieved from {source} — parsing findings...",
    )

    # 2. Select the target finding (pure selection — no interpretation).
    finding = report_parser.select_finding(report)
    scan_output = report_parser.build_scan_output(report, finding)

    # 3. Publish the raw finding into the shared context for fix-gen and finish.
    #    We do NOT derive title/severity/fix here — that's fix-gen's job. The
    #    detail line below uses the finding's own title straight from the report
    #    (not derived) purely as a status label for this phase.
    ctx.summary.update(scan_output)

    raw_title = finding.get("title") or finding.get("id") or "vulnerability"
    detail = f"Selected finding: {raw_title} — handing off to fix generation"
    e.phase_completed(PHASE, detail=detail, summary=scan_output)
    logger.info(
        "🔎 SCAN complete: passed finding id=%r to fix-gen",
        finding.get("id"),
    )
    return scan_output
