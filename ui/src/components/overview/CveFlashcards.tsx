import { useNavigate } from 'react-router-dom'
import { AlertTriangle, ArrowRight, RotateCcw } from 'lucide-react'
import { Stepper } from './Stepper'
import { cardVariant, fmtInt, overallPhaseLabel, riskColor, sevColor, sevPillCls, sevPillLabel } from '@/lib/format'
import type { CveDetail } from '@/types/domain'

function Flashcard({ cve }: { cve: CveDetail }) {
  const navigate = useNavigate()
  const variant = cardVariant(cve.sev, cve.stages)
  const phase = overallPhaseLabel(cve.stages)

  return (
    <article className={`flashcard ${variant}`} onClick={() => navigate(`/cve/${cve.id}`)}>
      <div className="top-strip" />
      <div className="p-5">
        <div className="flex items-start justify-between gap-4 mb-1">
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap mb-1">
              <span className="font-mono text-sm font-bold" style={{ color: sevColor(cve.sev) }}>{cve.id}</span>
              <span className={`pill ${sevPillCls(cve.sev)}`}>{sevPillLabel(cve.sev)} · CVSS {cve.cvss}</span>
              {cve.kev && (
                <span className="pill pill-warn">
                  <AlertTriangle className="w-3 h-3" /> CISA KEV
                </span>
              )}
              {cve.rollback > 0 && (
                <span className="pill pill-crit">
                  <RotateCcw className="w-3 h-3" /> {cve.rollback} rb
                </span>
              )}
            </div>
            <div className="text-[15px] font-semibold leading-snug font-display">{cve.title}</div>
            <div className="text-[11px] text-[var(--text-lo)] mt-1 font-mono">{cve.file}:{cve.line}</div>
          </div>
          <div className="text-right flex-shrink-0">
            <span className={`pill ${phase.cls}`}>{phase.label}</span>
            <div className="text-[10px] text-[var(--text-lo)] mt-2">
              Elapsed <span className="font-mono text-[var(--text-hi)]">{cve.elapsed}</span>
            </div>
            <div className="mt-2 flex items-center gap-1.5 justify-end">
              <span className="text-[10px] text-[var(--text-lo)]">Risk</span>
              <span className="font-display font-bold text-sm" style={{ color: riskColor(cve.risk) }}>{cve.risk}</span>
            </div>
          </div>
        </div>

        <div className="mt-4 mb-3">
          <Stepper stages={cve.stages} />
        </div>

        <div className="mt-4 pt-3 border-t border-[var(--border)] grid grid-cols-4 gap-3 text-center">
          <div>
            <div className="text-[9px] uppercase tracking-widest text-[var(--text-lo)]">Impacted</div>
            <div className="text-sm font-semibold tabular-nums mt-0.5">{fmtInt(cve.impacted)}</div>
          </div>
          <div>
            <div className="text-[9px] uppercase tracking-widest text-[var(--text-lo)]">Patched</div>
            <div className="text-sm font-semibold tabular-nums mt-0.5 text-[var(--state-ok)]">{fmtInt(cve.patched)}</div>
          </div>
          <div>
            <div className="text-[9px] uppercase tracking-widest text-[var(--text-lo)]">Rollbacks</div>
            <div className={`text-sm font-semibold tabular-nums mt-0.5 ${cve.rollback > 0 ? 'text-[var(--coral)]' : 'text-[var(--text-lo)]'}`}>{cve.rollback}</div>
          </div>
          <div>
            <div className="text-[9px] uppercase tracking-widest text-[var(--text-lo)]">Detected</div>
            <div className="text-[10px] font-mono mt-1 text-[var(--text-lo)]">{cve.detectedAt.replace(' UTC', '').slice(5)}</div>
          </div>
        </div>

        <div className="mt-3 flex items-center justify-between">
          <div className="text-[10px] text-[var(--text-mute)]">Auto-driven by AegisZero</div>
          <span className="text-[11px] text-[var(--primary-2)] font-medium flex items-center gap-1">
            Open full pipeline <ArrowRight className="w-3 h-3" />
          </span>
        </div>
      </div>
    </article>
  )
}

export function CveFlashcards({ cves, loading }: { cves: CveDetail[] | null; loading: boolean }) {
  if (loading || !cves) {
    return (
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
        {[0, 1].map((i) => (
          <div key={i} className="card p-5 h-64">
            <div className="skeleton h-full w-full rounded-xl" />
          </div>
        ))}
      </div>
    )
  }

  return (
    <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
      {cves.map((c) => (
        <Flashcard key={c.id} cve={c} />
      ))}
    </div>
  )
}
