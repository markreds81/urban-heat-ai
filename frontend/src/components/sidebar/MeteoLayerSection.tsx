import { useState } from 'react'

import { ChevronDown, ChevronRight, Download, RefreshCw } from 'lucide-react'

import { contextKey, formatContextLabel } from '../../api/context'
import { hasDisplayedLayer } from '../../hooks/meteoReducer'
import type { MeteoLayerController } from '../../hooks/useMeteoLayer'
import { MAX_AGE_PRESETS, type MaxAgePresetKey } from '../../utils/maxAgePresets'
import { displayUnitSymbolFor, displayValueFor, formatDisplayValue } from '../../utils/unitDisplay'
import { formatUtc } from '../../utils/utcTime'
import { colorForNormalizedValue } from '../../utils/valueScale'
import { LayerSectionHeader } from './LayerSectionHeader'
import { SidebarSection } from './SidebarSection'

interface MeteoPanelProps {
  controller: MeteoLayerController
}

/**
 * Meteorological observations entry in the Explore tab: visibility,
 * expandable controls (variable/context/instant/tolerance/load action),
 * and - always visible, regardless of expand state or load errors - the
 * status, "changes not applied" indicator, legend and applied-query
 * summary for whatever is actually on the map.
 *
 * These are observed station measurements, not LST, not a UHI indicator,
 * and not AI output; the colour scale below is a plain linear scale over
 * the loaded values, not an interpolation or heatmap.
 */
export function MeteoLayerSection({ controller }: MeteoPanelProps) {
  const [isExpanded, setIsExpanded] = useState(true)
  const { state } = controller

  return (
    <SidebarSection title="Meteorological observations">
      <LayerSectionHeader
        name="Show layer"
        isVisible={state.isLayerVisible}
        onVisibleChange={controller.setLayerVisible}
        isExpanded={isExpanded}
        onToggleExpanded={() => setIsExpanded((expanded) => !expanded)}
      />

      {isExpanded && (
        <div className="layer-section__body">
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
              {state.appliedQuery ? (
                <RefreshCw size={16} aria-hidden="true" />
              ) : (
                <Download size={16} aria-hidden="true" />
              )}
              {state.appliedQuery ? 'Refresh layer' : 'Load layer'}
            </button>
          </div>
        </div>
      )}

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
          <RefreshCw size={14} aria-hidden="true" />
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
            {variable.code} — {variable.name ?? 'unnamed'} (
            {displayUnitSymbolFor(variable.code, variable.unit?.code ?? null)})
          </option>
        ))}
      </select>
    </label>
  )
}

function ContextSelect({ controller }: MeteoPanelProps) {
  const { state } = controller
  const [showDetails, setShowDetails] = useState(false)

  if (state.availabilityStatus === 'loading') {
    return <p className="hint">Loading measurement contexts…</p>
  }
  if (state.availabilityStatus === 'error') {
    return (
      <p className="status status--error">
        {state.availabilityError}{' '}
        <button type="button" className="button" onClick={controller.retryAvailability}>
          <RefreshCw size={14} aria-hidden="true" />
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
        <>
          <button
            type="button"
            className="disclosure"
            aria-expanded={showDetails}
            onClick={() => setShowDetails((value) => !value)}
          >
            {showDetails ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
            {showDetails ? 'Hide context details' : 'Show context details'}
          </button>
          {showDetails && (
            <p className="hint">
              {formatContextLabel(selected.context)}
              <br />
              Available {formatUtc(selected.first_observed_at)} to {formatUtc(selected.last_observed_at)}.
            </p>
          )}
        </>
      )}
    </>
  )
}

function TimeControls({ controller }: MeteoPanelProps) {
  const { state } = controller
  // The explicitly chosen mode, not derived from maxAgeSecondsInput: typing
  // a value that happens to equal a preset must not silently leave Custom,
  // and choosing Custom after a preset must actually reveal the field (see
  // hooks/meteoReducer.ts, `maxAgeInputMode`).
  const presetKey = state.maxAgeInputMode

  return (
    <div className="field-row">
      <label className="field field--inline">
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
      <label className="field field--inline">
        <span className="field__label">Max age tolerance</span>
        <select
          className="field__control"
          value={presetKey}
          onChange={(event) => controller.selectMaxAgePreset(event.target.value as MaxAgePresetKey)}
        >
          {MAX_AGE_PRESETS.map((preset) => (
            <option key={preset.key} value={preset.key}>
              {preset.label}
            </option>
          ))}
        </select>
      </label>
      {presetKey === 'custom' && (
        <label className="field field--inline">
          <span className="field__label">Custom tolerance (seconds)</span>
          <input
            type="number"
            className="field__control"
            min={0}
            step={60}
            value={state.maxAgeSecondsInput}
            onChange={(event) => controller.setMaxAgeSeconds(event.target.value)}
          />
        </label>
      )}
    </div>
  )
}

function LayerStatus({ controller }: MeteoPanelProps) {
  const { state } = controller
  return (
    <>
      {state.layerStatus === 'loading' && <p className="status status--loading">Loading observations…</p>}
      {state.layerStatus === 'error' && (
        <p className="status status--error">
          {state.layerError}
          {state.isStale && ' The map still shows the previous selection.'}
        </p>
      )}
      {state.layerStatus === 'loaded' && (
        <p className="status status--defined">
          {state.loadedFeatures.length === 0
            ? 'No stations matched this request.'
            : `${state.loadedFeatures.length} station${state.loadedFeatures.length === 1 ? '' : 's'} shown.`}
        </p>
      )}
      {controller.hasUnappliedChanges && <p className="status status--pending">Changes not applied</p>}
    </>
  )
}

function Legend({ controller }: MeteoPanelProps) {
  const { valueRange, state } = controller
  const query = state.appliedQuery
  if (!query) {
    return null
  }
  // The colour scale itself is computed on the original values (see
  // useMeteoLayer.ts/valueScale.ts) - Celsius is a linear conversion of
  // Kelvin, so it never changes a value's relative position in the scale.
  // Only the printed min/max below need the same display conversion as
  // every other shown value.
  const unitSymbol = displayUnitSymbolFor(query.variableCode, query.unitCode)
  return (
    <div className="legend">
      <p className="legend__title">
        Displayed: {query.variableName ?? query.variableCode} ({unitSymbol})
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
              {formatDisplayValue(displayValueFor(query.variableCode, valueRange.min, query.unitCode).value)}{' '}
              {unitSymbol}
            </span>
            <span>
              {formatDisplayValue(displayValueFor(query.variableCode, valueRange.max, query.unitCode).value)}{' '}
              {unitSymbol}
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
