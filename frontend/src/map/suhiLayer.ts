/**
 * SUHI map raster layer.
 *
 * CRS: the maps are a 100 m grid in EPSG:32632 (UTM zone 32N), about 2° rotated
 * with respect to Web Mercator north at Arezzo. The grid is drawn as an image in
 * its own projection and OpenLayers reprojects it explicitly to the view
 * (EPSG:3857); the projection is registered through proj4, never assumed.
 */
import ImageLayer from 'ol/layer/Image'
import { get as getProjection, transform } from 'ol/proj'
import { register } from 'ol/proj/proj4'
import ImageStatic from 'ol/source/ImageStatic'
import proj4 from 'proj4'

import type { SuhiMapGrid, SuhiPalette } from '../types/suhi'
import { MAP_PROJECTION } from './config'

export const SUHI_GRID_PROJECTION = 'EPSG:32632'

/** Registers EPSG:32632 with OpenLayers (idempotent). */
export function registerSuhiProjection(): void {
  if (getProjection(SUHI_GRID_PROJECTION)) return
  proj4.defs(SUHI_GRID_PROJECTION, '+proj=utm +zone=32 +datum=WGS84 +units=m +no_defs +type=crs')
  register(proj4)
}

type Rgb = [number, number, number]

// Blue (cooler) - white (zero) - red (warmer), colour-blind safe (RdBu).
const DIVERGING: Rgb[] = [[33, 102, 172], [103, 169, 207], [247, 247, 247], [239, 138, 98], [178, 24, 43]]
// Dark to bright for absolute temperatures (inferno-like).
const SEQUENTIAL: Rgb[] = [[20, 11, 52], [101, 21, 110], [188, 55, 84], [237, 105, 37], [251, 180, 26], [252, 255, 164]]

function stops(palette: SuhiPalette): Rgb[] {
  return palette === 'diverging' ? DIVERGING : SEQUENTIAL
}

/** Colour of `value` within `range`; values outside the range are clamped. */
export function colorFor(value: number, range: [number, number], palette: SuhiPalette): Rgb {
  const [min, max] = range
  const t = max === min ? 0.5 : Math.min(1, Math.max(0, (value - min) / (max - min)))
  const s = stops(palette)
  const position = t * (s.length - 1)
  const i = Math.min(s.length - 2, Math.floor(position))
  const f = position - i
  const lo = s[i] as Rgb
  const hi = s[i + 1] as Rgb
  return [
    Math.round(lo[0] + (hi[0] - lo[0]) * f),
    Math.round(lo[1] + (hi[1] - lo[1]) * f),
    Math.round(lo[2] + (hi[2] - lo[2]) * f),
  ]
}

/** CSS gradient matching `colorFor`, for the legend. */
export function paletteGradientCss(palette: SuhiPalette): string {
  const s = stops(palette)
  return `linear-gradient(to right, ${s.map((c, i) => `rgb(${c.join(',')}) ${(100 * i) / (s.length - 1)}%`).join(', ')})`
}

/**
 * RGBA pixels (rows x cols, row 0 = north) for one layer. Cells without a
 * value stay fully transparent; `values[i]` belongs to cell (iy[i], ix[i]).
 */
export function rasterizeValues(
  grid: SuhiMapGrid, values: (number | null)[], scale: number, range: [number, number], palette: SuhiPalette,
): Uint8ClampedArray {
  const [rows, cols] = grid.shape
  const pixels = new Uint8ClampedArray(rows * cols * 4)
  values.forEach((raw, i) => {
    const iy = grid.iy[i]
    const ix = grid.ix[i]
    if (raw === null || iy === undefined || ix === undefined) return
    const [r, g, b] = colorFor(raw * scale, range, palette)
    const offset = (iy * cols + ix) * 4
    pixels[offset] = r
    pixels[offset + 1] = g
    pixels[offset + 2] = b
    pixels[offset + 3] = 255
  })
  return pixels
}

/** PNG data URL of the pixels (one image pixel per 100 m cell). */
export function pixelsToDataUrl(pixels: Uint8ClampedArray, grid: SuhiMapGrid): string | null {
  const [rows, cols] = grid.shape
  const canvas = document.createElement('canvas')
  canvas.width = cols
  canvas.height = rows
  const context = canvas.getContext('2d')
  if (!context) return null
  context.putImageData(new ImageData(new Uint8ClampedArray(pixels), cols, rows), 0, 0)
  return canvas.toDataURL('image/png')
}

export function createSuhiLayer(): ImageLayer<ImageStatic> {
  registerSuhiProjection()
  return new ImageLayer<ImageStatic>({ visible: false, opacity: 0.8, properties: { title: 'SUHI maps' } })
}

/** Shows an image covering the grid extent, declared in EPSG:32632. */
export function showSuhiImage(layer: ImageLayer<ImageStatic>, url: string, grid: SuhiMapGrid): void {
  layer.setSource(new ImageStatic({
    url, imageExtent: grid.bounds, projection: SUHI_GRID_PROJECTION, interpolate: false,
  }))
}

/** Lookup from (row, col) of the grid to the position in the value arrays. */
export function buildCellLookup(grid: SuhiMapGrid): Int32Array {
  const [rows, cols] = grid.shape
  const lookup = new Int32Array(rows * cols).fill(-1)
  grid.iy.forEach((iy, i) => {
    const ix = grid.ix[i]
    if (ix !== undefined) lookup[iy * cols + ix] = i
  })
  return lookup
}

/** Position of the cell under a view coordinate (EPSG:3857), or null. */
export function cellAt(coordinate: number[], grid: SuhiMapGrid, lookup: Int32Array): number | null {
  const [x, y] = transform(coordinate, MAP_PROJECTION, SUHI_GRID_PROJECTION)
  if (x === undefined || y === undefined) return null
  const [xmin, , , ymax] = grid.bounds
  const [rows, cols] = grid.shape
  const ix = Math.floor((x - xmin) / grid.cell_size)
  const iy = Math.floor((ymax - y) / grid.cell_size)
  if (ix < 0 || iy < 0 || ix >= cols || iy >= rows) return null
  const position = lookup[iy * cols + ix] ?? -1
  return position >= 0 ? position : null
}
