# UI

Frontend for AegisZero — the **Operations Console**: a funky, cybersecurity-themed dashboard
tracking every active CVE through a 4-stage pipeline (Discover → Remediate → Deploy → Notify)
across the customer fleet, plus per-customer firewall inventory, global search, and a
notification center.

## Stack

| Concern | Choice | Why |
| --- | --- | --- |
| Build | **Vite 7** | Instant HMR, one command to host locally. |
| UI | **React 19 + TypeScript** (strict) | — |
| Styling | **Tailwind v4** + tokens in `theme.css` | Reference design is Tailwind; tokens keep the palette in one place. |
| Charting | **Chart.js 4 + react-chartjs-2** | What the reference used; rich tooltips out of the box. |
| Icons | **lucide-react** | Same icon set as the reference, tree-shaken. |
| Fonts | **@fontsource** (self-hosted) | Demo must not depend on Google Fonts being reachable. |
| Routing | **react-router-dom 7** | Real routes (`/cve/:id`, `/customer/:slug`, …) — see below. |

Built-time packages replace the reference's CDN `<script>` tags: no CSP issues, no FOUC, works
offline.

See [`design/IMPLEMENTATION.md`](design/IMPLEMENTATION.md) for the component tree, the
drill-down modal system, and the known intentional deviations from the design reference.

## Run it

```bash
cd ui
npm install
npm run dev          # http://localhost:5173
```

```bash
npm run build        # typecheck + production bundle into dist/
npm run preview      # serve the built bundle
npm run typecheck    # types only
```

## Data

**Four CVEs, customers, firewalls, severity mix, incident trend and the version heatmap are all
deterministic mock data** — no backend has that shape of information.
`src/services/mockData.ts` is the canonical dataset (ported field-for-field from the design
reference, so every number — 4 active CVEs, 6,855 exposed devices, 27,424 auto-patched, 80.0%
compliance — matches exactly). `src/services/consoleApi.ts` is the **only** module that reads
it; every page goes through that service layer, never through `mockData.ts` directly.

**One CVE is genuinely live.** Set `VITE_USE_MOCK=0` and `VITE_LIVE_PIPELINE=1` (see
`.env.example`) to open an SSE connection to `backend/server` and merge its one tracked run
in as a 5th CVE, additively — the four fixtures are never replaced or reshaped. See
[Live integration](#live-integration) below.

Two things are generated rather than hand-authored — a customer's firewall list
(`src/lib/firewalls.ts`) and a version-exposure cell's customer split — both **seeded**
deterministically off a stable string, so revisiting the same customer or heatmap cell never
reshuffles the numbers.

## Live integration

The backend (`backend/server`) tracks exactly one pipeline run of one CVE across 7 phases
(scan → patch_gen ∥ knowledge_graph → publish → resolve → deploy → notify) — it has no concept
of the other three demo CVEs, customers, or history. `services/liveAdapters.ts` collapses those
7 phases onto the UI's 4-stage model (discover/remediate/deploy/notify) and reshapes the run into
the same `CveDetail` type every fixture CVE uses, so it drops into the existing flashcard, fleet
row, and header components unmodified.

Each CVE detail tab takes an optional `live` prop: absent for all 4 fixtures (unchanged
behavior, verified by regression test), present only for the one live CVE
(`CVE-2026-31337` — the literal `backend/vuln-scanner/runner.py` always reports). Where a tab's
mock content has no live counterpart (source code snippets, AI analysis text, per-device
pre/install/post-check status, the exact Slack message sent), it shows an honest notice instead
of fabricating one. Where real data exists — commit id, build number, resolved devices, the KG's
impacted surfaces, whether Slack actually sent — it's used.

`components/pipeline/LivePipelineCard.tsx` shows the real 7 raw backend phases with Run/Reset
controls, separately from any CVE's 4-stage view — the honest, technical picture of what the
backend is actually doing.

**A real backend bug found along the way:** a cold `GET /api/state`, fetched after a run's PR
gate has resolved, returns `patch_gen` stuck at `status: "running"` forever — confirmed against
the running server. This is the common case (any fresh page load after that point), not an edge
case. Fixed client-side in `liveApi.ts`'s `reconcileSnapshotPhases`: phases run strictly in
order, so a phase stuck mid-status while a later phase has already started must actually be done.
See [design/IMPLEMENTATION.md § Live integration](design/IMPLEMENTATION.md#live-integration-v2)
for the full writeup.

## Routes

| Path | Page |
| --- | --- |
| `/` | Overview — perimeter hero, CVE flashcards, fleet remediation, severity mix, incident trend, version exposure heatmap |
| `/cve/:id` | CVE detail — header + Discover/Remediate/Deploy/Notify tabs |
| `/threats` | Fleet Inventory + Customer Inventory (filter, CSV export) |
| `/customer/:slug` | Customer detail — header + firewall table + per-firewall drill-down |
| `/settings` | Automation policies + integration health |

## Layout

```
design/
├── option2-reference.html   The design contract this UI implements
└── IMPLEMENTATION.md        Component tree, drill-down system, deviations — read this first
src/
├── components/
│   ├── shell/       AppShell, Sidebar, Topbar
│   ├── overview/    PerimeterHero, CveFlashcards, Stepper, FleetRemediationRows, VersionExposureHeatmap
│   ├── charts/      chartTheme (Chart.js registration), SeverityDonut, IncidentTrendLine
│   ├── cve/         CveHeader + tabs/ (Discover, Remediate, Deploy, Notify — each live-aware)
│   ├── customers/   CustomerRow, FilterPopover
│   ├── search/      GlobalSearch, Highlight
│   ├── notifications/ NotificationBell
│   ├── settings/    Toggle
│   └── pipeline/    LivePipelineCard — the raw 7-phase backend view
├── features/
│   ├── toast/       ToastContext (state) + Toaster (render)
│   └── modal/       DrillModalContext + DrillModal (one shared modal) + drillBuilders
├── hooks/           useAsync, useOnClickOutside, useLiveRun, useEffectiveCves
├── lib/             format, icons, search, stages, firewalls, deployRows, csv — pure helpers
├── pages/           Overview, CveDetail, ThreatQueuePage, CustomerDetail, Settings, NotFound
├── services/        consoleApi (the ONLY seam) + mockData + liveApi + liveAdapters
├── styles/          theme.css — every design token
└── types/           domain.ts (the rich model), console.ts (Severity, ToastPayload), live.ts (Flask wire types)
```

## Status

Complete visual/interaction port of the design reference, plus a working live integration for
one CVE. Verified: strict typecheck, production build, data-layer assertions against the
reference's exact numbers, server-rendered checks of every route and every loaded-data component
(all 4 CVEs × all 4 tabs, every customer's generated firewall list) with no thrown errors or
leaked `undefined`/`NaN`, **and** a full pipeline run driven end to end against the real, running
Flask backend over actual SSE — reset → start → both approval gates resolved via real API calls →
completion — with the adapter output and every live-aware tab asserted against genuine backend
data, plus the cold-snapshot path re-verified against the real backend's actual (buggy) response.

Not yet done: a real in-browser click-through (search keyboard nav, notification bell, drill-down
modals, clicking the live CVE through to its detail page) — verification so far is SSR/data-layer
against the real backend, not interactive. No automated test suite.
