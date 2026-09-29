import type { RefObject } from 'react'
import { useEffect, useRef, useState } from 'react'

import type { MapContext } from '../map/createMap'
import { createMap, disposeMap } from '../map/createMap'

export interface GisMap {
  /** Container the OpenLayers map is rendered into. */
  containerRef: RefObject<HTMLDivElement | null>
  /** `null` until the container has mounted and the map has been created. */
  context: MapContext | null
}

/**
 * Owns the single OpenLayers `Map` instance's lifecycle: creates it once the
 * container mounts, disposes it on unmount, and exposes the resulting
 * `MapContext` for feature-specific hooks (`useAoiMap`, `useMeteoLayer`) to
 * attach their own interactions/state to. Those hooks never create or
 * dispose the map themselves, so there is exactly one owner.
 */
export function useGisMap(): GisMap {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const [context, setContext] = useState<MapContext | null>(null)

  useEffect(() => {
    const container = containerRef.current
    if (!container) {
      return
    }

    const created = createMap(container)
    setContext(created)

    return () => {
      disposeMap(created)
      setContext(null)
    }
  }, [])

  return { containerRef, context }
}
