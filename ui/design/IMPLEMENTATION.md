# Ops Console v2 ("Operations Console") — implementation notes

React port of [`option2-reference.html`](option2-reference.html) (markup + CSS;
the vanilla-JS behavior was read in full during implementation but omitted
from the saved file for length). This is a ground-up redesign that replaces
the earlier single-page fleet-KPI dashboard — see [Superseded](#superseded)
below for what that means for a couple of files still in git history.

## Routes

Real React Router paths, matching the reference's hash routes 1:1:

| Path | Page | Reference's hash route |
|---|---|---|
| `/` | `pages/Overview.tsx` | `#/` |
| `/cve/:id` | `pages/CveDetail.tsx` | `#/cve/:id` |
| `/threats` | `pages/ThreatQueuePage.tsx` | `#/threats` |
| `/customer/:slug` | `pages/CustomerDetail.tsx` | `#/customer/:slug` |
| `/settings` | `pages/Settings.tsx` | `#/settings` |

`components/shell/AppShell.tsx` renders `Sidebar` + `Topbar` + `<Outlet/>` once;
every page is a child route.

## Data model

Everything lives in `types/domain.ts` (the rich per-page model: CVEs with a
4-stage pipeline, customers, firewalls, notifications, search) plus the couple
of primitives still in `types/console.ts` (`Severity`, `ToastPayload`).

`services/mockData.ts` is the canonical dataset, ported field-for-field from
the reference so every number matches exactly — see
[Verification](#verification). `services/consoleApi.ts` is the **only** seam
components read through; nothing imports `mockData.ts` directly.

The four fixture CVEs, customers, firewalls, severity mix, incident trend and
version heatmap are all deterministic demo data with no backend source — that
part of the design is unchanged. See [Live integration](#live-integration-v2)
below for the one thing that now has a real backend behind it.

## Component tree

```
App                                ErrorBoundary → ToastProvider → DrillModalProvider → Router
└── AppShell                       Sidebar + Topbar (search + bell) + <Outlet/>
    ├── Overview                   PerimeterHero, CveFlashcards, FleetRemediationRows,
    │                              SeverityDonut, IncidentTrendLine, VersionExposureHeatmap
    ├── CveDetail                  CveHeader + 4 tabs: Discover/Remediate/Deploy/Notify
    ├── ThreatQueuePage            Fleet Inventory stats + Customer Inventory (filter + CSV export)
    ├── CustomerDetail             header + firewall table + FirewallDetail drill-down
    └── Settings                   Automation Policies (toggles/select) + Integrations
DrillModal + Toaster                rendered once, outside the router
```

## The generic drill-down modal

One shared modal (`features/modal/DrillModalContext.tsx` + `DrillModal.tsx`),
matching the reference's single `#modal-backdrop` DOM node reused by every
drill-down. `features/modal/drillBuilders.tsx` has one builder per drill kind,
each returning a ready-to-`open()` config:

- `buildFleetDrillConfig` — KPI tile (exposed/patched) → customer breakdown
- `buildVersionDrillConfig` — heatmap cell → proportional customer split
  (seeded, so the same cell always shows the same split)
- `buildSeverityDrillConfig` — donut segment/legend → 90-day CVE history list
- `buildFirewallDetailConfig` — "Details" button → per-CVE mini pipeline strip

## Deterministic generation

Two things are generated rather than hand-authored, both seeded off a stable
string (never `Math.random()` directly) so revisiting the same customer/cell
never reshuffles:

- `lib/firewalls.ts` — a customer's firewall list, seeded off their name
- `drillBuilders.buildVersionDrillConfig` — the version-exposure customer split

One exception, matching the reference exactly: `lib/deployRows.ts`'s two
"installing" progress percentages use `Math.random()` directly. Ported as-is,
but **memoized per CVE** (`useMemo` keyed on `cve.id` in `DeployTab`) so it
doesn't reshuffle on unrelated re-renders — the reference regenerates on every
tab-open, which is fine in vanilla JS but would visibly jitter in React.

## Live integration (v2)

The Flask backend (`backend/server`) tracks exactly **one** run of **one** CVE
at a time across 7 phases (scan → patch_gen ∥ knowledge_graph → publish →
resolve → deploy → notify). The new design tracks **four** CVEs simultaneously,
each with its own **4-stage** view (discover/remediate/deploy/notify), plus
customer and firewall data the backend has no concept of. Reconciling that
mismatch is the whole of this integration:

- **`LIVE_CVE_ID = 'CVE-2026-31337'`** (`services/consoleApi.ts`) — the exact
  literal `backend/vuln-scanner/runner.py` always reports. There's no way to
  point the pipeline at a different id.
- **`hooks/useEffectiveCves.ts`** merges the live CVE into the four fixtures
  **additively** — same pattern as the prior integration pass. The four mock
  CVEs are never replaced or reshaped by going live; a live run just becomes a
  5th card. `AppShell`'s sidebar badge and `Overview`'s KPI hero both read
  through this hook, so the live CVE can't appear in one place and be missing
  from another.
- **`services/liveAdapters.ts`** does the 7→4 phase collapse:
  `discover←scan`, `remediate←patch_gen+knowledge_graph+publish`,
  `deploy←resolve+deploy`, `notify←notify`. `toLiveCveDetail` produces a normal
  `CveDetail` (so it drops into `CveFlashcards`/`FleetRemediationRows`/
  `CveHeader` completely unmodified); `toLiveCveExtras` carries everything a
  fixture CVE can't have — the real device list, the real event log, gate
  state, `commitId`/`commitUrl`/`buildNumber`/`impactedSurfaces`/`notified`.
- **`lib/format.ts`'s `deriveKpisFromCves`** replaces the old static
  `getKpis()` call on `Overview`. Verified to reproduce the reference's exact
  numbers from the 4 fixtures alone (see Verification), so adding the live CVE
  on top is a pure extension, not a behavior change when there's no live CVE.
- **Tabs branch on an optional `live?: LiveCveExtras | null` prop.** When
  absent (every fixture CVE, always), each tab renders exactly as before —
  verified as a explicit regression check, not just typechecking. When
  present, each tab replaces whatever it can't back with real data with an
  honest notice rather than fabricating content:
  - **Discover** — real severity/CVSS/xpath shown; the code-snippet and AI
    Analysis panels are replaced with a plain notice (the scanner doesn't
    produce file/line or analysis text).
  - **Remediate** — real `commit_id`/`commit_url`/`patch_type` replace the
    fake diff; real `impacted_surfaces` chips replace the fabricated KG
    coverage %; the Jenkins card already worked unmodified (`buildId`/
    `jenkins` come from the real `publish` phase for both live and mock).
  - **Deploy** — the synthetic 12-row table is replaced by the *real* resolved
    device list (serial + active/latent priority only — the backend reports
    an aggregate `patched` count, not per-device status, so there's no
    per-row pre/install/post-check to show); the canned MCP log is replaced
    by the real SSE event log.
  - **Notify** — the fake delivery table is replaced by the real `notified`
    boolean (`true` = a real Slack message was posted; `false` = logged only,
    `ENABLE_SLACK=0`).
- **`components/pipeline/LivePipelineCard.tsx`** — the honest, technical view:
  all 7 raw backend phases with Run/Reset controls, rendered separately from
  any CVE's 4-stage abstraction. Shown on `Overview` only when
  `VITE_LIVE_PIPELINE=1`.

### A real backend-side bug this integration found (and fixed client-side)

`GET /api/state`, fetched cold after a run has passed its PR-approval gate,
returns `patch_gen: {status: "running", progress: 1}` **forever** — confirmed
empirically against the running server. The server's own fold sets that
phase's status back to `running` when the gate resolves, and nothing
downstream ever restores `completed`. This isn't a rare edge case: it's what
*every* fresh page load or refresh sees after that gate resolves, since a
snapshot is the first frame any new connection receives.

The prior integration pass's client-side fix only covered a tab that was
*already connected* before the gate resolved (gate events don't overwrite
phase status in `applyFrame`) — it didn't touch snapshots. Fixed properly this
time: `liveApi.ts`'s `reconcileSnapshotPhases` corrects a snapshot on arrival —
phases run strictly in order, so if any later phase has started, an earlier
one stuck on `running`/`waiting` must actually be done. Verified against the
real backend's actual stuck response (see Verification).

### Files

New: `types/live.ts`, `services/liveApi.ts`, `services/liveAdapters.ts`,
`hooks/useLiveRun.ts`, `hooks/useEffectiveCves.ts`,
`components/pipeline/LivePipelineCard.tsx`.
Modified: `services/consoleApi.ts` (flags), `lib/format.ts`
(`deriveKpisFromCves`), `pages/Overview.tsx`, `pages/CveDetail.tsx`,
`components/shell/AppShell.tsx`, all four `components/cve/tabs/*.tsx`.

## Also superseded, from the redesign itself

Separately from the live integration: this redesign's page structure replaced
the earlier single-page KPI-tile dashboard, which also had an
Isolate/Dismiss threat-queue action. That table was dropped for a real reason
independent of live wiring — it's dead code in the design reference itself
(defined in JS, but no matching DOM element ever renders it; the Threat Queue
nav item opens Fleet + Customer Inventory instead), and matches the standing
decision that panos-mcp has no quarantine tool. Removed:
`components/kpi/KpiTiles.tsx`, `components/charts/FleetRemediationChart.tsx`,
`components/charts/SeverityMixChart.tsx`, `components/charts/IncidentTrendChart.tsx`
(→ replaced by `SeverityDonut.tsx` / `IncidentTrendLine.tsx`), `components/queue/*`,
`hooks/useThreatQueue.ts`, `pages/OpsConsole.tsx`. None of this was ever
committed to git, so "recoverable from git history" (claimed in an earlier
pass of this file) was inaccurate — it isn't tracked anywhere outside this
conversation's history.

## Verification

- `npx tsc -b --noEmit` — clean.
- `npm run build` — clean (one benign chunk-size-over-500kB warning; the app
  is single-page and un-code-split by design).
- Data-layer assertions (`consoleApi` methods called directly): KPI tiles
  match the reference's hero numbers exactly (4 CVEs / 2 critical / 2 high /
  6,855 exposed / 27,424 patched / 34,279 impacted / 80.0% compliance),
  severity mix and 90-day history counts line up (56 = 4+11+23+18, exactly 2
  active in each of the critical/high bands), the version-exposure heatmap
  sums correctly, and per-customer firewall generation is deterministic
  (identical output across repeated calls) and covers every customer.
- Server-rendered every route plus every loaded-data component (all 4 CVEs ×
  all 4 tabs, every customer's generated firewall list) — no thrown errors, no
  leaked `undefined`/`NaN`/`[object Object]`, and the AI analysis/reasoning
  text renders verbatim (two apparent failures on first pass turned out to be
  React's SSR HTML-entity-escaping of apostrophes in the mock copy, not a
  real defect — confirmed by re-comparing with entities normalized).
- Dev server: every new page's source file confirmed served at 200 through
  Vite.

**Live integration**, verified against the real, running Flask backend (not
mocked): drove a full pipeline run end to end over the actual SSE stream
(reset → start → both approval gates resolved via real `POST /api/gate/*`
calls → `pipeline.completed`), then asserted the adapter output — live CVE id
matches the backend's hardcoded scanner literal, all 4 UI stages read `done`,
device/impacted counts are internally consistent, `buildId`/`commitId`/
`impactedSurfaces`/`notified` all carry real values, and the KPI merge grows
`activeCves` to 5 while leaving the 4-fixture-only numbers byte-identical to
the reference. Separately re-verified the *cold snapshot* path (fetching
`/api/state` fresh, the realistic "just opened the page" case) against the
real backend's actual stuck `patch_gen` response, confirming the
`reconcileSnapshotPhases` fix corrects it. Rendered every live-aware tab
component with this real captured data and confirmed each shows honest,
real values with no leaked `undefined`/`NaN`. Also confirmed byte-for-byte
that every tab's `live=undefined` path (all 4 fixture CVEs) is unchanged from
before the integration.

**Not yet done:** a real browser click-through (search keyboard nav, the
notification bell, drill-down modals, filter popovers, clicking the live
CVE's flashcard through to its detail page) — everything above is SSR/
data-layer verification against the real backend, not an in-browser check.

## Known intentional deviations from the reference

- **Real routes, not hash routing.** `/cve/:id` instead of `#/cve/:id` —
  functionally identical, more idiomatic in React Router.
- **The old vanilla-JS "Threat Queue table"** (`renderQueueInto`/
  `queueClickHandler`, with an Isolate/Dismiss simulation) was not ported —
  it's dead code in the reference itself (defined in JS, but no matching DOM
  element renders it; the Threat Queue nav item opens Fleet + Customer
  Inventory instead). This also matches the standing decision that panos-mcp
  has no quarantine tool, so an "Isolate Host" action shouldn't exist.
