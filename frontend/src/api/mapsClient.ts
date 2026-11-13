/** Typed calls to the read-only map collections API (backend/app/routers/maps.py). */
import type { MapCollectionIndex, MapCollectionSummary } from '../types/maps'
import type { SuhiLayerValues, SuhiMapGrid } from '../types/suhi'
import { request, type ApiResult } from './meteoClient'

const BASE = '/api/v1/maps'

export function fetchCollections(signal?: AbortSignal): Promise<ApiResult<MapCollectionSummary[]>> {
  return request<MapCollectionSummary[]>(BASE, undefined, { signal })
}

export function fetchCollectionIndex(id: string, signal?: AbortSignal): Promise<ApiResult<MapCollectionIndex>> {
  return request<MapCollectionIndex>(`${BASE}/${encodeURIComponent(id)}`, undefined, { signal })
}

export function fetchCollectionGrid(id: string, signal?: AbortSignal): Promise<ApiResult<SuhiMapGrid>> {
  return request<SuhiMapGrid>(`${BASE}/${encodeURIComponent(id)}/grid`, undefined, { signal })
}

export function fetchCollectionLayer(id: string, date: string, layerId: string,
  signal?: AbortSignal): Promise<ApiResult<SuhiLayerValues>> {
  return request<SuhiLayerValues>(
    `${BASE}/${encodeURIComponent(id)}/${encodeURIComponent(date)}/${encodeURIComponent(layerId)}`,
    undefined, { signal })
}
