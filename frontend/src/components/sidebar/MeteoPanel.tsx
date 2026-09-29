import { contextKey, formatContextLabel } from '../../api/context'
import { hasDisplayedLayer } from '../../hooks/meteoReducer'
import type { MeteoLayerController } from '../../hooks/useMeteoLayer'
import { formatUtc } from '../../utils/utcTime'
import { colorForNormalizedValue } from '../../utils/valueScale'
import { SidebarSection } from './SidebarSection'

interface MeteoPanelProps {
  controller: MeteoLayerController
}

/**
 * Dedicated panel for the meteorological observations layer: variable and
 * measurement-context selection, the UTC reference instant and time
 * tolerance, the explicit load/refresh action, and load status/legend for
 * whatever is currently displayed on the map.
 *
 * These are observed station measurements, not LST, not a UHI indicator,
 * and not AI output; the colour scale below is a plain linear scale over
 * the loaded values, not an interpolation or heatmap.
 */
export function MeteoPanel({ controller }: MeteoPanelProps) {
  const { state } = controller

  return (
    <SidebarSection title="Meteorological observations">
      <label className="layer-list__label">
        <input
          type="checkbox"
          checked={state.isLayerVisible}
          onChange={(event) => controller.setLayerVisible(event.target.checked)}
        />
        <span>Show layer</span>
      </label>

      <VariableSelect controller={controller} />
      <ContextSelect controller={controller} />
      <TimeControls controller={controller} />

      <div className="button-row">
        <button
          type="button"
          className="button button--primary"
          disabled={!controller.canLoadLayer || state.layerStatus === 'loading'}
          onClick={controller.loadLayer}
        >
          {state.appliedQuery ? 'Refresh layer' : 'Load layer'}
        </button>
      </div>

      <LayerStatus controller={controller} />
      {hasDisplayedLayer(state) && <Legend controller={controller} />}
      {hasDisplayedLayer(state) && <AppliedSummary controller={controller} />}
    </SidebarSection>
  )
}

function VariableSelect({ controller }: MeteoPanelProps) {
  const { state } = controller

  if (state.variablesStatus === 'loading' || state.variablesStatus === 'idle') {
    return <p className="hint">Loading variables…</p>
  }
  if (state.variablesStatus === 'error') {
    return (
      <p className="status status--error">
        {state.variablesError}{' '}
        <button type="button" className="button" onClick={controller.retryVariables}>
          Retry
        </button>
      </p>
    )
  }
  return (
    <label className="field">
      <span className="field__label">Variable</span>
      <select
        className="field__control"
        value={state.selectedVariableCode ?? ''}
        onChange={(event) => controller.selectVariable(event.target.value)}
      >
        {state.variables.map((variable) => (
          <option key={variable.code} value={variable.code}>
            {variable.code} — {variable.name ?? 'unnamed'}
            {variable.unit ? ` (${variable.unit.code})` : ' (unit unavailable)'}
          </option>
        ))}
      </select>
    </label>
  )
}

function ContextSelect({ controller }: MeteoPanelProps) {
  const { state } = controller

  if (state.availabilityStatus === 'loading') {
    return <p className="hint">Loading measurement contexts…</p>
  }
  if (state.availabilityStatus === 'error') {
    return (
      <p className="status status--error">
        {state.availabilityError}{' '}
        <button type="button" className="button" onClick={controller.retryAvailability}>
          Retry
        </button>
      </p>
    )
  }
  const contexts = state.availability?.contexts ?? []
  if (state.availabilityStatus === 'loaded' && contexts.length === 0) {
    return <p className="status status--empty">No data available for this variable.</p>
  }
  const selected = contexts.find((entry) => contextKey(entry.context) === state.selectedContextKey)
  return (
    <>
      <label className="field">
        <span className="field__label">Measurement context</span>
        <select
          className="field__control"
          value={state.selectedContextKey ?? ''}
          onChange={(event) => controller.selectContext(event.target.value)}
        >
          {contexts.length > 1 && (
            <option value="" disabled>
              Choose a context explicitly…
            </option>
          )}
          {contexts.map((entry) => {
            const key = contextKey(entry.context)
            return (
              <option key={key} value={key}>
                {formatContextLabel(entry.context)} ({entry.count} obs.)
              </option>
            )
          })}
        </select>
      </label>
      {selected && (
        <p className="hint">
          Available {formatUtc(selected.first_observed_at)} to {formatUtc(selected.last_observed_at)}.
        </p>
      )}
    </>
  )
}

function TimeControls({ controller }: MeteoPanelProps) {
  const { state } = controller
  return (
    <>
      <label className="field">
        <span className="field__label">Reference instant (UTC)</span>
        <input
          type="datetime-local"
          className="field__control"
          value={state.atInput}
          onChange={(event) => controller.setAt(event.target.value)}
        />
      </label>
      <p className="hint">
        Each station shows its own latest observation at or before this instant, within the tolerance
        below — stations may report at different actual times; this is not a simultaneous snapshot.
      </p>
      <label className="field">
        <span className="field__label">Max age tolerance (seconds)</span>
        <input
          type="number"
          className="field__control"
          min={0}
          step={60}
          value={state.maxAgeSecondsInput}
          onChange={(event) => controller.setMaxAgeSeconds(event.target.value)}
        />
      </label>
    </>
  )
}

function LayerStatus({ controller }: MeteoPanelProps) {
  const { state } = controller
  if (state.layerStatus === 'loading') {
    return <p className="status status--loading">Loading observations…</p>
  }
  if (state.layerStatus === 'error') {
    return (
      <p className="status status--error">
        {state.layerError}
        {state.isStale && ' The map still shows the previous selection.'}
      </p>
    )
  }
  if (state.layerStatus === 'loaded') {
    return (
      <p className="status status--defined">
        {state.loadedFeatures.length === 0
          ? 'No stations matched this request.'
          : `${state.loadedFeatures.length} station${state.loadedFeatures.length === 1 ? '' : 's'} shown.`}
      </p>
    )
  }
  return null
}

function Legend({ controller }: MeteoPanelProps) {
  const { valueRange, state } = controller
  const query = state.appliedQuery
  if (!query) {
    return null
  }
  const unit = query.unitCode ?? 'unit unavailable'
  return (
    <div className="legend">
      <p className="legend__title">
        Displayed: {query.variableName ?? query.variableCode} ({unit})
      </p>
      {valueRange ? (
        <>
          <div
            className="legend__gradient"
            style={{
              background: `linear-gradient(to right, ${colorForNormalizedValue(0)}, ${colorForNormalizedValue(1)})`,
            }}
          />
          <div className="legend__scale">
            <span>
              {formatValue(valueRange.min)} {unit}
            </span>
            <span>
              {formatValue(valueRange.max)} {unit}
            </span>
          </div>
          <p className="hint">Colour scale computed from the values currently loaded, not a fixed scale.</p>
        </>
      ) : (
        <p className="hint">No numeric range to scale (no stations loaded).</p>
      )}
    </div>
  )
}

function AppliedSummary({ controller }: MeteoPanelProps) {
  const query = controller.state.appliedQuery
  if (!query) {
    return null
  }
  return (
    <dl className="property-list">
      <div className="property">
        <dt className="property__label">Displayed context</dt>
        <dd className="property__value">{formatContextLabel(query.context)}</dd>
      </div>
      <div className="property">
        <dt className="property__label">Displayed instant</dt>
        <dd className="property__value">{formatUtc(query.at)}</dd>
      </div>
      <div className="property">
        <dt className="property__label">Max age tolerance</dt>
        <dd className="property__value">{query.maxAgeSeconds} s</dd>
      </div>
    </dl>
  )
}

function formatValue(value: number): string {
  return new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 }).format(value)
}
