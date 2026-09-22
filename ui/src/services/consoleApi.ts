/**
 * Ops Console service layer — the single seam between pages and data.
 *
 * Every method here is genuinely async (simulated latency included), so
 * loading states are exercised during development rather than discovered on
 * demo day. Every page reads through `consoleApi`, never through
 * `mockData.ts` directly.
 *
 * Live pipeline integration: the Flask backend (`backend/server`) tracks
 * exactly ONE run of ONE CVE at a time — it has no concept of the other three
 * demo CVEs, customers, or history. So live data is not another branch inside
 * these methods; it arrives over SSE (`services/liveApi.ts`), is reshaped into
 * the same `CveDetail` shape (`services/liveAdapters.ts`), and is merged
 * ADDITIVELY alongside the fixtures by `hooks/useEffectiveCves.ts` — the four
 * mock CVEs are never replaced or reshaped by going live.
 *
 * Flags (see .env.example):
 *   VITE_USE_MOCK=0       — allow live sources at all
 *   VITE_LIVE_PIPELINE=1  — open the SSE stream and merge in the live CVE
 */
import {
  CUSTOMERS,
  CVE_HISTORY,
  FLEET_TOTALS,
  MOCK_CVES,
  MOCK_SEVERITY_MIX,
  MOCK_TREND,
  NOTIFICATIONS,
  VERSION_EXPOSURE,
} from './mockData'
import { generateFirewalls } from '@/lib/firewalls'
import { custSlug } from '@/lib/format'
import type {
  CveDetail,
  CveHistoryEntry,
  Customer,
  FirewallRecord,
  FleetTotals,
  IncidentTrend,
  KpiSummary,
  NotificationItem,
  SeverityMix,
  VersionHeatCell,
} from '@/types/domain'

const USE_MOCK = import.meta.env.VITE_USE_MOCK !== '0'

/**
 * Live pipeline stream. Defaults OFF even when USE_MOCK is 0, so enabling live
 * data is a deliberate act and the demo always retains a working fallback.
 */
export const LIVE_PIPELINE = !USE_MOCK && import.meta.env.VITE_LIVE_PIPELINE === '1'

/**
 * The backend's vuln-scanner runner always reports this exact CVE — it's a
 * hardcoded literal in `backend/vuln-scanner/runner.py`, not something the
 * pipeline can be pointed at a different id. See lib/liveKpis.ts and
 * hooks/useEffectiveCves.ts for how it's merged into the fixture CVE list.
 */
export const LIVE_CVE_ID = 'CVE-2026-31337'

const delay = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms))

/** Per-customer firewall lists are generated once and cached — see lib/firewalls.ts. */
const firewallCache = new Map<string, FirewallRecord[]>()

function findCustomer(slug: string): Customer | undefined {
  return CUSTOMERS.find((c) => custSlug(c.name) === slug)
}

export const consoleApi = {
  async getCves(): Promise<CveDetail[]> {
    await delay(260)
    return structuredClone(MOCK_CVES)
  },

  async getCve(id: string): Promise<CveDetail | null> {
    await delay(180)
    const found = MOCK_CVES.find((c) => c.id === id)
    return found ? structuredClone(found) : null
  },

  async getKpis(): Promise<KpiSummary> {
    await delay(180)
    return {
      activeCves: MOCK_CVES.length,
      criticalCves: MOCK_CVES.filter((c) => c.sev === 'critical').length,
      highCves: MOCK_CVES.filter((c) => c.sev === 'high').length,
      exposedDevices: FLEET_TOTALS.exposedDevices,
      autoPatched: FLEET_TOTALS.autoPatched,
      totalImpacted: FLEET_TOTALS.totalImpacted,
      patchedPct: (FLEET_TOTALS.autoPatched / FLEET_TOTALS.totalImpacted) * 100,
    }
  },

  async getFleetTotals(): Promise<FleetTotals> {
    await delay(200)
    return { ...FLEET_TOTALS }
  },

  async getSeverityMix(): Promise<SeverityMix> {
    await delay(200)
    return { ...MOCK_SEVERITY_MIX }
  },

  async getCveHistory(): Promise<CveHistoryEntry[]> {
    await delay(220)
    return structuredClone(CVE_HISTORY)
  },

  async getIncidentTrend(): Promise<IncidentTrend> {
    await delay(240)
    return structuredClone(MOCK_TREND)
  },

  async getVersionExposure(): Promise<VersionHeatCell[]> {
    await delay(200)
    return structuredClone(VERSION_EXPOSURE)
  },

  async getCustomers(): Promise<Customer[]> {
    await delay(260)
    return structuredClone(CUSTOMERS)
  },

  async getCustomer(slug: string): Promise<Customer | null> {
    await delay(160)
    const found = findCustomer(slug)
    return found ? structuredClone(found) : null
  },

  /** Deterministic per customer — cached so revisiting a customer keeps their list stable. */
  async getFirewalls(slug: string): Promise<FirewallRecord[]> {
    await delay(300)
    const cached = firewallCache.get(slug)
    if (cached) return cached
    const cust = findCustomer(slug)
    if (!cust) return []
    const rows = generateFirewalls(cust)
    firewallCache.set(slug, rows)
    return rows
  },

  async getNotifications(): Promise<NotificationItem[]> {
    await delay(150)
    return structuredClone(NOTIFICATIONS)
  },
}
