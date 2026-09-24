"""Parse a vuln-scanner JSON run into findings the fix pipeline can act on.

This is the scanner's native output (``report-release-<version>.json``). Unlike
the XML reports it carries no patch — only a description of the defect, the
tainted code locations, and a prose fix recommendation. The pipeline generates
the patch from that (see :mod:`patch_generator.fixgen`).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .vulnreport import CodeLocation, Finding, FixGuidance, ReportError

# "panos-release-12.2.3" / "release-12.2.3" / "12.2.3" all yield 12.2.3.
VERSION_IN_REPO_ID = re.compile(r"(\d+\.\d+\.\d+)")


def _version_from_run(run: dict, explicit: str | None) -> str:
    if explicit:
        return explicit
    match = VERSION_IN_REPO_ID.search(str(run.get("repo_id", "")))
    if match:
        return match.group(1)
    raise ReportError(
        "could not tell which release this report is for: run.repo_id is "
        f"'{run.get('repo_id')}'. Pass --version explicitly."
    )


def _locations(path: dict) -> list[CodeLocation]:
    out: list[CodeLocation] = []
    for loc in path.get("code_locations") or []:
        if not loc.get("file_path"):
            continue
        out.append(
            CodeLocation(
                file=loc["file_path"],
                start_line=int(loc.get("start_line") or 0),
                end_line=int(loc.get("end_line") or 0),
                label=loc.get("label", ""),
                snippet=loc.get("snippet", ""),
            )
        )
    return out


def _reproduction_steps(path: dict) -> list[str]:
    """Flatten the reproduction block into ordered, readable steps."""
    repro = path.get("reproduction") or {}
    out: list[str] = []
    env = repro.get("environment") or {}
    if env:
        bits = [f"{k}={v}" for k, v in env.items() if v]
        if bits:
            out.append("environment: " + ", ".join(bits))
    for key in ("configuration_steps", "steps"):
        for step in repro.get(key) or []:
            action = step.get("action") or ""
            if not action:
                continue
            line = f"{step.get('step', '?')}. {action}"
            if step.get("expected_result"):
                line += f"  -> expected: {step['expected_result']}"
            out.append(line)
    return out


def _exploitability(path: dict) -> tuple[str, str]:
    """(attack path, reachability) from the exploitability block."""
    exp = path.get("exploitability") or {}
    decomposition = exp.get("finding_decomposition") or {}
    reach = ((exp.get("guided_mapping") or {}).get("reachability") or {})
    return (
        decomposition.get("attack_path") or "",
        " ".join(x for x in (reach.get("assessment"), reach.get("evidence")) if x),
    )


def _guidance(path: dict, raw: dict | None = None) -> FixGuidance:
    raw = raw or {}
    rec = path.get("fix_recommendation") or {}
    locations = _locations(path)
    for loc in rec.get("locations") or []:
        if loc.get("file_path") and not any(
            c.file == loc["file_path"] and c.start_line == int(loc.get("start_line") or 0)
            for c in locations
        ):
            locations.append(
                CodeLocation(
                    file=loc["file_path"],
                    start_line=int(loc.get("start_line") or 0),
                    end_line=int(loc.get("end_line") or 0),
                    label="fix recommendation",
                    snippet=loc.get("snippet", ""),
                )
            )
    root = raw.get("root_cause") or {}
    attack_path, reachability = _exploitability(path)
    cvss = (path.get("cvss") or [{}])[0].get("vector") or raw.get("cvss_vector") or ""

    return FixGuidance(
        recommendation=(rec.get("description") or "").strip(),
        locations=locations,
        root_cause=" ".join(
            x for x in (
                (root.get("description") or "").strip(),
                f"[{root.get('vulnerability_class')}/{root.get('subcategory')}]"
                if root.get("vulnerability_class") else "",
            ) if x
        ),
        preconditions=[p for p in (path.get("preconditions") or []) if p],
        exploit_requirements={
            k: v for k, v in (path.get("exploit_requirements") or {}).items() if v
        },
        reproduction_steps=_reproduction_steps(path),
        attack_path=attack_path,
        reachability=reachability,
        cvss_vector=cvss,
        verdict=" ".join(
            x for x in (
                raw.get("classification_verdict") or "",
                f"({raw.get('classification_confidence')} confidence)"
                if raw.get("classification_confidence") else "",
            ) if x
        ),
        taint_steps=[
            f"{s.get('step', '?')}. [{s.get('code_location_label', '')}] {s.get('description', '')}".strip()
            for s in (path.get("origin_to_defect") or [])
        ],
        mitigations=[
            f"{m.get('category', '')}: {m.get('description', '')}".strip(": ")
            for m in (path.get("mitigations") or [])
        ],
    )


def _defect_location(guidance: FixGuidance) -> CodeLocation:
    """The location to patch: the labelled defect, else the first one given."""
    for wanted in ("defect", "fix recommendation"):
        for loc in guidance.locations:
            if loc.label == wanted:
                return loc
    if guidance.locations:
        return guidance.locations[0]
    raise ReportError("finding names no code location, so there is nothing to patch.")


def _to_finding(raw: dict, version: str) -> Finding:
    paths = raw.get("paths") or [{}]
    path = paths[0]
    guidance = _guidance(path, raw)
    defect = _defect_location(guidance)
    cwe = raw.get("cwe") or {}

    return Finding(
        finding_id=raw.get("id") or "",
        title=raw.get("title") or raw.get("id") or "",
        version=version,
        file=defect.file,
        # JSON findings are line-scoped, not function-scoped; the generator
        # reads the surrounding code to work out what it is changing.
        function=f"{Path(defect.file).name}:{defect.start_line}" if defect.start_line else Path(defect.file).name,
        diff="",  # generated, not supplied
        cve=raw.get("cve_id") or "",
        cwe=cwe.get("id", ""),
        cwe_name=cwe.get("name", ""),
        severity=(path.get("severity") or "").lower(),
        line=str(defect.start_line or ""),
        description=(raw.get("description") or "").strip(),
        impact=(raw.get("classification_rationale") or "").strip(),
        guidance=guidance,
    )


def finding_from_record(
    record: dict,
    *,
    run: dict | None = None,
    version: str | None = None,
) -> Finding:
    """Build a Finding from a finding record already held in memory.

    The pipeline runner receives the selected finding from the scan phase as a
    dict rather than a file, so it needs the same mapping ``parse_json_report``
    applies without going back to disk.

    Args:
        record: one finding, exactly as it appears in a report's ``findings``.
        run: the report's ``run`` block, used to infer the release.
        version: overrides the release inferred from ``run``.

    Raises:
        ReportError: if the release cannot be determined, or the record names
            no code location to patch.
    """
    if not isinstance(record, dict) or not record.get("id"):
        raise ReportError("finding record is empty or has no id.")
    return _to_finding(record, _version_from_run(run or {}, version))


def parse_json_report(
    path: str | Path,
    *,
    finding_id: str | None = None,
    version: str | None = None,
) -> Finding:
    """Return one finding from a scanner JSON run.

    Args:
        finding_id: the finding's ``id``; required when the run holds several.
        version: overrides the release inferred from ``run.repo_id``.

    Raises:
        ReportError: if the file is unreadable, holds no findings, or the
            requested finding is absent or unusable.
    """
    path = Path(path).expanduser().resolve()
    if not path.is_file():
        raise ReportError(f"report not found: '{path}'.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ReportError(f"'{path}' is not valid JSON: {exc}") from exc

    findings = data.get("findings") or data.get("new") or []
    if not findings:
        raise ReportError(f"'{path}' contains no findings.")

    resolved_version = _version_from_run(data.get("run") or {}, version)

    if finding_id:
        for raw in findings:
            if raw.get("id") == finding_id:
                return _to_finding(raw, resolved_version)
        known = ", ".join(sorted({f.get("id", "?") for f in findings}))
        raise ReportError(f"no finding with id '{finding_id}'. Present: {known}.")

    if len(findings) > 1:
        known = ", ".join(sorted({f.get("id", "?") for f in findings})[:8])
        raise ReportError(
            f"report holds {len(findings)} findings; pick one with --finding-id. "
            f"For example: {known} …"
        )
    return _to_finding(findings[0], resolved_version)


def list_findings(path: str | Path) -> list[tuple[str, str]]:
    """``(id, title)`` for every finding, for ``--list-findings``."""
    data = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
    return [(f.get("id", "?"), f.get("title", "")) for f in (data.get("findings") or [])]
