"""Generate a patch for a finding that ships without one, using a LangChain agent.

The model explores the source tree at the affected release through read-only
tools, then proposes the fix as an exact ``old_code`` -> ``new_code`` pair. The
diff is computed here rather than written by the model: line numbers, hunk
headers and line endings are mechanical details a model gets wrong, and a
malformed diff is indistinguishable from a wrong fix once it fails to apply.

Every proposal is verified before it is accepted — the old snippet must occur
exactly once, and the resulting diff must pass ``git apply --check`` against
pristine source. A rejected proposal goes back to the model as the tool result,
with the reason, so the next attempt is informed. That feedback is the loop.
"""

from __future__ import annotations

import difflib
import json
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .vulnreport import Finding

# The most capable deployment the gateway offers. A content filter on this
# deployment blocked prompts carrying PAN-OS source on 2026-09-19 (0/30); it no
# longer does (13/13 on 2026-09-20). If it returns, --model claude-opus-4-8 and
# claude-sonnet-5 were both clean.
DEFAULT_MODEL = "claude-opus-5"
DEFAULT_MAX_ATTEMPTS = 10
MAX_TOOL_OUTPUT = 20_000
GIT_TIMEOUT = 120

EventHook = Callable[[str], None]


class FixGenerationError(RuntimeError):
    """No usable patch was produced. The message says what the model got wrong."""


@dataclass(frozen=True)
class GeneratedFix:
    """A verified patch, plus what the model changed and why."""

    diff: str
    file: str
    old_code: str
    new_code: str
    explanation: str
    summary: str
    attempts: int
    tool_calls: int


# -- reading the tree at a ref, without checking it out -----------------------


def _git_bytes(repo: Path, *args: str) -> tuple[int, bytes, bytes]:
    """Run git and return raw bytes.

    Deliberately separate from ``vulnfix._git``, which decodes to text: passing
    ``text=True`` here would apply universal-newline translation and silently
    turn a CRLF file into LF, producing a diff that cannot apply to the real
    file. Do not merge the two.
    """
    proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, timeout=GIT_TIMEOUT)
    return proc.returncode, proc.stdout, proc.stderr


def _blob(repo: Path, ref: str, rel: str) -> str:
    """File content at ``ref``, with line endings preserved.

    text=True would apply universal-newline translation and silently turn a
    CRLF file into LF, producing a diff that cannot apply to the real file.
    """
    code, out, err = _git_bytes(repo, "show", f"{ref}:{rel}")
    if code != 0:
        raise FileNotFoundError(err.decode(errors="replace").strip() or rel)
    return out.decode("utf-8", errors="surrogateescape")


def _split(text: str) -> list[str]:
    """Split on newlines only, keeping the ending, and never on \\f or \\v."""
    parts = text.split("\n")
    lines = [p + "\n" for p in parts[:-1]]
    if parts[-1]:
        lines.append(parts[-1])
    return lines


def _clip(text: str) -> str:
    if len(text) <= MAX_TOOL_OUTPUT:
        return text
    return text[:MAX_TOOL_OUTPUT] + "\n… [truncated; narrow the range]"


def make_diff(rel: str, original: str, patched: str) -> str:
    body = "".join(
        difflib.unified_diff(_split(original), _split(patched), fromfile=f"a/{rel}", tofile=f"b/{rel}", n=6)
    )
    return f"diff --git a/{rel} b/{rel}\n{body}" if body.strip() else ""


def diff_applies(repo: Path, ref: str, rel: str, diff: str) -> tuple[bool, str]:
    """Check the diff against pristine source, outside any git repository.

    Inside one, `git apply` resolves paths against the repo root instead of the
    working directory and can pass a patch that does not really apply.
    """
    tmp = tempfile.mkdtemp(prefix="fixgen-verify-")
    try:
        target = Path(tmp) / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "w", newline="", encoding="utf-8", errors="surrogateescape") as fh:
            fh.write(_blob(repo, ref, rel))
        proc = subprocess.run(
            ["git", "apply", "-p1", "--check", "-"], cwd=tmp, input=diff,
            capture_output=True, text=True, timeout=GIT_TIMEOUT,
        )
        return proc.returncode == 0, (proc.stderr or proc.stdout).strip()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# -- the prompt ---------------------------------------------------------------

SYSTEM_PROMPT = """\
You are a senior PAN-OS security engineer writing the patch for a confirmed
vulnerability in a PAN-OS release branch.

Work like this:
1. Read the flagged code with `read_file`, with enough lines around it to see
   how the values are produced and used. Use `search_code` and `list_directory`
   to follow anything you need — a helper, an existing sanitiser, a caller.
2. Decide the smallest change that actually closes the vulnerability.
3. Call `propose_fix` with the exact code you are replacing, its replacement,
   why it works, and a one-sentence `summary` of the change for the patch
   metadata an operator reads on the device.

Rules for `propose_fix`:
- `old_code` must be copied VERBATIM from what `read_file` returned, without the
  line-number gutter, and must appear exactly once in the file. Include enough
  lines to be unique.
- Preserve the file's existing indentation and brace style exactly.
- Change as little as possible. Do not reformat, rename, or "improve" nearby
  code, and do not fix unrelated issues.
- Match the conventions already in the file. Prefer an API the codebase already
  uses over introducing a new dependency.
- The result must be valid, compilable code in that language.

If a proposal is rejected you are told why. Read the reason, re-read the file if
your snippet did not match, and propose again.
"""


def _task_prompt(finding: Finding) -> str:
    """The full briefing: the defect, the attack it enables, and the constraints."""
    g = finding.guidance
    out = [
        "## The finding",
        f"Id:        {finding.finding_id} — {finding.title}",
        f"Release:   {finding.version}",
        f"Weakness:  {finding.cwe or 'unspecified'} {finding.cwe_name}".rstrip(),
        f"Severity:  {finding.severity or 'unknown'}"
        + (f"  {g.cvss_vector}" if g and g.cvss_vector else ""),
        f"File:      {finding.file}" + (f":{finding.line}" if finding.line else ""),
    ]
    if g and g.verdict:
        out.append(f"Triage:    {g.verdict}")
    if finding.description:
        out += ["", "## What is wrong", finding.description]
    if g and g.root_cause:
        out += ["", "## Root cause", g.root_cause]
    if g and g.taint_steps:
        out += ["", "## How the tainted value reaches the sink"] + [f"  {s}" for s in g.taint_steps]
    if g and g.attack_path:
        out += ["", "## Attack path", f"  {g.attack_path}"]
    if g and g.reachability:
        out += ["", "## Reachability", f"  {g.reachability}"]

    # The attack the fix has to defeat. Anything the attacker must control is a
    # thing the fix has to stop trusting.
    if g and g.preconditions:
        out += ["", "## Preconditions the attacker needs"] + [f"  - {p}" for p in g.preconditions]
    if g and g.exploit_requirements:
        out += ["", "## Exploit requirements"]
        out += [f"  - {k.replace('_', ' ')}: {v}" for k, v in g.exploit_requirements.items()]
    if g and g.reproduction_steps:
        out += ["", "## Reproduction", "Your fix must break this sequence:"]
        out += [f"  {s}" for s in g.reproduction_steps]

    if g and g.locations:
        out += ["", "## Flagged regions"]
        for loc in g.locations:
            span = f"{loc.start_line}-{loc.end_line}" if loc.start_line else "?"
            out.append(f"  [{loc.label or 'region'}] {loc.file}:{span}")
            if loc.snippet:
                out.append("    " + loc.snippet.replace("\n", "\n    "))

    if g and g.recommendation:
        out += ["", "## Scanner's recommendation (guidance, not a specification)", f"  {g.recommendation}"]
    if g and g.mitigations:
        out += ["", "## Suggested mitigations"] + [f"  - {m}" for m in g.mitigations]
    if g and g.reference_patch.strip():
        out += [
            "",
            "## A patch the report proposes",
            "Treat it as one engineer's suggestion, NOT as the answer: it was produced",
            "by a scanner, it may be wrong, incomplete, or written against a different",
            "revision. Judge it against the code you actually read, and write the",
            "correct fix — which may or may not resemble it.",
            "```diff",
            g.reference_patch.strip(),
            "```",
        ]

    out += [
        "",
        "## Your task",
        "Read the code first — do not guess at what the file contains. Then write the",
        "fix and call propose_fix. The fix must make the reproduction above impossible",
        "even when the attacker fully controls every input named in the preconditions,",
        "and must not change behaviour for well-formed input.",
    ]
    return "\n".join(out)


REVIEW_SYSTEM_PROMPT = """\
You are reviewing a security patch before it ships to customer devices. You did
not write it. Your job is to find the reason it is wrong, and only to approve it
if you cannot.

Judge exactly three things:
1. Does it actually close the vulnerability? Walk the attack path and the
   reproduction steps against the PATCHED code, assuming the attacker controls
   everything the preconditions grant them. A fix that narrows the attack but
   leaves a path open is a rejection.
2. Does it break correct behaviour? Well-formed input must still produce the
   same result as before. Watch for changed types, lost precision, altered
   control flow, functions used outside their contract, and guards that skip
   work the caller depends on.
3. Is it valid code in that language, consistent with the file around it?

Call report_review exactly once. Be specific: name the input, the line and the
consequence. Do not suggest improvements that are not defects — polish is not a
rejection.
"""


def _review_prompt(finding: Finding, fix, original: str, patched: str) -> str:
    g = finding.guidance
    window = _region_around(original, patched)
    out = [
        f"Weakness: {finding.cwe} {finding.cwe_name}".rstrip(),
        f"Finding:  {finding.title}",
    ]
    if finding.description:
        out += ["", "The defect:", finding.description]
    if g and g.taint_steps:
        out += ["", "Taint path:"] + [f"  {s}" for s in g.taint_steps]
    if g and g.preconditions:
        out += ["", "The attacker controls:"] + [f"  - {p}" for p in g.preconditions]
    if g and g.exploit_requirements:
        out += ["", "Exploit requirements:"] + [
            f"  - {k.replace('_', ' ')}: {v}" for k, v in g.exploit_requirements.items()
        ]
    if g and g.reproduction_steps:
        out += ["", "Reproduction the fix must break:"] + [f"  {s}" for s in g.reproduction_steps]
    out += [
        "",
        f"The author says: {fix.summary or fix.explanation or '(no rationale given)'}",
        "",
        "The patch:",
        "```diff",
        fix.diff.strip(),
        "```",
        "",
        f"The patched code in context ({fix.file}):",
        "```",
        window,
        "```",
        "",
        "Use read_file if you need more of the file, then call report_review.",
    ]
    return "\n".join(out)


def _region_around(original: str, patched: str, pad: int = 25) -> str:
    """The changed region of the patched file, with surrounding context."""
    a, b = original.split("\n"), patched.split("\n")
    start = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), 0)
    tail = next(
        (i for i, (x, y) in enumerate(zip(reversed(a), reversed(b))) if x != y), 0
    )
    end = len(b) - tail
    lo, hi = max(0, start - pad), min(len(b), end + pad)
    width = len(str(hi))
    return "\n".join(f"{n + 1:>{width}} | {b[n]}" for n in range(lo, hi))


def _make_read_file(repo: Path, ref: str):
    """Build the ``read_file`` tool, shared by the author and the reviewer.

    Both agents need to read source at the affected release, and they need to
    read it the same way — two copies of this drifted once, leaving the
    reviewer without the out-of-range guard or the "lines X-Y of Z" header.
    """
    from langchain_core.tools import tool

    @tool
    def read_file(path: str, start_line: int = 1, end_line: int = 0) -> str:
        """Read a file at the affected release, with 1-based line numbers.

        Pass start_line/end_line to read a slice; omit end_line for the rest.
        """
        try:
            text = _blob(repo, ref, path)
        except FileNotFoundError as exc:
            return f"Error: cannot read '{path}' at {ref}: {exc}"
        lines = text.split("\n")
        start = max(1, start_line)
        stop = len(lines) if not end_line else min(len(lines), end_line)
        if start > len(lines):
            return f"Error: '{path}' has {len(lines)} lines; start_line={start} is past the end."
        width = len(str(stop))
        body = "\n".join(f"{n:>{width}} | {lines[n - 1]}" for n in range(start, stop + 1))
        return _clip(f"{path} lines {start}-{stop} of {len(lines)}\n{body}")

    return read_file


def _run_review(
    llm_factory,
    finding: Finding,
    fix: "GeneratedFix",
    repo: Path,
    ref: str,
    emit: EventHook,
) -> tuple[bool, str]:
    """Second opinion on a mechanically-valid patch. Returns (approved, reasons).

    A patch that applies cleanly can still fix nothing, so the fix is walked
    back through the attack before it is accepted. Review failures are not
    fatal: an unreachable reviewer must not block a verified fix.
    """
    from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
    from langchain_core.tools import tool

    verdicts: list[dict] = []

    @tool
    def report_review(
        closes_vulnerability: bool,
        breaks_behaviour: bool,
        valid_code: bool,
        reasons: str = "",
        residual_risk: str = "",
    ) -> str:
        """Record the review verdict.

        closes_vulnerability: does the patched code defeat the attack path?
        breaks_behaviour: does it change results for well-formed input?
        valid_code: is it syntactically valid and consistent with the file?
        reasons: specific findings — name the input, the line, the consequence.
        residual_risk: anything left open that does not block shipping.
        """
        verdicts.append({
            "closes": closes_vulnerability, "breaks": breaks_behaviour,
            "valid": valid_code, "reasons": reasons, "residual": residual_risk,
        })
        return "recorded"

    tools = [_make_read_file(repo, ref), report_review]
    reviewer = llm_factory().bind_tools(tools)
    by_name = {t.name: t for t in tools}

    original = _blob(repo, ref, fix.file)
    patched = original.replace(fix.old_code, fix.new_code, 1)
    messages = [
        SystemMessage(REVIEW_SYSTEM_PROMPT),
        HumanMessage(_review_prompt(finding, fix, original, patched)),
    ]

    for _ in range(6):
        response = reviewer.invoke(messages)
        messages.append(response)
        if not response.tool_calls:
            messages.append(HumanMessage("Call report_review with your verdict."))
            continue
        for call in response.tool_calls:
            name, args = call["name"], call["args"]
            if name == "report_review":
                try:
                    by_name[name].invoke(args)
                except Exception as exc:
                    # A malformed verdict must not crash the review: an
                    # exception here is caught upstream as "reviewer
                    # unavailable", which would silently accept the patch.
                    emit(f"    reviewer sent a malformed verdict: {type(exc).__name__}")
                    messages.append(ToolMessage(
                        content=f"That call was rejected: {exc}. Call report_review "
                                "again with all fields.",
                        tool_call_id=call["id"],
                    ))
                    continue
                v = verdicts[-1]
                problems = []
                if not v["closes"]:
                    problems.append("does not close the vulnerability")
                if v["breaks"]:
                    problems.append("breaks correct behaviour")
                if not v["valid"]:
                    problems.append("is not valid code")
                if problems:
                    return False, f"{'; '.join(problems)}. {v['reasons'] or '(no detail given)'}"
                if v["residual"]:
                    emit(f"    residual risk noted: {v['residual'][:140]}")
                return True, v["reasons"]
            emit(f"    reviewer {name}({json.dumps(args, default=str)[:90]})")
            messages.append(ToolMessage(
                content=str(by_name[name].invoke(args)), tool_call_id=call["id"]
            ))

    return True, "reviewer did not return a verdict; accepting the verified patch"


# -- the agent loop -----------------------------------------------------------


def generate_fix(
    finding: Finding,
    repo: Path,
    ref: str,
    *,
    model: str = DEFAULT_MODEL,
    api_key: str | None = None,
    api_base: str | None = None,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    review: bool = True,
    on_event: EventHook | None = None,
) -> GeneratedFix:
    """Have the model write and verify a patch for ``finding`` at ``ref``.

    Raises:
        FixGenerationError: if no proposal verified within ``max_attempts``.
    """
    # Imported here so the rest of the pipeline runs without LangChain installed.
    try:
        from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
        from langchain_core.tools import tool
        from langchain_openai import ChatOpenAI
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise FixGenerationError(
            "fix generation needs LangChain. Install it with "
            "`pip install -e '.[fixgen]'`, or supply the patch in the report."
        ) from exc

    emit = on_event or (lambda _m: None)
    repo = Path(repo)
    emit(f"model {model} via {api_base or 'default endpoint'}")
    emit(f"budget: up to {max_attempts} proposals")

    @tool
    def search_code(pattern: str, path: str = "") -> str:
        """Grep the tree at the affected release. Returns 'file:line: text'."""
        args = ["grep", "-n", "-E", pattern, ref]
        if path:
            args += ["--", path]
        code, out, _ = _git_bytes(repo, *args)
        text = out.decode("utf-8", errors="replace")
        if code != 0 or not text.strip():
            return f"No matches for /{pattern}/" + (f" under '{path}'." if path else ".")
        rows = [line.split(":", 1)[1] if line.startswith(f"{ref}:") else line
                for line in text.splitlines()[:60]]
        return _clip("\n".join(rows))

    @tool
    def list_directory(path: str = "") -> str:
        """List one directory level at the affected release."""
        spec = f"{path.rstrip('/')}/" if path else ""
        code, out, _ = _git_bytes(repo, "ls-tree", "--name-only", ref, spec)
        text = out.decode("utf-8", errors="replace").strip()
        return _clip(text) if text else f"Nothing under '{path}'."

    proposals: list[dict] = []

    @tool
    def propose_fix(
        file_path: str, old_code: str, new_code: str, explanation: str, summary: str
    ) -> str:
        """Propose the patch: replace old_code with new_code in file_path.

        old_code must be copied verbatim from read_file output (no line-number
        gutter) and must appear exactly once in the file.

        summary: REQUIRED. One sentence, present tense, saying what THIS PATCH
        CHANGES — not what the vulnerability was. It goes verbatim into the
        patch metadata an operator reads on the device. Start with a verb, e.g.
        "replaces the shell_exec() date conversion with native PHP gmdate()",
        not "OS command injection in PredefinedPDF.php".
        """
        proposals.append(
            {"file_path": file_path, "old_code": old_code, "new_code": new_code,
             "explanation": explanation, "summary": summary}
        )
        return "__PROPOSAL__"  # handled by the loop, which validates it

    tools = [_make_read_file(repo, ref), search_code, list_directory, propose_fix]
    def llm_factory():
        return ChatOpenAI(
            model=model,
            base_url=(api_base.rstrip("/") + "/v1") if api_base else None,
            api_key=api_key,
            # No temperature: the gateway rejects it as deprecated for these models.
            timeout=180,
        )

    llm = llm_factory().bind_tools(tools)
    by_name = {t.name: t for t in tools}

    messages = [SystemMessage(SYSTEM_PROMPT), HumanMessage(_task_prompt(finding))]
    attempts = 0
    tool_calls = 0

    for turn in range(1, max_attempts * 6 + 1):
        response = llm.invoke(messages)
        messages.append(response)

        if not response.tool_calls:
            messages.append(HumanMessage(
                "Call propose_fix with the change, or a read tool if you still need context."
            ))
            continue

        for call in response.tool_calls:
            name, args, call_id = call["name"], call["args"], call["id"]
            tool_calls += 1

            if name != "propose_fix":
                emit(f"tool {name}({json.dumps(args, default=str)[:110]})")
                result = by_name[name].invoke(args) if name in by_name else f"Error: unknown tool '{name}'."
                text = str(result)
                emit(f"  -> {len(text.splitlines())} lines" if not text.startswith("Error")
                     else f"  -> {text.splitlines()[0][:100]}")
                messages.append(ToolMessage(content=text, tool_call_id=call_id))
                continue

            attempts += 1
            proposals.clear()
            try:
                by_name["propose_fix"].invoke(args)
            except Exception as exc:
                # A call missing a required field must not abort the run: the
                # same class of bug already bit the reviewer. Hand the
                # validation error back and let the model call again.
                attempts -= 1
                emit(f"  malformed propose_fix call: {type(exc).__name__}; asking again")
                messages.append(ToolMessage(
                    content=f"That call was rejected: {exc}\nCall propose_fix again "
                            "with every field: file_path, old_code, new_code, "
                            "explanation, summary.",
                    tool_call_id=call_id,
                ))
                continue
            proposal = proposals[-1]
            emit(f"proposal {attempts}: replace {len(proposal['old_code'].splitlines())} lines "
                 f"in {proposal['file_path']}")
            if proposal.get("explanation"):
                emit(f"  rationale: {proposal['explanation'].splitlines()[0][:150]}")
            emit("  verifying: snippet is unique, patch applies to pristine source")

            ok, detail, fix = _verify(repo, ref, proposal, attempts, tool_calls, finding)
            if ok:
                plus = sum(1 for l in fix.diff.splitlines() if l.startswith("+") and not l.startswith("+++"))
                minus = sum(1 for l in fix.diff.splitlines() if l.startswith("-") and not l.startswith("---"))
                emit(f"  checks passed (+{plus}/-{minus} lines): unique, applies, sink removed")

                if not review:
                    emit(f"  ACCEPTED on attempt {attempts} (review disabled)")
                    return fix

                emit("  review: walking the attack path against the patched code")
                try:
                    approved, reasons = _run_review(llm_factory, finding, fix, repo, ref, emit)
                except Exception as exc:  # a broken reviewer must not block a verified fix
                    emit(f"  review unavailable ({type(exc).__name__}); accepting verified patch")
                    return fix
                if approved:
                    emit(f"  review PASSED: {reasons.splitlines()[0][:150]}" if reasons
                         else "  review PASSED")
                    emit(f"  ACCEPTED on attempt {attempts} after {tool_calls} tool calls")
                    return fix
                emit(f"  review FAILED: {reasons.splitlines()[0][:170]}")
                detail = f"a reviewer rejected this patch: {reasons}"
            else:
                emit(f"  checks FAILED: {detail.splitlines()[0]}")
            emit(f"  -> iterating: attempt {attempts + 1} of {max_attempts}, reason fed back")
            messages.append(ToolMessage(content=f"REJECTED. {detail}", tool_call_id=call_id))

            if attempts >= max_attempts:
                raise FixGenerationError(
                    f"no verifiable patch after {attempts} proposals. Last rejection: {detail}"
                )

    raise FixGenerationError(
        f"the model made {tool_calls} tool calls without a verifiable patch."
    )


def _normalise(text: str) -> str:
    """Collapse whitespace so report snippets can be compared to real source."""
    return " ".join(text.split())


def _flagged_snippet_still_present(finding: Finding | None, rel: str, patched: str) -> str:
    """The defect snippet from the report, if it survived the patch.

    Compared with whitespace collapsed, since a report's snippet is rarely
    indented the same way as the file it came from.
    """
    if not finding or not finding.guidance:
        return ""
    haystack = _normalise(patched)
    for loc in finding.guidance.locations:
        if loc.label != "defect" or not loc.snippet.strip() or loc.file != rel:
            continue
        needle = _normalise(loc.snippet)
        # A bare identifier or a `return 0;` matches too easily to be evidence
        # of anything; require something statement-shaped.
        if len(needle) >= 12 and len(needle.split()) >= 2 and needle in haystack:
            return loc.snippet.strip().splitlines()[0][:120]
    return ""


def _verify(
    repo: Path, ref: str, proposal: dict, attempts: int, tool_calls: int,
    finding: Finding | None = None,
) -> tuple[bool, str, GeneratedFix | None]:
    """Check one proposal. Returns (ok, reason_if_not, fix_if_ok)."""
    rel = (proposal.get("file_path") or "").strip().lstrip("/")
    old = proposal.get("old_code") or ""
    new = proposal.get("new_code") or ""

    if not rel:
        return False, "file_path was empty.", None
    if not old.strip():
        return False, "old_code was empty; it must be the exact text you are replacing.", None
    if old == new:
        return False, "old_code and new_code are identical, so nothing would change.", None

    try:
        original = _blob(repo, ref, rel)
    except FileNotFoundError:
        return False, f"'{rel}' does not exist at {ref}. Check the path with list_directory.", None

    occurrences = original.count(old)
    if occurrences == 0:
        # Almost always the gutter, or reflowed whitespace.
        hint = "Re-read the file and copy the text exactly, without the 'NNN | ' gutter."
        if old.lstrip().startswith(tuple("0123456789")) and "|" in old.split("\n")[0]:
            hint = "old_code still contains the line-number gutter. Strip 'NNN | ' from each line."
        return False, f"old_code does not appear in {rel}. {hint}", None
    if occurrences > 1:
        return False, (
            f"old_code appears {occurrences} times in {rel}; it must be unique. "
            "Include more surrounding lines."
        ), None

    patched = original.replace(old, new, 1)
    diff = make_diff(rel, original, patched)
    if not diff:
        return False, "the replacement produced no change.", None

    # The flagged code itself must be gone. A patch that adds a guard beside the
    # sink but leaves the sink intact passes `git apply` and fixes nothing.
    still_there = _flagged_snippet_still_present(finding, rel, patched)
    if still_there:
        return False, (
            f"the flagged code is still present in {rel} after the patch:\n"
            f"  {still_there}\n"
            "Change the vulnerable statement itself, not only the code around it."
        ), None

    ok, detail = diff_applies(repo, ref, rel, diff)
    if not ok:
        return False, f"the resulting patch does not apply to {ref}: {detail}", None

    return True, "", GeneratedFix(
        diff=diff, file=rel, old_code=old, new_code=new,
        explanation=(proposal.get("explanation") or "").strip(),
        summary=(proposal.get("summary") or "").strip(),
        attempts=attempts, tool_calls=tool_calls,
    )
