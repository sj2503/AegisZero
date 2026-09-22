/**
 * Deterministic per-customer firewall list generator.
 *
 * The backend has no per-customer firewall inventory endpoint, so this
 * produces a plausible, STABLE sample (same customer → same list on every
 * visit) from the customer's own aggregate counts. Seeded off the customer's
 * name via `seeded()`, so re-opening a customer never reshuffles their fleet.
 */
import { seedFromString, seeded } from './format'
import type { Customer, FirewallRecord, FirewallStatus } from '@/types/domain'

const CITIES_BY_REGION: Record<Customer['region'], string[]> = {
  AMER: ['nyc', 'sfo', 'lax', 'dfw', 'mia', 'yyz', 'gru', 'mex', 'sea', 'atl', 'bos', 'chi'],
  EMEA: ['lon', 'fra', 'mad', 'cdg', 'muc', 'ams', 'sto', 'dub', 'zur', 'mil', 'dxb'],
  APAC: ['tyo', 'syd', 'sin', 'bom', 'hkg', 'seo', 'bkk', 'mel', 'del', 'tpe', 'kul'],
}
const MODELS = ['PA-3410', 'PA-5410', 'PA-1410', 'PA-3220', 'PA-5450', 'PA-1400', 'PA-820']
const VERSIONS = ['11.0.1', '11.0.2', '11.1.0', '10.2.5', '10.2.3']
const ALL_CVES: FirewallRecord['cves'] = [
  { id: 'CVE-2026-31847', sev: 'critical' },
  { id: 'CVE-2026-31848', sev: 'high' },
  { id: 'CVE-2026-31842', sev: 'high' },
  { id: 'CVE-2026-31839', sev: 'critical' },
]
const THREAT_REASONS = ['Rollback triggered', 'Pre-check failed', 'Post-check warn', 'Notify failed', 'Scheduled tier']
const THREAT_DETAILS: Record<string, string> = {
  'Rollback triggered': 'assertion gpsvc.session_recycle failed',
  'Pre-check failed': 'device unreachable via MCP',
  'Post-check warn': '1 assertion flapping · under review',
  'Notify failed': 'customer webhook 5xx · retry queued',
  'Scheduled tier': 'awaiting Sat 02:00 UTC window',
}

export function generateFirewalls(cust: Customer): FirewallRecord[] {
  const rnd = seeded(seedFromString(cust.name))
  const cities = CITIES_BY_REGION[cust.region] ?? CITIES_BY_REGION.AMER
  const total = cust.fws
  const show = Math.min(24, total)

  const nThreat = Math.min(cust.threats, Math.max(0, Math.round(cust.threats)))
  const nExposed = Math.max(0, Math.round((cust.exposed / total) * show) - nThreat)
  const nAirgap = Math.max(0, Math.round((cust.airgap / total) * show))
  const nSecured = Math.max(0, show - nThreat - nExposed - nAirgap)

  function makeRow(status: FirewallStatus): FirewallRecord {
    const city = cities[Math.floor(rnd() * cities.length)]
    const role = ['edge', 'dc', 'gw', 'hub'][Math.floor(rnd() * 4)]
    const num = String(Math.floor(rnd() * 99) + 1).padStart(2, '0')
    const serial = `01310${Math.floor(1000000 + rnd() * 8999999)}`
    const model = MODELS[Math.floor(rnd() * MODELS.length)]
    const version = VERSIONS[Math.floor(rnd() * VERSIONS.length)]
    const site = `${city.toUpperCase()}-${role.toUpperCase()}${Math.floor(rnd() * 3) + 1}`

    let cves: FirewallRecord['cves'] = []
    if (status === 'threat' || status === 'exposed') {
      const n = Math.floor(rnd() * 2) + 1
      const shuffled = [...ALL_CVES].sort(() => rnd() - 0.5)
      cves = shuffled.slice(0, n)
    }

    let reason: string | undefined
    let detail: string | undefined
    let age: string | undefined
    if (status === 'threat') {
      reason = THREAT_REASONS[Math.floor(rnd() * THREAT_REASONS.length)]
      detail = THREAT_DETAILS[reason]
      age = `${Math.floor(rnd() * 3) + 1}h ${Math.floor(rnd() * 59)}m`
    }

    const lastCheckIn =
      status === 'airgap' ? `${Math.floor(rnd() * 30) + 15}d ago` : status === 'threat' ? (age ?? '—') : `${Math.floor(rnd() * 20) + 1}m ago`

    return {
      serial,
      host: `fw-${city}-${role}-${num}`,
      model,
      site,
      version,
      cves,
      status,
      reason,
      detail,
      lastCheckIn,
    }
  }

  const rows: FirewallRecord[] = []
  for (let i = 0; i < nThreat; i++) rows.push(makeRow('threat'))
  for (let i = 0; i < nExposed; i++) rows.push(makeRow('exposed'))
  for (let i = 0; i < nSecured; i++) rows.push(makeRow('secured'))
  for (let i = 0; i < nAirgap; i++) rows.push(makeRow('airgap'))
  return rows
}
