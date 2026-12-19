import { MantineProvider } from '@mantine/core';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { SET_TYPE_OPTIONS } from '@/lib/strength-set-plan';
import { theme } from '@/theme';
import type { StrengthSeries } from '@/lib/workout-mode-strength';
import { StrengthPlanSets } from './StrengthPlanSets';

const label = (code: string) => SET_TYPE_OPTIONS.find((o) => o.code === code)!.label;
const series: StrengthSeries[] = [
  { type: 'top_set', logged_set_type: 'working', reps_min: 3, reps_max: 5, rpe: 8, rest_seconds: 180, load_kg: 100 },
  { type: 'back_off', logged_set_type: 'backoff', reps_min: 8, reps_max: 8, rpe: null, rest_seconds: null, load_kg: null },
];

function render(currentIndex: number, currentLoadKg?: number | null, onSkipWarmup?: () => void, rows = series): string {
  return renderToStaticMarkup(
    createElement(
      MantineProvider,
      { theme },
      createElement(StrengthPlanSets, { series: rows, currentIndex, currentLoadKg, weightUnit: 'kg', onSkipWarmup }),
    ),
  );
}

describe('StrengthPlanSets', () => {
  it('mostra tipo do espelho, reps, RPE, descanso e carga', () => {
    const html = render(0);
    expect(html).toContain(label('top_set'));
    expect(html).toContain('3-5 reps');
    expect(html).toContain('RPE 8');
    expect(html).toContain('180s');
    expect(html).toContain('100');
    expect(html).toContain(label('back_off'));
    expect(html).toContain('8 reps');
  });

  it('carga sem previsão pede digitação, sem número inventado', () => {
    expect(render(1)).toContain('carga livre');
  });

  it('marca atual e feita; a atual usa a carga do servidor', () => {
    const html = render(1, 87.5);
    expect(html).toContain('data-status="done"');
    expect(html).toContain('data-status="current"');
    expect(html).toContain('aria-current="step"');
    expect(html).toContain('Feita');
    expect(html).toContain('87.5');
  });

  it('botão de pular aquecimento só aparece com o callback, na série atual', () => {
    expect(render(0)).not.toContain('Pular aquecimento');
    const html = render(0, null, () => undefined);
    expect(html).toContain('Pular aquecimento');
    expect(html.match(/Pular aquecimento/g)?.length).toBe(2); // aria-label + texto, uma só linha
  });
});

describe('StrengthPlanSets com cluster (#508 E6)', () => {
  const cluster = { blocks: 5, reps_per_block: 1, intra_rest_seconds: 20 };
  const withCluster: StrengthSeries[] = [{ ...series[0], reps_min: 5, reps_max: 5, cluster }, series[1]];

  it('série atual com cluster mostra o guia e o timer do descanso entre blocos', () => {
    const html = render(0, null, undefined, withCluster);
    expect(html).toContain('Cluster: 5 blocos de 1 rep, 20 s entre blocos');
    expect(html).toContain('data-testid="strength-cluster-timer"');
    expect(html).toContain('Timer entre blocos');
    expect(html).toContain('aria-expanded="false"');
    expect(html).toContain('5 reps');
  });

  it('série com cluster que não é a atual mostra só o guia', () => {
    const html = render(1, null, undefined, withCluster);
    expect(html).toContain('strength-cluster-guide-1');
    expect(html).not.toContain('strength-cluster-timer');
  });

  it('sem cluster nada muda', () => {
    const html = render(0);
    expect(html).not.toContain('Cluster:');
    expect(html).not.toContain('strength-cluster-timer');
  });
});
