import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Radio } from 'lucide-react'
import { useAsync } from '@/hooks/useAsync'
import { useEffectiveCves } from '@/hooks/useEffectiveCves'
import { useDrillModal } from '@/features/modal/DrillModalContext'
import { buildFleetDrillConfig } from '@/features/modal/drillBuilders'
import { consoleApi } from '@/services/consoleApi'
import { deriveKpisFromCves } from '@/lib/format'
import { PerimeterHero } from '@/components/overview/PerimeterHero'
import { CveFlashcards } from '@/components/overview/CveFlashcards'
import { FleetRemediationRows } from '@/components/overview/FleetRemediationRows'
import { LivePipelineCard } from '@/components/pipeline/LivePipelineCard'
import { SeverityDonut } from '@/components/charts/SeverityDonut'
import { IncidentTrendLine } from '@/components/charts/IncidentTrendLine'
import { VersionExposureHeatmap } from '@/components/overview/VersionExposureHeatmap'
import type { Customer, FleetTotals } from '@/types/domain'

export function Overview() {
  const navigate = useNavigate()
  const { open, close } = useDrillModal()

  const { cves, loading, liveEnabled, liveCveId, liveState, startRun, resetRun } = useEffectiveCves()
  const kpis = cves ? deriveKpisFromCves(cves) : null

  const mix = useAsync(() => consoleApi.getSeverityMix())
  const trend = useAsync(() => consoleApi.getIncidentTrend())
  const heatmap = useAsync(() => consoleApi.getVersionExposure())

  const [flashcardsOpen, setFlashcardsOpen] = useState(false)
  const [runBusy, setRunBusy] = useState(false)

  const openFleetDrill = async (kind: 'exposed' | 'patched') => {
    const [customers, totals]: [Customer[], FleetTotals] = await Promise.all([consoleApi.getCustomers(), consoleApi.getFleetTotals()])
    open(buildFleetDrillConfig(kind, customers, totals, navigate, close))
  }

  const handleStart = async () => {
    setRunBusy(true)
    try {
      await startRun()
    } finally {
      setRunBusy(false)
    }
  }

  const handleReset = async () => {
    setRunBusy(true)
    try {
      await resetRun()
    } finally {
      setRunBusy(false)
    }
  }

  return (
    <div className="space-y-6">
      {liveEnabled && (
        <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-2)]/60 px-4 py-2 text-xs text-[var(--text-lo)] flex items-center gap-2">
          <Radio className="w-3.5 h-3.5 shrink-0" style={{ color: 'var(--state-ok)' }} />
          <span>
            Live pipeline connected.{' '}
            {liveCveId ? (
              <>
                <span className="text-[var(--text-hi)] font-mono">{liveCveId}</span> is a real backend run, merged in alongside the 4
                illustrative CVEs below.
              </>
            ) : (
              'Click Run below to start a live remediation run.'
            )}{' '}
            Customers, severity mix, incident trend and version exposure have no backend source and stay illustrative.
          </span>
        </div>
      )}

      {liveEnabled && <LivePipelineCard live={liveState} onStart={handleStart} onReset={handleReset} busy={runBusy} />}

      <PerimeterHero
        kpis={kpis}
        cves={cves}
        flashcardsOpen={flashcardsOpen}
        onToggleFlashcards={() => setFlashcardsOpen((o) => !o)}
        onDrillExposed={() => void openFleetDrill('exposed')}
        onDrillPatched={() => void openFleetDrill('patched')}
      />

      {flashcardsOpen && (
        <div>
          <div className="flex items-baseline justify-between mb-3">
            <div>
              <h2 className="font-display text-lg font-bold">Active CVE Tracking</h2>
              <p className="text-xs text-[var(--text-lo)]">Click any card to open its full pipeline detail</p>
            </div>
            <div className="flex items-center gap-3 text-[11px] text-[var(--text-lo)] flex-wrap">
              <div className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full" style={{ background: 'var(--state-ok)' }} /> Done</div>
              <div className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full" style={{ background: 'var(--primary)' }} /> Active</div>
              <div className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full" style={{ background: 'var(--amber)' }} /> Attention</div>
              <div className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full" style={{ background: 'var(--coral)' }} /> Failed</div>
              <div className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full" style={{ background: 'var(--border-hi)' }} /> Pending</div>
            </div>
          </div>
          <CveFlashcards cves={cves} loading={loading} />
        </div>
      )}

      <div className="grid grid-cols-12 gap-4">
        <FleetRemediationRows cves={cves} loading={loading} />
        <SeverityDonut mix={mix.data} loading={mix.loading} />
      </div>

      <div className="grid grid-cols-12 gap-4">
        <IncidentTrendLine trend={trend.data} loading={trend.loading} />
        <VersionExposureHeatmap cells={heatmap.data} loading={heatmap.loading} />
      </div>
    </div>
  )
}
