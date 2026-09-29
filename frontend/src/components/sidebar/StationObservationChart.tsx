import type { ObservationOut } from '../../types/meteo'
import { displayValueFor, formatDisplayValue } from '../../utils/unitDisplay'
import { formatUtc } from '../../utils/utcTime'

interface StationObservationChartProps {
  observations: ObservationOut[]
  variableCode: string
  unitCode: string | null
  /** The `[start, end)` UTC range actually requested and completed (see
   * hooks/useStationObservations.ts) - this is the chart's X-axis domain,
   * never the loaded controls' current From/To (which may since have been
   * edited without pressing Load again) and never just the first/last
   * observation's own timestamps, which would silently crop away any
   * observation-free time at either end of what was actually requested. */
  loadedRange: { start: string; end: string }
}

const WIDTH = 260
const HEIGHT = 140
const PADDING = { top: 8, right: 8, bottom: 18, left: 34 }

function pad(value: number): string {
  return String(value).padStart(2, '0')
}

/** Compact "MM-DD HH:MM" axis label - deliberately shorter than
 * `formatUtc`/`formatUtcTime`, which do not fit this sidebar's width. */
function formatAxisTick(iso: string): string {
  const date = new Date(iso)
  return `${pad(date.getUTCMonth() + 1)}-${pad(date.getUTCDate())} ${pad(date.getUTCHours())}:${pad(date.getUTCMinutes())}`
}

/**
 * Plain hand-rolled SVG scatter of the actual observations, no charting
 * library (see AGENTS.md, "do not add dependencies without a concrete
 * reason" - a few dozen unconnected points do not need one). Points are
 * deliberately **not** connected by a line: without a verified nominal
 * acquisition calendar this project cannot tell a real gap (station
 * offline) from a station that simply reports at irregular times, so
 * drawing a line would visually claim continuity that isn't known to
 * exist. Each point's exact time/value is available as a native SVG
 * tooltip (`<title>`) and the accompanying table below it (see
 * StationObservationSection.tsx) for anyone who cannot easily hover.
 *
 * The X axis spans `loadedRange` in full, not just the span between the
 * first and last returned observation - a station reporting only in the
 * middle of a requested day must still show the quiet time at both ends
 * of the request, not have it silently cropped away. A blank stretch only
 * ever means "no observations available in that time" here - never a
 * claim that the station was offline or missed a scheduled reading,
 * since this project has no verified nominal acquisition calendar to
 * tell the two apart.
 */
export function StationObservationChart({ observations, variableCode, unitCode, loadedRange }: StationObservationChartProps) {
  if (observations.length === 0) {
    return null
  }

  const displayed = observations.map((observation) => ({
    at: new Date(observation.observed_at).getTime(),
    ...displayValueFor(variableCode, observation.value, unitCode),
  }))

  const minTime = new Date(loadedRange.start).getTime()
  const maxTime = new Date(loadedRange.end).getTime()
  const values = displayed.map((point) => point.value)
  const minValue = Math.min(...values)
  const maxValue = Math.max(...values)

  const plotWidth = WIDTH - PADDING.left - PADDING.right
  const plotHeight = HEIGHT - PADDING.top - PADDING.bottom

  // `loadedRange.start < loadedRange.end` always holds (enforced before a
  // load ever starts - see useStationObservations.ts's `canLoad`), so the
  // time axis never needs a degenerate single-point fallback the way the
  // value axis below does.
  const x = (at: number) => PADDING.left + ((at - minTime) / (maxTime - minTime)) * plotWidth
  const y = (value: number) =>
    PADDING.top + plotHeight - (maxValue === minValue ? plotHeight / 2 : ((value - minValue) / (maxValue - minValue)) * plotHeight)

  const unitSymbol = displayed[0]!.unitSymbol

  return (
    <svg
      viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
      width="100%"
      height={HEIGHT}
      role="img"
      aria-label={`Scatter of ${observations.length} observation${observations.length === 1 ? '' : 's'} in the requested range, ${formatUtc(loadedRange.start)} to ${formatUtc(loadedRange.end)} - a blank stretch means no observations are available there, not a known gap or failure`}
      className="station-chart"
    >
      <line x1={PADDING.left} y1={PADDING.top} x2={PADDING.left} y2={HEIGHT - PADDING.bottom} className="station-chart__axis" />
      <line
        x1={PADDING.left} y1={HEIGHT - PADDING.bottom} x2={WIDTH - PADDING.right} y2={HEIGHT - PADDING.bottom}
        className="station-chart__axis"
      />
      <text x={2} y={y(maxValue)} className="station-chart__tick" dominantBaseline="hanging">
        {formatDisplayValue(maxValue, 1)}
      </text>
      <text x={2} y={y(minValue)} className="station-chart__tick" dominantBaseline="auto">
        {formatDisplayValue(minValue, 1)}{unitSymbol}
      </text>
      <text x={PADDING.left} y={HEIGHT - 4} className="station-chart__tick" textAnchor="start">
        {formatAxisTick(loadedRange.start)}
      </text>
      <text x={WIDTH - PADDING.right} y={HEIGHT - 4} className="station-chart__tick" textAnchor="end">
        {formatAxisTick(loadedRange.end)}
      </text>
      {displayed.map((point, index) => (
        <circle key={observations[index]!.pkid} cx={x(point.at)} cy={y(point.value)} r={2.2} className="station-chart__point">
          <title>
            {formatUtc(observations[index]!.observed_at)}: {formatDisplayValue(point.value)} {point.unitSymbol}
          </title>
        </circle>
      ))}
    </svg>
  )
}
