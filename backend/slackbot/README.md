# slackbot

AegisZero Slackbot — approvals + customer notifications, running in **Socket Mode**
(no public URL needed) with a small **Flask** control server for external triggers.

Built on `slack_bolt` (async), mirroring the structure of the reference
`JIRA_Slackbot` bot (AsyncApp + AsyncSocketModeHandler, `@app.action` handlers
that `ack()` then `chat_update()` to swap buttons into a resolved state).

## Flows

1. **PR approval** (reviewer *set 1* → `PR_REVIEWER_IDS`)
   Shows the vulnerability, a commit-id link to view the change, and green
   **Approve** / red **Deny** buttons. On click the buttons are replaced with
   *"Approved/Denied by X"* (X = the reviewer's name).

2. **Pre-deploy approval** (approver *set 2* → `DEPLOY_APPROVER_IDS`)
   Shows the CVE, impacted devices, and patch type (Cold / Warm / Hot), with
   **Deploy** / **Schedule** / **Deny** buttons. *Schedule is inert* (for show
   only). Approving shows *"Deployment to devices approved by X"*.

3. **Remediation notification** (customer-facing → `CUSTOMER_NOTIFY_CHANNEL`)
   The "Perimeter secured" message, based on the notify sample in
   `option2.html` — confirms the patch was installed and the vulnerability
   remediated.

## Pluggable events (`hooks.py`)

The bot handles only the Slack interaction. Everything that should happen
*after* a decision (kick off a build/deploy, write to a DB, call another
service) is dispatched through `hooks.emit(...)`. Register downstream logic
without touching the bot:

```python
from hooks import hooks

@hooks.on("deploy.approved")
async def rollout(event):
    ...  # trigger the deployment-orchestrator, etc.
```

Emitted event types: `pr.approved`, `pr.denied`, `deploy.approved`,
`deploy.denied`, `deploy.scheduled` (reserved), `patch.remediated`.
A default hook logs every event to the terminal.

## HTTP triggers (Flask)

The Flask server runs alongside the bot ("click here to trigger further
events"). Endpoints:

- `GET  /health`
- `POST /trigger/pr-approval`     — body = PR payload
- `POST /trigger/deploy-approval` — body = deploy payload
- `POST /trigger/remediation`     — body = remediation payload

## Setup

```bash
cd backend/slackbot
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # then fill in tokens + user sets
```

## Run

```bash
python slack_bot.py            # bot + Flask control server
```

## Test the flows

`test_flows.py` runs the live bot and fires sample data at your configured user
sets, with demo hooks that print the outcome to the terminal when you click:

```bash
python test_flows.py pr            # sample PR approval
python test_flows.py deploy        # sample pre-deploy approval
python test_flows.py remediation   # sample customer notice
python test_flows.py all           # all three
```

Then click **Approve/Deny/Deploy** in Slack — you'll see e.g.
`🟢 [TEST] PR APPROVED by <you>` printed here.
