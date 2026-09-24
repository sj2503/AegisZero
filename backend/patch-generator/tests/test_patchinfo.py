"""Tests for patchinfo.py generation across the three patch types."""

from __future__ import annotations

import pytest

from patch_generator.patchinfo import PatchInfoError, build_patch_info
from patch_generator.vulnreport import Finding, PatchMetadata


def finding(**overrides) -> Finding:
    base = dict(
        cwe="CWE-787",
        cwe_name="Out-of-bounds Write",
        finding_id="AEGIS-2026-0042",
        title="Unbounded memcpy in pan_gp_fillin_log",
        version="12.1.2",
        file="src/libs/mp/sslvpn/src/sslvpn_callback.c",
        function="pan_gp_fillin_log",
        diff="",
        tracking_id="PAN-288869",
    )
    return Finding(**{**base, **overrides})


def rendered_dict(info) -> dict:
    """Render to source and exec it, proving the output is valid Python."""
    namespace: dict = {}
    exec(info.render(), namespace)
    return namespace["patchinfo"]


# -- hot (the default) -------------------------------------------------------


def test_hot_is_the_default_patch_type():
    assert build_patch_info(finding()).patch_type == "hot"


def test_hot_has_the_reference_shape_and_fixed_fields():
    """Key set, order and the non-prose fields match the reference patchinfo."""
    info = rendered_dict(build_patch_info(finding()))
    assert list(info) == [
        "description", "impacts", "base", "baserole",
        "apply-message", "revert-message", "publish",
    ]
    assert info["base"] is None
    assert info["baserole"] == "releng"
    assert info["apply-message"] == "System Refresh, you will be logged out"
    assert info["revert-message"] == "System Refresh, you will be logged out"
    assert info["publish"] == {"PatchType": "hot"}


def test_the_description_keeps_the_house_prefix_then_says_what_changed():
    info = rendered_dict(build_patch_info(
        finding(), fix_summary="replaces shell_exec() with native gmdate() handling"
    ))
    assert info["description"].startswith("This is patch for 12.1.2 - PAN-288869")
    assert "replaces shell_exec() with native gmdate() handling" in info["description"]


def test_the_description_falls_back_to_the_title_without_a_summary():
    info = rendered_dict(build_patch_info(finding()))
    assert finding().title in info["description"]


def test_a_long_summary_is_trimmed_on_a_word_boundary():
    info = rendered_dict(build_patch_info(finding(), fix_summary="word " * 80))
    assert len(info["description"]) < 300
    assert info["description"].endswith("…")


def test_impacts_name_the_subsystem_the_files_and_the_defect():
    info = rendered_dict(build_patch_info(
        finding(), changed_files=["src/mgmt/ui/htdocs/php/include/PredefinedPDF.php"]
    ))
    assert info["impacts"][0] == (
        "Management web interface: src/mgmt/ui/htdocs/php/include/PredefinedPDF.php"
    )
    assert any(i.startswith("Fixes CWE-787 (Out-of-bounds Write)") for i in info["impacts"])
    assert info["impacts"][-1] == "Tracked as PAN-288869"


def test_impacts_group_files_by_subsystem():
    info = rendered_dict(build_patch_info(finding(), changed_files=[
        "src/mgmt/ui/htdocs/js/a.js", "src/mgmt/ui/htdocs/js/b.js", "src/libs/dp/c.c",
    ]))
    assert "Management web interface: src/mgmt/ui/htdocs/js/a.js, src/mgmt/ui/htdocs/js/b.js" in info["impacts"]
    assert "Dataplane: src/libs/dp/c.c" in info["impacts"]


def test_patchinfo_py_is_never_listed_as_an_impact():
    info = rendered_dict(build_patch_info(
        finding(), changed_files=["src/mgmt/ui/x.js", "patchinfo.py"]
    ))
    assert not any("patchinfo.py" in i for i in info["impacts"])


@pytest.mark.parametrize(
    "path,expected",
    [
        ("src/mgmt/ui/htdocs/js/a.js", "Management web interface"),
        ("src/mgmt/apps/x/y.c", "Management plane"),
        ("src/libs/mp/sslvpn/s.c", "Management plane"),
        ("src/libs/dp/pktlog/p.c", "Dataplane"),
        ("src/sys/platform/x.c", "System platform"),
        ("somewhere/else.c", "PAN-OS"),
    ],
)
def test_the_subsystem_is_derived_from_the_path(path, expected):
    from patch_generator.patchinfo import component_for

    assert component_for(path) == expected


def test_hot_omits_action_lists_entirely():
    info = rendered_dict(build_patch_info(finding()))
    assert "actions" not in info
    assert "revert-actions" not in info
    assert "reboot" not in info


def test_hot_needs_no_actions():
    build_patch_info(finding(), patch_type="hot")  # must not raise


# -- warm --------------------------------------------------------------------


def test_warm_requires_explicit_actions():
    # A daemon restart is never guessed from the source path.
    with pytest.raises(PatchInfoError, match="never guessed"):
        build_patch_info(finding(), patch_type="warm")


def test_warm_carries_actions_and_derives_the_message():
    info = rendered_dict(
        build_patch_info(finding(), patch_type="warm", actions=["masterd configd restart"])
    )
    assert info["actions"] == ["masterd configd restart"]
    # A revert restarts whatever the apply restarted, unless told otherwise.
    assert info["revert-actions"] == ["masterd configd restart"]
    assert info["apply-message"] == "configd daemons will be restarted, you will be logged out"
    assert info["publish"]["PatchType"] == "warm"
    assert "reboot" not in info


def test_warm_revert_actions_can_differ():
    info = rendered_dict(
        build_patch_info(
            finding(),
            patch_type="warm",
            actions=["masterd configd restart"],
            revert_actions=["masterd mgmtsrvr restart"],
        )
    )
    assert info["revert-actions"] == ["masterd mgmtsrvr restart"]


# -- cold --------------------------------------------------------------------


def test_cold_sets_reboot_and_drops_actions():
    info = rendered_dict(
        build_patch_info(finding(), patch_type="cold", actions=["masterd configd restart"])
    )
    assert info["reboot"] == "yes"
    assert "actions" not in info
    assert "revert-actions" not in info
    assert info["publish"]["PatchType"] == "cold"
    assert "reboot" in info["apply-message"].lower() or "reboot" in info["apply-message"]


# -- precedence and validation -----------------------------------------------


def test_report_metadata_is_used_when_present():
    meta = PatchMetadata(
        patch_type="warm",
        baserole="devel",
        actions=["masterd websrvr restart"],
        apply_message="custom apply",
        impacts=["Web interface"],
        description="from the report",
    )
    info = rendered_dict(build_patch_info(finding(patch=meta)))
    assert info["description"] == "from the report"
    assert info["impacts"] == ["Web interface"]
    assert info["baserole"] == "devel"
    assert info["apply-message"] == "custom apply"


def test_cli_arguments_beat_report_metadata():
    meta = PatchMetadata(patch_type="warm", actions=["masterd websrvr restart"])
    info = rendered_dict(
        build_patch_info(finding(patch=meta), patch_type="hot", description="cli wins")
    )
    assert info["publish"]["PatchType"] == "hot"
    assert info["description"] == "cli wins"


def test_base_is_always_none_for_jenkins():
    assert rendered_dict(build_patch_info(finding()))["base"] is None


def test_label_falls_back_from_tracking_id_to_cve_to_finding_id():
    assert "PAN-288869" in build_patch_info(finding()).description
    assert "CVE-1" in build_patch_info(finding(tracking_id="", cve="CVE-1")).description
    assert "AEGIS-2026-0042" in build_patch_info(finding(tracking_id="", cve="")).description


def test_unknown_patch_type_is_rejected():
    with pytest.raises(PatchInfoError, match="unknown patch type"):
        build_patch_info(finding(), patch_type="lukewarm")


def test_unknown_baserole_is_rejected():
    with pytest.raises(PatchInfoError, match="unknown baserole"):
        build_patch_info(finding(), baserole="intern")


def test_quotes_in_text_are_escaped():
    info = rendered_dict(build_patch_info(finding(), description='has "quotes" in it'))
    assert info["description"] == 'has "quotes" in it'


@pytest.mark.parametrize(
    "name,expected",
    [
        ("Improper Neutralization of Special Elements used in an OS Command ('OS Command Injection')",
         "(OS Command Injection)"),
        ("Improper Neutralization of Input During Web Page Generation (Cross-site Scripting)",
         "(Cross-site Scripting)"),
        ("Out-of-bounds Write", "(Out-of-bounds Write)"),
        ("", ""),
    ],
)
def test_cwe_names_are_shortened_to_their_alias(name, expected):
    from patch_generator.patchinfo import _short_cwe

    assert _short_cwe(name) == expected


def test_an_alias_less_long_cwe_name_is_truncated():
    from patch_generator.patchinfo import _short_cwe

    out = _short_cwe("A " + "very " * 40 + "long name")
    assert len(out) < 70 and out.endswith("…)")
