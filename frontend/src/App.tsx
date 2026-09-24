import { AppHeader } from './components/layout/AppHeader'
import { MapView } from './components/map/MapView'
import { Sidebar } from './components/sidebar/Sidebar'
import { useAoiMap } from './hooks/useAoiMap'

export default function App() {
  const {
    containerRef,
    isBaseLayerVisible,
    setBaseLayerVisible,
    isDrawing,
    startDrawing,
    cancelDrawing,
    aoi,
    isAoiSelected,
    deleteAoi,
  } = useAoiMap()

  return (
    <div className="app">
      <AppHeader />
      <div className="app__body">
        <MapView containerRef={containerRef} isDrawing={isDrawing} />
        <Sidebar
          isBaseLayerVisible={isBaseLayerVisible}
          onBaseLayerVisibleChange={setBaseLayerVisible}
          isDrawing={isDrawing}
          onStartDrawing={startDrawing}
          onCancelDrawing={cancelDrawing}
          onDeleteAoi={deleteAoi}
          aoi={aoi}
          isAoiSelected={isAoiSelected}
        />
      </div>
    </div>
  )
}
