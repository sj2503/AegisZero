"""Halo/NFAID scan report parser — used by the vuln-scanner SCAN phase.

The SCAN phase is purely a *selector*: given the full report JSON (fetched from
Jenkins), it pulls out the single finding for the target vulnerability and hands
that finding's *entire* JSON record downstream, untouched. All interpretation
(title, severity, fix, header, ...) happens later in the fix-generation phase,
which runs an LLM over this raw record.

So this module does two things only:
  * ``select_finding`` — find the one target finding in the report.
  * ``build_scan_output`` — package the raw finding (+ minimal report context)
    for ``ctx.summary`` without deriving or dropping anything.
"""

from __future__ import annotations

import logging
from typing import Any, Optional

logger = logging.getLogger("aegiszero.server.scan.parser")

# The demo target: OS Command Injection via XML Node Values in shell_exec
# (CWE-78) in src/mgmt/ui/htdocs/php/include/PredefinedPDF.php.
# ``id`` is the stable, unique selector in the report; the title / CWE / file
# are secondary matchers used as a fallback (and to disambiguate the two CWE-78
# command-injection findings in the report).
DEFAULT_TARGET = {
    "id": "shell-exec-xml-injection",
    "title": "OS Command Injection via XML Node Values in shell_exec",
    "cwe": "CWE-78",
    "file": "src/mgmt/ui/htdocs/php/include/PredefinedPDF.php",
}


class FindingNotFoundError(RuntimeError):
    """Raised when the target issue is not present in the report."""


def _findings(report: dict[str, Any]) -> list[dict[str, Any]]:
    """The list of findings in the report (``findings`` preferred, ``new`` alt)."""
    findings = report.get("findings")
    if isinstance(findings, list) and findings:
        return findings
    new = report.get("new")
    return new if isinstance(new, list) else []


def _paths(finding: dict[str, Any]) -> list[dict[str, Any]]:
    paths = finding.get("paths")
    return paths if isinstance(paths, list) else []


def _finding_files(finding: dict[str, Any]) -> list[str]:
    """All source file paths referenced anywhere in a finding's paths.

    Used only to disambiguate the target during selection (not for output).
    """
    files: list[str] = []
    for path in _paths(finding):
        for loc in path.get("code_locations") or []:
            fp = loc.get("file_path")
            if fp:
                files.append(fp)
        fix = path.get("fix_recommendation") or {}
        for loc in fix.get("locations") or []:
            fp = loc.get("file_path")
            if fp:
                files.append(fp)
    return files


def _matches(finding: dict[str, Any], target: dict[str, Any]) -> bool:
    """Fallback match: title + CWE (+ file path when given) all agree."""
    if target.get("title") and finding.get("title") != target["title"]:
        return False
    if target.get("cwe"):
        cwe = finding.get("cwe") or {}
        cwe_id = cwe.get("id") if isinstance(cwe, dict) else cwe
        if cwe_id != target["cwe"]:
            return False
    if target.get("file"):
        if target["file"] not in _finding_files(finding):
            return False
    return True


def select_finding(
    report: dict[str, Any],
    target: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Return the single finding matching ``target`` from ``report``.

    Selection order:
      1. exact ``id`` match (the report's stable unique key), else
      2. title + CWE + file-path match (disambiguates similar findings).
    """
    target = target or DEFAULT_TARGET
    findings = _findings(report)
    if not findings:
        raise FindingNotFoundError("Report contains no findings.")

    # 1. Exact id match.
    if target.get("id"):
        for f in findings:
            if f.get("id") == target["id"]:
                logger.info("🎯 Selected finding by id=%r", target["id"])
                return f

    # 2. Fallback: title + CWE + file.
    hits = [f for f in findings if _matches(f, target)]
    if len(hits) == 1:
        logger.info("🎯 Selected finding by title/CWE/file match")
        return hits[0]
    if len(hits) > 1:
        raise FindingNotFoundError(
            f"Target ambiguous: {len(hits)} findings match "
            f"{target!r}. Narrow the selector (e.g. add 'file')."
        )

    raise FindingNotFoundError(
        f"Target issue not found in report (selector={target!r}). "
        f"Report has {len(findings)} findings."
    )


def build_scan_output(
    report: dict[str, Any],
    finding: dict[str, Any],
) -> dict[str, Any]:
    """Package the selected finding for ``ctx.summary``.

    Deliberately does **no** interpretation: the fix-generation phase consumes
    the raw ``finding`` and derives title/severity/fix/header from it via LLM.
    We only attach lightweight report-level context so downstream knows which
    scan/commit the finding came from.

    Returns
    -------
    dict with:
      * ``finding`` — the complete, untouched finding record (all fields:
        description, cwe, paths, code_locations, fix guidance, mitigations,
        taint flow, classification, cvss, ...).
      * ``scan``    — minimal run context (scan id, repo, commit) for provenance.
    """
    run = report.get("run") or {}
    return {
        "finding": finding,
        "scan": {
            "scan_id": report.get("scan_id"),
            "run": run,
            "repo_id": run.get("repo_id"),
            "commit_sha": run.get("commit_sha"),
            "total": report.get("total"),
        },
    }
