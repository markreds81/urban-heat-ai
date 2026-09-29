import { useCallback, useState } from 'react'

import type { MapContext } from '../map/createMap'
import { centerMapOnLonLat } from '../map/mapView'

export interface GeolocationController {
  isLocating: boolean
  /** `null` unless the last attempt failed - cleared as soon as a new one starts. */
  error: string | null
  locate: () => void
}

function describeGeolocationError(error: GeolocationPositionError): string {
  switch (error.code) {
    case error.PERMISSION_DENIED:
      return 'Location access was denied.'
    case error.POSITION_UNAVAILABLE:
      return 'Current position unavailable.'
    case error.TIMEOUT:
      return 'Locating the current position timed out.'
    default:
      return 'Could not determine the current position.'
  }
}

/**
 * "Center the map on my current location", via the browser's own
 * Geolocation API - never the backend; this is a client-side convenience,
 * not a saved or shared position. A no-op while `context` is `null` (map
 * not mounted yet).
 */
export function useGeolocation(context: MapContext | null): GeolocationController {
  const [isLocating, setIsLocating] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const locate = useCallback(() => {
    if (!context) {
      return
    }
    if (!navigator.geolocation) {
      setError('Geolocation is not supported by this browser.')
      return
    }
    setIsLocating(true)
    setError(null)
    navigator.geolocation.getCurrentPosition(
      (position) => {
        setIsLocating(false)
        centerMapOnLonLat(context, [position.coords.longitude, position.coords.latitude])
      },
      (positionError) => {
        setIsLocating(false)
        setError(describeGeolocationError(positionError))
      },
      { enableHighAccuracy: true, timeout: 10_000 },
    )
  }, [context])

  return { isLocating, error, locate }
}
