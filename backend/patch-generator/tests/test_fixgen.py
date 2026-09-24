"""Offline tests for fix generation: the verifier, and the retry loop.

The model is faked throughout — no network, no key.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from patch_generator import fixgen
from patch_generator.fixgen import FixGenerationError, _verify, diff_applies, generate_fix, make_diff
from patch_generator.vulnreport import CodeLocation, Finding, FixGuidance

ORIGINAL = """\
<?php
function render($node) {
    $cmd = 'date -u --date="' . $node->nodeValue . '"';
    $out = shell_exec($cmd);
    return trim($out);
}
"""


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "panos"
    (root / "php").mkdir(parents=True)
    (root / "php" / "Report.php").write_text(ORIGINAL)
    _git(root.parent, "init", "-q", "-b", "main", str(root))
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "T")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "initial")
    _git(root, "tag", "12.2.3")
    return root


def finding() -> Finding:
    return Finding(
        finding_id="shell-exec-xml-injection",
        title="OS command injection",
        version="12.2.3",
        file="php/Report.php",
        function="Report.php:4",
        cwe="CWE-78",
        line="4",
        guidance=FixGuidance(
            recommendation="Avoid shell_exec; use native date handling.",
            locations=[CodeLocation(file="php/Report.php", start_line=4, end_line=4, label="defect")],
        ),
    )


def proposal(**over) -> dict:
    base = {
        "file_path": "php/Report.php",
        "old_code": "    $out = shell_exec($cmd);",
        "new_code": "    $out = gmdate('m/d', (int)$node->nodeValue);",
        "explanation": "drop shell_exec",
        "summary": "replaces the shell_exec() date conversion with native gmdate()",
    }
    return {**base, **over}


# -- the verifier ------------------------------------------------------------


def test_a_good_proposal_verifies(repo):
    ok, why, fix = _verify(repo, "12.2.3", proposal(), 1, 1)
    assert ok, why
    assert fix.summary.startswith("replaces the shell_exec()")
    assert fix.file == "php/Report.php"
    assert "gmdate" in fix.diff and "-    $out = shell_exec($cmd);" in fix.diff


def test_the_verified_diff_actually_applies(repo):
    _, _, fix = _verify(repo, "12.2.3", proposal(), 1, 1)
    applied, detail = diff_applies(repo, "12.2.3", fix.file, fix.diff)
    assert applied, detail


def test_snippet_that_is_not_in_the_file_is_rejected(repo):
    ok, why, _ = _verify(repo, "12.2.3", proposal(old_code="    $out = system($cmd);"), 1, 1)
    assert not ok and "does not appear" in why


def test_a_left_in_line_number_gutter_is_called_out(repo):
    ok, why, _ = _verify(repo, "12.2.3", proposal(old_code="4 |     $out = shell_exec($cmd);"), 1, 1)
    assert not ok
    assert "gutter" in why


def test_an_ambiguous_snippet_is_rejected(repo):
    ok, why, _ = _verify(repo, "12.2.3", proposal(old_code="    return trim($out);\n}"), 1, 1)
    # unique here, so make one that is not
    ok, why, _ = _verify(repo, "12.2.3", proposal(old_code="$cmd"), 1, 1)
    assert not ok and "must be unique" in why


def test_a_no_op_proposal_is_rejected(repo):
    ok, why, _ = _verify(repo, "12.2.3", proposal(new_code=proposal()["old_code"]), 1, 1)
    assert not ok and "identical" in why


def test_a_missing_file_is_rejected(repo):
    ok, why, _ = _verify(repo, "12.2.3", proposal(file_path="php/Nope.php"), 1, 1)
    assert not ok and "does not exist" in why


def test_empty_fields_are_rejected(repo):
    assert not _verify(repo, "12.2.3", proposal(file_path=""), 1, 1)[0]
    assert not _verify(repo, "12.2.3", proposal(old_code="  "), 1, 1)[0]


def test_make_diff_is_empty_when_nothing_changed():
    assert make_diff("a.php", ORIGINAL, ORIGINAL) == ""


# -- the loop ----------------------------------------------------------------


class FakeResponse:
    def __init__(self, tool_calls):
        self.tool_calls = tool_calls


class FakeLLM:
    """Replays scripted turns; records what it was asked."""

    def __init__(self, turns):
        self.turns = list(turns)
        self.seen: list = []

    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        self.seen.append(messages[-1])
        return FakeResponse(self.turns.pop(0) if self.turns else [])


def call(name, args, cid="c1"):
    return {"name": name, "args": args, "id": cid}


@pytest.fixture
def fake_chat(monkeypatch):
    """Swap ChatOpenAI for a scripted stand-in."""
    holder = {}

    def install(turns):
        llm = FakeLLM(turns)
        holder["llm"] = llm
        import langchain_openai

        monkeypatch.setattr(langchain_openai, "ChatOpenAI", lambda **kw: llm)
        return llm

    return install


def test_a_first_time_good_proposal_is_returned(repo, fake_chat):
    fake_chat([[call("propose_fix", proposal())]])
    fix = generate_fix(finding(), repo, "12.2.3", max_attempts=3)
    assert fix.attempts == 1
    assert "gmdate" in fix.diff


def test_the_model_can_read_before_proposing(repo, fake_chat):
    fake_chat([
        [call("read_file", {"path": "php/Report.php"}, "r1")],
        [call("propose_fix", proposal(), "p1")],
    ])
    fix = generate_fix(finding(), repo, "12.2.3", max_attempts=3)
    assert fix.tool_calls == 2


def test_a_rejection_is_surfaced_in_the_events(repo, fake_chat):
    fake_chat([
        [call("propose_fix", proposal(old_code="absent"), "p1")],
        [call("propose_fix", proposal(), "p2")],
    ])
    events = []
    generate_fix(finding(), repo, "12.2.3", max_attempts=3, on_event=events.append)
    assert any("checks FAILED" in e for e in events)
    assert any("iterating: attempt 2 of 3" in e for e in events)


def test_the_reference_patch_is_offered_to_the_model_as_a_suggestion(repo, fake_chat):
    """A report's own patch must reach the model framed as fallible."""
    from dataclasses import replace

    from patch_generator.fixgen import _task_prompt

    f = finding()
    g = replace(f.guidance, reference_patch="--- a/x\n+++ b/x\n-bad\n+worse\n")
    prompt = _task_prompt(replace(f, guidance=g))
    assert "+worse" in prompt
    assert "may be" in prompt and "wrong" in prompt
    assert "NOT as the answer" in prompt


def test_a_rejected_proposal_is_retried_with_the_reason(repo, fake_chat):
    llm = fake_chat([
        [call("propose_fix", proposal(old_code="not in the file"), "p1")],
        [call("propose_fix", proposal(), "p2")],
    ])
    fix = generate_fix(finding(), repo, "12.2.3", max_attempts=3)
    assert fix.attempts == 2
    # The rejection, with its reason, was fed back to the model.
    rejections = [m for m in llm.seen if "REJECTED" in str(getattr(m, "content", ""))]
    assert rejections and "does not appear" in str(rejections[0].content)


def test_it_gives_up_after_max_attempts(repo, fake_chat):
    bad = [call("propose_fix", proposal(old_code="nope"), f"p{i}") for i in range(4)]
    fake_chat([[c] for c in bad])
    with pytest.raises(FixGenerationError, match="no verifiable patch after 2 proposals"):
        generate_fix(finding(), repo, "12.2.3", max_attempts=2)


def test_events_are_emitted_for_each_step(repo, fake_chat):
    fake_chat([
        [call("read_file", {"path": "php/Report.php"}, "r1")],
        [call("propose_fix", proposal(), "p1")],
    ])
    events = []
    generate_fix(finding(), repo, "12.2.3", max_attempts=3, on_event=events.append)
    assert any("read_file" in e for e in events)
    assert any("proposal 1" in e for e in events)
    assert any("checks passed" in e for e in events)
    assert any("ACCEPTED" in e for e in events)
    assert any("model" in e for e in events)  # which deployment wrote the patch


# -- the review pass ---------------------------------------------------------


class ReviewingLLM(FakeLLM):
    """Generator turns first, then a scripted reviewer verdict per review call."""

    def __init__(self, turns, verdicts):
        super().__init__(turns)
        self.verdicts = list(verdicts)
        self.reviews = 0

    def invoke(self, messages):
        system = str(getattr(messages[0], "content", ""))
        if "reviewing a security patch" in system:
            self.reviews += 1
            verdict = self.verdicts.pop(0) if self.verdicts else {}
            return FakeResponse([call("report_review", verdict, f"rv{self.reviews}")])
        return super().invoke(messages)


@pytest.fixture
def fake_reviewing_chat(monkeypatch):
    def install(turns, verdicts):
        llm = ReviewingLLM(turns, verdicts)
        import langchain_openai

        monkeypatch.setattr(langchain_openai, "ChatOpenAI", lambda **kw: llm)
        return llm

    return install


APPROVE = {"closes_vulnerability": True, "breaks_behaviour": False, "valid_code": True,
           "reasons": "attack path is closed; behaviour preserved"}


def test_an_approved_patch_is_accepted(repo, fake_reviewing_chat):
    llm = fake_reviewing_chat([[call("propose_fix", proposal())]], [APPROVE])
    fix = generate_fix(finding(), repo, "12.2.3", max_attempts=3)
    assert llm.reviews == 1
    assert fix.attempts == 1


def test_a_reviewer_rejection_forces_another_attempt(repo, fake_reviewing_chat):
    """A patch that applies cleanly but does not close the hole is not accepted."""
    reject = {"closes_vulnerability": False, "breaks_behaviour": False, "valid_code": True,
              "reasons": "the sink is still reachable through the else branch"}
    llm = fake_reviewing_chat(
        [[call("propose_fix", proposal(), "p1")], [call("propose_fix", proposal(), "p2")]],
        [reject, APPROVE],
    )
    events = []
    fix = generate_fix(finding(), repo, "12.2.3", max_attempts=3, on_event=events.append)
    assert fix.attempts == 2 and llm.reviews == 2
    assert any("review FAILED" in e for e in events)
    assert any("still reachable" in e for e in events)


def test_a_patch_that_breaks_behaviour_is_rejected(repo, fake_reviewing_chat):
    breaks = {"closes_vulnerability": True, "breaks_behaviour": True, "valid_code": True,
              "reasons": "well-formed timestamps now render as 01/01"}
    fake_reviewing_chat([[call("propose_fix", proposal(), f"p{i}")] for i in range(3)],
                        [breaks, breaks])
    with pytest.raises(FixGenerationError, match="breaks correct behaviour"):
        generate_fix(finding(), repo, "12.2.3", max_attempts=2)


def test_review_can_be_turned_off(repo, fake_reviewing_chat):
    llm = fake_reviewing_chat([[call("propose_fix", proposal())]], [])
    fix = generate_fix(finding(), repo, "12.2.3", max_attempts=3, review=False)
    assert llm.reviews == 0 and fix.attempts == 1


def test_a_broken_reviewer_does_not_block_a_verified_patch(repo, fake_chat, monkeypatch):
    fake_chat([[call("propose_fix", proposal())]])
    monkeypatch.setattr(fixgen, "_run_review",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("gateway down")))
    events = []
    fix = generate_fix(finding(), repo, "12.2.3", max_attempts=2, on_event=events.append)
    assert fix.attempts == 1
    assert any("review unavailable" in e for e in events)


# -- the flagged sink must actually go ---------------------------------------


def test_a_patch_that_leaves_the_flagged_sink_in_place_is_rejected(repo):
    """Applies cleanly, changes something, fixes nothing."""
    from dataclasses import replace

    f = finding()
    g = replace(f.guidance, locations=[CodeLocation(
        file="php/Report.php", start_line=4, end_line=4, label="defect",
        snippet="$out = shell_exec($cmd);",
    )])
    cosmetic = proposal(
        old_code="    $cmd = 'date -u --date=\"' . $node->nodeValue . '\"';",
        new_code="    // sanitise upstream\n    $cmd = 'date -u --date=\"' . $node->nodeValue . '\"';",
    )
    ok, why, _ = _verify(repo, "12.2.3", cosmetic, 1, 1, replace(f, guidance=g))
    assert not ok
    assert "flagged code is still present" in why


def test_the_sink_check_accepts_a_patch_that_removes_it(repo):
    from dataclasses import replace

    f = finding()
    g = replace(f.guidance, locations=[CodeLocation(
        file="php/Report.php", start_line=4, end_line=4, label="defect",
        snippet="$out = shell_exec($cmd);",
    )])
    ok, why, _ = _verify(repo, "12.2.3", proposal(), 1, 1, replace(f, guidance=g))
    assert ok, why


def test_the_full_briefing_reaches_the_model():
    """Every field the report populates should be in the prompt."""
    from dataclasses import replace

    from patch_generator.fixgen import _task_prompt

    f = finding()
    g = replace(
        f.guidance,
        root_cause="values concatenated into a shell string",
        preconditions=["attacker controls the XML report file"],
        exploit_requirements={"authentication": "low-privileged user"},
        reproduction_steps=["1. upload a crafted report -> expected: command runs"],
        attack_path="upload -> parse -> shell_exec",
        reachability="reachable from the management UI",
        cvss_vector="CVSS:4.0/AV:N",
        verdict="EXPLOITABLE (MEDIUM confidence)",
        mitigations=["Input validation: whitelist the value"],
    )
    prompt = _task_prompt(replace(f, guidance=g))
    for expected in (
        "values concatenated into a shell string",
        "attacker controls the XML report file",
        "low-privileged user",
        "upload a crafted report",
        "upload -> parse -> shell_exec",
        "reachable from the management UI",
        "CVSS:4.0/AV:N",
        "EXPLOITABLE",
        "whitelist the value",
    ):
        assert expected in prompt, expected
    assert "must break this sequence" in prompt


def test_a_verdict_without_reasons_is_still_a_verdict(repo, fake_reviewing_chat):
    """Regression: `reasons` was required, so omitting it raised out of the
    reviewer and was caught upstream as 'reviewer unavailable' — silently
    accepting a patch the reviewer was in the middle of rejecting."""
    terse_reject = {"closes_vulnerability": False, "breaks_behaviour": False, "valid_code": True}
    fake_reviewing_chat(
        [[call("propose_fix", proposal(), f"p{i}")] for i in range(3)],
        [terse_reject, terse_reject],
    )
    with pytest.raises(FixGenerationError, match="does not close the vulnerability"):
        generate_fix(finding(), repo, "12.2.3", max_attempts=2)


def test_a_malformed_verdict_is_sent_back_not_raised(repo, fake_reviewing_chat):
    """A verdict missing a required field must not escape the reviewer."""
    llm = fake_reviewing_chat(
        [[call("propose_fix", proposal())]],
        [{"valid_code": True}, APPROVE],  # first call lacks the two booleans
    )
    events = []
    fix = generate_fix(finding(), repo, "12.2.3", max_attempts=2, on_event=events.append)
    assert fix.attempts == 1
    assert any("malformed verdict" in e for e in events)
    assert llm.reviews == 2  # asked again, then approved


def test_a_malformed_propose_fix_call_is_sent_back_not_raised(repo, fake_chat):
    """Regression: a propose_fix missing required fields aborted the whole run.

    Opus-5 hit this on a real finding — it omitted explanation and summary on a
    retry and the pydantic error escaped generate_fix entirely.
    """
    llm = fake_chat([
        [call("propose_fix", {"file_path": "php/Report.php", "old_code": "x", "new_code": "y"}, "p1")],
        [call("propose_fix", proposal(), "p2")],
    ])
    events = []
    fix = generate_fix(finding(), repo, "12.2.3", max_attempts=2, review=False,
                       on_event=events.append)
    assert any("malformed propose_fix" in e for e in events)
    # The bad call must not burn an attempt.
    assert fix.attempts == 1
