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

/** Formats just the time-of-day portion of an ISO timestamp, explicitly
 * labelled as UTC, e.g. "14:00 UTC" - for the hour grid and the instant
 * summary, where the date is already shown elsewhere. */
export function formatUtcTime(iso: string): string {
  const date = new Date(iso)
  return `${pad(date.getUTCHours())}:${pad(date.getUTCMinutes())} UTC`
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

/** A UTC calendar month, e.g. `{ year: 2026, month: 8 }` for August 2026 (1-12, not 0-11 - avoids the classic off-by-one with `Date#getUTCMonth`). */
export interface UtcMonth {
  year: number
  month: number
}

/** The UTC calendar month containing "now" (or `at`, for deterministic tests). */
export function utcMonthOf(at: Date = new Date()): UtcMonth {
  return { year: at.getUTCFullYear(), month: at.getUTCMonth() + 1 }
}

/** `month` shifted by `delta` whole months (negative to go back), wrapping the year. */
export function shiftUtcMonth({ year, month }: UtcMonth, delta: number): UtcMonth {
  const zeroBased = month - 1 + delta
  return { year: year + Math.floor(zeroBased / 12), month: (((zeroBased % 12) + 12) % 12) + 1 }
}

/** UTC midnight of the first day of `month`, as an ISO 8601 string (`Z`). */
export function utcMonthStartIso({ year, month }: UtcMonth): string {
  return `${String(year).padStart(4, '0')}-${pad(month)}-01T00:00:00Z`
}

/** UTC midnight of the first day of the month *after* `month` - the
 * half-open range end matching `utcMonthStartIso` (see backend/README.md,
 * "Temporal availability"). */
export function utcMonthEndIso(month: UtcMonth): string {
  return utcMonthStartIso(shiftUtcMonth(month, 1))
}

/** Number of calendar days in `month`, UTC. */
export function utcDaysInMonth({ year, month }: UtcMonth): number {
  return new Date(Date.UTC(year, month, 0)).getUTCDate()
}

/** `YYYY-MM-DD` UTC calendar date, e.g. as a stable per-day key/label. */
export function utcDateKey(iso: string): string {
  return iso.slice(0, 10)
}

/** UTC midnight of `dateKey` (`YYYY-MM-DD`), as an ISO 8601 string (`Z`). */
export function utcDayStartIso(dateKey: string): string {
  return `${dateKey}T00:00:00Z`
}

/** UTC midnight of the day *after* `dateKey` - the half-open range end
 * matching `utcDayStartIso`. */
export function utcDayEndIso(dateKey: string): string {
  const date = new Date(`${dateKey}T00:00:00Z`)
  date.setUTCDate(date.getUTCDate() + 1)
  return date.toISOString().replace(/\.\d+Z$/, 'Z')
}

/** Formats an UTC month for display, e.g. "August 2026". */
export function formatUtcMonth({ year, month }: UtcMonth): string {
  return new Intl.DateTimeFormat(undefined, { month: 'long', year: 'numeric', timeZone: 'UTC' })
    .format(new Date(Date.UTC(year, month - 1, 1)))
}

/** Formats a `YYYY-MM-DD` UTC date key for display, e.g. "Mon, Aug 3". */
export function formatUtcDateKey(dateKey: string): string {
  return new Intl.DateTimeFormat(undefined, { weekday: 'short', month: 'short', day: 'numeric', timeZone: 'UTC' })
    .format(new Date(utcDayStartIso(dateKey)))
}
