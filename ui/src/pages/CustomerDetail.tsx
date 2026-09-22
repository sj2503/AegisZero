import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { AlertTriangle, ArrowLeft, Briefcase, Cable, Check, Eye, Globe, Hash, Server, Siren } from 'lucide-react'
import { useAsync } from '@/hooks/useAsync'
import { useDrillModal } from '@/features/modal/DrillModalContext'
import { buildFirewallDetailConfig } from '@/features/modal/drillBuilders'
import { consoleApi } from '@/services/consoleApi'
import { custAvatarBg, custInitials, custStatus, fmtInt } from '@/lib/format'
import type { CveDetail, Customer, FirewallRecord, FirewallStatus } from '@/types/domain'

type FwFilter = 'all' | FirewallStatus

const FILTERS: { id: FwFilter; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'threat', label: 'Threats' },
  { id: 'exposed', label: 'Exposed' },
  { id: 'secured', label: 'Secured' },
  { id: 'airgap', label: 'Air-gapped' },
]

const FW_STATUS_PILL: Record<FirewallStatus, { cls: string; label: string; icon: typeof Siren }> = {
  threat: { cls: 'pill-crit', label: 'THREAT', icon: Siren },
  exposed: { cls: 'pill-high', label: 'EXPOSED', icon: AlertTriangle },
  secured: { cls: 'pill-ok', label: 'SECURED', icon: Check },
  airgap: { cls: 'pill-warn', label: 'AIR-GAP', icon: Cable },
}

export function CustomerDetail() {
  const { slug } = useParams<{ slug: string }>()
  const navigate = useNavigate()
  const { open, close } = useDrillModal()

  const { data: customer, loading: custLoading } = useAsync<Customer | null>(() => consoleApi.getCustomer(slug ?? ''), [slug])
  const { data: firewalls, loading: fwLoading } = useAsync<FirewallRecord[]>(() => consoleApi.getFirewalls(slug ?? ''), [slug])
  const { data: allCves } = useAsync<CveDetail[]>(() => consoleApi.getCves())

  const [filter, setFilter] = useState<FwFilter>('all')
  useEffect(() => setFilter('all'), [slug])

  useEffect(() => {
    if (!custLoading && customer === null) navigate('/threats', { replace: true })
  }, [custLoading, customer, navigate])

  const rows = useMemo(() => (firewalls ?? []).filter((r) => filter === 'all' || r.status === filter), [firewalls, filter])
  const status = customer ? custStatus(customer) : null
  const total = customer ? customer.secured + customer.exposed + customer.airgap : 0

  const openFwDetail = (fw: FirewallRecord) => {
    if (!customer || !allCves) return
    open(buildFirewallDetailConfig(fw, customer, allCves, navigate, close))
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3 text-sm">
        <Link to="/threats" className="text-[var(--text-lo)] hover:text-[var(--text-hi)] flex items-center gap-1.5">
          <ArrowLeft className="w-4 h-4" /> Threat Queue
        </Link>
        <span className="text-[var(--text-mute)]">/</span>
        <span className="text-[var(--text-hi)] font-medium">{customer?.name ?? '—'}</span>
      </div>

      <article className="card card-glow p-6">
        {custLoading || !customer || !status ? (
          <div className="skeleton h-24 w-full rounded-xl" />
        ) : (
          <div className="flex items-start justify-between gap-6 flex-wrap">
            <div className="flex items-center gap-4">
              <div className="cust-avatar" style={{ width: 56, height: 56, fontSize: 20, background: custAvatarBg(customer.name) }}>
                {custInitials(customer.name)}
              </div>
              <div>
                <div className="flex items-center gap-2 mb-1">
                  <h2 className="font-display font-bold text-2xl leading-tight">{customer.name}</h2>
                  <span className={`pill ${status.cls}`}>{status.label}</span>
                </div>
                <div className="text-sm text-[var(--text-lo)] flex items-center gap-3 flex-wrap">
                  <span className="flex items-center gap-1.5"><Globe className="w-3.5 h-3.5" />{customer.region}</span>
                  <span className="flex items-center gap-1.5"><Briefcase className="w-3.5 h-3.5" />{customer.tier}</span>
                  <span className="flex items-center gap-1.5"><Hash className="w-3.5 h-3.5" />tenant-{slug}</span>
                </div>
              </div>
            </div>
            <div className="grid grid-cols-4 gap-3 flex-1" style={{ minWidth: 420, maxWidth: 720 }}>
              <div className="p-3 rounded-xl bg-[var(--bg-2)]">
                <div className="text-[10px] uppercase text-[var(--text-lo)] font-semibold">Total FWs</div>
                <div className="font-display font-bold text-xl mt-1 tabular-nums">{fmtInt(customer.fws)}</div>
              </div>
              <div className="p-3 rounded-xl bg-[var(--bg-2)]">
                <div className="text-[10px] uppercase text-[var(--text-lo)] font-semibold">Secured</div>
                <div className="font-display font-bold text-xl mt-1 tabular-nums text-[var(--state-ok)]">{fmtInt(customer.secured)}</div>
              </div>
              <div className="p-3 rounded-xl bg-[var(--bg-2)]">
                <div className="text-[10px] uppercase text-[var(--text-lo)] font-semibold">Exposed</div>
                <div className="font-display font-bold text-xl mt-1 tabular-nums text-[var(--coral)]">{fmtInt(customer.exposed)}</div>
                <div className="text-[10px] text-[var(--text-lo)]">{((customer.exposed / total) * 100).toFixed(1)}%</div>
              </div>
              <div className="p-3 rounded-xl bg-[var(--bg-2)]">
                <div className="text-[10px] uppercase text-[var(--text-lo)] font-semibold">Open threats</div>
                <div className={`font-display font-bold text-xl mt-1 tabular-nums ${customer.threats > 0 ? 'text-[var(--coral)]' : ''}`}>{customer.threats}</div>
              </div>
            </div>
          </div>
        )}
      </article>

      <article className="card card-glow overflow-hidden">
        <header className="flex items-start justify-between p-6 pb-3 flex-wrap gap-3">
          <div>
            <h2 className="font-display text-lg font-bold flex items-center gap-2">
              <Server className="w-5 h-5 text-[var(--primary-2)]" /> Firewall Inventory
            </h2>
            <p className="text-xs text-[var(--text-lo)] mt-0.5">
              {fwLoading || !firewalls
                ? 'Loading…'
                : `Showing ${rows.length} of ${customer ? fmtInt(customer.fws) : '—'} firewalls · sample view · filter: ${filter}`}
            </p>
          </div>
          <div className="flex items-center gap-2 text-xs flex-wrap">
            {FILTERS.map((f) => (
              <button
                key={f.id}
                type="button"
                className="btn-action"
                style={filter === f.id ? { background: 'rgba(139,92,246,.18)', color: 'var(--primary-2)', borderColor: 'rgba(139,92,246,.4)' } : undefined}
                onClick={() => setFilter(f.id)}
              >
                {f.label}
              </button>
            ))}
          </div>
        </header>
        <div className="overflow-auto max-h-[640px]">
          <table className="data">
            <thead>
              <tr>
                <th>Serial</th><th>Hostname</th><th>Model</th><th>Site</th><th>PAN-OS</th>
                <th>CVE exposure</th><th>Last check-in</th><th>Status</th><th className="text-right">Actions</th>
              </tr>
            </thead>
            <tbody>
              {fwLoading || !firewalls ? (
                <tr><td colSpan={9} className="text-center text-[var(--text-lo)] py-8">Loading firewalls…</td></tr>
              ) : rows.length === 0 ? (
                <tr><td colSpan={9} className="text-center text-[var(--text-lo)] py-8">No firewalls in this filter</td></tr>
              ) : (
                rows.map((r) => {
                  const s = FW_STATUS_PILL[r.status]
                  const StatusIcon = s.icon
                  return (
                    <tr key={r.serial}>
                      <td className="mono">{r.serial}</td>
                      <td>
                        {r.host}
                        {r.status === 'threat' && r.reason && (
                          <div className="text-[10px] text-[var(--coral)] mt-0.5 flex items-center gap-1">
                            <AlertTriangle className="w-3 h-3" /> {r.reason}
                          </div>
                        )}
                      </td>
                      <td className="mono text-[var(--text-lo)]">{r.model}</td>
                      <td>{r.site}</td>
                      <td className="mono">{r.version}</td>
                      <td>
                        {r.cves.length === 0 ? (
                          <span className="text-[var(--text-mute)] font-mono text-xs">—</span>
                        ) : (
                          <div className="flex gap-1 flex-wrap">
                            {r.cves.map((cv) => (
                              <Link key={cv.id} to={`/cve/${cv.id}`} className={`pill pill-${cv.sev === 'critical' ? 'crit' : 'high'}`} style={{ padding: '.1rem .45rem', fontSize: 10 }}>
                                {cv.id.slice(4)}
                              </Link>
                            ))}
                          </div>
                        )}
                      </td>
                      <td className="mono text-[var(--text-lo)]">{r.lastCheckIn}</td>
                      <td>
                        <span className={`pill ${s.cls}`}>
                          <StatusIcon className="w-3 h-3" /> {s.label}
                        </span>
                      </td>
                      <td className="text-right">
                        <button type="button" className="btn-action" onClick={() => openFwDetail(r)}>
                          <Eye className="w-3.5 h-3.5" /> Details
                        </button>
                      </td>
                    </tr>
                  )
                })
              )}
            </tbody>
          </table>
        </div>
      </article>
    </div>
  )
}
