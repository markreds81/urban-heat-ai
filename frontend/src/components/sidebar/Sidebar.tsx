import type { MunicipalitiesController } from '../../hooks/useMunicipalities'
import type { MapSelectionController } from '../../hooks/useMapSelection'
import type { MeteoLayerController } from '../../hooks/useMeteoLayer'
import type { SuhiMapsController } from '../../hooks/useSuhiMaps'
import type { AoiSummary } from '../../types/aoi'
import { DetailsTab } from './DetailsTab'
import { ExploreTab } from './ExploreTab'
import { TabList, TabPanel, type TabDefinition } from './Tabs'

export type SidebarTabId = 'explore' | 'details'

const TABS: TabDefinition[] = [
  { id: 'explore', label: 'Explore' },
  { id: 'details', label: 'Details' },
]

interface SidebarProps {
  activeTab: SidebarTabId
  onActiveTabChange: (tab: SidebarTabId) => void
  isBaseLayerVisible: boolean
  onBaseLayerVisibleChange: (visible: boolean) => void
  municipalities?: MunicipalitiesController
  suhi?: SuhiMapsController
  meteo: MeteoLayerController
  mapSelection: MapSelectionController
  aoi: AoiSummary | null
}

/**
 * Right-hand sidebar: a fixed Explore/Details tab header over a scrollable
 * content area. Both panels stay mounted at all times (see `Tabs.tsx`), so
 * switching tabs never recreates the map, reloads data, or loses expanded
 * sections/in-progress filters.
 */
export function Sidebar({
  activeTab,
  onActiveTabChange,
  isBaseLayerVisible,
  onBaseLayerVisibleChange,
  meteo,
  municipalities,
  suhi,
  mapSelection,
  aoi,
}: SidebarProps) {
  return (
    <aside className="sidebar" aria-label="Tools">
      <TabList
        tabs={TABS}
        activeTabId={activeTab}
        onActiveTabChange={(id) => onActiveTabChange(id as SidebarTabId)}
      />
      <div className="sidebar__content">
        <TabPanel id="explore" isActive={activeTab === 'explore'}>
          <ExploreTab
            isBaseLayerVisible={isBaseLayerVisible}
            onBaseLayerVisibleChange={onBaseLayerVisibleChange}
            municipalities={municipalities}
            suhi={suhi}
            meteo={meteo}
            aoi={aoi}
          />
        </TabPanel>
        <TabPanel id="details" isActive={activeTab === 'details'}>
          <DetailsTab suhi={suhi} municipalities={municipalities} mapSelection={mapSelection} meteo={meteo} aoi={aoi} />
        </TabPanel>
      </div>
    </aside>
  )
}
