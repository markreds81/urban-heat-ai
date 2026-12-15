import { useCallback, useEffect, useState } from 'react'

import { describeApiError, request } from '../api/meteoClient'
import type { MapContext } from '../map/createMap'
import { replaceStudyArea } from '../map/studyArea'
import type { StudyAreaCollection } from '../types/studyArea'

/** Loads the study area outline once (retry on demand) and controls its visibility. */
export function useStudyArea(context: MapContext | null) {
  const [visible, setVisible] = useState(true)
  const [data, setData] = useState<StudyAreaCollection | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const abort = new AbortController()
    let active = true
    void request<StudyAreaCollection>('/api/v1/study-area', undefined, { signal: abort.signal }).then((result) => {
      if (!active) return
      setLoading(false)
      if (result.ok) {
        setData(result.data)
        setError(null)
      } else if (result.error.kind !== 'aborted') {
        setError(describeApiError(result.error))
      }
    })
    return () => {
      active = false
      abort.abort()
    }
  }, [attempt])

  useEffect(() => {
    if (context && data) replaceStudyArea(context, data)
    return () => {
      context?.studyAreaSource.clear()
    }
  }, [context, data])

  useEffect(() => {
    context?.studyAreaLayer.setVisible(visible)
  }, [context, visible])

  // Shows the outline and fits the view to it (padding, zoom limit and duration as for the
  // former municipality shortcut). The extent is in the view projection (EPSG:3857).
  const zoomTo = useCallback(() => {
    const extent = context?.studyAreaSource.isEmpty() === false ? context.studyAreaSource.getExtent() : null
    if (!context || !extent) return
    setVisible(true)
    context.map.getView().fit(extent, {
      padding: [40, 40, 40, 40],
      maxZoom: 13,
      duration: 350,
    })
  }, [context])

  return {
    visible,
    setVisible,
    loading,
    error,
    retry: () => {
      setLoading(true)
      setError(null)
      setAttempt((a) => a + 1)
    },
    zoomTo,
    canZoom: context !== null && data !== null && data.features.length > 0,
    name: data?.features[0]?.properties.display_name ?? null,
    metadata: data?.metadata ?? null,
  }
}

export type StudyAreaController = ReturnType<typeof useStudyArea>
