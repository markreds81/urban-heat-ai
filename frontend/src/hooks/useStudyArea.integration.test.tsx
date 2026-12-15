// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, renderHook, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { request } from '../api/meteoClient'
import { StudyAreaSection } from '../components/sidebar/StudyAreaSection'
import { createFakeMapContext } from '../testSupport/fakeMapContext'
import type { StudyAreaCollection } from '../types/studyArea'
import { useStudyArea } from './useStudyArea'

vi.mock('../api/meteoClient', async (original) => ({
  ...(await original<typeof import('../api/meteoClient')>()),
  request: vi.fn(),
}))
afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

const data: StudyAreaCollection = {
  type: 'FeatureCollection',
  features: [{
    type: 'Feature',
    id: '0',
    properties: { display_name: 'AREZZO', municipality_code: '051002' },
    geometry: { type: 'MultiPolygon', coordinates: [[[[11.8, 43.4], [11.9, 43.4], [11.9, 43.5], [11.8, 43.4]]]] },
  }],
  metadata: { source_layer: 'AREZZO_MUNICIPAL_BOUNDARY_QGIS', source_sha256: 'a'.repeat(64),
    source_crs: 'EPSG:3003', output_crs: 'EPSG:4326', simplification_metres: 20 },
}

describe('Study area', () => {
  it('reprojects the outline to EPSG:3857 and toggles its visibility', async () => {
    vi.mocked(request).mockResolvedValue({ ok: true, data })
    const fake = createFakeMapContext()
    const { result } = renderHook(() => useStudyArea(fake.context))
    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(vi.mocked(request).mock.calls[0]![0]).toBe('/api/v1/study-area')
    const feature = fake.context.studyAreaSource.getFeatureById('0')!
    expect(feature.getGeometry()!.getExtent()[0]).toBeGreaterThan(1_000_000)
    expect(result.current.name).toBe('AREZZO')
    expect(fake.context.studyAreaLayer.getVisible()).toBe(true)
    act(() => result.current.setVisible(false))
    expect(fake.context.studyAreaLayer.getVisible()).toBe(false)
    expect(fake.context.meteoSource.getFeatures()).toHaveLength(0)
    render(<StudyAreaSection controller={result.current} />)
    expect(screen.getByText(/AREZZO_MUNICIPAL_BOUNDARY_QGIS/)).toBeInTheDocument()
  })

  it('zooms to the outline and shows it again', async () => {
    vi.mocked(request).mockResolvedValue({ ok: true, data })
    const fake = createFakeMapContext()
    const fit = vi.spyOn(fake.context.map.getView(), 'fit').mockImplementation(() => undefined)
    const { result } = renderHook(() => useStudyArea(fake.context))
    await waitFor(() => expect(result.current.canZoom).toBe(true))
    act(() => result.current.setVisible(false))
    render(<StudyAreaSection controller={result.current} />)
    act(() => fireEvent.click(screen.getByRole('button', { name: 'Zoom to study area' })))
    expect(fit).toHaveBeenCalledWith(fake.context.studyAreaSource.getExtent(),
      { padding: [40, 40, 40, 40], maxZoom: 13, duration: 350 })
    expect(fake.context.studyAreaLayer.getVisible()).toBe(true)
  })

  it('hides and shows the controls without changing the layer visibility', async () => {
    vi.mocked(request).mockResolvedValue({ ok: true, data })
    const fake = createFakeMapContext()
    const { result } = renderHook(() => useStudyArea(fake.context))
    await waitFor(() => expect(result.current.loading).toBe(false))
    render(<StudyAreaSection controller={result.current} />)
    fireEvent.click(screen.getByRole('button', { name: 'Hide controls' }))
    expect(screen.queryByRole('button', { name: 'Zoom to study area' })).toBeNull()
    expect(fake.context.studyAreaLayer.getVisible()).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: 'Show controls' }))
    expect(screen.getByRole('button', { name: 'Zoom to study area' })).toBeInTheDocument()
  })

  it('disables the button until the outline is loaded', () => {
    vi.mocked(request).mockReturnValue(new Promise(() => undefined))
    const fake = createFakeMapContext()
    const { result } = renderHook(() => useStudyArea(fake.context))
    render(<StudyAreaSection controller={result.current} />)
    expect(screen.getByRole('button', { name: 'Zoom to study area' })).toBeDisabled()
  })

  it('recovers from a failed fetch on retry', async () => {
    vi.mocked(request)
      .mockResolvedValueOnce({ ok: false, error: { kind: 'network', message: 'offline' } })
      .mockResolvedValueOnce({ ok: true, data })
    const fake = createFakeMapContext()
    const { result } = renderHook(() => useStudyArea(fake.context))
    await waitFor(() => expect(result.current.error).toContain('offline'))
    act(() => result.current.retry())
    await waitFor(() => expect(result.current.name).toBe('AREZZO'))
    expect(result.current.error).toBeNull()
  })
})
