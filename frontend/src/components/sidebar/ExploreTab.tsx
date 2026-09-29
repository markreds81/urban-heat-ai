import type { MeteoLayerController } from '../../hooks/useMeteoLayer'
import { BaseMapSection } from './BaseMapSection'
import { MeteoLayerSection } from './MeteoLayerSection'

interface ExploreTabProps {
  isBaseLayerVisible: boolean
  onBaseLayerVisibleChange: (visible: boolean) => void
  meteo: MeteoLayerController
}

/**
 * Layer management: one section per layer, each with an independent
 * visibility toggle and (where there is anything to configure) an
 * expand/collapse toggle for its controls. Only layers actually
 * implemented are listed here - no placeholder satellite/analysis entries.
 * Adding a future layer type means adding another section like
 * `MeteoLayerSection`, not extending a plugin registry.
 */
export function ExploreTab({ isBaseLayerVisible, onBaseLayerVisibleChange, meteo }: ExploreTabProps) {
  return (
    <>
      <BaseMapSection isVisible={isBaseLayerVisible} onVisibleChange={onBaseLayerVisibleChange} />
      <MeteoLayerSection controller={meteo} />
    </>
  )
}
