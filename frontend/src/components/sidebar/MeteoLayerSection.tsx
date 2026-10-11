import { useState } from 'react'

import { Download, RefreshCw } from 'lucide-react'

import { hasDisplayedLayer, type ScopeMode } from '../../hooks/meteoReducer'
import { MAX_RADIUS_KM } from '../../api/meteoClient'
import { AREZZO_CENTER_LON_LAT } from '../../map/config'
import { useAvailabilityCalendar } from '../../hooks/useAvailabilityCalendar'
import type { MeteoLayerController } from '../../hooks/useMeteoLayer'
import type { AoiSummary } from '../../types/aoi'
import { describeContext, summarizeContexts } from '../../utils/contextDisplay'
import { MAX_AGE_PRESETS, type MaxAgePresetKey } from '../../utils/maxAgePresets'
import { describeAppliedScope } from '../../utils/scopeDisplay'
import { formatMeasurement } from '../../utils/unitDisplay'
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
 * expandable controls (variable/instant/tolerance/scope/load action),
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
          <VariableExtent controller={controller} />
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
            {variable.display_name} ({variable.unit})
          </option>
        ))}
      </select>
    </label>
  )
}

/**
 * Overall extent of the selected variable in the current scope (only
 * observations where that variable has a value). Purely informative: it
 * suggests the initial reference instant (see meteoReducer.ts) and says
 * explicitly when there is no data at all.
 */
function VariableExtent({ controller }: MeteoPanelProps) {
  const { state } = controller

  if (controller.effectiveScope.kind === 'aoi-missing') {
    return <p className="hint">Draw an Area of Interest or choose another scope to see data availability.</p>
  }
  if (controller.effectiveScope.kind === 'radius-invalid') {
    return <p className="hint">Enter a valid radius to see data availability.</p>
  }
  if (state.availabilityStatus === 'loading') {
    return <p className="hint">Loading data extent…</p>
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
  const availability = state.availability
  if (state.availabilityStatus !== 'loaded' || !availability) {
    return null
  }
  if (availability.count === 0 || availability.first_observed_at === null || availability.last_observed_at === null) {
    return <p className="status status--empty">No data available for this variable.</p>
  }
  return (
    <p className="hint">
      {availability.count} observation{availability.count === 1 ? '' : 's'}, from{' '}
      {formatUtc(availability.first_observed_at)} to {formatUtc(availability.last_observed_at)}.
    </p>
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
 * "Entire network", "Area of interest" or "Around Arezzo" - the same scope
 * this section's data-availability calendar/summary and the Load/Refresh
 * layer button below apply (see hooks/meteoReducer.ts, `resolveScope`).
 * Deleting or redrawing the AOI while scoped to it, or changing the radius,
 * is never silent: `effectiveScope` becomes unusable (blocking loading) or a
 * new scope (surfacing as "Changes not applied" once something was already
 * loaded), without this component doing anything special itself. Switching
 * mode keeps both the drawn AOI and the typed radius.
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
      <label className="radio-option">
        <input
          type="radio"
          name="meteo-geo-scope"
          checked={mode === 'radius'}
          onChange={() => controller.selectScopeMode('radius' satisfies ScopeMode)}
        />
        Around Arezzo
      </label>
      {mode === 'radius' && <RadiusField controller={controller} />}
      {controller.effectiveScope.kind === 'aoi' && (
        <p className="hint">
          Using the AOI bounding box, not an exact filter on the drawn polygon - stations inside the box but
          outside the polygon may be included.
        </p>
      )}
      {controller.effectiveScope.kind === 'aoi-missing' && (
        <p className="status status--error">
          The Area of interest was removed or is not yet drawn - draw one, or choose another scope.
        </p>
      )}
    </fieldset>
  )
}

/** "Around Arezzo" radius, validated as typed (hooks/meteoReducer.ts,
 * `parseRadiusKm`); an invalid value blocks every request that would use it. */
function RadiusField({ controller }: MeteoPanelProps) {
  const scope = controller.effectiveScope
  const errorMessage = scope.kind === 'radius-invalid' ? scope.message : null
  const [lon, lat] = AREZZO_CENTER_LON_LAT
  return (
    <>
      <label className="field field--inline">
        <span className="field__label">Radius (km)</span>
        <input
          type="number"
          className="field__control"
          min={0}
          max={MAX_RADIUS_KM}
          step="any"
          inputMode="decimal"
          value={controller.state.radiusKmInput}
          aria-invalid={errorMessage !== null}
          aria-describedby={errorMessage ? 'meteo-radius-error' : undefined}
          onChange={(event) => controller.setRadiusKm(event.target.value)}
        />
      </label>
      {errorMessage && (
        <p id="meteo-radius-error" className="status status--error" role="alert">
          {errorMessage}
        </p>
      )}
      <p className="hint">
        Stations within this straight-line (geodesic) distance of the conventional centre of Arezzo (lon {lon}, lat{' '}
        {lat}, EPSG:4326), border included - not a road distance.
      </p>
    </>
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
  const contexts = summarizeContexts(state.loadedFeatures)
  // Values and unit are exactly as returned by the backend (see
  // useMeteoLayer.ts/valueScale.ts); nothing is converted for display.
  return (
    <div className="legend">
      <p className="legend__title">
        Displayed: {query.variableDisplayName} ({query.unit})
      </p>
      {contexts.length > 0 && (
        <ul className="legend__contexts">
          {contexts.map(({ context, stations }) => (
            <li key={context.code}>
              {describeContext(context)} ({stations} station{stations === 1 ? '' : 's'})
            </li>
          ))}
        </ul>
      )}
      {contexts.length > 1 && (
        <p className="hint">
          Stations in this layer measure with different temporal processing or heights: values are not directly
          comparable.
        </p>
      )}
      {query.isCircular ? (
        <p className="hint">
          Directional (circular) quantity: shown without a colour scale, since a linear scale would place 359° and
          1° at opposite ends.
        </p>
      ) : valueRange ? (
        <>
          <div
            className="legend__gradient"
            style={{
              background: `linear-gradient(to right, ${colorForNormalizedValue(0)}, ${colorForNormalizedValue(1)})`,
            }}
          />
          <div className="legend__scale">
            <span>{formatMeasurement(valueRange.min, query.unit)}</span>
            <span>{formatMeasurement(valueRange.max, query.unit)}</span>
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
        <dt className="property__label">Displayed variable</dt>
        <dd className="property__value">
          {query.variableDisplayName} ({query.unit})
        </dd>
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
          {describeAppliedScope(query.scope)}
        </dd>
      </div>
    </dl>
  )
}
