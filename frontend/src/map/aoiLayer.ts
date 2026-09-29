import type VectorSource from 'ol/source/Vector'

import { AOI_SELECTED_STYLE, AOI_STYLE } from './styles'

/**
 * Applies the selected/unselected AOI style to the single AOI feature, if
 * any. AOI selection is driven by the shared map-selection state
 * (hooks/useMapSelection.ts), not by an OpenLayers `Select` interaction, so
 * this is applied manually - the same approach map/meteoLayer.ts already
 * uses for station highlighting.
 */
export function setAoiSelectionStyle(source: VectorSource, isSelected: boolean): void {
  const feature = source.getFeatures()[0]
  feature?.setStyle(isSelected ? AOI_SELECTED_STYLE : AOI_STYLE)
}
