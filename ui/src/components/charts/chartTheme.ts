/**
 * Chart.js registration + shared visual language for the console charts.
 *
 * Chart.js v4 is tree-shakeable: nothing renders unless the controllers,
 * elements and scales are registered first. Importing this module is what
 * performs that registration, so every chart component imports it.
 */
import {
  ArcElement,
  BarController,
  BarElement,
  CategoryScale,
  Chart as ChartJS,
  DoughnutController,
  Legend,
  LineController,
  LineElement,
  LinearScale,
  PointElement,
  Tooltip,
} from 'chart.js'

ChartJS.register(
  BarController,
  BarElement,
  LineController,
  LineElement,
  PointElement,
  DoughnutController,
  ArcElement,
  CategoryScale,
  LinearScale,
  Tooltip,
  Legend,
)

ChartJS.defaults.color = '#9ea6d1'
ChartJS.defaults.borderColor = 'rgba(43,50,102,.6)'
ChartJS.defaults.font.family = "'Manrope Variable', ui-sans-serif, system-ui"
ChartJS.defaults.font.size = 11

export const MONO_FONT = "'IBM Plex Mono', monospace"
export const DISPLAY_FONT = "'Space Grotesk Variable', sans-serif"

/**
 * `as const` keeps `weight: 'bold'` a literal — Chart.js types reject a widened
 * `string` there, so dropping it breaks the build.
 */
export const tooltipStyle = {
  backgroundColor: 'rgba(11,15,36,.95)',
  borderColor: '#3b4487',
  borderWidth: 1,
  titleFont: { family: DISPLAY_FONT, weight: 'bold', size: 13 },
  bodyFont: { family: MONO_FONT, size: 11 },
  padding: 12,
  cornerRadius: 10,
  boxPadding: 4,
} as const

export const CHART_COLORS = {
  /** Lifecycle stages — fleet remediation stacked bar. */
  secured: 'rgba(74,222,128,.85)',
  deploying: 'rgba(139,92,246,.85)',
  queued: 'rgba(34,211,238,.75)',
  rollback: 'rgba(244,63,94,.85)',
  /** Severity — donut slices and trend lines. */
  critical: '#f43f5e',
  high: '#fb923c',
  medium: '#fbbf24',
  low: '#22d3ee',
  /** Chrome. */
  grid: 'rgba(43,50,102,.35)',
  axisText: '#f1f4ff',
  donutBorder: '#141935',
} as const
