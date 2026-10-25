import { useState } from 'react'

import { AppHeader } from './components/layout/AppHeader'
import { MapView } from './components/map/MapView'
import { Sidebar, type SidebarTabId } from './components/sidebar/Sidebar'
import { useAoiMap } from './hooks/useAoiMap'
import { useGeolocation } from './hooks/useGeolocation'
import { useGisMap } from './hooks/useGisMap'
import { useMapSelection } from './hooks/useMapSelection'
import { useMunicipalities } from './hooks/useMunicipalities'
import { useMeteoLayer } from './hooks/useMeteoLayer'
import { useSuhiTestLayers } from './hooks/useSuhiTestLayers'

export default function App() {
  const { containerRef, context } = useGisMap()
  const [activeTab, setActiveTab] = useState<SidebarTabId>('explore')

  // A new selection (a click resolving to one element, several candidates,
  // or a freshly drawn AOI) opens Details automatically, triggered directly
  // by the event that creates it. Clearing the selection (Close, or
  // clicking empty space) never forces a tab switch either way.
  const mapSelection = useMapSelection(context, () => setActiveTab('details'))
  const aoi = useAoiMap(context, mapSelection)
  const meteo = useMeteoLayer(context, mapSelection, aoi.aoi?.boundingBox ?? null)
  const municipalities = useMunicipalities(context, mapSelection)
  const suhi = useSuhiTestLayers(context)
  const geolocation = useGeolocation(context)

  return (
    <div className="app">
      <AppHeader />
      <div className="app__body">
        <MapView
          containerRef={containerRef}
          isDrawing={aoi.isDrawing}
          hasAoi={aoi.aoi !== null}
          onStartDrawing={aoi.startDrawing}
          onCancelDrawing={aoi.cancelDrawing}
          onDeleteAoi={aoi.deleteAoi}
          isLocating={geolocation.isLocating}
          locateError={geolocation.error}
          onLocate={geolocation.locate}
        />
        <Sidebar
          activeTab={activeTab}
          onActiveTabChange={setActiveTab}
          isBaseLayerVisible={aoi.isBaseLayerVisible}
          onBaseLayerVisibleChange={aoi.setBaseLayerVisible}
          municipalities={municipalities}
          meteo={meteo}
          suhi={suhi}
          mapSelection={mapSelection}
          aoi={aoi.aoi}
        />
      </div>
    </div>
  )
}
