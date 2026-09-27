"""PAN-OS XML API client.

Handles:
  * API key generation (``type=keygen``) — equivalent to
    ``curl -k -X GET "https://<IP>/api/?type=keygen&user=<user>&password=<pass>"``
  * Per-device key caching (generated once, reused for subsequent calls).
  * Operational (``type=op``) command execution.

The client is intentionally thin: it speaks the XML API and returns the raw
``<response>`` element as an :class:`xml.etree.ElementTree.Element` plus the raw
text, leaving parsing/shaping to the tool layer.
"""

from __future__ import annotations

import asyncio
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass

import httpx

from .config import Device

# A `<` that does not begin a tag (`<name`, `</name`, `<!...`, `<?...`) is
# element text PAN-OS failed to escape; likewise a `&` not starting an entity.
_BARE_LT_RE = re.compile(r"<(?![a-zA-Z/!?])")
_BARE_AMP_RE = re.compile(r"&(?!#?\w+;)")


class PanosApiError(RuntimeError):
    """Raised when the PAN-OS XML API returns an error or unexpected payload."""


@dataclass
class PanosResponse:
    """A parsed PAN-OS XML API response."""

    status: str
    raw: str
    root: ET.Element

    @property
    def result(self) -> ET.Element | None:
        return self.root.find("result")

    def error_detail(self) -> str | None:
        """Return the device's error message(s), if ``status == "error"``."""
        msgs = [m.text or "" for m in self.root.iter("msg")] + [
            l.text or "" for l in self.root.iter("line")
        ]
        detail = "; ".join(m.strip() for m in msgs if m and m.strip())
        return detail or None

    def result_text(self) -> str:
        """Return the inner XML of ``<result>`` as a string.

        Falls back to the device's error message for error responses (which
        usually carry no ``<result>``), then to the raw body as a last resort.
        """
        result = self.result
        if result is None:
            return self.error_detail() or self.raw
        parts: list[str] = []
        if result.text and result.text.strip():
            parts.append(result.text.strip())
        for child in result:
            parts.append(ET.tostring(child, encoding="unicode"))
        return "\n".join(parts) if parts else (self.error_detail() or self.raw)

    def job_id(self) -> str | None:
        """Return the enqueued job id, if the response carries one.

        Patch download/install/apply commands return ``<result><job>N</job>...``.
        """
        job = self.root.find(".//job")
        if job is None:
            return None
        # A <job> can be either a bare id (enqueue response) or a full job record
        # (status response). Prefer direct text; fall back to a nested <id>.
        text = (job.text or "").strip()
        if text:
            return text
        return (job.findtext("id") or "").strip() or None


class PanosClient:
    """Async XML API client for a set of PAN-OS devices with key caching."""

    def __init__(self, timeout: float = 600.0) -> None:
        self._timeout = timeout
        # Cache of generated API keys, keyed by device host.
        self._key_cache: dict[str, str] = {}
        # Per-host locks so concurrent callers don't generate the key twice.
        self._key_locks: dict[str, asyncio.Lock] = {}

    def _lock_for(self, host: str) -> asyncio.Lock:
        lock = self._key_locks.get(host)
        if lock is None:
            lock = asyncio.Lock()
            self._key_locks[host] = lock
        return lock

    def _client(self, device: Device) -> httpx.AsyncClient:
        return httpx.AsyncClient(verify=device.verify_ssl, timeout=self._timeout)

    @staticmethod
    def _repair(raw: str) -> str:
        """Escape stray ``<`` and ``&`` that PAN-OS emits as element text.

        PAN-OS does not always escape element content, so a well-formed-looking
        response can still be invalid XML. Observed in the wild from
        ``show jobs id <n>`` on a firewall mid-download::

            <progress><</progress>

        The bare ``<`` is a value, not markup, and ``ET.fromstring`` rejects the
        whole document over it — which would otherwise lose an entire job-status
        poll. Escape any ``<`` not starting a real tag (``<name``, ``</name``,
        ``<!``, ``<?``) and any ``&`` not starting a character reference, then
        re-parse. Markup is untouched, so a genuinely malformed response still
        fails.
        """
        raw = _BARE_AMP_RE.sub("&amp;", raw)
        return _BARE_LT_RE.sub("&lt;", raw)

    @classmethod
    def _parse(cls, raw: str) -> PanosResponse:
        """Parse a raw API response.

        A PAN-OS ``status="error"`` response (bad job id, invalid command
        syntax, etc.) is a normal, expected outcome — it's returned as a
        ``PanosResponse`` for the caller to surface as structured data, not
        raised as an exception. Only a response that isn't valid XML at all
        raises, since that's a genuine failure to talk to the device.
        """
        try:
            root = ET.fromstring(raw)
        except ET.ParseError:
            # PAN-OS may have emitted unescaped text; repair and retry once.
            try:
                root = ET.fromstring(cls._repair(raw))
            except ET.ParseError as exc:
                raise PanosApiError(
                    f"Failed to parse XML API response: {exc}\nBody: {raw[:500]}"
                ) from exc
        status = root.attrib.get("status", "unknown")
        return PanosResponse(status=status, raw=raw, root=root)

    async def get_api_key(self, device: Device, *, force_refresh: bool = False) -> str:
        """Generate (or return cached) an API key for ``device``.

        Mirrors:
            curl -k -X GET "https://<IP>/api/?type=keygen&user=<user>&password=<pass>"
        """
        if not force_refresh and device.host in self._key_cache:
            return self._key_cache[device.host]

        async with self._lock_for(device.host):
            # Double-checked: another coroutine may have populated it while we waited.
            if not force_refresh and device.host in self._key_cache:
                return self._key_cache[device.host]

            params = {
                "type": "keygen",
                "user": device.username,
                "password": device.password,
            }
            async with self._client(device) as client:
                resp = await client.get(device.base_url, params=params)
                resp.raise_for_status()
                parsed = self._parse(resp.text)

            if parsed.status == "error":
                raise PanosApiError(
                    f"keygen for {device.name} ({device.host}) failed: {parsed.error_detail() or parsed.raw[:500]}"
                )
            key_el = parsed.root.find("./result/key")
            if key_el is None or not (key_el.text or "").strip():
                raise PanosApiError(f"keygen for {device.name} ({device.host}) returned no key")
            key = key_el.text.strip()
            self._key_cache[device.host] = key
            return key

    async def prime_keys(self, devices: list[Device]) -> dict[str, str]:
        """Generate keys for all devices up-front, returning name -> status.

        Failures are captured per-device rather than aborting startup, so one
        unreachable box doesn't prevent the MCP from serving the others.
        """
        results: dict[str, str] = {}

        async def _one(dev: Device) -> None:
            try:
                await self.get_api_key(dev)
                results[dev.name] = "ok"
            except Exception as exc:  # noqa: BLE001 - report, don't crash startup
                results[dev.name] = f"failed: {exc}"

        await asyncio.gather(*(_one(d) for d in devices))
        return results

    async def op(
        self,
        device: Device,
        cmd: str,
        *,
        target: str | None = None,
        retry_on_auth: bool = True,
    ) -> PanosResponse:
        """Execute an operational command via ``type=op``.

        Args:
            device: Device to connect to (a firewall, or the managing Panorama).
            cmd: The op command in PAN-OS XML form, e.g.
                ``<show><system><info></info></system></show>``.
            target: Optional firewall serial number. When set, ``device`` must be
                the managing Panorama and the command is executed on that
                firewall via Panorama's ``target=<serial>`` redirect. When
                omitted, the command runs directly against ``device``.
            retry_on_auth: If the call fails with an auth error, regenerate the
                key once and retry (keys can expire / be invalidated).
        """
        key = await self.get_api_key(device)
        params = {"type": "op", "cmd": cmd, "key": key}
        if target:
            params["target"] = target
        async with self._client(device) as client:
            resp = await client.get(device.base_url, params=params)
            resp.raise_for_status()
            parsed = self._parse(resp.text)
            if retry_on_auth and parsed.status == "error" and _looks_like_auth_error(parsed.error_detail() or ""):
                key = await self.get_api_key(device, force_refresh=True)
                params["key"] = key
                resp = await client.get(device.base_url, params=params)
                resp.raise_for_status()
                parsed = self._parse(resp.text)
            return parsed


def _looks_like_auth_error(message: str) -> bool:
    lowered = message.lower()
    return any(token in lowered for token in ("invalid credential", "unauthorized", "key", "expired"))
