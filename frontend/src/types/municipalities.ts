export interface Municipality {
  codcom: string
  display_name: string
  cadastral_code: string | null
  province_code: string | null
  province: string | null
  health_district: string | null
  health_authority: string | null
  source_part_count: number
}
export interface MunicipalityCollection {
  type: 'FeatureCollection'
  features: { type: 'Feature'; id: string; properties: Municipality;
    geometry: { type: 'MultiPolygon'; coordinates: number[][][][] } }[]
}
