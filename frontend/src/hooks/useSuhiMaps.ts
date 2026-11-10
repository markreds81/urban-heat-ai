/**
 * React bridge for the SUHI map layer (map/suhiLayer.ts): loads the export
 * index and grid once, the selected date/layer values on demand, renders
 * them on the map and reports the value under the pointer.
 */
import { useEffect, useMemo, useState } from 'react'

import { describeApiError, type ApiError } from '../api/meteoClient'
import { fetchSuhiGrid, fetchSuhiIndex, fetchSuhiLayer } from '../api/suhiClient'
import type { MapContext } from '../map/createMap'
import { buildCellLookup, cellAt, pixelsToDataUrl, rasterizeValues, showSuhiImage } from '../map/suhiLayer'
import type { SuhiLayerValues, SuhiMapGrid, SuhiMapLayer, SuhiMapsIndex } from '../types/suhi'

export const DEFAULT_SUHI_LAYER = 'suhi_observed'

/** 503 from these endpoints means "no map export configured", not a database outage. */
function describe(error: ApiError): string {
  if (error.kind === 'http' && error.status === 503) return `SUHI maps not available: ${error.detail}`
  return describeApiError(error)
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
  const [index, setIndex] = useState<SuhiMapsIndex | null>(null)
  const [grid, setGrid] = useState<SuhiMapGrid | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [attempt, setAttempt] = useState(0)
  const [date, setDate] = useState<string | null>(null)
  const [layerId, setLayerId] = useState(DEFAULT_SUHI_LAYER)
  const [opacity, setOpacity] = useState(0.8)
  const [loaded, setLoaded] = useState<{ key: string; values: SuhiLayerValues | null; error: string | null } | null>(null)
  const [pointer, setPointer] = useState<CursorValue | null>(null)

  // Index and grid are loaded once (and on retry), only after the layer is first shown.
  const wanted = visible || index !== null
  useEffect(() => {
    if (!wanted) return
    const abort = new AbortController()
    void Promise.all([fetchSuhiIndex(abort.signal), fetchSuhiGrid(abort.signal)]).then(([i, g]) => {
      if (abort.signal.aborted) return
      if (!i.ok) { if (i.error.kind !== 'aborted') setLoadError(describe(i.error)); return }
      if (!g.ok) { if (g.error.kind !== 'aborted') setLoadError(describe(g.error)); return }
      setLoadError(null)
      setIndex(i.data)
      setGrid(g.data)
      setDate((current) => current ?? i.data.dates[i.data.dates.length - 1]?.date ?? null)
    })
    return () => abort.abort()
    // `wanted` flips to true only once; `attempt` retries a failed load.
  }, [wanted, attempt])

  const selectedDate = index?.dates.find((d) => d.date === date) ?? null
  const layerAvailable = selectedDate?.layers.includes(layerId) ?? false

  // Key of the values the map should show; `loaded` records which key the
  // current values/error belong to, so stale responses are never displayed.
  const requestedKey = visible && date && layerAvailable ? `${date}/${layerId}` : null
  useEffect(() => {
    if (!requestedKey || !date) return
    const abort = new AbortController()
    void fetchSuhiLayer(date, layerId, abort.signal).then((result) => {
      if (abort.signal.aborted) return
      if (result.ok) setLoaded({ key: requestedKey, values: result.data, error: null })
      else if (result.error.kind !== 'aborted') setLoaded({ key: requestedKey, values: null, error: describe(result.error) })
    })
    return () => abort.abort()
  }, [requestedKey, date, layerId])
  const current = loaded && loaded.key === requestedKey ? loaded : null
  const values = current?.values ?? null
  const valuesError = current?.error ?? null
  const loadingValues = requestedKey !== null && current === null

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
    retry: () => { setLoadError(null); setAttempt((a) => a + 1) },
    index, dates: index?.dates ?? [], layers: index?.layers ?? [],
    date, setDate, selectedDate,
    layerId, setLayerId, layer, displayRange, layerAvailable,
    opacity, setOpacity,
    loadingValues, valuesError, cursor,
  }
}

export type SuhiMapsController = ReturnType<typeof useSuhiMaps>
