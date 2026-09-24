import type { RefObject } from 'react'
import { useCallback, useEffect, useRef, useState } from 'react'

import type { DrawEvent } from 'ol/interaction/Draw'
import type { SelectEvent } from 'ol/interaction/Select'

import { describeAoi } from '../map/aoiSummary'
import type { MapContext } from '../map/createMap'
import { createMap, disposeMap } from '../map/createMap'
import type { AoiSummary } from '../types/aoi'

/** Map state and commands exposed to the React components. */
export interface AoiMapController {
  /** Container the OpenLayers map is rendered into. */
  containerRef: RefObject<HTMLDivElement | null>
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
 * Owns the OpenLayers map lifecycle and mirrors the parts of its state that
 * the UI needs. The map itself lives in `src/map`; this hook is the only
 * bridge between it and React.
 */
export function useAoiMap(): AoiMapController {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const contextRef = useRef<MapContext | null>(null)

  const [isBaseLayerVisible, setIsBaseLayerVisible] = useState(true)
  const [isDrawing, setIsDrawing] = useState(false)
  const [aoi, setAoi] = useState<AoiSummary | null>(null)
  const [isAoiSelected, setIsAoiSelected] = useState(false)

  useEffect(() => {
    const container = containerRef.current
    if (!container) {
      return
    }

    const context = createMap(container)
    contextRef.current = context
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
      disposeMap(context)
      contextRef.current = null
    }
  }, [])

  const setBaseLayerVisible = useCallback((visible: boolean) => {
    contextRef.current?.baseLayer.setVisible(visible)
    setIsBaseLayerVisible(visible)
  }, [])

  const startDrawing = useCallback(() => {
    const context = contextRef.current
    if (!context) {
      return
    }
    context.select.setActive(false)
    context.draw.setActive(true)
    setIsDrawing(true)
  }, [])

  const cancelDrawing = useCallback(() => {
    const context = contextRef.current
    if (!context) {
      return
    }
    context.draw.abortDrawing()
    context.draw.setActive(false)
    context.select.setActive(true)
    setIsDrawing(false)
  }, [])

  const deleteAoi = useCallback(() => {
    const context = contextRef.current
    if (!context) {
      return
    }
    context.select.getFeatures().clear()
    context.aoiSource.clear()
    setAoi(null)
    setIsAoiSelected(false)
  }, [])

  return {
    containerRef,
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
