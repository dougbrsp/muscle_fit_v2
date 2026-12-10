import { describe, expect, it } from 'vitest';
import {
  EMPTY_TEMPLATES_FILTERS,
  filterTemplates,
  type FilterableTemplate,
  type TemplatesListFilters,
} from './templatesListFilter';

interface T extends FilterableTemplate {
  id: number;
  owner: boolean;
}

const mk = (id: number, over: Partial<T> = {}): T => ({
  id,
  name: `Modelo ${id}`,
  volume_mode: 'weekly',
  is_active: true,
  has_draft: false,
  owner: false,
  ...over,
});

const isOwner = (t: T) => t.owner;
const run = (items: T[], f: Partial<TemplatesListFilters> = {}) =>
  filterTemplates(items, { ...EMPTY_TEMPLATES_FILTERS, ...f }, isOwner).map((t) => t.id);

describe('filterTemplates', () => {
  it('sem filtro devolve tudo na ordem original', () => {
    const items = [mk(3), mk(1, { is_active: false }), mk(2)];
    expect(run(items)).toEqual([3, 1, 2]);
  });

  it('lista vazia devolve vazia', () => {
    expect(run([], { search: 'x', onlyMine: true })).toEqual([]);
  });

  it('não muta a entrada e devolve nova lista', () => {
    const items = [mk(1)];
    const out = filterTemplates(items, EMPTY_TEMPLATES_FILTERS, isOwner);
    expect(out).not.toBe(items);
    expect(items).toHaveLength(1);
  });

  it('busca ignora caixa e acento nos dois lados', () => {
    const items = [mk(1, { name: 'Supíno Reto' }), mk(2, { name: 'AGACHAMENTO' }), mk(3, { name: 'Remada' })];
    expect(run(items, { search: 'supino' })).toEqual([1]);
    expect(run(items, { search: 'SUPÍNO' })).toEqual([1]);
    expect(run(items, { search: 'agachamento' })).toEqual([2]);
    expect(run([mk(1, { name: 'Supino' })], { search: 'supíno' })).toEqual([1]);
  });

  it('busca por trecho no meio do nome e sem resultado', () => {
    const items = [mk(1, { name: 'Full Body A' })];
    expect(run(items, { search: 'body' })).toEqual([1]);
    expect(run(items, { search: 'zzz' })).toEqual([]);
  });

  it('busca vazia ou só com espaços não filtra; espaços nas pontas são aparados', () => {
    const items = [mk(1, { name: 'A' }), mk(2, { name: 'B' })];
    expect(run(items, { search: '' })).toEqual([1, 2]);
    expect(run(items, { search: '   ' })).toEqual([1, 2]);
    expect(run(items, { search: '  b  ' })).toEqual([2]);
  });

  it('filtro de modo', () => {
    const items = [mk(1, { volume_mode: 'weekly' }), mk(2, { volume_mode: 'per_session' }), mk(3, { volume_mode: 'weekly' })];
    expect(run(items, { mode: 'weekly' })).toEqual([1, 3]);
    expect(run(items, { mode: 'per_session' })).toEqual([2]);
    expect(run(items, { mode: 'inexistente' })).toEqual([]);
    expect(run(items, { mode: 'todos' })).toEqual([1, 2, 3]);
  });

  it('filtro de status ativo e inativo', () => {
    const items = [mk(1, { is_active: true }), mk(2, { is_active: false })];
    expect(run(items, { status: 'ativo' })).toEqual([1]);
    expect(run(items, { status: 'inativo' })).toEqual([2]);
    expect(run(items, { status: 'todos' })).toEqual([1, 2]);
  });

  it('status rascunho usa has_draft, tratando null e undefined como sem rascunho', () => {
    const items = [
      mk(1, { has_draft: true }),
      mk(2, { has_draft: false }),
      mk(3, { has_draft: null }),
      mk(4, { has_draft: undefined }),
      mk(5, { has_draft: true, is_active: false }),
    ];
    expect(run(items, { status: 'rascunho' })).toEqual([1, 5]);
    expect(run(items, { status: 'todos' })).toEqual([1, 2, 3, 4, 5]);
  });

  it('só os meus usa o callback', () => {
    const items = [mk(1, { owner: true }), mk(2), mk(3, { owner: true })];
    expect(run(items, { onlyMine: true })).toEqual([1, 3]);
    expect(run(items, { onlyMine: false })).toEqual([1, 2, 3]);
  });

  it('só os meus não chama o callback quando desligado', () => {
    let calls = 0;
    filterTemplates([mk(1)], EMPTY_TEMPLATES_FILTERS, () => {
      calls += 1;
      return true;
    });
    expect(calls).toBe(0);
  });

  it('combina filtros com AND', () => {
    const items = [
      mk(1, { name: 'Supino A', volume_mode: 'weekly', owner: true, has_draft: true }),
      mk(2, { name: 'Supino B', volume_mode: 'per_session', owner: true, has_draft: true }),
      mk(3, { name: 'Supino C', volume_mode: 'weekly', owner: false, has_draft: true }),
      mk(4, { name: 'Remada', volume_mode: 'weekly', owner: true, has_draft: true }),
      mk(5, { name: 'Supino E', volume_mode: 'weekly', owner: true, has_draft: false }),
    ];
    expect(
      run(items, { search: 'supino', mode: 'weekly', status: 'rascunho', onlyMine: true }),
    ).toEqual([1]);
    expect(run(items, { search: 'supino', status: 'ativo' })).toEqual([1, 2, 3, 5]);
    expect(run(items, { status: 'inativo', onlyMine: true })).toEqual([]);
  });
});

describe('EMPTY_TEMPLATES_FILTERS', () => {
  it('é o estado neutro', () => {
    expect(EMPTY_TEMPLATES_FILTERS).toEqual({ search: '', mode: 'todos', status: 'todos', onlyMine: false });
  });
});
