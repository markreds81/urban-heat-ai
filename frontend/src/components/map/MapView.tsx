import type { RefObject } from 'react'

interface MapViewProps {
  /** Container the OpenLayers map attaches to (see `useAoiMap`). */
  containerRef: RefObject<HTMLDivElement | null>
  isDrawing: boolean
}

/** Map viewport. It renders the container and a drawing hint, nothing else. */
export function MapView({ containerRef, isDrawing }: MapViewProps) {
  return (
    <div className="map-view">
      <div ref={containerRef} className="map-view__canvas" />
      {isDrawing && (
        <p className="map-view__hint" role="status">
          Click on the map to add vertices, double-click to close the polygon.
        </p>
      )}
    </div>
  )
}
