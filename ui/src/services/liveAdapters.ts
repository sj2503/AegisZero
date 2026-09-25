/**
 * Flask pipeline state → the new domain model.
 *
 * Pure functions, no I/O. Two outputs from the same `LiveState`:
 *
 *   toLiveCveDetail  — the live run reshaped as a `CveDetail`, so it can sit
 *                       in the same flashcard/fleet-row/header components as
 *                       the four fixture CVEs, unmodified.
 *   toLiveCveExtras  — everything a live CVE's tab pages can show that a
 *                       fixture CVE can't: the real device list, the real
 *                       event log, gate state, connection status. Tabs branch
 *                       on this being present; when absent they render
 *                       exactly as before.
 *
 * The 7 backend phases collapse onto the UI's 4 stages:
 *   discover  ← scan
 *   remediate ← patch_gen + knowledge_graph + publish (the orchestrator runs
 *               the first two in parallel, then publishes)
 *   deploy    ← resolve + deploy
 *   notify    ← notify
 */
import type { ConnectionStatus, GateState, LiveState } from './liveApi'
import type {
  JenkinsStage,
  KnowledgeGraphData,
  PatchGenData,
  PhaseId,
  PublishData,
  ResolveData,
  ScanSummary,
  WirePhase,
  WirePipelineState,
} from '@/types/live'
import type { CveDetail, CveStage, StageStatus } from '@/types/domain'
import type { Severity } from '@/types/console'

const SEVERITIES: Severity[] = ['critical', 'high', 'medium', 'low']

function toSeverity(raw: unknown): Severity {
  const s = String(raw ?? '').toLowerCase()
  return (SEVERITIES as string[]).includes(s) ? (s as Severity) : 'medium'
}

function phaseOf(run: WirePipelineState | null, id: PhaseId): WirePhase | null {
  return run?.phases.find((p) => p.phase === id) ?? null
}

/** A live run has no per-stage timestamp, so the label under the node is honest and terse. */
function tsFor(status: StageStatus, progress?: number): string {
  if (status === 'done') return 'done'
  if (status === 'fail') return 'failed'
  if (status === 'active') return progress !== undefined ? `${Math.round(progress)}%` : '…'
  return '—'
}

function singleStatus(p: WirePhase | null): StageStatus {
  if (!p) return 'pending'
  if (p.status === 'failed') return 'fail'
  if (p.status === 'completed') return 'done'
  if (p.status === 'running' || p.status === 'waiting') return 'active'
  return 'pending'
}

function groupStatus(phases: (WirePhase | null)[]): StageStatus {
  const present = phases.filter((p): p is WirePhase => p !== null)
  if (present.some((p) => p.status === 'failed')) return 'fail'
  if (present.length > 0 && present.every((p) => p.status === 'completed')) return 'done'
  if (present.some((p) => p.status === 'running' || p.status === 'waiting')) return 'active'
  return 'pending'
}

function groupProgress(phases: (WirePhase | null)[]): number | undefined {
  const values = phases.filter((p): p is WirePhase => p !== null && p.progress !== null).map((p) => (p!.progress as number) * 100)
  if (values.length === 0) return undefined
  return Math.round(values.reduce((s, v) => s + v, 0) / values.length)
}

function mapSingle(p: WirePhase | null): CveStage {
  const status = singleStatus(p)
  const progress = p?.progress !== null && p?.progress !== undefined ? p.progress * 100 : undefined
  return { status, ts: tsFor(status, progress), detail: p?.detail ?? '', progress }
}

function mapRemediate(patchGen: WirePhase | null, kg: WirePhase | null, publish: WirePhase | null): CveStage {
  const status = groupStatus([patchGen, kg, publish])
  const progress = groupProgress([patchGen, kg, publish])
  const active = [patchGen, kg, publish].find((p) => p?.status === 'running' || p?.status === 'waiting')
  const detail = active?.detail ?? publish?.detail ?? kg?.detail ?? patchGen?.detail ?? ''
  const publishData = publish?.data as Partial<PublishData> | undefined
  return {
    status,
    ts: tsFor(status, progress),
    detail,
    progress,
    buildId: publishData?.build_number ? `#${publishData.build_number}` : undefined,
    jenkins: publish?.status === 'completed' ? 'done' : publish?.status === 'running' ? 'building' : 'queued',
  }
}

function mapDeploy(resolve: WirePhase | null, deploy: WirePhase | null): CveStage {
  const status = groupStatus([resolve, deploy])
  const progress = groupProgress([resolve, deploy])
  const detail = deploy?.detail || resolve?.detail || ''
  return { status, ts: tsFor(status, progress), detail, progress }
}

const LIVE_NOTICE =
  'Not available from a live run — the current vuln-scanner and patch-generator runners are simulated and do not produce this content yet.'

export function toLiveCveDetail(live: LiveState): CveDetail | null {
  const run = live.run
  if (!run) return null

  const scan = phaseOf(run, 'scan')
  const summary = { ...(run.summary ?? {}), ...(scan?.data ?? {}) } as Partial<ScanSummary>
  if (!summary.cve) return null // scan hasn't reported a finding yet — nothing to show as a card

  const patchGen = phaseOf(run, 'patch_gen')
  const kg = phaseOf(run, 'knowledge_graph')
  const publish = phaseOf(run, 'publish')
  const resolve = phaseOf(run, 'resolve')
  const deploy = phaseOf(run, 'deploy')
  const notify = phaseOf(run, 'notify')

  const resolveData = resolve?.data as Partial<ResolveData> | undefined
  const deployData = deploy?.data as Partial<{ patched: number }> | undefined
  const impacted = resolveData?.device_count ?? 0
  const secured = deployData?.patched ?? 0
  const deploying = deploy?.status === 'running' ? Math.max(impacted - secured, 0) : 0
  const queued = Math.max(impacted - secured - deploying, 0)
  const immediate = resolveData?.active_count ?? 0

  const sev = toSeverity(summary.severity)
  const cvss = Number(summary.cvss ?? 0)

  return {
    id: summary.cve,
    sev,
    cvss,
    kev: Boolean(summary.kev),
    risk: Math.round(Math.min(100, Math.max(0, cvss * 10))),
    title: summary.title ?? 'Untitled finding',
    file: '',
    line: 0,
    detectedAt: run.started_at ? new Date(run.started_at).toISOString().replace('T', ' ').slice(0, 16) + ' UTC' : '—',
    elapsed: elapsedLabel(run.started_at, run.updated_at),
    impacted,
    patched: secured,
    rollback: 0, // the orchestrator has no rollback path yet — see deployment-orchestrator/runner.py
    secured,
    deploying,
    queued,
    versions: summary.affected_version ? [summary.affected_version] : [],
    immediate,
    scheduled: Math.max(impacted - immediate, 0),
    xpath: summary.feature_xpath ?? '',
    stages: {
      discover: mapSingle(scan),
      remediate: mapRemediate(patchGen, kg, publish),
      deploy: mapDeploy(resolve, deploy),
      notify: mapSingle(notify),
    },
    aiAnalysis: LIVE_NOTICE,
    aiReasoning: LIVE_NOTICE,
  }
}

function elapsedLabel(startedAt: string | null, updatedAt: string | null): string {
  if (!startedAt) return '—'
  const start = Date.parse(startedAt)
  const end = updatedAt ? Date.parse(updatedAt) : Date.now()
  if (Number.isNaN(start) || Number.isNaN(end)) return '—'
  const minutes = Math.max(0, Math.round((end - start) / 60_000))
  if (minutes < 60) return `${minutes}m`
  return `${Math.floor(minutes / 60)}h ${minutes % 60}m`
}

/** Everything a live CVE's tab pages can show that a fixture CVE cannot. */
export interface LiveCveExtras {
  connection: ConnectionStatus
  log: { ts: string; phase: PhaseId | null; detail: string }[]
  devices: { serial: string; priority: string }[]
  gatePr?: GateState
  gateDeploy?: GateState
  notified: boolean | null
  commitId?: string
  commitUrl?: string
  patchType?: string
  buildNumber?: number | string
  patchVersion?: string
  jenkinsStages?: JenkinsStage[]
  graphUrl?: string
  impactedSurfaces?: string[]
}

export function toLiveCveExtras(live: LiveState): LiveCveExtras | null {
  const run = live.run
  if (!run) return null

  const patchGen = phaseOf(run, 'patch_gen')?.data as Partial<PatchGenData> | undefined
  const kg = phaseOf(run, 'knowledge_graph')?.data as Partial<KnowledgeGraphData> | undefined
  const publish = phaseOf(run, 'publish')?.data as Partial<PublishData> | undefined
  const resolve = phaseOf(run, 'resolve')?.data as Partial<ResolveData> | undefined
  const notify = phaseOf(run, 'notify')

  let notified: boolean | null = null
  if (notify) {
    const flag = notify.data?.notified
    notified = typeof flag === 'boolean' ? flag : notify.status === 'completed' ? false : null
  }

  return {
    connection: live.connection,
    log: live.log,
    devices: resolve?.devices ?? [],
    gatePr: live.gates.patch_gen,
    gateDeploy: live.gates.deploy,
    notified,
    commitId: patchGen?.commit_id,
    commitUrl: patchGen?.commit_url,
    patchType: patchGen?.patch_type,
    buildNumber: publish?.build_number,
    patchVersion: publish?.patch_version,
    jenkinsStages: publish?.stages,
    graphUrl: kg?.graph_url,
    impactedSurfaces: kg?.impacted_surfaces,
  }
}
