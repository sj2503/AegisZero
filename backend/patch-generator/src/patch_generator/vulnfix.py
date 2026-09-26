"""Drive a vulnerability report to a fix branch in the PAN-OS repository.

The pipeline never touches the caller's working tree. It adds a *worktree* for
the affected release tag, which shares the object store with the main clone, so
an 18 GB repository costs seconds rather than a full re-checkout. By default the
worktree is sparse — only the directories the patch actually touches are
materialised (~200 KB instead of ~9 GB); pass ``full_checkout`` when the branch
needs to be buildable.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterator

from dataclasses import replace as _replace

from .patchinfo import PatchInfo, build_patch_info
from .vulnreport import Finding

# A callable that writes the patch for a finding that ships without one.
# (finding, repo, ref, note) -> unified diff. `note` logs sub-steps.
FixGenerator = Callable[[Finding, Path, str, Callable[[str], None]], str]

DIFF_TARGET = re.compile(r"^\+\+\+ b/(.+)$", re.MULTILINE)

# Where patchinfo.py goes in the PAN-OS tree. The patch build reads it from
# here, alongside the other pandb_source package descriptors.
DEFAULT_PATCHINFO_PATH = "pkg/pandb_source/patchinfo.py"
GIT_TIMEOUT_SECONDS = 600


# Stages reported as the pipeline runs, in order. Named here so the CLI can show
# "[3/7]" without the library knowing anything about how it is displayed.
STAGE_NAMES = (
    "parse report",
    "resolve version",
    "generate fix",
    "prepare worktree",
    "create branch",
    "apply patch",
    "write patchinfo.py",
    "commit changes",
    "push branch",
)


@dataclass(frozen=True)
class StageEvent:
    """One transition of one stage, or a note logged while it runs.

    ``status`` is "started", "note", "finished" or "failed". ``seconds`` is 0.0
    for everything but "finished" and "failed".
    """

    name: str
    status: str
    index: int  # 1-based position in STAGE_NAMES
    total: int
    detail: str = ""
    seconds: float = 0.0


StageHook = Callable[[StageEvent], None]


@dataclass
class StageContext:
    """Handed to a stage body so it can log progress and set its summary."""

    hook: StageHook | None
    name: str
    index: int
    total: int
    detail: str = ""

    def note(self, message: str) -> None:
        """Log a sub-step while the stage is still running."""
        if self.hook and message:
            self.hook(StageEvent(self.name, "note", self.index, self.total, message))


@contextmanager
def _stage(hook: StageHook | None, name: str, detail: str = "") -> Iterator[StageContext]:
    """Report a stage starting, then finishing or failing."""
    index = STAGE_NAMES.index(name) + 1
    ctx = StageContext(hook, name, index, len(STAGE_NAMES), detail)
    if hook:
        hook(StageEvent(name, "started", index, len(STAGE_NAMES), detail))
    started = time.perf_counter()
    try:
        yield ctx
    except Exception as exc:
        if hook:
            hook(StageEvent(name, "failed", index, len(STAGE_NAMES),
                            str(exc).splitlines()[0], time.perf_counter() - started))
        raise
    if hook:
        hook(StageEvent(name, "finished", index, len(STAGE_NAMES), ctx.detail,
                        time.perf_counter() - started))


class FixError(RuntimeError):
    """A step of the pipeline failed. The message names the step and the cause."""


@dataclass
class FixResult:
    """Everything the caller needs to review or publish the fix."""

    finding_id: str
    version: str
    base_commit: str
    branch: str
    worktree: Path
    repo: Path
    changed_files: list[str]
    patchinfo_path: str
    patchinfo: PatchInfo
    diff: str
    commit: str = ""
    pushed: bool = False
    remote: str = ""
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "finding_id": self.finding_id,
            "version": self.version,
            "base_commit": self.base_commit,
            "branch": self.branch,
            "worktree": str(self.worktree),
            "repo": str(self.repo),
            "changed_files": self.changed_files,
            "patchinfo_path": self.patchinfo_path,
            "patchinfo": self.patchinfo.as_dict(),
            "commit": self.commit,
            "pushed": self.pushed,
            "remote": self.remote,
            "diff": self.diff,
            "warnings": self.warnings,
        }


def _git(repo: Path, *args: str, check: bool = True) -> str:
    """Run a git command in ``repo`` and return stdout."""
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        timeout=GIT_TIMEOUT_SECONDS,
    )
    if check and proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise FixError(f"`git {' '.join(args)}` failed: {detail}")
    return proc.stdout


def _try_git(repo: Path, *args: str) -> tuple[int, str]:
    """Run git and return (exit code, combined output) without raising."""
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True, text=True, timeout=GIT_TIMEOUT_SECONDS,
    )
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def diff_targets(diff: str) -> list[str]:
    """The repo-relative paths a unified diff writes to."""
    return list(dict.fromkeys(DIFF_TARGET.findall(diff)))


def resolve_ref(repo: Path, version: str) -> tuple[str, str]:
    """Map an affected version to a checkout ref and its commit sha.

    Tries the bare version first, then a ``v``-prefixed tag, so a report saying
    ``12.2.2`` works whether the repo tags it ``12.2.2`` or ``v12.2.2``.
    """
    for ref in (version, f"v{version}"):
        proc = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"],
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
        )
        sha = proc.stdout.strip()
        if proc.returncode == 0 and sha:
            return ref, sha
    raise FixError(
        f"version '{version}' is not a ref in {repo}. Checked '{version}' and 'v{version}'. "
        "Fetch the release tags, or correct <affected><version> in the report."
    )


def _assert_git_repo(repo: Path) -> None:
    if not repo.is_dir():
        raise FixError(f"PAN-OS directory not found: '{repo}'.")
    if not (repo / ".git").exists():
        raise FixError(f"'{repo}' is not a git repository, so no version can be checked out.")


def worktrees_for_branch(repo: Path, branch: str) -> list[Path]:
    """Worktrees that currently have ``branch`` checked out.

    A branch checked out in a worktree cannot be deleted, so --force has to
    release these first.
    """
    listing = _git(repo, "worktree", "list", "--porcelain", check=False)
    found: list[Path] = []
    current: Path | None = None
    for line in listing.splitlines():
        if line.startswith("worktree "):
            current = Path(line[len("worktree ") :])
        elif line.strip() == f"branch refs/heads/{branch}" and current is not None:
            found.append(current)
    return found


def _branch_exists(repo: Path, branch: str) -> bool:
    proc = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"],
        capture_output=True,
        text=True,
        timeout=GIT_TIMEOUT_SECONDS,
    )
    return proc.returncode == 0


def default_branch_name(finding: Finding) -> str:
    """``fix/<finding>-<version>-<timestamp>``.

    The timestamp makes every run a distinct branch, so re-running a finding
    does not need --force and successive attempts can be compared side by side.
    """
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime())
    return f"fix/{finding.slug}-{finding.version}-{stamp}"


def remove_worktree(repo: Path, worktree: Path) -> None:
    """Drop a worktree and its registration, tolerating a partial creation."""
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "remove", "--force", str(worktree)],
        capture_output=True,
        text=True,
        timeout=GIT_TIMEOUT_SECONDS,
    )
    if worktree.exists():
        shutil.rmtree(worktree, ignore_errors=True)
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "prune"],
        capture_output=True,
        text=True,
        timeout=GIT_TIMEOUT_SECONDS,
    )


def apply_fix(
    finding: Finding,
    repo: Path,
    *,
    worktree_dir: Path | None = None,
    branch: str | None = None,
    patchinfo_path: str = DEFAULT_PATCHINFO_PATH,
    patch_type: str | None = None,
    baserole: str | None = None,
    actions: list[str] | None = None,
    revert_actions: list[str] | None = None,
    apply_message: str | None = None,
    revert_message: str | None = None,
    description: str | None = None,
    impacts: list[str] | None = None,
    full_checkout: bool = False,
    commit: bool = True,
    push: bool = True,
    remote: str = "origin",
    force: bool = False,
    on_stage: StageHook | None = None,
    fix_generator: FixGenerator | None = None,
    use_report_patch: bool = False,
) -> FixResult:
    """Check out the affected version, branch, apply the patch, write patchinfo.

    Raises:
        FixError: if any git step fails. The worktree is removed on failure so a
            half-built branch is never left behind.
        PatchInfoError: if the patch metadata is incomplete (see build_patch_info).

    Args:
        on_stage: called as each stage starts, finishes, or fails. The pipeline
            does no printing of its own.
        fix_generator: writes the unified diff. Called for every finding: a
            report's own patch is reference material, not an instruction, because
            a scanner's suggested fix can be wrong or stale.
        use_report_patch: apply the report's patch verbatim instead of
            generating one. Fails if the report supplies none.
        push: push the finished branch to ``remote``. On by default; a branch
            nobody can see is of little use to a reviewer.
        remote: the git remote to push to.
    """
    repo = Path(repo).expanduser().resolve()
    _assert_git_repo(repo)

    # Validate everything that can fail on input before touching the repo: a bad
    # patch type or patchinfo path should fail before a worktree exists.
    _check_patchinfo_path(patchinfo_path)
    # Built once up front purely to validate the metadata (patch type, baserole,
    # warm actions) before anything is created, then rebuilt after the fix
    # exists so the description and impacts can describe what actually changed.
    build_patch_info(
        finding,
        patch_type=patch_type,
        baserole=baserole,
        actions=actions,
        revert_actions=revert_actions,
        apply_message=apply_message,
        revert_message=revert_message,
        description=description,
        impacts=impacts,
    )

    with _stage(on_stage, "resolve version", finding.version) as st:
        st.note(f"clone: {repo}")
        ref, base_commit = resolve_ref(repo, finding.version)
        st.note(f"tag {ref} resolves to {base_commit}")
        st.detail = f"{finding.version} -> {ref} @ {base_commit[:12]}"
    fix_summary = ""
    with _stage(on_stage, "generate fix", finding.file) as st:
        if use_report_patch:
            if finding.needs_generated_fix:
                raise FixError(
                    f"{finding.finding_id}: --use-report-patch was given but the report "
                    "supplies no patch. Drop the flag to generate one."
                )
            st.note("using the report's patch verbatim (--use-report-patch)")
            st.detail = f"report patch, {len(finding.diff.splitlines())} lines"
        elif fix_generator is None:
            raise FixError(
                f"{finding.finding_id}: no fix generator was configured. Pass --model "
                "to generate the patch, or --use-report-patch to trust the report's."
            )
        else:
            reference = finding.guidance.reference_patch if finding.guidance else ""
            st.note(
                f"the report proposes a patch ({len(reference.splitlines())} lines); "
                "using it as reference only"
                if reference else "the report proposes no patch"
            )
            st.note(f"target: {finding.file}" + (f":{finding.line}" if finding.line else ""))
            produced = fix_generator(finding, repo, ref, st.note)
            generated = getattr(produced, "diff", produced)
            fix_summary = getattr(produced, "summary", "") or ""
            if not generated.strip():
                raise FixError(f"{finding.finding_id}: the fix generator returned an empty patch.")
            if reference and generated.strip() == reference.strip():
                st.note("generated patch is identical to the report's")
            elif reference:
                st.note("generated patch differs from the report's")
            finding = _replace(finding, diff=generated)
            st.detail = f"{len(generated.splitlines())} diff lines for {finding.file}"

    targets = diff_targets(finding.diff)
    if not targets:
        raise FixError(
            f"{finding.finding_id}: the patch names no target files "
            "(expected '+++ b/<path>' lines in the unified diff)."
        )

    warnings: list[str] = []
    if finding.file and finding.file not in targets:
        warnings.append(
            f"<location><file> is '{finding.file}' but the diff touches "
            f"{', '.join(targets)} — using the diff."
        )
    if finding.commit and not base_commit.startswith(finding.commit[:12]):
        warnings.append(
            f"report pins commit {finding.commit[:12]} but '{finding.version}' "
            f"resolves to {base_commit[:12]} in this clone."
        )

    branch = branch or default_branch_name(finding)
    if _branch_exists(repo, branch):
        if not force:
            raise FixError(
                f"branch '{branch}' already exists in {repo}. "
                "Pass --force to replace it, or --branch to pick another name."
            )
        # git refuses to delete a branch that a worktree still holds.
        for held in worktrees_for_branch(repo, branch):
            remove_worktree(repo, held)
        _git(repo, "branch", "-D", branch)

    # Derived from the branch, so the two stay in lockstep: the branch name
    # carries a timestamp to keep runs distinct, and a worktree path without it
    # would collide on the second run and defeat that.
    worktree = Path(
        worktree_dir or repo.parent / ".patchgen-worktrees" / branch.replace("/", "-")
    ).expanduser().resolve()
    if worktree.exists():
        if not force:
            raise FixError(
                f"worktree path '{worktree}' already exists. "
                "Pass --force to replace it, or --worktree-dir to pick another path."
            )
        remove_worktree(repo, worktree)

    worktree.parent.mkdir(parents=True, exist_ok=True)

    created = False
    try:
        with _stage(on_stage, "prepare worktree", str(worktree)) as st:
            _git(repo, "worktree", "add", "--no-checkout", "--detach", str(worktree), ref)
            created = True
            cone = _sparsify(worktree, targets, patchinfo_path, full_checkout)
            st.note(
                "full checkout" if full_checkout
                else f"sparse: {', '.join(cone) if cone else 'repository root only'}"
            )
            st.detail = (
                f"{'full checkout' if full_checkout else 'sparse checkout'} at {worktree}"
            )

        with _stage(on_stage, "create branch", branch) as st:
            st.note(f"branching from {ref} @ {base_commit[:12]}")
            _git(worktree, "checkout", "-b", branch, ref)
            st.detail = f"{branch} from {ref}"

        with _stage(on_stage, "apply patch", ", ".join(targets)) as st:
            added = sum(1 for line in finding.diff.splitlines()
                        if line.startswith("+") and not line.startswith("+++"))
            removed = sum(1 for line in finding.diff.splitlines()
                          if line.startswith("-") and not line.startswith("---"))
            st.note(f"{len(targets)} file(s), +{added}/-{removed} lines")
            _apply_patch(worktree, finding)
            for target in targets:
                st.note(f"patched {target}")
            st.detail = ", ".join(targets)

        with _stage(on_stage, "write patchinfo.py", patchinfo_path) as st:
            info = build_patch_info(
                finding,
                patch_type=patch_type,
                baserole=baserole,
                actions=actions,
                revert_actions=revert_actions,
                apply_message=apply_message,
                revert_message=revert_message,
                description=description,
                impacts=impacts,
                fix_summary=fix_summary,
                changed_files=targets,
            )
            st.note(f"PatchType={info.patch_type}, baserole={info.baserole}")
            st.note(f"description: {info.description}")
            if info.patch_type == "warm":
                st.note(f"actions: {', '.join(info.actions or [])}")
            elif info.patch_type == "cold":
                st.note("reboot required")
            written = _write_patchinfo(worktree, patchinfo_path, info)
            for line in info.impacts:
                st.note(f"impact: {line}")
            st.detail = f"{written} (PatchType={info.patch_type})"

        changed = [t for t in targets] + [written]
        with _stage(on_stage, "commit changes", "") as st:
            commit_sha = ""
            if commit:
                st.note(f"staging {', '.join(changed)}")
                _git(worktree, "add", "--", *changed)
                _git(worktree, "commit", "-m", _commit_message(finding, info))
                commit_sha = _git(worktree, "rev-parse", "HEAD").strip()
                diff = _git(worktree, "diff", f"{base_commit}..HEAD")
                st.detail = f"{commit_sha[:12]} ({len(changed)} files)"
            else:
                _git(worktree, "add", "-N", "--", *changed)
                diff = _git(worktree, "diff")
                st.detail = "skipped (--no-commit); changes left staged"

        if False:
            pass

        pushed = False
        with _stage(on_stage, "push branch", branch) as st:
            if not commit:
                st.detail = "skipped — nothing committed to push (--no-commit)"
            elif not push:
                st.detail = "skipped (--no-push)"
            else:
                st.note(f"pushing {branch} to {remote}")
                # A push failure must not discard the work: the branch and its
                # commit already exist locally and can be pushed by hand.
                code, out = _try_git(worktree, "push", "--set-upstream", remote, branch)
                pushed = code == 0
                if pushed:
                    st.detail = f"{remote}/{branch}"
                else:
                    first = (out.strip().splitlines() or ["unknown error"])[-1]
                    st.note(f"push FAILED: {first[:160]}")
                    st.note("the branch and commit exist locally; push by hand once fixed")
                    st.detail = "push failed — branch kept locally"
                    warnings.append(f"push to {remote} failed: {first[:200]}")

        return FixResult(
            finding_id=finding.finding_id,
            version=finding.version,
            base_commit=base_commit,
            branch=branch,
            worktree=worktree,
            repo=repo,
            changed_files=changed,
            patchinfo_path=written,
            patchinfo=info,
            diff=diff,
            commit=commit_sha,
            pushed=pushed,
            remote=remote if pushed else "",
            warnings=warnings,
        )
    except Exception:
        # Never leave a half-applied branch or a stray worktree behind.
        if created:
            remove_worktree(repo, worktree)
        if _branch_exists(repo, branch):
            _git(repo, "branch", "-D", branch, check=False)
        raise


def _sparsify(worktree: Path, targets: list[str], patchinfo_path: str, full: bool) -> list[str]:
    """Materialise only the directories the patch touches, unless full is set.

    Cone mode always keeps root-level files, so a root patchinfo.py needs no
    entry — but one in a subdirectory does, or `git add` rejects it as outside
    the cone.
    """
    if full:
        return []
    cone_paths = [Path(t).parent for t in targets]
    cone_paths.append(Path(patchinfo_path).parent)
    cone = sorted({str(d) for d in cone_paths if str(d) != "."})
    _git(worktree, "sparse-checkout", "init", "--cone")
    if cone:
        _git(worktree, "sparse-checkout", "set", *cone)
    return cone


def _apply_patch(worktree: Path, finding: Finding) -> None:
    """Apply the report's diff, reporting a rejection in the report's terms."""
    proc = subprocess.run(
        ["git", "-C", str(worktree), "apply", "-p1", "--verbose", "-"],
        input=finding.diff,
        capture_output=True,
        text=True,
        timeout=GIT_TIMEOUT_SECONDS,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise FixError(
            f"{finding.finding_id}: the patch does not apply to {finding.version}.\n{detail}\n"
            "The report's diff was probably generated against a different revision."
        )


def _check_patchinfo_path(rel_path: str) -> Path:
    """Validate the patchinfo location before any worktree exists."""
    rel = Path(rel_path)
    if not rel_path.strip() or rel.is_absolute() or ".." in rel.parts:
        raise FixError(f"patchinfo path '{rel_path}' must be relative to the repository root.")
    return rel


def _write_patchinfo(worktree: Path, rel_path: str, info: PatchInfo) -> str:
    rel = _check_patchinfo_path(rel_path)
    target = worktree / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(info.render(), encoding="utf-8")
    return rel.as_posix()


# The PAN-OS repo rejects commits whose subject carries neither a JIRA key nor
# this marker, so it leads every generated subject.
COMMIT_PREFIX = "[NO-JIRA]"


def _commit_message(finding: Finding, info: PatchInfo) -> str:
    label = finding.cve or finding.finding_id
    subject = f"{COMMIT_PREFIX} {finding.title}"
    body = [
        "",
        f"Finding:          {label}",
        f"Affected version: {finding.version}",
        f"Function:         {finding.function}() in {finding.file}",
    ]
    if finding.cwe:
        body.append(f"CWE:              {finding.cwe}")
    body.append(f"Patch type:       {info.patch_type}")
    body.append("")
    body.append(f"Generated by patch-generator from report {finding.finding_id}.")
    return subject + "\n" + "\n".join(body)
