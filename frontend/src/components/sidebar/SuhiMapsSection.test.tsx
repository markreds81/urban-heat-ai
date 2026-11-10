import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import type { SuhiMapsController } from '../../hooks/useSuhiMaps'
import type { SuhiMapDate, SuhiMapLayer, SuhiMapsIndex } from '../../types/suhi'
import { SuhiMapsSection } from './SuhiMapsSection'

const LAYERS: SuhiMapLayer[] = [
  { id: 'suhi_observed', label: 'SUHI (observed)', kind: 'derived', palette: 'diverging', description: 'LST minus rural.',
    unit: '°C', range: [-9, 9] },
  { id: 'a_predicted', label: 'Anomaly A (model)', kind: 'model', palette: 'diverging', description: 'XGBoost.',
    unit: '°C', range: [-7, 7] },
]
const DATE: SuhiMapDate = {
  date: '2026-08-07', observed_at: '2026-08-07T09:58:00+00:00', landsat_extraction_id: 1, cells: 100,
  municipal_median: 38.05, rural_temperature: 49.13, b_observed: -11.08, b_predicted: -9.04,
  urban_suhi_observed: -3.99, a_mae: 1.25, layers: ['a_predicted'],
}
const INDEX = { dates: [DATE], layers: LAYERS } as unknown as SuhiMapsIndex

function controller(overrides: Partial<SuhiMapsController>): SuhiMapsController {
  return {
    visible: true, setVisible: vi.fn(), loading: false, error: null, retry: vi.fn(), index: INDEX, dates: [DATE],
    layers: LAYERS, date: DATE.date, setDate: vi.fn(), selectedDate: DATE, layerId: 'a_predicted', setLayerId: vi.fn(),
    layer: LAYERS[1] ?? null, displayRange: [-7, 7], layerAvailable: true, opacity: 0.8, setOpacity: vi.fn(), loadingValues: false,
    valuesError: null, cursor: { value: 1.234, cellRow: 48151, cellCol: 7300 },
    ...overrides,
  }
}

describe('SuhiMapsSection', () => {
  it('labels model output, shows scene values and the value under the pointer', () => {
    render(<SuhiMapsSection controller={controller({})} />)
    expect(screen.getByText(/this date was held out of training/)).toBeInTheDocument()
    expect(screen.getByText('-11.08 °C')).toBeInTheDocument()
    expect(screen.getByText('+1.23 °C')).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'Anomaly A (model)' })).toBeInTheDocument()
    expect(screen.getByText('Anomaly A (model) (°C)')).toBeInTheDocument()
  })

  it('says when a map is not available for the acquisition', () => {
    render(<SuhiMapsSection controller={controller({ layerId: 'suhi_observed', layer: LAYERS[0] ?? null,
      layerAvailable: false, cursor: null })} />)
    expect(screen.getByRole('status')).toHaveTextContent('not available for 2026-08-07')
    expect(screen.getByText(/Computed from Landsat observations/)).toBeInTheDocument()
  })

  it('reports a missing export without other controls', () => {
    render(<SuhiMapsSection controller={controller({ index: null, error: 'SUHI maps not available: not configured' })} />)
    expect(screen.getByRole('alert')).toHaveTextContent('not configured')
    expect(screen.queryByText('Landsat acquisition')).not.toBeInTheDocument()
  })
})
