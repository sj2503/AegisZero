import { useRef, useState } from 'react'
import { Filter, X } from 'lucide-react'
import { useOnClickOutside } from '@/hooks/useOnClickOutside'
import type { CustomerStatusLabel, CustomerTier, Region } from '@/types/domain'

export interface CustomerFilters {
  region: 'all' | Region
  tier: 'all' | CustomerTier
  status: 'all' | CustomerStatusLabel
}

export const DEFAULT_FILTERS: CustomerFilters = { region: 'all', tier: 'all', status: 'all' }

const REGIONS: CustomerFilters['region'][] = ['all', 'AMER', 'EMEA', 'APAC']
const TIERS: CustomerFilters['tier'][] = ['all', 'Enterprise', 'Commercial']
const STATUSES: { value: CustomerFilters['status']; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'CRITICAL', label: 'Crit' },
  { value: 'AT RISK', label: 'Risk' },
  { value: 'HEALTHY', label: 'OK' },
]

function activeCount(f: CustomerFilters): number {
  return (Object.keys(f) as (keyof CustomerFilters)[]).filter((k) => f[k] !== 'all').length
}

export function FilterPopover({ filters, onChange }: { filters: CustomerFilters; onChange: (f: CustomerFilters) => void }) {
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  useOnClickOutside(ref, () => setOpen(false), open)

  const count = activeCount(filters)

  const groupButton = (label: string, active: boolean, onClick: () => void) => (
    <button
      key={label}
      type="button"
      className="btn-action justify-center"
      style={active ? { background: 'rgba(139,92,246,.18)', color: 'var(--primary-2)', borderColor: 'rgba(139,92,246,.4)' } : undefined}
      onClick={onClick}
    >
      {label}
    </button>
  )

  return (
    <div className="relative" ref={ref}>
      <button type="button" className="btn-action" onClick={() => setOpen((o) => !o)}>
        <Filter className="w-3 h-3" /> Filter {count > 0 && <span className="text-[var(--primary-2)]"> · {count}</span>}
      </button>

      {open && (
        <div
          className="absolute right-0 top-full mt-2 z-40 w-64 p-4 rounded-xl border border-[var(--border-hi)] backdrop-blur"
          style={{ background: 'linear-gradient(180deg,rgba(28,33,68,.98),rgba(20,25,53,.98))', boxShadow: '0 20px 60px rgba(0,0,0,.5)' }}
        >
          <div className="text-[10px] uppercase tracking-widest text-[var(--text-lo)] font-semibold mb-2">Region</div>
          <div className="grid grid-cols-4 gap-1 mb-3">
            {REGIONS.map((r) => groupButton(r === 'all' ? 'All' : r, filters.region === r, () => onChange({ ...filters, region: r })))}
          </div>
          <div className="text-[10px] uppercase tracking-widest text-[var(--text-lo)] font-semibold mb-2">Tier</div>
          <div className="grid grid-cols-3 gap-1 mb-3">
            {TIERS.map((t) => groupButton(t === 'all' ? 'All' : t, filters.tier === t, () => onChange({ ...filters, tier: t })))}
          </div>
          <div className="text-[10px] uppercase tracking-widest text-[var(--text-lo)] font-semibold mb-2">Status</div>
          <div className="grid grid-cols-4 gap-1 mb-3">
            {STATUSES.map(({ value, label }) => groupButton(label, filters.status === value, () => onChange({ ...filters, status: value })))}
          </div>
          <button type="button" className="btn-action w-full justify-center" onClick={() => onChange(DEFAULT_FILTERS)}>
            <X className="w-3 h-3" /> Clear all
          </button>
        </div>
      )}
    </div>
  )
}
