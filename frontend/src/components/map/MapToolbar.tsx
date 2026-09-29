import { LocateFixed, Pencil, Trash2, X } from 'lucide-react'

interface MapToolbarProps {
  isDrawing: boolean
  hasAoi: boolean
  onStartDrawing: () => void
  onCancelDrawing: () => void
  onDeleteAoi: () => void
  isLocating: boolean
  onLocate: () => void
}

/**
 * Floating toolbar overlaid on the map (top right, clear of OpenLayers' own
 * zoom control at top left and the attribution control at bottom right):
 * AOI drawing tools plus "center on my current location" (browser
 * Geolocation API - see hooks/useGeolocation.ts). Selecting the AOI is not
 * a toolbar action - it happens by clicking it on the map, same as before
 * (see hooks/useMapSelection.ts) - there is no dedicated "select" button
 * because the existing flow never had one.
 */
export function MapToolbar({
  isDrawing,
  hasAoi,
  onStartDrawing,
  onCancelDrawing,
  onDeleteAoi,
  isLocating,
  onLocate,
}: MapToolbarProps) {
  return (
    <div className="map-toolbar" role="toolbar" aria-label="Map tools">
      {isDrawing ? (
        <button
          type="button"
          className="map-toolbar__button"
          onClick={onCancelDrawing}
          aria-pressed="true"
          title="Cancel drawing"
        >
          <X size={16} aria-hidden="true" />
          Cancel drawing
        </button>
      ) : (
        <button
          type="button"
          className="map-toolbar__button"
          onClick={onStartDrawing}
          aria-pressed="false"
          title={hasAoi ? 'Draw a new Area Of Interest, replacing the current one' : 'Draw an Area Of Interest'}
        >
          <Pencil size={16} aria-hidden="true" />
          {hasAoi ? 'Draw new AOI' : 'Draw AOI'}
        </button>
      )}
      <button
        type="button"
        className="map-toolbar__button"
        onClick={onDeleteAoi}
        disabled={!hasAoi}
        title="Delete the current Area Of Interest"
      >
        <Trash2 size={16} aria-hidden="true" />
        Delete AOI
      </button>
      <button
        type="button"
        className="map-toolbar__button"
        onClick={onLocate}
        disabled={isLocating}
        title="Center the map on your current location"
      >
        <LocateFixed size={16} aria-hidden="true" />
        {isLocating ? 'Locating…' : 'My location'}
      </button>
    </div>
  )
}
