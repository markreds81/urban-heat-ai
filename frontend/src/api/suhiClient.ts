/** Typed calls to the read-only SUHI map API (backend/app/routers/suhi.py). */
import type { SuhiLayerValues, SuhiMapGrid, SuhiMapsIndex } from '../types/suhi'
import { request, type ApiResult } from './meteoClient'

export function fetchSuhiIndex(signal?: AbortSignal): Promise<ApiResult<SuhiMapsIndex>> {
  return request<SuhiMapsIndex>('/api/v1/suhi/maps', undefined, { signal })
}

export function fetchSuhiGrid(signal?: AbortSignal): Promise<ApiResult<SuhiMapGrid>> {
  return request<SuhiMapGrid>('/api/v1/suhi/maps/grid', undefined, { signal })
}

export function fetchSuhiLayer(date: string, layerId: string, signal?: AbortSignal): Promise<ApiResult<SuhiLayerValues>> {
  return request<SuhiLayerValues>(
    `/api/v1/suhi/maps/${encodeURIComponent(date)}/${encodeURIComponent(layerId)}`, undefined, { signal })
}
