"""Where the PAN-OS clone is found: CLI flag, then env, then the default."""

from __future__ import annotations

from pathlib import Path

import pytest

from patch_generator.config import (
    DEFAULT_PANOS_DIR,
    default_panos_dir,
    resolve_panos_dir,
)


@pytest.fixture(autouse=True)
def _no_ambient_env(monkeypatch):
    """A developer's own PATCHGEN_PANOS_DIR must not leak into these tests."""
    monkeypatch.delenv("PATCHGEN_PANOS_DIR", raising=False)


def test_the_default_points_at_the_deployment_host_path():
    assert DEFAULT_PANOS_DIR == Path("/home/hackteam/panos")
    assert default_panos_dir() == Path("/home/hackteam/panos")


def test_the_cli_flag_wins_over_everything(tmp_path, monkeypatch):
    flag, env = tmp_path / "from-flag", tmp_path / "from-env"
    flag.mkdir(); env.mkdir()
    monkeypatch.setenv("PATCHGEN_PANOS_DIR", str(env))
    assert resolve_panos_dir(flag) == flag.resolve()


def test_the_env_var_wins_over_the_default(tmp_path, monkeypatch):
    env = tmp_path / "from-env"
    env.mkdir()
    monkeypatch.setenv("PATCHGEN_PANOS_DIR", str(env))
    assert resolve_panos_dir() == env.resolve()


def test_a_blank_env_var_is_treated_as_unset(tmp_path, monkeypatch):
    """An empty PATCHGEN_PANOS_DIR= line in .env must not resolve to the cwd."""
    monkeypatch.setenv("PATCHGEN_PANOS_DIR", "   ")
    flag = tmp_path / "from-flag"
    flag.mkdir()
    assert resolve_panos_dir(flag) == flag.resolve()


def test_a_missing_directory_says_how_to_fix_it(tmp_path):
    with pytest.raises(ValueError) as exc:
        resolve_panos_dir(tmp_path / "does-not-exist")
    message = str(exc.value)
    assert "not found" in message
    # The error has to name both ways out, or it is a dead end on a host that
    # does not have the default path.
    assert "PATCHGEN_PANOS_DIR" in message
    assert "--panos-dir" in message


def test_a_relative_path_is_resolved_absolute(tmp_path, monkeypatch):
    sub = tmp_path / "panos"
    sub.mkdir()
    monkeypatch.chdir(tmp_path)
    assert resolve_panos_dir("panos").is_absolute()
