// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, renderHook, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { request } from '../api/meteoClient'
import { createFakeMapContext, fakeStationFeature } from '../testSupport/fakeMapContext'
import { useMapSelection } from './useMapSelection'
import { useMunicipalities } from './useMunicipalities'
import { MunicipalitySection } from '../components/sidebar/MunicipalitySection'
import { MunicipalityDetail } from '../components/sidebar/MunicipalityDetail'
import type { MunicipalityCollection } from '../types/municipalities'

vi.mock('../api/meteoClient', async (original) => ({
  ...await original<typeof import('../api/meteoClient')>(), request: vi.fn(),
}))
afterEach(() => { cleanup(); vi.clearAllMocks() })
const data: MunicipalityCollection = { type: 'FeatureCollection', features: ['AREZZO', 'FIRENZE'].map((name, index) => ({
  type: 'Feature', id: String(index),
  properties: { codcom: String(index), display_name: name, province: 'AR', province_code: '051',
    cadastral_code: 'A390', health_district: 'ARETINA', health_authority: 'TOSCANA SUD-EST', source_part_count: 2 },
  geometry: { type: 'MultiPolygon', coordinates: [[[[11.8,43.4],[11.9,43.4],[11.9,43.5],[11.8,43.4]]]] },
})) }

function setup() {
  const fake = createFakeMapContext()
  const hook = renderHook(() => {
    const selection = useMapSelection(fake.context)
    return { selection, municipalities: useMunicipalities(fake.context, selection) }
  })
  return { fake, ...hook }
}

describe('Municipalities', () => {
  it('reprojects, filters and selects a searched municipality without changing weather data', async () => {
    vi.mocked(request).mockResolvedValue({ ok: true, data })
    const { fake, result } = setup()
    await waitFor(() => expect(result.current.municipalities.loading).toBe(false))
    const feature = fake.context.municipalitySource.getFeatureById('0')!
    expect(feature.getGeometry()!.getExtent()[0]).toBeGreaterThan(1_000_000)
    act(() => result.current.municipalities.select('0'))
    expect(result.current.selection.selected).toEqual({ kind: 'municipality', code: '0', name: 'AREZZO' })
    expect(result.current.municipalities.selected?.health_district).toBe('ARETINA')
    expect(fake.context.municipalitySource.getFeatureById('1')!.getStyle()).toEqual([])
    expect(fake.context.meteoSource.getFeatures()).toHaveLength(0)
    act(() => result.current.municipalities.showAll())
    expect(fake.context.municipalitySource.getFeatureById('1')!.getStyle()).toBeUndefined()
    act(() => result.current.municipalities.setVisible(false))
    expect(fake.context.municipalityLayer.getVisible()).toBe(false)
    expect(result.current.selection.selected).toBeNull()
  })

  it('offers both municipality and station when they overlap, and ignores clicks during drawing', async () => {
    vi.mocked(request).mockResolvedValue({ ok: true, data })
    const { fake, result } = setup()
    await waitFor(() => expect(result.current.municipalities.loading).toBe(false))
    fake.setHits([{ layer: 'municipality', feature: fake.context.municipalitySource.getFeatureById('0')! },
      { layer: 'meteo', feature: fakeStationFeature(5) }])
    act(() => fake.click())
    expect(result.current.selection.candidates).toHaveLength(2)
    act(() => result.current.selection.select(null))
    fake.context.draw.setActive(true)
    act(() => fake.click())
    expect(result.current.selection.candidates).toBeNull()
  })

  it('recovers from a failed fetch on retry', async () => {
    vi.mocked(request).mockResolvedValueOnce({ ok: false, error: { kind: 'network', message: 'offline' } })
      .mockResolvedValueOnce({ ok: true, data })
    const { result } = setup()
    await waitFor(() => expect(result.current.municipalities.error).toContain('offline'))
    act(() => result.current.municipalities.retry())
    await waitFor(() => expect(result.current.municipalities.municipalities).toHaveLength(2))
    expect(result.current.municipalities.error).toBeNull()
  })

  it('searches case-insensitively and renders accessory details', async () => {
    vi.mocked(request).mockResolvedValue({ ok: true, data })
    const { result } = setup()
    await waitFor(() => expect(result.current.municipalities.loading).toBe(false))
    render(<MunicipalitySection controller={result.current.municipalities} />)
    fireEvent.change(screen.getByLabelText('Find municipality'), { target: { value: 'aReZ' } })
    fireEvent.click(screen.getByRole('button', { name: 'AREZZO (AR)' }))
    expect(result.current.selection.selected?.kind).toBe('municipality')
    render(<MunicipalityDetail municipality={result.current.municipalities.selected!} onClose={() => {}} />)
    expect(screen.getByText('ARETINA')).toBeInTheDocument()
    expect(screen.getByText('A390')).toBeInTheDocument()
  })
})
