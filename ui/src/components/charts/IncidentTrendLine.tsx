import { useMemo } from 'react'
import { Line } from 'react-chartjs-2'
import type { ChartEvent, ChartOptions, TooltipItem, ActiveElement } from 'chart.js'
import { CHART_COLORS, MONO_FONT, tooltipStyle } from './chartTheme'
import type { IncidentTrend } from '@/types/domain'

export function IncidentTrendLine({ trend, loading }: { trend: IncidentTrend | null; loading: boolean }) {
  const data = useMemo(
    () => ({
      labels: trend ? trend.points.map((p) => p.label) : [],
      datasets: [
        {
          label: 'Critical',
          data: trend ? trend.points.map((p) => p.critical) : [],
          borderColor: CHART_COLORS.critical,
          backgroundColor: 'rgba(244,63,94,.15)',
          fill: false,
          tension: 0.35,
          pointRadius: 3,
          pointHoverRadius: 6,
          borderWidth: 2.5,
        },
        {
          label: 'High',
          data: trend ? trend.points.map((p) => p.high) : [],
          borderColor: CHART_COLORS.high,
          backgroundColor: 'rgba(251,146,60,.12)',
          fill: false,
          tension: 0.35,
          pointRadius: 3,
          pointHoverRadius: 6,
          borderWidth: 2.5,
        },
        {
          label: 'Medium',
          data: trend ? trend.points.map((p) => p.medium) : [],
          borderColor: CHART_COLORS.medium,
          backgroundColor: 'rgba(251,191,36,.10)',
          fill: false,
          tension: 0.35,
          pointRadius: 3,
          pointHoverRadius: 6,
          borderWidth: 2.5,
        },
      ],
    }),
    [trend],
  )

  const options = useMemo<ChartOptions<'line'>>(
    () => ({
      maintainAspectRatio: false,
      animation: { duration: 600 },
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: { display: false },
        tooltip: {
          ...tooltipStyle,
          callbacks: {
            title: (items: TooltipItem<'line'>[]) => `Scan · ${items[0]?.label} · nights ago`,
            label: (item: TooltipItem<'line'>) => {
              const y = item.parsed.y
              return ` ${item.dataset.label}: ${y} finding${y === 1 ? '' : 's'}`
            },
            footer: (items: TooltipItem<'line'>[]) => {
              const total = items.reduce((s, i) => s + (i.parsed.y as number), 0)
              const fpr = trend?.avgFalsePositiveRate ?? 0
              return `Total: ${total} finding${total === 1 ? '' : 's'} · avg FPR ${fpr}%`
            },
          },
        },
      },
      scales: {
        x: { grid: { display: false }, ticks: { font: { family: MONO_FONT } } },
        y: { beginAtZero: true, grid: { color: CHART_COLORS.grid }, ticks: { stepSize: 1 } },
      },
      onHover: (event: ChartEvent, elements: ActiveElement[]) => {
        const target = event.native?.target
        if (target instanceof HTMLElement) target.style.cursor = elements.length ? 'pointer' : 'default'
      },
    }),
    [trend],
  )

  return (
    <article className="card card-glow col-span-12 xl:col-span-7 p-6">
      <header className="flex items-start justify-between mb-4">
        <div>
          <h2 className="font-display text-lg font-bold">Incident Trend · 14 nights</h2>
          <p className="text-xs text-[var(--text-lo)] mt-0.5">CVEs surfaced per nightly scan, split by severity</p>
        </div>
        <div className="flex items-center gap-3 text-[11px]">
          <span className="flex items-center gap-1.5"><span className="w-4 h-0.5" style={{ background: CHART_COLORS.critical }} /> Critical</span>
          <span className="flex items-center gap-1.5"><span className="w-4 h-0.5" style={{ background: CHART_COLORS.high }} /> High</span>
          <span className="flex items-center gap-1.5"><span className="w-4 h-0.5" style={{ background: CHART_COLORS.medium }} /> Medium</span>
        </div>
      </header>
      <div className="chart-box chart-line">
        {loading || !trend ? <div className="skeleton w-full h-full rounded-xl" /> : <Line data={data} options={options} />}
      </div>
    </article>
  )
}
