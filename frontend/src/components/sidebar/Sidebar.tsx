import type { MeteoLayerController } from '../../hooks/useMeteoLayer'
import type { AoiSummary } from '../../types/aoi'
import { AoiInspector } from './AoiInspector'
import { AoiPanel } from './AoiPanel'
import { LayersPanel } from './LayersPanel'
import { MeteoPanel } from './MeteoPanel'
import { MeteoStationDetail } from './MeteoStationDetail'

interface SidebarProps {
  isBaseLayerVisible: boolean
  onBaseLayerVisibleChange: (visible: boolean) => void
  isDrawing: boolean
  onStartDrawing: () => void
  onCancelDrawing: () => void
  onDeleteAoi: () => void
  aoi: AoiSummary | null
  isAoiSelected: boolean
  meteo: MeteoLayerController
}

/** Right-hand sidebar: layers, AOI tools, AOI inspector and meteo observations. */
export function Sidebar({
  isBaseLayerVisible,
  onBaseLayerVisibleChange,
  isDrawing,
  onStartDrawing,
  onCancelDrawing,
  onDeleteAoi,
  aoi,
  isAoiSelected,
  meteo,
}: SidebarProps) {
  return (
    <aside className="sidebar" aria-label="Tools">
      <LayersPanel
        isBaseLayerVisible={isBaseLayerVisible}
        onBaseLayerVisibleChange={onBaseLayerVisibleChange}
      />
      <AoiPanel
        isDrawing={isDrawing}
        hasAoi={aoi !== null}
        onStartDrawing={onStartDrawing}
        onCancelDrawing={onCancelDrawing}
        onDeleteAoi={onDeleteAoi}
      />
      <AoiInspector aoi={aoi} isAoiSelected={isAoiSelected} />
      <MeteoPanel controller={meteo} />
      <MeteoStationDetail controller={meteo} />
    </aside>
  )
}
