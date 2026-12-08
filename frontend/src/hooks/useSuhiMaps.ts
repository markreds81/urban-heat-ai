/**
 * React bridge for the thermal map layer (map/suhiLayer.ts) over the map
 * collections API: lists the collections once, loads a collection's index and
 * grid when it is selected, the selected date/layer values on demand, renders
 * them on the map and reports the value under the pointer. When a map cell is
 * selected (map/mapSelection.ts), it also loads every layer of the selected
 * day and reports that cell's values for the Details tab.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import { fetchCollectionGrid, fetchCollectionIndex, fetchCollectionLayer, fetchCollections } from '../api/mapsClient'
import { describeApiError, type ApiError, type ApiResult } from '../api/meteoClient'
import type { MapContext } from '../map/createMap'
import {
  buildCellLookup, cellAt, cellCentre, cellCentreLonLat, pixelsToDataUrl, rasterizeValues, showCellOutline, showSuhiImage,
} from '../map/suhiLayer'
import type { MapCollectionDate, MapCollectionIndex, MapCollectionSummary, MapDateValue } from '../types/maps'
import type { SuhiLayerValues, SuhiMapGrid, SuhiMapLayer } from '../types/suhi'
import { formatCelsius } from '../utils/format'
import type { MapSelectionController } from './useMapSelection'

/** Layer value arrays kept in memory (each is one value per grid cell, ~40k numbers). */
const LAYER_CACHE_SIZE = 48

/** Layer shown first in each kind of collection, when the collection has it. */
export const DEFAULT_LAYER_BY_ROLE: Record<MapCollectionSummary['role'], string> = {
  main: 'lst_model',
  exploratory: 'suhi_observed',
}

/** 503 from these endpoints means "map export not configured or modified", not a database outage. */
function describe(error: ApiError): string {
  if (error.kind === 'http' && error.status === 503) return `Maps not available: ${error.detail}`
  return describeApiError(error)
}

/** The first available main collection, else the first available one. */
export function defaultCollection(collections: MapCollectionSummary[]): string | null {
  const available = collections.filter((c) => c.available)
  return (available.find((c) => c.role === 'main') ?? available[0])?.id ?? null
}

export function defaultLayer(index: MapCollectionIndex): string {
  const preferred = DEFAULT_LAYER_BY_ROLE[index.role]
  return index.layers.some((l) => l.id === preferred) ? preferred : (index.layers[0]?.id ?? '')
}

/** A per-date value with its unit: °C through formatCelsius, other units with one decimal. */
export function formatDateValue(v: MapDateValue): string {
  if (v.unit === '°C') return formatCelsius(v.value, v.signed)
  if (v.value === null || !Number.isFinite(v.value)) return '—'
  return `${v.signed && v.value > 0 ? '+' : ''}${v.value.toFixed(1)} ${v.unit}`
}

/**
 * Physical quantity of the layers that may share a colour scale: observed,
 * derived and estimated versions of the same quantity, in the same unit.
 * Listed explicitly by layer id - never inferred from unit or palette, which
 * would put, for example, the anomaly A and the SUHI on one scale.
 */
export const LAYER_QUANTITY: Record<string, 'lst' | 'suhi' | 'anomaly_a'> = {
  lst_model: 'lst', lst_observed: 'lst', s3_lst: 'lst', lst: 'lst',
  suhi_model: 'suhi', suhi_observed: 'suhi', suhi_predicted: 'suhi',
  a_observed: 'anomaly_a', a_predicted: 'anomaly_a',
}

/** Other layers of `layers` sharing the common scale with `layer` (empty when it has none). */
export function commonScalePeers(layer: SuhiMapLayer, layers: SuhiMapLayer[]): SuhiMapLayer[] {
  const quantity = LAYER_QUANTITY[layer.id]
  if (layer.kind === 'explanation' || !quantity) return []
  return layers.filter((l) => l.id !== layer.id && LAYER_QUANTITY[l.id] === quantity)
}

/**
 * Layer to offer when `layerId` does not exist on the chosen day: a layer of
 * the same quantity that the day has, preferring the model estimate, else the
 * collection default if the day has it. Null when there is nothing to offer.
 */
export function alternativeLayer(layerId: string, layers: SuhiMapLayer[], dayLayers: string[],
  fallbackId: string): SuhiMapLayer | null {
  const onDay = layers.filter((l) => dayLayers.includes(l.id) && l.id !== layerId)
  const quantity = LAYER_QUANTITY[layerId]
  const same = quantity ? onDay.filter((l) => LAYER_QUANTITY[l.id] === quantity) : []
  return same.find((l) => l.kind === 'model') ?? same[0] ?? onDay.find((l) => l.id === fallbackId) ?? null
}

/** Smallest range containing every range: symmetric around zero for a diverging palette. */
function unionRange(layer: SuhiMapLayer, group: SuhiMapLayer[]): [number, number] {
  if (layer.palette === 'diverging') {
    const limit = Math.max(...group.flatMap((l) => l.range.map(Math.abs)))
    return [-limit, limit]
  }
  return [Math.min(...group.map((l) => l.range[0])), Math.max(...group.map((l) => l.range[1]))]
}

/**
 * Colour range of a layer. SHAP layers always share one symmetric range (the
 * widest among them) so colour intensity is comparable between feature groups.
 * With `commonScale`, observed and estimated layers of the same quantity
 * (`LAYER_QUANTITY`) share the union of their ranges, so one colour means one
 * value across them; otherwise each layer keeps its own range.
 */
export function displayRangeFor(layer: SuhiMapLayer, layers: SuhiMapLayer[], commonScale = false): [number, number] {
  if (layer.kind === 'explanation') {
    const limit = Math.max(...layers.filter((l) => l.kind === 'explanation').map((l) => Math.abs(l.range[1])))
    return [-limit, limit]
  }
  const peers = commonScale ? commonScalePeers(layer, layers) : []
  return peers.length === 0 ? layer.range : unionRange(layer, [layer, ...peers])
}

export interface CursorValue {
  value: number | null
  cellRow: number
  cellCol: number
}

/** One layer's value at the inspected cell (`null`: no value for that cell on that day). */
export interface MapCellLayerValue {
  layer: SuhiMapLayer
  value: number | null
}

/**
 * The inspected thermal map cell for the selected collection and day. Values
 * are listed in the collection's layer order, only for layers the day has.
 */
export interface MapCellDetail {
  collectionTitle: string
  exploratory: boolean
  day: MapCollectionDate
  /** Source grid identifiers of the cell. */
  cellRow: number
  cellCol: number
  /** Cell centre in EPSG:32632 metres and in EPSG:4326 [lon, lat]. */
  centreUtm: [number, number]
  centreLonLat: [number, number]
  /** Layer currently drawn on the map, to mark it among the values. */
  shownLayerId: string
  kindNotes: MapCollectionIndex['kind_notes']
  status: 'loading' | 'ready' | 'error'
  error: string | null
  values: MapCellLayerValue[]
}

/** Why no cell detail can be shown for the selected cell. */
export type MapCellUnavailable = 'no-maps' | 'outside-grid'

/**
 * Value of each listed layer at `position`, scaled to its unit. Layers with
 * no loaded values are omitted.
 */
export function cellLayerValues(layers: SuhiMapLayer[], loaded: Record<string, SuhiLayerValues>,
  position: number): MapCellLayerValue[] {
  return layers.flatMap((layer) => {
    const values = loaded[layer.id]
    if (!values) return []
    const raw = values.values[position] ?? null
    return [{ layer, value: raw === null ? null : raw * values.scale }]
  })
}

export function useSuhiMaps(context: MapContext | null, selection?: MapSelectionController) {
  const [visible, setVisible] = useState(false)
  const [collections, setCollections] = useState<MapCollectionSummary[] | null>(null)
  const [collectionId, setCollectionId] = useState<string | null>(null)
  const [loadedCollections, setLoadedCollections] = useState<Record<string, { index: MapCollectionIndex; grid: SuhiMapGrid }>>({})
  const [loadError, setLoadError] = useState<string | null>(null)
  const [attempt, setAttempt] = useState(0)
  const [date, setDate] = useState<string | null>(null)
  const [layerId, setLayerId] = useState('')
  const [opacity, setOpacity] = useState(0.8)
  const [commonScale, setCommonScale] = useState(false)
  const [loaded, setLoaded] = useState<{ key: string; values: SuhiLayerValues | null; error: string | null } | null>(null)
  const [pointer, setPointer] = useState<CursorValue | null>(null)

  // The collection list is loaded once (and on retry), only after the layer is first shown.
  const wanted = visible || collections !== null
  useEffect(() => {
    if (!wanted || collections !== null) return
    const abort = new AbortController()
    void fetchCollections(abort.signal).then((result) => {
      if (abort.signal.aborted) return
      if (!result.ok) { if (result.error.kind !== 'aborted') setLoadError(describe(result.error)); return }
      const id = defaultCollection(result.data)
      setLoadError(id ? null : 'Maps not available: no map collection is configured')
      setCollections(result.data)
      setCollectionId((current) => current ?? id)
    })
    return () => abort.abort()
  }, [wanted, collections, attempt])

  const current = collectionId ? loadedCollections[collectionId] ?? null : null
  useEffect(() => {
    if (!collectionId || current) return
    const abort = new AbortController()
    void Promise.all([fetchCollectionIndex(collectionId, abort.signal), fetchCollectionGrid(collectionId, abort.signal)])
      .then(([i, g]) => {
        if (abort.signal.aborted) return
        if (!i.ok) { if (i.error.kind !== 'aborted') setLoadError(describe(i.error)); return }
        if (!g.ok) { if (g.error.kind !== 'aborted') setLoadError(describe(g.error)); return }
        setLoadError(null)
        setLoadedCollections((all) => ({ ...all, [collectionId]: { index: i.data, grid: g.data } }))
        setDate((d) => d ?? i.data.dates[i.data.dates.length - 1]?.date ?? null)
        setLayerId((l) => l || defaultLayer(i.data))
      })
    return () => abort.abort()
  }, [collectionId, current, attempt])

  const selectCollection = (id: string) => {
    if (id === collectionId) return
    const cached = loadedCollections[id]
    setCollectionId(id)
    setDate(cached ? cached.index.dates[cached.index.dates.length - 1]?.date ?? null : null)
    setLayerId(cached ? defaultLayer(cached.index) : '')
  }

  const index = current?.index ?? null
  const grid = current?.grid ?? null
  const selectedDate = index?.dates.find((d) => d.date === date) ?? null
  const layerAvailable = selectedDate?.layers.includes(layerId) ?? false
  const layerAlternative = index && selectedDate && !layerAvailable
    ? alternativeLayer(layerId, index.layers, selectedDate.layers, defaultLayer(index)) : null

  // Key of the values the map should show; `loaded` records which key the
  // current values/error belong to, so stale responses are never displayed.
  // Layer values, shared by the map and the cell detail and kept for a few
  // collection/day/layer combinations so revisiting them needs no new request.
  const cache = useRef(new Map<string, SuhiLayerValues>())
  const loadLayer = useCallback(async (collection: string, day: string, id: string,
    signal: AbortSignal): Promise<ApiResult<SuhiLayerValues>> => {
    const key = `${collection}/${day}/${id}`
    const hit = cache.current.get(key)
    if (hit) return { ok: true, data: hit }
    const result = await fetchCollectionLayer(collection, day, id, signal)
    if (result.ok) {
      cache.current.set(key, result.data)
      const oldest = cache.current.keys().next().value
      if (cache.current.size > LAYER_CACHE_SIZE && oldest !== undefined) cache.current.delete(oldest)
    }
    return result
  }, [])

  const requestedKey = visible && collectionId && date && layerAvailable ? `${collectionId}/${date}/${layerId}` : null
  useEffect(() => {
    if (!requestedKey || !collectionId || !date) return
    const abort = new AbortController()
    void loadLayer(collectionId, date, layerId, abort.signal).then((result) => {
      if (abort.signal.aborted) return
      if (result.ok) setLoaded({ key: requestedKey, values: result.data, error: null })
      else if (result.error.kind !== 'aborted') setLoaded({ key: requestedKey, values: null, error: describe(result.error) })
    })
    return () => abort.abort()
  }, [requestedKey, collectionId, date, layerId, loadLayer])
  const shown = loaded && loaded.key === requestedKey ? loaded : null
  const values = shown?.values ?? null
  const valuesError = shown?.error ?? null
  const loadingValues = requestedKey !== null && shown === null

  useEffect(() => {
    if (!context) return
    context.suhiLayer.setVisible(visible && values !== null)
    context.suhiLayer.setOpacity(opacity)
  }, [context, visible, values, opacity])

  const layer = index?.layers.find((l) => l.id === layerId) ?? null
  const displayRange = layer && index ? displayRangeFor(layer, index.layers, commonScale) : null
  const scalePeers = layer && index && commonScale ? commonScalePeers(layer, index.layers) : []
  useEffect(() => {
    if (!context || !grid || !values || !index) return
    const range = displayRangeFor(values.layer, index.layers, commonScale)
    const pixels = rasterizeValues(grid, values.values, values.scale, range, values.layer.palette)
    const url = pixelsToDataUrl(pixels, grid)
    if (url) showSuhiImage(context.suhiLayer, url, grid)
  }, [context, grid, values, index, commonScale])

  const lookup = useMemo(() => (grid ? buildCellLookup(grid) : null), [grid])
  useEffect(() => {
    if (!context || !visible || !grid || !lookup || !values) return
    const onMove = (event: { coordinate: number[] }) => {
      const position = cellAt(event.coordinate, grid, lookup)
      const row = position === null ? undefined : grid.cell_row[position]
      const col = position === null ? undefined : grid.cell_col[position]
      if (position === null || row === undefined || col === undefined) { setPointer(null); return }
      const raw = values.values[position] ?? null
      setPointer({ value: raw === null ? null : raw * values.scale, cellRow: row, cellCol: col })
    }
    context.map.on('pointermove', onMove)
    return () => { context.map.un('pointermove', onMove) }
  }, [context, visible, grid, lookup, values])
  const cursor = visible && values ? pointer : null

  // Inspected map cell: resolved against the shown collection's grid, for the selected day.
  const inspected = selection?.selected?.kind === 'mapCell' ? selection.selected.coordinate : null
  const position = inspected && grid && lookup ? cellAt(inspected, grid, lookup) : null
  const cellKey = position !== null && collectionId && selectedDate ? `${collectionId}/${selectedDate.date}/${position}` : null
  const [cellLoaded, setCellLoaded] = useState<
    { key: string; layers: Record<string, SuhiLayerValues>; error: string | null } | null>(null)
  useEffect(() => {
    if (!cellKey || !collectionId || !selectedDate) return
    const abort = new AbortController()
    const ids = selectedDate.layers
    void Promise.all(ids.map((id) => loadLayer(collectionId, selectedDate.date, id, abort.signal))).then((results) => {
      if (abort.signal.aborted) return
      const layers: Record<string, SuhiLayerValues> = {}
      let error: string | null = null
      results.forEach((result, i) => {
        const id = ids[i]
        if (result.ok && id !== undefined) layers[id] = result.data
        else if (!result.ok && result.error.kind !== 'aborted') error = describe(result.error)
      })
      setCellLoaded({ key: cellKey, layers, error })
    })
    return () => abort.abort()
  }, [cellKey, collectionId, selectedDate, loadLayer])

  // Outline of the inspected cell on the map; cleared with the selection.
  useEffect(() => {
    if (!context) return
    showCellOutline(context.suhiCellSource, grid, position)
  }, [context, grid, position])
  useEffect(() => () => { context?.suhiCellSource.clear() }, [context])

  let cell: MapCellDetail | null = null
  let cellUnavailable: MapCellUnavailable | null = null
  if (inspected) {
    const centreUtm = position !== null && grid ? cellCentre(grid, position) : null
    const cellRow = position !== null ? grid?.cell_row[position] : undefined
    const cellCol = position !== null ? grid?.cell_col[position] : undefined
    if (!index || !grid || !selectedDate || !collectionId) cellUnavailable = 'no-maps'
    else if (position === null || !centreUtm || cellRow === undefined || cellCol === undefined) cellUnavailable = 'outside-grid'
    else {
      const ready = cellLoaded && cellLoaded.key === cellKey ? cellLoaded : null
      const dayLayers = index.layers.filter((l) => selectedDate.layers.includes(l.id))
      cell = {
        collectionTitle: collections?.find((x) => x.id === collectionId)?.title ?? index.title,
        exploratory: index.role === 'exploratory',
        day: selectedDate, cellRow, cellCol, centreUtm, centreLonLat: cellCentreLonLat(centreUtm),
        shownLayerId: layerId, kindNotes: index.kind_notes,
        status: ready === null ? 'loading' : ready.error ? 'error' : 'ready',
        error: ready?.error ?? null,
        values: ready ? cellLayerValues(dayLayers, ready.layers, position) : [],
      }
    }
  }

  // Hiding the thermal maps also closes their cell detail, as for the other layers.
  const currentSelection = useRef(selection)
  useEffect(() => { currentSelection.current = selection })
  const toggleVisible = useCallback((value: boolean) => {
    setVisible(value)
    const current = currentSelection.current
    if (value || !current) return
    if (current.selected?.kind === 'mapCell') current.select(null)
    else if (current.candidates?.some((c) => c.kind === 'mapCell')) current.dismissCandidates()
  }, [])

  return {
    visible, setVisible: toggleVisible,
    loading: wanted && index === null && loadError === null,
    error: loadError,
    retry: () => { setLoadError(null); setCollections((c) => (c && c.some((x) => x.available) ? c : null)); setAttempt((a) => a + 1) },
    collections: collections ?? [], collectionId, selectCollection,
    index, dates: index?.dates ?? [], layers: index?.layers ?? [],
    date, setDate, selectedDate,
    layerId, setLayerId, layer, displayRange, layerAvailable, layerAlternative,
    opacity, setOpacity,
    commonScale, setCommonScale, scalePeers,
    loadingValues, valuesError, cursor,
    cell, cellUnavailable,
  }
}

export type SuhiMapsController = ReturnType<typeof useSuhiMaps>
