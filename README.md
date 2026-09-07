# SwiftPatch

> **Autonomous, AI-driven vulnerability remediation for PAN-OS — from nightly CVE discovery to secured customer edge devices, end to end.**

SwiftPatch closes the gap between *finding* a vulnerability and *securing every impacted device in the field*. It scans PAN-OS source nightly, generates a validated patch and an impact-aware knowledge graph, publishes an official PAN-OS patch, and then autonomously deploys it to the exact fleet of impacted firewalls through Panorama — running pre-checks, install, and post-checks (with automatic rollback) — before notifying the customer that their perimeter is secured again.

---

## Table of Contents

- [The Problem](#the-problem)
- [The Solution](#the-solution)
- [End-to-End Flow](#end-to-end-flow)
- [Architecture](#architecture)
- [Components](#components)
- [The Central Dashboard](#the-central-dashboard)
- [Knowledge Graph](#knowledge-graph)
- [Slack Notifications](#slack-notifications)
- [PAN-OS MCP & XML API](#pan-os-mcp--xml-api)
- [Demo Walkthrough](#demo-walkthrough)
- [Setup](#setup)

---

## The Problem

**AI allows attackers to weaponize 0-day exploits in minutes, while manual code analysis, patch creation, testing, and edge deployment take days or weeks.**

The asymmetry is the entire problem. Offense has been automated; defense has not.

### The Agentic SDLC Threat Landscape

| Signal | Reality |
| --- | --- |
| **Massive AI adoption** | At least **50%** of code is now AI-generated across the industry — drastically speeding up development, but introducing unverified, unreviewed patterns at scale. |
| **Functional yet insecure** | Only **10.5%** of AI coding-agent solutions are actually *secure*, despite **61%** being functionally correct. Code that works is not code that is safe. |
| **Expanded SDLC attack surface** | The shift to agent-driven development creates a much wider, automated attack surface for malicious actors. |
| **Legacy SAST inefficacy** | Rule-based scanners suffer a **69%** false-positive rate, rendering manual triage slow and ineffective. |

### The Project Logos Burden

*Project Logos* was an internal initiative within the NGFW team to remediate all vulnerabilities surfaced by scans from **Mythos**. It caused a massive churn in priorities and overwhelmed the delivery pipeline:

| Metric | Impact |
| --- | --- |
| **50+ hot fixes** | Delivered across **21 releases** in just **3 months** — overwhelming deployment pipelines. |
| **200,000+ upgrades** | Impacting **20,000+ enterprise customers**, each requiring labor-intensive manual updates. |
| **>1,800 vulnerabilities** | Confirmed, unpublished vulnerabilities discovered to date — posing immediate, ongoing risk. |

The bottleneck is not detection alone. It is the *entire chain*: triage → fix → test → publish → identify impacted fleet → deploy to edge → verify → communicate. Every manual handoff in that chain is measured in days. SwiftPatch collapses it into an autonomous pipeline measured in minutes.

---

## The Solution

SwiftPatch is an **agentic remediation pipeline** that automates the full lifecycle of a PAN-OS vulnerability:

1. **Discover** — Nightly vulnerability scans on the PAN-OS repository surface CVEs directly in source code.
2. **Remediate + Understand Impact** — For each vulnerability, SwiftPatch generates a PAN-OS code patch *and* a **knowledge graph** (built via AST parsing) that maps the blast radius of the change — the impacted areas that must be validated after the patch is applied.
3. **Publish** — The validated patch is published as an official PAN-OS device patch through a Jenkins **patch-publish pipeline**.
4. **Connect** — SwiftPatch talks to Panorama and firewalls through the **PAN-OS MCP**, which wraps the XML API to fetch details and trigger operational commands.
5. **Target & prioritize** — Through Panorama (MCP), it resolves the impacted fleet. The **affected software version** defines *where the vulnerability lives* — every firewall on that version is in scope. The **running config** (matched via the **XPath of the feature carrying the CVE**) then classifies those in-scope devices into two priority tiers:
   - **Feature active → immediately exploitable.** These devices are actively exposed and are patched first, on priority.
   - **Feature not currently active → latent risk.** The vulnerable code is still present, so the device could be exposed the moment a customer enables the feature. These are still scheduled for patching, but with more room to coordinate — e.g. customer confirmation or a maintenance window — rather than an emergency push.
6. **Deploy safely** — For each impacted device:
   - **Pre-upgrade check** — confirm nothing will break on install.
   - **Install** the patch.
   - **Post-upgrade check** — confirm the patch is applied *and* that the areas flagged by the knowledge graph show no regressions.
   - **Roll back automatically** if anything looks wrong.
7. **Notify** — A **Slack bot** notifies a fixed audience (customers + hackathon judges) with a single, human-readable message: what the CVE was, and confirmation that the device was patched and secured.

Everything is observable in real time through a **funky, cybersecurity-themed central dashboard** — red while the perimeter is exposed, turning green once the patch is deployed and the perimeter is secured.

---

## End-to-End Flow

![SwiftPatch end-to-end remediation flow](docs/flow.svg)

---

## Architecture

![SwiftPatch system architecture](docs/architecture.svg)

SwiftPatch is composed of loosely-coupled components communicating over the central dashboard's state and the MCP layer. The design is intentionally stack-agnostic — each component exposes a clear interface (scan results, patch artifact, impact graph, device inventory, deployment status) so pieces can be swapped or scaled independently.

---

## Components

### 1. Nightly Vulnerability Scanner
Runs on a schedule against the PAN-OS repository and surfaces CVEs directly in source code. Rather than relying purely on rule-based SAST (with its ~69% false-positive rate), scan output is handed to the AI remediation stage where each finding is contextualized before a patch is proposed. Every discovered CVE is pushed to the dashboard, flipping the corresponding perimeter state to **RED**.

### 2. Patch Generator
For each confirmed vulnerability, generates a PAN-OS code patch suitable for the customer device. Output is a concrete, reviewable patch artifact that feeds the publish pipeline.

### 3. Knowledge Graph Engine
Builds a **knowledge graph of PAN-OS changes via AST parsing** to identify the blast radius of each patch — the functions, features, and configuration surfaces impacted by the change. This graph directly drives the **post-upgrade checks**: after a patch is installed, SwiftPatch validates precisely the areas the graph flagged, catching regressions before they reach the customer. The graph is also rendered as a standalone HTML view, openable from the dashboard (see [Knowledge Graph](#knowledge-graph)).

### 4. Jenkins Patch-Publish Pipeline
Takes the validated patch and publishes it as an **official PAN-OS device patch**. This is the same trust boundary a real hot-fix would cross — SwiftPatch automates the publish step so a fix is deployable to devices without manual release wrangling.

### 5. PAN-OS MCP (XML API)
The control plane. The MCP wraps the PAN-OS **XML API** and exposes tools the pipeline uses to:
- Fetch details from Panorama and firewalls.
- Trigger operational (`op`) commands.
- Resolve impacted devices.
- Run pre/post-upgrade checks, install patches, and roll back.

New endpoints are added to the XML API surface as our use case requires (see [PAN-OS MCP & XML API](#pan-os-mcp--xml-api)).

### 6. Deployment Orchestrator
Drives the safe-deploy loop per device: **pre-check → install → post-check → (rollback on failure)**. It combines Panorama's device targeting with the knowledge graph's impact map so that verification is always scoped to what actually changed.

### 7. Central Dashboard
The single pane of glass for the entire flow (see [The Central Dashboard](#the-central-dashboard)).

### 8. Slack Bot
Customer-facing notification layer (see [Slack Notifications](#slack-notifications)).

---

## The Central Dashboard

A **funky, cybersecurity-themed** dashboard that visualizes the entire end-to-end flow in real time. It is the demo centerpiece.

- **Theme:** Dark, cyber/SOC aesthetic. The perimeter starts **red** (exposed) and transitions to **green** with a **"Perimeter Secured"** message once the patch is deployed and post-checks pass.
- **What it monitors, end to end:**
  - Vulnerability scan status
  - CVE detection & details
  - Patch (fix) generation
  - Patch publish (Jenkins)
  - Impacted device resolution (via Panorama/MCP)
  - Per-device patching progress
  - Pre-check and post-check results (with rollback state)
  - Notification-sent confirmation
- **Knowledge Graph button:** A button opens the [knowledge graph HTML](#knowledge-graph) in a **new tab**, letting judges inspect the impact map for any patch directly from the UI.

The dashboard is the narrative device for the demo: judges watch a live perimeter go from breached-and-red to secured-and-green as SwiftPatch works.

---

## Knowledge Graph

The knowledge graph is generated by AST-parsing PAN-OS changes to map the **impacted areas** of a patch. It answers the question that makes autonomous deployment safe: *"If we change this, what else could break?"*

- Powers the **post-upgrade regression checks** — SwiftPatch verifies exactly the impacted surfaces rather than blindly trusting a successful install.
- Rendered as a **standalone HTML** artifact.
- **Directly viewable from the dashboard** via a button that opens the graph in a new tab.

---

## Slack Notifications

A Slack bot delivers customer-facing notifications to a **fixed set of users** (including judges, for the showcase). The design goal is a **single, human-readable message** that tells the customer, from their perspective:

- **What went wrong** — the CVE and what it meant for their device.
- **That it's fixed** — confirmation the device was patched and the perimeter secured successfully.

One message, full story: from *"you were exposed"* to *"you're secured."*

---

## PAN-OS MCP & XML API

SwiftPatch communicates with Panorama and firewalls exclusively through the **PAN-OS MCP**, which acts as a typed tool layer over the PAN-OS **XML API**.

- **Fetch:** Device details, software versions, configuration via XPath.
- **Target & prioritize:** The **affected software version** defines the impacted scope (all firewalls on that version carry the vulnerable code). The **running config**, confirmed via the **XPath of the feature carrying the CVE**, then classifies devices by risk: **feature active** = immediately exploitable (patch first), **feature inactive** = latent risk that could activate anytime (patch on a coordinated schedule). Nothing is dropped — config state only sets priority.
- **Act:** Trigger `op` commands for pre-checks, patch install, post-checks, and rollback.
- **Extend:** Where the use case needs data or actions the current API doesn't expose, we develop **new XML API endpoints** that the MCP can interact with.

This keeps all device interaction behind one auditable, tool-based interface that the agentic pipeline can call safely.

---

## Demo Walkthrough

The intended live demo, following the flow judges will watch on the dashboard:

1. **Scan fires** → a CVE appears in the PAN-OS repo. Dashboard perimeter goes **RED**.
2. **Patch + graph generated** → the fix and its impact map appear; judges can open the knowledge graph in a new tab.
3. **Jenkins publishes** the official PAN-OS patch.
4. **Panorama (via MCP)** resolves the impacted fleet by affected sw version, then prioritizes via config/XPath (feature active = patch now; feature inactive = latent risk, patch on schedule).
5. **Safe deploy** runs per device: pre-check → install → post-check (KG regression check). Rollback triggers automatically if anything fails.
6. **Perimeter turns GREEN** — "Perimeter Secured."
7. **Slack notification** lands for customers + judges: CVE explained, device confirmed secured.

---

## Setup

> This is a hackathon project composed of independent services. Exact runtimes are intentionally left stack-agnostic; wire each component per your environment.

**Prerequisites**
- Access to the PAN-OS repository for scanning.
- A Jenkins instance for the patch-publish pipeline.
- Panorama + firewall(s) reachable via the PAN-OS **XML API**.
- The **PAN-OS MCP** server configured against your Panorama/FW credentials.
- A Slack workspace + bot token, with the fixed notification audience configured.

**High-level bring-up**
1. Configure and schedule the **nightly scanner** against the PAN-OS repo.
2. Stand up the **patch generator** and **knowledge graph** engine; confirm they emit a patch artifact + impact graph HTML.
3. Connect the **Jenkins patch-publish pipeline** to consume the patch artifact.
4. Point the **PAN-OS MCP** at Panorama/FW; verify fetch + `op` command tools work.
5. Run the **central dashboard** and confirm it receives status from every stage.
6. Configure the **Slack bot** audience and message template.

> ⚙️ Component-specific configuration (endpoints, credentials, schedules) should be documented in each service's directory as the codebase lands.
