import { MunicipalitySection } from './MunicipalitySection'
import type { MunicipalitiesController } from '../../hooks/useMunicipalities'
import type { MeteoLayerController } from '../../hooks/useMeteoLayer'
import type { AoiSummary } from '../../types/aoi'
import { BaseMapSection } from './BaseMapSection'
import { MeteoLayerSection } from './MeteoLayerSection'
import type { SuhiMapsController } from '../../hooks/useSuhiMaps'
import { SuhiMapsSection } from './SuhiMapsSection'

interface ExploreTabProps {
  isBaseLayerVisible: boolean
  onBaseLayerVisibleChange: (visible: boolean) => void
  municipalities?: MunicipalitiesController
  suhi?: SuhiMapsController
  meteo: MeteoLayerController
  aoi: AoiSummary | null
}

/**
 * Layer management: one section per layer, each with an independent
 * visibility toggle and (where there is anything to configure) an
 * expand/collapse toggle for its controls. Only layers actually
 * implemented are listed here - no placeholder entries.
 * Adding a future layer type means adding another section like
 * `MeteoLayerSection`, not extending a plugin registry.
 */
export function ExploreTab({ isBaseLayerVisible, onBaseLayerVisibleChange, meteo, aoi, municipalities, suhi }: ExploreTabProps) {
  return (
    <>
      <BaseMapSection isVisible={isBaseLayerVisible} onVisibleChange={onBaseLayerVisibleChange} />
      {municipalities && <MunicipalitySection controller={municipalities} />}
      <MeteoLayerSection controller={meteo} aoi={aoi} />
      {suhi && <SuhiMapsSection controller={suhi} />}
    </>
  )
}
