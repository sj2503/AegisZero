"""Manual end-to-end exercise harness for the AegisZero Slackbot workflows.

This harness starts the live Socket Mode bot (so the buttons are interactive)
and, on startup, dispatches the requested workflow(s) with sample data to the
configured recipient groups. Demonstration hooks are registered so that when a
button is clicked, the resulting event is printed to the terminal (for example,
"PR approved by <reviewer>").

Usage:

    # Pull request approval workflow (notifies PR_REVIEWER_IDS)
    python test_flows.py pr

    # Pre-deployment approval workflow (notifies DEPLOY_APPROVER_IDS)
    python test_flows.py deploy

    # Customer remediation notification (posts to CUSTOMER_NOTIFY_CHANNEL)
    python test_flows.py remediation

    # Dispatch all three workflows
    python test_flows.py all

Click the buttons in Slack and observe the output in this terminal. Press
Ctrl-C to stop. All recipient groups and channels are read from .env
(PR_REVIEWER_IDS, DEPLOY_APPROVER_IDS, CUSTOMER_NOTIFY_CHANNEL).
"""

import os
import sys
import asyncio
import logging
import signal

from dotenv import load_dotenv
from slack_bolt.adapter.socket_mode.async_handler import AsyncSocketModeHandler

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - [AEGISZERO-TEST] - %(levelname)s - %(message)s",
    datefmt="%d-%m-%Y %H:%M:%S",
)
logger = logging.getLogger(__name__)

# Importing the bot module registers its Slack action handlers on `app`.
import slack_bot
from slack_bot import (
    app,
    send_pr_approval,
    send_deploy_approval,
    send_remediation_notice,
)
from hooks import hooks, Event


# ---------------------------------------------------------------------------
# Demonstration hooks: print each decision to the terminal so the outcome of a
# button click is visible during testing.
# ---------------------------------------------------------------------------

@hooks.on("pr.approved")
async def _on_pr_approved(event: Event):
    print(f"\n🟢 [TEST] PR APPROVED by {event.actor_name} → {event.payload}\n")


@hooks.on("pr.denied")
async def _on_pr_denied(event: Event):
    print(f"\n🔴 [TEST] PR DENIED by {event.actor_name} → {event.payload}\n")


@hooks.on("deploy.approved")
async def _on_deploy_approved(event: Event):
    print(f"\n🟢 [TEST] DEPLOYMENT APPROVED by {event.actor_name} → {event.payload}\n")
    # Illustrates the pluggable chain: after approval, a real integration would
    # trigger the patch rollout and then send the remediation notification.
    print("   ↳ (pluggable) would now trigger patch rollout + remediation notice")


@hooks.on("deploy.denied")
async def _on_deploy_denied(event: Event):
    print(f"\n🔴 [TEST] DEPLOYMENT DENIED by {event.actor_name} → {event.payload}\n")


@hooks.on("patch.remediated")
async def _on_remediated(event: Event):
    print(f"\n📢 [TEST] REMEDIATION NOTICE SENT → {event.payload}\n")


# ---------------------------------------------------------------------------
# Sample payloads
# ---------------------------------------------------------------------------

SAMPLE_PR = {
    "id": "PR-4821",
    "title": "Fix GlobalProtect gateway auth bypass",
    "vulnerability": "GlobalProtect gateway auth bypass",
    "cve": "CVE-2026-31847",
    "severity": "Critical (CVSS 9.6)",
    "commit_id": "a1b2c3d4",
    "commit_url": "https://gitlab.example.com/aegiszero/panos/-/commit/a1b2c3d4",
}

SAMPLE_DEPLOY = {
    "id": "DEP-1042",
    "cve": "CVE-2026-31847",
    "patch_type": "Hot",  # Cold / Warm / Hot
    "device_count": 4210,
    "impacted_devices": [
        "fw-lax-edge-11", "fw-sfo-dc-02", "fw-nyc-edge-04",
        "fw-lon-dc-02", "fw-tyo-edge-01", "fw-syd-dc-11", "fw-gru-dc-02",
    ],
}

SAMPLE_REMEDIATION = {
    "cve": "CVE-2026-31847",
    "title": "GlobalProtect gateway authentication bypass",
    "severity": "critical",
    "cvss": "9.6",
    "kev": True,
    "elapsed": "3h 42m",
}


async def fire(kind: str):
    """Dispatch the requested sample workflow(s)."""
    if kind in ("pr", "all"):
        logger.info("▶️  Dispatching sample pull request approval workflow...")
        await send_pr_approval(SAMPLE_PR)
    if kind in ("deploy", "all"):
        logger.info("▶️  Dispatching sample pre-deployment approval workflow...")
        await send_deploy_approval(SAMPLE_DEPLOY)
    if kind in ("remediation", "all"):
        logger.info("▶️  Dispatching sample remediation notification...")
        await send_remediation_notice(SAMPLE_REMEDIATION)


async def main():
    kind = (sys.argv[1] if len(sys.argv) > 1 else "pr").lower()
    if kind not in ("pr", "deploy", "remediation", "all"):
        print(__doc__)
        print(f"\nUnknown workflow '{kind}'. Choose one of: pr | deploy | remediation | all")
        return

    # Point the bot's Flask bridge at this event loop so HTTP-triggered
    # coroutines are scheduled correctly during the test session.
    slack_bot.BOT_LOOP = asyncio.get_running_loop()

    handler = AsyncSocketModeHandler(app, os.environ["SLACK_APP_TOKEN"])

    stop_event = asyncio.Event()

    def _stop():
        logger.info("🛑 Stopping test...")
        stop_event.set()

    for sig in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_event_loop().add_signal_handler(sig, _stop)

    logger.info(f"🚀 Starting bot in Socket Mode for the '{kind}' workflow test...")
    handler_task = asyncio.create_task(handler.start_async())

    # Allow the WebSocket connection to establish before dispatching the sample.
    await asyncio.sleep(2)
    await fire(kind)
    logger.info("✅ Sample dispatched. Click the buttons in Slack; outcomes print here.")
    logger.info("   (Press Ctrl-C to stop.)")

    stop_task = asyncio.create_task(stop_event.wait())
    done, pending = await asyncio.wait(
        [handler_task, stop_task], return_when=asyncio.FIRST_COMPLETED
    )
    for task in pending:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    try:
        await handler.close_async()
    except Exception:
        pass
    logger.info("✅ Test stopped.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("📴 Stopped by user")
