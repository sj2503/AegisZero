"""Loader for the per-phase runners that live in the sibling backend/ dirs.

The pipeline phases are implemented in each component's own directory
(``backend/vuln-scanner/runner.py`` etc.) so each team owns its flow. Those
directory names contain hyphens and aren't importable as normal packages, so we
load each ``runner.py`` by file path and expose the phase entry points here.

Each runner imports ``from state import Phase`` — that resolves because the
server's own directory (which contains state.py) is on sys.path when the server
runs. We also add it explicitly below to be safe when loaded from elsewhere.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from types import ModuleType

_SERVER_DIR = os.path.dirname(os.path.abspath(__file__))
_BACKEND_DIR = os.path.dirname(_SERVER_DIR)

# Ensure runners can `import state` / `import events` from the server dir.
if _SERVER_DIR not in sys.path:
    sys.path.insert(0, _SERVER_DIR)


def _load(module_name: str, rel_path: str) -> ModuleType:
    """Load a runner module by file path under backend/."""
    path = os.path.join(_BACKEND_DIR, rel_path)
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load runner at {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


# Load each component's runner once at import time.
_scan = _load("az_scan_runner", "vuln-scanner/runner.py")
_patch = _load("az_patch_runner", "patch-generator/runner.py")
_kg = _load("az_kg_runner", "knowledge-graph/runner.py")
_publish = _load("az_publish_runner", "jenkins-build/runner.py")
_deploy = _load("az_deploy_runner", "deployment-orchestrator/runner.py")

# Public phase entry points used by the orchestrator.
run_scan = _scan.run
run_patch_gen = _patch.run
run_knowledge_graph = _kg.run
run_publish = _publish.run
run_resolve = _deploy.run_resolve
run_deploy = _deploy.run_deploy

__all__ = [
    "run_scan",
    "run_patch_gen",
    "run_knowledge_graph",
    "run_publish",
    "run_resolve",
    "run_deploy",
]
