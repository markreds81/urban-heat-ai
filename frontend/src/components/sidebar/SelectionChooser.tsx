import { Grid2x2, Hexagon, MapPin, X } from 'lucide-react'

import type { SelectableElement } from '../../map/mapSelection'
import { SidebarSection } from './SidebarSection'

interface SelectionChooserProps {
  candidates: SelectableElement[]
  /** Station name lookup for a compact, identifiable label; falls back to
   * the pkid alone if the station isn't (or is no longer) loaded. */
  stationName: (pkid: number) => string | null
  onChoose: (element: SelectableElement) => void
  onDismiss: () => void
}

function labelFor(element: SelectableElement, stationName: (pkid: number) => string | null): string {
  if (element.kind === 'aoi') {
    return 'Area of Interest'
  }
  if (element.kind === 'municipality') return `Municipality: ${element.name}`
  if (element.kind === 'mapCell') return 'Thermal map cell'
  const name = stationName(element.pkid)
  return name ? `Station: ${name}` : `Station #${element.pkid}`
}

/**
 * Compact chooser shown when a single click hits more than one selectable
 * element (e.g. a station marker over the AOI polygon) - resolves the
 * ambiguity explicitly instead of guessing based on interaction order.
 */
export function SelectionChooser({ candidates, stationName, onChoose, onDismiss }: SelectionChooserProps) {
  return (
    <SidebarSection title="Multiple items here">
      <p className="hint">This click hit more than one item. Choose which one to inspect:</p>
      <ul className="chooser-list">
        {candidates.map((candidate) => (
          <li key={candidate.kind === 'station' ? `station-${candidate.pkid}` : candidate.kind === 'municipality' ? `municipality-${candidate.code}` : candidate.kind}>
            <button type="button" className="button chooser-list__button" onClick={() => onChoose(candidate)}>
              {candidate.kind === 'station' ? (
                <MapPin size={16} aria-hidden="true" />
              ) : candidate.kind === 'mapCell' ? (
                <Grid2x2 size={16} aria-hidden="true" />
              ) : (
                <Hexagon size={16} aria-hidden="true" />
              )}
              {labelFor(candidate, stationName)}
            </button>
          </li>
        ))}
      </ul>
      <div className="button-row">
        <button type="button" className="button" onClick={onDismiss}>
          <X size={16} aria-hidden="true" />
          Dismiss
        </button>
      </div>
    </SidebarSection>
  )
}
