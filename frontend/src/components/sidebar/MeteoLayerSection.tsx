import { useState } from 'react'

import { ChevronDown, ChevronRight, Download, RefreshCw } from 'lucide-react'

import { contextKey, formatContextLabel } from '../../api/context'
import { hasDisplayedLayer, selectedContextOf, type ScopeMode } from '../../hooks/meteoReducer'
import { useAvailabilityCalendar } from '../../hooks/useAvailabilityCalendar'
import type { MeteoLayerController } from '../../hooks/useMeteoLayer'
import type { AoiSummary } from '../../types/aoi'
import { MAX_AGE_PRESETS, type MaxAgePresetKey } from '../../utils/maxAgePresets'
import { displayUnitSymbolFor, displayValueFor, formatDisplayValue } from '../../utils/unitDisplay'
import { formatUtc } from '../../utils/utcTime'
import { colorForNormalizedValue } from '../../utils/valueScale'
import { DataAvailabilitySection } from './DataAvailabilitySection'
import { LayerSectionHeader } from './LayerSectionHeader'
import { SidebarSection } from './SidebarSection'

interface MeteoPanelProps {
  controller: MeteoLayerController
}

interface MeteoLayerSectionProps extends MeteoPanelProps {
  aoi: AoiSummary | null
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
export function MeteoLayerSection({ controller, aoi }: MeteoLayerSectionProps) {
  const [isExpanded, setIsExpanded] = useState(true)
  const { state } = controller

  const availability = useAvailabilityCalendar({
    variableCode: state.selectedVariableCode,
    context: selectedContextOf(state),
    atInput: state.atInput,
    maxAgeSecondsInput: state.maxAgeSecondsInput,
    scope: controller.effectiveScope,
    onSelectAt: controller.setAt,
  })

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
          <GeoScopeSelect controller={controller} aoi={aoi} />
          <DataAvailabilitySection controller={availability} scope={controller.effectiveScope} />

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

  if (controller.effectiveScope.kind === 'aoi-missing') {
    return <p className="hint">Draw an Area of Interest or select Entire network to see measurement contexts.</p>
  }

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

/**
 * "Entire network" vs. "Area of interest" - the same scope this section's
 * data-availability calendar/summary and the Load/Refresh layer button
 * below apply (see hooks/meteoReducer.ts, `resolveScope`). Deleting or
 * redrawing the AOI while scoped to it is never silent: `effectiveScope`
 * becomes `'aoi-missing'` (blocking loading) or a new bounding box
 * (surfacing as "Changes not applied" once something was already loaded),
 * without this component doing anything special itself.
 */
function GeoScopeSelect({ controller, aoi }: { controller: MeteoLayerController; aoi: AoiSummary | null }) {
  const mode = controller.state.scopeMode
  return (
    <fieldset className="field">
      <legend className="field__label">Geographic scope</legend>
      <label className="radio-option">
        <input
          type="radio"
          name="meteo-geo-scope"
          checked={mode === 'network'}
          onChange={() => controller.selectScopeMode('network' satisfies ScopeMode)}
        />
        Entire network
      </label>
      <label className="radio-option">
        <input
          type="radio"
          name="meteo-geo-scope"
          checked={mode === 'aoi'}
          disabled={!aoi}
          onChange={() => controller.selectScopeMode('aoi' satisfies ScopeMode)}
        />
        Area of interest{!aoi && ' (draw one first)'}
      </label>
      {controller.effectiveScope.kind === 'aoi' && (
        <p className="hint">
          Using the AOI bounding box, not an exact filter on the drawn polygon - stations inside the box but
          outside the polygon may be included.
        </p>
      )}
      {controller.effectiveScope.kind === 'aoi-missing' && (
        <p className="status status--error">
          The Area of interest was removed or is not yet drawn - draw one, or switch to &quot;Entire network&quot;.
        </p>
      )}
    </fieldset>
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
      <div className="property">
        <dt className="property__label">Displayed geographic scope</dt>
        <dd className="property__value">
          {query.scope.kind === 'network' ? 'Entire network' : `AOI bounding box (${query.scope.bbox.map((v) => v.toFixed(3)).join(', ')})`}
        </dd>
      </div>
    </dl>
  )
}
