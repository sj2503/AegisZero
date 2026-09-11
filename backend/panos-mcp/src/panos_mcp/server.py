"""PAN-OS MCP server.

Exposes the PAN-OS XML API as a typed FastMCP tool layer. Default transport is
streamable-http.

API keys are generated once at startup (``type=keygen``) and cached internally
for the process lifetime. Keys and credentials are NEVER exposed as tools, tool
arguments, or tool outputs — the model only ever passes a device identifier
(name or IP) plus command arguments, and receives command output back.

Tools:
  * ``list_devices``              — list configured devices (name/host only, no secrets).
  * ``run_op_command``            — generic op command dispatcher (CLI or XML form).
  * ``show_system_info``          — ``show system info``.
  * ``show_jobs_all``             — ``show jobs all``.
  * ``show_job``                  — ``show jobs id <job_id>``.
  * ``show_config_merged``        — ``show config merged``.
  * ``patch_check``               — ``request system patch check``.
  * ``patch_download``            — ``request system patch download version <v>``.
  * ``patch_install``             — ``request system patch install version <v>``.
  * ``patch_apply``               — ``request system patch apply``.
  * ``wait_for_job``              — poll ``show jobs id <job_id>`` until FIN.

Configuration (environment variables):
  * ``PANOS_DEVICES_FILE``  — path to the device inventory (default ``devices.yaml``).
  * ``PANOS_MCP_HOST``      — bind host (default ``127.0.0.1``).
  * ``PANOS_MCP_PORT``      — bind port (default ``8000``).
  * ``PANOS_MCP_TRANSPORT`` — transport (default ``streamable-http``).
  * ``PANOS_MCP_PATH``      — MCP endpoint path (default ``/mcp``).
  * ``PANOS_HTTP_TIMEOUT``  — per-request timeout in seconds (default ``30``).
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
_client = PanosClient(timeout=float(os.environ.get("PANOS_HTTP_TIMEOUT", "30")))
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
        "discover configured devices, then call the specialized `show_*` tools or "
        "the generic `run_op_command` dispatcher. Devices are addressed by their "
        "friendly `name` or their management IP."
    ),
    lifespan=_lifespan,
)


# --- Tools ----------------------------------------------------------------------


@mcp.tool
def list_devices() -> list[dict[str, str]]:
    """List the configured PAN-OS devices (name, host, TLS verification)."""
    return [
        {"name": d.name, "host": d.host, "verify_ssl": str(d.verify_ssl)}
        for d in _inventory.devices
    ]


@mcp.tool
async def run_op_command(device: str, command: str, is_xml: bool = False) -> dict[str, str | None]:
    """Run an arbitrary operational (`op`) command against a device.

    This is the single op-command dispatcher backing the specialized tools.

    Args:
        device: Device name (e.g. ``"panorama"``) or management IP.
        command: The op command. By default a CLI-style string such as
            ``"show jobs id 42"``; set ``is_xml=True`` to pass the raw PAN-OS XML
            form (e.g. ``"<show><system><info></info></system></show>"``).
        is_xml: Whether ``command`` is already in XML form.

    Returns:
        A dict with device, host, command, xml_cmd, status and result.
    """
    if is_xml:
        result = await dispatcher.run_xml(device, command)
    else:
        result = await dispatcher.run_cli(device, command)
    return result.to_dict()


@mcp.tool
async def show_system_info(device: str) -> dict[str, str | None]:
    """Run ``show system info`` on a device (model, serial, sw-version, uptime, ...)."""
    return (await dispatcher.run_cli(device, "show system info")).to_dict()


@mcp.tool
async def show_jobs_all(device: str) -> dict[str, str | None]:
    """Run ``show jobs all`` on a device (all jobs and their statuses)."""
    return (await dispatcher.run_cli(device, "show jobs all")).to_dict()


@mcp.tool
async def show_job(device: str, job_id: str) -> dict[str, str | None]:
    """Run ``show jobs id <job_id>`` on a device (status/progress of one job).

    Args:
        device: Device name or management IP.
        job_id: The numeric job id to inspect.
    """
    return (await dispatcher.run_cli(device, f"show jobs id {job_id}")).to_dict()


@mcp.tool
async def show_config_merged(device: str) -> dict[str, str | None]:
    """Run ``show config merged`` on a device (effective merged running config)."""
    return (await dispatcher.run_cli(device, "show config merged")).to_dict()


# --- Patch operations -----------------------------------------------------------


@mcp.tool
async def patch_check(device: str) -> dict[str, str | None]:
    """Run ``request system patch check`` on a device (available patches)."""
    return (await dispatcher.patch_check(device)).to_dict()


@mcp.tool
async def patch_download(device: str, version: str) -> dict[str, str | None]:
    """Run ``request system patch download version <version>``.

    Enqueues a download job; the returned ``job_id`` can be polled with
    ``wait_for_job`` or inspected with ``show_job``.
    """
    return (await dispatcher.patch_download(device, version)).to_dict()


@mcp.tool
async def patch_install(device: str, version: str) -> dict[str, str | None]:
    """Run ``request system patch install version <version>``.

    Enqueues an install job; poll the returned ``job_id`` with ``wait_for_job``.
    """
    return (await dispatcher.patch_install(device, version)).to_dict()


@mcp.tool
async def patch_apply(device: str) -> dict[str, str | None]:
    """Run ``request system patch apply`` on a device.

    Enqueues an apply job; poll the returned ``job_id`` with ``wait_for_job``.
    """
    return (await dispatcher.patch_apply(device)).to_dict()


@mcp.tool
async def wait_for_job(
    device: str, job_id: str, interval: float = 10.0, timeout: float = 1800.0
) -> dict[str, object]:
    """Poll a job until it finishes (``status == FIN``) and report the outcome.

    Args:
        device: Device name or management IP.
        job_id: The job id to wait on.
        interval: Seconds between polls (default 10).
        timeout: Max seconds to wait before returning as not-finished (default 1800).

    Returns:
        A dict with device, job_id, status, result, details and success/finished flags.
    """
    return await dispatcher.poll_job(device, job_id, interval=interval, timeout=timeout)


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
