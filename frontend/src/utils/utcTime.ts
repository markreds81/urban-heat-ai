/**
 * Explicit UTC handling for the `at`/`start`/`end` timestamps this sprint
 * sends to and reads from the backend (see backend/README.md, "Timestamps,
 * intervals, bounding boxes, pagination"). A `datetime-local` HTML input
 * carries no time zone at all; every function here treats its value as UTC
 * on purpose, never the browser's local zone (`new Date(string)` without a
 * zone, or `Date#toLocaleString`, would silently use the local zone
 * instead).
 */

const DATETIME_LOCAL_PATTERN = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?$/

function pad(value: number): string {
  return String(value).padStart(2, '0')
}

/**
 * Interprets a `datetime-local` input value as UTC and returns an ISO 8601
 * string with a `Z` offset, ready for the API's `at`/`start`/`end` query
 * parameters. Returns `null` for an empty or malformed value.
 */
export function datetimeLocalToUtcIso(value: string): string | null {
  const match = DATETIME_LOCAL_PATTERN.exec(value)
  if (!match) {
    return null
  }
  const [, year, month, day, hour, minute, second] = match
  if (year === undefined || month === undefined || day === undefined ||
      hour === undefined || minute === undefined) {
    return null
  }
  return `${year}-${month}-${day}T${hour}:${minute}:${second ?? '00'}Z`
}

/**
 * Formats an ISO timestamp (as returned by the API, always UTC — see
 * backend/README.md) as a `datetime-local` input value, reading UTC
 * calendar fields explicitly rather than the local ones.
 */
export function utcIsoToDatetimeLocal(iso: string): string {
  const date = new Date(iso)
  return (
    `${date.getUTCFullYear()}-${pad(date.getUTCMonth() + 1)}-${pad(date.getUTCDate())}` +
    `T${pad(date.getUTCHours())}:${pad(date.getUTCMinutes())}`
  )
}

/** Formats an ISO timestamp for display, explicitly labelled as UTC. */
export function formatUtc(iso: string): string {
  const date = new Date(iso)
  const day =
    `${date.getUTCFullYear()}-${pad(date.getUTCMonth() + 1)}-${pad(date.getUTCDate())}`
  const time =
    `${pad(date.getUTCHours())}:${pad(date.getUTCMinutes())}:${pad(date.getUTCSeconds())}`
  return `${day} ${time} UTC`
}

/** Formats a duration in seconds (e.g. `age_seconds`) for display. */
export function formatDurationSeconds(seconds: number): string {
  if (!Number.isFinite(seconds)) {
    return 'unknown'
  }
  const totalSeconds = Math.round(seconds)
  if (totalSeconds < 60) {
    return `${totalSeconds} s`
  }
  const totalMinutes = Math.round(totalSeconds / 60)
  if (totalMinutes < 60) {
    return `${totalMinutes} min`
  }
  const totalHours = totalMinutes / 60
  return `${formatNumber(totalHours)} h`
}

function formatNumber(value: number): string {
  return new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 }).format(value)
}
