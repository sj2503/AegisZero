"""Command line entry point: ``patchgen-fix <report.xml>``.

Turns a vuln-scanner report into a fix branch in the PAN-OS repository:
resolve the affected version, branch from it, apply the report's patch, and
write the patchinfo.py that drives the PAN-OS patch build.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from .config import resolve_panos_dir
from .jsonreport import list_findings, parse_json_report
from .fixgen import DEFAULT_MAX_ATTEMPTS, DEFAULT_MODEL, FixGenerationError, generate_fix
from .patchinfo import DEFAULT_PATCH_TYPE
from .vulnfix import (
    DEFAULT_PATCHINFO_PATH,
    STAGE_NAMES,
    FixError,
    FixResult,
    StageEvent,
    apply_fix,
    remove_worktree,
)
from .vulnreport import VALID_PATCH_TYPES, ReportError, parse_single_finding

_NAME_WIDTH = max(len(name) for name in STAGE_NAMES)


def _render_stage(event: StageEvent) -> str:
    """One line per transition; sub-steps are indented under their stage."""
    head = f"[{event.index}/{event.total}] {event.name:<{_NAME_WIDTH}}"
    if event.status == "note":
        return f"{' ' * len(head)}     - {event.detail}"
    if event.status == "started":
        return f"{head} ... started"
    marker = "done" if event.status == "finished" else "FAILED"
    line = f"{head} ... {marker} ({event.seconds:.2f}s)"
    return f"{line}  {event.detail}" if event.detail else line


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="patchgen-fix",
        description="Apply a vulnerability report's patch to a PAN-OS release branch.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "The PAN-OS working tree is never touched: the fix is built in a\n"
            "git worktree that shares the clone's object store, sparse by default."
        ),
    )
    parser.add_argument(
        "report",
        help="Vulnerability report from vuln-scanner: XML (carries the patch) or JSON (patch is generated).",
    )
    parser.add_argument(
        "--list-findings",
        action="store_true",
        help="List the findings in a JSON report and exit.",
    )
    parser.add_argument(
        "--report-version",
        default=None,
        help="Release the report targets. Overrides the version inferred from a JSON run.",
    )
    parser.add_argument(
        "--finding-id",
        default=None,
        help="Which finding to act on, when the report holds more than one.",
    )
    parser.add_argument(
        "--panos-dir",
        default=None,
        help="PAN-OS git clone. Overrides PATCHGEN_PANOS_DIR.",
    )
    parser.add_argument("--branch", default=None, help="Branch name. Default: fix/<id>-<version>.")
    parser.add_argument(
        "--worktree-dir",
        default=None,
        help="Where to place the checkout. Default: <clone parent>/.patchgen-worktrees/<id>-<version>.",
    )
    parser.add_argument(
        "--patchinfo-path",
        default=DEFAULT_PATCHINFO_PATH,
        help=f"Where to write patchinfo.py, relative to the repo root. "
        f"Default: {DEFAULT_PATCHINFO_PATH}.",
    )

    meta = parser.add_argument_group("patchinfo metadata (overrides the report)")
    meta.add_argument(
        "--patch-type",
        choices=VALID_PATCH_TYPES,
        default=None,
        help=f"hot (UI refresh), warm (daemon restart), cold (reboot). Default: {DEFAULT_PATCH_TYPE}.",
    )
    meta.add_argument("--baserole", choices=("releng", "devel"), default=None, help="Default: releng.")
    meta.add_argument(
        "--action",
        action="append",
        dest="actions",
        default=None,
        metavar="CMD",
        help="Command run on apply, e.g. 'masterd mgmtsrvr restart'. Repeatable. Required for warm.",
    )
    meta.add_argument(
        "--revert-action",
        action="append",
        dest="revert_actions",
        default=None,
        metavar="CMD",
        help="Command run on revert. Repeatable. Defaults to --action.",
    )
    meta.add_argument(
        "--description",
        default=None,
        help="patchinfo description. Default: 'This is patch for <version> - <id>'.",
    )
    meta.add_argument(
        "--impact",
        action="append",
        dest="impacts",
        default=None,
        metavar="TEXT",
        help="What the patch impacts. Repeatable. Default: the tracking id.",
    )
    meta.add_argument("--apply-message", default=None, help="Message shown when applying.")
    meta.add_argument("--revert-message", default=None, help="Message shown when reverting.")

    gen = parser.add_argument_group(
        "fix generation (runs for every report; a report's own patch is only a reference)"
    )
    gen.add_argument(
        "--model",
        default=None,
        help="Model that writes the patch. Overrides PATCHGEN_MODEL.",
    )
    gen.add_argument(
        "--max-attempts",
        type=int,
        default=None,
        help=f"Proposals the model may make before giving up. Default {DEFAULT_MAX_ATTEMPTS}.",
    )
    gen.add_argument(
        "--no-review",
        action="store_true",
        help="Skip the adversarial review of the generated patch (faster, weaker).",
    )
    gen.add_argument(
        "--use-report-patch",
        action="store_true",
        help="Apply the report's own patch verbatim instead of generating one. "
        "Off by default: a scanner's suggested fix can be wrong or stale.",
    )

    behaviour = parser.add_argument_group("behaviour")
    behaviour.add_argument(
        "--full-checkout",
        action="store_true",
        help="Materialise the whole tree (~9 GB) instead of only the patched directories.",
    )
    behaviour.add_argument(
        "--no-push",
        action="store_true",
        help="Do not push the finished branch. Pushing is the default.",
    )
    behaviour.add_argument(
        "--remote",
        default="origin",
        help="Remote to push the branch to. Default: origin.",
    )
    behaviour.add_argument(
        "--no-commit",
        action="store_true",
        help="Leave the changes staged but uncommitted on the branch.",
    )
    behaviour.add_argument(
        "--force",
        action="store_true",
        help="Replace an existing branch or worktree of the same name.",
    )
    behaviour.add_argument(
        "--cleanup",
        action="store_true",
        help="Remove the worktree when done. The branch survives in the clone.",
    )
    behaviour.add_argument("--json", action="store_true", help="Emit the result as JSON.")
    behaviour.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Suppress the stage log and summary; print only the diff.",
    )
    return parser


def _report(result: FixResult, *, quiet: bool) -> None:
    """Human-readable summary, then the diff."""
    if not quiet:
        out = sys.stdout
        print(f"finding    {result.finding_id}", file=out)
        print(f"version    {result.version}  ({result.base_commit[:12]})", file=out)
        print(f"branch     {result.branch}", file=out)
        print(f"worktree   {result.worktree}", file=out)
        print(f"patch type {result.patchinfo.patch_type}", file=out)
        if result.commit:
            print(f"commit     {result.commit[:12]}", file=out)
        print(f"pushed     {result.remote + '/' + result.branch if result.pushed else 'no'}", file=out)
        print(f"files      {', '.join(result.changed_files)}", file=out)
        for warning in result.warnings:
            print(f"warning:   {warning}", file=sys.stderr)
        print(file=out)
    print(result.diff, end="" if result.diff.endswith("\n") else "\n")


def _is_json_report(path: str) -> bool:
    if path.lower().endswith(".json"):
        return True
    if path.lower().endswith(".xml"):
        return False
    try:  # fall back to sniffing the first non-space character
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read(2048).lstrip()[:1] in "{["
    except OSError:
        return False


def _load_report(args):
    """Parse the report, picking the reader from its format."""
    if _is_json_report(args.report):
        return parse_json_report(
            args.report, finding_id=args.finding_id, version=args.report_version
        )
    finding = parse_single_finding(args.report, args.finding_id)
    if args.report_version:
        from dataclasses import replace

        finding = replace(finding, version=args.report_version)
    return finding


def _make_generator(args):
    """The fix generator. Runs for every finding unless --use-report-patch."""
    if args.use_report_patch:
        return None

    model = args.model or os.environ.get("PATCHGEN_MODEL", "").strip() or DEFAULT_MODEL
    # The gateway addresses deployments by model-group name; the provider
    # prefix LiteLLM's own SDK wants is not part of it.
    model = model.split("/", 1)[-1]
    api_key = os.environ.get("PATCHGEN_API_KEY", "").strip() or None
    api_base = os.environ.get("PATCHGEN_API_BASE", "").strip() or None

    def generate(finding, repo, ref, note):
        # The whole GeneratedFix, not just .diff: its summary becomes the
        # patchinfo description, so returning the diff alone loses it.
        return generate_fix(
            finding,
            repo,
            ref,
            model=model,
            api_key=api_key,
            api_base=api_base,
            max_attempts=args.max_attempts or DEFAULT_MAX_ATTEMPTS,
            review=not args.no_review,
            on_event=note,
        )

    return generate


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)

    if args.list_findings:
        try:
            for fid, title in list_findings(args.report):
                print(f"{fid}\t{title}")
        except Exception as exc:
            print(f"error: cannot list findings: {exc}", file=sys.stderr)
            return 2
        return 0

    # Stage log goes to stderr so stdout stays a clean, pipeable diff.
    log = (lambda msg: print(msg, file=sys.stderr, flush=True)) if not args.quiet else None
    on_stage = (lambda event: log(_render_stage(event))) if log else None

    try:
        repo = resolve_panos_dir(args.panos_dir)

        # Stage 1 lives here because parsing happens before the pipeline starts.
        parse_start = time.perf_counter()
        if on_stage:
            on_stage(StageEvent("parse report", "started", 1, len(STAGE_NAMES), args.report))
        try:
            finding = _load_report(args)
        except ReportError as exc:
            if on_stage:
                on_stage(StageEvent("parse report", "failed", 1, len(STAGE_NAMES),
                                    str(exc).splitlines()[0], time.perf_counter() - parse_start))
            raise
        if on_stage:
            note = lambda msg: on_stage(StageEvent("parse report", "note", 1, len(STAGE_NAMES), msg))
            note(f"format: {'JSON scanner run' if _is_json_report(args.report) else 'XML report'}")
            note(f"title: {finding.title}")
            note(
                f"weakness: {finding.cwe or 'unspecified'}"
                + (f", severity {finding.severity}" if finding.severity else "")
            )
            note(
                "report supplies a patch (reference only)"
                if not finding.needs_generated_fix
                else "report supplies no patch"
            )
            on_stage(StageEvent(
                "parse report", "finished", 1, len(STAGE_NAMES),
                f"{finding.finding_id} -> {finding.file} ({finding.version})",
                time.perf_counter() - parse_start,
            ))

        result = apply_fix(
            finding,
            repo,
            fix_generator=_make_generator(args),
            use_report_patch=args.use_report_patch,
            worktree_dir=Path(args.worktree_dir) if args.worktree_dir else None,
            branch=args.branch,
            patchinfo_path=args.patchinfo_path,
            patch_type=args.patch_type,
            baserole=args.baserole,
            actions=args.actions,
            revert_actions=args.revert_actions,
            apply_message=args.apply_message,
            revert_message=args.revert_message,
            description=args.description,
            impacts=args.impacts,
            full_checkout=args.full_checkout,
            commit=not args.no_commit,
            push=not args.no_push,
            remote=args.remote,
            force=args.force,
            on_stage=on_stage,
        )
    except ValueError as exc:
        # Bad input or configuration — ReportError and PatchInfoError are both
        # ValueError subclasses, as is the missing-directory error from
        # resolve_panos_dir. All are actionable, so no traceback.
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except (FixError, FixGenerationError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # unexpected git/filesystem failure
        print(f"error: fix pipeline failed: {exc}", file=sys.stderr)
        return 1

    if args.cleanup:
        remove_worktree(result.repo, result.worktree)

    if args.json:
        print(json.dumps(result.as_dict(), indent=2))
    else:
        _report(result, quiet=args.quiet)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
