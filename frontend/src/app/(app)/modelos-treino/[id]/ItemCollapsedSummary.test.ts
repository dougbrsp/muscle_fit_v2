import { MantineProvider } from '@mantine/core';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import type { ItemActivationSummary } from '@/lib/item-activation-summary';
import { BRAND, MF_VARS_DARK, theme } from '@/theme';
import { priorFatigueColor } from '@/lib/prior-fatigue';
import type { PriorFatigue } from '@/lib/workout-plan-templates-types';
import { MIN_SETS_COUNT } from '@/lib/prescription-defaults';
import type { ItemState } from '@/lib/workout-plan-template-form';
import { EquipmentSeriesItemCard } from './EquipmentSeriesItemCard';
import { ItemCollapsedSummary, itemCardBackground, itemCardStyle, PriorFatigueStripe } from './ItemCollapsedSummary';

/**
 * Card de item recolhido do editor de Modelo — render mínimo (SSR, sem jsdom),
 * no padrão de `ItemDirectSetsLine.test.ts`.
 */

function render(props: Parameters<typeof ItemCollapsedSummary>[0]): string {
  return renderToStaticMarkup(createElement(MantineProvider, { theme }, createElement(ItemCollapsedSummary, props)));
}

const ACTIVATION: ItemActivationSummary = {
  primary: [{ muscleGroupId: 1, muscleGroup: 'Peitoral', value: 3, total: 9, text: 'Peitoral: 3,0/9,0' }],
  secondary: [
    { muscleGroupId: 2, muscleGroup: 'Tríceps', value: 1.5, total: 6, text: 'Tríceps: 1,5/6,0' },
    { muscleGroupId: 3, muscleGroup: 'Ombros', value: 1, total: 8, text: 'Ombros: 1,0/8,0' },
  ],
  stabilizer: [],
};

const BASE = {
  itemIndex: 2,
  title: 'Peitoral',
  detail: 'Supino reto articulado',
  activation: ACTIVATION,
  onExpand: () => {},
};

describe('ItemCollapsedSummary (SSR)', () => {
  it('mostra alça, número 1-based, grupo, equipamento e o chevron de expandir', () => {
    const html = render({ ...BASE, photo: { url: 'https://cdn.example/foto.png', alt: 'Supino', onOpen: () => {} } });
    expect(html).toContain('aria-label="Arrastar para reordenar"');
    expect(html).toContain('aria-label="Exercício número 3 do slot"');
    expect(html).toMatch(/data-testid="item-collapsed-title"[^>]*>Peitoral</);
    expect(html).toMatch(/data-testid="item-collapsed-detail"[^>]*>Supino reto articulado</);
    expect(html).toContain('aria-label="Expandir card"');
    expect(html).toContain('aria-expanded="false"');
    expect(html).toContain('aria-label="Ampliar foto do equipamento"');
    expect(html).toContain('src="https://cdn.example/foto.png"');
    expect(html).toContain('width="36"');
  });

  it('séries equivalentes: só o grupo principal no recolhido', () => {
    const html = render(BASE);
    const roles = [...html.matchAll(/data-role="(\w+)"/g)].map((m) => m[1]);
    expect(roles).toEqual(['primary']);
    expect(html).toContain('Principal: Peitoral: 3,0/9,0');
    expect(html).not.toContain('Secundários');
    expect(html).not.toContain('Estabilizadores');
    expect(html).toContain('aria-label="Ativação deste item: Principal: Peitoral: 3,0/9,0"');
  });

  it('mostra o nome do exercício além do equipamento', () => {
    const html = render({ ...BASE, detail: 'Máquina articulada', exercise: 'Supino reto' });
    expect(html).toMatch(/data-testid="item-collapsed-exercise"[^>]*>Supino reto</);
    expect(html).toMatch(/data-testid="item-collapsed-detail"[^>]*>Máquina articulada</);
  });

  it('técnica avançada, aquecimento e ajuste só quando houver', () => {
    const none = render({ ...BASE, techniqueLabel: null, warmupSets: null, feelerSets: 0 });
    expect(none).not.toContain('item-collapsed-extras');

    const html = render({ ...BASE, techniqueLabel: 'Drop-set', warmupSets: 1, feelerSets: 2 });
    expect(html).toMatch(/data-testid="item-collapsed-technique"[^>]*>.*Drop-set/);
    expect(html).toContain('>Aquecimento: 1<');
    expect(html).toContain('>Ajuste: 2<');

    const zero = render({ ...BASE, warmupSets: 0, feelerSets: 0 });
    expect(zero).not.toContain('item-collapsed-warmup');
    expect(zero).not.toContain('item-collapsed-feeler');
    const three = render({ ...BASE, warmupSets: 3, feelerSets: 3 });
    expect(three).toContain('>Aquecimento: 3<');
    expect(three).toContain('>Ajuste: 3<');

    const onlyWarmup = render({ ...BASE, warmupSets: 2 });
    expect(onlyWarmup).toContain('item-collapsed-warmup');
    expect(onlyWarmup).not.toContain('item-collapsed-technique');
    expect(onlyWarmup).not.toContain('item-collapsed-feeler');
  });

  it('medida fora de reps aparece como badge; sem ela (reps) nada muda', () => {
    expect(render({ ...BASE, measureText: null })).not.toContain('item-collapsed-measure');
    const html = render({ ...BASE, measureText: '3 × 60 s' });
    expect(html).toMatch(/data-testid="item-collapsed-measure"[^>]*>.*3 × 60 s/);
  });

  it('outras opções: selo com contagem e nomes no title; sem a prop, igual a hoje', () => {
    expect(render(BASE)).not.toContain('item-collapsed-options');
    expect(render({ ...BASE, otherOptions: [] })).not.toContain('item-collapsed-options');
    const html = render({ ...BASE, otherOptions: ['Halter — Rosca', 'Barra — Rosca'] });
    expect(html).toMatch(/data-testid="item-collapsed-options"[^>]*>.*\+2 opções/);
    expect(html).toContain('Outras opções: Halter — Rosca · Barra — Rosca');
    expect(render({ ...BASE, otherOptions: ['A'] })).toContain('+1 opção<');
  });

  it('selo mostra a contagem mesmo sem nomes (catálogo carregando), sem title', () => {
    const html = render({ ...BASE, otherOptions: [], otherOptionsCount: 2 });
    expect(html).toMatch(/data-testid="item-collapsed-options"[^>]*>.*\+2 opções/);
    expect(html).not.toContain('Outras opções:');
    expect(html).not.toContain('Carregando');
    expect(render({ ...BASE, otherOptionsCount: 0 })).not.toContain('item-collapsed-options');
  });

  it('sem ativação e sem equipamento: nada de linhas por papel nem foto', () => {
    const html = render({ ...BASE, activation: null, photo: null, detail: 'Equipamento não escolhido', detailMuted: true });
    expect(html).not.toContain('data-role=');
    expect(html).not.toContain('Ampliar foto do equipamento');
    expect(html).toContain('Equipamento não escolhido');
  });
});

describe('fundo alternado dos cards', () => {
  it('alterna pelo índice entre surface-muted e surface, com a borda hairline', () => {
    expect([0, 1, 2, 3].map(itemCardBackground)).toEqual([
      'var(--mf-surface-muted)',
      'var(--mf-surface)',
      'var(--mf-surface-muted)',
      'var(--mf-surface)',
    ]);
    expect(itemCardStyle(1)).toEqual({ borderColor: 'var(--mf-hairline)', background: 'var(--mf-surface)', position: 'relative' });
  });

  it('no escuro as variáveis resolvem para as cores de antes (bgElevated, bgSurface, border)', () => {
    expect(MF_VARS_DARK['--mf-surface-muted']).toBe(BRAND.bgElevated);
    expect(MF_VARS_DARK['--mf-surface']).toBe(BRAND.bgSurface);
    expect(MF_VARS_DARK['--mf-hairline']).toBe(BRAND.border);
  });
});

describe('PriorFatigueStripe (SSR)', () => {
  const PRIOR: PriorFatigue = {
    muscle_group_id: 2,
    muscle_group_name: 'Tríceps',
    prior_sets: 4,
    level: 0.44,
    band: 'pre_fatigued',
    band_label: 'pré-fatigado',
  };

  function renderStripe(priorFatigue: PriorFatigue | null | undefined): string {
    return renderToStaticMarkup(
      createElement(MantineProvider, { theme }, createElement(PriorFatigueStripe, { priorFatigue })),
    );
  }

  it('desenha a faixa com a cor do nível e diz a faixa em texto (não só cor)', () => {
    const html = renderStripe(PRIOR);
    expect(html).toContain('data-testid="prior-fatigue-stripe"');
    expect(html).toContain('data-band="pre_fatigued"');
    expect(html).toContain('role="img"');
    expect(html).toContain('aria-label="Fadiga prévia no Tríceps: pré-fatigado"');
    expect(html).toContain(`background:${priorFatigueColor(PRIOR.level)}`);
  });

  it('sem fadiga prévia não desenha nada', () => {
    expect(renderStripe(null)).not.toContain('prior-fatigue-stripe');
    expect(renderStripe(undefined)).not.toContain('prior-fatigue-stripe');
  });
});

describe('EquipmentSeriesItemCard recolhido passa o alvo do dono ao resumo (#499, SSR)', () => {
  function renderCard(over: Record<string, unknown>): string {
    const item = { item_kind: 'equipment', measure: 'reps', ...over } as unknown as ItemState;
    const props = {
      item,
      itemIndex: 0,
      safetyWarnings: [],
      volumeMode: 'equipment_series',
      slotSequence: 1,
      methodologyPending: false,
      muscleGroupOptions: [],
      muscleGroupNameById: new Map<number, string>(),
      expanded: false,
      onToggleExpanded: () => {},
      collapsed: true,
      onToggleCollapsed: () => {},
      onUpdate: () => {},
      onRemove: () => {},
    } as unknown as Parameters<typeof EquipmentSeriesItemCard>[0];
    return renderToStaticMarkup(
      createElement(
        QueryClientProvider,
        { client: new QueryClient() },
        createElement(MantineProvider, { theme }, createElement(EquipmentSeriesItemCard, props)),
      ),
    );
  }

  it('contagem 3 com reps null: sem Aquecimento nem Ajuste', () => {
    const html = renderCard({ warmup_sets_count: 3, warmup_reps: null, feeler_set_sets_count: 3, feeler_set_reps: null });
    expect(html).not.toContain('Aquecimento');
    expect(html).not.toContain('Ajuste');
  });

  it('reps 10 sem contagem: Aquecimento e Ajuste com o piso MIN_SETS_COUNT', () => {
    const html = renderCard({ warmup_sets_count: null, warmup_reps: 10, feeler_set_sets_count: null, feeler_set_reps: 10 });
    expect(html).toContain(`>Aquecimento: ${MIN_SETS_COUNT}<`);
    expect(html).toContain(`>Ajuste: ${MIN_SETS_COUNT}<`);
  });
});
