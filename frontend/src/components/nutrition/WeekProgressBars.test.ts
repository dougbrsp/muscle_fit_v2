import { MantineProvider } from '@mantine/core';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import type { CurrentWeekProgress } from '@/lib/nutrition-types';
import { theme } from '@/theme';
import { WeekProgressBars, dayDetail } from './WeekProgressBars';

const DIAS = [
  { local_date: '2026-12-14', target_kcal: 2000, consumed_kcal: 1900, is_future: false, intake_incomplete: false },
  { local_date: '2026-12-21', target_kcal: 2000, consumed_kcal: null, is_future: true, intake_incomplete: false },
];
const BASE: CurrentWeekProgress = {
  target_kcal: 14000,
  consumed_kcal: 8000,
  remaining_kcal: 6000,
  excess_kcal: null,
  consumed_share: 0.571,
  days: DIAS,
  limitations: [],
};
const html = (p: CurrentWeekProgress) => renderToStaticMarkup(createElement(MantineProvider, { theme }, createElement(WeekProgressBars, { progress: p })));

describe('WeekProgressBars', () => {
  it('mostra faltante, kcal e percentual da API, sem excedente', () => {
    const h = html(BASE);
    expect(h).toContain('Meta da semana');
    expect(h).toContain('Faltam');
    expect(h).toContain('6.000');
    expect(h).toContain('57,1%');
    expect(h).not.toContain('Excedente');
    expect(h).toContain('var(--mf-success)');
  });
  it('excedente usa outra cor e mostra o valor', () => {
    const h = html({ ...BASE, consumed_kcal: 15000, remaining_kcal: null, excess_kcal: 1000, consumed_share: 1.07 });
    expect(h).toContain('Excedente de');
    expect(h).toContain('1.000');
    expect(h).toContain('var(--mf-warning)');
    expect(h).not.toContain('Faltam');
  });
  it('detalhe por dia: futuro vira previsto', () => {
    expect(dayDetail(DIAS[0])).toContain('consumido 1.900');
    expect(dayDetail(DIAS[1])).toContain('previsto');
    expect(dayDetail(DIAS[1])).not.toContain('consumido');
    expect(html(BASE)).toContain('Detalhe por dia');
  });
  it('meta nula: estado sem meta, sem barra de meta', () => {
    const h = html({ ...BASE, target_kcal: null, remaining_kcal: null, consumed_share: null });
    expect(h).toContain('Sem meta definida');
    expect(h).not.toContain('data-bar="Meta da semana"');
  });
});
