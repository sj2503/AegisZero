# vuln-scanner

Nightly Vulnerability Scanner.

Runs on a schedule against the PAN-OS repository and surfaces CVEs directly in source code. Scan output is handed to `patch-generator` for contextualized remediation. Every discovered CVE is pushed to the dashboard, flipping the perimeter state to **RED**.

## SCAN phase

This is the pipeline's first phase. It is a pure **selector**: it fetches the nightly Halo/NFAID scan report artifact from Jenkins, picks the single target finding, and hands that finding's **entire** JSON record to the downstream fix-generation phase. It does no interpretation — the fix-generation phase runs an LLM over the raw finding to produce the title, severity, fix, and the dashboard/Slack header.

Flow:

1. **Fetch** the report artifact from Jenkins over the authenticated REST API.
2. **Select** the target finding (by unique `id`, with a title + CWE + file-path fallback).
3. **Hand off** the raw finding (+ minimal scan context) via `ctx.summary`; it is streamed to the dashboard over SSE and consumed by `patch-generator`.

### Files

| File | Purpose |
| --- | --- |
| `runner.py` | The SCAN phase entry point (`run(ctx)`): fetch → select → hand off. Loaded by the server's `runners.py`. |
| `jenkins_artifact.py` | Fetches the artifact from Jenkins (Basic auth, internal TLS, proxy bypass). |
| `report_parser.py` | Selects the target finding and packages the raw record for `ctx.summary`. |

### Artifact

The report is a Jenkins build artifact. The demo default is:

- **Job:** `PANOS ▸ Halo Scan ▸ Halo Scan`
- **Build:** `#43`
- **Artifact:** `report-release-12.2.3.json`
- **URL:** `https://eng-jenkins.paloaltonetworks.local/jenkins/job/PANOS/job/Halo%20Scan/job/Halo%20Scan/43/artifact/report-release-12.2.3.json`

Fetch details:
so
- **Auth:** HTTP Basic Auth with `JENKINS_USERNAME` + `JENKINS_API_TOKEN` — the shared server-wide Jenkins account (same creds as `scripts/jenkins_api`, also used by the publish phase).
- **TLS:** verification disabled — the internal Jenkins presents an internal cert.
- **Proxy:** the request bypasses any ambient `HTTP(S)_PROXY` (`trust_env=False`) so it reaches the internal `.local` host directly. The host is only reachable on the corp network / VPN.

### Report shape

The report JSON has a top-level `findings` list (36 findings in the demo build). Each finding carries `id`, `title`, `description`, `cwe`, per-path `severity`/`cvss`, `code_locations` (file + line + snippet), `fix_recommendation`, taint flow (`origin_to_defect`), `mitigations`, and a classification verdict.

### Target selection

The demo target is:

- **Title:** OS Command Injection via XML Node Values in shell_exec
- **CWE:** CWE-78
- **File:** `src/mgmt/ui/htdocs/php/include/PredefinedPDF.php` (defect at line 262)
- **Finding id:** `shell-exec-xml-injection`

`report_parser.select_finding()` matches on the unique `id` first, then falls back to title + CWE + file path (the file path disambiguates the two CWE-78 command-injection findings in the report). `build_scan_output()` then packages the result **without deriving or dropping anything**: the complete raw finding is placed under `summary["finding"]` and minimal report provenance under `summary["scan"]`. Everything else — title, severity, the actual fix, the human-readable header — is produced downstream by the fix-generation phase's LLM.

### Configuration

The SCAN phase runs inside the AegisZero server process, which loads its environment from `backend/server/.env`. **Add the Jenkins credentials and scan settings there** — see `backend/server/.env.example` for the documented template. This component does not have its own `.env`.

| Variable | Required | Purpose |
| --- | --- | --- |
| `JENKINS_USERNAME` | yes (live run) | Jenkins Basic-auth username. Shared server-wide Jenkins account (also used by the publish phase). |
| `JENKINS_API_TOKEN` | yes (live run) | Jenkins API token for the same account. |
| `HALO_SCAN_ARTIFACT_URL` | no | Scan-specific artifact URL. Defaults to the demo build above. Namespaced (`HALO_SCAN_*`) so it won't collide with other Jenkins URLs. |
| `HALO_SCAN_REPORT_FALLBACK` | no | Local report used when Jenkins is unreachable. Defaults to `reports/report-release-12.2.3.json` at the repo root. |

### Offline / off-VPN fallback

The internal Jenkins host is only reachable on the corp network / VPN. If the fetch fails, the SCAN phase falls back to a local copy of the report (`HALO_SCAN_REPORT_FALLBACK`, or `reports/report-release-12.2.3.json` at the repo root) so the demo always runs.
