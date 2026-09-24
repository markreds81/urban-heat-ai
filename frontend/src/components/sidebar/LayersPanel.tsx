import { SidebarSection } from './SidebarSection'

interface LayersPanelProps {
  isBaseLayerVisible: boolean
  onBaseLayerVisibleChange: (visible: boolean) => void
}

/** Lists the map layers. Only the OSM background exists in this sprint. */
export function LayersPanel({
  isBaseLayerVisible,
  onBaseLayerVisibleChange,
}: LayersPanelProps) {
  return (
    <SidebarSection title="Layers">
      <ul className="layer-list">
        <li className="layer-list__item">
          <label className="layer-list__label">
            <input
              type="checkbox"
              checked={isBaseLayerVisible}
              onChange={(event) =>
                onBaseLayerVisibleChange(event.target.checked)
              }
            />
            <span>OpenStreetMap</span>
          </label>
          <span className="layer-list__role">background</span>
        </li>
      </ul>
      <p className="hint">Tiles © OpenStreetMap contributors.</p>
    </SidebarSection>
  )
}
