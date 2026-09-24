import { GEOGRAPHIC_PROJECTION } from '../../map/config'
import type { AoiSummary } from '../../types/aoi'
import { formatArea, formatDegrees, formatLonLat } from '../../utils/format'
import { SidebarSection } from './SidebarSection'

interface AoiInspectorProps {
  aoi: AoiSummary | null
  isAoiSelected: boolean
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

/** Read-only view of the current AOI. */
export function AoiInspector({ aoi, isAoiSelected }: AoiInspectorProps) {
  if (!aoi) {
    return (
      <SidebarSection title="Inspector">
        <p className="status status--empty">AOI not defined</p>
        <p className="hint">Draw a polygon to inspect it.</p>
      </SidebarSection>
    )
  }

  const [minLon, minLat, maxLon, maxLat] = aoi.boundingBox

  return (
    <SidebarSection title="Inspector">
      <p className="status status--defined">
        AOI defined{isAoiSelected ? ' · selected' : ''}
      </p>
      <dl className="property-list">
        <Property label="Geometry" value={aoi.geometryType} />
        <Property label="Vertices" value={String(aoi.vertexCount)} />
        <Property label="Area (geodesic)" value={formatArea(aoi.areaSquareMeters)} />
        <Property label="Centre" value={formatLonLat(aoi.center)} />
        <Property label="West / East" value={`${formatDegrees(minLon)} / ${formatDegrees(maxLon)}`} />
        <Property label="South / North" value={`${formatDegrees(minLat)} / ${formatDegrees(maxLat)}`} />
        <Property label="CRS" value={GEOGRAPHIC_PROJECTION} />
      </dl>
    </SidebarSection>
  )
}
