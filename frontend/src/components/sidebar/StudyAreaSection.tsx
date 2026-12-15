import { Focus } from 'lucide-react'
import { useState } from 'react'

import type { StudyAreaController } from '../../hooks/useStudyArea'
import { LayerSectionHeader } from './LayerSectionHeader'
import { SidebarSection } from './SidebarSection'

/** The study area outline: a visual reference with a visibility toggle and a zoom control. */
export function StudyAreaSection({ controller: c }: { controller: StudyAreaController }) {
  const [isExpanded, setIsExpanded] = useState(true)

  return (
    <SidebarSection title="Study area">
      <LayerSectionHeader
        name="Municipality of Arezzo"
        isVisible={c.visible}
        onVisibleChange={c.setVisible}
        isExpanded={isExpanded}
        onToggleExpanded={() => setIsExpanded((expanded) => !expanded)}
      />
      {c.loading && <p className="hint">Loading the study area…</p>}
      {c.error && (
        <p role="alert">
          {c.error}{' '}
          <button type="button" className="button" onClick={c.retry}>
            Retry
          </button>
        </p>
      )}
      {isExpanded && (
        <div className="layer-section__body">
          <div className="button-row">
            <button
              type="button"
              className="button"
              onClick={c.zoomTo}
              disabled={!c.canZoom}
              aria-label="Zoom to study area"
              title="Zoom to study area"
            >
              <Focus size={16} aria-hidden="true" />
            </button>
          </div>
          {c.metadata && (
            <p className="hint">
              Municipal boundary used by the models (QGIS project layer {c.metadata.source_layer}). Outline simplified by{' '}
              {c.metadata.simplification_metres} m for display; weather observations are not filtered by it.
            </p>
          )}
        </div>
      )}
    </SidebarSection>
  )
}
