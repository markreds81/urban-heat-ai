import { describe, expect, it } from 'vitest'

import {
  datetimeLocalToUtcIso, formatDurationSeconds, formatUtc, formatUtcDateKey, formatUtcMonth, formatUtcTime,
  shiftUtcMonth, utcDateKey, utcDayEndIso, utcDayStartIso, utcDaysInMonth, utcIsoToDatetimeLocal,
  utcMonthEndIso, utcMonthOf, utcMonthStartIso,
} from './utcTime'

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

describe('formatUtcTime', () => {
  it('formats only the time-of-day, labelled as UTC', () => {
    expect(formatUtcTime('2026-08-07T14:00:00Z')).toBe('14:00 UTC')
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

describe('utcMonthOf', () => {
  it('reads UTC calendar fields, not the local ones, and is 1-12 not 0-11', () => {
    expect(utcMonthOf(new Date('2026-01-01T23:30:00Z'))).toEqual({ year: 2026, month: 1 })
    expect(utcMonthOf(new Date('2026-08-15T00:00:00Z'))).toEqual({ year: 2026, month: 8 })
  })
})

describe('shiftUtcMonth', () => {
  it('moves forward within a year', () => {
    expect(shiftUtcMonth({ year: 2026, month: 8 }, 1)).toEqual({ year: 2026, month: 9 })
  })

  it('wraps forward across a year boundary', () => {
    expect(shiftUtcMonth({ year: 2026, month: 12 }, 1)).toEqual({ year: 2027, month: 1 })
  })

  it('wraps backward across a year boundary', () => {
    expect(shiftUtcMonth({ year: 2026, month: 1 }, -1)).toEqual({ year: 2025, month: 12 })
  })
})

describe('utcMonthStartIso / utcMonthEndIso', () => {
  it('is the half-open [start, end) range for the month, one month apart', () => {
    expect(utcMonthStartIso({ year: 2026, month: 8 })).toBe('2026-08-01T00:00:00Z')
    expect(utcMonthEndIso({ year: 2026, month: 8 })).toBe('2026-09-01T00:00:00Z')
  })

  it('rolls over into the next year at December', () => {
    expect(utcMonthEndIso({ year: 2026, month: 12 })).toBe('2027-01-01T00:00:00Z')
  })
})

describe('utcDaysInMonth', () => {
  it('counts a 31-day month', () => {
    expect(utcDaysInMonth({ year: 2026, month: 8 })).toBe(31)
  })

  it('counts February in a leap year', () => {
    expect(utcDaysInMonth({ year: 2028, month: 2 })).toBe(29)
  })

  it('counts February in a non-leap year', () => {
    expect(utcDaysInMonth({ year: 2026, month: 2 })).toBe(28)
  })
})

describe('utcDateKey', () => {
  it('extracts the UTC calendar date from an ISO timestamp', () => {
    expect(utcDateKey('2026-08-07T23:55:00Z')).toBe('2026-08-07')
  })
})

describe('utcDayStartIso / utcDayEndIso', () => {
  it('is the half-open [start, end) range for the day, one day apart', () => {
    expect(utcDayStartIso('2026-08-07')).toBe('2026-08-07T00:00:00Z')
    expect(utcDayEndIso('2026-08-07')).toBe('2026-08-08T00:00:00Z')
  })

  it('rolls over into the next month', () => {
    expect(utcDayEndIso('2026-08-31')).toBe('2026-09-01T00:00:00Z')
  })
})

describe('formatUtcMonth / formatUtcDateKey', () => {
  it('formats a month name and year', () => {
    expect(formatUtcMonth({ year: 2026, month: 8 })).toContain('2026')
    expect(formatUtcMonth({ year: 2026, month: 8 })).toContain('August')
  })

  it('formats a date key without shifting to the local zone', () => {
    const formatted = formatUtcDateKey('2026-08-07')
    expect(formatted).toContain('7')
  })
})
