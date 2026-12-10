import { MantineProvider } from '@mantine/core';
import { createElement, type ReactElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { FIXTURE_EVALUATION } from '@/lib/methodology-volume-fixtures';
import type { PreviewActivationResponse } from '@/lib/workout-plan-templates-types';
import { theme } from '@/theme';
import type { IntensityDensityGroupRow } from '@/lib/intensity-density';
import { IntensityDensityCard } from './IntensityDensityFloatingPanel';
import { IntensityDensityTable } from './IntensityDensityTable';
import { RoleActivationCard } from './RoleActivationFloatingPanel';
import { WeeklySetsCard } from './WeeklySetsFloatingPanel';

/**
 * Render SSR dos cards da aba Análises (ex-janelas flutuantes da Fase 7; #494). Sem jsdom: afirma
 * sobre o HTML de `renderToStaticMarkup`.
 */

function render(element: ReactElement): string {
  return renderToStaticMarkup(createElement(MantineProvider, { theme }, element));
}

describe('WeeklySetsCard', () => {
  it('mostra macro-grupos e barra com valor/meta, sem controles de janela', () => {
    const html = render(
      createElement(WeeklySetsCard, { evaluation: FIXTURE_EVALUATION, isPending: false, isError: false }),
    );
    expect(html).toContain('Séries por grupo');
    expect(html).toContain('Grandes');
    expect(html).toContain('28 / 10–20');
    expect(html).toContain('data-marker');
    expect(html).not.toContain('Fechar Séries por grupo');
  });

  it('erro sem dados mostra a mensagem', () => {
    const html = render(createElement(WeeklySetsCard, { evaluation: undefined, isPending: false, isError: true }));
    expect(html).toContain('Não foi possível calcular as séries por grupo agora.');
  });
});

describe('RoleActivationCard', () => {
  it('mostra números por papel, ordenados pelo total', () => {
    const response: PreviewActivationResponse = {
      cycle_length: 7,
      window_days: 7,
      days: [
        {
          day: 1,
          slot_sequence: 1,
          slot_name: 'A',
          slot_type: 'normal',
          groups: [
            { muscle_group: 'Peitoral', primary_equivalent: 6, secondary_equivalent: 0, stabilizer_equivalent: 0, total_equivalent: 6 },
            { muscle_group: 'Tríceps', primary_equivalent: 0, secondary_equivalent: 2.5, stabilizer_equivalent: 0, total_equivalent: 2.5 },
          ],
        },
      ],
    };
    const html = render(
      createElement(RoleActivationCard, {
        response,
        isPending: false,
        isError: false,
      }),
    );
    expect(html).toContain('Ativação por participação');
    expect(html).toContain('aria-label="Principal"');
    expect(html).toContain('2,5');
    expect(html.indexOf('Peitoral')).toBeLessThan(html.indexOf('Tríceps'));
  });
});

const ID_ROWS: IntensityDensityGroupRow[] = [
  {
    muscleGroupId: 1,
    muscleGroup: 'Peitoral',
    weight: 14,
    position: 0.8,
    intensity: 0.9,
    density: 0.3,
    subindices: { reps: 0.2, peak: 0, rest: 0.4, sets: 0.6 },
    direction: 'intensity',
    label: '→ Intensidade',
  },
  {
    muscleGroupId: 2,
    muscleGroup: 'Costas',
    weight: 3,
    position: null,
    intensity: null,
    density: null,
    subindices: { reps: null, peak: null, rest: null, sets: null },
    direction: null,
    label: 'sem dados',
  },
];

describe('IntensityDensityCard', () => {
  it('mostra legenda, direção e marcador na posição do grupo', () => {
    const html = render(
      createElement(IntensityDensityCard, {
        rows: ID_ROWS,
        isPending: false,
        isError: false,
      }),
    );
    expect(html).toContain('Intensidade × Densidade');
    expect(html).toContain('← Densidade/Volume');
    expect(html).toContain('→ Intensidade');
    expect(html).toContain('data-position="80"');
    expect(html).toContain('sem dados');
  });

  it('vazio sem linhas', () => {
    const html = render(
      createElement(IntensityDensityCard, {
        rows: [],
        isPending: false,
        isError: false,
      }),
    );
    expect(html).toContain('Adicione exercícios aos slots');
  });
});

describe('IntensityDensityTable', () => {
  it('colunas e percentuais das mesmas linhas do card', () => {
    const html = render(
      createElement(IntensityDensityTable, { rows: ID_ROWS, hasAnyFilledSlot: true, isPending: false, isError: false }),
    );
    for (const header of ['Grupo', 'Barra', 'Intensidade', 'Densidade/Volume', 'Direção']) {
      expect(html).toContain(header);
    }
    expect(html).toContain('90%');
    expect(html).toContain('30%');
    expect(html).toContain('data-position="80"');
  });

  it('sem slot preenchido mostra o aviso', () => {
    const html = render(
      createElement(IntensityDensityTable, { rows: [], hasAnyFilledSlot: false, isPending: false, isError: false }),
    );
    expect(html).toContain('Preencha ao menos um slot');
  });
});
