import { RefreshCw } from 'lucide-react'

import { useStationObservations } from '../../hooks/useStationObservations'
import type { LayerFeatureProperties } from '../../types/meteo'
import { NOT_AVAILABLE, formatMeasurement } from '../../utils/unitDisplay'
import { formatUtc } from '../../utils/utcTime'
import { StationObservationChart } from './StationObservationChart'

interface StationObservationSectionProps {
  station: LayerFeatureProperties
}

/**
 * Details' "Observation history": an explicit From/To UTC range and Load
 * action over `/stations/{pkid}/observations`, for the *inspected*
 * station's own variable (never Explore's in-preparation filters - see
 * hooks/useStationObservations.ts). Only observations where that variable
 * has a value are returned. Rendered with a `key` on station/variable by
 * the caller, so switching to a different station or variable starts from
 * a clean slate
 * rather than trying to reset this component's state by hand.
 */
export function StationObservationSection({ station }: StationObservationSectionProps) {
  const controller = useStationObservations(
    station.station_pkid, station.variable_code, station.observed_at,
  )

  return (
    <div className="observation-history">
      <h4 className="observation-history__title">Observation history</h4>
      <div className="field-row">
        <label className="field field--inline">
          <span className="field__label">From (UTC)</span>
          <input
            type="datetime-local"
            className="field__control"
            value={controller.fromInput}
            onChange={(event) => controller.setFrom(event.target.value)}
          />
        </label>
        <label className="field field--inline">
          <span className="field__label">To (UTC, exclusive)</span>
          <input
            type="datetime-local"
            className="field__control"
            value={controller.toInput}
            onChange={(event) => controller.setTo(event.target.value)}
          />
        </label>
      </div>
      <p className="hint">
        The range is half-open [From, To): an observation exactly at "To" is not included. The default "To" is
        set to the next whole minute after the inspected observation, so that observation is included.
      </p>
      <div className="button-row">
        <button
          type="button"
          className="button button--primary"
          disabled={!controller.canLoad || controller.status === 'loading'}
          onClick={controller.load}
        >
          <RefreshCw size={16} aria-hidden="true" />
          Load series
        </button>
      </div>

      {controller.status === 'loading' && <p className="status status--loading">Loading observations…</p>}
      {(controller.status === 'error' || controller.status === 'too-many') && (
        <p className="status status--error">{controller.error}</p>
      )}
      {controller.status === 'loaded' && controller.loadedRange && (
        <>
          <p className="hint">
            {controller.observations.length === 0
              ? `No observations from ${formatUtc(controller.loadedRange.start)} to ${formatUtc(controller.loadedRange.end)}.`
              : `${controller.observations.length} observation${controller.observations.length === 1 ? '' : 's'} from ` +
                `${formatUtc(controller.loadedRange.start)} to ${formatUtc(controller.loadedRange.end)}.`}
          </p>
          {controller.observations.length > 0 && (
            <>
              <StationObservationChart
                observations={controller.observations}
                unit={station.unit}
                loadedRange={controller.loadedRange}
              />
              <details className="observation-history__table">
                <summary>Show as a table</summary>
                <table>
                  <thead>
                    <tr>
                      <th scope="col">Observed at (UTC)</th>
                      <th scope="col">Value</th>
                      <th scope="col">Registered by the source at (UTC)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {controller.observations.map((observation) => (
                      <tr key={observation.pkid}>
                        <td>{formatUtc(observation.observed_at)}</td>
                        <td>{formatMeasurement(observation.value, station.unit)}</td>
                        <td>{observation.registered_at === null ? NOT_AVAILABLE : formatUtc(observation.registered_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </details>
            </>
          )}
        </>
      )}
    </div>
  )
}
