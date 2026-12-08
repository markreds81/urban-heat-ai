import { MunicipalityDetail } from './MunicipalityDetail'
import type { MunicipalitiesController } from '../../hooks/useMunicipalities'
import type { MapSelectionController } from '../../hooks/useMapSelection'
import type { MeteoLayerController } from '../../hooks/useMeteoLayer'
import type { SuhiMapsController } from '../../hooks/useSuhiMaps'
import type { AoiSummary } from '../../types/aoi'
import { AoiInspector } from './AoiInspector'
import { MapCellDetail } from './MapCellDetail'
import { MeteoStationDetail } from './MeteoStationDetail'
import { SelectionChooser } from './SelectionChooser'
import { SidebarSection } from './SidebarSection'

interface DetailsTabProps {
  mapSelection: MapSelectionController
  municipalities?: MunicipalitiesController
  suhi?: SuhiMapsController
  meteo: MeteoLayerController
  aoi: AoiSummary | null
}

/**
 * Shows exactly one thing at a time - a chooser, a station, an AOI, or a
 * prompt - so it is always unambiguous which element is being inspected.
 * Adding a future detail type (e.g. a satellite footprint) means adding one
 * more branch here, not a plugin/registry system.
 */
export function DetailsTab({ mapSelection, meteo, aoi, municipalities, suhi }: DetailsTabProps) {
  if (mapSelection.candidates) {
    return (
      <SelectionChooser
        candidates={mapSelection.candidates}
        stationName={(pkid) => meteo.state.loadedFeatures.find((f) => f.properties.station_pkid === pkid)?.properties.station_display_name ?? null}
        onChoose={mapSelection.select}
        onDismiss={mapSelection.dismissCandidates}
      />
    )
  }

  if (mapSelection.selected?.kind === 'municipality' && municipalities?.selected) {
    return <MunicipalityDetail municipality={municipalities.selected} onClose={() => mapSelection.select(null)} />
  }

  if (mapSelection.selected?.kind === 'station' && meteo.selectedStation) {
    return <MeteoStationDetail station={meteo.selectedStation} onClose={() => mapSelection.select(null)} />
  }

  if (mapSelection.selected?.kind === 'mapCell' && suhi) {
    return <MapCellDetail cell={suhi.cell} unavailable={suhi.cellUnavailable} onClose={() => mapSelection.select(null)} />
  }

  if (mapSelection.selected?.kind === 'aoi' && aoi) {
    return <AoiInspector aoi={aoi} onClose={() => mapSelection.select(null)} />
  }

  return (
    <SidebarSection title="Details">
      <p className="status status--empty">Nothing selected</p>
      <p className="hint">Click a municipality, a station, an Area Of Interest or a thermal map cell on the map to inspect it here.</p>
    </SidebarSection>
  )
}
