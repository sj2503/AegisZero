"""End-to-end tests for the fix pipeline, against a throwaway git repository."""

from __future__ import annotations

import re
import subprocess
import textwrap

import pytest

from patch_generator.patchinfo import PatchInfoError
from patch_generator.vulnfix import FixError, apply_fix, diff_targets, resolve_ref
from patch_generator.vulnreport import ReportError, parse_single_finding

ORIGINAL_C = """\
#include <string.h>

void demo(const char *in)
{
    char buf[64];
    strcpy(buf, in);
}
"""

PATCH = """\
diff --git a/src/demo.c b/src/demo.c
--- a/src/demo.c
+++ b/src/demo.c
@@ -1,7 +1,7 @@
 #include <string.h>
 
 void demo(const char *in)
 {
     char buf[64];
-    strcpy(buf, in);
+    strlcpy(buf, in, sizeof(buf));
 }
"""


def apply_report_fix(*args, **kwargs):
    """apply_fix pinned to the report's own patch.

    Generation is the default in production; these tests are about the pipeline
    around it, so they opt out and supply the diff themselves.
    """
    kwargs.setdefault("use_report_patch", True)
    kwargs.setdefault("push", False)   # throwaway repos have no remote
    return apply_fix(*args, **kwargs)


def _git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def repo(tmp_path):
    """A tiny git repo tagged 12.2.2, standing in for the PAN-OS clone."""
    root = tmp_path / "panos"
    (root / "src").mkdir(parents=True)
    (root / "src" / "demo.c").write_text(ORIGINAL_C)
    _git(root.parent, "init", "-q", "-b", "main", str(root))
    _git(root, "config", "user.email", "test@example.com")
    _git(root, "config", "user.name", "Test")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "initial")
    _git(root, "tag", "12.2.2")
    # Move main on, so the fix must branch from the tag and not from HEAD.
    (root / "src" / "demo.c").write_text(ORIGINAL_C + "\n/* later work on main */\n")
    _git(root, "commit", "-qam", "later")
    return root


REPORT_TEMPLATE = """\
<?xml version="1.0" encoding="UTF-8"?>
<vulnerability-report schema-version="1.0">
  <finding id="AEGIS-TEST-1">
    <title>Unbounded copy in demo</title>
    <tracking-id>PAN-111111</tracking-id>
    <affected><version>@VERSION@</version></affected>
    <location>
      <file>src/demo.c</file>
      <function name="demo"/>
      <vulnerable-line>6</vulnerable-line>
    </location>
    <remediation>@EXTRA@
      <patch format="unified-diff"><![CDATA[
@PATCH@]]></patch>
    </remediation>
  </finding>
</vulnerability-report>
"""


def write_report(tmp_path, *, version="12.2.2", patch=PATCH, extra="", name="report.xml"):
    """Write a report. Placeholders are substituted, never f-string indented:
    the patch body sits at column 0, which would defeat textwrap.dedent and
    leave the XML declaration indented."""
    path = tmp_path / name
    path.write_text(
        REPORT_TEMPLATE.replace("@VERSION@", version)
        .replace("@EXTRA@", extra)
        .replace("@PATCH@", patch)
    )
    return path


@pytest.fixture
def finding(tmp_path):
    return parse_single_finding(write_report(tmp_path))


# -- the happy path ----------------------------------------------------------


def test_pipeline_branches_from_the_tag_and_applies_the_patch(repo, finding, tmp_path):
    result = apply_report_fix(finding, repo, worktree_dir=tmp_path / "wt")

    assert result.version == "12.2.2"
    # fix/<finding>-<version>-<YYYYmmdd-HHMMSS>
    assert re.fullmatch(r"fix/AEGIS-TEST-1-12\.2\.2-\d{8}-\d{6}", result.branch), result.branch
    assert result.base_commit == resolve_ref(repo, "12.2.2")[1]

    patched = (result.worktree / "src" / "demo.c").read_text()
    assert "strlcpy(buf, in, sizeof(buf));" in patched
    assert "strcpy(buf, in);" not in patched
    # Branched from the tag, so main's later commit must not be present.
    assert "later work on main" not in patched


def test_patchinfo_is_written_and_is_valid_python(repo, finding, tmp_path):
    result = apply_report_fix(finding, repo, worktree_dir=tmp_path / "wt")
    source = (result.worktree / "pkg/pandb_source/patchinfo.py").read_text()
    namespace: dict = {}
    exec(source, namespace)
    info = namespace["patchinfo"]
    assert info["publish"]["PatchType"] == "hot"
    assert info["description"].startswith("This is patch for 12.2.2 - PAN-111111")
    assert info["impacts"][-1] == "Tracked as PAN-111111"
    assert any("src/demo.c" in i for i in info["impacts"])
    assert info["base"] is None


def test_the_change_is_committed_on_the_branch(repo, finding, tmp_path):
    result = apply_report_fix(finding, repo, worktree_dir=tmp_path / "wt")
    assert result.commit
    assert _git(result.worktree, "status", "--porcelain").strip() == ""
    subject = _git(result.worktree, "log", "-1", "--format=%s").strip()
    # The PAN-OS repo requires a JIRA key or [NO-JIRA] in the subject.
    assert subject.startswith("[NO-JIRA] "), subject
    assert "Unbounded copy in demo" in subject
    # the finding id moves into the body, it is not lost
    body = _git(result.worktree, "log", "-1", "--format=%b")
    assert "AEGIS-TEST-1" in body


def test_returned_diff_covers_both_files(repo, finding, tmp_path):
    result = apply_report_fix(finding, repo, worktree_dir=tmp_path / "wt")
    assert "src/demo.c" in result.diff
    assert "patchinfo.py" in result.diff
    assert "+    strlcpy(buf, in, sizeof(buf));" in result.diff
    assert set(result.changed_files) == {"src/demo.c", "pkg/pandb_source/patchinfo.py"}


def test_callers_working_tree_is_untouched(repo, finding, tmp_path):
    before_head = _git(repo, "rev-parse", "HEAD").strip()
    apply_report_fix(finding, repo, worktree_dir=tmp_path / "wt")
    assert _git(repo, "rev-parse", "HEAD").strip() == before_head
    assert _git(repo, "rev-parse", "--abbrev-ref", "HEAD").strip() == "main"
    assert "later work on main" in (repo / "src" / "demo.c").read_text()


def test_branch_is_created_in_the_shared_clone(repo, finding, tmp_path):
    result = apply_report_fix(finding, repo, worktree_dir=tmp_path / "wt")
    assert result.branch in _git(repo, "branch", "--list", result.branch)


# -- options -----------------------------------------------------------------


def test_no_commit_leaves_the_work_staged(repo, finding, tmp_path):
    result = apply_report_fix(finding, repo, worktree_dir=tmp_path / "wt", commit=False)
    assert result.commit == ""
    assert _git(result.worktree, "status", "--porcelain").strip() != ""
    assert "strlcpy" in result.diff


def test_patchinfo_defaults_into_the_pandb_source_package(repo, finding, tmp_path):
    """The patch build reads it from pkg/pandb_source, not the repo root."""
    from patch_generator.vulnfix import DEFAULT_PATCHINFO_PATH

    assert DEFAULT_PATCHINFO_PATH == "pkg/pandb_source/patchinfo.py"
    result = apply_report_fix(finding, repo, worktree_dir=tmp_path / "wt")
    assert result.patchinfo_path == "pkg/pandb_source/patchinfo.py"
    assert (result.worktree / "pkg" / "pandb_source" / "patchinfo.py").is_file()
    # and it is in the commit, not just on disk
    assert "pkg/pandb_source/patchinfo.py" in result.changed_files


def test_a_subdirectory_patchinfo_survives_the_sparse_checkout(repo, finding, tmp_path):
    """Regression: cone mode rejected `git add` for a path outside the cone."""
    result = apply_report_fix(finding, repo, worktree_dir=tmp_path / "wt")
    staged = _git(result.worktree, "show", "--stat", "--format=", "HEAD")
    assert "pkg/pandb_source/patchinfo.py" in staged


def test_patchinfo_path_is_configurable(repo, finding, tmp_path):
    result = apply_report_fix(
        finding, repo, worktree_dir=tmp_path / "wt", patchinfo_path="pkg/patchinfo.py"
    )
    assert (result.worktree / "pkg" / "patchinfo.py").is_file()
    assert result.patchinfo_path == "pkg/patchinfo.py"


def test_patchinfo_path_cannot_escape_the_repo(repo, finding, tmp_path):
    with pytest.raises(FixError, match="must be relative"):
        apply_report_fix(finding, repo, worktree_dir=tmp_path / "wt", patchinfo_path="../evil.py")


def test_custom_branch_name(repo, finding, tmp_path):
    result = apply_report_fix(finding, repo, worktree_dir=tmp_path / "wt", branch="hotfix/demo")
    assert result.branch == "hotfix/demo"


def test_warm_patch_without_actions_fails_before_touching_the_repo(repo, finding, tmp_path):
    with pytest.raises(PatchInfoError, match="never guessed"):
        apply_report_fix(finding, repo, worktree_dir=tmp_path / "wt", patch_type="warm")
    # Nothing was created.
    assert not (tmp_path / "wt").exists()
    assert _git(repo, "branch", "--list", "fix/AEGIS-TEST-1-12.2.2").strip() == ""


# -- failure handling --------------------------------------------------------


def test_unknown_version_is_reported_clearly(repo, tmp_path):
    finding = parse_single_finding(write_report(tmp_path, version="99.9.9"))
    with pytest.raises(FixError, match="not a ref"):
        apply_report_fix(finding, repo, worktree_dir=tmp_path / "wt")


def test_a_patch_that_does_not_apply_leaves_nothing_behind(repo, tmp_path):
    bad = PATCH.replace("char buf[64];", "char buf[128];")
    finding = parse_single_finding(write_report(tmp_path, patch=bad))
    with pytest.raises(FixError, match="does not apply"):
        apply_report_fix(finding, repo, worktree_dir=tmp_path / "wt")
    # No half-built branch and no stray worktree.
    assert _git(repo, "branch", "--list", "fix/AEGIS-TEST-1-12.2.2").strip() == ""
    assert not (tmp_path / "wt").exists()


def test_existing_branch_is_refused_then_replaced_with_force(repo, finding, tmp_path):
    # An explicit name, since the default now carries a timestamp and two runs
    # would never collide on their own.
    name = "fix/collides"
    apply_report_fix(finding, repo, worktree_dir=tmp_path / "wt1", branch=name)
    with pytest.raises(FixError, match="already exists"):
        apply_report_fix(finding, repo, worktree_dir=tmp_path / "wt2", branch=name)
    result = apply_report_fix(finding, repo, worktree_dir=tmp_path / "wt2", branch=name, force=True)
    assert result.commit


def test_non_git_directory_is_rejected(tmp_path, finding):
    plain = tmp_path / "plain"
    plain.mkdir()
    with pytest.raises(FixError, match="not a git repository"):
        apply_report_fix(finding, plain, worktree_dir=tmp_path / "wt")


def test_version_mismatch_with_the_pinned_commit_warns(repo, tmp_path):
    report = write_report(tmp_path)
    text = report.read_text().replace(
        "<affected><version>12.2.2</version></affected>",
        "<affected><version>12.2.2</version><commit>deadbeefdeadbeef</commit></affected>",
    )
    report.write_text(text)
    result = apply_report_fix(parse_single_finding(report), repo, worktree_dir=tmp_path / "wt")
    assert any("deadbeefdead" in w for w in result.warnings)


# -- helpers -----------------------------------------------------------------


def test_diff_targets_reads_the_b_side_paths():
    assert diff_targets(PATCH) == ["src/demo.c"]


def test_resolve_ref_accepts_a_v_prefixed_tag(repo):
    _git(repo, "tag", "v13.0.0")
    ref, sha = resolve_ref(repo, "13.0.0")
    assert ref == "v13.0.0" and sha


def test_report_with_no_findings_is_rejected(tmp_path):
    path = tmp_path / "empty.xml"
    path.write_text('<?xml version="1.0"?><vulnerability-report/>')
    with pytest.raises(ReportError, match="no <finding>"):
        parse_single_finding(path)


# -- diff fidelity -----------------------------------------------------------


BLANK_TAIL_PATCH = """\
diff --git a/src/demo.c b/src/demo.c
--- a/src/demo.c
+++ b/src/demo.c
@@ -1,7 +1,7 @@
 #include <string.h>
 
 void demo(const char *in)
 {
     char buf[64];
-    strcpy(buf, in);
+    strlcpy(buf, in, sizeof(buf));
 }
 
"""


def test_a_trailing_blank_context_line_survives_parsing(repo, tmp_path):
    """The last line of a diff can be context for a blank source line.

    In unified-diff format that line is a single space. A plain .strip() on the
    CDATA removes it, leaving a hunk one line shorter than its header promises,
    which git rejects.
    """
    (repo / "src" / "demo.c").write_text(ORIGINAL_C + "\n")
    _git(repo, "commit", "-qam", "trailing blank line")
    _git(repo, "tag", "-f", "12.2.2")

    finding = parse_single_finding(
        write_report(tmp_path, patch=BLANK_TAIL_PATCH, name="blank.xml")
    )
    assert finding.diff.split("\n")[-2] == " ", "the trailing context line was stripped"

    result = apply_report_fix(finding, repo, worktree_dir=tmp_path / "wt")
    assert "strlcpy(buf, in, sizeof(buf));" in (result.worktree / "src" / "demo.c").read_text()


def test_crlf_sources_are_a_known_limitation(tmp_path):
    """XML normalises CR to LF, so a CRLF file's patch cannot round-trip.

    This is XML line-ending normalisation, not something the parser chooses:
    literal CRLF in CDATA and the &#13; character reference are both flattened.
    A report for a CRLF source therefore has to be produced as LF and applied
    with whitespace-insensitive matching, which this pipeline does not do.
    """
    crlf_patch = PATCH.replace("\n", "\r\n")
    finding = parse_single_finding(write_report(tmp_path, patch=crlf_patch, name="crlf.xml"))
    assert "\r" not in finding.diff


# -- stage reporting ---------------------------------------------------------


def test_every_stage_is_reported_started_then_finished(repo, finding, tmp_path):
    from patch_generator.vulnfix import STAGE_NAMES

    events = []
    apply_report_fix(finding, repo, worktree_dir=tmp_path / "wt", on_stage=events.append)

    # Stage 1 ("parse report") happens in the CLI, before the pipeline runs.
    pipeline_stages = list(STAGE_NAMES[1:])
    assert [e.name for e in events if e.status == "started"] == pipeline_stages
    assert [e.name for e in events if e.status == "finished"] == pipeline_stages
    assert not [e for e in events if e.status == "failed"]


def test_stage_events_carry_position_and_detail(repo, finding, tmp_path):
    from patch_generator.vulnfix import STAGE_NAMES

    events = []
    apply_report_fix(finding, repo, worktree_dir=tmp_path / "wt", on_stage=events.append)

    done = {e.name: e for e in events if e.status == "finished"}
    assert done["resolve version"].detail.startswith("12.2.2 -> 12.2.2 @ ")
    assert "PatchType=hot" in done["write patchinfo.py"].detail
    assert "src/demo.c" in done["apply patch"].detail
    assert done["push branch"].index == len(STAGE_NAMES)
    assert all(e.total == len(STAGE_NAMES) for e in events)
    assert done["create branch"].seconds >= 0.0


def test_a_failing_stage_is_reported_as_failed(repo, tmp_path):
    bad = PATCH.replace("char buf[64];", "char buf[128];")
    finding = parse_single_finding(write_report(tmp_path, patch=bad, name="bad.xml"))

    events = []
    with pytest.raises(FixError):
        apply_report_fix(finding, repo, worktree_dir=tmp_path / "wt", on_stage=events.append)

    failed = [e for e in events if e.status == "failed"]
    assert [e.name for e in failed] == ["apply patch"]
    assert "does not apply" in failed[0].detail
    # Stages before it still reported success.
    assert {"resolve version", "prepare worktree", "create branch"} <= {
        e.name for e in events if e.status == "finished"
    }


def test_no_hook_means_no_output(repo, finding, tmp_path, capsys):
    apply_report_fix(finding, repo, worktree_dir=tmp_path / "wt")
    captured = capsys.readouterr()
    assert captured.out == "" and captured.err == ""


# -- generated fixes ---------------------------------------------------------


def noop_generator(diff=PATCH):
    """A generator that records its arguments and returns a fixed patch."""
    seen = []

    def generate(finding, repo, ref, note):
        seen.append((finding.finding_id, ref))
        note("pretending to think")
        return diff

    generate.seen = seen
    return generate


def test_generation_runs_even_when_the_report_supplies_a_patch(repo, finding, tmp_path):
    """A report's patch is reference material; the generator still writes the fix."""
    generator = noop_generator()
    events = []
    apply_fix(finding, repo, worktree_dir=tmp_path / "wt",
              fix_generator=generator, on_stage=events.append)

    assert generator.seen == [("AEGIS-TEST-1", "12.2.2")]
    notes = [e.detail for e in events if e.name == "generate fix" and e.status == "note"]
    assert any("reference only" in n for n in notes)


def test_the_generated_patch_is_what_gets_applied(repo, finding, tmp_path):
    """Not the report's — even when the two differ."""
    other = PATCH.replace("strlcpy(buf, in, sizeof(buf));", "snprintf(buf, sizeof(buf), \"%s\", in);")
    result = apply_fix(finding, repo, worktree_dir=tmp_path / "wt",
                       fix_generator=noop_generator(other))
    patched = (result.worktree / "src" / "demo.c").read_text()
    assert "snprintf(buf, sizeof(buf)" in patched
    assert "strlcpy" not in patched


def test_use_report_patch_applies_the_reports_own_diff(repo, finding, tmp_path):
    result = apply_fix(finding, repo, worktree_dir=tmp_path / "wt", use_report_patch=True)
    assert "strlcpy(buf, in, sizeof(buf));" in (result.worktree / "src" / "demo.c").read_text()


def test_use_report_patch_needs_the_report_to_have_one(repo, tmp_path):
    from dataclasses import replace

    bare = replace(parse_single_finding(write_report(tmp_path)), diff="")
    with pytest.raises(FixError, match="supplies no patch"):
        apply_fix(bare, repo, worktree_dir=tmp_path / "wt", use_report_patch=True)


def test_the_report_patch_reaches_the_generator_as_reference(repo, finding, tmp_path):
    captured = {}

    def generate(f, r, ref, note):
        captured["reference"] = f.guidance.reference_patch if f.guidance else ""
        return PATCH

    apply_fix(finding, repo, worktree_dir=tmp_path / "wt", fix_generator=generate)
    assert "strlcpy(buf, in, sizeof(buf));" in captured["reference"]


def test_a_missing_generator_is_an_actionable_error(repo, finding, tmp_path):
    with pytest.raises(FixError, match="no fix generator was configured"):
        apply_fix(finding, repo, worktree_dir=tmp_path / "wt")


def test_a_generator_returning_nothing_is_rejected(repo, finding, tmp_path):
    with pytest.raises(FixError, match="empty patch"):
        apply_fix(finding, repo, worktree_dir=tmp_path / "wt",
                  fix_generator=lambda f, r, ref, note: "")


def test_generator_notes_are_reported_as_stage_notes(repo, finding, tmp_path):
    events = []
    apply_fix(finding, repo, worktree_dir=tmp_path / "wt",
              fix_generator=noop_generator(), on_stage=events.append)
    notes = [e.detail for e in events if e.status == "note"]
    assert "pretending to think" in notes


def test_the_generators_summary_becomes_the_patchinfo_description(repo, finding, tmp_path):
    """Regression: the CLI used to return only .diff, dropping the summary."""

    class Generated:
        diff = PATCH
        summary = "bounds the copy with strlcpy instead of strcpy"

    result = apply_fix(finding, repo, worktree_dir=tmp_path / "wt",
                       fix_generator=lambda f, r, ref, note: Generated())
    info = (result.worktree / "pkg/pandb_source/patchinfo.py").read_text()
    assert "bounds the copy with strlcpy instead of strcpy" in info
    assert result.patchinfo.description.startswith("This is patch for 12.2.2 - PAN-111111:")


def test_a_generator_returning_a_bare_diff_still_works(repo, finding, tmp_path):
    result = apply_fix(finding, repo, worktree_dir=tmp_path / "wt",
                       fix_generator=lambda f, r, ref, note: PATCH)
    # No summary available, so the description falls back to the finding title.
    assert finding.title in result.patchinfo.description


def test_impacts_describe_the_files_the_patch_actually_touched(repo, finding, tmp_path):
    result = apply_fix(finding, repo, worktree_dir=tmp_path / "wt", use_report_patch=True)
    assert any("src/demo.c" in i for i in result.patchinfo.impacts)
    assert not any("patchinfo.py" in i for i in result.patchinfo.impacts)


# -- branch naming, commit subject, pushing ----------------------------------


def test_two_runs_of_the_same_finding_get_different_branches(repo, finding, tmp_path, monkeypatch):
    """The timestamp is what makes re-running a finding safe without --force."""
    from patch_generator import vulnfix

    stamps = iter(["20260925-120000", "20260925-120001"])
    monkeypatch.setattr(vulnfix.time, "strftime", lambda *a, **k: next(stamps))

    a = apply_report_fix(finding, repo, worktree_dir=tmp_path / "a")
    b = apply_report_fix(finding, repo, worktree_dir=tmp_path / "b")
    assert a.branch != b.branch
    assert a.branch.endswith("120000") and b.branch.endswith("120001")


def test_the_commit_subject_carries_the_no_jira_marker(repo, finding, tmp_path):
    result = apply_report_fix(finding, repo, worktree_dir=tmp_path / "wt")
    subject = _git(result.worktree, "log", "-1", "--format=%s").strip()
    assert subject.startswith("[NO-JIRA] ")


def test_the_branch_is_pushed_by_default(repo, finding, tmp_path):
    """Pushing is on unless asked otherwise."""
    bare = tmp_path / "remote.git"
    _git(tmp_path, "init", "--bare", "-q", str(bare))
    _git(repo, "remote", "add", "origin", str(bare))

    result = apply_fix(finding, repo, worktree_dir=tmp_path / "wt", use_report_patch=True)
    assert result.pushed is True
    assert result.remote == "origin"
    # the branch really is on the remote
    assert result.branch in _git(repo, "ls-remote", "--heads", str(bare))


def test_no_push_leaves_the_branch_local(repo, finding, tmp_path):
    bare = tmp_path / "remote.git"
    _git(tmp_path, "init", "--bare", "-q", str(bare))
    _git(repo, "remote", "add", "origin", str(bare))

    result = apply_fix(finding, repo, worktree_dir=tmp_path / "wt",
                       use_report_patch=True, push=False)
    assert result.pushed is False
    assert result.branch not in _git(repo, "ls-remote", "--heads", str(bare))


def test_a_failed_push_keeps_the_commit_and_warns(repo, finding, tmp_path):
    """No remote configured: the work must survive, with a warning."""
    result = apply_fix(finding, repo, worktree_dir=tmp_path / "wt", use_report_patch=True)
    assert result.pushed is False
    assert result.commit, "the commit must still exist locally"
    assert any("push to origin failed" in w for w in result.warnings)


def test_push_is_skipped_when_nothing_was_committed(repo, finding, tmp_path):
    events = []
    apply_fix(finding, repo, worktree_dir=tmp_path / "wt", use_report_patch=True,
              commit=False, on_stage=events.append)
    done = next(e for e in events if e.name == "push branch" and e.status == "finished")
    assert "nothing committed" in done.detail


def test_the_worktree_path_tracks_the_branch_so_reruns_do_not_collide(repo, finding, tmp_path, monkeypatch):
    """Regression: the branch was timestamped but the worktree path was not, so
    a second run failed on the worktree even though the branch was unique."""
    from patch_generator import vulnfix

    stamps = iter(["20260925-130000", "20260925-130001"])
    monkeypatch.setattr(vulnfix.time, "strftime", lambda *a, **k: next(stamps))
    monkeypatch.setattr(vulnfix, "_try_git", lambda *a, **k: (0, ""))  # pretend push works

    a = apply_fix(finding, repo, use_report_patch=True)
    b = apply_fix(finding, repo, use_report_patch=True)   # no --force needed
    assert a.worktree != b.worktree
    assert a.branch.replace("/", "-") in str(a.worktree)
    vulnfix.remove_worktree(repo, a.worktree)
    vulnfix.remove_worktree(repo, b.worktree)
