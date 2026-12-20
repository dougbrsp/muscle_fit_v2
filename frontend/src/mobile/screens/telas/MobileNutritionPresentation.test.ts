// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core';
import { act, createElement as h } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import type { FoodSearchItem } from '@/lib/nutrition-types';
import { ENERGY_NUTRIENT } from '@/lib/nutrition-constants';
import { usePresentationSlot } from '@/lib/presentation-slots';
import { MobileNutritionPresentation } from './MobileNutritionPresentation';

let root: Root | null = null;
let host: HTMLElement;

beforeAll(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  window.matchMedia ??= ((q: string) => ({
    matches: false,
    media: q,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
    onchange: null,
    dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
});

afterEach(async () => {
  await act(async () => root?.unmount());
  root = null;
  host?.remove();
});

function item(over: Partial<FoodSearchItem>): FoodSearchItem {
  return {
    id: 1,
    source: 'taco',
    source_id: null,
    source_version: null,
    origin: null,
    barcode: null,
    name: 'Arroz integral',
    brand: null,
    category: 'Cereais e derivados',
    basis: 'g',
    per_100: { [ENERGY_NUTRIENT]: 124 },
    table_base_amount: 100,
    per_table_base: {},
    serving: { serving_size: null, household_measure: 'colher de sopa', servings_per_package: null },
    license: null,
    citation: null,
    field_sources: [],
    is_public: true,
    is_own: false,
    is_active: true,
    permissions: { can_edit: false, can_add_portion: false, can_promote: false },
    created_at: null,
    updated_at: null,
    score: 1,
    auto_accept: false,
    ...over,
  };
}

function Lista({ items, onSelect }: { items: FoodSearchItem[]; onSelect: (i: FoodSearchItem) => void }) {
  const FoodResults = usePresentationSlot('foodResults')!;
  return h(FoodResults, {
    items,
    selectedId: null,
    withStar: false,
    onSelect,
    onToggleFavorite: () => {},
    togglingId: null,
  });
}

async function montar(items: FoodSearchItem[], onSelect = vi.fn()) {
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => {
    root!.render(
      h(MantineProvider, null, h(MobileNutritionPresentation, null, h(Lista, { items, onSelect }))),
    );
  });
  return { onSelect };
}

describe('MobileNutritionPresentation: foodResults', () => {
  it('com marca: mostra nome, marca e kcal por 100 g', async () => {
    await montar([item({ brand: 'Tio João', origin: { code: 'label', label: 'Rótulo' } })]);
    const texto = host.textContent ?? '';
    expect(texto).toContain('Arroz integral');
    expect(texto).toContain('Tio João');
    expect(texto).toContain('kcal por 100 g');
    expect(texto).not.toContain('Rótulo');
  });

  it('sem marca: mostra o rótulo da origem', async () => {
    await montar([item({ origin: { code: 'ai', label: 'Estimado pela IA' } })]);
    expect(host.textContent).toContain('Estimado pela IA');
  });

  it('não mostra a medida caseira nem a categoria', async () => {
    await montar([item({ brand: 'Tio João' })]);
    const texto = host.textContent ?? '';
    expect(texto).not.toContain('colher de sopa');
    expect(texto).not.toContain('Cereais e derivados');
  });

  it('clicar no item chama onSelect com ele', async () => {
    const it1 = item({});
    const { onSelect } = await montar([it1]);
    const alvo = Array.from(host.querySelectorAll<HTMLElement>('button, [role="button"], a')).find((e) =>
      e.textContent?.includes('Arroz integral'),
    );
    expect(alvo).toBeTruthy();
    await act(async () => alvo!.click());
    expect(onSelect).toHaveBeenCalledWith(it1);
  });
});

describe('MobileNutritionPresentation: weekTargets', () => {
  async function semana(stageLabel?: string) {
    function Semana() {
      const Week = usePresentationSlot('weekTargets')!;
      return h(Week, { rows: [], today: '2026-12-20', stageLabel });
    }
    host = document.createElement('div');
    document.body.appendChild(host);
    root = createRoot(host);
    await act(async () => {
      root!.render(h(MantineProvider, null, h(MobileNutritionPresentation, null, h(Semana))));
    });
  }

  it('com rótulo de estágio: mostra no cabeçalho', async () => {
    await semana('Antes do balanço');
    expect(host.textContent).toContain('Metas dos 7 dias · Antes do balanço');
  });

  it('sem rótulo: cabeçalho inalterado', async () => {
    await semana();
    expect(host.textContent).toContain('Metas dos 7 dias');
    expect(host.textContent).not.toContain('·');
  });
});
