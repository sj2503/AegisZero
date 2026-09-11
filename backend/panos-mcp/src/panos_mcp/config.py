"""Device inventory loading and lookup.

Devices are declared in a YAML file (``devices.yaml`` by default, overridable via
the ``PANOS_DEVICES_FILE`` environment variable). Each device carries the
credentials needed to mint an XML API key at startup.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, field_validator

DEFAULT_DEVICES_FILE = "devices.yaml"


class Device(BaseModel):
    """A single PAN-OS device (firewall or Panorama)."""

    name: str = Field(..., description="Friendly identifier, e.g. 'panorama' or 'fw-edge-01'.")
    host: str = Field(..., description="Management IP or hostname of the device.")
    username: str = Field(..., description="Username used only to generate the API key.")
    password: str = Field(..., description="Password used only to generate the API key.")
    verify_ssl: bool = Field(
        default=False,
        description="Whether to verify TLS certs. PAN-OS boxes usually use self-signed certs (curl -k).",
    )

    @field_validator("host")
    @classmethod
    def _strip_scheme(cls, v: str) -> str:
        # Accept values like "https://1.2.3.4" or "1.2.3.4/" and normalise to a bare host.
        v = v.strip()
        for scheme in ("https://", "http://"):
            if v.startswith(scheme):
                v = v[len(scheme) :]
        return v.rstrip("/")

    @property
    def base_url(self) -> str:
        """Base URL for the XML API endpoint."""
        return f"https://{self.host}/api/"


class DeviceInventory(BaseModel):
    """The full set of configured devices, indexed by name and host."""

    devices: list[Device] = Field(default_factory=list)

    def resolve(self, identifier: str) -> Device:
        """Resolve a device by its ``name`` or its ``host`` (IP).

        Raises:
            KeyError: if no matching device is configured.
        """
        ident = identifier.strip()
        for device in self.devices:
            if device.name == ident or device.host == ident:
                return device
        # Allow callers to pass an IP with a scheme/trailing slash.
        normalized = ident
        for scheme in ("https://", "http://"):
            if normalized.startswith(scheme):
                normalized = normalized[len(scheme) :]
        normalized = normalized.rstrip("/")
        for device in self.devices:
            if device.host == normalized:
                return device
        known = ", ".join(f"{d.name} ({d.host})" for d in self.devices) or "<none>"
        raise KeyError(f"Unknown device '{identifier}'. Configured devices: {known}")

    def names(self) -> list[str]:
        return [d.name for d in self.devices]


def _resolve_devices_path() -> Path:
    override = os.environ.get("PANOS_DEVICES_FILE")
    if override:
        return Path(override).expanduser()
    # Default: look next to the package's project root, then the CWD.
    candidate = Path.cwd() / DEFAULT_DEVICES_FILE
    if candidate.exists():
        return candidate
    # Fall back to a devices.yaml sitting alongside the installed package's repo root.
    repo_root = Path(__file__).resolve().parents[2]
    return repo_root / DEFAULT_DEVICES_FILE


@lru_cache(maxsize=1)
def load_inventory() -> DeviceInventory:
    """Load and cache the device inventory from disk."""
    path = _resolve_devices_path()
    if not path.exists():
        raise FileNotFoundError(
            f"Device inventory not found at '{path}'. Copy devices.example.yaml to "
            f"devices.yaml or set PANOS_DEVICES_FILE."
        )
    with path.open("r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}
    inventory = DeviceInventory.model_validate(raw)
    if not inventory.devices:
        raise ValueError(f"No devices configured in '{path}'.")
    return inventory
