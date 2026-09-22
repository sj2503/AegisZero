/**
 * Small formatting/derivation helpers shared across the console.
 *
 * Kept framework-free (no React) so they're trivially unit-testable and reused
 * from both components and the mock data generators.
 */
import type { Severity } from '@/types/console'
import type { CveDetail, CveStages, Customer, CustomerStatusLabel, KpiSummary, StageId } from '@/types/domain'

export const SEV_COLOR: Record<Severity, string> = {
  critical: 'var(--coral)',
  high: 'var(--sev-high)',
  medium: 'var(--sev-medium)',
  low: 'var(--sev-low)',
}
export const sevColor = (s: Severity): string => SEV_COLOR[s]

const SEV_PILL_CLASS: Record<Severity, string> = {
  critical: 'pill-crit',
  high: 'pill-high',
  medium: 'pill-med',
  low: 'pill-neutral',
}
export const sevPillCls = (s: Severity): string => SEV_PILL_CLASS[s]

const SEV_PILL_LABEL: Record<Severity, string> = {
  critical: 'Critical',
  high: 'High',
  medium: 'Medium',
  low: 'Low',
}
export const sevPillLabel = (s: Severity): string => SEV_PILL_LABEL[s]

/** Risk-ring color by score band. */
export function riskColor(risk: number): string {
  if (risk >= 85) return 'var(--coral)'
  if (risk >= 70) return 'var(--sev-high)'
  if (risk >= 50) return 'var(--amber)'
  return 'var(--state-ok)'
}

/** URL-safe, stable slug for a customer name — used as the route param. */
export function custSlug(name: string): string {
  return name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '')
}

const AVATAR_PALETTES = [
  'linear-gradient(135deg,#f43f5e,#8b5cf6)',
  'linear-gradient(135deg,#22d3ee,#8b5cf6)',
  'linear-gradient(135deg,#fb923c,#f43f5e)',
  'linear-gradient(135deg,#a3e635,#22d3ee)',
  'linear-gradient(135deg,#fbbf24,#fb923c)',
  'linear-gradient(135deg,#ec4899,#8b5cf6)',
]

/** Deterministic gradient per customer name, so an avatar's color never shifts on re-render. */
export function custAvatarBg(name: string): string {
  let hash = 0
  for (let i = 0; i < name.length; i++) hash = (hash << 5) - hash + name.charCodeAt(i)
  return AVATAR_PALETTES[Math.abs(hash) % AVATAR_PALETTES.length]
}

export function custInitials(name: string): string {
  return name
    .split(' ')
    .map((w) => w[0])
    .slice(0, 2)
    .join('')
    .toUpperCase()
}

export function custStatus(c: Customer): { label: CustomerStatusLabel; cls: string } {
  const expPct = c.exposed / c.fws
  if (c.threats >= 3 || expPct > 0.08) return { label: 'CRITICAL', cls: 'pill-crit' }
  if (c.threats >= 1 || expPct > 0.04) return { label: 'AT RISK', cls: 'pill-warn' }
  return { label: 'HEALTHY', cls: 'pill-ok' }
}

const STAGE_ORDER: StageId[] = ['discover', 'remediate', 'deploy', 'notify']
const STAGE_ACTIVE_LABEL: Record<StageId, string> = {
  discover: 'DISCOVERING',
  remediate: 'REMEDIATING',
  deploy: 'DEPLOYING',
  notify: 'NOTIFYING',
}

/** Overall pipeline phase pill for a CVE, derived from its four stage statuses. */
export function overallPhaseLabel(stages: CveStages): { label: string; cls: string } {
  for (const k of STAGE_ORDER) if (stages[k].status === 'fail') return { label: 'FAILED', cls: 'pill-crit' }
  for (const k of STAGE_ORDER) if (stages[k].status === 'warn') return { label: 'NEEDS ATTENTION', cls: 'pill-warn' }
  for (let i = STAGE_ORDER.length - 1; i >= 0; i--) {
    const k = STAGE_ORDER[i]
    if (stages[k].status === 'active') return { label: `${STAGE_ACTIVE_LABEL[k]} IN PROGRESS`, cls: 'pill-info' }
  }
  const last = stages[STAGE_ORDER[STAGE_ORDER.length - 1]]
  if (last.status === 'done') return { label: 'SECURED', cls: 'pill-ok' }
  return { label: 'QUEUED', cls: 'pill-neutral' }
}

/** Flashcard top-strip / accent variant, derived from severity + overall phase. */
export function cardVariant(sev: Severity, stages: CveStages): 'secured' | 'attention' | Severity {
  const phase = overallPhaseLabel(stages)
  if (phase.label === 'SECURED') return 'secured'
  if (phase.label === 'NEEDS ATTENTION' || phase.label === 'FAILED') return 'attention'
  return sev
}

/**
 * Tiny deterministic PRNG (LCG). Given the same seed it always produces the
 * same sequence, so a customer's generated firewall list — and its avatar
 * color — never reshuffles between renders or route revisits.
 */
export function seeded(seed: number): () => number {
  let s = seed
  return () => {
    s = (s * 9301 + 49297) % 233280
    return s / 233280
  }
}

export function seedFromString(str: string): number {
  return str.split('').reduce((a, c) => a + c.charCodeAt(0), 0)
}

export const fmtInt = (n: number): string => n.toLocaleString('en-US')

/**
 * Derives the hero KPIs directly from a CVE list.
 *
 * DELIBERATE MODELING CHOICE (matches the reference's own arithmetic exactly):
 * a rolled-back device counts toward `autoPatched`, not `exposedDevices`.
 * Verified against the design reference's 4 mock CVEs: this reproduces
 * 6,855 exposed / 27,424 patched / 34,279 impacted / 80.0% compliance exactly
 * — see the data-layer assertions in the project's test notes. Because the
 * formula is exact, it doubles as the live-merge path: call it with the four
 * fixture CVEs plus the live one appended and the tiles honestly grow to
 * include it, with zero change to the numbers when there is no live CVE.
 */
export function deriveKpisFromCves(cves: CveDetail[]): KpiSummary {
  const totalImpacted = cves.reduce((s, c) => s + c.impacted, 0)
  const autoPatched = cves.reduce((s, c) => s + c.secured + c.rollback, 0)
  const exposedDevices = cves.reduce((s, c) => s + c.deploying + c.queued, 0)

  return {
    activeCves: cves.length,
    criticalCves: cves.filter((c) => c.sev === 'critical').length,
    highCves: cves.filter((c) => c.sev === 'high').length,
    exposedDevices,
    autoPatched,
    totalImpacted,
    patchedPct: totalImpacted === 0 ? 0 : (autoPatched / totalImpacted) * 100,
  }
}
