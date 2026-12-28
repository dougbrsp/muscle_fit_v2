import { MantineProvider } from '@mantine/core';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import type { NutritionWeeklyBalance } from '@/lib/nutrition-types';
import { theme } from '@/theme';
import { WeeklyDeficitSummary } from './WeeklyDeficitSummary';

const base: NutritionWeeklyBalance = {
  weekly_target_kcal: 15000, mean_target_kcal: 2100, mean_expenditure_kcal: 2600, floor_kcal: 1500, cap_kcal: null,
  limitations: [], days: [],
  prescribed_weekly_deficit_kcal: 3850, phase_discount_kcal: 0, cycle_delta_kcal: 0, target_weekly_deficit_kcal: 3800,
  effective_weekly_rate: 0.0051234, configured_rate: 0.005, energy_density_kcal_per_kg: 7700,
};
const render = (b: NutritionWeeklyBalance) =>
  renderToStaticMarkup(createElement(MantineProvider, { theme }, createElement(WeeklyDeficitSummary, { balance: b })));

describe('WeeklyDeficitSummary', () => {
  it('esconde desconto e ciclo quando valem 0 e mostra o resto', () => {
    const html = render(base);
    expect(html).toContain('weekly-deficit-prescrito');
    expect(html).toContain('weekly-deficit-metas');
    expect(html).not.toContain('weekly-deficit-fase');
    expect(html).not.toContain('weekly-deficit-ciclo');
    expect(html).toContain('0,51% do peso/sem');
    expect(html).toContain('Densidade usada');
  });
  it('mostra desconto e ciclo quando existem', () => {
    const html = render({ ...base, phase_discount_kcal: 400, cycle_delta_kcal: -150 });
    expect(html).toContain('weekly-deficit-fase');
    expect(html).toContain('weekly-deficit-ciclo');
  });
  it('mostra o desconto negativo com o sinal', () => {
    const html = render({ ...base, phase_discount_kcal: -200 });
    expect(html).toMatch(/weekly-deficit-fase[^]*?-200 kcal\/sem/);
  });
  it('sem ritmo configurado: prescrito vira traço e desconto fica escondido', () => {
    const html = render({ ...base, configured_rate: null, prescribed_weekly_deficit_kcal: null, phase_discount_kcal: null });
    expect(html).toContain('weekly-deficit-prescrito');
    expect(html).toMatch(/weekly-deficit-prescrito[^]*?—/);
    expect(html).not.toContain('weekly-deficit-fase');
    expect(html).toContain('weekly-deficit-metas');
  });
  it('null vira traço e sem déficit nenhum não renderiza', () => {
    expect(render({ ...base, configured_rate: null })).toContain('—');
    expect(render({ ...base, prescribed_weekly_deficit_kcal: null, target_weekly_deficit_kcal: null })).not.toContain('weekly-deficit-summary');
  });
});
