// @vitest-environment jsdom
import { cleanup, render } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'

import type { ObservationOut } from '../../types/meteo'
import { StationObservationChart } from './StationObservationChart'

afterEach(cleanup)

const CONTEXT = { level_type: 103, level_value: 2000, level_type2: null, level_value2: null, timerange: [254, 0, 0] as [number, number, number] }

function observation(pkid: number, observedAt: string, value: number): ObservationOut {
  return { pkid, observed_at: observedAt, value, reliable: null, context: CONTEXT }
}

// Matches the component's own private layout constants.
const WIDTH = 260
const PADDING_LEFT = 34
const PADDING_RIGHT = 8
const PLOT_WIDTH = WIDTH - PADDING_LEFT - PADDING_RIGHT

function expectedX(iso: string, rangeStart: string, rangeEnd: string): number {
  const min = new Date(rangeStart).getTime()
  const max = new Date(rangeEnd).getTime()
  const at = new Date(iso).getTime()
  return PADDING_LEFT + ((at - min) / (max - min)) * PLOT_WIDTH
}

describe('StationObservationChart: X-axis domain is the requested/loaded range, not the observations\' own span', () => {
  it('positions a single observation proportionally within the full loaded range, not centred', () => {
    const loadedRange = { start: '2026-08-01T00:00:00Z', end: '2026-08-02T00:00:00Z' }
    const { container } = render(
      <StationObservationChart
        observations={[observation(1, '2026-08-01T06:00:00Z', 300)]}
        variableCode="TESTVAR"
        unitCode={null}
        loadedRange={loadedRange}
      />,
    )
    const circle = container.querySelector('circle')!
    expect(Number(circle.getAttribute('cx'))).toBeCloseTo(expectedX('2026-08-01T06:00:00Z', loadedRange.start, loadedRange.end), 3)
  })

  it('keeps the full requested range as the domain even when every observation clusters in a small part of it', () => {
    const loadedRange = { start: '2026-08-01T00:00:00Z', end: '2026-08-02T00:00:00Z' }
    const clustered = [
      observation(1, '2026-08-01T12:00:00Z', 300),
      observation(2, '2026-08-01T12:05:00Z', 301),
      observation(3, '2026-08-01T12:10:00Z', 302),
    ]
    const { container } = render(
      <StationObservationChart observations={clustered} variableCode="TESTVAR" unitCode={null} loadedRange={loadedRange} />,
    )
    const circles = [...container.querySelectorAll('circle')]
    expect(circles).toHaveLength(3)
    circles.forEach((circle, index) => {
      const expected = expectedX(clustered[index]!.observed_at, loadedRange.start, loadedRange.end)
      expect(Number(circle.getAttribute('cx'))).toBeCloseTo(expected, 3)
      // All three points sit at ~50% of the day, nowhere near the edges -
      // the empty morning/afternoon on either side must remain visible,
      // i.e. no point is forced toward the axis extremes.
      expect(Number(circle.getAttribute('cx'))).toBeGreaterThan(PADDING_LEFT + PLOT_WIDTH * 0.45)
      expect(Number(circle.getAttribute('cx'))).toBeLessThan(PADDING_LEFT + PLOT_WIDTH * 0.55)
    })

    // The axis labels describe the full requested range, not the
    // observations' own (much narrower) min/max timestamps.
    expect(container.textContent).toContain('08-01 00:00')
    expect(container.textContent).toContain('08-02 00:00')
  })

  it('describes a blank stretch as no observations available, never as a failure or known gap', () => {
    const loadedRange = { start: '2026-08-01T00:00:00Z', end: '2026-08-02T00:00:00Z' }
    const { container } = render(
      <StationObservationChart
        observations={[observation(1, '2026-08-01T12:00:00Z', 300)]}
        variableCode="TESTVAR"
        unitCode={null}
        loadedRange={loadedRange}
      />,
    )
    const svg = container.querySelector('svg')!
    const label = svg.getAttribute('aria-label')!
    // The neutral explanation is present, and phrased as an explicit denial
    // of fault/failure - not merely the *absence* of those words (the label
    // legitimately says "failure" once, precisely to rule it out).
    expect(label).toContain('no observations are available there')
    expect(label).toMatch(/not a known gap or failure/i)
    expect(label).not.toMatch(/is offline|has failed|missed a reading|malfunction/i)
  })
})
