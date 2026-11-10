const SQUARE_METERS_PER_SQUARE_KM = 1_000_000

function formatNumber(value: number, fractionDigits: number): string {
  return new Intl.NumberFormat(undefined, {
    minimumFractionDigits: fractionDigits,
    maximumFractionDigits: fractionDigits,
  }).format(value)
}

/** Formats a geodesic area in m² or km², whichever reads better. */
export function formatArea(areaSquareMeters: number): string {
  if (areaSquareMeters >= SQUARE_METERS_PER_SQUARE_KM) {
    return `${formatNumber(areaSquareMeters / SQUARE_METERS_PER_SQUARE_KM, 2)} km²`
  }
  return `${formatNumber(areaSquareMeters, 0)} m²`
}

/** Formats a decimal degree value (EPSG:4326). */
export function formatDegrees(value: number): string {
  return `${value.toFixed(5)}°`
}

/** Formats a [lon, lat] pair in EPSG:4326. */
export function formatLonLat([lon, lat]: [number, number]): string {
  return `${formatDegrees(lon)}, ${formatDegrees(lat)}`
}

/** Degrees Celsius with two decimals; `signed` prefixes positive values with +. */
export function formatCelsius(value: number | null | undefined, signed = false): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—'
  return `${signed && value > 0 ? '+' : ''}${value.toFixed(2)} °C`
}
