// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { SuhiMapsController } from '../../hooks/useSuhiMaps'
import type { MapCollectionDate, MapCollectionIndex, MapCollectionSummary } from '../../types/maps'
import type { SuhiMapLayer } from '../../types/suhi'
import { SuhiMapsSection } from './SuhiMapsSection'

afterEach(cleanup)

const LAYERS: SuhiMapLayer[] = [
  { id: 'lst_model', label: 'Land surface temperature (model M1)', kind: 'model', palette: 'sequential',
    description: 'LST estimated by M1.', unit: '°C', range: [5, 50] },
  { id: 'lst_observed', label: 'Land surface temperature (Landsat)', kind: 'observed', palette: 'sequential',
    description: 'Landsat LST.', unit: '°C', range: [5, 50] },
]
const DAY: MapCollectionDate = {
  date: '2026-01-05', observed_at: '2026-01-05T09:53:18+00:00', landsat_observed: false, season: 'winter', cells: 100,
  layers: ['lst_model'], warnings: ['Winter day: training contains a single winter date; expect larger errors.'],
  values: [
    { id: 'rural_model', label: 'Rural reference LST (model)', unit: '°C', value: 8.512, signed: false },
    { id: 'urban_suhi_model', label: 'Urban-polygon SUHI (model)', unit: '°C', value: 1.5, signed: true },
    { id: 's3_coverage', label: 'Municipal cells with Sentinel-3', unit: '%', value: 97.25, signed: false },
  ],
}
const INDEX: MapCollectionIndex = {
  id: 'lst-sentinel3', title: 'Estimated from Sentinel-3 (main model M1)', role: 'main',
  description: 'Expected error 2.45 °C.', created_at: '2026-11-13T00:00:00+00:00', value_scale: 0.01, layers: LAYERS,
  dates: [DAY], kind_notes: { model: 'Model estimate: no observation exists to check it.' }, limits: ['One year of data.'],
}
const COLLECTIONS: MapCollectionSummary[] = [
  { id: 'lst-sentinel3', title: INDEX.title, role: 'main', available: true, detail: null },
  { id: 'suhi-ab', title: 'Landsat dates: A + B analysis (exploratory)', role: 'exploratory', available: false,
    detail: 'not configured' },
]

function controller(overrides: Partial<SuhiMapsController>): SuhiMapsController {
  return {
    visible: true, setVisible: vi.fn(), loading: false, error: null, retry: vi.fn(),
    collections: COLLECTIONS, collectionId: 'lst-sentinel3', selectCollection: vi.fn(),
    index: INDEX, dates: [DAY], layers: LAYERS, date: DAY.date, setDate: vi.fn(), selectedDate: DAY,
    layerId: 'lst_model', setLayerId: vi.fn(), layer: LAYERS[0] ?? null, displayRange: [5, 50], layerAvailable: true, layerAlternative: null,
    opacity: 0.8, setOpacity: vi.fn(), commonScale: false, setCommonScale: vi.fn(), scalePeers: [], loadingValues: false, valuesError: null,
    cursor: { value: 1.234, cellRow: 48151, cellCol: 7300 }, cell: null, cellUnavailable: null,
    ...overrides,
  }
}

describe('SuhiMapsSection', () => {
  it('shows the collection, model-only day, warnings, day values and the value under the pointer', () => {
    render(<SuhiMapsSection controller={controller({})} />)
    expect(screen.getByRole('option', { name: 'Landsat dates: A + B analysis (exploratory) (not available)' })).toBeDisabled()
    expect(screen.getByRole('option', { name: '2026-01-05 (model only, winter)' })).toBeInTheDocument()
    expect(screen.getByRole('status', { name: 'Warnings for this day' })).toHaveTextContent('single winter date')
    expect(screen.getByText(/no observation exists to check it/)).toBeInTheDocument()
    expect(screen.getByText('8.51 °C')).toBeInTheDocument()
    expect(screen.getByText('+1.50 °C')).toBeInTheDocument()
    expect(screen.getByText('97.3 %')).toBeInTheDocument()
    expect(screen.getByText('+1.23 °C')).toBeInTheDocument()
    expect(screen.getByText('Land surface temperature (model M1) (°C)')).toBeInTheDocument()
  })

  it('disables maps the day lacks, warns when one is selected and offers the estimate', () => {
    const setLayerId = vi.fn()
    render(<SuhiMapsSection controller={controller({ layerId: 'lst_observed', layer: LAYERS[1] ?? null, setLayerId,
      layerAvailable: false, layerAlternative: LAYERS[0] ?? null, cursor: null, index: { ...INDEX, role: 'exploratory' } })} />)
    expect(screen.getByRole('option', { name: 'Land surface temperature (Landsat) (not on this day)' })).toBeDisabled()
    expect(screen.getByRole('option', { name: 'Land surface temperature (model M1)' })).toBeEnabled()
    expect(screen.getByRole('alert')).toHaveTextContent('This map does not exist on 2026-01-05: nothing is drawn.')
    screen.getByRole('button', { name: 'Show Land surface temperature (model M1)' }).click()
    expect(setLayerId).toHaveBeenCalledWith('lst_model')
    expect(screen.getByText('Exploratory analysis.')).toBeInTheDocument()
  })

  it('reports missing maps without the other controls', () => {
    render(<SuhiMapsSection controller={controller({ index: null, collections: [],
      error: 'Maps not available: no map collection is configured' })} />)
    expect(screen.getByRole('alert')).toHaveTextContent('no map collection is configured')
    expect(screen.queryByText('Day')).not.toBeInTheDocument()
  })

  it('offers the common scale and names the layers sharing it', () => {
    const setCommonScale = vi.fn()
    render(<SuhiMapsSection controller={controller({ commonScale: true, setCommonScale, scalePeers: [LAYERS[1]!],
      displayRange: [5, 50] })} />)
    const toggle = screen.getByRole('checkbox', { name: 'Common scale for observed and estimated maps' })
    expect(toggle).toBeChecked()
    expect(screen.getByText(/and by Land surface temperature \(Landsat\): one colour means one value/)).toBeInTheDocument()
    toggle.click()
    expect(setCommonScale).toHaveBeenCalledWith(false)
  })
})
