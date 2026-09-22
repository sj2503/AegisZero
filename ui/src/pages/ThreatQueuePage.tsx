import { useMemo, useState } from 'react'
import { Building2, Download, Server } from 'lucide-react'
import { useAsync } from '@/hooks/useAsync'
import { useToast } from '@/features/toast/ToastContext'
import { consoleApi } from '@/services/consoleApi'
import { CustomerRow } from '@/components/customers/CustomerRow'
import { DEFAULT_FILTERS, FilterPopover } from '@/components/customers/FilterPopover'
import { custStatus, fmtInt } from '@/lib/format'
import { downloadCsv } from '@/lib/csv'
import type { CustomerFilters } from '@/components/customers/FilterPopover'
import type { Customer, FleetTotals } from '@/types/domain'

function applyFilters(customers: Customer[], f: CustomerFilters): Customer[] {
  return customers.filter((c) => {
    if (f.region !== 'all' && c.region !== f.region) return false
    if (f.tier !== 'all' && c.tier !== f.tier) return false
    if (f.status !== 'all' && custStatus(c).label !== f.status) return false
    return true
  })
}

export function ThreatQueuePage() {
  const { toast } = useToast()
  const customers = useAsync<Customer[]>(() => consoleApi.getCustomers())
  const totals = useAsync<FleetTotals>(() => consoleApi.getFleetTotals())
  const [filters, setFilters] = useState<CustomerFilters>(DEFAULT_FILTERS)

  const filtered = useMemo(() => (customers.data ? applyFilters(customers.data, filters) : []), [customers.data, filters])

  const exportCsv = () => {
    const rows = filtered.map((c) => [
      `"${c.name}"`,
      c.region,
      c.tier,
      c.fws,
      c.secured,
      c.exposed,
      c.airgap,
      c.threats,
      custStatus(c).label,
    ])
    const ts = new Date().toISOString().slice(0, 10)
    downloadCsv(`aegis-customers-${ts}.csv`, ['Customer', 'Region', 'Tier', 'Firewalls', 'Secured', 'Exposed', 'Air-gapped', 'Threats', 'Status'], rows)
    toast({ kind: 'ok', title: 'Export complete', message: `${filtered.length} rows · aegis-customers-${ts}.csv` })
  }

  return (
    <div className="space-y-6">
      <article className="card card-glow p-6">
        <header className="flex items-start justify-between mb-5 flex-wrap gap-3">
          <div className="flex items-center gap-3">
            <div
              className="w-11 h-11 rounded-xl flex items-center justify-center"
              style={{ background: 'linear-gradient(135deg,rgba(139,92,246,.25),rgba(34,211,238,.15))', border: '1px solid rgba(139,92,246,.35)' }}
            >
              <Server className="w-5 h-5 text-[var(--primary-2)]" />
            </div>
            <div>
              <h2 className="font-display text-lg font-bold">Fleet Inventory</h2>
              <p className="text-xs text-[var(--text-lo)] mt-0.5">
                {totals.data ? fmtInt(totals.data.totalDevices) : '—'} devices registered across 3 Panoramas · updated 2m ago
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2 text-xs">
            <FilterPopover filters={filters} onChange={setFilters} />
            <button type="button" className="btn-action" onClick={exportCsv}>
              <Download className="w-3 h-3" /> Export
            </button>
          </div>
        </header>

        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <div className="p-4 rounded-xl bg-[var(--bg-2)] border border-[var(--border)]">
            <div className="text-[10px] uppercase text-[var(--text-lo)] font-semibold">Total devices</div>
            <div className="font-display font-bold text-2xl mt-1 tabular-nums">{totals.data ? fmtInt(totals.data.totalDevices) : '—'}</div>
            <div className="text-[11px] text-[var(--text-lo)] mt-1">across all customers</div>
          </div>
          <div className="p-4 rounded-xl bg-[var(--bg-2)] border border-[var(--border)]">
            <div className="text-[10px] uppercase text-[var(--text-lo)] font-semibold">Reachable via MCP</div>
            <div className="font-display font-bold text-2xl mt-1 tabular-nums text-[var(--state-ok)]">
              {totals.data ? fmtInt(totals.data.reachableViaMcp) : '—'}
            </div>
            <div className="text-[11px] text-[var(--text-lo)] mt-1">
              {totals.data ? `${((totals.data.reachableViaMcp / totals.data.totalDevices) * 100).toFixed(1)}% of fleet` : ''}
            </div>
          </div>
          <div className="p-4 rounded-xl bg-[var(--bg-2)] border border-[var(--border)]">
            <div className="text-[10px] uppercase text-[var(--text-lo)] font-semibold">Air-gapped</div>
            <div className="font-display font-bold text-2xl mt-1 tabular-nums text-[var(--amber)]">{totals.data ? fmtInt(totals.data.airGapped) : '—'}</div>
            <div className="text-[11px] text-[var(--text-lo)] mt-1">manual push required</div>
          </div>
          <div className="p-4 rounded-xl bg-[var(--bg-2)] border" style={{ borderColor: 'rgba(244,63,94,.4)', background: 'rgba(244,63,94,.06)' }}>
            <div className="text-[10px] uppercase text-[var(--coral)] font-semibold">Currently exposed</div>
            <div className="font-display font-bold text-2xl mt-1 tabular-nums text-[var(--coral)]">{totals.data ? fmtInt(totals.data.exposedDevices) : '—'}</div>
            <div className="text-[11px] text-[var(--text-lo)] mt-1">unpatched · 4 active CVEs</div>
          </div>
        </div>
      </article>

      <article className="card card-glow p-6">
        <header className="flex items-start justify-between mb-5 flex-wrap gap-3">
          <div className="flex items-center gap-3">
            <div
              className="w-11 h-11 rounded-xl flex items-center justify-center"
              style={{ background: 'linear-gradient(135deg,rgba(34,211,238,.25),rgba(139,92,246,.15))', border: '1px solid rgba(34,211,238,.35)' }}
            >
              <Building2 className="w-5 h-5 text-[var(--cyan)]" />
            </div>
            <div>
              <h2 className="font-display text-lg font-bold">Customer Inventory</h2>
              <p className="text-xs text-[var(--text-lo)] mt-0.5">Firewalls per customer with current exposure and open threat items · top 9 by volume</p>
            </div>
          </div>
          <div className="flex items-center gap-3 text-[11px]">
            <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-sm" style={{ background: 'var(--state-ok)' }} /> Secured</span>
            <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-sm" style={{ background: 'var(--coral)' }} /> Exposed</span>
            <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-sm" style={{ background: 'var(--amber)' }} /> Air-gapped</span>
          </div>
        </header>

        <div
          className="grid gap-3 mb-2 px-4 text-[10px] uppercase tracking-widest text-[var(--text-lo)] font-semibold"
          style={{ gridTemplateColumns: '220px 90px 100px 1fr 90px 140px' }}
        >
          <div>Customer</div>
          <div>Region</div>
          <div className="text-right">Firewalls</div>
          <div>Secured / Exposed / Air-gap</div>
          <div className="text-right">Threats</div>
          <div className="text-right">Status</div>
        </div>

        <div className="space-y-2">
          {customers.loading || !customers.data
            ? [0, 1, 2].map((i) => <div key={i} className="skeleton h-16 rounded-xl" />)
            : filtered.length === 0
              ? <div className="p-6 text-center text-[var(--text-lo)] text-sm">No customers match current filters.</div>
              : filtered.map((c) => <CustomerRow key={c.name} customer={c} />)}
        </div>
      </article>
    </div>
  )
}
