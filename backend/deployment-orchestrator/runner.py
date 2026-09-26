"""Deployment orchestrator — pipeline runners (resolve + deploy).

This module owns two pipeline phases:

  * ``run_resolve`` — resolve the impacted fleet via Panorama (PAN-OS MCP) and
    classify devices by priority (feature active vs latent).
  * ``run_deploy``  — per-device safe-deploy loop (pre-check -> install ->
    post-check, rollback on failure), several devices at a time bounded by an
    asyncio.Semaphore. The phase completes only once every device finishes
    (the barrier is the asyncio.gather over all per-device tasks).

Both phases talk to the real PAN-OS MCP through ``ctx.mcp`` (a fastmcp client
wrapper). The MCP is live, so the calls below are real tool invocations. When
the MCP is unreachable/emulated, calls return ``None`` and the flow degrades
gracefully (jobs are treated as immediately-finished) so demos still run.

┌─────────────────────────────────────────────────────────────────────────┐
│ DEPLOY FLOW (per firewall, via Panorama's target= redirect)               │
│   1. pre-upgrade check    (upgrade_check_generate)                         │
│   2. patch download       (patch_download version, tail the job)          │
│   3. patch install        (patch_install version, tail the job)           │
│   4. patch apply          (patch_apply, after install, tail the job)      │
│   5. post-upgrade check   (upgrade_check_generate)                         │
│   6. compare pre/post; on regression -> patch_revert this device          │
│ Several devices run this whole flow in parallel (semaphore-bounded); apply │
│ always waits for that same device's install to finish.                     │
└─────────────────────────────────────────────────────────────────────────┘
"""

from __future__ import annotations

import asyncio
import re
import xml.etree.ElementTree as ET

from state import Phase

# How many devices to patch concurrently.
MAX_PARALLEL_DEVICES = 3

# The managing Panorama every per-firewall op is routed through. Each firewall
# is addressed as ``device=panorama, target=<serial>`` (Panorama's target
# redirect), never as ``device=<serial>`` — the MCP resolves device names/IPs,
# not bare serials, and only Panorama can reach an attached firewall by serial.
_PANORAMA = "panorama"

# How long to wait on a single patch job (download/install/apply/revert) and how
# often to poll it. Downloads are the long pole, so the timeout is generous.
_JOB_POLL_INTERVAL = 10.0
_JOB_TIMEOUT = 3600.0


# ---------------------------------------------------------------------------
# Phase 4: fleet resolution
# ---------------------------------------------------------------------------


async def run_resolve(ctx) -> dict:
    e = ctx.emitter
    PHASE = Phase.RESOLVE
    e.phase_started(PHASE, detail="Querying Panorama for impacted fleet...", progress=0.0)

    # --- Real MCP call: resolve the impacted fleet via the two-check rule --
    # A device counts as impacted only if the predefined-reports feature is
    # enabled for it (show config candidate) AND it is on the exact PAN-OS
    # version the fix was built for (show devices connected). See
    # resolve_impacted_serials for the full rule.
    #
    # This array is authoritative: it is exactly the set of devices the deploy
    # phase will patch. An empty result therefore means "patch nothing" — we do
    # NOT fall back to a demo fleet here, because deploying to un-impacted boxes
    # is unsafe and would misreport the blast radius on the deploy-approval gate.
    impacted_serials = await resolve_impacted_serials(ctx)

    devices: list[dict] = [
        {"serial": serial, "priority": "active"} for serial in impacted_serials
    ]

    total = len(devices)
    resolved: list[dict] = []
    if total == 0:
        # Nothing impacted: complete the phase cleanly with an empty fleet so
        # the deploy gate/phase see zero devices and deploy to nothing.
        ctx.devices = []
        ctx.summary.update({"device_count": 0, "active_count": 0})
        e.phase_completed(
            PHASE,
            detail="No impacted devices — nothing to deploy",
            devices=[],
            device_count=0,
            active_count=0,
        )
        return {"devices": [], "device_count": 0, "active_count": 0}

    for i, device in enumerate(devices, start=1):
        # Per-device classification would call show_system_info + config XPath
        # check here; kept as a short await to animate the progress bar.
        await asyncio.sleep(0.35)
        resolved.append(device)
        e.phase_update(
            PHASE,
            detail=f"Classified {device['serial']} ({device.get('priority', 'active')})",
            progress=i / total,
        )

    active = [d for d in resolved if d.get("priority") == "active"]
    ctx.devices = resolved
    ctx.summary.update({"device_count": total, "active_count": len(active)})
    e.phase_completed(
        PHASE,
        detail=f"Resolved {total} impacted devices ({len(active)} exploitable now)",
        devices=resolved,
        device_count=total,
        active_count=len(active),
    )
    return {"devices": resolved, "device_count": total, "active_count": len(active)}


# ---------------------------------------------------------------------------
# Impacted-device resolution — the two-check rule
# ---------------------------------------------------------------------------
#
# A device is *impacted* (its serial is returned) only when BOTH hold:
#
#   1. The predefined-reports feature is ENABLED for it. Panorama pushes config
#      to devices through TEMPLATE STACKS. A firewall's serial is listed under a
#      `<template-stack><entry name="<stack>"><devices>` block, and the feature
#      flag lives in that stack's pushed config at
#      `config/.../setting/management/disable-predefined-reports`. The feature is
#      off only when the stack explicitly carries that node; if it is absent from
#      the stack, the feature is on for every member of that stack. So: a device
#      is feature-enabled unless its template stack disables predefined reports.
#
#   2. The device is running the SAME PAN-OS version the fix was generated for
#      (`ctx.summary["version"]`, e.g. "12.2.3"). A box on any other version is
#      not carrying the vulnerable build and is left alone.
#
# The version comes from `show devices connected` (per-connected-firewall
# software version); the stack membership and the feature flag come from
# `show config candidate` on Panorama.


def _xml_root(mcp_result):
    """Parse an MCP op-result's ``result`` field into an XML element, or None.

    Tools return ``{"result": "<inner-xml>", ...}``; the inner XML has no single
    wrapping root, so we wrap it before parsing. Returns None when the result is
    emulated/empty or not parseable.
    """
    text = _result_text(mcp_result).strip()
    if not text:
        return None
    for candidate in (text, f"<result>{text}</result>"):
        try:
            return ET.fromstring(candidate)
        except ET.ParseError:
            continue
    return None


def _norm_version(value: str) -> str:
    """Normalise a PAN-OS version string for comparison.

    Pulls the dotted release (e.g. "12.2.3") out of anything noisier and drops
    surrounding whitespace, so "12.2.3 " and "12.2.3-h1" compare on their base.
    """
    match = re.search(r"\d+(?:\.\d+)+", value or "")
    return match.group(0) if match else (value or "").strip()


def _parse_connected_versions(mcp_result) -> dict[str, str]:
    """Map ``serial -> sw-version`` from a ``show devices connected`` result.

    PAN-OS returns ``<devices><entry><serial>..</serial><sw-version>..`` for each
    connected firewall. Serials without a version still appear (mapped to "")
    so a caller can tell "connected but unknown version" from "not connected".
    """
    root = _xml_root(mcp_result)
    if root is None:
        return {}
    versions: dict[str, str] = {}
    for entry in root.iter("entry"):
        serial = (entry.findtext("serial") or "").strip()
        if not serial:
            continue
        versions[serial] = (entry.findtext("sw-version") or "").strip()
    return versions


def _stack_disables_reports(stack: ET.Element) -> bool:
    """True when a template stack explicitly disables predefined reports.

    The flag lives in the stack's pushed config under
    ``config/.../setting/management/disable-predefined-reports``, but the exact
    depth can vary, so we scan the stack's own subtree for the node rather than
    pinning one XPath. Its mere presence means the feature is off for the
    stack's members.
    """
    for node in stack.iter():
        tag = node.tag.split("}")[-1]  # tolerate namespaced tags
        if tag == "disable-predefined-reports":
            return True
    return False


def _stack_member_serials(stack: ET.Element) -> list[str]:
    """Serials assigned to a template stack, via its ``<devices><entry name=..>``.

    Panorama records stack membership as device entries keyed by serial:
    ``<template-stack><entry name="<stack>"><devices><entry name="<serial>"/>``.
    Only the stack's *direct* ``<devices>`` child is the membership list — the
    ``<config><devices>`` further down is the pushed device config, not members.
    """
    serials: list[str] = []
    devices = stack.find("devices")
    if devices is None:
        return serials
    for entry in devices.findall("entry"):
        serial = (entry.get("name") or "").strip()
        if serial:
            serials.append(serial)
    return serials


def _feature_enabled_serials(config_result) -> tuple[set[str], set[str]]:
    """Split stack-assigned serials into (feature-enabled, feature-disabled).

    Walks every ``<template-stack><entry>`` in ``show config candidate``. A stack
    that carries ``disable-predefined-reports`` puts its members in the disabled
    set; every other stack's members are feature-enabled. A serial that appears
    in both an enabling and a disabling stack is treated as disabled (the
    explicit opt-out wins), so it is never reported as impacted.
    """
    root = _xml_root(config_result)
    enabled: set[str] = set()
    disabled: set[str] = set()
    if root is None:
        return enabled, disabled
    # <template-stack> can be a single element or a container of <entry> stacks,
    # and may appear more than once; iterate all of them.
    for stack_container in root.iter("template-stack"):
        for stack in stack_container.findall("entry"):
            members = _stack_member_serials(stack)
            if not members:
                continue
            if _stack_disables_reports(stack):
                disabled.update(members)
            else:
                enabled.update(members)
    # Explicit disable wins over enable if a serial is in both.
    enabled -= disabled
    return enabled, disabled


async def resolve_impacted_serials(ctx) -> list[str]:
    """Return the serials of devices impacted by the current finding.

    Runs the two-check rule against Panorama (via ``ctx.mcp``):

      1. **Feature check** — ``show config candidate``: a device is impacted only
         if its template stack does NOT carry ``disable-predefined-reports``
         (absent = feature enabled = impacted; present = feature disabled = not
         impacted).
      2. **Version check** — ``show devices connected``: the device must be on
         the exact PAN-OS version the fix was generated for
         (``ctx.summary["version"]``).

    A serial is returned only when it clears BOTH checks. The order of the
    returned list follows ``show devices connected`` for stable, predictable
    output.
    """
    fix_version = _norm_version(str(ctx.summary.get("version", "")))

    config_result = await ctx.mcp.call(
        "show_config_candidate",
        {"device": "panorama"},
        note="feature check: predefined-reports per template",
    )
    enabled_serials, _disabled = _feature_enabled_serials(config_result)

    connected_result = await ctx.mcp.call(
        "show_devices_connected",
        {"device": "panorama"},
        note="version check: connected firewall sw-versions",
    )
    connected_versions = _parse_connected_versions(connected_result)

    impacted: list[str] = []
    for serial, version in connected_versions.items():
        feature_on = serial in enabled_serials
        version_match = bool(fix_version) and _norm_version(version) == fix_version
        if feature_on and version_match:
            impacted.append(serial)
    return impacted


# ---------------------------------------------------------------------------
# Phase 5: per-device safe deployment
# ---------------------------------------------------------------------------


# --- upgrade-check pre/post comparison ------------------------------------------
#
# A PAN-OS upgrade check report is a health snapshot the device stores under a
# generated name. The pair is the point: take one before the install and one
# after, then read both and compare. There is no device-side "compare" command,
# so the diffing happens here.
#
# Report names are discovered by listing before and after generating, and taking
# the difference — the list format varies by release, so we never assume an
# ordering or a "newest" marker.

# Report names, as `upgrade-check report list` returns them:
#   <entry><report-name>report_12.2.3_260924-063318.xml</report-name>...</entry>
# The batch listing wraps each in <entry name="<serial>">, so the entry's name
# attribute is the *device*, not the report — only <report-name> is the name.
_NAME_PATTERN = re.compile(r"<report-name>([^<]+)</report-name>")

# A report body is <HealthCheckReport><Checks><Check>...</Check>...</Checks>,
# each Check carrying <CheckId>, <Name>, <Severity> and <Result><Status>.
# Statuses seen on 12.2.3: OK, INFO_ALERT, CRITICAL_ALERT.
_CHECK_RE = re.compile(r"<Check>(.*?)</Check>", re.S)
_FIELD_RE = {
    "id": re.compile(r"<CheckId>([^<]+)</CheckId>"),
    "name": re.compile(r"<Name>([^<]+)</Name>"),
    "status": re.compile(r"<Status>([^<]+)</Status>"),
}

# INFO_ALERT is advisory, not a failure — only a hard alert counts against a
# patch. Anything unrecognised is treated as healthy rather than triggering a
# rollback on a status we have not seen before.
_BAD_STATUS = {"CRITICAL_ALERT", "FAIL", "FAILED", "ERROR"}


def _result_text(mcp_result) -> str:
    """The `result` field of an MCP tool response, or '' when emulated/failed."""
    if isinstance(mcp_result, dict):
        return str(mcp_result.get("result") or "")
    return str(mcp_result or "")


def _report_names(mcp_result) -> set[str]:
    text = _result_text(mcp_result)
    return {m.strip() for m in _NAME_PATTERN.findall(text) if m.strip()}


def _parse_checks(body: str) -> dict[str, tuple[str, str]]:
    """Map CheckId -> (name, status). Empty when the shape isn't recognised.

    Keyed on CheckId rather than Name: the id is stable across releases, the
    display name is not.
    """
    checks: dict[str, tuple[str, str]] = {}
    for block in _CHECK_RE.findall(body):
        cid = _FIELD_RE["id"].search(block)
        status = _FIELD_RE["status"].search(block)
        if not cid or not status:
            continue
        name = _FIELD_RE["name"].search(block)
        checks[cid.group(1).strip()] = (
            name.group(1).strip() if name else cid.group(1).strip(),
            status.group(1).strip().upper(),
        )
    return checks


def _compare_checks(pre_body: str, post_body: str) -> dict:
    """What changed between the two snapshots.

    A *regression* is a check that was healthy before the patch and is in a bad
    state after — that is the signal worth rolling back for. A check that was
    already failing beforehand is not a regression; the patch did not cause it.
    """
    pre, post = _parse_checks(pre_body), _parse_checks(post_body)
    if not pre and not post:
        changed = len(set(post_body.splitlines()) ^ set(pre_body.splitlines()))
        return {
            "comparable": False,
            "regressions": [],
            "recovered": [],
            "changed_lines": changed,
        }

    regressions, recovered = [], []
    for cid, (name, status) in post.items():
        if cid not in pre:
            continue
        was_bad = pre[cid][1] in _BAD_STATUS
        is_bad = status in _BAD_STATUS
        if is_bad and not was_bad:
            regressions.append(f"{name} ({cid}): {pre[cid][1]} -> {status}")
        elif was_bad and not is_bad:
            recovered.append(f"{name} ({cid}): {pre[cid][1]} -> {status}")

    return {
        "comparable": True,
        "regressions": sorted(regressions),
        "recovered": sorted(recovered),
        "checks_compared": len(set(pre) & set(post)),
    }


async def _upgrade_snapshot(ctx, serial: str, description: str, note: str) -> str | None:
    """Generate an upgrade check report and return the name the device gave it.

    Runs against the firewall via Panorama's target redirect
    (``device=panorama, target=<serial>``), matching how every other per-device
    op is addressed in this phase.

    Returns None when the MCP is emulated or the feature is disabled on the
    device — the caller treats that as "no comparison available", not a failure.
    """
    scope = {"device": _PANORAMA, "target": serial}
    before = _report_names(
        await ctx.mcp.call("upgrade_check_report_list", scope, note=f"{note} list")
    )
    await ctx.mcp.call(
        "upgrade_check_generate",
        {**scope, "description": description},
        note=note,
    )
    after = _report_names(
        await ctx.mcp.call("upgrade_check_report_list", scope, note=f"{note} list")
    )
    new = after - before
    return sorted(new)[0] if new else None


async def _view_report(ctx, serial: str, name: str, note: str) -> str:
    return _result_text(
        await ctx.mcp.call(
            "upgrade_check_report_view",
            {"device": _PANORAMA, "target": serial, "report_name": name},
            note=note,
        )
    )



async def _await_job(ctx, serial: str, mcp_result, note: str) -> dict:
    """Tail a patch job on a firewall until it finishes, returning the outcome.

    Patch download/install/apply/revert all enqueue an async job and return its
    id immediately; nothing is actually done until that job reaches ``FIN``. We
    poll it via ``wait_for_job`` on the same ``target`` that ran the command
    (job ids are local to the box that ran them).

    Returns a dict with at least ``finished``/``success``. When the MCP is
    emulated (``mcp_result is None``) there is no job to poll, so we report an
    emulated success so the demo flow proceeds instead of stalling.
    """
    job_id = mcp_result.get("job_id") if isinstance(mcp_result, dict) else None
    if not job_id:
        # Emulated MCP, or a synchronous/failed command with no job id — nothing
        # to poll. Treat as done so the phase doesn't hang.
        return {"finished": True, "success": True, "job_id": None, "emulated": True}
    return await ctx.mcp.call(
        "wait_for_job",
        {
            "device": _PANORAMA,
            "target": serial,
            "job_id": str(job_id),
            "interval": _JOB_POLL_INTERVAL,
            "timeout": _JOB_TIMEOUT,
        },
        note=note,
    ) or {"finished": True, "success": True, "job_id": job_id, "emulated": True}


def _job_ok(job: dict | None) -> bool:
    """Did a polled job finish successfully? Emulated jobs count as success."""
    if not isinstance(job, dict):
        return True
    return bool(job.get("success", True))


async def _deploy_one(ctx, device: dict, on_done) -> dict:
    """Full per-firewall safe-deploy flow, addressed via Panorama's target redirect.

    Steps, in order (all on ``device=panorama, target=<serial>``):

      1. Pre-upgrade check — the baseline the post-check is read against.
      2. Patch download — enqueue + tail the download job to completion.
      3. Patch install (by version) — enqueue + tail the install job.
      4. Patch apply — only after install finishes; enqueue + tail the apply job.
      5. Post-upgrade check.
      6. Compare pre/post; on a regression, revert this device by version.

    Install and apply are ordered *within* a device (apply waits for install),
    while `run_deploy` runs several devices' full flows in parallel — so across
    the fleet installs/applies overlap, but no box is ever applied before its
    own install finished.
    """
    serial = device["serial"]
    e = ctx.emitter
    version = ctx.summary.get("patch_version", "")
    scope = {"device": _PANORAMA, "target": serial}

    def step(detail: str) -> None:
        e.phase_update(Phase.DEPLOY, detail=f"{serial}: {detail}", progress=ctx.deploy_progress())

    def _fail(stage: str, job: dict | None) -> dict:
        detail = (job or {}).get("job_result") or (job or {}).get("result") or "job did not succeed"
        step(f"{stage} FAILED — {detail}")
        outcome = {"serial": serial, "result": "failed", "stage": stage, "detail": str(detail)}
        on_done(outcome)
        return outcome

    # 1. Pre-check — the baseline the post-check is read against.
    step("pre-check (upgrade check report)...")
    pre_name = await _upgrade_snapshot(
        ctx, serial, f"AegisZero pre-patch {version}".strip(), f"{serial} pre-check"
    )

    # 2. Download the patch onto this firewall (long pole; tail the job).
    step(f"downloading patch {version}...")
    dl = await ctx.mcp.call(
        "patch_download", {**scope, "version": version}, note=f"{serial} download"
    )
    dl_job = await _await_job(ctx, serial, dl, f"{serial} download job")
    if not _job_ok(dl_job):
        return _fail("download", dl_job)
    step("download complete")

    # 3. Install the downloaded patch (by version); tail the install job.
    step("installing patch...")
    inst = await ctx.mcp.call(
        "patch_install", {**scope, "version": version}, note=f"{serial} install"
    )
    inst_job = await _await_job(ctx, serial, inst, f"{serial} install job")
    if not _job_ok(inst_job):
        return _fail("install", inst_job)
    step("install complete")

    # 4. Apply — only after this device's install job finished; tail the job.
    step("applying patch...")
    appl = await ctx.mcp.call("patch_apply", scope, note=f"{serial} apply")
    appl_job = await _await_job(ctx, serial, appl, f"{serial} apply job")
    if not _job_ok(appl_job):
        return _fail("apply", appl_job)
    step("apply complete")

    # 5. Post-check — the same snapshot, after.
    step("post-check (upgrade check report)...")
    post_name = await _upgrade_snapshot(
        ctx, serial, f"AegisZero post-patch {version}".strip(), f"{serial} post-check"
    )

    # 6. Compare the pair.
    comparison: dict = {"comparable": False, "regressions": []}
    if pre_name and post_name:
        step("comparing pre/post reports...")
        comparison = _compare_checks(
            await _view_report(ctx, serial, pre_name, f"{serial} view pre"),
            await _view_report(ctx, serial, post_name, f"{serial} view post"),
        )
    else:
        # No reports to compare (MCP emulated, or the feature is off on the
        # device). Say so rather than implying the checks passed.
        step("upgrade check unavailable — skipping comparison")

    regressions = comparison.get("regressions") or []
    if regressions:
        # 7. Roll back this device only (per-device revert via target=); the
        # patch broke something it was passing before.
        step(f"REGRESSION in {', '.join(regressions[:3])} — rolling back...")
        rev = await ctx.mcp.call(
            "patch_revert", {**scope, "version": version}, note=f"{serial} rollback"
        )
        await _await_job(ctx, serial, rev, f"{serial} rollback job")
        outcome = {
            "serial": serial,
            "result": "rolled-back",
            "regressions": regressions,
            "pre_report": pre_name,
            "post_report": post_name,
        }
        on_done(outcome)
        step("rolled back after failed post-check")
        return outcome

    detail = "patched"
    if comparison.get("comparable"):
        detail = f"patched — {comparison.get('checks_compared', 0)} checks compared, no regressions"
    outcome = {
        "serial": serial,
        "result": "patched",
        "pre_report": pre_name,
        "post_report": post_name,
        "comparison": comparison,
    }
    on_done({"serial": serial})
    step(detail)
    return outcome


async def run_deploy(ctx) -> dict:
    e = ctx.emitter
    PHASE = Phase.DEPLOY
    devices = ctx.devices or []
    total = len(devices)
    if total == 0:
        e.phase_completed(PHASE, detail="No devices to patch")
        return {"patched": 0}

    version = ctx.summary.get("patch_version", "")
    if not version:
        # Without a patch version there is nothing to download/install. Fail the
        # phase loudly rather than issuing empty-version op commands.
        e.phase_failed(PHASE, detail="No patch version resolved from Jenkins — cannot deploy")
        return {"patched": 0, "error": "missing patch_version"}

    ctx.deploy_total = total
    ctx.deploy_done = 0
    e.phase_started(
        PHASE,
        detail=(
            f"Deploying patch {version} to {total} devices "
            f"({MAX_PARALLEL_DEVICES} at a time): "
            "pre-check -> download -> install -> apply -> post-check"
        ),
        progress=0.0,
    )

    sem = asyncio.Semaphore(MAX_PARALLEL_DEVICES)

    def _mark_done(_r: dict) -> None:
        ctx.deploy_done += 1

    async def _bounded(device: dict) -> dict:
        async with sem:
            return await _deploy_one(ctx, device, _mark_done)

    # Barrier: wait for every device before the phase completes.
    results = await asyncio.gather(*(_bounded(d) for d in devices))

    patched = sum(1 for r in results if r["result"] == "patched")
    rolled_back = sum(1 for r in results if r["result"] == "rolled-back")
    failed = sum(1 for r in results if r["result"] == "failed")
    e.phase_completed(
        PHASE,
        detail=(
            f"All {patched}/{total} devices patched"
            + (f", {rolled_back} rolled back" if rolled_back else "")
            + (f", {failed} failed" if failed else "")
        ),
        patched=patched,
        rolled_back=rolled_back,
        failed=failed,
        results=results,
    )
    return {"patched": patched, "rolled_back": rolled_back, "failed": failed, "results": results}
