import { useState } from 'react'
import type { MunicipalitiesController } from '../../hooks/useMunicipalities'
import { LayerSectionHeader } from './LayerSectionHeader'
import { SidebarSection } from './SidebarSection'

export function MunicipalitySection({ controller: c }: { controller: MunicipalitiesController }) {
  const [expanded, setExpanded] = useState(true)
  const [query, setQuery] = useState('')
  const matches = c.municipalities.filter((m) => m.display_name.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()))
  const arezzo = c.municipalities.find((m) => m.codcom === '051002')
  return <SidebarSection title="Municipal boundaries">
    <LayerSectionHeader name="Municipalities" isVisible={c.visible} onVisibleChange={c.setVisible} isExpanded={expanded} onToggleExpanded={() => setExpanded(!expanded)} />
    {c.loading && <p className="hint">Loading municipalities…</p>}
    {c.error && <p role="alert">{c.error} <button className="button" onClick={c.retry}>Retry</button></p>}
    {expanded && !c.loading && !c.error && <>
      <label className="field"><span className="field__label">Find municipality</span>
        <input className="field__control" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="e.g. Arezzo" />
      </label>
      <div className="button-row">
        {arezzo && <button className="button" onClick={() => c.select(arezzo.codcom)}>Arezzo</button>}
        <button className="button" onClick={c.showAll} disabled={!c.filter}>Show all municipalities</button>
      </div>
      <p className="hint">{c.filter ? `Showing only ${c.municipalities.find((m) => m.codcom === c.filter)?.display_name}.` : `${c.municipalities.length} municipalities.`} Selecting a result filters boundaries, zooms to it and opens Details. Weather observations are not filtered.</p>
      {query.trim() && <ul className="chooser-list" style={{ maxHeight: 180, overflowY: 'auto' }}>
        {matches.map((m) => <li key={m.codcom}><button className="button" onClick={() => c.select(m.codcom)}>{m.display_name} ({m.province})</button></li>)}
        {matches.length === 0 && <li>No municipalities found.</li>}
      </ul>}
    </>}
  </SidebarSection>
}
