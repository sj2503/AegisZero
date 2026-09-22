/**
 * Domain model for the AegisZero Ops Console — v2 ("Operations Console").
 *
 * This is a deliberately demo-shaped model: several CVEs in flight at once,
 * each with its own 4-stage pipeline (discover → remediate → deploy → notify),
 * plus a customer-level fleet breakdown. It supersedes the earlier
 * single-live-run model (`types/console.ts` + the removed `types/live.ts`),
 * which tracked exactly one backend pipeline run. See ui/README.md for why.
 */
import type { Severity } from './console'

export type StageId = 'discover' | 'remediate' | 'deploy' | 'notify'

export type StageStatus = 'pending' | 'active' | 'done' | 'warn' | 'fail'

export interface CveStage {
  status: StageStatus
  /** Short timestamp/percentage/count shown under the stepper node. */
  ts: string
  detail: string
  /** 0-100. Only meaningful while status is 'active'. */
  progress?: number
  /** Remediate stage only: Knowledge-Graph assertion coverage, 0-100. */
  kgPct?: number
  buildId?: string
  jenkins?: 'queued' | 'building' | 'done'
}

export interface CveStages {
  discover: CveStage
  remediate: CveStage
  deploy: CveStage
  notify: CveStage
}

export interface CveDetail {
  id: string
  sev: Severity
  cvss: number
  kev: boolean
  /** 0-100 composite risk score, drives the risk-ring color. */
  risk: number
  title: string
  file: string
  line: number
  detectedAt: string
  elapsed: string
  impacted: number
  patched: number
  rollback: number
  secured: number
  deploying: number
  queued: number
  versions: string[]
  /** Feature-active devices — immediately exploitable, patched first. */
  immediate: number
  /** Feature-inactive devices — latent risk, patched on the coordinated window. */
  scheduled: number
  xpath: string
  stages: CveStages
  aiAnalysis: string
  aiReasoning: string
}

export type CveHistoryStatus = 'active' | 'secured'

/** One row in the 90-day CVE history that backs the Severity Mix drill-down. */
export interface CveHistoryEntry {
  id: string
  sev: Severity
  cvss: number
  kev: boolean
  title: string
  status: CveHistoryStatus
  date: string
}

export type Region = 'AMER' | 'EMEA' | 'APAC'
export type CustomerTier = 'Enterprise' | 'Commercial'

export interface Customer {
  name: string
  region: Region
  fws: number
  secured: number
  exposed: number
  airgap: number
  threats: number
  tier: CustomerTier
}

export type CustomerStatusLabel = 'CRITICAL' | 'AT RISK' | 'HEALTHY'

export type FirewallStatus = 'threat' | 'exposed' | 'secured' | 'airgap'

export interface FirewallCveRef {
  id: string
  sev: Severity
}

export interface FirewallRecord {
  serial: string
  host: string
  model: string
  site: string
  version: string
  cves: FirewallCveRef[]
  status: FirewallStatus
  reason?: string
  detail?: string
  lastCheckIn: string
}

export type NotifLevel = 'crit' | 'notable' | 'info'

export interface NotificationItem {
  id: string
  level: NotifLevel
  /** Lucide icon key — resolved via lib/icons.ts. */
  icon: string
  title: string
  msg: string
  time: string
  route: string
  unread: boolean
}

/** Version × severity exposure cell — powers the heatmap. */
export interface VersionExposureCell {
  version: string
  sev: Severity
  count: number
}

/** A heatmap cell with its exact pre-tuned styling, as ported from the design. */
export interface VersionHeatCell extends VersionExposureCell {
  bg: string
  textOnDark?: boolean
}

export type SearchItemType = 'CVE' | 'Patch' | 'Customer' | 'Device'

export interface SearchItem {
  type: SearchItemType
  id: string
  title: string
  subtitle: string
  meta: string
  route: string
  /** Lower-cased haystack the query is matched against. */
  needle: string
  icon: string
  color: string
  sevBg: string
}

/** One row in the generic drill-down modal (customer breakdown, CVE list, ...). */
export interface DrillRow {
  key: string
  clickRoute?: string
}

/** One nightly scan point in the 14-night incident trend line. */
export interface TrendPoint {
  /** Display label, e.g. "N-13". */
  label: string
  critical: number
  high: number
  medium: number
}

export interface IncidentTrend {
  points: TrendPoint[]
  /** Average false-positive rate across the window, as a percentage. */
  avgFalsePositiveRate: number
}

export interface SeverityMix {
  critical: number
  high: number
  medium: number
  low: number
}

/** Headline counters across the top of the console. */
export interface KpiSummary {
  activeCves: number
  criticalCves: number
  highCves: number
  exposedDevices: number
  autoPatched: number
  totalImpacted: number
  patchedPct: number
}

export interface FleetTotals {
  totalDevices: number
  reachableViaMcp: number
  airGapped: number
  exposedDevices: number
  autoPatched: number
  totalImpacted: number
  otherCustomersExposed: number
  otherCustomersPatched: number
}

export interface DrillHeaderCell {
  label: string
  align?: 'right'
}

export interface DrillHeaderCols {
  template: string
  cells: DrillHeaderCell[]
}
