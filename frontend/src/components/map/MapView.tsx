import type { RefObject } from 'react'

import { MapToolbar } from './MapToolbar'

interface MapViewProps {
  /** Container the OpenLayers map attaches to (see `useGisMap`). */
  containerRef: RefObject<HTMLDivElement | null>
  isDrawing: boolean
  hasAoi: boolean
  onStartDrawing: () => void
  onCancelDrawing: () => void
  onDeleteAoi: () => void
  isLocating: boolean
  locateError: string | null
  onLocate: () => void
}

/** Map viewport: the container, the floating toolbar overlay, and status hints. */
export function MapView({
  containerRef,
  isDrawing,
  hasAoi,
  onStartDrawing,
  onCancelDrawing,
  onDeleteAoi,
  isLocating,
  locateError,
  onLocate,
}: MapViewProps) {
  return (
    <div className="map-view">
      <div ref={containerRef} className="map-view__canvas" />
      <MapToolbar
        isDrawing={isDrawing}
        hasAoi={hasAoi}
        onStartDrawing={onStartDrawing}
        onCancelDrawing={onCancelDrawing}
        onDeleteAoi={onDeleteAoi}
        isLocating={isLocating}
        onLocate={onLocate}
      />
      {locateError && (
        <p className="map-view__geolocation-error" role="alert">
          {locateError}
        </p>
      )}
      {isDrawing && (
        <p className="map-view__hint" role="status">
          Click on the map to add vertices, double-click to close the polygon.
        </p>
      )}
    </div>
  )
}
