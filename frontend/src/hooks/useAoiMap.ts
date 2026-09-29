import { useCallback, useEffect, useRef, useState } from 'react'

import type { DrawEvent } from 'ol/interaction/Draw'

import { setAoiSelectionStyle } from '../map/aoiLayer'
import { describeAoi } from '../map/aoiSummary'
import type { MapContext } from '../map/createMap'
import type { AoiSummary } from '../types/aoi'
import type { MapSelectionController } from './useMapSelection'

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
 * Attaches the Area Of Interest tool (draw / delete, background layer
 * visibility) to an already-created map. The map itself is owned by
 * `useGisMap`; this hook only reacts to `context` and is a no-op while it is
 * `null` (before the map has mounted).
 *
 * AOI *selection* (as opposed to drawing) is owned by the shared
 * `mapSelection` (see useMapSelection.ts), not by this hook: an OpenLayers
 * `Select` interaction would hit-test the AOI layer independently of the
 * meteo layer, and which one "wins" a click hitting both would depend on
 * interaction order. This hook only decides *when* the shared selection
 * should become/stop being the AOI (drawing starting/ending, deleting) and
 * applies the matching style.
 */
export function useAoiMap(context: MapContext | null, mapSelection: MapSelectionController): AoiMapController {
  const [isBaseLayerVisible, setIsBaseLayerVisible] = useState(true)
  const [isDrawing, setIsDrawing] = useState(false)
  const [aoi, setAoi] = useState<AoiSummary | null>(null)

  const isAoiSelected = mapSelection.selected?.kind === 'aoi'

  // Always-current ref so the drawing listeners below (subscribed once per
  // `context`, not per render) never close over a stale `mapSelection`.
  // Updated in an effect (not during render) so render itself stays pure.
  const mapSelectionRef = useRef(mapSelection)
  useEffect(() => {
    mapSelectionRef.current = mapSelection
  })

  useEffect(() => {
    if (!context) {
      return
    }
    const { aoiSource, draw } = context

    // Only one AOI at a time: the previous one is dropped when a new
    // drawing starts.
    const handleDrawStart = () => {
      aoiSource.clear()
      setAoi(null)
      if (mapSelectionRef.current.selected?.kind === 'aoi') {
        mapSelectionRef.current.select(null)
      }
    }

    const handleDrawEnd = (event: DrawEvent) => {
      draw.setActive(false)
      setIsDrawing(false)
      setAoi(describeAoi(event.feature))
      // A freshly drawn AOI is selected automatically, so Details opens
      // showing it without an extra click.
      mapSelectionRef.current.select({ kind: 'aoi' })
    }

    draw.on('drawstart', handleDrawStart)
    draw.on('drawend', handleDrawEnd)

    return () => {
      draw.un('drawstart', handleDrawStart)
      draw.un('drawend', handleDrawEnd)
    }
  }, [context])

  // Applies the selected/unselected AOI style whenever the shared
  // selection or the AOI feature itself changes.
  useEffect(() => {
    if (!context) {
      return
    }
    setAoiSelectionStyle(context.aoiSource, isAoiSelected)
  }, [context, isAoiSelected, aoi])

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
    context.draw.setActive(true)
    setIsDrawing(true)
  }, [context])

  const cancelDrawing = useCallback(() => {
    if (!context) {
      return
    }
    context.draw.abortDrawing()
    context.draw.setActive(false)
    setIsDrawing(false)
  }, [context])

  const deleteAoi = useCallback(() => {
    if (!context) {
      return
    }
    context.aoiSource.clear()
    setAoi(null)
    if (mapSelection.selected?.kind === 'aoi') {
      mapSelection.select(null)
    }
  }, [context, mapSelection])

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
