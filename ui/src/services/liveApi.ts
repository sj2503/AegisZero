/**
 * Live connection to the Flask pipeline server.
 *
 * Owns the single `EventSource` for the app and folds frames into a local
 * mirror of the server's `PipelineState`. Exposes an external store so React
 * can read it through `useSyncExternalStore` without re-subscribing per render.
 */
import { PHASE_ORDER } from '@/types/live'
import type { PhaseId, StartResponse, WireEvent, WireFrame, WirePhase, WirePipelineState } from '@/types/live'
import { isSnapshot } from '@/types/live'

export type ConnectionStatus = 'idle' | 'connecting' | 'open' | 'closed'

/** Gate overlay — tracked separately from phase status, see applyFrame. */
export interface GateState {
  gateId: string
  waiting: boolean
  approved?: boolean
}

export interface LiveState {
  connection: ConnectionStatus
  /** null until the first snapshot arrives. */
  run: WirePipelineState | null
  gates: Partial<Record<PhaseId, GateState>>
  everCompleted: PhaseId[]
  /** Chronological, capped log of every event's detail — feeds a live log panel. */
  log: { ts: string; phase: PhaseId | null; detail: string }[]
  lastEventAt: string | null
  error: string | null
}

const SSE_PATH = '/api/events'
const MAX_BACKOFF_MS = 15_000
const MAX_LOG_LINES = 200

function emptyPhases(): WirePhase[] {
  return PHASE_ORDER.map((phase) => ({ phase, label: '', status: 'pending', progress: null, detail: '', data: {} }))
}

export function emptyLiveState(): LiveState {
  return { connection: 'idle', run: null, gates: {}, everCompleted: [], log: [], lastEventAt: null, error: null }
}

/**
 * Fixes a real server-side bug for cold snapshots: `patch_gen` carries the PR
 * gate, and the server's OWN fold sets that phase's status back to `running`
 * when the gate resolves — nothing downstream ever restores `completed`
 * server-side. Confirmed empirically: `GET /api/state` after a completed run
 * returns `patch_gen: {status: 'running', progress: 1}` forever.
 *
 * The live event-stream path already avoids this (gate events never overwrite
 * `phase.status` in `applyFrame` below), but that only helps a tab that was
 * already connected before the gate resolved. A snapshot is the FIRST frame
 * every new connection receives — including the common case of loading or
 * refreshing the page after a run has already progressed — so it needs its
 * own correction: phases run strictly in order (with patch_gen ∥
 * knowledge_graph as the only parallel pair), so if any LATER phase has
 * started, every earlier phase must genuinely be done regardless of what
 * status it's stuck showing.
 */
function reconcileSnapshotPhases(phases: WirePhase[]): WirePhase[] {
  let laterHasStarted = false
  const result = [...phases]
  for (let i = result.length - 1; i >= 0; i--) {
    const p = result[i]
    if (laterHasStarted && p.status !== 'completed' && p.status !== 'failed') {
      result[i] = { ...p, status: 'completed', progress: 1 }
    }
    if (p.status !== 'pending') laterHasStarted = true
  }
  return result
}

/**
 * Folds one frame into state. Pure — returns a new object or the same
 * reference when nothing changed (so `useSyncExternalStore` won't re-render).
 *
 * DELIBERATE DIVERGENCE from the server's fold: `gate.*` events are an overlay
 * and never overwrite `phase.status`. The server attaches the PR gate to
 * `patch_gen`, emits `gate.waiting` (status `waiting`) then `gate.resolved`
 * (status `running`), and never restores `completed` — mirroring that exactly
 * would leave a finished phase looking permanently in flight.
 */
export function applyFrame(state: LiveState, frame: WireFrame): LiveState {
  if (isSnapshot(frame)) {
    const run = { ...frame.state, phases: reconcileSnapshotPhases(frame.state.phases) }
    return { ...state, run, error: null }
  }

  const event: WireEvent = frame
  const run: WirePipelineState = state.run
    ? { ...state.run, phases: state.run.phases.map((p) => ({ ...p })) }
    : { status: event.pipeline_status, perimeter: event.perimeter, phases: emptyPhases(), summary: {}, started_at: null, updated_at: null }

  run.perimeter = event.perimeter
  run.status = event.pipeline_status
  run.updated_at = event.ts

  let gates = state.gates
  let everCompleted = state.everCompleted

  if (event.type === 'pipeline.started') {
    run.started_at = event.ts
    gates = {}
    everCompleted = []
  }
  if (event.type === 'pipeline.reset') {
    return { ...emptyLiveState(), connection: state.connection }
  }

  const isGateEvent = event.type === 'gate.waiting' || event.type === 'gate.resolved'

  if (event.phase) {
    const idx = run.phases.findIndex((p) => p.phase === event.phase)
    if (idx !== -1) {
      const phase = run.phases[idx]
      if (!isGateEvent && event.status !== null) phase.status = event.status
      if (event.progress !== null || event.type === 'phase.started') phase.progress = event.progress
      if (event.detail) phase.detail = event.detail
      if (event.data && Object.keys(event.data).length > 0) {
        for (const [k, v] of Object.entries(event.data)) {
          if (k === 'perimeter' || k === 'value') continue
          phase.data[k] = v
        }
      }
      if (event.type === 'phase.completed' && !everCompleted.includes(event.phase)) {
        everCompleted = [...everCompleted, event.phase]
      }
    }
    if (isGateEvent) {
      const gateId = typeof event.data.gate_id === 'string' ? event.data.gate_id : 'unknown'
      gates = {
        ...gates,
        [event.phase]: {
          gateId,
          waiting: event.type === 'gate.waiting',
          approved: typeof event.data.approved === 'boolean' ? event.data.approved : undefined,
        },
      }
    }
  }

  const summary = event.data?.summary
  if (summary && typeof summary === 'object') {
    run.summary = { ...run.summary, ...(summary as Record<string, unknown>) }
  }

  const log = event.detail ? [...state.log, { ts: event.ts, phase: event.phase, detail: event.detail }].slice(-MAX_LOG_LINES) : state.log

  return { ...state, run, gates, everCompleted, log, lastEventAt: event.ts, error: null }
}

/* ----------------------------------------------------------- the connection */

type Listener = () => void

class LiveConnection {
  private state: LiveState = emptyLiveState()
  private listeners = new Set<Listener>()
  private source: EventSource | null = null
  private retryTimer: ReturnType<typeof setTimeout> | null = null
  private attempt = 0
  private started = false

  getSnapshot = (): LiveState => this.state

  subscribe = (listener: Listener): (() => void) => {
    this.listeners.add(listener)
    if (!this.started) this.connect()
    return () => {
      this.listeners.delete(listener)
    }
  }

  private emit(next: LiveState) {
    if (next === this.state) return
    this.state = next
    this.listeners.forEach((l) => l())
  }

  private connect = () => {
    this.started = true
    if (typeof EventSource === 'undefined') {
      this.emit({ ...this.state, connection: 'closed', error: 'EventSource unavailable' })
      return
    }

    this.emit({ ...this.state, connection: 'connecting' })
    const source = new EventSource(SSE_PATH)
    this.source = source

    source.onopen = () => {
      this.attempt = 0
      this.emit({ ...this.state, connection: 'open', error: null })
    }

    source.onmessage = (ev) => {
      let frame: WireFrame
      try {
        frame = JSON.parse(ev.data) as WireFrame
      } catch {
        console.warn('[live] unparseable SSE frame', ev.data)
        return
      }
      this.emit(applyFrame(this.state, frame))
    }

    source.onerror = () => {
      source.close()
      this.source = null
      const delay = Math.min(1000 * 2 ** this.attempt, MAX_BACKOFF_MS)
      this.attempt += 1
      this.emit({ ...this.state, connection: 'closed', error: `stream lost — retrying in ${Math.round(delay / 1000)}s` })
      this.retryTimer = setTimeout(this.connect, delay)
    }
  }

  close = () => {
    if (this.retryTimer) clearTimeout(this.retryTimer)
    this.retryTimer = null
    this.source?.close()
    this.source = null
    this.started = false
    this.emit({ ...this.state, connection: 'idle' })
  }
}

export const liveConnection = new LiveConnection()

/* -------------------------------------------------------------- control API */

async function postJson<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body ?? {}) })
  const payload = (await res.json().catch(() => ({}))) as T & { error?: string }
  if (!res.ok) {
    const err = new Error(payload.error ?? `POST ${path} failed: ${res.status}`)
    ;(err as Error & { status: number }).status = res.status
    throw err
  }
  return payload
}

export const liveControl = {
  async getState(): Promise<WirePipelineState> {
    const res = await fetch('/api/state', { headers: { Accept: 'application/json' } })
    if (!res.ok) throw new Error(`GET /api/state failed: ${res.status}`)
    return (await res.json()) as WirePipelineState
  },
  startPipeline: () => postJson<StartResponse>('/api/pipeline/start'),
  resetPipeline: () => postJson<StartResponse>('/api/pipeline/reset'),
  resolveGate: (gateId: string, approved: boolean, actor = 'dashboard') =>
    postJson<{ ok: boolean; gate: string; approved: boolean }>(`/api/gate/${gateId}`, { approved, actor }),
}
