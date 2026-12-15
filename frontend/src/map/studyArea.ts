import GeoJSON from 'ol/format/GeoJSON'
import { Stroke, Style } from 'ol/style'

import type { StudyAreaCollection } from '../types/studyArea'
import type { MapContext } from './createMap'

/** Outline only: the study area is a visual reference and is not selectable. */
export const STUDY_AREA_STYLE = new Style({
  stroke: new Stroke({ color: '#6d5885', width: 2, lineDash: [6, 4] }),
})

/** The response is EPSG:4326; features are reprojected explicitly to the view's EPSG:3857. */
export function replaceStudyArea(context: MapContext, data: StudyAreaCollection) {
  const features = new GeoJSON().readFeatures(data, {
    dataProjection: 'EPSG:4326',
    featureProjection: 'EPSG:3857',
  })
  context.studyAreaSource.clear()
  context.studyAreaSource.addFeatures(features)
}
