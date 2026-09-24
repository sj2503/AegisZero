"""Tests for reading the scanner's native JSON run format."""

from __future__ import annotations

import json

import pytest

from patch_generator.jsonreport import list_findings, parse_json_report
from patch_generator.vulnreport import ReportError

FINDING = {
    "id": "shell-exec-xml-injection",
    "title": "OS Command Injection via XML Node Values in shell_exec",
    "description": "XML node values flow into shell_exec without sanitisation.",
    "cve_id": None,
    "classification_rationale": "Confirmed taint flow into shell_exec.",
    "cwe": {"id": "CWE-78", "name": "OS Command Injection"},
    "paths": [
        {
            "severity": "high",
            "origin_to_defect": [
                {"step": 1, "description": "Attacker supplies XML.", "code_location_label": "origin"},
                {"step": 3, "description": "Passed to shell_exec.", "code_location_label": "defect"},
            ],
            "code_locations": [
                {"label": "taint propagation", "file_path": "php/A.php", "start_line": 256, "end_line": 261},
                {"label": "defect", "file_path": "php/A.php", "start_line": 262, "end_line": 262},
            ],
            "fix_recommendation": {
                "description": "Avoid shell_exec entirely.",
                "locations": [{"file_path": "php/A.php", "start_line": 262, "end_line": 262}],
            },
            "mitigations": [{"category": "Input validation", "description": "Whitelist the value."}],
        }
    ],
}


def write(tmp_path, **over):
    doc = {"run": {"repo_id": "panos-release-12.2.3"}, "findings": [FINDING]}
    doc.update(over)
    p = tmp_path / "report.json"
    p.write_text(json.dumps(doc))
    return p


def test_maps_a_finding_onto_the_pipeline_shape(tmp_path):
    f = parse_json_report(write(tmp_path))
    assert f.finding_id == "shell-exec-xml-injection"
    assert f.file == "php/A.php"
    assert f.cwe == "CWE-78"
    assert f.severity == "high"
    assert f.line == "262"


def test_the_release_is_taken_from_the_run(tmp_path):
    assert parse_json_report(write(tmp_path)).version == "12.2.3"


def test_the_release_can_be_overridden(tmp_path):
    assert parse_json_report(write(tmp_path), version="12.2.5").version == "12.2.5"


def test_an_unparseable_repo_id_is_reported(tmp_path):
    p = write(tmp_path, run={"repo_id": "panos-main"})
    with pytest.raises(ReportError, match="could not tell which release"):
        parse_json_report(p)


def test_a_json_finding_needs_a_generated_fix(tmp_path):
    f = parse_json_report(write(tmp_path))
    assert f.needs_generated_fix
    assert f.diff == ""


def test_the_defect_location_is_preferred_over_the_taint_step(tmp_path):
    # Both are in the file; the patch belongs at the defect.
    assert parse_json_report(write(tmp_path)).line == "262"


def test_guidance_is_carried_through_for_the_generator(tmp_path):
    g = parse_json_report(write(tmp_path)).guidance
    assert g.recommendation == "Avoid shell_exec entirely."
    assert len(g.taint_steps) == 2 and "shell_exec" in g.taint_steps[1]
    assert g.mitigations == ["Input validation: Whitelist the value."]
    assert {loc.label for loc in g.locations} >= {"defect", "taint propagation"}


def test_picking_one_finding_out_of_several(tmp_path):
    other = {**FINDING, "id": "other-finding"}
    p = write(tmp_path, findings=[FINDING, other])
    assert parse_json_report(p, finding_id="other-finding").finding_id == "other-finding"
    with pytest.raises(ReportError, match="pick one with --finding-id"):
        parse_json_report(p)
    with pytest.raises(ReportError, match="no finding with id"):
        parse_json_report(p, finding_id="nope")


def test_an_empty_or_broken_report_is_reported(tmp_path):
    empty = tmp_path / "empty.json"
    empty.write_text('{"run": {"repo_id": "panos-release-12.2.3"}, "findings": []}')
    with pytest.raises(ReportError, match="contains no findings"):
        parse_json_report(empty)

    broken = tmp_path / "broken.json"
    broken.write_text("{not json")
    with pytest.raises(ReportError, match="not valid JSON"):
        parse_json_report(broken)

    with pytest.raises(ReportError, match="report not found"):
        parse_json_report(tmp_path / "absent.json")


def test_list_findings_enumerates(tmp_path):
    assert list_findings(write(tmp_path)) == [
        ("shell-exec-xml-injection", "OS Command Injection via XML Node Values in shell_exec")
    ]


def test_the_real_report_parses():
    """Parse genuine scanner output, not just the synthetic fixtures above.

    The checked-in sample is a verbatim slice of a real nightly run, so this
    still exercises the parser against fields the scanner actually emits.
    """
    import pathlib

    real = (
        pathlib.Path(__file__).resolve().parents[2]
        / "vuln-scanner/samples/report-release-12.2.3-shell-exec-xml-injection.json"
    )
    if not real.is_file():
        pytest.skip("sample report not present")
    f = parse_json_report(real)
    assert f.version == "12.2.3"
    assert f.file == "src/mgmt/ui/htdocs/php/include/PredefinedPDF.php"
    assert f.needs_generated_fix


def test_the_single_finding_sample_needs_no_finding_id():
    """A one-finding report is unambiguous, so --finding-id is not required."""
    import pathlib

    single = (
        pathlib.Path(__file__).resolve().parents[2]
        / "vuln-scanner/samples/report-release-12.2.3-shell-exec-xml-injection.json"
    )
    if not single.is_file():
        pytest.skip("single-finding sample not present")

    f = parse_json_report(single)  # no finding_id
    assert f.finding_id == "shell-exec-xml-injection"
    assert f.version == "12.2.3"
    # The guidance the generator relies on must survive the extraction.
    assert f.guidance.taint_steps and f.guidance.preconditions
    assert f.guidance.exploit_requirements and f.guidance.recommendation


# -- in-memory records (what the pipeline runner receives) --------------------


def test_a_finding_record_can_be_mapped_without_a_file():
    """The runner gets the finding as a dict from the scan phase, not a path."""
    from patch_generator.jsonreport import finding_from_record

    f = finding_from_record(FINDING, run={"repo_id": "panos-release-12.2.3"})
    assert f.finding_id == "shell-exec-xml-injection"
    assert f.version == "12.2.3"
    assert f.file == "php/A.php"
    assert f.guidance.taint_steps


def test_the_record_path_and_the_file_path_agree(tmp_path):
    """Same record, same Finding, whichever way it arrives."""
    from patch_generator.jsonreport import finding_from_record

    from_file = parse_json_report(write(tmp_path))
    from_record = finding_from_record(FINDING, run={"repo_id": "panos-release-12.2.3"})
    assert from_record == from_file


def test_an_explicit_version_overrides_the_run():
    from patch_generator.jsonreport import finding_from_record

    f = finding_from_record(FINDING, run={"repo_id": "panos-main"}, version="12.2.5")
    assert f.version == "12.2.5"


def test_an_empty_record_is_rejected():
    from patch_generator.jsonreport import finding_from_record

    with pytest.raises(ReportError, match="no id"):
        finding_from_record({}, run={"repo_id": "panos-release-12.2.3"})
