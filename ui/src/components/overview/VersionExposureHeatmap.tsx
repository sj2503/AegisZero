import { Fragment } from 'react'
import { useNavigate } from 'react-router-dom'
import { useDrillModal } from '@/features/modal/DrillModalContext'
import { buildVersionDrillConfig } from '@/features/modal/drillBuilders'
import { consoleApi } from '@/services/consoleApi'
import type { Customer, VersionHeatCell } from '@/types/domain'

const VERSIONS = ['11.1.0', '11.0.2', '11.0.1', '10.2.x']

export function VersionExposureHeatmap({ cells, loading }: { cells: VersionHeatCell[] | null; loading: boolean }) {
  const navigate = useNavigate()
  const { open, close } = useDrillModal()

  const cellFor = (version: string, sev: VersionHeatCell['sev']) => cells?.find((c) => c.version === version && c.sev === sev)

  const openCell = async (cell: VersionHeatCell) => {
    const customers: Customer[] = await consoleApi.getCustomers()
    open(buildVersionDrillConfig(cell.version, cell.sev, cell.count, customers, navigate, close))
  }

  return (
    <article className="card card-glow col-span-12 xl:col-span-5 p-6">
      <header className="flex items-start justify-between mb-4">
        <div>
          <h2 className="font-display text-lg font-bold">Version Exposure</h2>
          <p className="text-xs text-[var(--text-lo)] mt-0.5">PAN-OS version × severity — devices in scope</p>
        </div>
      </header>

      {loading || !cells ? (
        <div className="skeleton h-48 rounded-xl" />
      ) : (
        <div className="grid gap-1.5" style={{ gridTemplateColumns: '80px repeat(4,1fr)', fontSize: 11 }} title="Click any cell for customer-wise breakdown">
          <div />
          <div className="text-center text-[var(--coral)] font-semibold">Crit</div>
          <div className="text-center text-[var(--sev-high)] font-semibold">High</div>
          <div className="text-center text-[var(--amber)] font-semibold">Med</div>
          <div className="text-center text-[var(--cyan)] font-semibold">Low</div>

          {VERSIONS.map((version) => (
            <Fragment key={version}>
              <div className="font-mono text-[var(--text-lo)] flex items-center">{version}</div>
              {(['critical', 'high', 'medium', 'low'] as const).map((sev) => {
                const cell = cellFor(version, sev)
                if (!cell) return <div key={`${version}-${sev}`} />
                return (
                  <div
                    key={`${version}-${sev}`}
                    className="heat-cell cursor-pointer"
                    style={{ background: cell.bg, color: cell.textOnDark ? '#fff' : undefined }}
                    onClick={() => openCell(cell)}
                  >
                    {cell.count.toLocaleString()}
                  </div>
                )
              })}
            </Fragment>
          ))}
        </div>
      )}
    </article>
  )
}
