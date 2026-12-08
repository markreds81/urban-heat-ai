import type { SuhiLayerKind } from '../../types/suhi'

/** Thermal map layer kinds, in display order, with their group labels. */
export const KIND_GROUPS: { kind: SuhiLayerKind; label: string }[] = [
  { kind: 'model', label: 'Model output' },
  { kind: 'observed', label: 'Observed' },
  { kind: 'derived', label: 'Derived from observations' },
  { kind: 'explanation', label: 'Explanation (SHAP)' },
]
