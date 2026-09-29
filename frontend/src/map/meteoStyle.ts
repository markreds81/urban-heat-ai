import CircleStyle from 'ol/style/Circle'
import Fill from 'ol/style/Fill'
import Stroke from 'ol/style/Stroke'
import Style from 'ol/style/Style'

/**
 * Point styles for the observations layer. Colour comes from
 * `utils/valueScale.ts` (a plain linear scale over the loaded values, not a
 * heatmap or interpolation); this module only turns a colour into an
 * OpenLayers style, with a distinct look for the selected station.
 */
export function meteoPointStyle(color: string, selected: boolean): Style {
  return new Style({
    image: new CircleStyle({
      radius: selected ? 8 : 5.5,
      fill: new Fill({ color }),
      stroke: new Stroke({ color: selected ? '#1d2733' : '#ffffff', width: selected ? 2.5 : 1.5 }),
    }),
  })
}
