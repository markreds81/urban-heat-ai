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

/** Discreet outline of the applied "Around Arezzo" radius: no fill, so it
 * never hides the stations or competes with the AOI. */
export const RADIUS_OUTLINE_STYLE = new Style({
  stroke: new Stroke({ color: 'rgba(55, 65, 81, 0.85)', width: 1.5, lineDash: [8, 6] }),
})

/**
 * Outline of the inspected thermal map cell: a dark line over a white halo,
 * readable on both the blue and the red ends of the map palettes.
 */
export const SUHI_CELL_OUTLINE_STYLE = [
  new Style({ stroke: new Stroke({ color: '#ffffff', width: 5 }) }),
  new Style({ stroke: new Stroke({ color: '#111827', width: 2 }) }),
]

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
