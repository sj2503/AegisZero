"""Jenkins client for the PanOS-Patch-Debug-Build patch-publish job.

Reusable, config-free adaptation of the team's ``scripts/jenkins_api`` tooling
for use by the publish pipeline phase. Three responsibilities:

  * :func:`trigger_patch_job` — POST ``buildWithParameters`` and wait only until
    the build leaves the queue (a build number is assigned), not until it
    finishes.
  * :func:`get_stages` — GET the pipeline-stage-view ``wfapi/describe`` endpoint
    and return the ordered list of stages with their live status. This is what
    drives the UI stage list over SSE.
  * :func:`get_build_result` — GET the build ``api/json`` and extract the final
    patch version (e.g. ``12.2.3-cp1.SS_287``) from the build display name.

Networking follows the same shape as ``backend/vuln-scanner/jenkins_artifact``:
the Jenkins host is an internal ``.local`` on the corp network with an internal
TLS cert, so we ``verify=False`` and ``trust_env=False`` (bypass any ambient
HTTP(S)_PROXY) so requests reach the host directly. Credentials come from the
environment (``JENKINS_USERNAME`` / ``JENKINS_API_TOKEN``).
"""

from __future__ import annotations

import logging
import os
import re
import time
from typing import Any

import httpx

logger = logging.getLogger("aegiszero.server.publish.jenkins")

JENKINS_URL = "https://eng-jenkins.paloaltonetworks.local/jenkins"
JOB_PATH = "job/Engtools/job/PanOS-Patch-Debug-Build"

_TIMEOUT_SECONDS = 60.0

# Matches the patch version as it appears in the build display name / stage
# name, e.g. "12.2.3-cp1.SS_286". Same pattern as scripts/jenkins_api.
_PATCH_VERSION_RE = re.compile(r"(\d+\.\d+[\.\d]*[-\w]*\.SS_\d+)")


class JenkinsBuildError(RuntimeError):
    """Raised when a Jenkins request fails or returns an unexpected response."""


def _credentials() -> tuple[str, str]:
    user = os.environ.get("JENKINS_USERNAME")
    token = os.environ.get("JENKINS_API_TOKEN")
    if not user or not token:
        raise JenkinsBuildError(
            "JENKINS_USERNAME / JENKINS_API_TOKEN not set in the environment. "
            "Add them to backend/server/.env (see .env.example)."
        )
    return user, token


def _client() -> httpx.Client:
    """An httpx client configured for the internal Jenkins host."""
    return httpx.Client(
        verify=False,
        trust_env=False,
        timeout=_TIMEOUT_SECONDS,
        follow_redirects=True,
    )


def build_url(build_number: int | str) -> str:
    """Human-facing build URL (also handy for the UI to link out to)."""
    return f"{JENKINS_URL}/{JOB_PATH}/{build_number}/"


def trigger_patch_job(params: dict[str, Any], poll_interval: float = 3.0) -> int:
    """Trigger the patch build job and return the assigned build number.

    ``params`` is the flat parameter dict for the job. ``IMAGE_PLATFORMS`` may be
    a list (each element sent as a repeated ``IMAGE_PLATFORMS`` query param) or a
    single string. Waits only until the build leaves the queue (fast), not until
    it completes.
    """
    user, token = _credentials()
    url = f"{JENKINS_URL}/{JOB_PATH}/buildWithParameters"

    query: list[tuple[str, str]] = []
    for key, value in params.items():
        if isinstance(value, (list, tuple)):
            for item in value:
                query.append((key, str(item)))
        else:
            query.append((key, str(value)))

    logger.info("Triggering Jenkins build: %s params=%s", url, query)
    with _client() as client:
        resp = client.post(url, params=query, auth=(user, token))
        if resp.status_code != 201:
            raise JenkinsBuildError(
                f"Failed to trigger build: {resp.status_code} {resp.text[:300]}"
            )

        location = resp.headers.get("Location")
        if not location:
            raise JenkinsBuildError("Trigger succeeded but no queue Location header returned.")
        queue_item_url = location.rstrip("/") + "/api/json"
        logger.info("Build queued: %s", location)

        # Wait only until a build number is assigned to the queue item.
        while True:
            time.sleep(poll_interval)
            data = client.get(queue_item_url, auth=(user, token)).json()
            if data.get("cancelled"):
                raise JenkinsBuildError("Build was cancelled in queue.")
            executable = data.get("executable")
            if executable and executable.get("number") is not None:
                build_number = int(executable["number"])
                logger.info("Build number assigned: #%d (%s)", build_number, build_url(build_number))
                return build_number
            logger.info("Queue: %s", data.get("why", "waiting..."))


def get_stages(build_number: int) -> dict[str, Any]:
    """GET the pipeline-stage-view for a build.

    Returns ``{"status": <run status>, "name": <display name>,
    "stages": [{"id", "name", "status"}, ...]}`` in pipeline order. Statuses are
    Jenkins' own: SUCCESS / FAILED / IN_PROGRESS / NOT_EXECUTED /
    PAUSED_PENDING_INPUT / ABORTED.
    """
    user, token = _credentials()
    url = f"{JENKINS_URL}/{JOB_PATH}/{build_number}/wfapi/describe"
    with _client() as client:
        resp = client.get(url, auth=(user, token))
    if resp.status_code == 404:
        # Stage view not available yet (build just started) — treat as empty.
        return {"status": "IN_PROGRESS", "name": "", "stages": []}
    if resp.status_code != 200:
        raise JenkinsBuildError(
            f"wfapi/describe returned {resp.status_code} for build #{build_number}: "
            f"{resp.text[:300]}"
        )
    data = resp.json()
    stages = [
        {
            "id": str(s.get("id", "")),
            "name": s.get("name", ""),
            "status": s.get("status", ""),
        }
        for s in data.get("stages", [])
    ]
    return {
        "status": data.get("status", ""),
        "name": data.get("name", ""),
        "stages": stages,
    }


def _extract_patch_version(build_data: dict) -> str | None:
    for field in ("displayName", "fullDisplayName", "description"):
        text = build_data.get(field) or ""
        match = _PATCH_VERSION_RE.search(text)
        if match:
            return match.group(1)
    return None


def get_build_result(build_number: int) -> dict[str, Any]:
    """GET the build ``api/json`` and return status + extracted patch version.

    Returns ``{"building", "result", "patch_version", "name"}`` where
    ``patch_version`` is None until the build has finished successfully with a
    parseable display name.
    """
    user, token = _credentials()
    url = f"{JENKINS_URL}/{JOB_PATH}/{build_number}/api/json"
    with _client() as client:
        resp = client.get(url, auth=(user, token))
    if resp.status_code != 200:
        raise JenkinsBuildError(
            f"build api/json returned {resp.status_code} for build #{build_number}: "
            f"{resp.text[:300]}"
        )
    data = resp.json()
    building = data.get("building", False)
    result = data.get("result")
    patch_version = None
    if not building:
        patch_version = _extract_patch_version(data)
    return {
        "building": building,
        "result": result,
        "patch_version": patch_version,
        "name": data.get("displayName") or data.get("fullDisplayName") or "",
    }
