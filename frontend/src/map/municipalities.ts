import GeoJSON from 'ol/format/GeoJSON'
import { Fill, Stroke, Style } from 'ol/style'
import type { MapContext } from './createMap'
import type { MunicipalityCollection } from '../types/municipalities'

export const MUNICIPALITY_STYLE = new Style({
  stroke: new Stroke({ color: '#6d5885', width: 1.3 }),
  fill: new Fill({ color: 'rgba(109,88,133,0.025)' }),
})
export const MUNICIPALITY_SELECTED_STYLE = new Style({
  stroke: new Stroke({ color: '#b45309', width: 3 }),
  fill: new Fill({ color: 'rgba(245,158,11,0.16)' }),
})
export function replaceMunicipalities(context: MapContext, data: MunicipalityCollection) {
  const features = new GeoJSON().readFeatures(data, {
    dataProjection: 'EPSG:4326', featureProjection: 'EPSG:3857',
  })
  context.municipalitySource.clear()
  context.municipalitySource.addFeatures(features)
}
