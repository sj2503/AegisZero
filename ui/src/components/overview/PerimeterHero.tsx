import { ChevronDown, ChevronUp } from 'lucide-react'
import { fmtInt } from '@/lib/format'
import type { CveDetail, KpiSummary } from '@/types/domain'

/** Earliest `detectedAt` across the active CVEs — the perimeter's exposure start time. */
function earliestDetection(cves: CveDetail[]): string {
  if (cves.length === 0) return '—'
  return cves.reduce((min, c) => (c.detectedAt < min ? c.detectedAt : min), cves[0].detectedAt)
}

interface PerimeterHeroProps {
  kpis: KpiSummary | null
  cves: CveDetail[] | null
  flashcardsOpen: boolean
  onToggleFlashcards: () => void
  onDrillExposed: () => void
  onDrillPatched: () => void
}

export function PerimeterHero({ kpis, cves, flashcardsOpen, onToggleFlashcards, onDrillExposed, onDrillPatched }: PerimeterHeroProps) {
  const loading = !kpis || !cves

  return (
    <article
      className="card p-6 flex items-center gap-8 flex-wrap"
      style={{
        background: 'linear-gradient(90deg, rgba(244,63,94,.14), rgba(244,63,94,.02))',
        borderColor: 'rgba(244,63,94,.45)',
        boxShadow: '0 0 32px rgba(244,63,94,.15)',
      }}
    >
      <div className="flex-shrink-0">
        <div className="text-[11px] uppercase tracking-widest text-[var(--coral)] mb-1 flex items-center gap-2 font-semibold">
          <span className="pulse-dot" style={{ color: 'var(--coral)' }} /> Perimeter Status
        </div>
        <div className="font-display font-bold text-4xl text-[var(--coral)] tracking-tight">EXPOSED</div>
        <div className="text-xs text-[var(--text-lo)] mt-1">
          {loading ? 'Loading…' : `Since ${earliestDetection(cves)} (earliest active CVE)`}
        </div>
      </div>

      <div className="w-px h-20 bg-[var(--border-hi)]" />

      <div className="grid grid-cols-2 md:grid-cols-4 gap-6 md:gap-10 flex-1">
        <div className="hero-kpi" title="Click to expand/collapse CVE flashcards" onClick={onToggleFlashcards}>
          <div className="flex items-center gap-2">
            <div className="text-[10px] uppercase tracking-widest text-[var(--text-lo)] font-semibold">Active CVEs</div>
            <span className="kpi-hint text-[var(--coral)]">{flashcardsOpen ? '↕ collapse cards' : '↕ expand cards'}</span>
          </div>
          <div className="kpi-num font-display font-bold text-3xl tabular-nums mt-1 text-[var(--coral)] flex items-center gap-2">
            {loading ? <span className="skeleton inline-block h-8 w-10 rounded" /> : kpis.activeCves}
            {flashcardsOpen ? <ChevronUp className="w-5 h-5 text-[var(--text-lo)]" /> : <ChevronDown className="w-5 h-5 text-[var(--text-lo)]" />}
          </div>
          <div className="text-[11px] text-[var(--text-lo)] mt-1">
            {loading ? '' : `${kpis.criticalCves} critical · ${kpis.highCves} high`}
          </div>
        </div>

        <div className="hero-kpi" title="Click for customer-wise breakdown" onClick={onDrillExposed}>
          <div className="flex items-center gap-2">
            <div className="text-[10px] uppercase tracking-widest text-[var(--text-lo)] font-semibold">Exposed Devices</div>
            <span className="kpi-hint text-[var(--coral)]">↗ by customer</span>
          </div>
          <div className="kpi-num font-display font-bold text-3xl tabular-nums mt-1 text-[var(--coral)]">
            {loading ? <span className="skeleton inline-block h-8 w-20 rounded" /> : fmtInt(kpis.exposedDevices)}
          </div>
          <div className="text-[11px] text-[var(--text-lo)] mt-1">still unpatched</div>
        </div>

        <div className="hero-kpi" title="Click for customer-wise breakdown" onClick={onDrillPatched}>
          <div className="flex items-center gap-2">
            <div className="text-[10px] uppercase tracking-widest text-[var(--text-lo)] font-semibold">Auto Patched</div>
            <span className="kpi-hint text-[var(--state-ok)]">↗ by customer</span>
          </div>
          <div className="kpi-num font-display font-bold text-3xl tabular-nums mt-1 text-[var(--state-ok)]">
            {loading ? <span className="skeleton inline-block h-8 w-20 rounded" /> : fmtInt(kpis.autoPatched)}
          </div>
          <div className="text-[11px] text-[var(--text-lo)] mt-1">
            {loading ? '' : `of ${fmtInt(kpis.totalImpacted)} impacted`}
          </div>
        </div>

        <div>
          <div className="text-[10px] uppercase tracking-widest text-[var(--text-lo)] font-semibold">Patch Compliance</div>
          <div className="font-display font-bold text-3xl tabular-nums mt-1 text-[var(--state-ok)]">
            {loading ? <span className="skeleton inline-block h-8 w-16 rounded" /> : `${kpis.patchedPct.toFixed(1)}%`}
          </div>
          <div className="text-[11px] text-[var(--text-lo)] mt-1">across active CVEs</div>
        </div>
      </div>
    </article>
  )
}
