// @vitest-environment jsdom
import { act, cleanup, renderHook } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { createFakeMapContext, fakeStationFeature } from '../testSupport/fakeMapContext'
import { useMapSelection } from './useMapSelection'

afterEach(cleanup)

describe('useMapSelection: resolving a click against multiple layers in one pass', () => {
  it('selects the single element a click hits', () => {
    const fake = createFakeMapContext()
    const { result } = renderHook(() => useMapSelection(fake.context))

    fake.setHits([{ feature: fakeStationFeature(7), layer: 'meteo' }])
    act(() => fake.click())

    expect(result.current.selected).toEqual({ kind: 'station', pkid: 7 })
    expect(result.current.candidates).toBeNull()
  })

  it('offers a chooser, without picking either, when a click hits both an AOI and a station', () => {
    const fake = createFakeMapContext()
    const { result } = renderHook(() => useMapSelection(fake.context))

    fake.setHits([
      { feature: fakeStationFeature(7), layer: 'meteo' },
      { feature: {} as never, layer: 'aoi' },
    ])
    act(() => fake.click())

    // Order must not matter for correctness: both candidates are present,
    // and neither is auto-picked, regardless of which layer the fake
    // hit-test happens to report first.
    expect(result.current.selected).toBeNull()
    expect(result.current.candidates).toHaveLength(2)
    expect(result.current.candidates).toEqual(
      expect.arrayContaining([{ kind: 'station', pkid: 7 }, { kind: 'aoi' }]),
    )
  })

  it('resolves the chooser via select(), matching whichever candidate was picked', () => {
    const fake = createFakeMapContext()
    const { result } = renderHook(() => useMapSelection(fake.context))

    fake.setHits([
      { feature: fakeStationFeature(7), layer: 'meteo' },
      { feature: {} as never, layer: 'aoi' },
    ])
    act(() => fake.click())
    expect(result.current.candidates).not.toBeNull()

    act(() => result.current.select({ kind: 'aoi' }))

    expect(result.current.selected).toEqual({ kind: 'aoi' })
    expect(result.current.candidates).toBeNull()
  })

  it('clears the selection on a click that hits nothing', () => {
    const fake = createFakeMapContext()
    const { result } = renderHook(() => useMapSelection(fake.context))

    fake.setHits([{ feature: fakeStationFeature(7), layer: 'meteo' }])
    act(() => fake.click())
    expect(result.current.selected).not.toBeNull()

    fake.setHits([])
    act(() => fake.click())
    expect(result.current.selected).toBeNull()
    expect(result.current.candidates).toBeNull()
  })

  it('ignores clicks while drawing is active, never changing the current selection', () => {
    const fake = createFakeMapContext()
    const { result } = renderHook(() => useMapSelection(fake.context))

    fake.setHits([{ feature: fakeStationFeature(7), layer: 'meteo' }])
    act(() => fake.click())
    expect(result.current.selected).toEqual({ kind: 'station', pkid: 7 })

    fake.context.draw.setActive(true)
    fake.setHits([{ feature: fakeStationFeature(9), layer: 'meteo' }])
    act(() => fake.click())

    // Still station 7: the click on marker 9 during drawing must not have
    // changed what is inspected.
    expect(result.current.selected).toEqual({ kind: 'station', pkid: 7 })
  })

  it('calls onOpen for a new selection or a chooser, but not for closing (select(null))', () => {
    const onOpen = vi.fn()
    const fake = createFakeMapContext()
    const { result } = renderHook(() => useMapSelection(fake.context, onOpen))

    fake.setHits([{ feature: fakeStationFeature(7), layer: 'meteo' }])
    act(() => fake.click())
    expect(onOpen).toHaveBeenCalledTimes(1)

    act(() => result.current.select(null))
    expect(onOpen).toHaveBeenCalledTimes(1)

    act(() => result.current.select({ kind: 'aoi' }))
    expect(onOpen).toHaveBeenCalledTimes(2)
  })
})
