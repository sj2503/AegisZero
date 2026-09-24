# panos-mcp

PAN-OS MCP — the control plane.

Wraps the PAN-OS **XML API** as a typed [FastMCP](https://gofastmcp.com) tool layer. Used to fetch details from Panorama and firewalls and trigger operational (`op`) commands across a fleet of devices. New XML API endpoints are added here as use cases require.

The server runs on **streamable-http** by default.

---

## What it does

- **Device inventory** — credentials (username/password + IP) for multiple devices live in `devices.yaml`.
- **API key generation + caching (internal only)** — at startup, the MCP generates an XML API key per device via
  `curl -k -X GET "https://<IP>/api/?type=keygen&user=<user>&password=<pass>"` (equivalent), caches it in-process, and reuses it for every subsequent `op` call. **Keys and credentials are never exposed** — not as a tool, not as a tool argument, and not in any tool output. The model only ever passes a device identifier (name or IP) plus command args, and gets command output back. Keys are transparently regenerated internally if a call fails auth.
- **No generic "run any command" tool** — every exposed tool wraps one specific, reviewed op command. `OpDispatcher.run_cli`/`run_xml` (in `dispatcher.py`) are the shared internal primitives every tool is built on, but they are **not** exposed directly — the agent-facing surface is limited to what's explicitly curated below. Adding support for a new op command means adding a new specific tool, not opening up a raw dispatcher.
- **Panorama vs. firewall via one tool set** — every single-device tool takes an optional `target` (a firewall serial number). Omit it to run directly against `device` (a standalone firewall, or Panorama itself). Set it to run the same command *through* Panorama on an attached firewall, via the XML API's `target=<serial>` redirect — mirroring `curl ".../api/?...&target=<serial>&cmd=..."`. No separate "Panorama tools" vs. "firewall tools" — the tool is the same, only the arguments differ.

### Tools exposed

| Tool | PAN-OS command | Args |
| --- | --- | --- |
| `list_devices` | — (name/host only, no secrets) | — |
| `show_system_info` | `show system info` | `device`, `target=None` |
| `show_jobs_all` | `show jobs all` | `device`, `target=None` |
| `show_job` | `show jobs id <job_id>` | `device`, `job_id`, `target=None` |
| `show_config_candidate` | `show config candidate` | `device`, `target=None` |
| `patch_check` | `request system patch check` | `device`, `target=None` |
| `patch_download` | `request system patch download version <v>` | `device`, `version`, `target=None` |
| `patch_install` | `request system patch install version <v>` | `device`, `version`, `target=None` |
| `patch_apply` | `request system patch apply` | `device`, `target=None` |
| `patch_revert` | `request system patch revert version <v>` | `device`, `version`, `target=None` |
| `wait_for_job` | polls `show jobs id <job_id>` until `FIN` | `device`, `job_id`, `interval`, `timeout`, `target=None` |
| `show_devices_connected` | `show devices connected` (Panorama only) | `device` |
| `batch_patch_install` | `request batch patch install devices <serials> file <f>` (Panorama only) | `device`, `serials`, `file` |
| `batch_patch_apply` | `request batch patch apply devices <serials>` (Panorama only) | `device`, `serials` |
| `batch_patch_revert` | `request batch patch revert devices <serials>` (Panorama only) | `device`, `serials` |
| `upgrade_check_generate` | `request upgrade-check generate [description <d>]` | `device`, `description=None`, `target=None` |
| `upgrade_check_report_list` | `request upgrade-check report list` | `device`, `target=None` |
| `upgrade_check_report_view` | `request upgrade-check report view report-name <n>` | `device`, `report_name`, `target=None` |
| `upgrade_check_report_delete` | `request upgrade-check report delete report-name <n>` | `device`, `report_name`, `target=None` |
| `upgrade_check_report_edit_description` | `request upgrade-check report edit-description report-name <n> description <d>` | `device`, `report_name`, `description`, `target=None` |
| `batch_upgrade_check_generate` | `request batch upgrade-check generate devices <names>` (Panorama only) | `device`, `devices`, `description=None` |
| `batch_upgrade_check_report_list` | `request batch upgrade-check report list` (Panorama only) | `device` |
| `batch_upgrade_check_report_view` | `request batch upgrade-check report view report-names <names>` (Panorama only) | `device`, `report_names` |
| `batch_upgrade_check_report_delete` | `request batch upgrade-check report delete device <d> report-name <n>` (Panorama only) | `device`, `managed_device`, `report_name` |

Every tool takes a `device` — either its friendly `name` (e.g. `panorama`) or its management IP. This is always the box the MCP connects to (mints/reuses the API key for); `target`, when set, is the serial of the firewall attached to that Panorama that should actually run the command.

### Pre/post upgrade checks

An *upgrade check report* is a health snapshot stored on the device. The point of
it is the pair: take one before a change, one after, and read the difference.

```
1.  upgrade_check_generate      device=fw-edge-01  description="pre-upgrade 11.2.4"
2.  upgrade_check_report_list   device=fw-edge-01        -> note the new report's name
3.  ... perform the patch/upgrade ...
4.  upgrade_check_generate      device=fw-edge-01  description="post-upgrade 11.2.4"
5.  upgrade_check_report_view   device=fw-edge-01  report_name=<pre>
6.  upgrade_check_report_view   device=fw-edge-01  report_name=<post>
```

There is no device-side "compare" command — step 5/6 is how you compare. Across a
Panorama-managed fleet, `batch_upgrade_check_generate` does steps 1 and 4 for up to
200 devices at once and `batch_upgrade_check_report_view` reads several reports in
one call.

Two things differ from the batch **patch** tools, both dictated by the op schema:

* `batch_upgrade_check_generate` takes `devices` as a list of `<member>` elements,
  where `batch_patch_install` takes one comma-separated string. They are not
  interchangeable.
* It runs asynchronously on Panorama and returns a `job_id` — poll it with
  `wait_for_job` before reading the reports. The single-device
  `upgrade_check_generate` returns its result directly.

The feature must be enabled on the device (`cfg.feature.hcr`). When it isn't, the
device replies with an error saying so, surfacing as `status="error"`.

### Output shape and error handling

Every tool returns `status`/`result` with the same meaning everywhere: whether *that specific request* was answered successfully by PAN-OS, and its output (or error message, if not) — e.g. `patch_check` on a bad device name comes back as `status: "error"`, `result: "..."`, not as a raised exception. A raised exception (surfaced by the MCP client as a tool-call error, e.g. `fastmcp.Client`'s `ToolError`) only happens for a genuine tool-call failure — the device unreachable, an unparseable response, or a keygen/auth failure — never for PAN-OS validly answering "no" to a request.

The patch `download`/`install`/`apply`/`revert` tools (single-device and batch) return a `job_id` in their output; poll it to completion with `wait_for_job` — pass the same `target` used to enqueue the job, since job ids are local to whichever box ran the command. `wait_for_job`'s `status`/`result` follow the same convention above (did the `show jobs id` query itself succeed); once `status == "success"`, check `job_status` (`PEND`/`ACT`/`FIN`) and `job_result` (`OK`/`FAIL`) for the polled job's own outcome — these are `None` when the query itself failed (e.g. an unknown job id), since there's no job data to report.

The batch tools only make sense against Panorama: `serials` is a list of firewall serial numbers (discover them with `show_devices_connected`), joined into the comma-separated `devices` value the CLI/API expects (`<devices>s1,s2</devices>`, matching `request batch patch install devices <s1>,<s2> file <f>`).

> Key generation is **not** a tool. It happens once at startup and is kept entirely internal, so the model/MCP client never sees a token or any credential.

Need a command that isn't wrapped yet? Add a new small `OpDispatcher` method (supplying just that command's XML fragment — see `patch_revert` for the smallest example) plus a matching `@mcp.tool`, following the existing pattern. Don't expose the dispatcher directly.

---

## Configuration

### 1. Device inventory

Copy the example and fill in real credentials:

```bash
cp devices.example.yaml devices.yaml
```

```yaml
devices:
  - name: panorama
    host: 10.0.0.10
    username: admin
    password: "your-password"
    verify_ssl: false   # PAN-OS boxes usually use self-signed certs (curl -k)
```

`devices.yaml` is gitignored — do not commit real credentials.

### 2. Environment variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `PANOS_DEVICES_FILE` | `devices.yaml` | Path to the device inventory. |
| `PANOS_MCP_TRANSPORT` | `streamable-http` | MCP transport. |
| `PANOS_MCP_HOST` | `127.0.0.1` | Bind host. |
| `PANOS_MCP_PORT` | `8000` | Bind port. |
| `PANOS_MCP_PATH` | `/mcp` | MCP endpoint path. |
| `PANOS_HTTP_TIMEOUT` | `600` | Per-request timeout (seconds). Patch/job calls can be slow, so this defaults high (10 min). |
| `PANOS_MCP_LOG_LEVEL` | `INFO` | Log level. |

---

## Running

Uses [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run panos-mcp
```

The MCP endpoint is then served at `http://127.0.0.1:8000/mcp`.

On startup the server primes (generates + caches) an API key for every configured device. A device that is unreachable is logged as a warning and skipped — it doesn't block the others.

### Point an MCP client at it

```json
{
  "mcpServers": {
    "panos-mcp": {
      "url": "http://127.0.0.1:8000/mcp"
    }
  }
}
```

---

## Layout

```
panos-mcp/
├── devices.example.yaml     # inventory template (copy to devices.yaml)
├── pyproject.toml
└── src/panos_mcp/
    ├── config.py            # devices.yaml loading + name/IP resolution
    ├── client.py            # XML API client: keygen (cached) + op execution
    ├── dispatcher.py        # CLI→XML conversion + single op dispatcher
    └── server.py            # FastMCP server + tools (streamable-http)
```

See the root [`README.md`](../../README.md) for the full architecture and end-to-end flow.
