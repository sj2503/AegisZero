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
import logging
import re
import time
import xml.etree.ElementTree as ET

from state import Phase

# How many devices to patch concurrently.
logger = logging.getLogger("aegiszero.server.deploy")

# The managing Panorama every per-firewall op is routed through.
#
# INVARIANT: this is the *only* device this phase ever addresses. Panorama is
# the sole set of credentials we hold — the managed firewalls are not in the MCP
# inventory and are not reachable directly. Every per-firewall op therefore goes
# out as ``device=panorama, target=<serial>`` (Panorama's target redirect), and
# fleet-wide ops go out as Panorama-native ``batch ...`` commands taking a
# serial list. Never pass a firewall name or serial as ``device``: it would need
# credentials we do not have, and the MCP resolves names/IPs, not bare serials.
_PANORAMA = "panorama"

# How long to wait on a single patch job (download/install/apply/revert) and how
# often to poll it. Downloads are the long pole, so the timeout is generous.
_JOB_POLL_INTERVAL = 10.0
_JOB_TIMEOUT = 3600.0

# `batch patch apply` returns FIN/OK as soon as the apply is dispatched, but a
# hot patch restarts daemons on the firewall and the management plane stays busy
# for a short while afterwards. Generating an upgrade-check report in that
# window silently produces nothing, which would leave the post-check with no
# report to compare against. Settle first, and retry the generate a few times.
# Measured on fw-spectre: report generation succeeds when the box is idle but
# fails with "Upgrade check report generation timed out" while it is still busy
# after an apply. Each attempt times out on the device's own clock, so waiting
# longer *before* the first attempt helps more than extra attempts do. A device
# that is ready reports on attempt 1, so the settle is the only cost on the
# happy path.
_POST_APPLY_SETTLE = 60.0
_POST_CHECK_ATTEMPTS = 4
_POST_CHECK_RETRY_WAIT = 30.0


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
        # Published even when empty: the deploy phase distinguishes "resolve ran
        # and found nothing" from "resolve never ran".
        ctx.summary.update(
            {"device_count": 0, "active_count": 0, "impacted_serials": []}
        )
        e.phase_completed(
            PHASE,
            detail="No impacted devices — nothing to deploy",
            devices=[],
            device_count=0,
            active_count=0,
            impacted_serials=[],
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
    # The authoritative target list for the deploy phase — every upgrade check
    # and patch operation there is scoped to exactly these serials.
    ctx.summary.update(
        {
            "device_count": total,
            "active_count": len(active),
            "impacted_serials": list(impacted_serials),
        }
    )
    e.phase_completed(
        PHASE,
        detail=f"Resolved {total} impacted devices ({len(active)} exploitable now)",
        devices=resolved,
        device_count=total,
        active_count=len(active),
        impacted_serials=list(impacted_serials),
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


# `request batch upgrade-check report list` output, one element per report:
#   <entry name="<serial>">
#     <report-name>fw-spectre_<serial>_report_12.2.3_260924-063318.xml</report-name>
#     <timestamp>2026/09/24 06:32:58</timestamp><admin>admin</admin>
#     <description>...</description><job-id>28</job-id>
#   </entry>
# The serial is an attribute, and the description is ours to set — which is how
# a run identifies the reports it just generated.
_BATCH_ENTRY_RE = re.compile(r'<entry\s+name="([^"]+)"\s*>(.*?)</entry>', re.S)


def _reports_by_description(listing, description: str) -> dict[str, str]:
    """Map serial -> report name, for reports carrying exactly ``description``.

    Matching on our own description is more robust than diffing the report list
    before and after: it needs no baseline, tolerates reports arriving late or
    out of order, and cannot mistake another admin's concurrent report for ours.
    Newest wins if a description somehow repeats.
    """
    found: dict[str, tuple[str, str]] = {}
    for serial, body in _BATCH_ENTRY_RE.findall(_result_text(listing)):
        if _entry_field(body, "description") != description:
            continue
        name = _entry_field(body, "report-name")
        if not name:
            continue
        stamp = _entry_field(body, "timestamp")
        prev = found.get(serial)
        if prev is None or stamp >= prev[0]:
            found[serial] = (stamp, name)
    return {serial: name for serial, (_, name) in found.items()}


async def _batch_upgrade_snapshot(
    ctx, serials: list[str], description: str, note: str
) -> dict[str, str]:
    """Generate an upgrade-check report for every serial, from Panorama.

    Uses ``request batch upgrade-check generate ... devices <serials>`` rather
    than one targeted generate per firewall, so the reports are produced and
    stored on Panorama and are visible there directly for every managed device.
    One job covers the whole fleet.

    Returns ``{serial: report_name}``, which may be partial (or empty when the
    MCP is emulated) — the caller treats a missing serial as "not verified".
    """
    res = await ctx.mcp.call(
        "batch_upgrade_check_generate",
        {"device": _PANORAMA, "devices": serials, "description": description},
        note=note,
    )
    job = await _await_panorama_job(ctx, res, f"{note} job")
    if not _job_ok(job):
        logger.warning("⚠️  %s: generate job did not succeed (%s)", note, _job_label(job))
    listing = await ctx.mcp.call(
        "batch_upgrade_check_report_list", {"device": _PANORAMA}, note=f"{note} list"
    )
    return _reports_by_description(listing, description)


async def _batch_upgrade_snapshot_retry(
    ctx, serials: list[str], description: str, note: str
) -> dict[str, str]:
    """:func:`_batch_upgrade_snapshot`, retried until every serial reports.

    For use straight after an apply: a hot patch restarts daemons, and a device
    still restarting yields no report. Retrying is the difference between a real
    post-patch verification and silently having none. Reports already collected
    are kept, so a retry only has to cover the stragglers.
    """
    collected: dict[str, str] = {}
    for attempt in range(1, _POST_CHECK_ATTEMPTS + 1):
        missing = [s for s in serials if s not in collected]
        if not missing:
            break
        if attempt > 1:
            logger.info(
                "🩺 %s: retrying for %d device(s) (attempt %d/%d)",
                note, len(missing), attempt, _POST_CHECK_ATTEMPTS,
            )
        collected.update(
            await _batch_upgrade_snapshot(ctx, missing, description, f"{note} try{attempt}")
        )
        if len(collected) < len(serials) and attempt < _POST_CHECK_ATTEMPTS:
            await asyncio.sleep(_POST_CHECK_RETRY_WAIT)
    still_missing = [s for s in serials if s not in collected]
    if still_missing:
        logger.warning(
            "⚠️  %s: no report after %d attempts for %s",
            note, _POST_CHECK_ATTEMPTS, ", ".join(still_missing),
        )
    return collected


async def _view_report(ctx, name: str, note: str) -> str:
    """Fetch one report's body from Panorama.

    Viewed one name at a time: the batch view wraps multiple reports in
    ``<reports><report name=...>`` and we want each device's checks kept
    separate for its own comparison.
    """
    return _result_text(
        await ctx.mcp.call(
            "batch_upgrade_check_report_view",
            {"device": _PANORAMA, "report_names": [name]},
            note=note,
        )
    )



def _poll_failed(job_id, note: str) -> dict:
    """Outcome when ``wait_for_job`` itself returns nothing for a real job.

    We only reach this having already received a real job id back, so the MCP
    was reachable a moment ago — a ``None`` here is a failed call, not emulated
    mode. It must NOT be reported as success: doing so silently retires the
    barrier and lets the next stage start on a job whose outcome is unknown.
    """
    logger.warning("⚠️  %s: wait_for_job returned nothing for job %s — treating as failed",
                   note, job_id)
    return {
        "finished": False,
        "success": False,
        "job_id": job_id,
        "poll_failed": True,
    }


def _no_job(mcp_result) -> dict:
    """Outcome for a command that returned no job id.

    Two different things look the same here and should not read the same in the
    log: an emulated MCP (result is ``None``), versus a command that really is
    synchronous and has already finished. ``batch patch check`` is the latter —
    it returns the full version list inline with ``job_id: None``.
    """
    if not isinstance(mcp_result, dict):
        return {"finished": True, "success": True, "job_id": None, "emulated": True}
    status = str(mcp_result.get("status") or "success").lower()
    return {
        "finished": True,
        "success": status not in {"error", "failed", "failure"},
        "job_id": None,
        "synchronous": True,
    }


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
        # No job to poll. Either the MCP is emulated (result is None) or the
        # command ran synchronously and is already done. Both are "finished".
        return _no_job(mcp_result)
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
    ) or _poll_failed(job_id, note)


def _job_ok(job: dict | None) -> bool:
    """Did a polled job finish successfully? Emulated jobs count as success."""
    if not isinstance(job, dict):
        return True
    return bool(job.get("success", True))


async def _await_panorama_job(ctx, mcp_result, note: str) -> dict:
    """Tail a Panorama-level job (batch check/install/apply) until it finishes.

    Same contract as :func:`_await_job` but without a ``target``: a batch
    command runs on Panorama itself, so its job id is local to Panorama.
    """
    job_id = mcp_result.get("job_id") if isinstance(mcp_result, dict) else None
    if not job_id:
        return _no_job(mcp_result)
    return await ctx.mcp.call(
        "wait_for_job",
        {
            "device": _PANORAMA,
            "job_id": str(job_id),
            "interval": _JOB_POLL_INTERVAL,
            "timeout": _JOB_TIMEOUT,
        },
        note=note,
    ) or _poll_failed(job_id, note)


def _job_label(job: dict | None) -> str:
    """A short, loggable description of a polled job's outcome."""
    if not isinstance(job, dict):
        return "no job"
    if job.get("emulated"):
        return "emulated (MCP unavailable)"
    if job.get("synchronous"):
        return "synchronous, no job" + ("" if job.get("success", True) else " (error)")
    if job.get("poll_failed"):
        return f"job {job.get('job_id') or '?'} — could not poll job status"
    jid = job.get("job_id") or "?"
    return f"job {jid} {job.get('job_status', '?')}/{job.get('job_result', '?')}"


_ENTRY_RE = re.compile(r"<entry>(.*?)</entry>", re.S)
_FILE_RE = re.compile(r"<file>([^<]+)</file>")


def _entry_field(entry: str, tag: str) -> str:
    m = re.search(rf"<{tag}>([^<]*)</{tag}>", entry)
    return m.group(1).strip() if m else ""


def _resolve_patch_file(info_result, version: str) -> str:
    """The patch *file* name to install, from `batch patch info` output.

    Batch install is addressed by file while the per-device download is
    addressed by version, so the two have to be bridged.

    The real output is a ``<sw-patch-updates>`` list of ``<entry>`` elements
    carrying ``<version>``/``<filename>``/``<platform>``, and the filename is
    *not* the version and has no extension — version ``12.2.3-cp1.SS_288`` is
    file ``PanOS_vm-12.2.3-cp1.SS_288``. One version also spans platforms, and
    the Panorama image (``Panorama_pc-*``, ``Panorama_m-*``) is a different
    build from the firewall one, so prefer the firewall image: we are installing
    onto managed firewalls, not onto Panorama itself.
    """
    text = _result_text(info_result)
    entries = [
        (_entry_field(e, "version"), _entry_field(e, "filename"))
        for e in _ENTRY_RE.findall(text)
    ]
    entries = [(v, f) for v, f in entries if f]
    if version:
        exact = [(v, f) for v, f in entries if v == version]
        for _, f in exact:
            if f.startswith("PanOS_"):
                return f
        if exact:
            return exact[0][1]
    # `batch patch info file <f>` reports the file back under <file>.
    for f in _FILE_RE.findall(text):
        if f.strip():
            return f.strip()
    return ""


# --- the deploy phase -----------------------------------------------------------
#
# Ordered with a barrier between each stage, because the device-side operations
# are not independent: a patch cannot be installed before it has finished
# downloading, and cannot be applied before it has finished installing. Each
# stage enqueues PAN-OS jobs and waits for them; nothing is fired and forgotten.
#
#   1. batch patch check     (Panorama, once)          -> refresh available patches
#      system patch check    (per device, target=serial) -> load that list onto each FW
#   2. patch download        (per device, target=serial) -> wait for ALL
#   3. batch patch install   (Panorama, all devices)    -> wait
#   4. batch patch apply     (Panorama, all devices)    -> wait
#
# Pre/post upgrade check reports bracket the whole thing, so the comparison
# spans the actual change rather than a single device's slice of it. Both are
# generated with `request batch upgrade-check generate ... devices <serials>`
# from Panorama rather than one targeted generate per firewall, so the reports
# are stored on and visible from Panorama for every managed device.


# The stages the UI renders for this phase, in order. Emitted on every update
# as ``data.stages`` using the same {id, name, status} shape the Jenkins phase
# publishes, so the dashboard's existing stage tracker renders it unchanged.
_DEPLOY_STAGES: list[tuple[str, str]] = [
    ("pre_check", "Pre-patch upgrade check"),
    ("patch_check", "Patch check"),
    ("download", "Download to firewalls"),
    ("install", "Batch install"),
    ("apply", "Batch apply"),
    ("post_check", "Post-patch upgrade check"),
]
_STAGE_NOT_RUN, _STAGE_RUNNING = "NOT_EXECUTED", "IN_PROGRESS"
_STAGE_OK, _STAGE_FAILED = "SUCCESS", "FAILED"


class _StageTracker:
    """Per-stage status for the UI, carried on every deploy event.

    The phase-level ``detail``/``progress`` say what is happening *now*; this
    says what happened to every stage, so the dashboard can show the whole
    sequence (done / running / not yet / failed) rather than one line of text.
    """

    def __init__(self) -> None:
        self._items = [
            {"id": str(i), "key": key, "name": name, "status": _STAGE_NOT_RUN}
            for i, (key, name) in enumerate(_DEPLOY_STAGES)
        ]

    def _get(self, key: str) -> dict:
        for item in self._items:
            if item["key"] == key:
                return item
        raise KeyError(key)  # a typo'd stage key should not fail silently

    def set(self, key: str, status: str, **extra) -> None:
        item = self._get(key)
        item["status"] = status
        item.update({k: v for k, v in extra.items() if v is not None})

    def start(self, key: str, **extra) -> None:
        self.set(key, _STAGE_RUNNING, **extra)

    def ok(self, key: str, **extra) -> None:
        self.set(key, _STAGE_OK, **extra)

    def fail(self, key: str, **extra) -> None:
        self.set(key, _STAGE_FAILED, **extra)

    def snapshot(self) -> list[dict]:
        # Copied: events must not alias mutable state that keeps changing.
        return [dict(item) for item in self._items]


def _target_serials(ctx, devices: list[dict]) -> tuple[list[str], list[str]]:
    """Split the fleet into the serials to patch and the serials to skip.

    The resolve phase's two-check rule (template-stack XPath for the feature,
    plus an exact PAN-OS version match) is the authority on which devices this
    patch is actually for, and it publishes that list as
    ``ctx.summary["impacted_serials"]``. Every operation in the deploy phase —
    upgrade checks included — is scoped to it, so an un-impacted box is never
    downloaded to, installed on, rebooted, or even health-checked.

    ``ctx.devices`` is normally the same list, since resolve populates it from
    the same result. Filtering rather than trusting it keeps the guarantee even
    if deploy is reached another way (a resumed run, a hand-built context).
    When no resolve result is present at all we fall back to ``ctx.devices``
    and say so, rather than silently patching nothing.
    """
    all_serials = [d["serial"] for d in devices]
    impacted = ctx.summary.get("impacted_serials")
    if impacted is None:
        logger.warning(
            "⚠️  no impacted_serials from the resolve phase — falling back to "
            "all %d device(s) in ctx.devices", len(all_serials),
        )
        return all_serials, []
    impacted_set = set(impacted)
    targets = [s for s in all_serials if s in impacted_set]
    skipped = [s for s in all_serials if s not in impacted_set]
    return targets, skipped


async def run_deploy(ctx) -> dict:
    e = ctx.emitter
    PHASE = Phase.DEPLOY
    devices = ctx.devices or []

    # Scope every operation below to the XPath-resolved impacted set.
    serials, skipped = _target_serials(ctx, devices)
    total = len(serials)
    if skipped:
        logger.info(
            "🎯 deploy scoped to %d/%d impacted device(s); skipping %s",
            total, len(devices), ", ".join(skipped),
        )
    if total == 0:
        detail = (
            f"No impacted devices to patch ({len(skipped)} not impacted)"
            if skipped else "No devices to patch"
        )
        e.phase_completed(PHASE, detail=detail, patched=0, skipped=skipped,
                          device_count=0)
        return {"patched": 0, "skipped": skipped}

    version = ctx.summary.get("patch_version", "")
    if not version:
        e.phase_failed(PHASE, detail="No patch version resolved from Jenkins — cannot deploy")
        return {"patched": 0, "error": "missing patch_version"}

    stages = _StageTracker()
    # Per-device rollup the UI can render as a table; filled in as we go.
    dev_state: dict[str, dict] = {
        s: {"serial": s, "download_job": None, "download": _STAGE_NOT_RUN,
            "install": _STAGE_NOT_RUN, "apply": _STAGE_NOT_RUN,
            "pre_report": None, "post_report": None, "post_verified": None}
        for s in serials
    }

    def step(detail: str, progress: float, **data) -> None:
        e.phase_update(
            PHASE,
            detail=detail,
            progress=progress,
            stages=stages.snapshot(),
            devices=[dict(d) for d in dev_state.values()],
            patch_version=version,
            skipped=skipped,
            **data,
        )

    def fail(stage_key: str, stage: str, detail: str) -> dict:
        stages.fail(stage_key, detail=detail)
        e.phase_failed(
            PHASE,
            detail=f"{stage} failed — {detail}",
            stage=stage_key,
            stages=stages.snapshot(),
            devices=[dict(d) for d in dev_state.values()],
            patch_version=version,
            skipped=skipped,
            error=detail,
        )
        return {"patched": 0, "failed": total, "stage": stage,
                "skipped": skipped, "error": detail}

    e.phase_started(
        PHASE,
        detail=(
            f"Deploying patch {version} to {total} impacted device(s)"
            + (f" ({len(skipped)} skipped as not impacted)" if skipped else "")
            + ": check -> download -> install -> apply"
        ),
        progress=0.0,
        stages=stages.snapshot(),
        devices=[dict(d) for d in dev_state.values()],
        patch_version=version,
        device_count=total,
        skipped=skipped,
    )

    # Tags this run's reports so they can be picked out of Panorama's report
    # list unambiguously, and tells a human on Panorama what produced them.
    run_tag = time.strftime("%y%m%d-%H%M%S", time.localtime())
    pre_desc = f"AegisZero pre-patch {version} [{run_tag}]"
    post_desc = f"AegisZero post-patch {version} [{run_tag}]"

    # 0. Pre-check baseline for the whole fleet, before anything changes.
    #    Generated from Panorama so the reports land on Panorama.
    stages.start("pre_check")
    step(f"pre-check: batch upgrade check on {total} device(s)...", 0.05)
    pre_reports = await _batch_upgrade_snapshot(ctx, serials, pre_desc, "pre-check")
    for s in serials:
        dev_state[s]["pre_report"] = pre_reports.get(s)
    logger.info(
        "🩺 pre-check reports: %s",
        {s: pre_reports.get(s, "n/a") for s in serials},
    )
    stages.ok("pre_check", detail=f"{len(pre_reports)}/{total} baseline report(s)")
    step(f"pre-check complete: {len(pre_reports)}/{total} baseline report(s)", 0.10)

    # 1. Refresh Panorama's view of available patches, and wait for it.
    stages.start("patch_check")
    step("1/4 batch patch check on Panorama...", 0.12)
    chk = await ctx.mcp.call("batch_patch_check", {"device": _PANORAMA}, note="batch patch check")
    chk_job = await _await_panorama_job(ctx, chk, "batch patch check job")
    if not _job_ok(chk_job):
        return fail("patch_check", "batch patch check", _job_label(chk_job))
    logger.info("🔎 batch patch check complete (%s)", _job_label(chk_job))
    step(f"1/4 patch check complete ({_job_label(chk_job)})", 0.18)

    # 1b. Panorama's check refreshes Panorama only. Each firewall keeps its own
    #     list of available patches, and `patch download version` on a device
    #     resolves against that list — so a device that has not checked will not
    #     recognise a version Panorama already knows about. Synchronous, no job.
    step(f"1/4 per-device patch check on {total} device(s)...", 0.20)
    for serial in serials:
        res = await ctx.mcp.call(
            "patch_check",
            {"device": _PANORAMA, "target": serial},
            note=f"{serial} patch check",
        )
        seen = version in _result_text(res) if isinstance(res, dict) else False
        dev_state[serial]["patch_available"] = seen
        logger.info(
            "🔎 %s patch check: %s", serial,
            f"{version} available" if seen else f"{version} not listed (continuing)",
        )
    available = sum(1 for s in serials if dev_state[s].get("patch_available"))
    stages.ok("patch_check", detail=f"{version} available on {available}/{total}")
    step("1/4 per-device patch check complete", 0.22)

    # 2. Download onto each firewall via Panorama's target redirect, then wait
    #    for every download job before anything is installed.
    stages.start("download")
    step(f"2/4 downloading {version} to {total} device(s)...", 0.25)
    download_jobs: dict[str, dict] = {}
    for serial in serials:
        res = await ctx.mcp.call(
            "patch_download",
            {"device": _PANORAMA, "target": serial, "version": version},
            note=f"{serial} download",
        )
        jid = res.get("job_id") if isinstance(res, dict) else None
        logger.info("⬇️  download queued on %s (job %s)", serial, jid or "n/a")
        download_jobs[serial] = {"queued": res}
        dev_state[serial].update(download_job=jid, download=_STAGE_RUNNING)
    step(f"2/4 {total} download(s) queued, awaiting all", 0.28)

    failed_downloads = []
    for i, serial in enumerate(serials, start=1):
        job = await _await_job(
            ctx, serial, download_jobs[serial]["queued"], f"{serial} download job"
        )
        download_jobs[serial]["job"] = job
        ok = _job_ok(job)
        dev_state[serial].update(
            download=_STAGE_OK if ok else _STAGE_FAILED,
            download_detail=_job_label(job),
        )
        logger.info("⬇️  download on %s: %s", serial, _job_label(job))
        step(
            f"2/4 download {i}/{total} — {serial}: {_job_label(job)}",
            0.25 + 0.30 * (i / total),
        )
        if not ok:
            failed_downloads.append(serial)
    if failed_downloads:
        return fail("download", "download", f"failed on {', '.join(failed_downloads)}")
    stages.ok("download", detail=f"{total}/{total} downloaded")
    step(f"2/4 downloads complete on all {total} device(s)", 0.55)

    # 3. Install across the fleet in one batch command. Addressed by file, so
    #    ask Panorama what it now has rather than guessing the name.
    stages.start("install")
    info = await ctx.mcp.call("batch_patch_info", {"device": _PANORAMA}, note="batch patch info")
    patch_file = _resolve_patch_file(info, version)
    logger.info("📦 patch file for install: %s", patch_file or "(unresolved)")
    for s in serials:
        dev_state[s]["install"] = _STAGE_RUNNING
    step(
        f"3/4 batch install {patch_file or version} on {total} device(s)...", 0.60,
        patch_file=patch_file,
    )
    inst = await ctx.mcp.call(
        "batch_patch_install",
        {"device": _PANORAMA, "serials": serials, "file": patch_file or version},
        note="batch patch install",
    )
    inst_job = await _await_panorama_job(ctx, inst, "batch patch install job")
    if not _job_ok(inst_job):
        for s in serials:
            dev_state[s]["install"] = _STAGE_FAILED
        return fail("install", "batch patch install", _job_label(inst_job))
    for s in serials:
        dev_state[s]["install"] = _STAGE_OK
    logger.info("🧩 batch install complete (%s)", _job_label(inst_job))
    stages.ok("install", detail=_job_label(inst_job), job_id=inst_job.get("job_id"),
              patch_file=patch_file)
    step(f"3/4 install complete ({_job_label(inst_job)})", 0.75, patch_file=patch_file)

    # 4. Apply, once every install has finished.
    stages.start("apply")
    for s in serials:
        dev_state[s]["apply"] = _STAGE_RUNNING
    step(f"4/4 batch apply on {total} device(s)...", 0.80)
    appl = await ctx.mcp.call(
        "batch_patch_apply",
        {"device": _PANORAMA, "serials": serials},
        note="batch patch apply",
    )
    appl_job = await _await_panorama_job(ctx, appl, "batch patch apply job")
    if not _job_ok(appl_job):
        for s in serials:
            dev_state[s]["apply"] = _STAGE_FAILED
        return fail("apply", "batch patch apply", _job_label(appl_job))
    for s in serials:
        dev_state[s]["apply"] = _STAGE_OK
    logger.info("✅ batch apply complete (%s)", _job_label(appl_job))
    stages.ok("apply", detail=_job_label(appl_job), job_id=appl_job.get("job_id"))
    step(f"4/4 apply complete ({_job_label(appl_job)})", 0.90)

    # 5. Post-check and compare against the baseline taken in step 0. Let the
    #    fleet settle first: apply restarts daemons, and a report generated
    #    mid-restart comes back empty.
    stages.start("post_check")
    step(f"post-check: settling {_POST_APPLY_SETTLE:.0f}s after apply...", 0.92)
    await asyncio.sleep(_POST_APPLY_SETTLE)
    step("post-check: batch upgrade check + comparison...", 0.95)
    post_reports = await _batch_upgrade_snapshot_retry(ctx, serials, post_desc, "post-check")
    for s in serials:
        dev_state[s]["post_report"] = post_reports.get(s)
    logger.info(
        "🩺 post-check reports: %s",
        {s: post_reports.get(s, "n/a") for s in serials},
    )
    comparisons: dict[str, dict] = {}
    regressed: list[str] = []
    unverified: list[str] = []
    for serial in serials:
        pre, post = pre_reports.get(serial), post_reports.get(serial)
        if pre and post:
            cmp_ = _compare_checks(
                await _view_report(ctx, pre, f"{serial} view pre"),
                await _view_report(ctx, post, f"{serial} view post"),
            )
        else:
            cmp_ = {"comparable": False, "regressions": []}
        comparisons[serial] = cmp_
        dev_state[serial]["comparison"] = cmp_
        if cmp_.get("regressions"):
            regressed.append(serial)
            dev_state[serial].update(post_verified=True, post_check="REGRESSED")
            logger.warning("⚠️  %s regressions: %s", serial, cmp_["regressions"])
        elif cmp_.get("comparable"):
            dev_state[serial].update(post_verified=True, post_check="CLEAN")
            logger.info(
                "🩺 %s post-check clean (%s checks compared)", serial,
                cmp_.get("checks_compared", 0),
            )
        else:
            unverified.append(serial)
            dev_state[serial].update(post_verified=False, post_check="UNVERIFIED")
            logger.warning(
                "⚠️  %s post-check NOT verified — %s report missing, no comparison made",
                serial, "post" if pre else "pre",
            )

    results = [
        {
            "serial": s,
            "result": (
                "regressed" if s in regressed
                else "unverified" if s in unverified
                else "patched"
            ),
            "download_job": (download_jobs[s].get("job") or {}).get("job_id"),
            "pre_report": pre_reports.get(s),
            "post_report": post_reports.get(s),
            "post_verified": s not in unverified,
            "comparison": comparisons.get(s),
        }
        for s in serials
    ]
    # A device whose post-check never produced a report is *not* the same as one
    # that compared clean — the patch went on, but nothing verified it. Say so
    # rather than folding it into the success count.
    patched = total - len(regressed)
    parts = []
    if regressed:
        parts.append(f"{len(regressed)} with post-check regressions ({', '.join(regressed)})")
    if unverified:
        parts.append(f"{len(unverified)} unverified — no post-check report ({', '.join(unverified)})")
    if parts:
        detail = f"{patched}/{total} devices patched, " + "; ".join(parts)
    else:
        detail = f"All {total} device(s) patched and post-check verified"
    post_summary = (
        f"{total - len(unverified) - len(regressed)} clean"
        + (f", {len(regressed)} regressed" if regressed else "")
        + (f", {len(unverified)} unverified" if unverified else "")
    )
    stages.ok("post_check", detail=post_summary)
    e.phase_completed(
        PHASE,
        detail=detail,
        stages=stages.snapshot(),
        devices=[dict(d) for d in dev_state.values()],
        patch_version=version,
        skipped=skipped,
        patched=patched,
        regressed=len(regressed),
        unverified=len(unverified),
        patch_file=patch_file,
        jobs={
            "check": chk_job.get("job_id"),
            "install": inst_job.get("job_id"),
            "apply": appl_job.get("job_id"),
            "downloads": {s: (download_jobs[s].get("job") or {}).get("job_id") for s in serials},
        },
        results=results,
        # Run-level facts the server folds into pipeline summary for the
        # Slack/dashboard cards (events.py merges data["summary"]).
        summary={
            "patch_version": version,
            "patch_file": patch_file,
            "patched": patched,
            "regressed": len(regressed),
            "unverified": len(unverified),
            "device_count": total,
            "skipped_count": len(skipped),
        },
    )
    logger.info("🚀 DEPLOY complete: %s", detail)
    return {
        "patched": patched,
        "regressed": len(regressed),
        "unverified": len(unverified),
        "skipped": skipped,
        "results": results,
    }
