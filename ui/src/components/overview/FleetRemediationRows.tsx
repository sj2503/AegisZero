import { useNavigate } from 'react-router-dom'
import { ChevronRight } from 'lucide-react'
import { fmtInt, overallPhaseLabel, riskColor, sevColor, sevPillCls, sevPillLabel } from '@/lib/format'
import type { CveDetail } from '@/types/domain'

function FleetRow({ cve }: { cve: CveDetail }) {
  const navigate = useNavigate()
  const total = cve.secured + cve.deploying + cve.queued + cve.rollback
  const pct = (n: number) => (n / Math.max(1, total)) * 100
  const phase = overallPhaseLabel(cve.stages)

  return (
    <article className="fleet-row" onClick={() => navigate(`/cve/${cve.id}`)}>
      <div className="min-w-0">
        <div className="flex items-center gap-2 mb-1">
          <span className="font-mono text-xs font-bold" style={{ color: sevColor(cve.sev) }}>{cve.id}</span>
          <span className={`pill ${sevPillCls(cve.sev)}`} style={{ padding: '.05rem .4rem', fontSize: 9 }}>{sevPillLabel(cve.sev)}</span>
        </div>
        <div className="text-xs text-[var(--text-hi)] truncate font-medium">{cve.title}</div>
      </div>

      <div className="risk-ring" style={{ '--risk': cve.risk, '--risk-color': riskColor(cve.risk) } as React.CSSProperties}>
        <span className="rn">{cve.risk}</span>
        <span className="rl">Risk</span>
      </div>

      <div>
        <div className="fleet-bar">
          <div className="seg" style={{ width: `${pct(cve.secured)}%`, background: 'var(--state-ok)' }} title={`Secured: ${fmtInt(cve.secured)}`} />
          <div className="seg" style={{ width: `${pct(cve.deploying)}%`, background: 'var(--primary)' }} title={`Deploying: ${fmtInt(cve.deploying)}`} />
          <div className="seg" style={{ width: `${pct(cve.queued)}%`, background: 'var(--cyan)' }} title={`Queued: ${fmtInt(cve.queued)}`} />
          <div className="seg" style={{ width: `${pct(cve.rollback)}%`, background: 'var(--coral)' }} title={`Rollback: ${fmtInt(cve.rollback)}`} />
        </div>
        <div className="mt-1.5 flex items-center gap-3 text-[10px] text-[var(--text-lo)] font-mono flex-wrap">
          <span><span style={{ color: 'var(--state-ok)' }}>●</span> {fmtInt(cve.secured)} secured</span>
          {cve.deploying > 0 && <span><span style={{ color: 'var(--primary-2)' }}>●</span> {fmtInt(cve.deploying)} deploying</span>}
          {cve.queued > 0 && <span><span style={{ color: 'var(--cyan)' }}>●</span> {fmtInt(cve.queued)} queued</span>}
          {cve.rollback > 0 && <span><span style={{ color: 'var(--coral)' }}>●</span> {fmtInt(cve.rollback)} rollback</span>}
          <span className="ml-auto">{fmtInt(cve.impacted)} total</span>
        </div>
      </div>

      <div><span className={`pill ${phase.cls}`}>{phase.label}</span></div>

      <div className="text-right">
        <ChevronRight className="w-4 h-4 text-[var(--text-lo)] inline" />
      </div>
    </article>
  )
}

export function FleetRemediationRows({ cves, loading }: { cves: CveDetail[] | null; loading: boolean }) {
  return (
    <article className="card card-glow col-span-12 xl:col-span-8 p-6">
      <header className="flex items-start justify-between mb-4">
        <div>
          <h2 className="font-display text-lg font-bold">Fleet Remediation Status</h2>
          <p className="text-xs text-[var(--text-lo)] mt-0.5">Devices per active CVE with risk score and current lifecycle stage · click a row to focus</p>
        </div>
        <div className="flex items-center gap-3 text-[11px]">
          <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-sm" style={{ background: 'var(--state-ok)' }} /> Secured</span>
          <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-sm" style={{ background: 'var(--primary)' }} /> Deploying</span>
          <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-sm" style={{ background: 'var(--cyan)' }} /> Queued</span>
          <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-sm" style={{ background: 'var(--coral)' }} /> Rollback</span>
        </div>
      </header>
      <div className="space-y-3">
        {loading || !cves
          ? [0, 1, 2].map((i) => <div key={i} className="skeleton h-20 rounded-xl" />)
          : cves.map((c) => <FleetRow key={c.id} cve={c} />)}
      </div>
    </article>
  )
}
