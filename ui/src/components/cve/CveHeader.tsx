import { AlertTriangle, Calendar, Clock, FileCode, RotateCcw } from 'lucide-react'
import { fmtInt, overallPhaseLabel, riskColor, sevPillCls, sevPillLabel } from '@/lib/format'
import type { CveDetail } from '@/types/domain'

export function CveHeader({ cve }: { cve: CveDetail }) {
  const phase = overallPhaseLabel(cve.stages)

  return (
    <article className="card card-glow p-6">
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap mb-2">
            <span className={`pill ${sevPillCls(cve.sev)}`}>{sevPillLabel(cve.sev)} · CVSS {cve.cvss}</span>
            {cve.kev && (
              <span className="pill pill-warn">
                <AlertTriangle className="w-3 h-3" /> CISA KEV
              </span>
            )}
            <span className={`pill ${phase.cls}`}>{phase.label}</span>
            {cve.rollback > 0 && (
              <span className="pill pill-crit">
                <RotateCcw className="w-3 h-3" /> {cve.rollback} rollbacks
              </span>
            )}
          </div>
          <h2 className="font-display font-bold text-2xl leading-tight">{cve.title}</h2>
          <div className="text-sm text-[var(--text-lo)] mt-2 flex items-center gap-4 flex-wrap">
            <span className="flex items-center gap-1.5">
              <FileCode className="w-3.5 h-3.5" />
              <span className="font-mono">{cve.file}:{cve.line}</span>
            </span>
            <span className="flex items-center gap-1.5">
              <Calendar className="w-3.5 h-3.5" /> Detected {cve.detectedAt}
            </span>
            <span className="flex items-center gap-1.5">
              <Clock className="w-3.5 h-3.5" /> Elapsed {cve.elapsed}
            </span>
          </div>
        </div>

        <div className="flex items-center gap-6">
          <div className="risk-ring" style={{ '--risk': cve.risk, '--risk-color': riskColor(cve.risk), width: 72, height: 72 } as React.CSSProperties}>
            <span className="rn" style={{ fontSize: 20 }}>{cve.risk}</span>
            <span className="rl">Risk</span>
          </div>
          <div className="grid grid-cols-3 gap-4 text-center">
            <div>
              <div className="text-[10px] uppercase text-[var(--text-lo)]">Impacted</div>
              <div className="font-display font-bold text-lg mt-1">{fmtInt(cve.impacted)}</div>
            </div>
            <div>
              <div className="text-[10px] uppercase text-[var(--text-lo)]">Patched</div>
              <div className="font-display font-bold text-lg mt-1 text-[var(--state-ok)]">{fmtInt(cve.patched)}</div>
            </div>
            <div>
              <div className="text-[10px] uppercase text-[var(--text-lo)]">Rollbacks</div>
              <div className={`font-display font-bold text-lg mt-1 ${cve.rollback > 0 ? 'text-[var(--coral)]' : ''}`}>{cve.rollback}</div>
            </div>
          </div>
        </div>
      </div>
    </article>
  )
}
