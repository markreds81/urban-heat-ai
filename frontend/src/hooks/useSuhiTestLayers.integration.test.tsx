// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, renderHook, screen, waitFor } from '@testing-library/react'
import type ImageStatic from 'ol/source/ImageStatic'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { request } from '../api/meteoClient'
import { SuhiTestLayerSection } from '../components/sidebar/SuhiTestLayerSection'
import { createFakeMapContext, fakeStationFeature } from '../testSupport/fakeMapContext'
import type { SuhiLayerKey, SuhiLayerOut, SuhiTestLayersOut } from '../types/suhi'
import { useMapSelection } from './useMapSelection'
import { DEFAULT_SUHI_OPACITY, useSuhiTestLayers } from './useSuhiTestLayers'

vi.mock('../api/meteoClient', async (original) => ({
  ...await original<typeof import('../api/meteoClient')>(), request: vi.fn(),
}))
afterEach(() => { cleanup(); vi.clearAllMocks() })

const EXTENT: [number, number, number, number] = [1_298_000, 5_356_600, 1_354_200, 5_402_000]

function layer(key: SuhiLayerKey): SuhiLayerOut {
  const diverging = key === 'error'
  return {
    key, data_kind: ({ observed: 'derived_observation', predicted: 'model_output', error: 'model_error' } as const)[key],
    definition: `${key} definition`, unit: 'Celsius difference', pixel_count: 1000,
    statistics: { min: -20, max: 3, mean: -9.3 },
    colour_scale: { kind: diverging ? 'diverging' : 'sequential', stops: ['#000004', '#f7f7f7', '#fcffa4'],
      min: diverging ? -6.5 : -17.2, max: diverging ? 6.5 : 0, percentile: 98, saturated_below: 10, saturated_above: 5 },
    image_url: `/api/v1/suhi/test-layers/${key}/image?v=${key}hash`,
  }
}

const METADATA: SuhiTestLayersOut = {
  created_at: '2026-10-25T00:00:00+00:00',
  experiment: {
    run: 'suhi-20260807-run01', scene_product_id: 'LC08_L2SP_192030_20260807_20260812_02_T1', scene_date: '2026-08-07',
    acquired_at: '2026-08-07T09:58:48.824551+00:00', model: 'RandomForestRegressor', split: 'spatial test',
    rural_reference: 48.689, rural_reference_unit: 'Celsius', test_pixel_count: 1000,
    metrics_spatial_test: { random_forest: { mae: 1.97, rmse: 2.57, r2: 0.745 } }, limitations: [],
  },
  analytic_grid: { crs: 'EPSG:32632', shape: [1051, 1327], bounds: [715785, 4798125, 755595, 4829655],
    bounds_epsg4326: [11.66, 43.29, 12.17, 43.59] },
  display: { crs: 'EPSG:3857', extent: EXTENT, width: 2722, height: 2198, resampling: 'nearest' },
  parameters: { saturation_percentile: 98, colour_limits: 'percentiles' },
  layers: [layer('observed'), layer('predicted'), layer('error')],
}

function setup() {
  const fake = createFakeMapContext()
  const hook = renderHook(() => {
    const selection = useMapSelection(fake.context)
    return { selection, suhi: useSuhiTestLayers(fake.context) }
  })
  const source = () => fake.context.suhiLayer.getSource() as ImageStatic | null
  return { fake, source, ...hook }
}

describe('SUHI spatial-test layers', () => {
  it('places the EPSG:3857 image on its extent, hidden until enabled, and switches layers', async () => {
    vi.mocked(request).mockResolvedValue({ ok: true, data: METADATA })
    const { fake, source, result } = setup()
    await waitFor(() => expect(result.current.suhi.loading).toBe(false))
    expect(request).toHaveBeenCalledWith('/api/v1/suhi/test-layers', undefined, expect.anything())
    expect(fake.context.suhiLayer.getVisible()).toBe(false)
    expect(source()!.getImageExtent()).toEqual(EXTENT)
    expect(source()!.getProjection()!.getCode()).toBe('EPSG:3857')
    expect(source()!.getUrl()).toBe('http://127.0.0.1:8000/api/v1/suhi/test-layers/observed/image?v=observedhash')
    expect(fake.context.suhiLayer.getOpacity()).toBe(DEFAULT_SUHI_OPACITY)

    act(() => result.current.suhi.setVisible(true))
    act(() => result.current.suhi.setOpacity(0.35))
    expect(fake.context.suhiLayer.getVisible()).toBe(true)
    expect(fake.context.suhiLayer.getOpacity()).toBe(0.35)
    act(() => result.current.suhi.setLayerKey('error'))
    expect(source()!.getUrl()).toContain('/error/image?v=errorhash')
    expect(result.current.suhi.activeLayer?.colour_scale.kind).toBe('diverging')

    // The fake map never renders, so view animations never run: check the requested fit instead.
    const fit = vi.spyOn(fake.context.map.getView(), 'fit').mockImplementation(() => undefined)
    act(() => result.current.suhi.fitExtent())
    expect(fit).toHaveBeenCalledWith(EXTENT, expect.objectContaining({ padding: [40, 40, 40, 40] }))
  })

  it('reports image load and error states and retries the image with a fresh request', async () => {
    vi.mocked(request).mockResolvedValue({ ok: true, data: METADATA })
    const { source, result } = setup()
    await waitFor(() => expect(result.current.suhi.metadata).not.toBeNull())
    expect(result.current.suhi.imageStatus).toBe('idle')
    act(() => { source()!.dispatchEvent('imageloadstart') })
    expect(result.current.suhi.imageStatus).toBe('loading')
    act(() => { source()!.dispatchEvent('imageloaderror') })
    expect(result.current.suhi.imageStatus).toBe('error')
    act(() => result.current.suhi.retry())
    expect(source()!.getUrl()).toContain('attempt=1')
    expect(result.current.suhi.imageStatus).toBe('idle')
    expect(request).toHaveBeenCalledTimes(1)
    act(() => { source()!.dispatchEvent('imageloadend') })
    expect(result.current.suhi.imageStatus).toBe('loaded')
  })

  it('shows a missing export as a retryable error, without a source on the map', async () => {
    vi.mocked(request)
      .mockResolvedValueOnce({ ok: false, error: { kind: 'http', status: 404,
        detail: 'SUHI test layers have not been exported. Run ml/export_suhi_test_layers.py (see ml/README.md).' } })
      .mockResolvedValueOnce({ ok: true, data: METADATA })
    const { source, result, rerender } = setup()
    await waitFor(() => expect(result.current.suhi.error).toContain('have not been exported'))
    expect(source()).toBeNull()
    render(<SuhiTestLayerSection controller={result.current.suhi} />)
    expect(screen.getByRole('alert')).toHaveTextContent('ml/export_suhi_test_layers.py')
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    rerender()
    await waitFor(() => expect(result.current.suhi.metadata).not.toBeNull())
    expect(result.current.suhi.error).toBeNull()
    expect(source()).not.toBeNull()
  })

  it('never selects anything on the map and leaves other layers alone', async () => {
    vi.mocked(request).mockResolvedValue({ ok: true, data: METADATA })
    const { fake, result } = setup()
    await waitFor(() => expect(result.current.suhi.metadata).not.toBeNull())
    act(() => result.current.suhi.setVisible(true))
    act(() => fake.click())
    expect(result.current.selection.selected).toBeNull()
    fake.setHits([{ layer: 'meteo', feature: fakeStationFeature(7) }])
    act(() => fake.click())
    expect(result.current.selection.selected).toEqual({ kind: 'station', pkid: 7 })
    expect(fake.context.meteoSource.getFeatures()).toHaveLength(0)
    expect(fake.context.municipalitySource.getFeatures()).toHaveLength(0)
  })

  it('labels data kinds, scene, test-only coverage and colour saturation', async () => {
    vi.mocked(request).mockResolvedValue({ ok: true, data: METADATA })
    const { result, rerender } = setup()
    await waitFor(() => expect(result.current.suhi.metadata).not.toBeNull())
    const view = render(<SuhiTestLayerSection controller={result.current.suhi} />)
    expect(screen.getByText('Spatial test pixels only')).toBeInTheDocument()
    expect(screen.getByText(/acquired 2026-08-07 09:58 UTC/)).toHaveTextContent('not air temperature')
    expect(screen.getByText(/no temporal validation/)).toBeInTheDocument()
    expect(screen.getByText('Observed SUHI (Landsat-derived) (°C)')).toBeInTheDocument()
    expect(screen.getByText(/Derived from a Landsat observation/)).toBeInTheDocument()
    expect(screen.getByText(/2nd–98th percentiles/)).toHaveTextContent('saturated, not removed): 15 of 1,000 pixels')
    expect(screen.getByText(/Transparent: not a spatial-test pixel/)).toHaveTextContent('EPSG:32632 30 m grid')

    fireEvent.click(screen.getByLabelText('Model error (predicted − observed)'))
    rerender()
    view.rerender(<SuhiTestLayerSection controller={result.current.suhi} />)
    expect(screen.getByText('Model output minus Landsat-derived value. error definition')).toBeInTheDocument()
    expect(screen.getByText('≤ −6.50 °C')).toBeInTheDocument()
    expect(screen.getByText('≥ +6.50 °C')).toBeInTheDocument()
    expect(screen.getByText('0')).toBeInTheDocument()
    expect(screen.getByText(/Symmetric diverging scale centred on zero/)).toBeInTheDocument()
  })
})
