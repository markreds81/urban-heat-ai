import { AppHeader } from './components/layout/AppHeader'
import { MapView } from './components/map/MapView'
import { Sidebar } from './components/sidebar/Sidebar'
import { useAoiMap } from './hooks/useAoiMap'
import { useGisMap } from './hooks/useGisMap'
import { useMeteoLayer } from './hooks/useMeteoLayer'

export default function App() {
  const { containerRef, context } = useGisMap()
  const aoi = useAoiMap(context)
  const meteo = useMeteoLayer(context)

  return (
    <div className="app">
      <AppHeader />
      <div className="app__body">
        <MapView containerRef={containerRef} isDrawing={aoi.isDrawing} />
        <Sidebar
          isBaseLayerVisible={aoi.isBaseLayerVisible}
          onBaseLayerVisibleChange={aoi.setBaseLayerVisible}
          isDrawing={aoi.isDrawing}
          onStartDrawing={aoi.startDrawing}
          onCancelDrawing={aoi.cancelDrawing}
          onDeleteAoi={aoi.deleteAoi}
          aoi={aoi.aoi}
          isAoiSelected={aoi.isAoiSelected}
          meteo={meteo}
        />
      </div>
    </div>
  )
}
