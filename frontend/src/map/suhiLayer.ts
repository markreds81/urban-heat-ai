import ImageLayer from 'ol/layer/Image'
import ImageStatic from 'ol/source/ImageStatic'

import type { MapContext } from './createMap'
import { MAP_PROJECTION } from './config'

/**
 * SUHI spatial-test overlay: one pre-rendered RGBA PNG at a time, already
 * resampled by ml/export_suhi_test_layers.py to EPSG:3857 (nearest
 * neighbour), so OpenLayers only places it on its EPSG:3857 extent - no
 * client-side reprojection. Transparent pixels are outside the spatial test
 * (no data), never zero. Display only: never hit-tested by map/mapSelection.ts.
 */
export function createSuhiLayer(): ImageLayer<ImageStatic> {
  return new ImageLayer({ visible: false, properties: { title: 'SUHI spatial test' } })
}

export type SuhiImageStatus = 'loading' | 'loaded' | 'error'

/**
 * Replaces the overlay's image. `extent` is [minX, minY, maxX, maxY] in
 * EPSG:3857, as echoed by the backend. Returns a function detaching the
 * load listeners. The image is only fetched once the layer is rendered.
 */
export function showSuhiImage(
  context: MapContext,
  url: string,
  extent: [number, number, number, number],
  onStatus: (status: SuhiImageStatus) => void,
): () => void {
  const source = new ImageStatic({
    url,
    imageExtent: extent,
    projection: MAP_PROJECTION,
    // Keep cells crisp when zooming in: no smoothing between pixels of different values.
    interpolate: false,
    crossOrigin: 'anonymous',
  })
  const start = () => onStatus('loading')
  const end = () => onStatus('loaded')
  const error = () => onStatus('error')
  source.on('imageloadstart', start)
  source.on('imageloadend', end)
  source.on('imageloaderror', error)
  context.suhiLayer.setSource(source)
  return () => {
    source.un('imageloadstart', start)
    source.un('imageloadend', end)
    source.un('imageloaderror', error)
  }
}

export function clearSuhiImage(context: MapContext): void {
  context.suhiLayer.setSource(null)
}

/** CSS gradient of a colour scale's equally spaced stops, matching the exporter's linear sRGB ramp. */
export function cssGradient(stops: string[]): string {
  return `linear-gradient(to right, ${stops.join(', ')})`
}
