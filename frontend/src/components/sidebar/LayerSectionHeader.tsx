import { ChevronDown, ChevronRight } from 'lucide-react'

interface LayerSectionHeaderProps {
  name: string
  isVisible: boolean
  onVisibleChange: (visible: boolean) => void
  /** Omit for a layer with nothing to configure (no expandable controls). */
  isExpanded?: boolean
  onToggleExpanded?: () => void
}

/**
 * Visibility checkbox + optional expand/collapse toggle for one layer
 * entry in the Explore tab. The two are independent on purpose: collapsing
 * the controls never changes `isVisible` (the layer stays on the map), and
 * toggling visibility never changes `isExpanded`.
 */
export function LayerSectionHeader({
  name,
  isVisible,
  onVisibleChange,
  isExpanded,
  onToggleExpanded,
}: LayerSectionHeaderProps) {
  return (
    <div className="layer-section__header">
      <label className="layer-list__label">
        <input
          type="checkbox"
          checked={isVisible}
          onChange={(event) => onVisibleChange(event.target.checked)}
        />
        <span>{name}</span>
      </label>
      {onToggleExpanded && (
        <button
          type="button"
          className="layer-section__toggle"
          aria-expanded={isExpanded}
          onClick={onToggleExpanded}
        >
          {isExpanded ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
          {isExpanded ? 'Hide controls' : 'Show controls'}
        </button>
      )}
    </div>
  )
}
