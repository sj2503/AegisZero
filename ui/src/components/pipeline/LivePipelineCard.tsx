/**
 * The raw 7-phase Flask pipeline run — shown separately from the CVE-level
 * 4-stage Stepper. This is the honest, technical view of what the backend is
 * actually doing (scan → patch_gen ∥ knowledge_graph → publish → resolve →
 * deploy → notify); the CVE flashcard/detail pages show the same run
 * collapsed onto the 4-stage abstraction the other 3 (fixture) CVEs use.
 */
import { AlertTriangle, Check, CircleDashed, Loader2, PauseCircle, Play, RotateCcw } from 'lucide-react'
import { PHASE_ORDER } from '@/types/live'
import type { JenkinsStage, PhaseId, PhaseStatus, WirePhase } from '@/types/live'
import type { GateState, LiveState } from '@/services/liveApi'

const FALLBACK_LABELS: Record<PhaseId, string> = {
  scan: 'Vulnerability Scan',
  patch_gen: 'Fix Generation',
  knowledge_graph: 'Knowledge Graph',
  publish: 'Jenkins Publish',
  resolve: 'Fleet Resolution',
  deploy: 'Device Deployment',
  notify: 'Customer Notification',
}

const STATUS_STYLE: Record<PhaseStatus, { cls: string; label: string }> = {
  pending: { cls: 'pill-neutral', label: 'pending' },
  running: { cls: 'pill-info', label: 'running' },
  waiting: { cls: 'pill-med', label: 'waiting' },
  completed: { cls: 'pill-ok', label: 'done' },
  failed: { cls: 'pill-crit', label: 'failed' },
}

function StatusIcon({ status }: { status: PhaseStatus }) {
  if (status === 'running') return <Loader2 className="w-3.5 h-3.5 spin" />
  if (status === 'completed') return <Check className="w-3.5 h-3.5" />
  if (status === 'failed') return <AlertTriangle className="w-3.5 h-3.5" />
  if (status === 'waiting') return <PauseCircle className="w-3.5 h-3.5" />
  return <CircleDashed className="w-3.5 h-3.5" />
}

/** Maps a raw Jenkins stage status onto the existing pill styles + an icon. */
function jenkinsStageStyle(status: string) {
  const s = status.toUpperCase()
  if (s === 'IN_PROGRESS') return { cls: 'pill-info', label: 'running', icon: <Loader2 className="w-3 h-3 spin" /> }
  if (s === 'SUCCESS') return { cls: 'pill-ok', label: 'done', icon: <Check className="w-3 h-3" /> }
  if (s === 'FAILED' || s === 'ABORTED' || s === 'UNSTABLE') return { cls: 'pill-crit', label: s.toLowerCase(), icon: <AlertTriangle className="w-3 h-3" /> }
  if (s === 'PAUSED_PENDING_INPUT') return { cls: 'pill-med', label: 'paused', icon: <PauseCircle className="w-3 h-3" /> }
  return { cls: 'pill-neutral', label: 'pending', icon: <CircleDashed className="w-3 h-3" /> }
}

/** Nested list of Jenkins pipeline stages, shown under the publish phase row. */
function JenkinsStages({ stages }: { stages: JenkinsStage[] }) {
  if (!stages.length) return null
  return (
    <div className="px-5 pb-3 pl-[44px] flex flex-col gap-1.5">
      {stages.map((stage) => {
        const style = jenkinsStageStyle(stage.status)
        return (
          <div key={stage.id || stage.name} className="flex items-center justify-between gap-3">
            <div className="font-mono text-[11px] text-[var(--text-lo)] truncate">{stage.name}</div>
            <span className={`pill ${style.cls}`}>
              {style.icon}
              {style.label}
            </span>
          </div>
        )
      })}
    </div>
  )
}

function PhaseRow({ phase, index, gate }: { phase: WirePhase; index: number; gate?: GateState }) {
  const style = STATUS_STYLE[phase.status] ?? STATUS_STYLE.pending
  const indeterminate = phase.status === 'running' && phase.progress === null

  return (
    <div className="grid items-center gap-4 px-5 py-3 border-t border-[var(--border)]" style={{ gridTemplateColumns: '28px 1fr 180px 96px' }}>
      <div className="font-mono text-[11px] text-[var(--text-mute)]">{String(index + 1).padStart(2, '0')}</div>
      <div className="min-w-0">
        <div className="text-[13px] font-semibold truncate">{phase.label || FALLBACK_LABELS[phase.phase]}</div>
        {(phase.detail || gate?.waiting) && (
          <div className="font-mono text-[11px] text-[var(--text-lo)] truncate">
            {gate?.waiting ? `awaiting ${gate.gateId} approval` : phase.detail}
          </div>
        )}
      </div>
      <div>
        <div className="bar" style={{ color: 'var(--primary)' }}>
          <i className={indeterminate ? 'shimmer-bar' : undefined} style={{ width: indeterminate ? '100%' : `${(phase.progress ?? 0) * 100}%` }} />
        </div>
      </div>
      <div className="flex justify-end">
        <span className={`pill ${style.cls}`}>
          <StatusIcon status={phase.status} />
          {style.label}
        </span>
      </div>
    </div>
  )
}

export function LivePipelineCard({
  live,
  onStart,
  onReset,
  busy,
}: {
  live: LiveState
  onStart: () => void
  onReset: () => void
  busy: boolean
}) {
  const phases: WirePhase[] =
    live.run?.phases ??
    PHASE_ORDER.map((phase) => ({ phase, label: '', status: 'pending' as PhaseStatus, progress: null, detail: '', data: {} }))

  const running = live.run?.status === 'running'
  const connLabel =
    live.connection === 'open' ? 'streaming' : live.connection === 'connecting' ? 'connecting' : live.connection === 'closed' ? 'disconnected' : 'offline'
  const connClass = live.connection === 'open' ? 'pill-ok' : live.connection === 'connecting' ? 'pill-med' : 'pill-crit'

  return (
    <article className="card card-glow overflow-hidden">
      <header className="flex items-start justify-between p-6 pb-4 flex-wrap gap-3">
        <div>
          <h2 className="font-display text-lg font-bold">Live Pipeline Run</h2>
          <p className="text-xs text-[var(--text-lo)] mt-0.5">
            Real backend run over SSE — the 7 raw phases behind the live CVE's card below
          </p>
        </div>
        <div className="flex items-center gap-2">
          <span className={`pill ${connClass}`}>
            <span className="dot" />
            {connLabel}
          </span>
          <button type="button" className="btn-action" onClick={onStart} disabled={busy || running} title={running ? 'A run is already in flight' : 'Start a pipeline run'}>
            <Play className="w-3.5 h-3.5" /> Run
          </button>
          <button type="button" className="btn-action" onClick={onReset} disabled={busy}>
            <RotateCcw className="w-3.5 h-3.5" /> Reset
          </button>
        </div>
      </header>

      {live.error && (
        <div className="px-6 pb-3 text-xs" style={{ color: 'var(--coral)' }}>
          {live.error}
        </div>
      )}

      <div>
        {phases.map((phase, i) => {
          const stages = phase.phase === 'publish' ? (phase.data?.stages as JenkinsStage[] | undefined) : undefined
          return (
            <div key={phase.phase}>
              <PhaseRow phase={phase} index={i} gate={live.gates[phase.phase]} />
              {stages && stages.length > 0 && <JenkinsStages stages={stages} />}
            </div>
          )
        })}
      </div>
    </article>
  )
}
