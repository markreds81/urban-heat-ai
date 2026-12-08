// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { MapCellDetail as MapCellDetailData } from '../../hooks/useSuhiMaps'
import type { SuhiMapLayer } from '../../types/suhi'
import { MapCellDetail } from './MapCellDetail'

afterEach(cleanup)

const layer = (id: string, label: string, kind: SuhiMapLayer['kind'], palette: SuhiMapLayer['palette']): SuhiMapLayer => ({
  id, label, kind, palette, description: '', unit: '°C', range: [0, 1],
})
const LST_MODEL = layer('lst_model', 'LST (model M1)', 'model', 'sequential')
const SUHI_MODEL = layer('suhi_model', 'SUHI (model M1)', 'model', 'diverging')
const LST_OBSERVED = layer('lst_observed', 'LST (Landsat)', 'observed', 'sequential')

const CELL: MapCellDetailData = {
  collectionTitle: 'Estimated from Sentinel-3', exploratory: false,
  day: { date: '2026-07-10', observed_at: '2026-07-10T09:53:18+00:00', landsat_observed: true, season: 'summer',
    cells: 100, layers: ['lst_model', 'suhi_model', 'lst_observed'], warnings: [], values: [] },
  cellRow: 48151, cellCol: 7300, centreUtm: [730050, 4815150], centreLonLat: [11.81, 43.45],
  shownLayerId: 'lst_model', kindNotes: { model: 'Model estimate.' }, status: 'ready', error: null,
  values: [{ layer: LST_MODEL, value: 41.234 }, { layer: SUHI_MODEL, value: 2.5 }, { layer: LST_OBSERVED, value: null }],
}

describe('MapCellDetail', () => {
  it('lists every map of the day at the cell, grouped by kind, marking the one on the map', () => {
    const onClose = vi.fn()
    render(<MapCellDetail cell={CELL} unavailable={null} onClose={onClose} />)
    expect(screen.getByText('LST (model M1) (on map)')).toBeInTheDocument()
    expect(screen.getByText('41.23 °C')).toBeInTheDocument()
    expect(screen.getByText('+2.50 °C')).toBeInTheDocument()
    expect(screen.getByLabelText('Observed')).toHaveTextContent('LST (Landsat)—')
    expect(screen.getByText('Model estimate.')).toBeInTheDocument()
    expect(screen.getByText('2026-07-10 (Landsat 09:53 UTC)')).toBeInTheDocument()
    expect(screen.getByText('730050 E, 4815150 N m')).toBeInTheDocument()
    screen.getByRole('button', { name: 'Close' }).click()
    expect(onClose).toHaveBeenCalled()
  })

  it('explains when the point is outside the grid of the selected collection', () => {
    render(<MapCellDetail cell={null} unavailable="outside-grid" onClose={vi.fn()} />)
    expect(screen.getByText(/outside the grid/)).toBeInTheDocument()
  })
})
