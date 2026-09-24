import CircleStyle from 'ol/style/Circle'
import Fill from 'ol/style/Fill'
import Stroke from 'ol/style/Stroke'
import Style from 'ol/style/Style'

const ACCENT = '#e2603c'
const ACCENT_DARK = '#b8391a'

/** Style of the AOI polygon when it is not selected. */
export const AOI_STYLE = new Style({
  fill: new Fill({ color: 'rgba(226, 96, 60, 0.18)' }),
  stroke: new Stroke({ color: ACCENT, width: 2 }),
})

/** Style of the AOI polygon while it is selected. */
export const AOI_SELECTED_STYLE = new Style({
  fill: new Fill({ color: 'rgba(226, 96, 60, 0.3)' }),
  stroke: new Stroke({ color: ACCENT_DARK, width: 3 }),
  image: new CircleStyle({
    radius: 5,
    fill: new Fill({ color: '#ffffff' }),
    stroke: new Stroke({ color: ACCENT_DARK, width: 2 }),
  }),
})

/** Style used while the polygon is being digitised. */
export const AOI_DRAW_STYLE = new Style({
  fill: new Fill({ color: 'rgba(226, 96, 60, 0.12)' }),
  stroke: new Stroke({ color: ACCENT, width: 2, lineDash: [6, 4] }),
  image: new CircleStyle({
    radius: 5,
    fill: new Fill({ color: ACCENT }),
    stroke: new Stroke({ color: '#ffffff', width: 1.5 }),
  }),
})
