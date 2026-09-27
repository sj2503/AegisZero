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
from xml.sax.saxutils import escape as _xml_escape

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
    target: str | None = None

    def to_dict(self) -> dict[str, str | None]:
        return {
            "device": self.device,
            "host": self.host,
            "target": self.target,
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

    async def run_cli(self, device_id: str, command: str, *, target: str | None = None) -> OpResult:
        """Run a CLI-style op command (e.g. ``"show system info"``).

        Args:
            device_id: Device name or management IP to connect to.
            command: The op command, CLI-style.
            target: Optional firewall serial number. When set, ``device_id``
                must resolve to the managing Panorama and the command runs on
                that firewall via Panorama's target redirect. When omitted,
                the command runs directly against ``device_id``.
        """
        xml_cmd = cli_to_xml(command)
        return await self.run_xml(device_id, xml_cmd, cli=command, target=target)

    async def run_xml(
        self, device_id: str, xml_cmd: str, *, cli: str | None = None, target: str | None = None
    ) -> OpResult:
        """Run an op command already expressed in PAN-OS XML form."""
        device = self._inventory.resolve(device_id)
        response: PanosResponse = await self._client.op(device, xml_cmd, target=target)
        return OpResult(
            device=device.name,
            host=device.host,
            target=target,
            command=cli or xml_cmd,
            xml_cmd=xml_cmd,
            status=response.status,
            result=response.result_text(),
            job_id=response.job_id(),
        )

    # --- Patch operations ---------------------------------------------------
    #
    # Every patch method accepts an optional `target` (firewall serial). Pass it
    # when `device_id` resolves to the managing Panorama and you want the patch
    # command executed on that attached firewall; omit it to run directly
    # against `device_id` (a standalone firewall, or Panorama itself).

    async def patch_check(self, device_id: str, *, target: str | None = None) -> OpResult:
        """``request system patch check`` — check for available patches."""
        return await self.run_xml(
            device_id,
            "<request><system><patch><check></check></patch></system></request>",
            cli="request system patch check",
            target=target,
        )

    async def patch_download(self, device_id: str, version: str, *, target: str | None = None) -> OpResult:
        """``request system patch download version <version>`` — enqueues a job."""
        return await self.run_xml(
            device_id,
            f"<request><system><patch><download><version>{version}</version>"
            f"</download></patch></system></request>",
            cli=f"request system patch download version {version}",
            target=target,
        )

    async def patch_install(self, device_id: str, version: str, *, target: str | None = None) -> OpResult:
        """``request system patch install version <version>`` — enqueues a job."""
        return await self.run_xml(
            device_id,
            f"<request><system><patch><install><version>{version}</version>"
            f"</install></patch></system></request>",
            cli=f"request system patch install version {version}",
            target=target,
        )

    async def patch_apply(self, device_id: str, *, target: str | None = None) -> OpResult:
        """``request system patch apply`` — apply installed patch; enqueues a job."""
        return await self.run_xml(
            device_id,
            "<request><system><patch><apply></apply></patch></system></request>",
            cli="request system patch apply",
            target=target,
        )

    async def patch_revert(self, device_id: str, version: str, *, target: str | None = None) -> OpResult:
        """``request system patch revert version <version>`` — rolls back a
        previously applied patch version; enqueues a job."""
        return await self.run_xml(
            device_id,
            f"<request><system><patch><revert><version>{version}</version>"
            f"</revert></patch></system></request>",
            cli=f"request system patch revert version {version}",
            target=target,
        )

    async def poll_job(
        self,
        device_id: str,
        job_id: str,
        *,
        interval: float = 10.0,
        timeout: float = 1800.0,
        target: str | None = None,
    ) -> dict[str, object]:
        """Poll ``show jobs id <job_id>`` until it finishes (``job_status == FIN``).

        ``status``/``result`` keep the same meaning as every other tool in this
        module: whether the ``show jobs id`` request itself succeeded, and its
        raw output (or error message, if not). Once ``status == "success"``,
        ``job_status``/``job_result``/``job_type`` report the polled job's own
        lifecycle (``PEND``/``ACT``/``FIN``) and outcome (``OK``/``FAIL``) —
        these are ``None`` when the query itself failed, since there's no job
        data to report.

        Args:
            device_id: Device name or IP.
            job_id: Job id to poll.
            interval: Seconds between polls.
            timeout: Max seconds to wait before giving up.
            target: Optional firewall serial (see `run_cli`); the job id is
                local to whichever box actually ran the command.

        Returns:
            The base op-result fields (device, host, target, command, xml_cmd,
            status, result, job_id) plus job_type, job_status, job_result,
            details, finished and success.
        """
        deadline = time.monotonic() + timeout
        while True:
            op = await self.run_cli(device_id, f"show jobs id {job_id}", target=target)
            base = op.to_dict()
            base["job_id"] = job_id
            if op.status == "error":
                return {
                    **base,
                    "job_type": None,
                    "job_status": None,
                    "job_result": None,
                    "details": [],
                    "finished": False,
                    "success": False,
                }
            job_status, job_result, job_type, details = _parse_job(op)
            extra = {
                "job_type": job_type,
                "job_status": job_status,
                "job_result": job_result,
                "details": details,
            }
            if job_status == "FIN":
                return {**base, **extra, "finished": True, "success": job_result == "OK"}
            if time.monotonic() >= deadline:
                return {**base, **extra, "finished": False, "success": False, "timed_out": True}
            await asyncio.sleep(interval)

    # --- Batch operations (Panorama only) ---------------------------------------
    #
    # Panorama can fan a patch action out to many attached firewalls (by serial)
    # in a single op command, instead of looping `target=<serial>` calls above.
    # `device_id` here must resolve to the managing Panorama.

    async def show_devices_connected(self, device_id: str) -> OpResult:
        """``show devices connected`` — firewalls currently connected to Panorama.

        Use this to discover serials to pass to the batch patch operations
        below (or as `target` to the single-device patch operations).
        """
        return await self.run_cli(device_id, "show devices connected")

    async def batch_patch_check(self, device_id: str) -> OpResult:
        """``request batch patch check`` — refresh available patches from the update server.

        Panorama-wide; takes no device list. Enqueues a job.
        """
        return await self.run_xml(
            device_id,
            "<request><batch><patch><check></check></patch></batch></request>",
            cli="request batch patch check",
        )

    async def batch_patch_info(self, device_id: str, file: str | None = None) -> OpResult:
        """``request batch patch info [file <f>]`` — patches Panorama knows about.

        Run after ``batch_patch_check`` to learn the patch *file* names. The
        batch install command is addressed by file, while the per-device
        download is addressed by version, so this is what bridges the two.
        """
        body = f"<file>{file}</file>" if file else ""
        return await self.run_xml(
            device_id,
            f"<request><batch><patch><info>{body}</info></patch></batch></request>",
            cli="request batch patch info" + (f" file {file}" if file else ""),
        )

    async def batch_patch_install(self, device_id: str, serials: list[str], file: str) -> OpResult:
        """``request batch patch install devices <s1>,<s2> file <file>``.

        Installs a downloaded patch file on multiple attached firewalls at once.
        ``devices`` is a single comma-separated string, not a `<member>` list.
        """
        devices_value = _comma_list(serials)
        xml_cmd = (
            f"<request><batch><patch><install><devices>{devices_value}</devices>"
            f"<file>{file}</file></install></patch></batch></request>"
        )
        return await self.run_xml(
            device_id, xml_cmd, cli=f"request batch patch install devices {devices_value} file {file}"
        )

    async def batch_patch_apply(self, device_id: str, serials: list[str]) -> OpResult:
        """``request batch patch apply devices <s1>,<s2>``.

        Applies an installed patch on multiple attached firewalls at once.
        """
        devices_value = _comma_list(serials)
        xml_cmd = f"<request><batch><patch><apply><devices>{devices_value}</devices></apply></patch></batch></request>"
        return await self.run_xml(device_id, xml_cmd, cli=f"request batch patch apply devices {devices_value}")

    async def batch_patch_revert(self, device_id: str, serials: list[str]) -> OpResult:
        """``request batch patch revert devices <s1>,<s2>``.

        Reverts a previously applied patch on multiple attached firewalls at once.
        """
        devices_value = _comma_list(serials)
        xml_cmd = f"<request><batch><patch><revert><devices>{devices_value}</devices></revert></patch></batch></request>"
        return await self.run_xml(device_id, xml_cmd, cli=f"request batch patch revert devices {devices_value}")

    # --- Upgrade check (pre/post upgrade health checks) ----------------------
    #
    # An upgrade check report is a snapshot of device health. The workflow is to
    # generate one *before* an upgrade or patch, generate another *after*, then
    # view both and compare — the pre-check is the baseline the post-check is
    # read against. Reports are stored on the device and addressed by name;
    # `upgrade_check_report_list` is how you find those names.
    #
    # The feature has to be enabled on the device (`cfg.feature.hcr`); when it
    # is not, the device answers with an error saying so, which surfaces as
    # `status="error"` like any other command failure.

    async def upgrade_check_generate(
        self, device_id: str, *, description: str | None = None, target: str | None = None
    ) -> OpResult:
        """``request upgrade-check generate [description <text>]``.

        Generates a new upgrade check report on a single device.
        """
        if description is not None:
            _check_len("description", description, 256)
            body = f"<description>{_xml_escape(description)}</description>"
            cli = f"request upgrade-check generate description {description!r}"
        else:
            body = ""
            cli = "request upgrade-check generate"
        return await self.run_xml(
            device_id,
            f"<request><upgrade-check><generate>{body}</generate></upgrade-check></request>",
            cli=cli,
            target=target,
        )

    async def upgrade_check_report_list(self, device_id: str, *, target: str | None = None) -> OpResult:
        """``request upgrade-check report list`` — names of stored reports."""
        return await self.run_xml(
            device_id,
            "<request><upgrade-check><report><list></list></report></upgrade-check></request>",
            cli="request upgrade-check report list",
            target=target,
        )

    async def upgrade_check_report_view(
        self, device_id: str, report_name: str, *, target: str | None = None
    ) -> OpResult:
        """``request upgrade-check report view report-name <name>`` — full report body."""
        _check_len("report_name", report_name, 128)
        return await self.run_xml(
            device_id,
            f"<request><upgrade-check><report><view><report-name>{_xml_escape(report_name)}"
            f"</report-name></view></report></upgrade-check></request>",
            cli=f"request upgrade-check report view report-name {report_name}",
            target=target,
        )

    async def upgrade_check_report_delete(
        self, device_id: str, report_name: str, *, target: str | None = None
    ) -> OpResult:
        """``request upgrade-check report delete report-name <name>``."""
        _check_len("report_name", report_name, 128)
        return await self.run_xml(
            device_id,
            f"<request><upgrade-check><report><delete><report-name>{_xml_escape(report_name)}"
            f"</report-name></delete></report></upgrade-check></request>",
            cli=f"request upgrade-check report delete report-name {report_name}",
            target=target,
        )

    async def upgrade_check_report_edit_description(
        self, device_id: str, report_name: str, description: str, *, target: str | None = None
    ) -> OpResult:
        """``request upgrade-check report edit-description report-name <n> description <d>``."""
        _check_len("report_name", report_name, 128)
        _check_len("description", description, 256)
        return await self.run_xml(
            device_id,
            f"<request><upgrade-check><report><edit-description>"
            f"<report-name>{_xml_escape(report_name)}</report-name>"
            f"<description>{_xml_escape(description)}</description>"
            f"</edit-description></report></upgrade-check></request>",
            cli=f"request upgrade-check report edit-description report-name {report_name} "
            f"description {description!r}",
            target=target,
        )

    # --- Batch upgrade check (Panorama only) ---------------------------------
    #
    # Note the argument shape differs from the batch *patch* commands above:
    # `request batch patch install` takes `devices` as one comma-separated
    # string, while `request batch upgrade-check generate` takes an array of
    # `<member>` elements (op schema: cms-opschema.xml, `batch/upgrade-check`).
    # They are not interchangeable.

    async def batch_upgrade_check_generate(
        self, device_id: str, devices: list[str], *, description: str | None = None
    ) -> OpResult:
        """``request batch upgrade-check generate [description <d>] devices <members>``.

        Generates an upgrade check report on many Panorama-managed devices at
        once. Runs asynchronously on Panorama — the response carries a job id.
        """
        members = _member_list("devices", devices, max_count=200, max_len=64)
        described = ""
        if description is not None:
            _check_len("description", description, 256)
            described = f"<description>{_xml_escape(description)}</description>"
        xml_cmd = (
            f"<request><batch><upgrade-check><generate>{described}"
            f"<devices>{members}</devices>"
            f"</generate></upgrade-check></batch></request>"
        )
        return await self.run_xml(
            device_id,
            xml_cmd,
            cli=f"request batch upgrade-check generate devices [{', '.join(devices)}]",
        )

    async def batch_upgrade_check_report_list(self, device_id: str) -> OpResult:
        """``request batch upgrade-check report list`` — reports across managed devices."""
        return await self.run_xml(
            device_id,
            "<request><batch><upgrade-check><report><list></list></report></upgrade-check></batch></request>",
            cli="request batch upgrade-check report list",
        )

    async def batch_upgrade_check_report_view(self, device_id: str, report_names: list[str]) -> OpResult:
        """``request batch upgrade-check report view report-names <members>``.

        Unlike the single-device ``view``, this takes a *list* of report names.
        """
        members = _member_list("report_names", report_names, max_count=200, max_len=128)
        return await self.run_xml(
            device_id,
            f"<request><batch><upgrade-check><report><view><report-names>{members}"
            f"</report-names></view></report></upgrade-check></batch></request>",
            cli=f"request batch upgrade-check report view report-names [{', '.join(report_names)}]",
        )

    async def batch_upgrade_check_report_delete(
        self, device_id: str, managed_device: str, report_name: str
    ) -> OpResult:
        """``request batch upgrade-check report delete device <d> report-name <n>``."""
        _check_len("managed_device", managed_device, 64)
        _check_len("report_name", report_name, 128)
        return await self.run_xml(
            device_id,
            f"<request><batch><upgrade-check><report><delete>"
            f"<device>{_xml_escape(managed_device)}</device>"
            f"<report-name>{_xml_escape(report_name)}</report-name>"
            f"</delete></report></upgrade-check></batch></request>",
            cli=f"request batch upgrade-check report delete device {managed_device} "
            f"report-name {report_name}",
        )


def _check_len(field: str, value: str, max_len: int) -> None:
    """Reject over-long values here rather than letting the device do it.

    The op schema caps these; failing locally gives a clear message instead of
    a generic device-side parse error.
    """
    if not value or not value.strip():
        raise ValueError(f"{field} must not be empty")
    if len(value) > max_len:
        raise ValueError(f"{field} is {len(value)} characters; the device allows at most {max_len}")


def _member_list(field: str, values: list[str], *, max_count: int, max_len: int) -> str:
    """Render values as ``<member>`` elements.

    The batch upgrade-check commands take arrays of `<member>`, not the
    comma-separated string the batch patch commands use.
    """
    if not values:
        raise ValueError(f"At least one {field} entry is required")
    if len(values) > max_count:
        raise ValueError(f"{field} has {len(values)} entries; the device allows at most {max_count}")
    for value in values:
        _check_len(f"{field} entry", value, max_len)
    return "".join(f"<member>{_xml_escape(v)}</member>" for v in values)


def _comma_list(values: list[str]) -> str:
    """Join serials into the comma-separated form `devices` expects."""
    if not values:
        raise ValueError("At least one device serial is required")
    return ",".join(values)


def _parse_job(op: OpResult) -> tuple[str, str, str, list[str]]:
    """Extract (status, result, type, detail_lines) from a ``show jobs id`` result."""
    try:
        # op.result is the inner XML of <result>; wrap so it parses standalone.
        root = ET.fromstring(f"<result>{op.result}</result>")
    except ET.ParseError:
        return ("", "", "", [])
    job = root.find(".//job")
    if job is None:
        return ("", "", "", [])
    status = (job.findtext("status") or "").strip()
    result = (job.findtext("result") or "").strip()
    job_type = (job.findtext("type") or "").strip()
    details = [
        (l.text or "").strip()
        for l in job.findall(".//details/line")
        if (l.text or "").strip()
    ]
    return (status, result, job_type, details)
