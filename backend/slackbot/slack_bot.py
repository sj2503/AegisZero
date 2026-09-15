"""AegisZero Slackbot: approval workflows and customer notifications.

Runs in Socket Mode (no public endpoint required) alongside a lightweight Flask
control server that lets external systems trigger the workflows over HTTP.

The implementation follows the structure of the reference JIRA_Slackbot:
  * A slack_bolt AsyncApp paired with an AsyncSocketModeHandler.
  * @app.action handlers that acknowledge the interaction and then call
    chat_update() to replace the action buttons with a resolved status line
    (for example, "Approved by <reviewer>").
  * A main() entry point with signal handling and graceful async shutdown.

The bot implements three workflows:

  1. Pull request approval: notifies the reviewer group (set 1) with the
     vulnerability details, a link to the commit, and Approve/Deny buttons.
  2. Pre-deployment approval: notifies the approver group (set 2) with the CVE,
     impacted devices, and patch type, offering Deploy, Schedule (inert), and
     Deny actions.
  3. Remediation notification: sends a customer-facing "perimeter secured"
     message confirming that the patch was installed and the vulnerability
     remediated. The message format is derived from option2.html.

Side effects that should follow a decision are dispatched through the pluggable
hooks in hooks.py, keeping this module focused on the Slack interaction.
"""

import os
import json
import asyncio
import logging
import signal
import threading

from flask import Flask, request, jsonify
from slack_bolt.async_app import AsyncApp
from slack_bolt.adapter.socket_mode.async_handler import AsyncSocketModeHandler
from dotenv import load_dotenv

from hooks import hooks

# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - [AEGISZERO-BOT] - %(levelname)s - %(message)s",
    datefmt="%d-%m-%Y %H:%M:%S",
)
logger = logging.getLogger(__name__)

# Slack app. In Socket Mode this uses the bot token for Web API calls and the
# app-level token (below) to establish the WebSocket connection.
app = AsyncApp(token=os.environ.get("SLACK_BOT_TOKEN"))

# Button styles used throughout: "primary" renders green, "danger" renders red.
STYLE_PRIMARY = "primary"  # green
STYLE_DANGER = "danger"    # red

# Attachment accent-bar colors. Each notification is wrapped in an attachment so
# it renders as a distinct, color-coded card, giving a clear visual difference
# between the workflows and separating consecutive messages from one another.
ACCENT_PR = "#3b82f6"        # blue   — PR review requests
ACCENT_DEPLOY = "#f59e0b"    # amber  — pre-deployment approvals
ACCENT_OK = "#22c55e"        # green  — success (approved / remediated)
ACCENT_DENY = "#ef4444"      # red    — denied

# Reference to the bot's asyncio event loop, captured in main(). The Flask
# server runs on a separate thread and uses this loop to schedule Slack API
# coroutines back onto the bot.
BOT_LOOP: asyncio.AbstractEventLoop | None = None


# ---------------------------------------------------------------------------
# Environment-driven recipient configuration
# ---------------------------------------------------------------------------

def _parse_ids(raw: str | None) -> list[str]:
    """Parse a comma- or newline-separated list of Slack user IDs from an env var."""
    if not raw:
        return []
    return [part.strip() for part in raw.replace("\n", ",").split(",") if part.strip()]


# Set 1 reviews pull requests; set 2 approves deployments. The customer channel
# receives the remediation notifications.
PR_REVIEWERS = _parse_ids(os.environ.get("PR_REVIEWER_IDS"))
DEPLOY_APPROVERS = _parse_ids(os.environ.get("DEPLOY_APPROVER_IDS"))
CUSTOMER_CHANNEL = os.environ.get("CUSTOMER_NOTIFY_CHANNEL")  # Channel ID, or user ID for a DM.


async def _resolve_name(client, user_id: str) -> str:
    """Return a display name for a Slack user ID, falling back to the ID itself.

    Prefers, in order: real name, profile display name, handle. Requires the
    bot to have the `users:read` scope; if the lookup fails (commonly a missing
    scope) the failure is logged and the raw ID is returned.
    """
    try:
        info = await client.users_info(user=user_id)
        u = info["user"]
        profile = u.get("profile", {}) or {}
        return (
            u.get("real_name")
            or profile.get("real_name")
            or profile.get("display_name")
            or u.get("name")
            or user_id
        )
    except Exception as e:
        logger.warning(
            f"⚠️ Could not resolve name for {user_id} ({e}); "
            f"falling back to ID. Ensure the bot has the 'users:read' scope."
        )
        return user_id


def _attachment_blocks(body: dict) -> list[dict]:
    """Return the block list from an interactive message.

    Messages are posted wrapped in a colored attachment, so on a button click
    the original blocks are found under message.attachments[0].blocks. Falls
    back to message.blocks if no attachment is present.
    """
    message = body.get("message", {})
    attachments = message.get("attachments") or []
    if attachments and attachments[0].get("blocks"):
        return attachments[0]["blocks"]
    return message.get("blocks", [])


# ===========================================================================
# Workflow 1: Pull request approval (reviewer group, set 1)
# ===========================================================================

def _pr_blocks(pr: dict, resolved: str | None = None) -> list[dict]:
    """Build the Block Kit payload for a pull request approval message.

    When `resolved` is provided, the Approve/Deny buttons are omitted and a
    status line is shown in their place (for example, "Approved by <reviewer>").
    """
    vuln = pr.get("vulnerability", "Unknown vulnerability")
    cve = pr.get("cve", "")
    commit_id = pr.get("commit_id", "")
    commit_url = pr.get("commit_url", "")
    title = pr.get("title", "Patch pull request")
    severity = pr.get("severity", "")

    commit_line = (
        f"<{commit_url}|*{commit_id}*>" if commit_url else f"*{commit_id or 'n/a'}*"
    )

    blocks: list[dict] = [
        {
            "type": "header",
            "text": {"type": "plain_text", "text": "🔍 PR Review Requested"},
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": (
                    f"*{title}*\n"
                    f"🛡️ *Vulnerability:* {vuln}"
                    + (f"  ·  *{cve}*" if cve else "")
                    + (f"\n🔥 *Severity:* *{severity}*" if severity else "")
                    + f"\n🔗 *Commit:* {commit_line}"
                ),
            },
        },
    ]

    if resolved:
        blocks.append(
            {
                "type": "context",
                "elements": [{"type": "mrkdwn", "text": resolved}],
            }
        )
    else:
        payload = json.dumps({"id": pr.get("id", ""), "title": title})
        blocks.append(
            {
                "type": "actions",
                "elements": [
                    {
                        "type": "button",
                        "text": {"type": "plain_text", "text": "✅ Approve"},
                        "style": STYLE_PRIMARY,
                        "action_id": "pr_approve",
                        "value": payload,
                    },
                    {
                        "type": "button",
                        "text": {"type": "plain_text", "text": "❌ Deny"},
                        "style": STYLE_DANGER,
                        "action_id": "pr_deny",
                        "value": payload,
                    },
                ],
            }
        )
    return blocks


async def send_pr_approval(pr: dict, client=None) -> None:
    """Send a pull request review request to every reviewer in set 1."""
    client = client or app.client
    if not PR_REVIEWERS:
        logger.warning("⚠️ No PR_REVIEWER_IDS configured; no reviewers to notify.")
    text = f"PR review requested: {pr.get('title', '')}"
    for uid in PR_REVIEWERS:
        try:
            await client.chat_postMessage(
                channel=uid,
                text=text,
                # Blue-accented card, visually distinct from the other workflows.
                attachments=[{"color": ACCENT_PR, "blocks": _pr_blocks(pr)}],
            )
            logger.info(f"📨 Sent PR approval request to {uid}")
        except Exception as e:
            logger.error(f"❌ Failed to send PR request to {uid}: {e}")


async def _resolve_pr(ack, body, client, approved: bool):
    await ack()
    actor_id = body["user"]["id"]
    actor_name = await _resolve_name(client, actor_id)
    data = json.loads(body["actions"][0]["value"])

    verb = "Approved" if approved else "Denied"
    emoji = "✅" if approved else "❌"
    resolved = f"{emoji} *{verb} by {actor_name}*"

    # The original content lives inside the attachment; keep its header/detail
    # sections and replace the action buttons with the resolved status line.
    original = _attachment_blocks(body)
    header_section = original[:2] if len(original) >= 2 else original
    new_blocks = header_section + [
        {"type": "context", "elements": [{"type": "mrkdwn", "text": resolved}]}
    ]

    await client.chat_update(
        channel=body["channel"]["id"],
        ts=body["message"]["ts"],
        text=f"PR {verb.lower()} by {actor_name}",
        # Recolor the accent bar to reflect the outcome (green / red).
        attachments=[
            {"color": ACCENT_OK if approved else ACCENT_DENY, "blocks": new_blocks}
        ],
    )
    logger.info(f"{emoji} PR {verb.upper()} by {actor_name} ({actor_id}) :: {data}")

    await hooks.emit(
        "pr.approved" if approved else "pr.denied",
        {"pr": data},
        actor_id=actor_id,
        actor_name=actor_name,
    )


@app.action("pr_approve")
async def handle_pr_approve(ack, body, client):
    await _resolve_pr(ack, body, client, approved=True)


@app.action("pr_deny")
async def handle_pr_deny(ack, body, client):
    await _resolve_pr(ack, body, client, approved=False)


# ===========================================================================
# Workflow 2: Pre-deployment approval (approver group, set 2)
# ===========================================================================

def _deploy_blocks(dep: dict, resolved: str | None = None) -> list[dict]:
    cve = dep.get("cve", "Unknown CVE")
    patch_type = dep.get("patch_type", "Cold")  # Cold / Warm / Hot
    devices = dep.get("impacted_devices", [])
    device_count = dep.get("device_count", len(devices))
    device_preview = ", ".join(devices[:6])
    if len(devices) > 6:
        device_preview += f"  _+{len(devices) - 6} more_"

    blocks: list[dict] = [
        {
            "type": "header",
            "text": {"type": "plain_text", "text": "🚀 Pre-Deploy Approval"},
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": (
                    f"🛡️ *CVE:* *{cve}*\n"
                    f"🧩 *Patch type:* *{patch_type}*\n"
                    f"🖥️ *Impacted devices:* *{device_count}*"
                    + (f"\n{device_preview}" if device_preview else "")
                ),
            },
        },
    ]

    if resolved:
        blocks.append(
            {"type": "context", "elements": [{"type": "mrkdwn", "text": resolved}]}
        )
    else:
        payload = json.dumps({"id": dep.get("id", ""), "cve": cve})
        blocks.append(
            {
                "type": "actions",
                "elements": [
                    {
                        "type": "button",
                        "text": {"type": "plain_text", "text": "✅ Deploy"},
                        "style": STYLE_PRIMARY,
                        "action_id": "deploy_approve",
                        "value": payload,
                    },
                    {
                        # Presentation-only control: the Schedule action is
                        # acknowledged but intentionally performs no work.
                        "type": "button",
                        "text": {"type": "plain_text", "text": "🗓️ Schedule"},
                        "action_id": "deploy_schedule_noop",
                        "value": payload,
                    },
                    {
                        "type": "button",
                        "text": {"type": "plain_text", "text": "❌ Deny"},
                        "style": STYLE_DANGER,
                        "action_id": "deploy_deny",
                        "value": payload,
                    },
                ],
            }
        )
    return blocks


async def send_deploy_approval(dep: dict, client=None) -> None:
    """Send a pre-deployment approval request to every approver in set 2."""
    client = client or app.client
    if not DEPLOY_APPROVERS:
        logger.warning("⚠️ No DEPLOY_APPROVER_IDS configured; no approvers to notify.")
    text = f"Pre-deploy approval requested: {dep.get('cve', '')}"
    for uid in DEPLOY_APPROVERS:
        try:
            await client.chat_postMessage(
                channel=uid,
                text=text,
                # Amber-accented card, distinct from PR (blue) and remediation.
                attachments=[{"color": ACCENT_DEPLOY, "blocks": _deploy_blocks(dep)}],
            )
            logger.info(f"📨 Sent deploy approval request to {uid}")
        except Exception as e:
            logger.error(f"❌ Failed to send deploy request to {uid}: {e}")


async def _resolve_deploy(ack, body, client, approved: bool):
    await ack()
    actor_id = body["user"]["id"]
    actor_name = await _resolve_name(client, actor_id)
    data = json.loads(body["actions"][0]["value"])

    if approved:
        resolved = f"✅ *Deployment to devices approved by {actor_name}*"
        verb = "approved"
    else:
        resolved = f"❌ *Deployment denied by {actor_name}*"
        verb = "denied"

    original = _attachment_blocks(body)
    header_section = original[:2] if len(original) >= 2 else original
    new_blocks = header_section + [
        {"type": "context", "elements": [{"type": "mrkdwn", "text": resolved}]}
    ]

    await client.chat_update(
        channel=body["channel"]["id"],
        ts=body["message"]["ts"],
        text=f"Deployment {verb} by {actor_name}",
        # Recolor the accent bar to reflect the outcome (green / red).
        attachments=[
            {"color": ACCENT_OK if approved else ACCENT_DENY, "blocks": new_blocks}
        ],
    )

    logger.info(f"🚀 Deployment {verb.upper()} by {actor_name} ({actor_id}) :: {data}")

    await hooks.emit(
        "deploy.approved" if approved else "deploy.denied",
        {"deploy": data},
        actor_id=actor_id,
        actor_name=actor_name,
    )


@app.action("deploy_approve")
async def handle_deploy_approve(ack, body, client):
    await _resolve_deploy(ack, body, client, approved=True)


@app.action("deploy_deny")
async def handle_deploy_deny(ack, body, client):
    await _resolve_deploy(ack, body, client, approved=False)


@app.action("deploy_schedule_noop")
async def handle_deploy_schedule(ack, body, client):
    # The Schedule control is presentation-only. Acknowledge the interaction so
    # Slack does not display an error, but make no state change.
    await ack()
    actor_id = body["user"]["id"]
    logger.info(f"🗓️ Schedule button clicked by {actor_id} (presentation-only; no action taken)")


# ===========================================================================
# Workflow 3: Remediation notification (customer-facing; format from option2.html)
# ===========================================================================

def _remediation_blocks(info: dict) -> list[dict]:
    """Build the Block Kit `blocks` for the customer "perimeter secured" message.

    Layout mirrors the notify-stage sample in option2.html. The message is
    wrapped in a green-accented attachment (see ``send_remediation_notice``)
    for the "secured/success" treatment; severity is additionally flagged with
    colored emoji swatches (🔴 CVSS, 🟡 CISA KEV, 🟢 protected).
    """
    cve = info.get("cve", "CVE-UNKNOWN")
    title = info.get("title", "a security vulnerability")
    severity = info.get("severity", "critical")
    cvss = info.get("cvss", "")
    kev = info.get("kev", False)
    elapsed = info.get("elapsed", "")

    # Detail bullets. Red swatch flags the CVSS score; yellow flags CISA KEV.
    detail_lines = []
    if cvss:
        kev_txt = "  ·  🟡 *CISA KEV*" if kev else ""
        detail_lines.append(f"• *CVSS:* 🔴 *{cvss} ({severity.capitalize()})*{kev_txt}")
    detail_lines.append("• *Checks:* Pre-check ✅ · Install ✅ · Post-check ✅")
    if elapsed:
        detail_lines.append(f"• *Elapsed:* {elapsed}")

    return [
        {
            "type": "header",
            "text": {"type": "plain_text", "text": "🛡️ Perimeter secured", "emoji": True},
        },
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": f"*{cve}*"},
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": (
                    f"Your firewall was affected by a *{severity}* vulnerability: "
                    f"*{title}*. AegisZero automatically patched the device."
                ),
            },
        },
        {"type": "divider"},
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": "\n".join(detail_lines)},
        },
        {
            # Context renders in the smaller, lighter style so the closing line
            # matches the weight of the CVE line rather than dominating.
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": "🟢 *Your device is now protected. No action required.*",
                }
            ],
        },
    ]


async def send_remediation_notice(info: dict, client=None) -> None:
    """Send the customer notification confirming the patch was installed and
    the vulnerability remediated."""
    client = client or app.client
    channel = info.get("channel") or CUSTOMER_CHANNEL
    if not channel:
        logger.warning("⚠️ No CUSTOMER_NOTIFY_CHANNEL configured; cannot send notice.")
        return
    try:
        await client.chat_postMessage(
            channel=channel,
            text=f"Perimeter secured — {info.get('cve', '')}",
            # Green-accented card for the success/"secured" treatment.
            attachments=[{"color": ACCENT_OK, "blocks": _remediation_blocks(info)}],
        )
        logger.info(f"📢 Sent remediation notice for {info.get('cve')} to {channel}")
    except Exception as e:
        logger.error(f"❌ Failed to send remediation notice: {e}")

    await hooks.emit("patch.remediated", {"remediation": info})


# ===========================================================================
# Flask control server: HTTP entry point for triggering the workflows
# ===========================================================================

flask_app = Flask("aegiszero-slackbot")


def _run_coro(coro):
    """Schedule a coroutine on the bot's event loop from the Flask thread and
    block until it completes.

    Flask handlers execute on worker threads, whereas all Slack API calls must
    run on the bot's asyncio loop; this bridges the two safely.
    """
    if BOT_LOOP is None:
        raise RuntimeError("Bot event loop is not running yet")
    future = asyncio.run_coroutine_threadsafe(coro, BOT_LOOP)
    return future.result(timeout=30)


@flask_app.get("/health")
def health():
    return jsonify(status="ok", reviewers=len(PR_REVIEWERS), approvers=len(DEPLOY_APPROVERS))


@flask_app.post("/trigger/pr-approval")
def trigger_pr_approval():
    pr = request.get_json(force=True, silent=True) or {}
    _run_coro(send_pr_approval(pr))
    return jsonify(ok=True, flow="pr-approval", notified=len(PR_REVIEWERS))


@flask_app.post("/trigger/deploy-approval")
def trigger_deploy_approval():
    dep = request.get_json(force=True, silent=True) or {}
    _run_coro(send_deploy_approval(dep))
    return jsonify(ok=True, flow="deploy-approval", notified=len(DEPLOY_APPROVERS))


@flask_app.post("/trigger/remediation")
def trigger_remediation():
    info = request.get_json(force=True, silent=True) or {}
    _run_coro(send_remediation_notice(info))
    return jsonify(ok=True, flow="remediation")


def _start_flask():
    port = int(os.environ.get("FLASK_PORT", "8080"))
    host = os.environ.get("FLASK_HOST", "0.0.0.0")
    logger.info(f"🌐 Flask control server on http://{host}:{port}")
    # Run threaded to handle concurrent requests. The reloader is disabled
    # because the server runs inside a background thread.
    flask_app.run(host=host, port=port, threaded=True, use_reloader=False)


# ===========================================================================
# Entry point
# ===========================================================================

async def main():
    global BOT_LOOP
    BOT_LOOP = asyncio.get_running_loop()

    # Start the Flask control server on a daemon thread so it shuts down with
    # the bot. Set ENABLE_FLASK=0 to run the bot without the HTTP interface.
    if os.environ.get("ENABLE_FLASK", "1") == "1":
        threading.Thread(target=_start_flask, daemon=True, name="flask").start()

    handler = AsyncSocketModeHandler(app, os.environ["SLACK_APP_TOKEN"])

    stop_event = asyncio.Event()

    def signal_handler():
        logger.info("🛑 Shutdown signal received, stopping bot...")
        stop_event.set()

    for sig in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_event_loop().add_signal_handler(sig, signal_handler)

    logger.info("🚀 Starting AegisZero Slackbot in Socket Mode...")
    logger.info(f"👥 PR reviewers (set 1): {PR_REVIEWERS or '[]'}")
    logger.info(f"👥 Deploy approvers (set 2): {DEPLOY_APPROVERS or '[]'}")

    try:
        logger.info("🔌 Connecting to Slack...")
        handler_task = asyncio.create_task(handler.start_async())
        logger.info("✅ Socket Mode connection established")
        stop_task = asyncio.create_task(stop_event.wait())

        # Run until either the handler exits or a shutdown signal is received.
        done, pending = await asyncio.wait(
            [handler_task, stop_task], return_when=asyncio.FIRST_COMPLETED
        )
        for task in pending:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        logger.info("📴 Bot stopping...")
    except asyncio.CancelledError:
        logger.info("📴 Bot stopped gracefully")
    except KeyboardInterrupt:
        logger.info("📴 Bot stopped by user")
    finally:
        logger.info("🧹 Cleaning up resources...")
        try:
            await handler.close_async()
        except Exception as e:
            logger.error(f"Error during cleanup: {e}")
        logger.info("✅ Bot shutdown complete")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("📴 Bot stopped by user")
    except Exception as e:
        logger.error(f"❌ Bot crashed: {e}")
        raise
