import type { AoiSummary } from '../../types/aoi'
import { AoiInspector } from './AoiInspector'
import { AoiPanel } from './AoiPanel'
import { LayersPanel } from './LayersPanel'

interface SidebarProps {
  isBaseLayerVisible: boolean
  onBaseLayerVisibleChange: (visible: boolean) => void
  isDrawing: boolean
  onStartDrawing: () => void
  onCancelDrawing: () => void
  onDeleteAoi: () => void
  aoi: AoiSummary | null
  isAoiSelected: boolean
}

/** Right-hand sidebar: layers, AOI tools and AOI inspector. */
export function Sidebar({
  isBaseLayerVisible,
  onBaseLayerVisibleChange,
  isDrawing,
  onStartDrawing,
  onCancelDrawing,
  onDeleteAoi,
  aoi,
  isAoiSelected,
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
    </aside>
  )
}
