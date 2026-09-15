"""PAN-OS MCP server.

Exposes the PAN-OS XML API as a typed FastMCP tool layer. Default transport is
streamable-http.

API keys are generated once at startup (``type=keygen``) and cached internally
for the process lifetime. Keys and credentials are NEVER exposed as tools, tool
arguments, or tool outputs — the model only ever passes a device identifier
(name or IP) plus command arguments, and receives command output back.

There is no generic "run any op command" tool. Every tool below wraps one
specific, reviewed op command; ``OpDispatcher.run_cli``/``run_xml`` in
``dispatcher.py`` are internal primitives shared by these tools, not exposed
directly, so the agent-facing surface stays limited to what we've explicitly
curated.

Every tool that talks to a single device takes an optional ``target`` (a
firewall serial number). When ``target`` is set, ``device`` must resolve to
the managing Panorama and the command is executed on that attached firewall
via Panorama's ``target=<serial>`` redirect. When ``target`` is omitted, the
command runs directly against ``device`` (a standalone firewall, or Panorama
itself). This lets the same tool set be used against Panorama or a firewall
without any other change.

Tools:
  * ``list_devices``              — list configured devices (name/host only, no secrets).
  * ``show_system_info``          — ``show system info``.
  * ``show_jobs_all``             — ``show jobs all``.
  * ``show_job``                  — ``show jobs id <job_id>``.
  * ``show_config_candidate``     — ``show config candidate``.
  * ``patch_check``               — ``request system patch check``.
  * ``patch_download``            — ``request system patch download version <v>``.
  * ``patch_install``             — ``request system patch install version <v>``.
  * ``patch_apply``               — ``request system patch apply``.
  * ``patch_revert``              — ``request system patch revert version <v>``.
  * ``wait_for_job``              — poll ``show jobs id <job_id>`` until FIN.
  * ``show_devices_connected``    — ``show devices connected`` (Panorama only).
  * ``batch_patch_install``       — ``request batch patch install devices <serials> file <f>`` (Panorama only).
  * ``batch_patch_apply``         — ``request batch patch apply devices <serials>`` (Panorama only).
  * ``batch_patch_revert``        — ``request batch patch revert devices <serials>`` (Panorama only).

Configuration (environment variables):
  * ``PANOS_DEVICES_FILE``  — path to the device inventory (default ``devices.yaml``).
  * ``PANOS_MCP_HOST``      — bind host (default ``127.0.0.1``).
  * ``PANOS_MCP_PORT``      — bind port (default ``8000``).
  * ``PANOS_MCP_TRANSPORT`` — transport (default ``streamable-http``).
  * ``PANOS_MCP_PATH``      — MCP endpoint path (default ``/mcp``).
  * ``PANOS_HTTP_TIMEOUT``  — per-request timeout in seconds (default ``600``).
"""

from __future__ import annotations

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastmcp import FastMCP

from .client import PanosClient
from .config import load_inventory
from .dispatcher import OpDispatcher

logger = logging.getLogger("panos_mcp")

# --- Wiring shared across tools -------------------------------------------------

_inventory = load_inventory()
_client = PanosClient(timeout=float(os.environ.get("PANOS_HTTP_TIMEOUT", "600")))
dispatcher = OpDispatcher(_inventory, _client)


@asynccontextmanager
async def _lifespan(_: FastMCP) -> AsyncIterator[None]:
    """On startup, generate + cache an API key for every configured device."""
    logger.info("Priming API keys for %d device(s)...", len(_inventory.devices))
    results = await _client.prime_keys(_inventory.devices)
    for name, status in results.items():
        (logger.info if status == "ok" else logger.warning)("  keygen %s: %s", name, status)
    yield


mcp: FastMCP = FastMCP(
    name="panos-mcp",
    instructions=(
        "Control plane for PAN-OS devices via the XML API. Use `list_devices` to "
        "discover configured devices, then call the specialized `show_*`/`patch_*` "
        "tools — there is no generic run-any-command tool. Devices are addressed "
        "by their friendly `name` or their management IP. To run a command on a "
        "firewall attached to Panorama instead of on Panorama itself, pass `device` "
        "as the Panorama and set `target` to the firewall's serial number (see "
        "`show_devices_connected`). The batch tools fan a patch action out to "
        "multiple firewall serials at once and only work against Panorama."
    ),
    lifespan=_lifespan,
)


# --- Tools ----------------------------------------------------------------------


@mcp.tool
def list_devices() -> list[dict[str, str]]:
    """List the devices configured in this MCP's inventory.

    Returns each device's friendly `name`, management IP/hostname (`host`),
    and whether TLS verification is enabled — never credentials or API keys.
    The `name` (or `host`) values returned here are exactly what every other
    tool's `device` argument expects. Call this first when you don't already
    know which device name/IP to use.
    """
    return [
        {"name": d.name, "host": d.host, "verify_ssl": str(d.verify_ssl)}
        for d in _inventory.devices
    ]


@mcp.tool
async def show_system_info(device: str, target: str | None = None) -> dict[str, str | None]:
    """Get identifying and version information for a device.

    Runs PAN-OS `show system info`, returning hostname, model, serial number,
    the running PAN-OS software version (`sw-version`), and uptime. Use this
    to confirm what software version a device is currently running — e.g.
    before deciding whether it needs a given patch, or to verify a version
    change took effect after installing/applying one.
    """
    return (await dispatcher.run_cli(device, "show system info", target=target)).to_dict()


@mcp.tool
async def show_jobs_all(device: str, target: str | None = None) -> dict[str, str | None]:
    """List every job known to a device's job scheduler, past and in-progress.

    Runs PAN-OS `show jobs all` — covers content updates, patch
    download/install/apply/revert jobs, commits, and more, each with its own
    numeric job id, type, and status. Use this to discover a job id when you
    don't already have one (e.g. "what's the most recent patch job on this
    device?"). If you already have a specific job id, use `show_job` or
    `wait_for_job` instead — they're cheaper and more direct.
    """
    return (await dispatcher.run_cli(device, "show jobs all", target=target)).to_dict()


@mcp.tool
async def show_job(device: str, job_id: str, target: str | None = None) -> dict[str, str | None]:
    """Get a single point-in-time status snapshot for one known job id.

    Runs PAN-OS `show jobs id <job_id>` once and returns immediately with
    whatever state the job is in right now (pending, active, or finished) —
    it does not wait for completion. Use `wait_for_job` instead if you want
    to block until the job actually finishes and get its final outcome.

    Args:
        device: Device name or management IP.
        job_id: The numeric job id to inspect.
        target: Optional firewall serial (see module docstring for semantics).
    """
    return (await dispatcher.run_cli(device, f"show jobs id {job_id}", target=target)).to_dict()


@mcp.tool
async def show_config_candidate(device: str, target: str | None = None) -> dict[str, str | None]:
    """Get the candidate configuration of a device — staged, not-yet-committed edits.

    Runs PAN-OS `show config candidate`, returning the candidate config as
    XML: the working copy of the configuration including any changes made but
    not yet committed. This differs from the running configuration in that it
    reflects edits still pending a commit. Use this to review what a pending
    change would actually apply before committing it, e.g. to sanity-check a
    configuration change ahead of a patch or as part of a pre-check.
    """
    return (await dispatcher.run_cli(device, "show config candidate", target=target)).to_dict()


# --- Patch operations -----------------------------------------------------------


@mcp.tool
async def patch_check(device: str, target: str | None = None) -> dict[str, str | None]:
    """Check which PAN-OS dynamic/hot patches are available for a device.

    Runs PAN-OS `request system patch check`, which contacts the PAN-OS
    update server and lists patch versions available for the device's current
    software version. This is the first step of the patch lifecycle — run it
    before `patch_download` to see what versions exist. It's a direct,
    synchronous query (no job to poll).
    """
    return (await dispatcher.patch_check(device, target=target)).to_dict()


@mcp.tool
async def patch_download(device: str, version: str, target: str | None = None) -> dict[str, str | None]:
    """Download a specific PAN-OS patch version onto a device's local disk.

    Runs PAN-OS `request system patch download version <version>` (the
    version string as returned by `patch_check`). This only downloads the
    patch — it does not install or activate it. Enqueues an asynchronous job;
    poll the returned `job_id` with `wait_for_job` before moving on to
    `patch_install`.
    """
    return (await dispatcher.patch_download(device, version, target=target)).to_dict()


@mcp.tool
async def patch_install(device: str, version: str, target: str | None = None) -> dict[str, str | None]:
    """Install a previously downloaded PAN-OS patch onto a device.

    Runs PAN-OS `request system patch install version <version>`. This stages
    the patch on the device but does **not** make it take effect — the patch
    only becomes active once `patch_apply` is run (or the affected
    daemon/system restarts). Requires the version to have already been
    downloaded via `patch_download`. Enqueues an asynchronous job; poll the
    returned `job_id` with `wait_for_job`.
    """
    return (await dispatcher.patch_install(device, version, target=target)).to_dict()


@mcp.tool
async def patch_apply(device: str, target: str | None = None) -> dict[str, str | None]:
    """Activate the currently installed PAN-OS patch on a device.

    Runs PAN-OS `request system patch apply`. This is the step that actually
    makes an installed patch take effect on the running system, without
    requiring a full reboot. Only meaningful after `patch_install` has staged
    a patch. Enqueues an asynchronous job; poll the returned `job_id` with
    `wait_for_job`.
    """
    return (await dispatcher.patch_apply(device, target=target)).to_dict()


@mcp.tool
async def patch_revert(device: str, version: str, target: str | None = None) -> dict[str, str | None]:
    """Roll back a previously applied PAN-OS patch on a device.

    Runs PAN-OS `request system patch revert version <version>` — the
    rollback counterpart to `patch_install`/`patch_apply`, undoing a specific
    patch version's changes. Use this when a patch needs to be walked back,
    e.g. after a post-install check found a regression. Enqueues an
    asynchronous job; poll the returned `job_id` with `wait_for_job`.
    """
    return (await dispatcher.patch_revert(device, version, target=target)).to_dict()


@mcp.tool
async def wait_for_job(
    device: str,
    job_id: str,
    interval: float = 10.0,
    timeout: float = 1800.0,
    target: str | None = None,
) -> dict[str, object]:
    """Block until an asynchronous PAN-OS job finishes, then report its outcome.

    Every patch `download`/`install`/`apply`/`revert` tool (single-device and
    batch) returns immediately with a `job_id` rather than waiting for the
    operation to complete. Use this tool right after any of them to wait for
    that job to actually finish and learn whether it succeeded — this is the
    tool that tells you "did the patch install actually work," not just "was
    the install request accepted."

    `status`/`result` mean the same thing they do on every other tool here:
    whether the underlying `show jobs id` request itself succeeded (e.g.
    `"error"` with `result` set for a bad job id), not whether the job it's
    reporting on succeeded. Once `status == "success"`, check `job_status`
    (`PEND`/`ACT`/`FIN`) and `job_result` (`OK`/`FAIL`) for the job's own outcome.

    Args:
        device: Device name or management IP.
        job_id: The job id to wait on.
        interval: Seconds between polls (default 10).
        timeout: Max seconds to wait before returning as not-finished (default 1800).
        target: Optional firewall serial — must match whatever `target` (if any)
            was used to enqueue the job, since job ids are local to the box that
            ran the command.

    Returns:
        The base op-result fields (device, host, target, command, xml_cmd,
        status, result, job_id) plus job_type, job_status, job_result,
        details, finished and success.
    """
    return await dispatcher.poll_job(device, job_id, interval=interval, timeout=timeout, target=target)


# --- Batch operations (Panorama only) --------------------------------------------


@mcp.tool
async def show_devices_connected(device: str) -> dict[str, str | None]:
    """List the firewalls currently connected to and managed by a Panorama.

    Runs PAN-OS `show devices connected` against `device` (must be a
    Panorama, not a standalone firewall). Returns each attached firewall's
    serial number, hostname, connection status, and software version. This is
    the discovery step for everything else that needs a firewall serial: use
    the serials returned here as `target` on the single-device tools above,
    or collected into `serials` for the batch patch tools below.
    """
    return (await dispatcher.show_devices_connected(device)).to_dict()


@mcp.tool
async def batch_patch_install(device: str, serials: list[str], file: str) -> dict[str, str | None]:
    """Install one patch file on many Panorama-managed firewalls at once.

    Runs PAN-OS `request batch patch install devices <serials> file <file>`
    against `device` (must be a Panorama). Equivalent to calling
    `patch_install` with `target` set once per firewall, but as a single
    fanned-out operation — use this instead of looping `patch_install` when
    rolling the same patch out to a whole fleet. Like `patch_install`, this
    only stages the patch; it still needs `batch_patch_apply` to take effect.
    Enqueues a job; poll the returned `job_id` with `wait_for_job`.

    Args:
        device: The managing Panorama.
        serials: Firewall serial numbers to install the patch on (get these
            from `show_devices_connected`).
        file: The patch filename (as returned by `patch_download`/`patch_check`).
    """
    return (await dispatcher.batch_patch_install(device, serials, file)).to_dict()


@mcp.tool
async def batch_patch_apply(device: str, serials: list[str]) -> dict[str, str | None]:
    """Activate the installed patch on many Panorama-managed firewalls at once.

    Runs PAN-OS `request batch patch apply devices <serials>` against
    `device` (must be a Panorama) — the fleet-wide counterpart to
    `patch_apply`. Only meaningful after `batch_patch_install` (or an
    equivalent per-device `patch_install`) has staged a patch on those
    firewalls. Enqueues a job; poll the returned `job_id` with `wait_for_job`.
    """
    return (await dispatcher.batch_patch_apply(device, serials)).to_dict()


@mcp.tool
async def batch_patch_revert(device: str, serials: list[str]) -> dict[str, str | None]:
    """Roll back a previously applied patch on many Panorama-managed firewalls at once.

    Runs PAN-OS `request batch patch revert devices <serials>` against
    `device` (must be a Panorama) — the fleet-wide counterpart to
    `patch_revert`. Use this to undo a bad patch rollout across multiple
    firewalls in one call instead of reverting each individually. Enqueues a
    job; poll the returned `job_id` with `wait_for_job`.
    """
    return (await dispatcher.batch_patch_revert(device, serials)).to_dict()


# --- Entrypoint -----------------------------------------------------------------


def main() -> None:
    logging.basicConfig(
        level=os.environ.get("PANOS_MCP_LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    transport = os.environ.get("PANOS_MCP_TRANSPORT", "streamable-http")
    host = os.environ.get("PANOS_MCP_HOST", "127.0.0.1")
    port = int(os.environ.get("PANOS_MCP_PORT", "8000"))
    path = os.environ.get("PANOS_MCP_PATH", "/mcp")

    logger.info("Starting panos-mcp (transport=%s, host=%s, port=%s, path=%s)", transport, host, port, path)
    mcp.run(transport=transport, host=host, port=port, path=path)


if __name__ == "__main__":
    main()
