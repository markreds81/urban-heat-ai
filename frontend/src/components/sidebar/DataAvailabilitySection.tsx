import { ChevronLeft, ChevronRight } from 'lucide-react'

import type { AvailabilityCalendarController } from '../../hooks/useAvailabilityCalendar'
import type { EffectiveScope } from '../../hooks/meteoReducer'
import type { TimeBucketOut } from '../../types/meteo'
import { formatDurationSeconds, formatUtc, formatUtcDateKey, formatUtcMonth, formatUtcTime, utcDateKey, utcDaysInMonth } from '../../utils/utcTime'
import { colorForValue, computeValueRange, colorForNormalizedValue } from '../../utils/valueScale'

interface DataAvailabilitySectionProps {
  controller: AvailabilityCalendarController
  scope: EffectiveScope
}

const AOI_MISSING_MESSAGE =
  'No Area of Interest is currently defined for the "Area of interest" scope - draw one, or switch to ' +
  '"Entire network", to see data availability.'

function bucketLabel(bucket: TimeBucketOut, timeLabel: string): string {
  const stations = `${bucket.station_count} station${bucket.station_count === 1 ? '' : 's'}`
  const observations = `${bucket.observation_count} observation${bucket.observation_count === 1 ? '' : 's'}`
  return `${timeLabel}: ${stations}, ${observations}`
}

/**
 * Explore's "Data availability": a navigable UTC calendar of the displayed
 * month (day cells) plus, once a day is picked, its 24 UTC hours - both
 * coloured by *distinct station count* (never observation count alone),
 * with the same numbers also given as text/aria-label/title so nothing is
 * conveyed by colour alone (keyboard and screen-reader accessible). Below
 * both, the instant summary distinguishes an exact match at the selected
 * reference instant from "anywhere within the tolerance window" - two
 * different, easily conflated questions (see backend/README.md, "Temporal
 * availability").
 */
export function DataAvailabilitySection({ controller, scope }: DataAvailabilitySectionProps) {
  return (
    <div className="availability">
      <h4 className="availability__title">Data availability</h4>
      <MonthCalendar controller={controller} scope={scope} />
      {controller.selectedDay ? (
        <HourGrid controller={controller} scope={scope} />
      ) : (
        <p className="hint">Select a day above to see its hourly breakdown.</p>
      )}
      <InstantSummary controller={controller} scope={scope} />
    </div>
  )
}

function MonthCalendar({ controller, scope }: DataAvailabilitySectionProps) {
  const { visibleMonth, goToPreviousMonth, goToNextMonth, dailyBuckets, dailyStatus, dailyError, selectedDay, selectDay } = controller

  const bucketByDay = new Map(dailyBuckets.map((bucket) => [utcDateKey(bucket.start), bucket]))
  const range = computeValueRange(dailyBuckets.map((bucket) => bucket.station_count))
  const daysInMonth = utcDaysInMonth(visibleMonth)
  // 0 (Sunday) - 6 (Saturday): leading blank cells so day 1 lands under its
  // actual UTC weekday, same convention as a standard calendar.
  const firstWeekday = new Date(Date.UTC(visibleMonth.year, visibleMonth.month - 1, 1)).getUTCDay()
  const dayNumbers = Array.from({ length: daysInMonth }, (_, index) => index + 1)

  return (
    <div className="availability__calendar">
      <div className="availability__calendar-header">
        <button type="button" className="button" onClick={goToPreviousMonth} aria-label="Previous month">
          <ChevronLeft size={16} aria-hidden="true" />
        </button>
        <span className="availability__calendar-month">{formatUtcMonth(visibleMonth)}</span>
        <button type="button" className="button" onClick={goToNextMonth} aria-label="Next month">
          <ChevronRight size={16} aria-hidden="true" />
        </button>
      </div>

      {dailyStatus === 'loading' && <p className="status status--loading">Loading calendar…</p>}
      {dailyStatus === 'error' && <p className="status status--error">{dailyError}</p>}
      {dailyStatus === 'idle' && (
        <p className="hint">
          {scope.kind === 'aoi-missing' ? AOI_MISSING_MESSAGE : 'Select a variable and context to see data availability.'}
        </p>
      )}

      {dailyStatus === 'loaded' && (
        <div className="availability__grid availability__grid--month" role="grid" aria-label="Days with data this month">
          {Array.from({ length: firstWeekday }, (_, index) => (
            <span key={`blank-${index}`} className="availability__cell availability__cell--blank" aria-hidden="true" />
          ))}
          {dayNumbers.map((day) => {
            const dateKey = `${String(visibleMonth.year).padStart(4, '0')}-${String(visibleMonth.month).padStart(2, '0')}-${String(day).padStart(2, '0')}`
            const bucket = bucketByDay.get(dateKey)
            const hasData = (bucket?.station_count ?? 0) > 0
            const color = bucket ? colorForValue(bucket.station_count, range) : undefined
            const label = bucket
              ? bucketLabel(bucket, formatUtcDateKey(dateKey))
              : `${formatUtcDateKey(dateKey)}: no data`
            return (
              <button
                key={dateKey}
                type="button"
                className={`availability__cell availability__cell--day${hasData ? '' : ' availability__cell--empty'}${dateKey === selectedDay ? ' availability__cell--selected' : ''}`}
                style={color ? { backgroundColor: color } : undefined}
                title={label}
                aria-label={label}
                aria-pressed={dateKey === selectedDay}
                onClick={() => selectDay(dateKey)}
              >
                <span aria-hidden="true">{day}</span>
              </button>
            )
          })}
        </div>
      )}

      {dailyStatus === 'loaded' && <ScaleLegend label="Distinct stations reporting per day" />}
    </div>
  )
}

function HourGrid({ controller, scope }: DataAvailabilitySectionProps) {
  const { hourlyBuckets, hourlyStatus, hourlyError, selectHour, selectedDay } = controller

  const range = computeValueRange(hourlyBuckets.map((bucket) => bucket.station_count))

  return (
    <div className="availability__hours">
      <p className="field__label">{selectedDay ? formatUtcDateKey(selectedDay) : ''} - hourly (UTC)</p>
      {hourlyStatus === 'loading' && <p className="status status--loading">Loading hourly breakdown…</p>}
      {hourlyStatus === 'error' && <p className="status status--error">{hourlyError}</p>}
      {hourlyStatus === 'idle' && (
        <p className="hint">
          {scope.kind === 'aoi-missing' ? AOI_MISSING_MESSAGE : 'Select a variable and context to see data availability.'}
        </p>
      )}
      {hourlyStatus === 'loaded' && (
        <>
          <div className="availability__grid availability__grid--hours" role="grid" aria-label="Hours with data this day">
            {hourlyBuckets.map((bucket) => {
              const hasData = bucket.station_count > 0
              const color = colorForValue(bucket.station_count, range)
              const timeLabel = `${formatUtcTime(bucket.start).replace(' UTC', '')}–${formatUtcTime(bucket.end).replace(' UTC', '')} UTC`
              const label = bucketLabel(bucket, timeLabel)
              return (
                <button
                  key={bucket.start}
                  type="button"
                  className={`availability__cell availability__cell--hour${hasData ? '' : ' availability__cell--empty'}`}
                  style={{ backgroundColor: color }}
                  title={label}
                  aria-label={label}
                  onClick={() => selectHour(bucket)}
                >
                  <span aria-hidden="true">{formatUtcTime(bucket.start).replace(' UTC', '')}</span>
                </button>
              )
            })}
          </div>
          <ScaleLegend label="Distinct stations reporting per hour" />
        </>
      )}
    </div>
  )
}

function ScaleLegend({ label }: { label: string }) {
  return (
    <div className="availability__legend">
      <div
        className="availability__legend-gradient"
        style={{ background: `linear-gradient(to right, ${colorForNormalizedValue(0)}, ${colorForNormalizedValue(1)})` }}
      />
      <span className="hint">{label}: fewest → most (a grey/blank cell is data-free)</span>
    </div>
  )
}

function InstantSummary({ controller, scope }: DataAvailabilitySectionProps) {
  const { instant, instantStatus, instantError } = controller

  if (instantStatus === 'idle') {
    return (
      <p className="hint">
        {scope.kind === 'aoi-missing'
          ? AOI_MISSING_MESSAGE
          : 'Select a variable and context, and set a reference instant and tolerance, to compare exact vs. within-tolerance stations.'}
      </p>
    )
  }
  if (instantStatus === 'loading') {
    return <p className="status status--loading">Loading station counts…</p>
  }
  if (instantStatus === 'error') {
    return <p className="status status--error">{instantError}</p>
  }
  if (!instant) {
    return null
  }

  return (
    <dl className="property-list">
      <div className="property">
        <dt className="property__label">Exactly at {formatUtcTime(instant.at)}</dt>
        <dd className="property__value">{instant.exact_station_count} stations</dd>
      </div>
      <div className="property">
        <dt className="property__label">
          Within the previous {formatDurationSeconds(instant.max_age_seconds)}, including exact matches
        </dt>
        <dd className="property__value">{instant.window_station_count} stations</dd>
      </div>
      <p className="hint">
        An hour can show data above without any station reporting at exactly {formatUtc(instant.at)} - the two
        counts above answer different questions and are never merged into one.
      </p>
    </dl>
  )
}
