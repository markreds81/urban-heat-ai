import type { EffectiveScope, LayerScope } from '../hooks/meteoReducer'

/** "30", "12.5", "0.25": a radius in kilometres without trailing zeros. */
export function formatRadiusKm(radiusKm: number): string {
  return String(Number(radiusKm.toFixed(3)))
}

/** One-line description of the scope a layer was loaded with. */
export function describeAppliedScope(scope: LayerScope): string {
  switch (scope.kind) {
    case 'network':
      return 'Entire network'
    case 'aoi':
      return `AOI bounding box (${scope.bbox.map((value) => value.toFixed(3)).join(', ')})`
    case 'radius':
      return `Within ${formatRadiusKm(scope.radiusKm)} km of Arezzo`
  }
}

/** Why no request can be sent for the selected scope, or `null` when it is usable. */
export function unusableScopeMessage(scope: EffectiveScope): string | null {
  switch (scope.kind) {
    case 'aoi-missing':
      return (
        'No Area of Interest is currently defined for the "Area of interest" scope - draw one, or choose ' +
        'another scope, to see data availability.'
      )
    case 'radius-invalid':
      return `Invalid "Around Arezzo" radius: ${scope.message}`
    default:
      return null
  }
}
