import { LayerSectionHeader } from './LayerSectionHeader'
import { SidebarSection } from './SidebarSection'

interface BaseMapSectionProps {
  isVisible: boolean
  onVisibleChange: (visible: boolean) => void
}

/** Base map management, kept in its own section, distinct from data layers. */
export function BaseMapSection({ isVisible, onVisibleChange }: BaseMapSectionProps) {
  return (
    <SidebarSection title="Base map">
      <LayerSectionHeader name="OpenStreetMap" isVisible={isVisible} onVisibleChange={onVisibleChange} />
      <p className="hint">Tiles © OpenStreetMap contributors.</p>
    </SidebarSection>
  )
}
