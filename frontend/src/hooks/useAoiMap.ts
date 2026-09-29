import { useCallback, useEffect, useState } from 'react'

import type { DrawEvent } from 'ol/interaction/Draw'
import type { SelectEvent } from 'ol/interaction/Select'

import { describeAoi } from '../map/aoiSummary'
import type { MapContext } from '../map/createMap'
import type { AoiSummary } from '../types/aoi'

/** AOI state and commands exposed to the React components. */
export interface AoiMapController {
  isBaseLayerVisible: boolean
  setBaseLayerVisible: (visible: boolean) => void
  isDrawing: boolean
  startDrawing: () => void
  cancelDrawing: () => void
  /** `null` when no AOI is defined. */
  aoi: AoiSummary | null
  isAoiSelected: boolean
  deleteAoi: () => void
}

/**
 * Attaches the Area Of Interest tool (draw / select / delete, background
 * layer visibility) to an already-created map. The map itself is owned by
 * `useGisMap`; this hook only reacts to `context` and is a no-op while it is
 * `null` (before the map has mounted).
 */
export function useAoiMap(context: MapContext | null): AoiMapController {
  const [isBaseLayerVisible, setIsBaseLayerVisible] = useState(true)
  const [isDrawing, setIsDrawing] = useState(false)
  const [aoi, setAoi] = useState<AoiSummary | null>(null)
  const [isAoiSelected, setIsAoiSelected] = useState(false)

  useEffect(() => {
    if (!context) {
      return
    }
    const { aoiSource, draw, select } = context

    // Only one AOI at a time: the previous one is dropped when a new
    // drawing starts.
    const handleDrawStart = () => {
      select.getFeatures().clear()
      aoiSource.clear()
      setAoi(null)
      setIsAoiSelected(false)
    }

    const handleDrawEnd = (event: DrawEvent) => {
      const feature = event.feature
      draw.setActive(false)
      select.setActive(true)
      setIsDrawing(false)
      setAoi(describeAoi(feature))
      // Freshly drawn AOIs start selected, so the inspector is filled in
      // without an extra click.
      select.getFeatures().clear()
      select.getFeatures().push(feature)
      setIsAoiSelected(true)
    }

    const handleSelect = (event: SelectEvent) => {
      // A single AOI is supported, so the first selected feature is enough.
      const selected = event.selected[0]
      setIsAoiSelected(selected !== undefined)
      if (selected) {
        setAoi(describeAoi(selected))
      }
    }

    draw.on('drawstart', handleDrawStart)
    draw.on('drawend', handleDrawEnd)
    select.on('select', handleSelect)

    return () => {
      draw.un('drawstart', handleDrawStart)
      draw.un('drawend', handleDrawEnd)
      select.un('select', handleSelect)
    }
  }, [context])

  const setBaseLayerVisible = useCallback(
    (visible: boolean) => {
      context?.baseLayer.setVisible(visible)
      setIsBaseLayerVisible(visible)
    },
    [context],
  )

  const startDrawing = useCallback(() => {
    if (!context) {
      return
    }
    context.select.setActive(false)
    context.draw.setActive(true)
    setIsDrawing(true)
  }, [context])

  const cancelDrawing = useCallback(() => {
    if (!context) {
      return
    }
    context.draw.abortDrawing()
    context.draw.setActive(false)
    context.select.setActive(true)
    setIsDrawing(false)
  }, [context])

  const deleteAoi = useCallback(() => {
    if (!context) {
      return
    }
    context.select.getFeatures().clear()
    context.aoiSource.clear()
    setAoi(null)
    setIsAoiSelected(false)
  }, [context])

  return {
    isBaseLayerVisible,
    setBaseLayerVisible,
    isDrawing,
    startDrawing,
    cancelDrawing,
    aoi,
    isAoiSelected,
    deleteAoi,
  }
}
