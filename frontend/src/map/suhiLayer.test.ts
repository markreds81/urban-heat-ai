import { transform } from 'ol/proj'
import VectorSource from 'ol/source/Vector'
import { describe, expect, it } from 'vitest'

import type { SuhiMapGrid } from '../types/suhi'
import { MAP_PROJECTION } from './config'
import {
  buildCellLookup, cellAt, cellCentre, cellCentreLonLat, cellOutlineGeometry, showCellOutline, colorFor, paletteGradientCss, rasterizeValues, registerSuhiProjection, SUHI_GRID_PROJECTION,
} from './suhiLayer'

// 2 rows x 3 cols of 100 m near Arezzo, EPSG:32632; only three cells have data.
const GRID: SuhiMapGrid = {
  srid: 32632, cell_size: 100, bounds: [730000, 4815000, 730300, 4815200], shape: [2, 3], row_origin: 'north',
  iy: [0, 0, 1], ix: [0, 2, 1], cell_row: [48151, 48151, 48150], cell_col: [7300, 7302, 7301],
}

describe('colorFor', () => {
  it('maps the diverging range to blue, white and red, clamping outside values', () => {
    expect(colorFor(-5, [-5, 5], 'diverging')).toEqual([33, 102, 172])
    expect(colorFor(0, [-5, 5], 'diverging')).toEqual([247, 247, 247])
    expect(colorFor(5, [-5, 5], 'diverging')).toEqual([178, 24, 43])
    expect(colorFor(99, [-5, 5], 'diverging')).toEqual([178, 24, 43])
  })

  it('handles a degenerate range and builds a legend gradient', () => {
    expect(colorFor(3, [2, 2], 'sequential')).toHaveLength(3)
    expect(paletteGradientCss('diverging')).toContain('rgb(247,247,247) 50%')
  })
})

describe('rasterizeValues', () => {
  it('places each value at its north-up row/column and leaves missing cells transparent', () => {
    const pixels = rasterizeValues(GRID, [-500, null, 500], 0.01, [-5, 5], 'diverging')
    const at = (iy: number, ix: number) => Array.from(pixels.slice((iy * 3 + ix) * 4, (iy * 3 + ix) * 4 + 4))
    expect(at(0, 0)).toEqual([33, 102, 172, 255])   // row 0 = northern edge
    expect(at(0, 2)[3]).toBe(0)                     // null value: transparent
    expect(at(1, 1)).toEqual([178, 24, 43, 255])
    expect(at(1, 0)[3]).toBe(0)                     // no cell in the export
  })
})

describe('cellAt', () => {
  it('finds the cell under a Web Mercator coordinate through an explicit EPSG:32632 transform', () => {
    registerSuhiProjection()
    const lookup = buildCellLookup(GRID)
    const centre = (x: number, y: number) => transform([x, y], SUHI_GRID_PROJECTION, MAP_PROJECTION)
    expect(cellAt(centre(730050, 4815150), GRID, lookup)).toBe(0)   // north-west cell
    expect(cellAt(centre(730150, 4815050), GRID, lookup)).toBe(2)   // south-middle cell
    expect(cellAt(centre(730050, 4815050), GRID, lookup)).toBeNull() // inside the grid, no data
    expect(cellAt(centre(729950, 4815150), GRID, lookup)).toBeNull() // outside the grid
  })
})

describe('cellCentre', () => {
  it('gives the cell centre in EPSG:32632 and, transformed explicitly, in EPSG:4326', () => {
    registerSuhiProjection()
    expect(cellCentre(GRID, 0)).toEqual([730050, 4815150])
    expect(cellCentre(GRID, 2)).toEqual([730150, 4815050])
    expect(cellCentre(GRID, 9)).toBeNull()
    const [lon, lat] = cellCentreLonLat([730050, 4815150])
    expect(lon).toBeCloseTo(11.8, 1)
    expect(lat).toBeCloseTo(43.45, 1)
  })
})

describe('cellOutlineGeometry', () => {
  it('outlines the 100 m cell in EPSG:32632, transformed explicitly to the view projection', () => {
    registerSuhiProjection()
    const outline = cellOutlineGeometry(GRID, 2)
    expect(outline).not.toBeNull()
    const corners = outline!.getCoordinates()[0]!.map((c) => transform(c, MAP_PROJECTION, SUHI_GRID_PROJECTION))
    const expected = [[730100, 4815100], [730200, 4815100], [730200, 4815000], [730100, 4815000], [730100, 4815100]]
    // The UTM -> Web Mercator -> UTM round trip of proj4 drifts by millimetres.
    corners.forEach(([x, y], i) => {
      expect(x).toBeCloseTo(expected[i]![0]!, 1)
      expect(y).toBeCloseTo(expected[i]![1]!, 1)
    })
    expect(cellOutlineGeometry(GRID, 9)).toBeNull()
  })

  it('replaces or clears the outline feature', () => {
    registerSuhiProjection()
    const source = new VectorSource()
    showCellOutline(source, GRID, 0)
    showCellOutline(source, GRID, 1)
    expect(source.getFeatures()).toHaveLength(1)
    showCellOutline(source, GRID, null)
    expect(source.getFeatures()).toHaveLength(0)
  })
})
