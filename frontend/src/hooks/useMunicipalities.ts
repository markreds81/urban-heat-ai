import { useCallback, useEffect, useRef, useState } from 'react'
import { describeApiError, request } from '../api/meteoClient'
import type { MapContext } from '../map/createMap'
import { MUNICIPALITY_SELECTED_STYLE, replaceMunicipalities } from '../map/municipalities'
import type { MunicipalityCollection } from '../types/municipalities'
import type { MapSelectionController } from './useMapSelection'

export function useMunicipalities(context: MapContext | null, selection: MapSelectionController) {
  const [visible, setVisible] = useState(true)
  const [data, setData] = useState<MunicipalityCollection | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [attempt, setAttempt] = useState(0)
  const [filter, setFilter] = useState<string | null>(null)
  const currentSelection = useRef(selection)
  useEffect(() => { currentSelection.current = selection })
  useEffect(() => {
    const abort = new AbortController()
    let active = true
    void request<MunicipalityCollection>('/api/v1/municipalities', undefined, { signal: abort.signal }).then((result) => {
      if (!active) return
      setLoading(false)
      if (result.ok) { setData(result.data); setError(null) }
      else if (result.error.kind !== 'aborted') setError(describeApiError(result.error))
    })
    return () => { active = false; abort.abort() }
  }, [attempt])
  useEffect(() => {
    if (context && data) replaceMunicipalities(context, data)
    return () => { context?.municipalitySource.clear() }
  }, [context, data])
  const selectedCode = selection.selected?.kind === 'municipality' ? selection.selected.code : null
  useEffect(() => {
    if (!context) return
    context.municipalityLayer.setVisible(visible)
    for (const feature of context.municipalitySource.getFeatures()) {
      const code = feature.get('codcom') as string
      feature.setStyle(filter && code !== filter ? [] : code === selectedCode ? MUNICIPALITY_SELECTED_STYLE : undefined)
    }
  }, [context, visible, filter, selectedCode, data])
  const select = useCallback((code: string) => {
    const feature = context?.municipalitySource.getFeatureById(code)
    const geometry = feature?.getGeometry()
    const municipality = data?.features.find((f) => f.id === code)?.properties
    if (!geometry || !municipality || !context) return
    setVisible(true)
    setFilter(code)
    context.map.getView().fit(geometry.getExtent(), { padding: [40, 40, 40, 40], maxZoom: 13, duration: 350 })
    currentSelection.current.select({ kind: 'municipality', code, name: municipality.display_name })
  }, [context, data])
  const toggle = (value: boolean) => {
    setVisible(value)
    if (!value) {
      const current = currentSelection.current
      if (current.selected?.kind === 'municipality') current.select(null)
      else if (current.candidates?.some((c) => c.kind === 'municipality')) current.dismissCandidates()
    }
  }
  return { visible, setVisible: toggle, loading, error,
    retry: () => { setLoading(true); setError(null); setAttempt((a) => a + 1) },
    municipalities: data?.features.map((f) => f.properties) ?? [],
    selected: data?.features.find((f) => f.id === selectedCode)?.properties ?? null,
    filter, showAll: () => setFilter(null), select }
}
export type MunicipalitiesController = ReturnType<typeof useMunicipalities>
