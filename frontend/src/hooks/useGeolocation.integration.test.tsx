// @vitest-environment jsdom
import { fromLonLat } from 'ol/proj'
import { act, cleanup, renderHook } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { MAP_PROJECTION } from '../map/config'
import { createFakeMapContext } from '../testSupport/fakeMapContext'
import { useGeolocation } from './useGeolocation'

afterEach(cleanup)

/** Stands in for `navigator.geolocation.getCurrentPosition`, resolving or
 * rejecting on demand rather than immediately - mirrors the deferred-promise
 * pattern used for the API mocks elsewhere, since the real call is async
 * from React's point of view even though it is not a `fetch`. */
function stubGeolocation() {
  let deferredSuccess: ((position: GeolocationPosition) => void) | null = null
  let deferredError: ((error: GeolocationPositionError) => void) | null = null
  const getCurrentPosition = vi.fn(
    (onSuccess: (position: GeolocationPosition) => void, onError: (error: GeolocationPositionError) => void) => {
      deferredSuccess = onSuccess
      deferredError = onError
    },
  )
  vi.stubGlobal('navigator', { geolocation: { getCurrentPosition } })
  return {
    resolveWith: (coords: { latitude: number; longitude: number }) => {
      deferredSuccess?.({ coords } as GeolocationPosition)
    },
    rejectWith: (code: number) => {
      const PERMISSION_DENIED = 1
      const POSITION_UNAVAILABLE = 2
      const TIMEOUT = 3
      deferredError?.({ code, PERMISSION_DENIED, POSITION_UNAVAILABLE, TIMEOUT } as GeolocationPositionError)
    },
  }
}

describe('useGeolocation', () => {
  it('does nothing while the map is not mounted yet', () => {
    stubGeolocation()
    const { result } = renderHook(() => useGeolocation(null))

    act(() => result.current.locate())

    expect(result.current.isLocating).toBe(false)
    expect(result.current.error).toBeNull()
  })

  it('reports a clear error when the browser has no Geolocation support', () => {
    vi.stubGlobal('navigator', {})
    const fake = createFakeMapContext()
    const { result } = renderHook(() => useGeolocation(fake.context))

    act(() => result.current.locate())

    expect(result.current.error).toBe('Geolocation is not supported by this browser.')
    expect(result.current.isLocating).toBe(false)
  })

  it('centers the map view on the resolved position and clears the loading flag', () => {
    const geolocation = stubGeolocation()
    const fake = createFakeMapContext()
    const { result } = renderHook(() => useGeolocation(fake.context))

    act(() => result.current.locate())
    expect(result.current.isLocating).toBe(true)

    act(() => geolocation.resolveWith({ latitude: 43.77, longitude: 11.25 }))

    expect(result.current.isLocating).toBe(false)
    expect(result.current.error).toBeNull()
    const center = fake.context.map.getView().getCenter()
    const expected = fromLonLat([11.25, 43.77], MAP_PROJECTION)
    expect(center?.[0]).toBeCloseTo(expected[0]!, 6)
    expect(center?.[1]).toBeCloseTo(expected[1]!, 6)
  })

  it('surfaces a permission-denied error without touching the view', () => {
    const geolocation = stubGeolocation()
    const fake = createFakeMapContext()
    const originalCenter = fake.context.map.getView().getCenter()
    const { result } = renderHook(() => useGeolocation(fake.context))

    act(() => result.current.locate())
    act(() => geolocation.rejectWith(1))

    expect(result.current.isLocating).toBe(false)
    expect(result.current.error).toBe('Location access was denied.')
    expect(fake.context.map.getView().getCenter()).toEqual(originalCenter)
  })

  it('clears a previous error as soon as a new attempt starts', () => {
    const geolocation = stubGeolocation()
    const fake = createFakeMapContext()
    const { result } = renderHook(() => useGeolocation(fake.context))

    act(() => result.current.locate())
    act(() => geolocation.rejectWith(3))
    expect(result.current.error).toBe('Locating the current position timed out.')

    act(() => result.current.locate())
    expect(result.current.error).toBeNull()
  })
})
