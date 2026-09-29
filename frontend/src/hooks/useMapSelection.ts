import { useCallback, useEffect, useRef, useState } from 'react'

import type MapBrowserEvent from 'ol/MapBrowserEvent'

import type { MapContext } from '../map/createMap'
import { selectableElementsAtEvent, type SelectableElement } from '../map/mapSelection'

export interface MapSelectionController {
  /** The element Details should show, or `null` for "nothing selected". */
  selected: SelectableElement | null
  /**
   * Set instead of `selected` when the last click hit more than one
   * selectable element - Details must show a chooser and let the user pick
   * one (via `select`), rather than guessing based on which OpenLayers
   * interaction happened to run first.
   */
  candidates: SelectableElement[] | null
  /** Replaces the selection outright (a click resolving to one element, a
   * chooser pick, "Close" -> `null`, or a freshly drawn AOI). */
  select: (element: SelectableElement | null) => void
  dismissCandidates: () => void
}

/**
 * Single source of truth for "what is currently being inspected", shared by
 * `useAoiMap` and `useMeteoLayer`. A single `singleclick` listener hit-tests
 * every selectable layer (AOI, meteo) in one pass (see
 * map/mapSelection.ts), so which element wins when a click hits several of
 * them never depends on the relative order of separate per-layer
 * OpenLayers `Select` interactions - there are none; this hook is the only
 * thing that decides selection.
 *
 * Clicks are ignored while `context.draw` is active: drawing consumes
 * clicks to place polygon vertices, and must never change what is
 * currently inspected.
 *
 * `onOpen` fires exactly when a *new* selection is made available to
 * inspect - a click resolving to one element, a click producing several
 * candidates, or a programmatic `select(element)` (e.g. a freshly drawn
 * AOI, or a chooser pick) - but never for `select(null)` (closing). The
 * caller (App.tsx) uses it to switch to the Details tab from the event
 * that causes the change, rather than reacting to it in an effect.
 */
export function useMapSelection(context: MapContext | null, onOpen?: () => void): MapSelectionController {
  const [selected, setSelected] = useState<SelectableElement | null>(null)
  const [candidates, setCandidates] = useState<SelectableElement[] | null>(null)

  const onOpenRef = useRef(onOpen)
  useEffect(() => {
    onOpenRef.current = onOpen
  })

  useEffect(() => {
    if (!context) {
      return
    }
    const handleClick = (event: MapBrowserEvent) => {
      if (context.draw.getActive()) {
        return
      }
      const hits = selectableElementsAtEvent(context, event)
      if (hits.length === 0) {
        setSelected(null)
        setCandidates(null)
      } else if (hits.length === 1) {
        setSelected(hits[0]!)
        setCandidates(null)
        onOpenRef.current?.()
      } else {
        setCandidates(hits)
        onOpenRef.current?.()
      }
    }
    context.map.on('singleclick', handleClick)
    return () => {
      context.map.un('singleclick', handleClick)
    }
  }, [context])

  const select = useCallback((element: SelectableElement | null) => {
    setSelected(element)
    setCandidates(null)
    if (element !== null) {
      onOpenRef.current?.()
    }
  }, [])

  const dismissCandidates = useCallback(() => {
    setCandidates(null)
  }, [])

  return { selected, candidates, select, dismissCandidates }
}
