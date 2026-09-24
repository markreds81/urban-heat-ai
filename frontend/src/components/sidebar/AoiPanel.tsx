import { SidebarSection } from './SidebarSection'

interface AoiPanelProps {
  isDrawing: boolean
  hasAoi: boolean
  onStartDrawing: () => void
  onCancelDrawing: () => void
  onDeleteAoi: () => void
}

/** Commands to draw and delete the Area Of Interest. */
export function AoiPanel({
  isDrawing,
  hasAoi,
  onStartDrawing,
  onCancelDrawing,
  onDeleteAoi,
}: AoiPanelProps) {
  return (
    <SidebarSection title="Area of Interest">
      <div className="button-row">
        {isDrawing ? (
          <button type="button" className="button" onClick={onCancelDrawing}>
            Cancel drawing
          </button>
        ) : (
          <button
            type="button"
            className="button button--primary"
            onClick={onStartDrawing}
          >
            {hasAoi ? 'Draw new AOI' : 'Draw AOI'}
          </button>
        )}
        <button
          type="button"
          className="button"
          onClick={onDeleteAoi}
          disabled={!hasAoi}
        >
          Delete AOI
        </button>
      </div>
      <p className="hint">
        {isDrawing
          ? 'Drawing in progress: double-click to finish the polygon.'
          : 'One AOI at a time. Click the polygon on the map to select it.'}
      </p>
    </SidebarSection>
  )
}
