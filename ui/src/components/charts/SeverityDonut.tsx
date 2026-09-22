import { useMemo } from 'react'
import { Doughnut } from 'react-chartjs-2'
import type { ChartEvent, ChartOptions, TooltipItem, ActiveElement } from 'chart.js'
import { useNavigate } from 'react-router-dom'
import { CHART_COLORS, tooltipStyle } from './chartTheme'
import { useDrillModal } from '@/features/modal/DrillModalContext'
import { buildSeverityDrillConfig } from '@/features/modal/drillBuilders'
import { consoleApi } from '@/services/consoleApi'
import type { Severity } from '@/types/console'
import type { CveHistoryEntry, SeverityMix } from '@/types/domain'

const SEV_ORDER: Severity[] = ['critical', 'high', 'medium', 'low']
const SEV_LABELS = ['Critical', 'High', 'Medium', 'Low']

export function SeverityDonut({ mix, loading }: { mix: SeverityMix | null; loading: boolean }) {
  const navigate = useNavigate()
  const { open, close } = useDrillModal()

  const openFor = async (sev: Severity) => {
    const history: CveHistoryEntry[] = await consoleApi.getCveHistory()
    open(buildSeverityDrillConfig(sev, history, navigate, close))
  }

  const data = useMemo(
    () => ({
      labels: SEV_LABELS,
      datasets: [
        {
          data: mix ? SEV_ORDER.map((s) => mix[s]) : [0, 0, 0, 0],
          backgroundColor: [CHART_COLORS.critical, CHART_COLORS.high, CHART_COLORS.medium, CHART_COLORS.low],
          borderColor: CHART_COLORS.donutBorder,
          borderWidth: 3,
          hoverOffset: 8,
        },
      ],
    }),
    [mix],
  )

  const options = useMemo<ChartOptions<'doughnut'>>(
    () => ({
      maintainAspectRatio: false,
      animation: { animateRotate: true, duration: 800 },
      cutout: '72%',
      plugins: {
        legend: { display: false },
        tooltip: {
          ...tooltipStyle,
          callbacks: {
            label: (item: TooltipItem<'doughnut'>) => {
              const total = (item.dataset.data as number[]).reduce((s, n) => s + n, 0)
              const pct = total === 0 ? '0.0' : ((item.parsed / total) * 100).toFixed(1)
              return ` ${item.label}: ${item.parsed} CVEs (${pct}%)`
            },
            afterBody: () => ['', 'Click to see CVE list'],
          },
        },
      },
      onHover: (event: ChartEvent, elements: ActiveElement[]) => {
        const target = event.native?.target
        if (target instanceof HTMLElement) target.style.cursor = elements.length ? 'pointer' : 'default'
      },
      onClick: (_event: ChartEvent, elements: ActiveElement[]) => {
        if (!elements.length) return
        void openFor(SEV_ORDER[elements[0].index])
      },
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [],
  )

  return (
    <article className="card card-glow col-span-12 xl:col-span-4 p-6">
      <header className="mb-4">
        <h2 className="font-display text-lg font-bold">Severity Mix</h2>
        <p className="text-xs text-[var(--text-lo)] mt-0.5">CVEs opened · last 90 days</p>
      </header>

      <div className="chart-box chart-donut">
        {loading || !mix ? <div className="skeleton w-full h-full rounded-full" /> : <Doughnut data={data} options={options} />}
      </div>

      <div className="grid grid-cols-2 gap-x-4 gap-y-2 mt-5 text-xs">
        {SEV_ORDER.map((sev, i) => (
          <div
            key={sev}
            className="flex items-center gap-2 cursor-pointer hover:text-[var(--text-hi)]"
            onClick={() => openFor(sev)}
          >
            <span className="w-2 h-2 rounded-sm" style={{ background: [CHART_COLORS.critical, CHART_COLORS.high, CHART_COLORS.medium, CHART_COLORS.low][i] }} />
            {SEV_LABELS[i]}
            <span className="ml-auto font-mono text-[var(--text-lo)]">{mix ? mix[sev] : '—'}</span>
          </div>
        ))}
      </div>
    </article>
  )
}
