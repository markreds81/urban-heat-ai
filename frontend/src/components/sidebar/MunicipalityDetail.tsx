import type { Municipality } from '../../types/municipalities'
import { SidebarSection } from './SidebarSection'

export function MunicipalityDetail({ municipality: m, onClose }: { municipality: Municipality; onClose: () => void }) {
  const fields = [['Municipality', m.display_name], ['Municipality code', m.codcom], ['Province', m.province],
    ['Province code', m.province_code], ['Cadastral code', m.cadastral_code],
    ['Health district', m.health_district], ['Health authority', m.health_authority], ['Source parts', m.source_part_count]]
  return <SidebarSection title="Municipality detail">
    <dl className="property-list">{fields.map(([label, value]) => <div className="property" key={label}>
      <dt className="property__label">{label}</dt><dd className="property__value">{value ?? '—'}</dd>
    </div>)}</dl>
    <p className="hint">Imported municipal boundaries. Display boundaries are simplified by 20 metres; use the original dataset for precise measurements.</p>
    <button className="button" onClick={onClose}>Close</button>
  </SidebarSection>
}
