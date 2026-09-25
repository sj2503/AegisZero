"""Locating the PAN-OS checkout the fix pipeline works against.

Resolution order: the CLI flag, then ``PATCHGEN_PANOS_DIR`` (from the
environment or a local ``.env``), then the first default that exists.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv


def _repo_root() -> Path:
    """Repo root, i.e. the directory holding ``backend/``."""
    # .../AegisZero/backend/patch-generator/src/patch_generator/config.py
    return Path(__file__).resolve().parents[4]


# Where the PAN-OS clone lives on the deployment host, used when neither
# --panos-dir nor PATCHGEN_PANOS_DIR is given.
#
# A single path on purpose: a list of candidates means a missing clone reports
# whichever one happened to be last, which is rarely the one you meant. Anything
# else — a laptop, CI, a second checkout — sets PATCHGEN_PANOS_DIR or passes
# --panos-dir, both of which take precedence over this.
DEFAULT_PANOS_DIR = Path("/home/hackteam/panos")


def default_panos_dir() -> Path:
    """The PAN-OS clone to use when nothing else is specified."""
    return DEFAULT_PANOS_DIR


def resolve_panos_dir(override: str | Path | None = None) -> Path:
    """Pick the PAN-OS checkout: CLI override, then env, then the default.

    Raises:
        ValueError: if the resolved path is not a directory.
    """
    load_dotenv()  # no-op when there is no .env file

    env_value = os.environ.get("PATCHGEN_PANOS_DIR", "").strip()
    chosen = Path(override) if override else (Path(env_value) if env_value else default_panos_dir())
    chosen = chosen.expanduser().resolve()

    if not chosen.is_dir():
        raise ValueError(
            f"PAN-OS directory not found: '{chosen}'. Set PATCHGEN_PANOS_DIR "
            f"in .env or pass --panos-dir."
        )
    return chosen
