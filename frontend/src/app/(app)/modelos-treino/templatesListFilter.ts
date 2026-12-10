// Filtro só de UI da lista de modelos (sem regra de domínio, sem requisição).
export type TemplateStatusFilter = 'todos' | 'ativo' | 'inativo' | 'rascunho';

export interface TemplatesListFilters {
  search: string;
  /** 'todos' ou um valor de `volume_mode`. */
  mode: string;
  status: TemplateStatusFilter;
  onlyMine: boolean;
}

export const EMPTY_TEMPLATES_FILTERS: TemplatesListFilters = {
  search: '',
  mode: 'todos',
  status: 'todos',
  onlyMine: false,
};

export interface FilterableTemplate {
  name: string;
  volume_mode: string;
  is_active: boolean;
  has_draft?: boolean | null;
}

function norm(s: string): string {
  return s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim();
}

/** `isOwner(t)` vem de `modeloTreinoItemControls`; o filtro não decide propriedade. */
export function filterTemplates<T extends FilterableTemplate>(
  items: readonly T[],
  filters: TemplatesListFilters,
  isOwner: (t: T) => boolean,
): T[] {
  const q = norm(filters.search);
  return items.filter((t) => {
    if (q && !norm(t.name).includes(q)) return false;
    if (filters.mode !== 'todos' && t.volume_mode !== filters.mode) return false;
    if (filters.status === 'ativo' && !t.is_active) return false;
    if (filters.status === 'inativo' && t.is_active) return false;
    if (filters.status === 'rascunho' && !t.has_draft) return false;
    if (filters.onlyMine && !isOwner(t)) return false;
    return true;
  });
}
