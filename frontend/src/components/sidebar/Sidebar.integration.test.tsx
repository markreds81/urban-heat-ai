// @vitest-environment jsdom
import { useRef, useState } from 'react'

import Feature from 'ol/Feature'
import Polygon from 'ol/geom/Polygon'
import type CircleStyle from 'ol/style/Circle'
import type Style from 'ol/style/Style'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { MapView } from '../map/MapView'
import { useAoiMap } from '../../hooks/useAoiMap'
import { useGeolocation } from '../../hooks/useGeolocation'
import { useMapSelection } from '../../hooks/useMapSelection'
import { useMeteoLayer } from '../../hooks/useMeteoLayer'
import { createFakeMapContext, fakeStationFeature, type FakeMapContext } from '../../testSupport/fakeMapContext'
import type {
  AvailabilityOut, AvailabilityScope, ContextOut, InstantAvailabilityOut, LayerFeatureCollection,
  LayerFeatureProperties, VariablesOut,
} from '../../types/meteo'
import type { ApiResult, GeoScope, LayerQuery } from '../../api/meteoClient'
import { AREZZO_CENTER_LON_LAT } from '../../map/config'
import { UNSCALED_COLOR } from '../../utils/valueScale'
import { Sidebar, type SidebarTabId } from './Sidebar'

vi.mock('../../api/meteoClient', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/meteoClient')>()
  return {
    ...actual,
    fetchVariables: vi.fn(),
    fetchAvailability: vi.fn(),
    fetchLayerObservations: vi.fn(),
    fetchAvailabilityBuckets: vi.fn(),
    fetchInstantAvailability: vi.fn(),
    fetchStationObservations: vi.fn(),
  }
})

import {
  fetchAvailability, fetchAvailabilityBuckets, fetchInstantAvailability, fetchLayerObservations,
  fetchStationObservations, fetchVariables,
} from '../../api/meteoClient'

const TEMPERATURE = { code: 'AIR_TEMP', display_name: 'Air temperature', unit: '°C', description: null, is_circular: false }
const HUMIDITY = { code: 'REL_HUMIDITY', display_name: 'Relative humidity', unit: '%', description: null, is_circular: false }
const WIND_DIRECTION = { code: 'WIND_DIRECTION', display_name: 'Wind direction', unit: '°', description: null, is_circular: true }
const VARIABLE_BY_CODE: Record<string, typeof TEMPERATURE> = {
  AIR_TEMP: TEMPERATURE, REL_HUMIDITY: HUMIDITY, WIND_DIRECTION,
}

const VARIABLES: VariablesOut = { variables: [TEMPERATURE, HUMIDITY, WIND_DIRECTION] }

const SOURCE = { pkid: 6, code: 'MH', display_name: 'MeteoHub' }

/** The scope echo of the real backend for the request's scope. */
function echoScope(scope: GeoScope | undefined): AvailabilityScope {
  const none = { network: null, source: null, spatial_mode: 'none' as const, bbox: null, circle: null }
  if (scope?.kind === 'bbox') {
    return { ...none, spatial_mode: 'bbox', bbox: scope.bbox }
  }
  if (scope?.kind === 'radius') {
    return {
      ...none, spatial_mode: 'circle',
      circle: { center: AREZZO_CENTER_LON_LAT, radius_km: scope.radiusKm, crs: 'EPSG:4326' },
    }
  }
  return none
}

const CONTEXT_2M: ContextOut = {
  code: 'INSTANT_2M', processing: 'instant', period_seconds: null, level_type: 'height_above_ground', level_height: 2,
  description: 'Instantaneous value at 2 m above ground',
}
const NETWORK = { pkid: 6, code: 'SIR', display_name: 'SIR Toscana' }

const AVAILABILITY: AvailabilityOut = {
  variable: TEMPERATURE,
  filters: { station: null, ...echoScope(undefined) },
  count: 10,
  first_observed_at: '2026-08-01T00:00:00Z',
  last_observed_at: '2026-08-07T23:55:00Z',
}

function availabilityFor(code: string, lastObservedAt = '2026-08-07T23:55:00Z', count = 10): AvailabilityOut {
  return { ...AVAILABILITY, variable: VARIABLE_BY_CODE[code]!, count, last_observed_at: lastObservedAt }
}

// Echoes the actual request back into `meta`, like the real backend does -
// a canned max_age_seconds/at/variable regardless of what was asked for
// would make hasUnappliedChanges compare against the wrong baseline.
function layerCollection(features: LayerFeatureCollection['features'], query: LayerQuery): LayerFeatureCollection {
  return {
    type: 'FeatureCollection',
    features,
    meta: {
      variable: VARIABLE_BY_CODE[query.variableCode]!,
      at: query.at,
      max_age_seconds: query.maxAgeSeconds,
      scope: echoScope(query.scope),
    },
  }
}

function stationFeature(pkid: number, name: string, value: number, overrides: Partial<LayerFeatureProperties> = {}) {
  return {
    type: 'Feature' as const,
    geometry: { type: 'Point' as const, coordinates: [11 + pkid, 43] as [number, number] },
    properties: {
      station_pkid: pkid,
      station_code: `SIR-${pkid}`,
      station_display_name: name,
      station_elevation: null,
      source: SOURCE,
      network: NETWORK,
      observation_pkid: pkid * 100,
      variable_code: 'AIR_TEMP',
      variable_display_name: 'Air temperature',
      value,
      unit: '°C',
      context: CONTEXT_2M,
      observed_at: '2026-08-07T23:55:00Z',
      registered_at: null,
      age_seconds: 0,
      ...overrides,
    },
  }
}

const STATION_REF = { pkid: 1, code: 'SIR-1', display_name: 'Station A', source: SOURCE, network: NETWORK }


function observation(pkid: number, observedAt: string, value: number) {
  return { pkid, observed_at: observedAt, registered_at: null, value, context_code: CONTEXT_2M.code }
}

function Harness({ fake }: { fake: FakeMapContext }) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const [activeTab, setActiveTab] = useState<SidebarTabId>('explore')
  const mapSelection = useMapSelection(fake.context, () => setActiveTab('details'))
  const aoi = useAoiMap(fake.context, mapSelection)
  const meteo = useMeteoLayer(fake.context, mapSelection, aoi.aoi?.boundingBox ?? null)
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
  // The tolerance defaults to '15 min'; switching to 'exact' gives the tests
  // below a known value that differs from the default.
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

interface RawBucket {
  start: string
  end: string
  station_count: number
  observation_count: number
}

/** Arms `fetchAvailabilityBuckets` to return `day`/`hour` buckets depending
 * on the requested granularity - persists until overridden again (the
 * `beforeEach` default, empty buckets, applies to any test that doesn't
 * call this). */
function armBuckets({ day, hour }: { day?: RawBucket[]; hour?: RawBucket[] }) {
  vi.mocked(fetchAvailabilityBuckets).mockImplementation(async (query) => ({
    ok: true,
    data: {
      variable: VARIABLE_BY_CODE[query.variableCode]!, granularity: query.granularity,
      start: query.start, end: query.end,
      scope: echoScope(query.scope),
      buckets: query.granularity === 'day' ? (day ?? []) : (hour ?? []),
    },
  }))
}

async function loadStationA(fake: FakeMapContext) {
  await waitForReadyToLoad()
  mockLayerResponse([stationFeature(1, 'Station A', 30)])
  fireEvent.click(screen.getByRole('button', { name: /load layer/i }))
  await waitFor(() => expect(screen.getByText(/1 station shown/i)).toBeInTheDocument())
  selectStationByClick(fake, 1)
  await screen.findByText(/Station A/)
}

beforeEach(() => {
  vi.mocked(fetchVariables).mockResolvedValue({ ok: true, data: VARIABLES })
  vi.mocked(fetchAvailability).mockImplementation(async (code) => ({ ok: true, data: availabilityFor(code) }))
  mockLayerResponse([])
  // Default "no data" responses for the Data availability section - tests
  // that exercise the calendar/hour grid/instant summary specifically
  // override these with mockImplementationOnce.
  vi.mocked(fetchAvailabilityBuckets).mockImplementation(async (query) => ({
    ok: true,
    data: {
      variable: VARIABLE_BY_CODE[query.variableCode]!, granularity: query.granularity,
      start: query.start, end: query.end,
      scope: echoScope(query.scope),
      buckets: [],
    },
  }))
  vi.mocked(fetchInstantAvailability).mockImplementation(async (query) => ({
    ok: true,
    data: {
      variable: VARIABLE_BY_CODE[query.variableCode]!, at: query.at, max_age_seconds: query.maxAgeSeconds,
      scope: echoScope(query.scope),
      exact_station_count: 0, window_station_count: 0,
    },
  }))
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
    mockLayerResponse([stationFeature(7, 'Firenze', 30)])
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
    mockLayerResponse([stationFeature(7, 'Firenze', 30)])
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
    mockLayerResponse([stationFeature(1, 'Station A', 30), stationFeature(2, 'Station B', 31)])
    fireEvent.click(screen.getByRole('button', { name: /load layer/i }))
    await waitFor(() => expect(screen.getByText(/2 stations shown/i)).toBeInTheDocument())
    expect(screen.getByText(/Displayed: Air temperature/)).toBeInTheDocument()

    vi.mocked(fetchLayerObservations).mockResolvedValue({
      ok: false,
      error: { kind: 'network', message: 'offline' },
    })
    fireEvent.click(screen.getByRole('button', { name: /refresh layer/i }))

    await waitFor(() => expect(screen.getByText(/Backend unavailable: offline/)).toBeInTheDocument())
    expect(screen.getByText(/still shows the previous selection/i)).toBeInTheDocument()
    // The legend keeps describing what actually loaded (2 stations' range),
    // not an empty/blank state from the failed attempt.
    expect(screen.getByText(/Displayed: Air temperature/)).toBeInTheDocument()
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

describe('default tolerance', () => {
  it('proposes the 15 min preset and allows loading without touching it', async () => {
    renderHarness()
    await waitFor(() => expect(screen.getByLabelText('Max age tolerance')).toBeInTheDocument())
    expect((screen.getByLabelText('Max age tolerance') as HTMLSelectElement).value).toBe('15m')
    expect(screen.queryByLabelText('Custom tolerance (seconds)')).not.toBeInTheDocument()
    await waitFor(() => expect(screen.getByRole('button', { name: /load layer/i })).toBeEnabled())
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
    mockLayerResponse([stationFeature(1, 'Station A', 30)])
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
      pending.resolveWith([stationFeature(2, 'Station B', 31)])
    })
    await waitFor(() => expect(screen.getByText(/1 station shown/i)).toBeInTheDocument())
    expect(screen.getByRole('heading', { name: 'Area of Interest detail' })).toBeInTheDocument()
  })

  it('keeps a newly selected station if it is present in the response', async () => {
    const fake = renderHarness()
    await waitForReadyToLoad()
    mockLayerResponse([stationFeature(1, 'Station A', 30)])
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
      pending.resolveWith([stationFeature(2, 'Station B', 31)])
    })
    await waitFor(() => expect(screen.getByText(/1 station shown/i)).toBeInTheDocument())
    expect(screen.getByText(/Station B/)).toBeInTheDocument()
  })

  it('closes the detail when the currently selected station is not in the response', async () => {
    const fake = renderHarness()
    await waitForReadyToLoad()
    mockLayerResponse([stationFeature(1, 'Station A', 30)])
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
      pending.resolveWith([stationFeature(2, 'Station B', 31)])
    })
    await waitFor(() => expect(screen.getByText('Nothing selected')).toBeInTheDocument())
  })

  it('does not reopen a detail the user closed manually while the request was in flight', async () => {
    const fake = renderHarness()
    await waitForReadyToLoad()
    mockLayerResponse([stationFeature(1, 'Station A', 30)])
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
      pending.resolveWith([stationFeature(1, 'Station A', 30)])
    })
    await waitFor(() => expect(screen.getByText(/1 station shown/i)).toBeInTheDocument())
    expect(screen.getByText('Nothing selected')).toBeInTheDocument()
  })
})

describe('Data availability: calendar navigation and day/hour selection', () => {
  const dayBucket = { start: '2026-08-03T00:00:00Z', end: '2026-08-04T00:00:00Z', station_count: 5, observation_count: 12 }
  const hourBucket = { start: '2026-08-03T14:00:00Z', end: '2026-08-03T15:00:00Z', station_count: 41, observation_count: 120 }

  it('shows the month containing the current reference instant, lets me pick a day then an hour, and never loads the layer by itself', async () => {
    armBuckets({ day: [dayBucket], hour: [hourBucket] })
    renderHarness()
    await waitForReadyToLoad() // atInput becomes 2026-08-07T23:55 (from the availability fixture)

    expect(await screen.findByText('August 2026')).toBeInTheDocument()
    const dayCell = await screen.findByRole('button', { name: /5 stations, 12 observations/i })
    expect(dayCell.tagName).toBe('BUTTON')

    fireEvent.click(dayCell)
    const hourCell = await screen.findByRole('button', { name: /41 stations, 120 observations/i })
    expect(hourCell.tagName).toBe('BUTTON')

    fireEvent.click(hourCell)
    expect((screen.getByLabelText('Reference instant (UTC)') as HTMLInputElement).value).toBe('2026-08-03T14:00')
    expect(fetchLayerObservations).not.toHaveBeenCalled()
  })

  it('navigating to the next month re-fetches daily buckets for it and clears the selected day', async () => {
    armBuckets({ day: [dayBucket], hour: [hourBucket] })
    renderHarness()
    await waitForReadyToLoad()

    const dayCell = await screen.findByRole('button', { name: /5 stations/i })
    fireEvent.click(dayCell)
    await screen.findByRole('button', { name: /41 stations/i })

    vi.mocked(fetchAvailabilityBuckets).mockClear()
    fireEvent.click(screen.getByRole('button', { name: 'Next month' }))

    expect(await screen.findByText('September 2026')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /41 stations/i })).not.toBeInTheDocument()
    const dayCalls = vi.mocked(fetchAvailabilityBuckets).mock.calls.filter(([q]) => q.granularity === 'day')
    expect(dayCalls.at(-1)?.[0].start).toBe('2026-09-01T00:00:00Z')
    expect(dayCalls.at(-1)?.[0].end).toBe('2026-10-01T00:00:00Z')
  })

  it('keeps the selected day and hour grid when switching to Details and back', async () => {
    armBuckets({ day: [dayBucket], hour: [hourBucket] })
    renderHarness()
    await waitForReadyToLoad()

    fireEvent.click(await screen.findByRole('button', { name: /5 stations/i }))
    await screen.findByRole('button', { name: /41 stations/i })

    fireEvent.click(screen.getByRole('tab', { name: 'Details' }))
    fireEvent.click(screen.getByRole('tab', { name: 'Explore' }))

    expect(screen.getByRole('button', { name: /41 stations/i })).toBeInTheDocument()
  })

  it('does not silently replace a manually chosen reference instant when a new availability response arrives', async () => {
    renderHarness()
    await waitForReadyToLoad()

    fireEvent.change(screen.getByLabelText('Reference instant (UTC)'), { target: { value: '2026-08-02T09:30' } })
    armBuckets({ day: [dayBucket] })
    fireEvent.click(screen.getByRole('button', { name: 'Next month' }))
    await screen.findByText('September 2026')

    expect((screen.getByLabelText('Reference instant (UTC)') as HTMLInputElement).value).toBe('2026-08-02T09:30')
  })
})

describe('Data availability: independence from the applied layer', () => {
  it('updates the calendar/instant summary for an in-preparation variable change without touching the applied legend', async () => {
    renderHarness()
    await waitForReadyToLoad()
    mockLayerResponse([stationFeature(1, 'Station A', 30)])
    fireEvent.click(screen.getByRole('button', { name: /load layer/i }))
    await waitFor(() => expect(screen.getByText(/1 station shown/i)).toBeInTheDocument())
    expect(screen.getByText(/Displayed: Air temperature/)).toBeInTheDocument()

    vi.mocked(fetchInstantAvailability).mockClear()
    fireEvent.change(screen.getByLabelText('Reference instant (UTC)'), { target: { value: '2026-08-02T09:30' } })

    // Changing the in-preparation instant re-fetches the instant summary...
    await waitFor(() => expect(fetchInstantAvailability).toHaveBeenCalled())
    // ...but the already-applied layer/legend must be completely unaffected
    // by an in-preparation change that was never loaded.
    expect(screen.getByText(/1 station shown/i)).toBeInTheDocument()
    expect(screen.getByText(/Displayed: Air temperature/)).toBeInTheDocument()
    expect(screen.getByText('Changes not applied')).toBeInTheDocument()
  })
})

describe('Data availability: instant summary correctness', () => {
  it('keeps only the latest instant summary when an older request resolves after a newer one (out-of-order responses)', async () => {
    renderHarness()
    await waitForReadyToLoad()

    const deferred: Array<() => void> = []
    vi.mocked(fetchInstantAvailability).mockImplementation(
      (query) =>
        new Promise((resolve) => {
          const n = deferred.length + 1
          deferred.push(() =>
            resolve({
              ok: true,
              data: {
                variable: AVAILABILITY.variable, at: query.at, max_age_seconds: query.maxAgeSeconds,
                scope: echoScope(undefined),
                exact_station_count: n, window_station_count: n,
              },
            }),
          )
        }),
    )

    fireEvent.change(screen.getByLabelText('Reference instant (UTC)'), { target: { value: '2026-08-03T10:00' } })
    await waitFor(() => expect(deferred).toHaveLength(1))
    fireEvent.change(screen.getByLabelText('Reference instant (UTC)'), { target: { value: '2026-08-03T11:00' } })
    await waitFor(() => expect(deferred).toHaveLength(2))

    // The newer (2nd) request resolves first; the stale 1st one resolves after.
    await act(async () => deferred[1]!())
    await waitFor(() => expect(screen.getByText(/Exactly at 11:00 UTC/)).toBeInTheDocument())
    await act(async () => deferred[0]!())

    expect(screen.getByText(/Exactly at 11:00 UTC/)).toBeInTheDocument()
    expect(screen.getAllByText('2 stations')).toHaveLength(2) // exact and window both echo the 2nd (latest) request
  })

  it('shows an error without displaying a stale or misleading station count', async () => {
    renderHarness()
    await waitForReadyToLoad()

    vi.mocked(fetchInstantAvailability).mockResolvedValue({ ok: false, error: { kind: 'network', message: 'offline' } })
    fireEvent.change(screen.getByLabelText('Reference instant (UTC)'), { target: { value: '2026-08-03T10:00' } })

    await waitFor(() => expect(screen.getByText(/Backend unavailable: offline/)).toBeInTheDocument())
    expect(screen.queryByText(/\d+ stations$/)).not.toBeInTheDocument()
  })
})

describe('Geographic scope', () => {
  it('disables "Area of interest" until an AOI is drawn, and scopes availability requests to its bounding box once selected', async () => {
    const fake = renderHarness()
    await waitForReadyToLoad()

    const aoiRadio = screen.getByRole('radio', { name: /area of interest/i })
    expect(aoiRadio).toBeDisabled()

    drawAoi(fake)
    fireEvent.click(screen.getByRole('tab', { name: 'Explore' }))
    expect(aoiRadio).toBeEnabled()

    vi.mocked(fetchAvailabilityBuckets).mockClear()
    fireEvent.click(aoiRadio)

    await waitFor(() =>
      expect(vi.mocked(fetchAvailabilityBuckets).mock.calls.some(([q]) => q.scope?.kind === 'bbox')).toBe(true),
    )
    expect(screen.getByText(/AOI bounding box, not an exact filter/i)).toBeInTheDocument()
  })

  it('never changes counts to the AOI bbox until the layer is explicitly reloaded, even after selecting "Area of interest"', async () => {
    const fake = renderHarness()
    drawAoi(fake)
    fireEvent.click(screen.getByRole('tab', { name: 'Explore' }))
    await waitForReadyToLoad()
    mockLayerResponse([stationFeature(1, 'Station A', 30)])
    fireEvent.click(screen.getByRole('button', { name: /load layer/i }))
    await waitFor(() => expect(screen.getByText(/1 station shown/i)).toBeInTheDocument())
    const appliedScope = () => screen.getByText('Displayed geographic scope').closest('.property')!.querySelector('.property__value')!.textContent
    expect(appliedScope()).toMatch(/Entire network/)

    fireEvent.click(screen.getByRole('radio', { name: /area of interest/i }))
    // Selecting the new scope alone must not reload the map layer.
    expect(fetchLayerObservations).toHaveBeenCalledTimes(1)
    expect(appliedScope()).toMatch(/Entire network/) // still describing the applied (old) scope
    expect(screen.getByText('Changes not applied')).toBeInTheDocument()
  })

  it('marks the layer as having unapplied changes and blocks reloading when the AOI is deleted while scoped to it', async () => {
    const fake = renderHarness()
    drawAoi(fake)
    fireEvent.click(screen.getByRole('tab', { name: 'Explore' }))
    await waitForReadyToLoad()
    fireEvent.click(screen.getByRole('radio', { name: /area of interest/i }))
    mockLayerResponse([stationFeature(1, 'Station A', 30)])
    fireEvent.click(screen.getByRole('button', { name: /load layer/i }))
    await waitFor(() => expect(screen.getByText(/1 station shown/i)).toBeInTheDocument())
    expect(screen.queryByText('Changes not applied')).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /delete aoi/i }))

    expect(screen.getByText('Changes not applied')).toBeInTheDocument()
    expect(screen.getByText(/Area of interest was removed/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /refresh layer/i })).toBeDisabled()
    // The previously loaded layer/legend must remain untouched.
    expect(screen.getByText(/1 station shown/i)).toBeInTheDocument()
  })
})

describe('Station observation history (Details)', () => {
  it('loads the series only on explicit action and reports the full accumulated count after paginating, without truncating silently', async () => {
    const fake = renderHarness()
    await loadStationA(fake)

    vi.mocked(fetchStationObservations).mockImplementation(async (pkid, query) => {
      const offset = query.offset ?? 0
      if (offset === 0) {
        return {
          ok: true,
          data: {
            station: { ...STATION_REF, pkid },
            variable: AVAILABILITY.variable, contexts: [CONTEXT_2M], start: query.start, end: query.end,
            pagination: { limit: 2, offset: 0, returned: 2, has_more: true },
            observations: [
              observation(1, '2026-08-07T00:00:00Z', 30),
              observation(2, '2026-08-07T01:00:00Z', 31),
            ],
          },
        }
      }
      return {
        ok: true,
        data: {
          station: { ...STATION_REF, pkid },
          variable: AVAILABILITY.variable, contexts: [CONTEXT_2M], start: query.start, end: query.end,
          pagination: { limit: 2, offset: 2, returned: 1, has_more: false },
          observations: [observation(3, '2026-08-07T02:00:00Z', 32)],
        },
      }
    })

    expect(fetchStationObservations).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: /load series/i }))
    await waitFor(() => expect(screen.getByText(/3 observations from/)).toBeInTheDocument())
    expect(fetchStationObservations).toHaveBeenCalledTimes(2)
  })

  it('stops with a clear message instead of silently truncating when the range has too many observations', async () => {
    const fake = renderHarness()
    await loadStationA(fake)

    vi.mocked(fetchStationObservations).mockImplementation(async (pkid, query) => ({
      ok: true,
      data: {
        station: { ...STATION_REF, pkid },
        variable: AVAILABILITY.variable, contexts: [CONTEXT_2M], start: query.start, end: query.end,
        pagination: { limit: 2001, offset: 0, returned: 2001, has_more: true },
        observations: Array.from({ length: 2001 }, (_, index) => observation(index, '2026-08-07T00:00:00Z', 30)),
      },
    }))

    fireEvent.click(screen.getByRole('button', { name: /load series/i }))
    await waitFor(() => expect(screen.getByText(/more than 2000 observations/i)).toBeInTheDocument())
    expect(screen.queryByRole('img', { name: /scatter of/i })).not.toBeInTheDocument()
  })

  it('shows a Celsius value exactly as returned (32.2 °C), with no Kelvin conversion', async () => {
    const fake = renderHarness()
    await loadStationA(fake)

    vi.mocked(fetchStationObservations).mockResolvedValue({
      ok: true,
      data: {
        station: STATION_REF,
        variable: AVAILABILITY.variable, contexts: [CONTEXT_2M], start: '2026-08-06T00:00:00Z', end: '2026-08-07T00:00:00Z',
        pagination: { limit: 500, offset: 0, returned: 1, has_more: false },
        observations: [observation(1, '2026-08-06T12:00:00Z', 32.2)],
      },
    })

    fireEvent.click(screen.getByRole('button', { name: /load series/i }))
    fireEvent.click(await screen.findByText('Show as a table'))
    const table = screen.getByRole('table')
    expect(within(table).getByText('32.2 °C')).toBeInTheDocument()
    expect(within(table).getByText('Not available')).toBeInTheDocument() // registered_at: null
    expect(screen.queryByText(/-240\.95|305\.35/)).not.toBeInTheDocument()
  })

  it('resets the range/results when a different station is selected', async () => {
    const fake = renderHarness()
    await waitForReadyToLoad()
    mockLayerResponse([stationFeature(1, 'Station A', 30), stationFeature(2, 'Station B', 31)])
    fireEvent.click(screen.getByRole('button', { name: /load layer/i }))
    await waitFor(() => expect(screen.getByText(/2 stations shown/i)).toBeInTheDocument())

    selectStationByClick(fake, 1)
    await screen.findByText(/Station A/)
    vi.mocked(fetchStationObservations).mockResolvedValue({
      ok: true,
      data: {
        station: STATION_REF,
        variable: AVAILABILITY.variable, contexts: [CONTEXT_2M], start: '2026-08-06T00:00:00Z', end: '2026-08-07T00:00:00Z',
        pagination: { limit: 500, offset: 0, returned: 1, has_more: false },
        observations: [observation(1, '2026-08-06T12:00:00Z', 30)],
      },
    })
    fireEvent.click(screen.getByRole('button', { name: /load series/i }))
    await waitFor(() => expect(screen.getByText(/1 observation from/)).toBeInTheDocument())

    selectStationByClick(fake, 2)
    await screen.findByText(/Station B/)
    // A fresh station's history section must not still show A's loaded series.
    expect(screen.queryByText(/1 observation from/)).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: /load series/i })).toBeInTheDocument()
  })

  it('keeps the chart/displayed range consistent with the last completed load when From/To are edited without pressing Load', async () => {
    const fake = renderHarness()
    await loadStationA(fake)

    // Set an explicit, known range before loading, rather than relying on
    // the default (which is derived from the inspected observation's own
    // instant - see hooks/useStationObservations.ts - and would make the
    // expected text below a moving target).
    fireEvent.change(screen.getByLabelText('From (UTC)'), { target: { value: '2026-08-06T00:00' } })
    fireEvent.change(screen.getByLabelText('To (UTC, exclusive)'), { target: { value: '2026-08-07T00:00' } })

    vi.mocked(fetchStationObservations).mockResolvedValue({
      ok: true,
      data: {
        station: STATION_REF,
        variable: AVAILABILITY.variable, contexts: [CONTEXT_2M], start: '2026-08-06T00:00:00Z', end: '2026-08-07T00:00:00Z',
        pagination: { limit: 500, offset: 0, returned: 1, has_more: false },
        observations: [observation(1, '2026-08-06T12:00:00Z', 30)],
      },
    })
    fireEvent.click(screen.getByRole('button', { name: /load series/i }))
    await waitFor(() => expect(screen.getByText(/1 observation from/)).toBeInTheDocument())
    expect(screen.getByText(/2026-08-06 00:00:00 UTC to 2026-08-07 00:00:00 UTC/)).toBeInTheDocument()
    expect(screen.getByText('08-06 00:00')).toBeInTheDocument()
    expect(screen.getByText('08-07 00:00')).toBeInTheDocument()

    // Edit From/To without pressing Load again.
    fireEvent.change(screen.getByLabelText('From (UTC)'), { target: { value: '2026-01-01T00:00' } })
    fireEvent.change(screen.getByLabelText('To (UTC, exclusive)'), { target: { value: '2026-01-02T00:00' } })

    // The displayed summary, chart axis and table must still describe the
    // last *completed* request, not the edited (not yet applied) inputs.
    expect(screen.getByText(/2026-08-06 00:00:00 UTC to 2026-08-07 00:00:00 UTC/)).toBeInTheDocument()
    expect(screen.getByText('08-06 00:00')).toBeInTheDocument()
    expect(screen.getByText('08-07 00:00')).toBeInTheDocument()
    expect(screen.queryByText(/2026-01-0/)).not.toBeInTheDocument()
    expect(fetchStationObservations).toHaveBeenCalledTimes(1)
  })
})

describe('Geographic scope: AOI deletion never silently falls back to the whole network', () => {
  const dayBucket = { start: '2026-08-01T00:00:00Z', end: '2026-08-02T00:00:00Z', station_count: 3, observation_count: 9 }

  it('stops daily/hourly/instant requests, hides previous counts, ignores a late response, and does not change the selected mode', async () => {
    const fake = renderHarness()
    drawAoi(fake)
    fireEvent.click(screen.getByRole('tab', { name: 'Explore' }))
    await waitForReadyToLoad()
    armBuckets({ day: [dayBucket] })
    fireEvent.click(screen.getByRole('radio', { name: /area of interest/i }))
    await screen.findByRole('button', { name: /3 stations, 9 observations/i })

    // Arm a deferred instant response so it can be resolved *after* deletion.
    let resolveInstant!: (value: ApiResult<InstantAvailabilityOut>) => void
    let capturedAt = ''
    vi.mocked(fetchInstantAvailability).mockImplementationOnce((query) => {
      capturedAt = query.at
      return new Promise((resolve) => {
        resolveInstant = resolve
      })
    })
    fireEvent.change(screen.getByLabelText('Reference instant (UTC)'), { target: { value: '2026-08-01T12:00' } })
    await waitFor(() => expect(capturedAt).not.toBe(''))

    vi.mocked(fetchAvailabilityBuckets).mockClear()
    vi.mocked(fetchInstantAvailability).mockClear()

    fireEvent.click(screen.getByRole('button', { name: /delete aoi/i }))

    // Previous counts are hidden and an explicit message takes their place.
    expect(screen.queryByRole('button', { name: /3 stations, 9 observations/i })).not.toBeInTheDocument()
    expect(screen.getAllByText(/No Area of Interest is currently defined/i).length).toBeGreaterThan(0)

    // No new geo-scoped request goes out once the AOI is gone.
    expect(fetchAvailabilityBuckets).not.toHaveBeenCalled()
    expect(fetchInstantAvailability).not.toHaveBeenCalled()

    // The stale in-flight instant response resolves late - it must be ignored.
    await act(async () => {
      resolveInstant({
        ok: true,
        data: {
          variable: AVAILABILITY.variable, at: capturedAt, max_age_seconds: 0,
          scope: echoScope({ kind: 'bbox', bbox: [11, 43, 12, 44] }),
          exact_station_count: 42, window_station_count: 42,
        },
      })
    })
    expect(screen.queryByText('42 stations')).not.toBeInTheDocument()
    expect(screen.getAllByText(/No Area of Interest is currently defined/i).length).toBeGreaterThan(0)

    // The chosen geographic mode itself never silently reverts.
    expect(screen.getByRole('radio', { name: /area of interest/i })).toBeChecked()
  })

  it('resumes automatically once a new AOI is drawn while "Area of interest" is still selected', async () => {
    const fake = renderHarness()
    drawAoi(fake)
    fireEvent.click(screen.getByRole('tab', { name: 'Explore' }))
    await waitForReadyToLoad()
    fireEvent.click(screen.getByRole('radio', { name: /area of interest/i }))
    fireEvent.click(screen.getByRole('button', { name: /delete aoi/i }))
    expect(screen.getAllByText(/No Area of Interest is currently defined/i).length).toBeGreaterThan(0)

    vi.mocked(fetchAvailabilityBuckets).mockClear()
    drawAoi(fake)
    fireEvent.click(screen.getByRole('tab', { name: 'Explore' }))

    await waitFor(() =>
      expect(vi.mocked(fetchAvailabilityBuckets).mock.calls.some(([q]) => q.scope?.kind === 'bbox')).toBe(true),
    )
    expect(screen.queryByText(/No Area of Interest is currently defined/i)).not.toBeInTheDocument()
    expect(screen.getByRole('radio', { name: /area of interest/i })).toBeChecked()
  })

  it('resumes without a geographic filter once "Entire network" is explicitly selected after the AOI is deleted', async () => {
    const fake = renderHarness()
    drawAoi(fake)
    fireEvent.click(screen.getByRole('tab', { name: 'Explore' }))
    await waitForReadyToLoad()
    fireEvent.click(screen.getByRole('radio', { name: /area of interest/i }))
    fireEvent.click(screen.getByRole('button', { name: /delete aoi/i }))
    expect(screen.getAllByText(/No Area of Interest is currently defined/i).length).toBeGreaterThan(0)

    vi.mocked(fetchAvailabilityBuckets).mockClear()
    fireEvent.click(screen.getByRole('radio', { name: /entire network/i }))

    await waitFor(() => expect(fetchAvailabilityBuckets).toHaveBeenCalled())
    expect(screen.queryByText(/No Area of Interest is currently defined/i)).not.toBeInTheDocument()
    const lastCall = vi.mocked(fetchAvailabilityBuckets).mock.calls.at(-1)![0]
    expect(lastCall.scope).toBeUndefined()
  })
})


describe('Data extent when the AOI is missing', () => {
  it.each([false, true])('clears the extent after deletion (request pending: %s) and restores it', async (pending) => {
    const fake = renderHarness()
    drawAoi(fake)
    fireEvent.click(screen.getByRole('tab', { name: 'Explore' }))
    await waitForReadyToLoad()

    let resolveAvailability!: (value: ApiResult<AvailabilityOut>) => void
    let signal: AbortSignal | undefined
    if (pending) {
      vi.mocked(fetchAvailability).mockImplementationOnce((_code, options) => {
        signal = options?.signal
        return new Promise((resolve) => { resolveAvailability = resolve })
      })
    }
    fireEvent.click(screen.getByRole('radio', { name: /area of interest/i }))
    if (pending) {
      expect(screen.getByText('Loading data extent…')).toBeInTheDocument()
    } else {
      await screen.findByText(/10 observations, from/)
    }
    vi.mocked(fetchAvailability).mockClear()
    fireEvent.click(screen.getByRole('button', { name: /delete aoi/i }))
    expect(fetchAvailability).not.toHaveBeenCalled()
    expect(screen.queryByText('Loading data extent…')).not.toBeInTheDocument()
    expect(screen.queryByText(/observations, from/)).not.toBeInTheDocument()
    expect(screen.getByText(/Draw an Area of Interest or choose another scope to see data availability/)).toBeInTheDocument()
    if (pending) {
      expect(signal?.aborted).toBe(true)
      await act(async () => resolveAvailability({ ok: true, data: AVAILABILITY }))
      expect(screen.queryByText(/observations, from/)).not.toBeInTheDocument()
    }

    if (pending) {
      fireEvent.click(screen.getByRole('radio', { name: /entire network/i }))
    } else {
      drawAoi(fake)
      fireEvent.click(screen.getByRole('tab', { name: 'Explore' }))
    }
    await screen.findByText(/10 observations, from/)
    expect(screen.getByRole('button', { name: /load layer/i })).toBeEnabled()
    expect(fetchLayerObservations).not.toHaveBeenCalled()
  })
})

describe('Variable selection: temperature and humidity', () => {
  it('offers the backend catalog with units, and requests the selected variable everywhere', async () => {
    renderHarness()
    await waitForReadyToLoad()

    const select = screen.getByLabelText('Variable') as HTMLSelectElement
    expect(within(select).getByRole('option', { name: 'Air temperature (°C)' })).toBeInTheDocument()
    expect(within(select).getByRole('option', { name: 'Relative humidity (%)' })).toBeInTheDocument()
    expect(select.value).toBe('AIR_TEMP')
    // With the default tolerance the layer is loadable before temperature's
    // buckets are requested; let that request happen before clearing - both
    // the initial current-month request and the one for the month of the
    // suggested instant (August), which follows the availability response.
    await waitFor(() => expect(vi.mocked(fetchAvailabilityBuckets).mock.calls.some(
      ([q]) => q.variableCode === 'AIR_TEMP' && q.start === '2026-08-01T00:00:00Z')).toBe(true))

    vi.mocked(fetchAvailabilityBuckets).mockClear()
    vi.mocked(fetchInstantAvailability).mockClear()
    fireEvent.change(select, { target: { value: 'REL_HUMIDITY' } })
    await waitForReadyToLoad()
    expect(vi.mocked(fetchAvailability).mock.calls.at(-1)?.[0]).toBe('REL_HUMIDITY')
    await waitFor(() => expect(fetchAvailabilityBuckets).toHaveBeenCalled())
    expect(vi.mocked(fetchAvailabilityBuckets).mock.calls.every(([q]) => q.variableCode === 'REL_HUMIDITY')).toBe(true)

    mockLayerResponse([stationFeature(1, 'Station A', 45, { variable_code: 'REL_HUMIDITY', variable_display_name: 'Relative humidity', unit: '%' })])
    fireEvent.click(screen.getByRole('button', { name: /load layer/i }))
    await waitFor(() => expect(screen.getByText(/1 station shown/i)).toBeInTheDocument())
    expect(vi.mocked(fetchLayerObservations).mock.calls.at(-1)?.[0].variableCode).toBe('REL_HUMIDITY')
    expect(screen.getByText('Displayed: Relative humidity (%)')).toBeInTheDocument()
    expect(screen.getAllByText('45 %').length).toBeGreaterThan(0)
  })

  it('ignores a late availability response for the previously selected variable', async () => {
    renderHarness()
    await waitForReadyToLoad()

    // Humidity is requested first and hangs; switching back to temperature
    // must not let the late humidity response replace temperature's extent.
    let resolveHumidity!: (value: ApiResult<AvailabilityOut>) => void
    vi.mocked(fetchAvailability).mockImplementationOnce(
      () => new Promise((resolve) => { resolveHumidity = resolve }),
    )
    fireEvent.change(screen.getByLabelText('Variable'), { target: { value: 'REL_HUMIDITY' } })
    fireEvent.change(screen.getByLabelText('Variable'), { target: { value: 'AIR_TEMP' } })
    await screen.findByText(/10 observations, from/)

    await act(async () => resolveHumidity({ ok: true, data: availabilityFor('REL_HUMIDITY', '2026-08-05T10:00:00Z', 99) }))
    expect(screen.queryByText(/99 observations/)).not.toBeInTheDocument()
    expect(screen.getByText(/10 observations, from/)).toBeInTheDocument()
    expect((screen.getByLabelText('Reference instant (UTC)') as HTMLInputElement).value).toBe('2026-08-07T23:55')
  })

  it('cancels a layer load still in flight for the previous variable', async () => {
    renderHarness()
    await waitForReadyToLoad()

    let signal: AbortSignal | undefined
    let resolveLayer!: (value: ApiResult<LayerFeatureCollection>) => void
    let capturedQuery!: LayerQuery
    vi.mocked(fetchLayerObservations).mockImplementationOnce((query, options) => {
      capturedQuery = query
      signal = options?.signal
      return new Promise((resolve) => { resolveLayer = resolve })
    })
    fireEvent.click(screen.getByRole('button', { name: /load layer/i }))
    await waitFor(() => expect(screen.getByText(/loading observations/i)).toBeInTheDocument())

    fireEvent.change(screen.getByLabelText('Variable'), { target: { value: 'REL_HUMIDITY' } })
    expect(signal?.aborted).toBe(true)
    expect(screen.queryByText(/loading observations/i)).not.toBeInTheDocument()

    await act(async () => resolveLayer({ ok: true, data: layerCollection([stationFeature(1, 'Station A', 32.2)], capturedQuery) }))
    expect(screen.queryByText(/1 station shown/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Displayed: Air temperature/)).not.toBeInTheDocument()
  })
})

describe('Station detail (Details tab)', () => {
  it('shows station, source, network, elevation, coordinates, value with unit and both timestamps', async () => {
    const fake = renderHarness()
    await waitForReadyToLoad()
    mockLayerResponse([
      stationFeature(1, 'Firenze Peretola', 32.2, {
        station_code: 'SIR-abc', station_elevation: 38.5, registered_at: '2026-08-07T23:56:10Z',
      }),
    ])
    fireEvent.click(screen.getByRole('button', { name: /load layer/i }))
    await waitFor(() => expect(screen.getByText(/1 station shown/i)).toBeInTheDocument())
    selectStationByClick(fake, 1)

    const detail = (await screen.findByRole('heading', { name: 'Station detail' })).closest('section')!
    const valueOf = (label: string) =>
      within(detail).getByText(label).closest('.property')!.querySelector('.property__value')!.textContent
    expect(valueOf('Station')).toBe('Firenze Peretola')
    expect(valueOf('Station code')).toBe('SIR-abc')
    expect(valueOf('Source')).toBe('MeteoHub (MH)')
    expect(valueOf('Network')).toBe('SIR Toscana (SIR)')
    expect(valueOf('Elevation')).toBe('38.5 m')
    expect(valueOf('Coordinates (lon, lat, EPSG:4326)')).toBe('12.00000°, 43.00000°')
    expect(valueOf('Variable')).toBe('Air temperature (°C)')
    expect(valueOf('Value')).toBe('32.2 °C')
    expect(valueOf('Observed at (UTC)')).toBe('2026-08-07 23:55:00 UTC')
    expect(valueOf('Registered by the source at (UTC)')).toBe('2026-08-07 23:56:10 UTC')
  })

  it('reports missing elevation and registration time explicitly, never as zero', async () => {
    const fake = renderHarness()
    await loadStationA(fake)
    const detail = screen.getByRole('heading', { name: 'Station detail' }).closest('section')!
    const valueOf = (label: string) =>
      within(detail).getByText(label).closest('.property')!.querySelector('.property__value')!.textContent
    expect(valueOf('Elevation')).toBe('Not available')
    expect(valueOf('Registered by the source at (UTC)')).toBe('Not available')
  })
})

describe('Measurement context and circular variables', () => {
  it('lists the measurement contexts of the loaded stations and warns when they differ', async () => {
    const fake = renderHarness()
    await waitForReadyToLoad()
    mockLayerResponse([
      stationFeature(1, 'Station A', 30),
      stationFeature(2, 'Station B', 31, {
        context: { ...CONTEXT_2M, code: 'INSTANT_UNKNOWN_LEVEL', level_type: 'unknown', level_height: null },
      }),
    ])
    fireEvent.click(screen.getByRole('button', { name: /load layer/i }))
    await waitFor(() => expect(screen.getByText(/2 stations shown/i)).toBeInTheDocument())
    expect(screen.getByText('Instantaneous, 2 m above ground (1 station)')).toBeInTheDocument()
    expect(screen.getByText('Instantaneous, measurement height not documented (1 station)')).toBeInTheDocument()
    expect(screen.getByText(/not directly comparable/)).toBeInTheDocument()

    // Station detail: instantaneous, height explicitly not documented.
    selectStationByClick(fake, 2)
    const detail = (await screen.findByRole('heading', { name: 'Station detail' })).closest('section')!
    const context = within(detail).getByText('Measurement context').closest('.property')!
    expect(context.querySelector('.property__value')!.textContent).toBe(
      'Instantaneous, measurement height not documented')
  })

  it('shows a circular variable without a linear colour scale', async () => {
    const fake = renderHarness()
    await waitForReadyToLoad()
    fireEvent.change(screen.getByLabelText('Variable'), { target: { value: 'WIND_DIRECTION' } })
    await waitForReadyToLoad()
    const wind = { variable_code: 'WIND_DIRECTION', variable_display_name: 'Wind direction', unit: '°' }
    mockLayerResponse([stationFeature(1, 'Station A', 350, wind), stationFeature(2, 'Station B', 10, wind)])
    fireEvent.click(screen.getByRole('button', { name: /load layer/i }))
    await waitFor(() => expect(screen.getByText(/2 stations shown/i)).toBeInTheDocument())

    expect(screen.getByText(/Directional \(circular\) quantity/)).toBeInTheDocument()
    expect(document.querySelector('.legend__gradient')).toBeNull()
    const colours = fake.context.meteoSource.getFeatures().map((feature) =>
      ((feature.getStyle() as Style).getImage() as CircleStyle).getFill()?.getColor())
    expect(colours).toEqual([UNSCALED_COLOR, UNSCALED_COLOR])
  })
})

describe('Geographic scope: Around Arezzo', () => {
  const radiusInput = () => screen.getByLabelText('Radius (km)') as HTMLInputElement
  const appliedScope = () =>
    screen.getByText('Displayed geographic scope').closest('.property')!.querySelector('.property__value')!.textContent
  const lastBucketsScope = () => vi.mocked(fetchAvailabilityBuckets).mock.calls.at(-1)![0].scope
  /** Width of the drawn outline in map units (EPSG:3857), or null without one. */
  const outlineWidth = (fake: FakeMapContext) => {
    const features = fake.context.radiusSource.getFeatures()
    if (features.length === 0) {
      return null
    }
    const extent = features[0]!.getGeometry()!.getExtent()
    return extent[2]! - extent[0]!
  }

  async function selectAroundArezzo() {
    await waitForReadyToLoad()
    fireEvent.click(screen.getByRole('radio', { name: /around arezzo/i }))
  }

  it('offers a 30 km radius, and keeps both the radius and the AOI while switching modes', async () => {
    const fake = renderHarness()
    drawAoi(fake)
    fireEvent.click(screen.getByRole('tab', { name: 'Explore' }))
    await selectAroundArezzo()
    expect(radiusInput().value).toBe('30')

    fireEvent.change(radiusInput(), { target: { value: '12.5' } })
    fireEvent.click(screen.getByRole('radio', { name: /area of interest/i }))
    expect(screen.queryByLabelText('Radius (km)')).not.toBeInTheDocument()
    await waitFor(() => expect(lastBucketsScope()).toEqual({ kind: 'bbox', bbox: expect.any(Array) }))

    fireEvent.click(screen.getByRole('radio', { name: /entire network/i }))
    await waitFor(() => expect(lastBucketsScope()).toBeUndefined())

    fireEvent.click(screen.getByRole('radio', { name: /around arezzo/i }))
    expect(radiusInput().value).toBe('12.5')
    // The AOI is still there: selectable as a scope, and deletable.
    expect(screen.getByRole('radio', { name: /area of interest/i })).toBeEnabled()
    expect(screen.getByRole('button', { name: /delete aoi/i })).toBeInTheDocument()
  })

  it('does not require an AOI, and sends only radius_km to every availability request', async () => {
    renderHarness()
    vi.mocked(fetchAvailability).mockClear()
    vi.mocked(fetchInstantAvailability).mockClear()
    await selectAroundArezzo()
    fireEvent.change(screen.getByLabelText('Reference instant (UTC)'), { target: { value: '2026-08-03T10:00' } })

    await waitFor(() => expect(lastBucketsScope()).toEqual({ kind: 'radius', radiusKm: 30 }))
    await waitFor(() =>
      expect(vi.mocked(fetchInstantAvailability).mock.calls.at(-1)![0].scope).toEqual({ kind: 'radius', radiusKm: 30 }),
    )
    expect(vi.mocked(fetchAvailability).mock.calls.at(-1)![1]?.scope).toEqual({ kind: 'radius', radiusKm: 30 })
    expect(screen.getByRole('button', { name: /load layer/i })).toBeEnabled()
  })

  it('keeps the 30 km layer and outline until Refresh, while availability already follows 10 km', async () => {
    const fake = renderHarness()
    await selectAroundArezzo()
    const viewBefore = [fake.context.map.getView().getCenter(), fake.context.map.getView().getZoom()]
    mockLayerResponse([stationFeature(1, 'Station A', 30)])
    fireEvent.click(screen.getByRole('button', { name: /load layer/i }))
    await waitFor(() => expect(screen.getByText(/1 station shown/i)).toBeInTheDocument())
    expect(vi.mocked(fetchLayerObservations).mock.calls[0]![0].scope).toEqual({ kind: 'radius', radiusKm: 30 })
    expect(appliedScope()).toBe('Within 30 km of Arezzo')
    const width30 = outlineWidth(fake)
    expect(width30).not.toBeNull()

    fireEvent.change(radiusInput(), { target: { value: '10' } })
    expect(screen.getByText('Changes not applied')).toBeInTheDocument()
    await waitFor(() => expect(lastBucketsScope()).toEqual({ kind: 'radius', radiusKm: 10 }))
    expect(fetchLayerObservations).toHaveBeenCalledTimes(1)
    expect(appliedScope()).toBe('Within 30 km of Arezzo')
    expect(screen.getByText(/1 station shown/i)).toBeInTheDocument()
    expect(outlineWidth(fake)).toBe(width30)

    mockLayerResponse([])
    fireEvent.click(screen.getByRole('button', { name: /refresh layer/i }))
    await waitFor(() => expect(appliedScope()).toBe('Within 10 km of Arezzo'))
    expect(screen.queryByText('Changes not applied')).not.toBeInTheDocument()
    expect(outlineWidth(fake)!).toBeCloseTo(width30! / 3, -2)
    // The view is never moved or zoomed by the filter.
    expect([fake.context.map.getView().getCenter(), fake.context.map.getView().getZoom()]).toEqual(viewBefore)

    // Back to another scope: the outline disappears once that load applies.
    fireEvent.click(screen.getByRole('radio', { name: /entire network/i }))
    expect(outlineWidth(fake)).not.toBeNull()
    fireEvent.click(screen.getByRole('button', { name: /refresh layer/i }))
    await waitFor(() => expect(appliedScope()).toBe('Entire network'))
    expect(outlineWidth(fake)).toBeNull()
  })

  it('never lets a late 30 km response overwrite the 10 km results', async () => {
    renderHarness()
    await selectAroundArezzo()

    // Layer: the 30 km load is still in flight when the radius becomes
    // 10 km. When it lands it is described as what it is - 30 km, with
    // "Changes not applied" - while availability already follows 10 km.
    const late = armDeferredLayerResponse()
    fireEvent.click(screen.getByRole('button', { name: /load layer/i }))
    fireEvent.change(radiusInput(), { target: { value: '10' } })
    await waitFor(() => expect(lastBucketsScope()).toEqual({ kind: 'radius', radiusKm: 10 }))
    await act(async () => late.resolveWith([stationFeature(1, 'Station A', 30), stationFeature(3, 'Station C', 31)]))
    expect(appliedScope()).toBe('Within 30 km of Arezzo')
    expect(screen.getByText('Changes not applied')).toBeInTheDocument()
    expect(lastBucketsScope()).toEqual({ kind: 'radius', radiusKm: 10 })
    mockLayerResponse([stationFeature(2, 'Station B', 25)])
    fireEvent.click(screen.getByRole('button', { name: /refresh layer/i }))
    await waitFor(() => expect(appliedScope()).toBe('Within 10 km of Arezzo'))
    expect(screen.getByText(/1 station shown/i)).toBeInTheDocument()

    // Instant summary: a 30 km answer arriving after the 10 km one is ignored.
    const deferred: Array<(count: number) => void> = []
    vi.mocked(fetchInstantAvailability).mockImplementation(
      (query) =>
        new Promise((resolve) => {
          deferred.push((count) =>
            resolve({
              ok: true,
              data: {
                variable: AVAILABILITY.variable, at: query.at, max_age_seconds: query.maxAgeSeconds,
                scope: echoScope(query.scope), exact_station_count: count, window_station_count: count,
              },
            }),
          )
        }),
    )
    fireEvent.change(radiusInput(), { target: { value: '30' } })
    await waitFor(() => expect(deferred).toHaveLength(1))
    fireEvent.change(radiusInput(), { target: { value: '10' } })
    await waitFor(() => expect(deferred).toHaveLength(2))
    await act(async () => deferred[1]!(2))
    await waitFor(() => expect(screen.getAllByText('2 stations')).toHaveLength(2))
    await act(async () => deferred[0]!(42))
    expect(screen.queryByText('42 stations')).not.toBeInTheDocument()
  })

  it.each([
    ['', 'Enter a radius in kilometres.'],
    ['0', 'The radius must be greater than 0 km.'],
    ['-3', 'The radius must be greater than 0 km.'],
    ['1500', 'The radius must be at most 1000 km.'],
  ])('rejects %j next to the field and sends nothing with it', async (value, message) => {
    renderHarness()
    await selectAroundArezzo()
    await waitFor(() => expect(lastBucketsScope()).toEqual({ kind: 'radius', radiusKm: 30 }))
    vi.mocked(fetchAvailabilityBuckets).mockClear()
    vi.mocked(fetchInstantAvailability).mockClear()
    vi.mocked(fetchAvailability).mockClear()

    fireEvent.change(radiusInput(), { target: { value } })
    expect(screen.getByRole('alert')).toHaveTextContent(message)
    expect(radiusInput()).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByRole('button', { name: /load layer/i })).toBeDisabled()
    expect(screen.getAllByText(/Invalid "Around Arezzo" radius/).length).toBeGreaterThan(0)
    expect(fetchAvailabilityBuckets).not.toHaveBeenCalled()
    expect(fetchInstantAvailability).not.toHaveBeenCalled()
    expect(fetchAvailability).not.toHaveBeenCalled()

    fireEvent.change(radiusInput(), { target: { value: '5' } })
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    await waitFor(() => expect(lastBucketsScope()).toEqual({ kind: 'radius', radiusKm: 5 }))
  })

  it('leaves station selection working with the outline on the map', async () => {
    const fake = renderHarness()
    await selectAroundArezzo()
    await loadStationA(fake)
    expect(fake.context.radiusSource.getFeatures()).toHaveLength(1)
    expect(screen.getByRole('tab', { name: 'Details' })).toHaveAttribute('aria-selected', 'true')
  })
})
