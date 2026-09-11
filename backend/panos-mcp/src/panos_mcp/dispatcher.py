"""Operational command building and dispatch.

PAN-OS ``op`` commands are expressed as nested XML, e.g.::

    show system info  ->  <show><system><info></info></system></show>
    show jobs id 42   ->  <show><jobs><id>42</id></jobs></show>

This module provides:
  * :func:`cli_to_xml` — a small converter from CLI-style op strings to the XML
    form the API expects.
  * :class:`OpDispatcher` — the single entry point the tools use to run any op
    command against a device (by name or IP), returning a normalised result.
"""

from __future__ import annotations

import asyncio
import shlex
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass

from .client import PanosClient, PanosResponse
from .config import DeviceInventory


def cli_to_xml(command: str) -> str:
    """Convert a CLI-style op command into the PAN-OS XML request form.

    Tokens are nested left-to-right. A trailing token that follows a known
    "argument" keyword (e.g. ``id``) becomes that element's text value.

    Examples:
        >>> cli_to_xml("show system info")
        '<show><system><info></info></system></show>'
        >>> cli_to_xml("show jobs id 42")
        '<show><jobs><id>42</id></jobs></show>'
    """
    tokens = shlex.split(command.strip())
    if not tokens:
        raise ValueError("Empty op command")

    # Keywords that take a following value as element text rather than a nested tag.
    value_keywords = {"id"}

    opening: list[str] = []
    closing: list[str] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok in value_keywords and i + 1 < len(tokens):
            value = tokens[i + 1]
            opening.append(f"<{tok}>{value}</{tok}>")
            # This element is self-contained; no matching entry in `closing`.
            i += 2
            continue
        opening.append(f"<{tok}>")
        closing.append(f"</{tok}>")
        i += 1

    return "".join(opening) + "".join(reversed(closing))


@dataclass
class OpResult:
    """Normalised result of an op command, friendly for MCP tool output."""

    device: str
    host: str
    command: str
    xml_cmd: str
    status: str
    result: str
    job_id: str | None = None

    def to_dict(self) -> dict[str, str | None]:
        return {
            "device": self.device,
            "host": self.host,
            "command": self.command,
            "xml_cmd": self.xml_cmd,
            "status": self.status,
            "result": self.result,
            "job_id": self.job_id,
        }


class OpDispatcher:
    """Single dispatcher for running op commands against configured devices."""

    def __init__(self, inventory: DeviceInventory, client: PanosClient) -> None:
        self._inventory = inventory
        self._client = client

    @property
    def client(self) -> PanosClient:
        return self._client

    @property
    def inventory(self) -> DeviceInventory:
        return self._inventory

    async def run_cli(self, device_id: str, command: str) -> OpResult:
        """Run a CLI-style op command (e.g. ``"show system info"``)."""
        xml_cmd = cli_to_xml(command)
        return await self.run_xml(device_id, xml_cmd, cli=command)

    async def run_xml(self, device_id: str, xml_cmd: str, *, cli: str | None = None) -> OpResult:
        """Run an op command already expressed in PAN-OS XML form."""
        device = self._inventory.resolve(device_id)
        response: PanosResponse = await self._client.op(device, xml_cmd)
        return OpResult(
            device=device.name,
            host=device.host,
            command=cli or xml_cmd,
            xml_cmd=xml_cmd,
            status=response.status,
            result=response.result_text(),
            job_id=response.job_id(),
        )

    # --- Patch operations (aligned with the reference panos_patch.py) ----------

    async def patch_check(self, device_id: str) -> OpResult:
        """``request system patch check`` — check for available patches."""
        return await self.run_xml(
            device_id,
            "<request><system><patch><check></check></patch></system></request>",
            cli="request system patch check",
        )

    async def patch_download(self, device_id: str, version: str) -> OpResult:
        """``request system patch download version <version>`` — enqueues a job."""
        return await self.run_xml(
            device_id,
            f"<request><system><patch><download><version>{version}</version>"
            f"</download></patch></system></request>",
            cli=f"request system patch download version {version}",
        )

    async def patch_install(self, device_id: str, version: str) -> OpResult:
        """``request system patch install version <version>`` — enqueues a job."""
        return await self.run_xml(
            device_id,
            f"<request><system><patch><install><version>{version}</version>"
            f"</install></patch></system></request>",
            cli=f"request system patch install version {version}",
        )

    async def patch_apply(self, device_id: str) -> OpResult:
        """``request system patch apply`` — apply installed patch; enqueues a job."""
        return await self.run_xml(
            device_id,
            "<request><system><patch><apply></apply></patch></system></request>",
            cli="request system patch apply",
        )

    async def poll_job(
        self,
        device_id: str,
        job_id: str,
        *,
        interval: float = 10.0,
        timeout: float = 1800.0,
    ) -> dict[str, object]:
        """Poll ``show jobs id <job_id>`` until it finishes (``status == FIN``).

        Mirrors the reference script's ``poll_job``: loops until the job reaches
        ``FIN``, then reports the ``result`` (``OK`` or failure) and detail lines.

        Args:
            device_id: Device name or IP.
            job_id: Job id to poll.
            interval: Seconds between polls.
            timeout: Max seconds to wait before giving up.

        Returns:
            A dict with device, job_id, status, result, details and finished flag.
        """
        deadline = time.monotonic() + timeout
        while True:
            op = await self.run_cli(device_id, f"show jobs id {job_id}")
            status, result, details = _parse_job(op)
            if status == "FIN":
                return {
                    "device": op.device,
                    "host": op.host,
                    "job_id": job_id,
                    "status": status,
                    "result": result,
                    "details": details,
                    "finished": True,
                    "success": result == "OK",
                }
            if time.monotonic() >= deadline:
                return {
                    "device": op.device,
                    "host": op.host,
                    "job_id": job_id,
                    "status": status,
                    "result": result,
                    "details": details,
                    "finished": False,
                    "success": False,
                    "timed_out": True,
                }
            await asyncio.sleep(interval)


def _parse_job(op: OpResult) -> tuple[str, str, list[str]]:
    """Extract (status, result, detail_lines) from a ``show jobs id`` result."""
    try:
        # op.result is the inner XML of <result>; wrap so it parses standalone.
        root = ET.fromstring(f"<result>{op.result}</result>")
    except ET.ParseError:
        return ("", "", [])
    job = root.find(".//job")
    if job is None:
        return ("", "", [])
    status = (job.findtext("status") or "").strip()
    result = (job.findtext("result") or "").strip()
    details = [
        (l.text or "").strip()
        for l in job.findall(".//details/line")
        if (l.text or "").strip()
    ]
    return (status, result, details)
