import { X } from 'lucide-react'

import { GEOGRAPHIC_PROJECTION } from '../../map/config'
import type { AoiSummary } from '../../types/aoi'
import { formatArea, formatDegrees, formatLonLat } from '../../utils/format'
import { SidebarSection } from './SidebarSection'

interface AoiInspectorProps {
  aoi: AoiSummary
  onClose: () => void
}

interface PropertyProps {
  label: string
  value: string
}

function Property({ label, value }: PropertyProps) {
  return (
    <div className="property">
      <dt className="property__label">{label}</dt>
      <dd className="property__value">{value}</dd>
    </div>
  )
}

/**
 * Detail of the Area Of Interest, in the Details tab. Purely
 * presentational: whether the AOI is the currently inspected element is
 * decided by the caller (see hooks/useMapSelection.ts).
 */
export function AoiInspector({ aoi, onClose }: AoiInspectorProps) {
  const [minLon, minLat, maxLon, maxLat] = aoi.boundingBox

  return (
    <SidebarSection title="Area of Interest detail">
      <div className="button-row">
        <button type="button" className="button" onClick={onClose}>
          <X size={16} aria-hidden="true" />
          Close
        </button>
      </div>
      <dl className="property-list">
        <Property label="Area (geodesic)" value={formatArea(aoi.areaSquareMeters)} />
        <Property label="Centre" value={formatLonLat(aoi.center)} />
        <Property label="Geometry" value={aoi.geometryType} />
        <Property label="Vertices" value={String(aoi.vertexCount)} />
        <Property label="West / East" value={`${formatDegrees(minLon)} / ${formatDegrees(maxLon)}`} />
        <Property label="South / North" value={`${formatDegrees(minLat)} / ${formatDegrees(maxLat)}`} />
        <Property label="CRS" value={GEOGRAPHIC_PROJECTION} />
      </dl>
    </SidebarSection>
  )
}
