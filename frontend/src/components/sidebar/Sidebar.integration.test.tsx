// @vitest-environment jsdom
import { useRef, useState } from 'react'

import Feature from 'ol/Feature'
import Polygon from 'ol/geom/Polygon'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { MapView } from '../map/MapView'
import { useAoiMap } from '../../hooks/useAoiMap'
import { useGeolocation } from '../../hooks/useGeolocation'
import { useMapSelection } from '../../hooks/useMapSelection'
import { useMeteoLayer } from '../../hooks/useMeteoLayer'
import { createFakeMapContext, fakeStationFeature, type FakeMapContext } from '../../testSupport/fakeMapContext'
import type { AvailabilityOut, LayerFeatureCollection, VariablesOut } from '../../types/meteo'
import type { ApiResult, LayerQuery } from '../../api/meteoClient'
import { Sidebar, type SidebarTabId } from './Sidebar'

vi.mock('../../api/meteoClient', () => ({
  MAX_AGE_SECONDS_LIMIT: 100 * 365 * 24 * 3600,
  fetchVariables: vi.fn(),
  fetchAvailability: vi.fn(),
  fetchLayerObservations: vi.fn(),
}))

import { fetchAvailability, fetchLayerObservations, fetchVariables } from '../../api/meteoClient'

const VARIABLES: VariablesOut = {
  variables: [
    { pkid: 1, code: 'B12101', wmo_fxy: '012101', name: 'Temperature/air temperature', unit: { pkid: 1, code: 'K', name: 'kelvin', wmo_uri: null } },
  ],
}

const CONTEXT = { level_type: 103, level_value: 2000, level_type2: null, level_value2: null, timerange: [254, 0, 0] as [number, number, number] }

const AVAILABILITY: AvailabilityOut = {
  variable: { pkid: 1, code: 'B12101', name: 'Temperature/air temperature', unit_code: 'K', unit_name: 'kelvin' },
  filters: { station: null, network: null },
  contexts: [{ context: CONTEXT, count: 10, first_observed_at: '2026-08-01T00:00:00Z', last_observed_at: '2026-08-07T23:55:00Z' }],
}

// Echoes the actual request back into `meta`, like the real backend does -
// a canned max_age_seconds/at/context regardless of what was asked for
// would make hasUnappliedChanges compare against the wrong baseline.
function layerCollection(features: LayerFeatureCollection['features'], query: LayerQuery): LayerFeatureCollection {
  return {
    type: 'FeatureCollection',
    features,
    meta: {
      variable: AVAILABILITY.variable,
      at: query.at,
      max_age_seconds: query.maxAgeSeconds,
      context: query.context,
    },
  }
}

function stationFeature(pkid: number, name: string, value: number) {
  return {
    type: 'Feature' as const,
    geometry: { type: 'Point' as const, coordinates: [11 + pkid, 43] as [number, number] },
    properties: {
      station_pkid: pkid,
      station_name: name,
      source: 'meteohub',
      network: 'sir-toscana',
      observation_pkid: pkid * 100,
      variable_code: 'B12101',
      variable_name: 'Temperature/air temperature',
      value,
      unit_code: 'K',
      unit_name: 'kelvin',
      observed_at: '2026-08-07T23:55:00Z',
      age_seconds: 0,
      reliable: null,
      context: CONTEXT,
    },
  }
}

function Harness({ fake }: { fake: FakeMapContext }) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const [activeTab, setActiveTab] = useState<SidebarTabId>('explore')
  const mapSelection = useMapSelection(fake.context, () => setActiveTab('details'))
  const aoi = useAoiMap(fake.context, mapSelection)
  const meteo = useMeteoLayer(fake.context, mapSelection)
  const geolocation = useGeolocation(fake.context)
  return (
    <div>
      <MapView
        containerRef={containerRef}
        isDrawing={aoi.isDrawing}
        hasAoi={aoi.aoi !== null}
        onStartDrawing={aoi.startDrawing}
        onCancelDrawing={aoi.cancelDrawing}
        onDeleteAoi={aoi.deleteAoi}
        isLocating={geolocation.isLocating}
        locateError={geolocation.error}
        onLocate={geolocation.locate}
      />
      <Sidebar
        activeTab={activeTab}
        onActiveTabChange={setActiveTab}
        isBaseLayerVisible={aoi.isBaseLayerVisible}
        onBaseLayerVisibleChange={aoi.setBaseLayerVisible}
        meteo={meteo}
        mapSelection={mapSelection}
        aoi={aoi.aoi}
      />
    </div>
  )
}

function renderHarness() {
  const fake = createFakeMapContext()
  render(<Harness fake={fake} />)
  return fake
}

async function waitForReadyToLoad() {
  await waitFor(() => expect(screen.getByLabelText('Max age tolerance')).toBeInTheDocument())
  // canLoadLayer also requires a tolerance; the variable/context auto-select
  // from the single-context fixture above, but the tolerance never does.
  fireEvent.change(screen.getByLabelText('Max age tolerance'), { target: { value: 'exact' } })
  await waitFor(() => expect(screen.getByRole('button', { name: /load layer/i })).toBeEnabled())
}

function mockLayerResponse(features: LayerFeatureCollection['features']) {
  vi.mocked(fetchLayerObservations).mockImplementation(async (query) => ({
    ok: true,
    data: layerCollection(features, query),
  }))
}

/**
 * Arms exactly one `fetchLayerObservations` call to hang until
 * `resolveWith`/`rejectWith` is called - for exercising what happens to the
 * current selection *while* a refresh is still in flight (see hooks/
 * useMeteoLayer.ts, the `mapSelectionRef` fix).
 */
function armDeferredLayerResponse() {
  let resolveResult!: (result: ApiResult<LayerFeatureCollection>) => void
  let capturedQuery!: LayerQuery
  const promise = new Promise<ApiResult<LayerFeatureCollection>>((resolve) => {
    resolveResult = resolve
  })
  vi.mocked(fetchLayerObservations).mockImplementationOnce((query) => {
    capturedQuery = query
    return promise
  })
  return {
    resolveWith: (features: LayerFeatureCollection['features']) =>
      resolveResult({ ok: true, data: layerCollection(features, capturedQuery) }),
  }
}

function drawAoi(fake: FakeMapContext) {
  fireEvent.click(screen.getByRole('tab', { name: 'Explore' }))
  fireEvent.click(screen.getByRole('button', { name: /^draw aoi$/i }))
  const ring = [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]] as [number, number][]
  const feature = new Feature({ geometry: new Polygon([ring]) })
  act(() => {
    fake.context.draw.dispatchEvent({ type: 'drawend', feature } as never)
  })
}

function selectStationByClick(fake: FakeMapContext, pkid: number) {
  fake.setHits([{ feature: fakeStationFeature(pkid), layer: 'meteo' }])
  act(() => fake.click())
}

function selectAoiByClick(fake: FakeMapContext) {
  fake.setHits([{ feature: {} as never, layer: 'aoi' }])
  act(() => fake.click())
}

beforeEach(() => {
  vi.mocked(fetchVariables).mockResolvedValue({ ok: true, data: VARIABLES })
  vi.mocked(fetchAvailability).mockResolvedValue({ ok: true, data: AVAILABILITY })
  mockLayerResponse([])
})

afterEach(() => {
  // Not automatic here: this project imports test globals explicitly from
  // 'vitest' rather than enabling `test.globals`, which is what
  // @testing-library/react's own auto-cleanup detection relies on.
  cleanup()
  vi.clearAllMocks()
})

describe('tab switching preserves state', () => {
  it('keeps an in-progress tolerance selection across a switch to Details and back', async () => {
    renderHarness()
    await waitForReadyToLoad()

    const toleranceSelect = screen.getByLabelText('Max age tolerance') as HTMLSelectElement
    fireEvent.change(toleranceSelect, { target: { value: '15m' } })
    expect(toleranceSelect.value).toBe('15m')

    fireEvent.click(screen.getByRole('tab', { name: 'Details' }))
    // Explore's panel stays mounted (see Tabs.tsx) - hidden, not removed -
    // which is exactly why the selection below survives the round trip.
    expect(document.getElementById('tabpanel-explore')).toHaveAttribute('hidden')

    fireEvent.click(screen.getByRole('tab', { name: 'Explore' }))
    expect((screen.getByLabelText('Max age tolerance') as HTMLSelectElement).value).toBe('15m')
  })
})

describe('layer expand/collapse is independent of visibility', () => {
  it('collapsing the controls does not change layer visibility, and vice versa', async () => {
    renderHarness()
    await waitForReadyToLoad()

    const visibilityCheckbox = screen.getByRole('checkbox', { name: 'Show layer' })
    expect(visibilityCheckbox).toBeChecked()
    expect(screen.getByLabelText('Variable')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /hide controls/i }))
    expect(screen.queryByLabelText('Variable')).not.toBeInTheDocument()
    expect(visibilityCheckbox).toBeChecked() // unaffected by collapsing controls

    fireEvent.click(visibilityCheckbox)
    expect(visibilityCheckbox).not.toBeChecked()
    expect(screen.queryByLabelText('Variable')).not.toBeInTheDocument() // still collapsed

    fireEvent.click(screen.getByRole('button', { name: /show controls/i }))
    expect(screen.getByLabelText('Variable')).toBeInTheDocument()
    expect(visibilityCheckbox).not.toBeChecked() // unaffected by expanding controls
  })
})

describe('station selection: close then reselect the same station reopens Details', () => {
  it('reopens the same station on a second click after Close', async () => {
    const fake = renderHarness()
    await waitForReadyToLoad()
    mockLayerResponse([stationFeature(7, 'Firenze', 300)])
    fireEvent.click(screen.getByRole('button', { name: /load layer/i }))
    await waitFor(() => expect(screen.getByText(/1 station shown/i)).toBeInTheDocument())

    fake.setHits([{ feature: fakeStationFeature(7), layer: 'meteo' }])
    act(() => fake.click())

    expect(await screen.findByRole('tabpanel', { name: 'Details' })).not.toHaveProperty('hidden', true)
    expect(screen.getByText(/Firenze/)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Close' }))
    expect(screen.getByText('Nothing selected')).toBeInTheDocument()

    act(() => fake.click()) // same hits still configured: clicking station 7 again
    expect(screen.getByText(/Firenze/)).toBeInTheDocument()
  })
})

describe('AOI drawing is not interrupted by meteo marker clicks', () => {
  it('ignores a marker click while drawing, then finishes the AOI and opens its detail', async () => {
    const fake = renderHarness()
    await waitForReadyToLoad()

    fireEvent.click(screen.getByRole('button', { name: /^draw aoi$/i }))
    expect(fake.context.draw.getActive()).toBe(true)

    // A marker click during drawing must change nothing.
    fake.setHits([{ feature: fakeStationFeature(7), layer: 'meteo' }])
    act(() => fake.click())
    expect(screen.getByRole('tab', { name: 'Explore' })).toHaveAttribute('aria-selected', 'true')

    const ring = [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]] as [number, number][]
    const feature = new Feature({ geometry: new Polygon([ring]) })
    act(() => {
      fake.context.draw.dispatchEvent({ type: 'drawend', feature } as never)
    })

    expect(fake.context.draw.getActive()).toBe(false)
    expect(await screen.findByRole('tab', { name: 'Details' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByRole('heading', { name: 'Area of Interest detail' })).toBeInTheDocument()
  })
})

describe('multiple elements under the same click', () => {
  it('shows a chooser and lets the user pick which one to inspect', async () => {
    const fake = renderHarness()
    await waitForReadyToLoad()
    mockLayerResponse([stationFeature(7, 'Firenze', 300)])
    fireEvent.click(screen.getByRole('button', { name: /load layer/i }))
    await waitFor(() => expect(screen.getByText(/1 station shown/i)).toBeInTheDocument())

    fake.setHits([
      { feature: fakeStationFeature(7), layer: 'meteo' },
      { feature: {} as never, layer: 'aoi' },
    ])
    act(() => fake.click())

    const chooser = await screen.findByRole('heading', { name: 'Multiple items here' })
    const chooserSection = chooser.closest('section')!
    expect(within(chooserSection).getByText(/Firenze/)).toBeInTheDocument()
    expect(within(chooserSection).getByText('Area of Interest')).toBeInTheDocument()

    fireEvent.click(within(chooserSection).getByText(/Firenze/))
    expect(screen.getByRole('heading', { name: 'Station detail' })).toBeInTheDocument()
  })
})

describe('legend after a failed refresh', () => {
  it('keeps describing the previously loaded layer, with an error and a stale notice', async () => {
    renderHarness()
    await waitForReadyToLoad()
    mockLayerResponse([stationFeature(1, 'Station A', 300), stationFeature(2, 'Station B', 310)])
    fireEvent.click(screen.getByRole('button', { name: /load layer/i }))
    await waitFor(() => expect(screen.getByText(/2 stations shown/i)).toBeInTheDocument())
    expect(screen.getByText(/Displayed: Temperature\/air temperature/)).toBeInTheDocument()

    vi.mocked(fetchLayerObservations).mockResolvedValue({
      ok: false,
      error: { kind: 'network', message: 'offline' },
    })
    fireEvent.click(screen.getByRole('button', { name: /refresh layer/i }))

    await waitFor(() => expect(screen.getByText(/Backend unavailable: offline/)).toBeInTheDocument())
    expect(screen.getByText(/still shows the previous selection/i)).toBeInTheDocument()
    // The legend keeps describing what actually loaded (2 stations' range),
    // not an empty/blank state from the failed attempt.
    expect(screen.getByText(/Displayed: Temperature\/air temperature/)).toBeInTheDocument()
  })
})

describe('"Changes not applied" indicator', () => {
  it('appears once the tolerance changes, and disappears once the change is applied', async () => {
    renderHarness()
    await waitForReadyToLoad()
    fireEvent.click(screen.getByRole('button', { name: /load layer/i }))
    await waitFor(() => expect(screen.getByText(/0 stations shown|No stations matched/i)).toBeInTheDocument())
    expect(screen.queryByText('Changes not applied')).not.toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Max age tolerance'), { target: { value: '15m' } })
    expect(screen.getByText('Changes not applied')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /refresh layer/i }))
    await waitFor(() => expect(screen.queryByText('Changes not applied')).not.toBeInTheDocument())
  })
})

describe('Custom tolerance mode', () => {
  it('shows the free-form field, keeping the current value, when Custom is chosen after a preset', async () => {
    renderHarness()
    await waitForReadyToLoad() // leaves the preset select on 'exact' (0 s)

    const presetSelect = screen.getByLabelText('Max age tolerance') as HTMLSelectElement
    expect(screen.queryByLabelText('Custom tolerance (seconds)')).not.toBeInTheDocument()

    fireEvent.change(presetSelect, { target: { value: 'custom' } })

    const customInput = screen.getByLabelText('Custom tolerance (seconds)') as HTMLInputElement
    expect(customInput).toBeInTheDocument()
    expect(customInput.value).toBe('0') // the value 'exact' had set, preserved exactly

    fireEvent.change(customInput, { target: { value: '120' } })
    expect(customInput.value).toBe('120')
    expect(screen.getByLabelText('Custom tolerance (seconds)')).toBeInTheDocument() // still shown
  })

  it('does not leave Custom mode when the typed value happens to equal a preset', async () => {
    renderHarness()
    await waitForReadyToLoad()
    fireEvent.change(screen.getByLabelText('Max age tolerance'), { target: { value: 'custom' } })

    const customInput = screen.getByLabelText('Custom tolerance (seconds)') as HTMLInputElement
    // 900 is exactly the '15 min' preset's value - typing it must not hide
    // the field or silently switch the preset select away from Custom.
    fireEvent.change(customInput, { target: { value: '900' } })

    expect((screen.getByLabelText('Max age tolerance') as HTMLSelectElement).value).toBe('custom')
    expect(screen.getByLabelText('Custom tolerance (seconds)')).toBeInTheDocument()
    expect((screen.getByLabelText('Custom tolerance (seconds)') as HTMLInputElement).value).toBe('900')
  })

  it('survives a tab switch and collapsing/expanding the layer controls', async () => {
    renderHarness()
    await waitForReadyToLoad()
    fireEvent.change(screen.getByLabelText('Max age tolerance'), { target: { value: 'custom' } })
    fireEvent.change(screen.getByLabelText('Custom tolerance (seconds)'), { target: { value: '42' } })

    // Round-trip through Details (Explore's body is not unmounted, only hidden).
    fireEvent.click(screen.getByRole('tab', { name: 'Details' }))
    fireEvent.click(screen.getByRole('tab', { name: 'Explore' }))
    expect((screen.getByLabelText('Max age tolerance') as HTMLSelectElement).value).toBe('custom')
    expect((screen.getByLabelText('Custom tolerance (seconds)') as HTMLInputElement).value).toBe('42')

    // Collapsing the layer's controls unmounts TimeControls entirely (see
    // MeteoLayerSection.tsx); the mode/value must live above it.
    fireEvent.click(screen.getByRole('button', { name: /hide controls/i }))
    expect(screen.queryByLabelText('Max age tolerance')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /show controls/i }))
    expect((screen.getByLabelText('Max age tolerance') as HTMLSelectElement).value).toBe('custom')
    expect((screen.getByLabelText('Custom tolerance (seconds)') as HTMLInputElement).value).toBe('42')
  })
})

describe('current selection during an in-flight refresh', () => {
  it('keeps a newly selected AOI, even though the response omits the previously selected station', async () => {
    const fake = renderHarness()
    drawAoi(fake) // exists throughout; not affected by loading a layer.

    fireEvent.click(screen.getByRole('tab', { name: 'Explore' }))
    await waitForReadyToLoad()
    mockLayerResponse([stationFeature(1, 'Station A', 300)])
    fireEvent.click(screen.getByRole('button', { name: /load layer/i }))
    await waitFor(() => expect(screen.getByText(/1 station shown/i)).toBeInTheDocument())

    selectStationByClick(fake, 1)
    expect(await screen.findByText(/Station A/)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: 'Explore' }))
    const pending = armDeferredLayerResponse()
    fireEvent.click(screen.getByRole('button', { name: /refresh layer/i }))
    await waitFor(() => expect(screen.getByText(/loading observations/i)).toBeInTheDocument())

    // The AOI is selected while the request for A's refresh is in flight.
    selectAoiByClick(fake)
    fireEvent.click(screen.getByRole('tab', { name: 'Details' }))
    expect(screen.getByRole('heading', { name: 'Area of Interest detail' })).toBeInTheDocument()

    // The response does not include station 1 at all.
    await act(async () => {
      pending.resolveWith([stationFeature(2, 'Station B', 310)])
    })
    await waitFor(() => expect(screen.getByText(/1 station shown/i)).toBeInTheDocument())
    expect(screen.getByRole('heading', { name: 'Area of Interest detail' })).toBeInTheDocument()
  })

  it('keeps a newly selected station if it is present in the response', async () => {
    const fake = renderHarness()
    await waitForReadyToLoad()
    mockLayerResponse([stationFeature(1, 'Station A', 300)])
    fireEvent.click(screen.getByRole('button', { name: /load layer/i }))
    await waitFor(() => expect(screen.getByText(/1 station shown/i)).toBeInTheDocument())

    selectStationByClick(fake, 1)
    expect(await screen.findByText(/Station A/)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: 'Explore' }))
    const pending = armDeferredLayerResponse()
    fireEvent.click(screen.getByRole('button', { name: /refresh layer/i }))

    // Station B is selected instead, while A's refresh is still in flight.
    selectStationByClick(fake, 2)
    fireEvent.click(screen.getByRole('tab', { name: 'Details' }))

    // The response no longer includes A at all - only checking A's presence
    // (the selection captured when the request started) would wrongly
    // clear B, which *is* in this response.
    await act(async () => {
      pending.resolveWith([stationFeature(2, 'Station B', 310)])
    })
    await waitFor(() => expect(screen.getByText(/1 station shown/i)).toBeInTheDocument())
    expect(screen.getByText(/Station B/)).toBeInTheDocument()
  })

  it('closes the detail when the currently selected station is not in the response', async () => {
    const fake = renderHarness()
    await waitForReadyToLoad()
    mockLayerResponse([stationFeature(1, 'Station A', 300)])
    fireEvent.click(screen.getByRole('button', { name: /load layer/i }))
    await waitFor(() => expect(screen.getByText(/1 station shown/i)).toBeInTheDocument())

    selectStationByClick(fake, 1)
    expect(await screen.findByText(/Station A/)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: 'Explore' }))
    const pending = armDeferredLayerResponse()
    fireEvent.click(screen.getByRole('button', { name: /refresh layer/i }))
    fireEvent.click(screen.getByRole('tab', { name: 'Details' }))

    // Selection is left untouched while waiting; the response simply no
    // longer includes station A.
    await act(async () => {
      pending.resolveWith([stationFeature(2, 'Station B', 310)])
    })
    await waitFor(() => expect(screen.getByText('Nothing selected')).toBeInTheDocument())
  })

  it('does not reopen a detail the user closed manually while the request was in flight', async () => {
    const fake = renderHarness()
    await waitForReadyToLoad()
    mockLayerResponse([stationFeature(1, 'Station A', 300)])
    fireEvent.click(screen.getByRole('button', { name: /load layer/i }))
    await waitFor(() => expect(screen.getByText(/1 station shown/i)).toBeInTheDocument())

    selectStationByClick(fake, 1)
    expect(await screen.findByText(/Station A/)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: 'Explore' }))
    const pending = armDeferredLayerResponse()
    fireEvent.click(screen.getByRole('button', { name: /refresh layer/i }))

    fireEvent.click(screen.getByRole('tab', { name: 'Details' }))
    fireEvent.click(screen.getByRole('button', { name: 'Close' }))
    expect(screen.getByText('Nothing selected')).toBeInTheDocument()

    // Station A is still present in the response - the fix must not use
    // its presence as a reason to reopen a detail the user closed.
    await act(async () => {
      pending.resolveWith([stationFeature(1, 'Station A', 300)])
    })
    await waitFor(() => expect(screen.getByText(/1 station shown/i)).toBeInTheDocument())
    expect(screen.getByText('Nothing selected')).toBeInTheDocument()
  })
})
