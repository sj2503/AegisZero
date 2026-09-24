# patch-generator

Patch Generator.

For each confirmed vulnerability, generates a validated PAN-OS code patch suitable for the customer device. Produces a concrete, reviewable patch artifact that feeds the `jenkins-build` publish pipeline, and works alongside `knowledge-graph` for impact analysis.

## Apply a fix from a vulnerability report

`patchgen-fix` takes a vuln-scanner report and turns it into a reviewable fix
branch in the PAN-OS clone:

```sh
.venv/bin/patchgen-fix ../vuln-scanner/samples/report-release-12.2.3-shell-exec-xml-injection.json
```

It parses the report, resolves the affected version to a git ref, branches from
that tag, applies the fix, writes `patchinfo.py`, commits, and prints the
resulting diff.

**The fix is always generated.** Both report formats are accepted, and when one
supplies a patch it is used as *reference*, never applied as-is:

| Format | What the report gives |
| --- | --- |
| **XML** | A suggested patch in `<remediation><patch>` — reference (no sample checked in) |
| **JSON** (`report-release-*.json`) | Defect, taint path and prose recommendation; no patch |

A scanner's suggested fix can be wrong, incomplete, or written against a
different revision, so it is offered to the model as one engineer's opinion to
weigh against the code it actually reads. Pass `--use-report-patch` to skip
generation and apply the report's diff verbatim.

This is not hypothetical. On an XSS finding in `LldpDisplayField.js` the report
proposed:

```js
this.el.dom.textContent = v;
```

and the generated fix was:

```js
if (this.rendered) {
    this.el.dom.textContent = v;
}
```

`LldpDisplayField.js` guards every other `this.el.dom` access behind
`this.rendered` (lines 33 and 71); line 41 was the exception. The report's patch
closed the XSS but preserved that latent dereference. The generated one closed
both.

**Your working tree is never touched.** The fix is built in a `git worktree`
that shares the clone's object store, so an 18 GB repository costs about a
second instead of a fresh checkout — and your current branch and uncommitted
changes are left exactly as they were. The worktree is *sparse* by default: only
the directories the patch touches are materialised (~230 KB rather than ~9 GB).
Pass `--full-checkout` when the branch has to be buildable.

### Generating a fix

`patchgen-fix` writes the patch with a LangChain agent:

```sh
.venv/bin/patchgen-fix ../vuln-scanner/samples/report-release-12.2.3-shell-exec-xml-injection.json
```

That sample holds a single finding, so no `--finding-id` is needed. A full
nightly run carries many findings and does require one — `--list-findings`
prints the ids:

```sh
.venv/bin/patchgen-fix <a-full-run>.json --list-findings
.venv/bin/patchgen-fix <a-full-run>.json --finding-id shell-exec-xml-injection
```

The agent is briefed with everything the report knows — the root cause, the
taint path (`origin_to_defect`), the attack path and reachability
(`exploitability`), what the attacker must control (`preconditions`,
`exploit_requirements`), the reproduction steps, the suggested mitigations, the
CVSS vector and the triage verdict. It is told the fix must break that
reproduction *even when the attacker controls every input the preconditions
grant them*, without changing behaviour for well-formed input.

It reads the flagged code at the affected release through read-only tools
(`read_file`, `search_code`, `list_directory`), then proposes the change as an
exact `old_code` → `new_code` pair plus a one-line summary.

**The diff is computed here, not written by the model.** Line numbers, hunk
headers and line endings are mechanical details a model gets wrong, and a
malformed diff is indistinguishable from a wrong fix once it fails to apply.

Each proposal then has to survive two gates.

**Mechanical checks** — the file exists at the release; `old_code` occurs
exactly once (so the edit is unambiguous); the replacement changes something;
the flagged defect snippet is **gone** from the patched file (a guard added
beside a sink that is left intact fixes nothing); and the resulting diff passes
`git apply --check` against pristine source.

**Adversarial review** — a second agent, with its own file access and no stake
in the patch, walks the attack path and the reproduction steps against the
*patched* code and answers three questions: does it close the vulnerability,
does it break correct behaviour, is it valid code. It is told to look for the
reason the patch is wrong and approve only if it cannot find one. A patch that
narrows the attack but leaves a path open is rejected.

Either gate failing sends the reason back to the author as the tool result, and
the loop runs again — up to `--max-attempts` (default 10). Nothing unverified
is ever emitted. `--no-review` skips the second gate; if the reviewer itself is
unreachable the verified patch is still accepted rather than lost.

`--finding-id` is only needed when a report holds more than one finding; a
single-finding report is unambiguous and runs without it. Use `--list-findings`
to see what a run contains, and `--use-report-patch` to skip generation and
apply the report's own diff.

Generation runs on every report, so it needs the extra dependencies and a
gateway:

```sh
.venv/bin/pip install -e '.[fixgen]'
```

| Variable | Meaning |
| --- | --- |
| `PATCHGEN_MODEL` | Model that writes the patch and reviews it. Default `claude-opus-5` |
| `PATCHGEN_API_KEY` | Gateway key |
| `PATCHGEN_API_BASE` | OpenAI-compatible endpoint; `/v1` is appended |
| `SSL_CERT_FILE` | CA bundle, if the network intercepts TLS |

### Progress

Each of the seven stages is logged to stderr as it starts and finishes, so a run
is visible while it happens. stdout stays a clean, pipeable diff.

```
[1/8] parse report       ... started
                             - format: JSON scanner run
                             - title: OS Command Injection via XML Node Values in shell_exec
                             - weakness: CWE-78, severity high
                             - report supplies no patch
[1/8] parse report       ... done (0.00s)  shell-exec-xml-injection -> .../PredefinedPDF.php (12.2.3)
[2/8] resolve version    ... started
                             - clone: /Users/shojain/PanOS/panos
                             - tag 12.2.3 resolves to 0d71ec1e9d0889cdce2aa5ee2f66499c101073a2
[2/8] resolve version    ... done (0.02s)  12.2.3 -> 12.2.3 @ 0d71ec1e9d08
[3/8] generate fix       ... started
                             - the report proposes no patch
                             - target: src/mgmt/ui/htdocs/php/include/PredefinedPDF.php:262
                             - model claude-opus-5 via https://litellm.anton-dev.pan.run
                             - budget: up to 6 proposals
                             - tool read_file({"path": ".../PredefinedPDF.php", "start_line": 200, "end_line": 290})
                             -   -> 92 lines
                             - proposal 1: replace 9 lines in .../PredefinedPDF.php
                             -   rationale: The XML node value was interpolated into a shell command …
                             -   verifying: snippet is unique, patch applies to pristine source
                             -   accepted: +12/-7 lines
[3/8] generate fix       ... done (15.89s)  35 diff lines for .../PredefinedPDF.php
[4/8] prepare worktree   ... started
                             - sparse: src/mgmt/ui/htdocs/php/include
[4/8] prepare worktree   ... done (0.06s)  sparse checkout at .../shell-exec-xml-injection-12.2.3
[5/8] create branch      ... started
                             - branching from 12.2.3 @ 0d71ec1e9d08
[5/8] create branch      ... done (1.10s)  fix/shell-exec-xml-injection-12.2.3 from 12.2.3
[6/8] apply patch        ... started
                             - 1 file(s), +12/-7 lines
                             - patched src/mgmt/ui/htdocs/php/include/PredefinedPDF.php
[6/8] apply patch        ... done (0.02s)  src/mgmt/ui/htdocs/php/include/PredefinedPDF.php
[7/8] write patchinfo.py ... started
                             - PatchType=hot, baserole=releng
                             - impacts: shell-exec-xml-injection
[7/8] write patchinfo.py ... done (0.00s)  patchinfo.py (PatchType=hot)
[8/8] commit changes     ... started
                             - staging .../PredefinedPDF.php, patchinfo.py
[8/8] commit changes     ... done (0.21s)  aa90b6a5b451 (2 files)
```

Every stage logs its sub-steps as it runs — which clone and commit were
resolved, which tools the model called, why a proposal was rejected, what was
staged. Stage 3 is the slow one, so it reports the model, the attempt budget,
each tool call, and the verifier's verdict as they happen.

A stage that fails is reported as `FAILED` with the reason, and the pipeline
removes the worktree and branch so no half-built state is left behind. Use `-q`
to suppress the log and the summary, leaving only the diff.

### Setup

1. **Install** (the `.venv` here is already set up; to rebuild it):

   ```sh
   python3 -m venv .venv
   .venv/bin/pip install -e '.[dev]'
   ```

2. **Configure** — optional; the defaults work if the PAN-OS clone is in one of
   the expected places.

   | Variable | Required | Meaning |
   | --- | --- | --- |
   | `PATCHGEN_PANOS_DIR` | no | PAN-OS git clone. Defaults to the first of `/Users/shojain/PanOS/panos`, `<repo root>/panos` that exists |

   Copy `.env.example` to `.env` to set it persistently.

### Options

| Flag | Meaning |
| --- | --- |
| `--list-findings` | List a JSON report's findings and exit |
| `--finding-id` | Which finding, when the report holds several |
| `--report-version` | Release the report targets, overriding what a JSON run says |
| `--model` | Model that writes and reviews the patch. Overrides `PATCHGEN_MODEL` |
| `--max-attempts` | Proposals the model may make before giving up. Default 6 |
| `--use-report-patch` | Apply the report's diff verbatim instead of generating one |
| `--panos-dir` | PAN-OS clone. Overrides `PATCHGEN_PANOS_DIR` |
| `--branch` | Branch name. Default `fix/<finding-id>-<version>` |
| `--worktree-dir` | Where to check out. Default `<clone parent>/.patchgen-worktrees/<id>-<version>` |
| `--patchinfo-path` | Where to write patchinfo.py. Default `patchinfo.py` at the repo root |
| `--patch-type` | `hot` (default), `warm`, `cold` |
| `--action` / `--revert-action` | Repeatable. Required for `warm` |
| `--description` / `--impact` | Override the generated patchinfo text |
| `--full-checkout` | Materialise the whole tree instead of the patched directories |
| `--no-commit` | Leave the work staged on the branch |
| `--force` | Replace an existing branch/worktree of the same name |
| `--cleanup` | Remove the worktree afterwards; the branch survives |
| `--json` | Machine-readable result, for the `jenkins-build` handoff |
| `-q` | Only the diff — no stage log, no summary |

Exit codes: `0` success, `1` a git step failed, `2` the report, metadata, or
configuration is bad.

### patchinfo.py

Generated from the report *and the fix that was actually applied*, in the form
the PAN-OS patch build expects:

```python
patchinfo = {
  "description": "This is patch for 12.2.3 - shell-exec-xml-injection: Replaces the shell_exec() date conversion of the XML-derived slabbed-receive_time value with a numeric-validated native PHP gmdate() call, removing the shell command injection vector.",
  "impacts": [
    "Management web interface: src/mgmt/ui/htdocs/php/include/PredefinedPDF.php",
    "Fixes CWE-78 (OS Command Injection) — OS Command Injection via XML Node Values in shell_exec",
    "Tracked as shell-exec-xml-injection",
  ],
  "base": None,
  "baserole" : "releng",
  "apply-message": "System Refresh, you will be logged out",
  "revert-message": "System Refresh, you will be logged out",
  "publish": {
    "PatchType": "hot"
  }
}
```

**description** keeps the house prefix (`This is patch for <version> - <id>`)
and then says what the patch changes. The sentence comes from the model as part
of the verified proposal, so it describes the applied change rather than the
defect. Without a generated fix it falls back to the finding's title.

**impacts** answers "what should I regression-test": the subsystem and the files
actually touched (grouped, derived from the path), the weakness closed, and the
tracking id. `patchinfo.py` itself is never listed.

Both are still overridable with `--description` and `--impact`, or from the
report's `<patch-metadata>`.

`base` is always `None` — Jenkins defines it. The three patch types differ in
what the dict carries:

| Type | What it needs | patchinfo |
| --- | --- | --- |
| `hot` *(default)* | UI refresh only | no `actions`, no `reboot` |
| `warm` | daemon restart | `actions` / `revert-actions` |
| `cold` | reboot | `"reboot": "yes"`, no actions |

A **warm patch will not be generated without `--action`**. The daemon to restart
is never inferred from the source path: the wrong restart command runs on a live
firewall, so it has to be stated, either on the command line or in the report's
`<remediation><patch-metadata>`.

Precedence for every patchinfo field is **CLI → report → default**.

### Report format

See `backend/vuln-scanner/samples/`. The pipeline needs
`<affected><version>`, `<location><file>`, `<location><function name=…>` and a
`<remediation><patch format="unified-diff">` holding the diff in `CDATA`.
`<tracking-id>` (a PAN ticket) is used for the patchinfo description and
impacts, falling back to `<cve>` then the finding id. An optional
`<remediation><patch-metadata>` can carry `patch-type`, `baserole`, `actions`,
`revert-actions`, `apply-message`, `revert-message`, `impacts`, `description`.

**CRLF sources are not supported.** XML normalises CR to LF, so a patch for a
file with CRLF line endings cannot survive the round trip through the report and
will not apply. Both literal CRLF in `CDATA` and the `&#13;` character reference
are flattened by the parser.

### Layout

```
src/patch_generator/
  vulnreport.py   parse the report XML into a Finding
  jsonreport.py   parse the scanner's JSON run into a Finding (no patch)
  fixgen.py       LangChain agent that writes and verifies a patch
  patchinfo.py    build and render patchinfo.py
  vulnfix.py      worktree, branch, apply, commit — with stage reporting
  fix_cli.py      the patchgen-fix command
  config.py       locate the PAN-OS clone
```

### Tests

Offline — throwaway git repos in `tmp_path`, with the model faked, so no
network, no key and no PAN-OS checkout are needed:

```sh
.venv/bin/python -m pytest tests/ -q
```

### Troubleshooting

**`a content filter on the '<model>' deployment blocked this request`** —
filters on the internal gateway are attached per deployment, not gateway-wide,
and they change over time. Same prompt shape, same key, varying only the model
and the date:

| Model | 2026-09-19 | 2026-09-20 |
| --- | --- | --- |
| `claude-opus-5` | 0/30 — `finish_reason=content_filter`, 0 tokens | **13/13 pass** |
| `claude-opus-4-8` | 4/4 pass | — |
| `claude-sonnet-5` | 8/8 pass | — |

Retrying the same deployment does not help and rephrasing is not the fix —
switch models: `--model claude-opus-4-8`. Treat the measurement as perishable
in both directions: re-test a blocked deployment before routing around it for
good, and do not assume today's working model keeps working.

**`Invalid model name passed in model=...`** — `/v1/models` lists ids that are
not provisioned for this key (`claude-sonnet-4-5`, `claude-opus-4-1` among
them). Pick another.

**`` `temperature` is deprecated for this model ``** — the Claude deployments
behind this gateway reject it, so it is not sent. Runs are therefore not
reproducible: two runs on the same finding can produce different, equally valid
patches.

**`CERTIFICATE_VERIFY_FAILED`** — the network intercepts TLS. `SSL_CERT_FILE`
must point at a bundle trusting the corporate root; `.env` sets it to
`corp-ca.pem` in this directory. To rebuild it:

```sh
security find-certificate -a -p /Library/Keychains/System.keychain \
    /System/Library/Keychains/SystemRootCertificates.keychain > corp-ca.pem
.venv/bin/python -c "import certifi; print(open(certifi.where()).read(), end='')" >> corp-ca.pem
```
