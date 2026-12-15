/**
 * Contract of GET /api/v1/study-area (backend/app/schemas/study_area.py):
 * the municipal boundary of Arezzo from the QGIS project, in EPSG:4326
 * (RFC 7946), simplified for display. A visual reference, not an analysis input.
 */
export interface StudyAreaProperties {
  display_name: string
  municipality_code: string | null
}

export interface StudyAreaCollection {
  type: 'FeatureCollection'
  features: {
    type: 'Feature'
    id: string
    properties: StudyAreaProperties
    geometry: { type: 'MultiPolygon'; coordinates: number[][][][] }
  }[]
  metadata: {
    source_layer: string
    source_sha256: string
    source_crs: string
    output_crs: string
    simplification_metres: number
  }
}
