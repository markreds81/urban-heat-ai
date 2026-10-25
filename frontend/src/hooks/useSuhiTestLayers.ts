import { useCallback, useEffect, useState } from 'react'

import { apiUrl, describeApiError, request } from '../api/meteoClient'
import type { MapContext } from '../map/createMap'
import { clearSuhiImage, showSuhiImage, type SuhiImageStatus } from '../map/suhiLayer'
import type { SuhiLayerKey, SuhiTestLayersOut } from '../types/suhi'

export const DEFAULT_SUHI_OPACITY = 0.8

/**
 * Bridge between the SUHI spatial-test overlay (map/suhiLayer.ts) and the
 * Explore section. Loads the export metadata once (retryable), shows one of
 * the three layers at a time and tracks the image load separately from the
 * metadata load. Never touches selection, AOI, municipalities or meteo state.
 */
export function useSuhiTestLayers(context: MapContext | null) {
  const [visible, setVisible] = useState(false)
  const [layerKey, setLayerKey] = useState<SuhiLayerKey>('observed')
  const [opacity, setOpacity] = useState(DEFAULT_SUHI_OPACITY)
  const [metadata, setMetadata] = useState<SuhiTestLayersOut | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [attempt, setAttempt] = useState(0)
  // Status of the image at `url`; any other (or no) URL reads as 'idle', so a new image never inherits it.
  const [image, setImage] = useState<{ url: string; status: SuhiImageStatus } | null>(null)
  const [imageAttempt, setImageAttempt] = useState(0)

  useEffect(() => {
    const abort = new AbortController()
    let active = true
    void request<SuhiTestLayersOut>('/api/v1/suhi/test-layers', undefined, { signal: abort.signal }).then((result) => {
      if (!active) return
      setLoading(false)
      if (result.ok) { setMetadata(result.data); setError(null) }
      else if (result.error.kind !== 'aborted') setError(describeApiError(result.error))
    })
    return () => { active = false; abort.abort() }
  }, [attempt])

  const activeLayer = metadata?.layers.find((layer) => layer.key === layerKey) ?? null
  const imageUrl = activeLayer?.image_url ?? null
  const extent = metadata?.display.extent ?? null
  const url = imageUrl ? imageRequestUrl(imageUrl, imageAttempt) : null
  const imageStatus = image && image.url === url ? image.status : 'idle'

  useEffect(() => {
    if (!context || !url || !extent) return
    const detach = showSuhiImage(context, url, extent, (status) => setImage({ url, status }))
    return () => { detach(); clearSuhiImage(context) }
  }, [context, url, extent])

  useEffect(() => {
    context?.suhiLayer.setVisible(visible)
  }, [context, visible])

  useEffect(() => {
    context?.suhiLayer.setOpacity(opacity)
  }, [context, opacity])

  const fitExtent = useCallback(() => {
    if (!context || !extent) return
    context.map.getView().fit(extent, { padding: [40, 40, 40, 40], duration: 350 })
  }, [context, extent])

  const retry = () => {
    if (error || !metadata) {
      setLoading(true)
      setError(null)
      setAttempt((a) => a + 1)
    } else {
      setImageAttempt((a) => a + 1)
    }
  }

  return {
    visible, setVisible, layerKey, setLayerKey, opacity, setOpacity,
    metadata, activeLayer, loading, error, imageStatus, retry, fitExtent,
  }
}
/** A retry adds a query parameter the backend ignores, so the browser fetches the image again. */
function imageRequestUrl(path: string, attempt: number): string {
  const url = new URL(apiUrl(path))
  if (attempt > 0) url.searchParams.set('attempt', String(attempt))
  return url.toString()
}

export type SuhiTestLayersController = ReturnType<typeof useSuhiTestLayers>
