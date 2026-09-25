/**
 * Wire types for the Flask pipeline server (`backend/server`).
 *
 * Mirrors `state.py` / `events.py` EXACTLY — snake_case and all. Nothing
 * outside `services/liveApi.ts` and `services/liveAdapters.ts` should import
 * from here; the rest of the app speaks `types/domain.ts`.
 *
 * Contract notes that cost real debugging time if forgotten:
 *   - SSE frames are UNNAMED (`data:` only, no `event:` line). Switch on `type`.
 *   - The first frame after connect has a DIFFERENT shape from every other:
 *     `{type: 'snapshot', state: {…}}` versus nine flat keys.
 *   - `progress: null` means indeterminate (spinner), not zero.
 *   - The server always reports the same demo CVE — see LIVE_CVE_ID in
 *     services/liveAdapters.ts.
 */

export const PHASE_ORDER = ['scan', 'patch_gen', 'knowledge_graph', 'publish', 'resolve', 'deploy', 'notify'] as const
export type PhaseId = (typeof PHASE_ORDER)[number]

export type PhaseStatus = 'pending' | 'running' | 'waiting' | 'completed' | 'failed'
export type PipelineStatus = 'idle' | 'running' | 'completed' | 'failed'
export type ServerPerimeter = 'unknown' | 'red' | 'green'

export interface WirePhase {
  phase: PhaseId
  label: string
  status: PhaseStatus
  progress: number | null
  detail: string
  data: Record<string, unknown>
}

export interface WirePipelineState {
  status: PipelineStatus
  perimeter: ServerPerimeter
  phases: WirePhase[]
  summary: Record<string, unknown>
  started_at: string | null
  updated_at: string | null
}

export type WireEventType =
  | 'pipeline.started'
  | 'phase.started'
  | 'phase.update'
  | 'phase.completed'
  | 'phase.failed'
  | 'gate.waiting'
  | 'gate.resolved'
  | 'perimeter.changed'
  | 'pipeline.completed'
  | 'pipeline.reset'

export interface WireEvent {
  type: WireEventType
  phase: PhaseId | null
  status: PhaseStatus | null
  progress: number | null
  detail: string
  perimeter: ServerPerimeter
  pipeline_status: PipelineStatus
  data: Record<string, unknown>
  ts: string
}

export interface WireSnapshot {
  type: 'snapshot'
  state: WirePipelineState
}

export type WireFrame = WireSnapshot | WireEvent

export function isSnapshot(frame: WireFrame): frame is WireSnapshot {
  return frame.type === 'snapshot'
}

/* ------------------------------------------------------- phase data payloads */

export interface ScanSummary {
  cve: string
  title: string
  severity: string
  cvss: string
  kev: boolean
  affected_version: string
  feature_xpath: string
}

export interface ResolveData {
  devices: { serial: string; priority: string }[]
  device_count: number
  active_count: number
}

export interface DeployData {
  patched: number
  results?: { serial: string; result: string }[]
}

export interface KnowledgeGraphData {
  graph_url: string
  impacted_surfaces: string[]
}

export interface JenkinsStage {
  id: string
  name: string
  status: string
}

export interface PublishData {
  build_number: number | string
  build_url?: string
  patch_version: string
  stages?: JenkinsStage[]
}

export interface PatchGenData {
  commit_id: string
  commit_url: string
  patch_type: string
}

export interface StartResponse {
  ok: boolean
  status?: string
  error?: string
}
