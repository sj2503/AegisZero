/**
 * Builders for the three "click something → see a customer/CVE breakdown"
 * drill-downs (KPI tiles, severity donut segments/legend, version heatmap
 * cells). Each returns a ready-to-open `DrillModalConfig`.
 */
import { ArrowRight, Check, MoreHorizontal } from 'lucide-react'
import { custAvatarBg, custInitials, custSlug, fmtInt, seedFromString, seeded, sevColor, sevPillLabel } from '@/lib/format'
import { getIcon } from '@/lib/icons'
import { STAGE_META } from '@/lib/stages'
import type { DrillModalConfig } from './DrillModalContext'
import type {
  CveDetail,
  CveHistoryEntry,
  CveStages,
  Customer,
  DrillHeaderCols,
  FirewallRecord,
  FleetTotals,
} from '@/types/domain'
import type { Severity } from '@/types/console'

const CUSTOMER_HEADER: DrillHeaderCols = {
  template: '200px 1fr 100px 80px',
  cells: [{ label: 'Customer' }, { label: 'Distribution' }, { label: 'Devices', align: 'right' }, { label: '% of total', align: 'right' }],
}

interface BdRowProps {
  avatarText: string
  avatarBg: string
  title: string
  subtitle: string
  barPct: number
  barColor: string
  count: number
  pct: string
  onClick?: () => void
  muted?: boolean
}

function BdRow({ avatarText, avatarBg, title, subtitle, barPct, barColor, count, pct, onClick, muted }: BdRowProps) {
  return (
    <div className="bd-row" style={onClick ? undefined : { opacity: 0.7, cursor: 'default' }} onClick={onClick}>
      <div className="flex items-center gap-2.5 min-w-0">
        {muted ? (
          <div className="w-7 h-7 rounded-lg bg-[var(--bg-2)] border border-dashed border-[var(--border-hi)] flex items-center justify-center text-[var(--text-lo)]">
            <MoreHorizontal className="w-3.5 h-3.5" />
          </div>
        ) : (
          <div className="cust-avatar" style={{ width: 28, height: 28, fontSize: 11, background: avatarBg }}>
            {avatarText}
          </div>
        )}
        <div className="min-w-0">
          <div className={muted ? 'text-sm font-semibold truncate text-[var(--text-lo)]' : 'text-sm font-semibold truncate'}>{title}</div>
          <div className={muted ? 'text-[10px] text-[var(--text-mute)]' : 'text-[10px] text-[var(--text-lo)]'}>{subtitle}</div>
        </div>
      </div>
      <div className="bd-bar">
        <div className="fill" style={{ width: `${barPct}%`, background: barColor, opacity: muted ? 0.5 : 1 }} />
      </div>
      <div className={muted ? 'bd-count text-[var(--text-lo)]' : 'bd-count'}>{fmtInt(count)}</div>
      <div className="bd-pct">{pct}</div>
    </div>
  )
}

/** KPI-tile drill-down: exposed or patched devices, broken out by customer. */
export function buildFleetDrillConfig(
  kind: 'exposed' | 'patched',
  customers: Customer[],
  totals: FleetTotals,
  navigate: (path: string) => void,
  close: () => void,
): DrillModalConfig {
  const cfg =
    kind === 'exposed'
      ? {
          title: 'Exposed Devices by Customer',
          subtitle: `${fmtInt(totals.exposedDevices)} devices with an unpatched active CVE`,
          icon: 'server-crash',
          iconColor: 'var(--coral)',
          iconBg: 'rgba(244,63,94,.15)',
          total: totals.exposedDevices,
          barColor: 'var(--coral)',
          dataKey: 'exposed' as const,
          otherCustomers: totals.otherCustomersExposed,
        }
      : {
          title: 'Auto Patched Devices by Customer',
          subtitle: `${fmtInt(totals.autoPatched)} devices secured by AegisZero across active CVEs`,
          icon: 'shield-check',
          iconColor: 'var(--state-ok)',
          iconBg: 'rgba(74,222,128,.15)',
          total: totals.autoPatched,
          barColor: 'var(--state-ok)',
          dataKey: 'secured' as const,
          otherCustomers: totals.otherCustomersPatched,
        }

  const sorted = [...customers].sort((a, b) => b[cfg.dataKey] - a[cfg.dataKey])
  const shownSum = sorted.reduce((s, c) => s + c[cfg.dataKey], 0)
  const otherCount = Math.max(0, cfg.total - shownSum)
  const maxVal = Math.max(sorted[0]?.[cfg.dataKey] ?? 0, otherCount)

  const go = (slug: string) => {
    close()
    navigate(`/customer/${slug}`)
  }

  return {
    title: cfg.title,
    subtitle: cfg.subtitle,
    icon: cfg.icon,
    iconColor: cfg.iconColor,
    iconBg: cfg.iconBg,
    headerCols: CUSTOMER_HEADER,
    body: (
      <>
        {sorted.map((c) => {
          const val = c[cfg.dataKey]
          const slug = custSlug(c.name)
          return (
            <BdRow
              key={slug}
              avatarText={custInitials(c.name)}
              avatarBg={custAvatarBg(c.name)}
              title={c.name}
              subtitle={`${c.region} · ${c.tier}`}
              barPct={(val / maxVal) * 100}
              barColor={cfg.barColor}
              count={val}
              pct={`${((val / cfg.total) * 100).toFixed(1)}%`}
              onClick={() => go(slug)}
            />
          )
        })}
        {otherCount > 0 && (
          <BdRow
            avatarText=""
            avatarBg=""
            title={`Other ${cfg.otherCustomers} customers`}
            subtitle="long tail · not shown in top view"
            barPct={(otherCount / maxVal) * 100}
            barColor={cfg.barColor}
            count={otherCount}
            pct={`${((otherCount / cfg.total) * 100).toFixed(1)}%`}
            muted
          />
        )}
      </>
    ),
    footer: (
      <>
        <span>
          Total <span className="text-[var(--text-hi)] font-mono font-semibold">{fmtInt(cfg.total)}</span> across{' '}
          <span className="text-[var(--text-hi)] font-mono font-semibold">{customers.length + cfg.otherCustomers}</span> customers
        </span>
        <span className="text-[var(--text-mute)]">Click any row → open customer detail</span>
      </>
    ),
  }
}

const SEV_CFG: Record<Severity, { color: string; bg: string }> = {
  critical: { color: 'var(--coral)', bg: 'rgba(244,63,94,.15)' },
  high: { color: 'var(--sev-high)', bg: 'rgba(251,146,60,.15)' },
  medium: { color: 'var(--amber)', bg: 'rgba(251,191,36,.15)' },
  low: { color: 'var(--cyan)', bg: 'rgba(34,211,238,.15)' },
}
const SEV_MODAL_ICON: Record<Severity, string> = {
  critical: 'alert-octagon',
  high: 'alert-triangle',
  medium: 'circle',
  low: 'circle',
}

/** Version-heatmap-cell drill-down: proportional customer split, deterministic per cell. */
export function buildVersionDrillConfig(
  version: string,
  sev: Severity,
  total: number,
  customers: Customer[],
  navigate: (path: string) => void,
  close: () => void,
): DrillModalConfig {
  const cfg = SEV_CFG[sev]
  const rnd = seeded(seedFromString(version) + sev.length)
  const fleetSum = customers.reduce((s, c) => s + c.fws, 0)
  const shares = customers.map((c) => (c.fws / fleetSum) * (0.85 + rnd() * 0.3))
  const shareSum = shares.reduce((s, n) => s + n, 0)
  const normShares = shares.map((s) => s / shareSum)
  const counts = customers.map((_, i) => Math.max(1, Math.round(normShares[i] * total * 0.55)))
  const shownSum = counts.reduce((s, n) => s + n, 0)
  const otherCount = Math.max(0, total - shownSum)
  const otherCustomers = 118 + Math.floor(rnd() * 10)
  const sorted = customers.map((c, i) => ({ c, n: counts[i] })).sort((a, b) => b.n - a.n)
  const maxVal = Math.max(sorted[0]?.n ?? 0, otherCount)

  const go = (slug: string) => {
    close()
    navigate(`/customer/${slug}`)
  }

  return {
    title: `PAN-OS ${version} · ${sevPillLabel(sev)} exposure`,
    subtitle: `${fmtInt(total)} devices on ${version} carrying at least one ${sevPillLabel(sev)} CVE · by customer`,
    icon: 'server-crash',
    iconColor: cfg.color,
    iconBg: cfg.bg,
    headerCols: {
      template: '200px 1fr 100px 80px',
      cells: [{ label: 'Customer' }, { label: 'Distribution' }, { label: 'Devices', align: 'right' }, { label: '% of cell', align: 'right' }],
    },
    body: (
      <>
        {sorted.map(({ c, n }) => {
          const slug = custSlug(c.name)
          return (
            <BdRow
              key={slug}
              avatarText={custInitials(c.name)}
              avatarBg={custAvatarBg(c.name)}
              title={c.name}
              subtitle={`${c.region} · ${c.tier}`}
              barPct={(n / maxVal) * 100}
              barColor={cfg.color}
              count={n}
              pct={`${((n / total) * 100).toFixed(1)}%`}
              onClick={() => go(slug)}
            />
          )
        })}
        {otherCount > 0 && (
          <BdRow
            avatarText=""
            avatarBg=""
            title={`Other ${otherCustomers} customers`}
            subtitle="long tail"
            barPct={(otherCount / maxVal) * 100}
            barColor={cfg.color}
            count={otherCount}
            pct={`${((otherCount / total) * 100).toFixed(1)}%`}
            muted
          />
        )}
      </>
    ),
    footer: (
      <>
        <span>
          Total <span className="text-[var(--text-hi)] font-mono font-semibold">{fmtInt(total)}</span> devices ·{' '}
          <span className="text-[var(--text-hi)] font-mono font-semibold">{customers.length + otherCustomers}</span> customers
        </span>
        <span className="text-[var(--text-mute)]">Click any row → customer detail</span>
      </>
    ),
  }
}

/** Severity-donut drill-down: the 90-day CVE history for that band. */
export function buildSeverityDrillConfig(
  sev: Severity,
  history: CveHistoryEntry[],
  navigate: (path: string) => void,
  close: () => void,
): DrillModalConfig {
  const cfg = SEV_CFG[sev]
  const items = history.filter((c) => c.sev === sev)
  const active = items.filter((c) => c.status === 'active').length

  return {
    title: `${sevPillLabel(sev)} CVEs · last 90 days`,
    subtitle: `${items.length} total · ${active} active · ${items.length - active} secured`,
    icon: SEV_MODAL_ICON[sev],
    iconColor: cfg.color,
    iconBg: cfg.bg,
    headerCols: {
      template: '200px 1fr 100px 60px',
      cells: [{ label: 'CVE' }, { label: 'Title' }, { label: 'Status', align: 'right' }, { label: '', align: 'right' }],
    },
    body: (
      <>
        {items.map((c) => {
          const isActive = c.status === 'active'
          return (
            <div
              key={c.id}
              className="bd-row"
              style={isActive ? undefined : { cursor: 'default' }}
              onClick={
                isActive
                  ? () => {
                      close()
                      navigate(`/cve/${c.id}`)
                    }
                  : undefined
              }
            >
              <div className="min-w-0">
                <div className="font-mono text-xs font-bold" style={{ color: sevColor(c.sev) }}>
                  {c.id}
                </div>
                <div className="text-[11px] text-[var(--text-lo)]">{c.date}</div>
              </div>
              <div className="min-w-0">
                <div className={isActive ? 'text-sm font-semibold text-[var(--text-hi)] truncate' : 'text-sm text-[var(--text-hi)] truncate'}>
                  {c.title}
                </div>
                <div className="flex items-center gap-2 mt-0.5">
                  {c.kev && (
                    <span className="pill pill-warn" style={{ padding: '.05rem .35rem', fontSize: 9 }}>
                      KEV
                    </span>
                  )}
                  <span className="text-[10px] text-[var(--text-mute)]">CVSS {c.cvss}</span>
                </div>
              </div>
              <div className="text-right">
                {isActive ? (
                  <span className="pill pill-crit" style={{ padding: '.1rem .5rem', fontSize: 10 }}>
                    ACTIVE
                  </span>
                ) : (
                  <span className="pill pill-ok" style={{ padding: '.1rem .5rem', fontSize: 10 }}>
                    SECURED
                  </span>
                )}
              </div>
              <div className="text-right">
                {isActive ? (
                  <ArrowRight className="w-4 h-4 inline" style={{ color: 'var(--primary-2)' }} />
                ) : (
                  <Check className="w-4 h-4 inline" style={{ color: 'var(--text-mute)' }} />
                )}
              </div>
            </div>
          )
        })}
      </>
    ),
    footer: (
      <>
        <span>
          {items.length} CVE{items.length === 1 ? '' : 's'} in{' '}
          <span className="text-[var(--text-hi)] font-mono font-semibold">{sevPillLabel(sev)}</span> band
        </span>
        <span className="text-[var(--text-mute)]">Click any ACTIVE row → open pipeline</span>
      </>
    ),
  }
}

const FW_STATUS_META: Record<string, { label: string; cls: string; detail: string }> = {
  threat: { label: 'Threat · needs attention', cls: 'pill-crit', detail: 'This firewall triggered an event in the AegisZero pipeline that needs review.' },
  exposed: { label: 'Exposed · patch pending', cls: 'pill-high', detail: 'This firewall is running vulnerable code. A patch is scheduled or in flight.' },
  secured: { label: 'Secured', cls: 'pill-ok', detail: 'All impacted CVEs on this firewall have been patched and post-checks passed.' },
  airgap: { label: 'Air-gapped', cls: 'pill-warn', detail: 'Panorama cannot reach this device. Patches will be delivered via signed offline bundle.' },
}
const FW_STATUS_BG: Record<string, { bg: string; border: string }> = {
  threat: { bg: 'rgba(244,63,94,.08)', border: 'rgba(244,63,94,.3)' },
  exposed: { bg: 'rgba(251,146,60,.08)', border: 'rgba(251,146,60,.3)' },
  secured: { bg: 'rgba(74,222,128,.08)', border: 'rgba(74,222,128,.3)' },
  airgap: { bg: 'rgba(251,191,36,.08)', border: 'rgba(251,191,36,.3)' },
}

function MiniStageStrip({ stages, overallSecured }: { stages: CveStages; overallSecured: boolean }) {
  const nodes = STAGE_META.map(({ key, label, icon }, i) => {
    const s = stages[key]
    const done = overallSecured || s.status === 'done'
    const active = !overallSecured && s.status === 'active'
    const Icon = getIcon(icon)
    return (
      <div key={key} className="flex items-center gap-1" style={{ flex: 1 }}>
        <div className="flex flex-col items-center flex-1">
          <div
            className="w-8 h-8 rounded-full flex items-center justify-center border-2"
            style={{
              borderColor: done ? 'var(--state-ok)' : active ? 'var(--primary-2)' : 'var(--border)',
              background: done ? 'rgba(74,222,128,.15)' : active ? 'rgba(139,92,246,.12)' : 'var(--bg-2)',
              color: done ? 'var(--state-ok)' : active ? 'var(--primary-2)' : 'var(--text-mute)',
            }}
          >
            {done ? <Check className="w-3.5 h-3.5" /> : active ? <span className="w-2 h-2 rounded-full border-2 border-[var(--primary-2)] border-t-transparent spin" /> : <Icon className="w-3.5 h-3.5" />}
          </div>
          <div className={`text-[10px] mt-1 ${done || active ? 'text-[var(--text-hi)]' : 'text-[var(--text-mute)]'}`}>{label}</div>
        </div>
        {i < STAGE_META.length - 1 && <div className="h-px bg-[var(--border)] flex-shrink-0" style={{ width: 8, marginTop: -14 }} />}
      </div>
    )
  })
  return <div className="mt-3 flex items-center gap-1">{nodes}</div>
}

/** Firewall-detail drill-down: header status banner + per-CVE pipeline mini-strip. */
export function buildFirewallDetailConfig(
  fw: FirewallRecord,
  cust: Customer,
  allCves: CveDetail[],
  navigate: (path: string) => void,
  close: () => void,
): DrillModalConfig {
  const meta = FW_STATUS_META[fw.status]
  const bg = FW_STATUS_BG[fw.status]

  return {
    title: fw.host,
    subtitle: `${fw.serial} · ${fw.model} · ${fw.site} · PAN-OS ${fw.version} · ${cust.name}`,
    icon: 'server',
    iconColor: fw.status === 'secured' ? 'var(--cyan)' : fw.status === 'threat' ? 'var(--coral)' : 'var(--sev-high)',
    iconBg: fw.status === 'secured' ? 'rgba(74,222,128,.15)' : fw.status === 'threat' ? 'rgba(244,63,94,.15)' : 'rgba(251,146,60,.15)',
    headerCols: null,
    body: (
      <div className="p-3">
        <div className="p-4 rounded-xl mb-4" style={{ background: bg.bg, border: `1px solid ${bg.border}` }}>
          <div className="flex items-center gap-3">
            <span className={`pill ${meta.cls}`}>{meta.label}</span>
            <span className="text-xs text-[var(--text-lo)]">
              Last check-in <span className="font-mono text-[var(--text-hi)]">{fw.lastCheckIn}</span>
            </span>
          </div>
          <div className="text-xs text-[var(--text-hi)] mt-2 leading-relaxed">{meta.detail}</div>
        </div>

        <div className="text-[10px] uppercase tracking-widest text-[var(--text-lo)] font-semibold mb-2">
          CVE Exposure &amp; Pipeline Status
        </div>
        <div className="space-y-2">
          {fw.cves.length === 0 ? (
            <div className="p-4 rounded-xl bg-[var(--bg-2)] text-sm text-[var(--text-lo)] flex items-center gap-3">
              <Check className="w-5 h-5 text-[var(--state-ok)]" />
              No active CVE currently affects this firewall on PAN-OS {fw.version}.
            </div>
          ) : (
            fw.cves.map((ref) => {
              const full = allCves.find((c) => c.id === ref.id)
              if (!full) {
                return (
                  <div key={ref.id} className="p-4 rounded-xl bg-[var(--bg-2)] flex items-center gap-3">
                    <span className="pill pill-crit">{ref.id}</span>
                    <span className="text-sm text-[var(--text-hi)]">Historical CVE</span>
                  </div>
                )
              }
              const overallSecured = fw.status === 'secured'
              return (
                <div key={ref.id} className="p-4 rounded-xl bg-[var(--bg-2)]" style={{ borderLeft: `4px solid ${sevColor(ref.sev)}` }}>
                  <div className="flex items-start justify-between gap-2 mb-2">
                    <div>
                      <div className="flex items-center gap-2 mb-0.5">
                        <span
                          className="font-mono text-sm font-bold cursor-pointer"
                          style={{ color: sevColor(ref.sev) }}
                          onClick={() => {
                            close()
                            navigate(`/cve/${full.id}`)
                          }}
                        >
                          {full.id}
                        </span>
                        <span className={`pill pill-${ref.sev === 'critical' ? 'crit' : 'high'}`}>
                          {sevPillLabel(ref.sev)} · CVSS {full.cvss}
                        </span>
                        {full.kev && <span className="pill pill-warn">KEV</span>}
                      </div>
                      <div className="text-xs text-[var(--text-hi)]">{full.title}</div>
                    </div>
                    <span className={`pill ${overallSecured ? 'pill-ok' : fw.status === 'threat' ? 'pill-crit' : 'pill-high'}`}>
                      {overallSecured ? 'patched on this device' : fw.status === 'threat' ? fw.reason : 'patch pending'}
                    </span>
                  </div>
                  <MiniStageStrip stages={full.stages} overallSecured={overallSecured} />
                  {fw.status === 'threat' && fw.detail && (
                    <div className="mt-2 text-[11px] text-[var(--coral)] flex items-center gap-1.5">
                      <AlertTriangleIcon /> {fw.detail}
                    </div>
                  )}
                </div>
              )
            })
          )}
        </div>
      </div>
    ),
    footer: (
      <>
        <span>
          Firewall detail · <span className="text-[var(--text-hi)] font-mono font-semibold">{cust.name}</span>
        </span>
        <span className="text-[var(--text-mute)]">Click CVE ID → full pipeline</span>
      </>
    ),
  }
}

function AlertTriangleIcon() {
  const Icon = getIcon('alert-triangle')
  return <Icon className="w-3 h-3" />
}
