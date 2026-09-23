"""Jenkins artifact fetch — used by the vuln-scanner SCAN phase.

Downloads a build artifact (the nightly Halo/NFAID scan report JSON) from the
internal Jenkins over the authenticated REST surface, using the same auth shape
as the team's existing ``scripts/jenkins_api`` tooling: HTTP Basic Auth with a
username + API token.

Notes
-----
* The Jenkins host (``eng-jenkins.paloaltonetworks.local``) is an internal
  ``.local`` host reachable only on the corp network / VPN, and it presents an
  internal TLS cert. So we:
    - disable TLS verification (``verify=False``), matching the existing scripts;
    - bypass any ambient HTTP(S)_PROXY (``trust_env=False``) so the request goes
      direct to the internal host instead of through an outbound proxy that
      rejects internal destinations.
* Credentials come from the environment (``JENKINS_USERNAME`` /
  ``JENKINS_API_TOKEN``), loaded from the server ``.env`` via python-dotenv.
  These are the shared server-wide Jenkins account (also used by the publish
  phase); the artifact URL is scan-specific (``HALO_SCAN_ARTIFACT_URL``).
"""

from __future__ import annotations

import logging
import os
from typing import Any

import httpx

logger = logging.getLogger("aegiszero.server.scan.jenkins")

# Default artifact for the demo run (PANOS ▸ Halo Scan ▸ build #43). Overridable
# via env so the same code fetches any run/artifact without a code change.
DEFAULT_HALO_SCAN_ARTIFACT_URL = (
    "https://eng-jenkins.paloaltonetworks.local/jenkins/job/PANOS/"
    "job/Halo%20Scan/job/Halo%20Scan/43/artifact/report-release-12.2.3.json"
)

_TIMEOUT_SECONDS = 60.0


class JenkinsArtifactError(RuntimeError):
    """Raised when the artifact cannot be fetched or is not valid JSON."""


def _credentials() -> tuple[str, str]:
    user = os.environ.get("JENKINS_USERNAME")
    token = os.environ.get("JENKINS_API_TOKEN")
    if not user or not token:
        raise JenkinsArtifactError(
            "JENKINS_USERNAME / JENKINS_API_TOKEN not set in the environment. "
            "Add them to backend/server/.env (see .env.example)."
        )
    return user, token


def artifact_url() -> str:
    """The artifact URL to fetch (env override -> demo default)."""
    return os.environ.get("HALO_SCAN_ARTIFACT_URL", DEFAULT_HALO_SCAN_ARTIFACT_URL)


def fetch_artifact_json(url: str | None = None) -> dict[str, Any]:
    """GET the Jenkins artifact and parse it as JSON.

    Parameters
    ----------
    url:
        Full artifact URL. Defaults to :func:`artifact_url` (env or demo build).

    Returns
    -------
    dict
        The parsed report JSON.

    Raises
    ------
    JenkinsArtifactError
        On missing credentials, HTTP error, or invalid JSON. The caller (the
        SCAN runner) catches this and falls back to a bundled report so the
        demo still runs off-VPN.
    """
    target = url or artifact_url()
    user, token = _credentials()

    logger.info("⬇️  Fetching Jenkins artifact: %s", target)
    try:
        # trust_env=False -> ignore ambient HTTP(S)_PROXY/NO_PROXY so the request
        # reaches the internal host directly. verify=False -> internal TLS cert.
        with httpx.Client(
            verify=False,
            trust_env=False,
            timeout=_TIMEOUT_SECONDS,
            follow_redirects=True,
        ) as client:
            resp = client.get(target, auth=(user, token))
    except httpx.HTTPError as exc:
        raise JenkinsArtifactError(f"Request to Jenkins failed: {exc}") from exc

    if resp.status_code != 200:
        raise JenkinsArtifactError(
            f"Jenkins returned {resp.status_code} for {target}: "
            f"{resp.text[:300]}"
        )

    try:
        report = resp.json()
    except ValueError as exc:
        raise JenkinsArtifactError(
            f"Artifact was not valid JSON ({exc}); first 200 bytes: "
            f"{resp.text[:200]!r}"
        ) from exc

    logger.info(
        "✅ Fetched artifact (%d bytes, %d findings)",
        len(resp.content),
        len(report.get("findings", []) or []),
    )
    return report
