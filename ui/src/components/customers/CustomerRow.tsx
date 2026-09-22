import { useNavigate } from 'react-router-dom'
import { ChevronRight } from 'lucide-react'
import { custAvatarBg, custInitials, custSlug, custStatus, fmtInt } from '@/lib/format'
import type { Customer } from '@/types/domain'

export function CustomerRow({ customer }: { customer: Customer }) {
  const navigate = useNavigate()
  const total = customer.secured + customer.exposed + customer.airgap
  const pct = (n: number) => (n / total) * 100
  const status = custStatus(customer)
  const slug = custSlug(customer.name)

  return (
    <article className="cust-row cursor-pointer" onClick={() => navigate(`/customer/${slug}`)}>
      <div className="flex items-center gap-3 min-w-0">
        <div className="cust-avatar" style={{ background: custAvatarBg(customer.name) }}>{custInitials(customer.name)}</div>
        <div className="min-w-0">
          <div className="text-sm font-semibold truncate">{customer.name}</div>
          <div className="text-[10px] text-[var(--text-lo)]">{customer.tier}</div>
        </div>
      </div>

      <div><span className="pill pill-neutral">{customer.region}</span></div>

      <div className="text-right">
        <div className="font-display font-bold text-lg tabular-nums">{fmtInt(customer.fws)}</div>
        <div className="text-[10px] text-[var(--text-lo)]">firewalls</div>
      </div>

      <div>
        <div className="cust-bar">
          <div className="seg" style={{ width: `${pct(customer.secured)}%`, background: 'var(--state-ok)' }} title={`Secured: ${fmtInt(customer.secured)}`} />
          <div className="seg" style={{ width: `${pct(customer.exposed)}%`, background: 'var(--coral)' }} title={`Exposed: ${fmtInt(customer.exposed)}`} />
          <div className="seg" style={{ width: `${pct(customer.airgap)}%`, background: 'var(--amber)' }} title={`Air-gapped: ${fmtInt(customer.airgap)}`} />
        </div>
        <div className="mt-1.5 flex items-center gap-3 text-[10px] text-[var(--text-lo)] font-mono flex-wrap">
          <span><span style={{ color: 'var(--state-ok)' }}>●</span> {fmtInt(customer.secured)}</span>
          <span><span style={{ color: 'var(--coral)' }}>●</span> {fmtInt(customer.exposed)} ({pct(customer.exposed).toFixed(1)}%)</span>
          <span><span style={{ color: 'var(--amber)' }}>●</span> {fmtInt(customer.airgap)}</span>
        </div>
      </div>

      <div className="text-right">
        <div className={`font-display font-bold text-lg tabular-nums ${customer.threats > 0 ? 'text-[var(--coral)]' : 'text-[var(--text-lo)]'}`}>{customer.threats}</div>
        <div className="text-[10px] text-[var(--text-lo)]">open</div>
      </div>

      <div className="text-right flex items-center justify-end gap-2">
        <span className={`pill ${status.cls}`}>{status.label}</span>
        <ChevronRight className="w-4 h-4 text-[var(--text-lo)]" />
      </div>
    </article>
  )
}
