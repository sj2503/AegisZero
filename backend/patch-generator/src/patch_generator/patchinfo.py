"""Render the ``patchinfo.py`` metadata file that drives the PAN-OS patch build.

``hot`` is the default, and is all this pipeline is expected to emit today.
``warm`` and ``cold`` are supported for completeness, via --patch-type or the
report's <patch-metadata>.

Three patch types, per the PAN-OS patch contract:

* ``hot``  — UI refresh only; no daemon restart, no reboot.
* ``warm`` — needs one or more daemons restarted, listed in ``actions``.
* ``cold`` — needs a reboot; carries ``"reboot": "yes"`` and omits the
  action lists entirely.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .vulnreport import VALID_PATCH_TYPES, Finding

DEFAULT_PATCH_TYPE = "hot"
DEFAULT_BASEROLE = "releng"
VALID_BASEROLES = ("releng", "devel")

HOT_APPLY_MESSAGE = "System Refresh, you will be logged out"
HOT_REVERT_MESSAGE = "System Refresh, you will be logged out"
COLD_APPLY_MESSAGE = "The device will reboot to apply this patch."
COLD_REVERT_MESSAGE = "The device will reboot to revert this patch."


class PatchInfoError(ValueError):
    """The metadata cannot produce a valid patchinfo.py. The message says why."""


@dataclass(frozen=True)
class PatchInfo:
    """The resolved patchinfo payload, ready to render."""

    description: str
    impacts: list[str]
    patch_type: str
    baserole: str = DEFAULT_BASEROLE
    actions: list[str] | None = None
    revert_actions: list[str] | None = None
    apply_message: str = ""
    revert_message: str = ""

    def as_dict(self) -> dict:
        """The literal dict written to patchinfo.py, in canonical key order."""
        info: dict = {
            "description": self.description,
            "impacts": list(self.impacts),
            "base": None,
            "baserole": self.baserole,
        }
        if self.patch_type == "cold":
            # A reboot supersedes any daemon action, so the lists are omitted.
            info["reboot"] = "yes"
        elif self.patch_type == "warm":
            info["actions"] = list(self.actions or [])
            info["revert-actions"] = list(self.revert_actions or [])
        # 'hot' carries neither: a UI refresh runs no commands, and real hot
        # patchinfo files omit the keys rather than sending empty lists.
        info["apply-message"] = self.apply_message
        info["revert-message"] = self.revert_message
        info["publish"] = {"PatchType": self.patch_type}
        return info

    def render(self) -> str:
        """Render as source, matching the layout of the reference patchinfo.py."""
        lines = ["patchinfo = {"]
        info = self.as_dict()
        for key, value in info.items():
            if key == "publish":
                lines.append('  "publish": {')
                lines.append(f'    "PatchType": {_py(value["PatchType"])}')
                lines.append("  }")
            elif key == "baserole":
                # The reference file spaces this key out; keep it byte-similar.
                lines.append(f'  "baserole" : {_py(value)},')
            elif isinstance(value, list):
                lines.append(f'  "{key}": [{", ".join(_py(v) for v in value)}],')
            else:
                lines.append(f'  "{key}": {_py(value)},')
        lines.append("}")
        return "\n".join(lines) + "\n"


def _py(value) -> str:
    """Python literal for a string or None (the only types patchinfo carries)."""
    if value is None:
        return "None"
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'


def build_patch_info(
    finding: Finding,
    *,
    patch_type: str | None = None,
    baserole: str | None = None,
    actions: list[str] | None = None,
    revert_actions: list[str] | None = None,
    apply_message: str | None = None,
    revert_message: str | None = None,
    description: str | None = None,
    impacts: list[str] | None = None,
    fix_summary: str = "",
    changed_files: list[str] | None = None,
) -> PatchInfo:
    """Resolve patchinfo fields: CLI arguments win, then the XML, then defaults.

    Raises:
        PatchInfoError: for an unknown patch type or baserole, or for a warm
            patch with no actions — a daemon restart command is never guessed,
            because the wrong one runs on a live firewall. Hot patches, the
            default, need no actions.
    """
    meta = finding.patch

    # Hot is the default: a source fix needs no daemon restart or reboot
    # unless the report or the caller says otherwise.
    resolved_type = (patch_type or meta.patch_type or DEFAULT_PATCH_TYPE).lower()
    if resolved_type not in VALID_PATCH_TYPES:
        raise PatchInfoError(
            f"unknown patch type '{resolved_type}'; expected one of {', '.join(VALID_PATCH_TYPES)}."
        )

    resolved_role = (baserole or meta.baserole or DEFAULT_BASEROLE).lower()
    if resolved_role not in VALID_BASEROLES:
        raise PatchInfoError(
            f"unknown baserole '{resolved_role}'; expected one of {', '.join(VALID_BASEROLES)}."
        )

    description = description or meta.description or _describe(finding, fix_summary)
    impacts = impacts if impacts else (meta.impacts or _impacts(finding, changed_files))

    resolved_actions = actions if actions is not None else list(meta.actions)
    resolved_reverts = (
        revert_actions if revert_actions is not None else list(meta.revert_actions)
    )
    # A revert usually restarts exactly what the apply restarted.
    if resolved_actions and not resolved_reverts:
        resolved_reverts = list(resolved_actions)

    if resolved_type == "cold":
        return PatchInfo(
            description=description,
            impacts=impacts,
            patch_type=resolved_type,
            baserole=resolved_role,
            apply_message=apply_message or meta.apply_message or COLD_APPLY_MESSAGE,
            revert_message=revert_message or meta.revert_message or COLD_REVERT_MESSAGE,
        )

    if resolved_type == "hot":
        return PatchInfo(
            description=description,
            impacts=impacts,
            patch_type=resolved_type,
            baserole=resolved_role,
            actions=resolved_actions,
            revert_actions=resolved_reverts,
            apply_message=apply_message or meta.apply_message or HOT_APPLY_MESSAGE,
            revert_message=revert_message or meta.revert_message or HOT_REVERT_MESSAGE,
        )

    # warm
    if not resolved_actions:
        raise PatchInfoError(
            "a warm patch needs the daemons to restart, and one is never guessed "
            "from the source path — the wrong restart runs on a live firewall.\n"
            "Give them with --action (repeatable), e.g.\n"
            "    --action 'masterd mgmtsrvr restart'\n"
            "or add <remediation><patch-metadata><actions> to the report. "
            "Use --patch-type hot or cold if no restart is required."
        )

    daemons = _daemon_phrase(resolved_actions)
    return PatchInfo(
        description=description,
        impacts=impacts,
        patch_type=resolved_type,
        baserole=resolved_role,
        actions=resolved_actions,
        revert_actions=resolved_reverts,
        apply_message=apply_message
        or meta.apply_message
        or f"{daemons} will be restarted, you will be logged out",
        revert_message=revert_message
        or meta.revert_message
        or f"{daemons} will be restarted, you will be logged out",
    )


# Path prefix -> the subsystem an operator would recognise. Longest match wins.
COMPONENTS = (
    ("src/mgmt/ui/", "Management web interface"),
    ("src/mgmt/", "Management plane"),
    ("src/apps/mp/", "Management plane"),
    ("src/libs/mp/", "Management plane"),
    ("src/apps/dp/", "Dataplane"),
    ("src/libs/dp/", "Dataplane"),
    ("src/sys/", "System platform"),
    ("src/utils/", "Utilities"),
)


def component_for(path: str) -> str:
    """The subsystem a source path belongs to, for the impacts list."""
    for prefix, name in sorted(COMPONENTS, key=lambda c: -len(c[0])):
        if path.startswith(prefix):
            return name
    return "PAN-OS"


def _label(finding: Finding) -> str:
    """The tracking id a patch is filed under — a PAN ticket, CVE, or finding id."""
    return finding.tracking_id or finding.cve or finding.finding_id


# CWE names usually end in a short alias, quoted or not:
#   "... used in an OS Command ('OS Command Injection')"
#   "... During Web Page Generation (Cross-site Scripting)"
_CWE_ALIAS = re.compile(r"\(['\"]?([^()]+?)['\"]?\)\s*$")
_CWE_NAME_MAX = 60


def _short_cwe(name: str) -> str:
    """The parenthesised alias of a CWE name, else the name, else nothing."""
    name = " ".join((name or "").split())
    if not name:
        return ""
    match = _CWE_ALIAS.search(name)
    if match:
        return f"({match.group(1).strip()})"
    if len(name) > _CWE_NAME_MAX:
        return f"({name[:_CWE_NAME_MAX - 1].rsplit(' ', 1)[0]}…)"
    return f"({name})"


def _describe(finding: Finding, fix_summary: str = "") -> str:
    """Default description: the house prefix, then what the patch actually does.

        This is patch for 12.1.2 - PAN-288869: <what changed>

    The house form alone ("This is patch for X - ID") identifies the patch but
    says nothing about it, so whoever reads it on a device cannot tell what
    changed. The summary of the applied fix is appended when one is known.
    """
    head = f"This is patch for {finding.version} - {_label(finding)}"
    detail = " ".join((fix_summary or finding.title or "").split())
    if not detail:
        return head
    if len(detail) > 220:
        detail = detail[:219].rsplit(" ", 1)[0] + "…"
    return f"{head}: {detail}"


def _impacts(finding: Finding, changed_files: list[str] | None = None) -> list[str]:
    """Default impacts: the subsystem touched, the code changed, and the defect closed.

    "impacts" answers "what should I regression-test", so it names the affected
    area and the files rather than repeating the tracking id.
    """
    sources = [f for f in (changed_files or []) if f != "patchinfo.py"] or [finding.file]
    sources = [s for s in sources if s]

    impacts: list[str] = []
    for component in dict.fromkeys(component_for(s) for s in sources):
        touched = [s for s in sources if component_for(s) == component]
        impacts.append(f"{component}: {', '.join(touched)}")

    weakness = " ".join(x for x in (finding.cwe, _short_cwe(finding.cwe_name)) if x)
    title = " ".join((finding.title or "").split())
    if weakness and title:
        impacts.append(f"Fixes {weakness} — {title}")
    elif weakness:
        impacts.append(f"Fixes {weakness}")
    elif title:
        impacts.append(f"Fixes {title}")

    impacts.append(f"Tracked as {_label(finding)}")
    return impacts


def _daemon_phrase(actions: list[str]) -> str:
    """Turn ['masterd configd restart'] into 'configd daemons' for the message."""
    names: list[str] = []
    for action in actions:
        parts = action.split()
        # 'masterd <daemon> restart' is the house idiom; anything else is opaque.
        if len(parts) >= 3 and parts[0] == "masterd" and parts[-1] == "restart":
            names.extend(parts[1:-1])
    unique = list(dict.fromkeys(names))
    if not unique:
        return "Affected daemons"
    return f"{' '.join(unique)} daemons"
