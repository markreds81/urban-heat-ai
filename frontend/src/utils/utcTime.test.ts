import { describe, expect, it } from 'vitest'

import { datetimeLocalToUtcIso, formatDurationSeconds, formatUtc, utcIsoToDatetimeLocal } from './utcTime'

describe('datetimeLocalToUtcIso', () => {
  it('treats a datetime-local value as UTC explicitly, never the local zone', () => {
    expect(datetimeLocalToUtcIso('2026-08-07T23:55')).toBe('2026-08-07T23:55:00Z')
  })

  it('keeps seconds when present', () => {
    expect(datetimeLocalToUtcIso('2026-08-07T23:55:30')).toBe('2026-08-07T23:55:30Z')
  })

  it('returns null for an empty or malformed value', () => {
    expect(datetimeLocalToUtcIso('')).toBeNull()
    expect(datetimeLocalToUtcIso('not-a-date')).toBeNull()
    expect(datetimeLocalToUtcIso('2026-08-07')).toBeNull()
  })
})

describe('utcIsoToDatetimeLocal', () => {
  it('reads UTC calendar fields, not the local ones', () => {
    expect(utcIsoToDatetimeLocal('2026-08-07T23:55:00Z')).toBe('2026-08-07T23:55')
  })

  it('round-trips with datetimeLocalToUtcIso', () => {
    const original = '2026-01-01T00:05'
    expect(utcIsoToDatetimeLocal(datetimeLocalToUtcIso(original)!)).toBe(original)
  })
})

describe('formatUtc', () => {
  it('formats with an explicit UTC label', () => {
    expect(formatUtc('2026-08-07T23:55:00Z')).toBe('2026-08-07 23:55:00 UTC')
  })
})

describe('formatDurationSeconds', () => {
  it('formats sub-minute durations in seconds', () => {
    expect(formatDurationSeconds(30)).toBe('30 s')
  })

  it('formats sub-hour durations in minutes', () => {
    expect(formatDurationSeconds(150)).toBe('3 min')
  })

  it('formats longer durations in hours', () => {
    expect(formatDurationSeconds(7200)).toBe('2 h')
  })

  it('handles an unexpected non-finite age gracefully', () => {
    expect(formatDurationSeconds(Number.NaN)).toBe('unknown')
  })
})
