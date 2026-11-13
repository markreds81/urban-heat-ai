/**
 * React bridge for the thermal map layer (map/suhiLayer.ts) over the map
 * collections API: lists the collections once, loads a collection's index and
 * grid when it is selected, the selected date/layer values on demand, renders
 * them on the map and reports the value under the pointer.
 */
import { useEffect, useMemo, useState } from 'react'

import { fetchCollectionGrid, fetchCollectionIndex, fetchCollectionLayer, fetchCollections } from '../api/mapsClient'
import { describeApiError, type ApiError } from '../api/meteoClient'
import type { MapContext } from '../map/createMap'
import { buildCellLookup, cellAt, pixelsToDataUrl, rasterizeValues, showSuhiImage } from '../map/suhiLayer'
import type { MapCollectionIndex, MapCollectionSummary, MapDateValue } from '../types/maps'
import type { SuhiLayerValues, SuhiMapGrid, SuhiMapLayer } from '../types/suhi'
import { formatCelsius } from '../utils/format'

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
 * Colour range of a layer. SHAP layers share one symmetric range (the widest
 * among them) so colour intensity is comparable between feature groups.
 */
export function displayRangeFor(layer: SuhiMapLayer, layers: SuhiMapLayer[]): [number, number] {
  if (layer.kind !== 'explanation') return layer.range
  const limit = Math.max(...layers.filter((l) => l.kind === 'explanation').map((l) => Math.abs(l.range[1])))
  return [-limit, limit]
}

export interface CursorValue {
  value: number | null
  cellRow: number
  cellCol: number
}

export function useSuhiMaps(context: MapContext | null) {
  const [visible, setVisible] = useState(false)
  const [collections, setCollections] = useState<MapCollectionSummary[] | null>(null)
  const [collectionId, setCollectionId] = useState<string | null>(null)
  const [loadedCollections, setLoadedCollections] = useState<Record<string, { index: MapCollectionIndex; grid: SuhiMapGrid }>>({})
  const [loadError, setLoadError] = useState<string | null>(null)
  const [attempt, setAttempt] = useState(0)
  const [date, setDate] = useState<string | null>(null)
  const [layerId, setLayerId] = useState('')
  const [opacity, setOpacity] = useState(0.8)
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

  // Key of the values the map should show; `loaded` records which key the
  // current values/error belong to, so stale responses are never displayed.
  const requestedKey = visible && collectionId && date && layerAvailable ? `${collectionId}/${date}/${layerId}` : null
  useEffect(() => {
    if (!requestedKey || !collectionId || !date) return
    const abort = new AbortController()
    void fetchCollectionLayer(collectionId, date, layerId, abort.signal).then((result) => {
      if (abort.signal.aborted) return
      if (result.ok) setLoaded({ key: requestedKey, values: result.data, error: null })
      else if (result.error.kind !== 'aborted') setLoaded({ key: requestedKey, values: null, error: describe(result.error) })
    })
    return () => abort.abort()
  }, [requestedKey, collectionId, date, layerId])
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
  const displayRange = layer && index ? displayRangeFor(layer, index.layers) : null
  useEffect(() => {
    if (!context || !grid || !values || !index) return
    const range = displayRangeFor(values.layer, index.layers)
    const pixels = rasterizeValues(grid, values.values, values.scale, range, values.layer.palette)
    const url = pixelsToDataUrl(pixels, grid)
    if (url) showSuhiImage(context.suhiLayer, url, grid)
  }, [context, grid, values, index])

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

  return {
    visible, setVisible,
    loading: wanted && index === null && loadError === null,
    error: loadError,
    retry: () => { setLoadError(null); setCollections((c) => (c && c.some((x) => x.available) ? c : null)); setAttempt((a) => a + 1) },
    collections: collections ?? [], collectionId, selectCollection,
    index, dates: index?.dates ?? [], layers: index?.layers ?? [],
    date, setDate, selectedDate,
    layerId, setLayerId, layer, displayRange, layerAvailable,
    opacity, setOpacity,
    loadingValues, valuesError, cursor,
  }
}

export type SuhiMapsController = ReturnType<typeof useSuhiMaps>
