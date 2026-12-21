// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core';
import { createElement, act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest';
import type { NutritionWeeklyBalance } from '@/lib/nutrition-types';
import { WeeklyBalanceTable } from './WeeklyBalanceTable';

let root: Root | null = null;
let host: HTMLElement;

beforeAll(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  window.matchMedia ||= ((query: string) => ({
    matches: false, media: query, onchange: null, addListener() {}, removeListener() {},
    addEventListener() {}, removeEventListener() {}, dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
  (globalThis as { ResizeObserver?: unknown }).ResizeObserver ||= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
});
beforeEach(() => {
  host = document.createElement('div');
  document.body.appendChild(host);
});
afterEach(async () => {
  await act(async () => { root?.unmount(); });
  root = null;
  host.remove();
  document.body.innerHTML = '';
});

const balance = (sobre: Partial<NutritionWeeklyBalance> = {}): NutritionWeeklyBalance => ({
  weekly_target_kcal: 14000,
  mean_target_kcal: 2000,
  mean_expenditure_kcal: 2500,
  mean_expenditure_label: 'Gasto médio dos dias em aberto',
  floor_kcal: 1600,
  cap_kcal: null,
  limitations: [{ code: 'x', label: 'Limitação pronta da API.' }],
  days: [
    { local_date: '2026-12-14', tdee_kcal: 2400, kcal: 1950, floor_applied: false, cap_applied: false, fixed: true },
    { local_date: '2026-12-15', tdee_kcal: 2000, kcal: 1600, floor_applied: true, cap_applied: false, fixed: false },
    { local_date: '2026-12-16', tdee_kcal: 3200, kcal: 2400, floor_applied: false, cap_applied: true, fixed: false },
  ],
  ...sobre,
});

async function montar(b: NutritionWeeklyBalance) {
  root = createRoot(host);
  await act(async () => { root!.render(createElement(MantineProvider, { env: 'test' }, createElement(WeeklyBalanceTable, { balance: b }))); });
}
const norm = (t: string | null | undefined) => (t ?? '').replace(/\u00a0/g, ' ');
const dia = (d: string) => norm(host.querySelector(`[data-testid="weekly-balance-day-${d}"]`)?.textContent);

describe('WeeklyBalanceTable (#598)', () => {
  it('resumo: gasto médio, alvo médio, piso e teto (sem teto quando null) e limitações da API', async () => {
    await montar(balance());
    const resumo = norm(host.querySelector('[data-testid="weekly-balance-summary"]')?.textContent);
    expect(resumo).toContain('Gasto médio dos dias em aberto: 2.500 kcal');
    expect(resumo).toContain('Alvo médio: 2.000 kcal');
    expect(resumo).toContain('Piso: 1.600 kcal');
    expect(resumo).toContain('Teto: sem teto');
    expect(host.querySelector('[data-testid="weekly-balance-limitation"]')?.textContent).toBe('Limitação pronta da API.');
  });

  it('sem o rótulo da API: fallback neutro; limitações novas aparecem pelo label da API', async () => {
    await montar(balance({
      mean_expenditure_label: undefined,
      limitations: [{ code: 'weekly_balance_no_forecast', label: 'Sem previsão (API).' }, { code: 'weekly_balance_unavailable', label: 'Indisponível (API).' }],
    }));
    expect(norm(host.querySelector('[data-testid="weekly-balance-summary"]')?.textContent)).toContain('Gasto: 2.500 kcal');
    expect([...host.querySelectorAll('[data-testid="weekly-balance-limitation"]')].map((e) => e.textContent)).toEqual(['Sem previsão (API).', 'Indisponível (API).']);
  });

  it('uma linha por dia com data, gasto, alvo e os marcadores de piso, teto e dia fechado', async () => {
    await montar(balance());
    expect(host.querySelectorAll('[data-testid^="weekly-balance-day-"]').length).toBe(3);
    expect(dia('2026-12-14')).toContain('14/12/2026');
    expect(dia('2026-12-14')).toContain('2.400 kcal');
    expect(dia('2026-12-14')).toContain('1.950 kcal');
    expect(dia('2026-12-14')).toContain('Já fechado');
    expect(dia('2026-12-15')).toContain('Piso aplicado');
    expect(dia('2026-12-15')).not.toContain('Já fechado');
    expect(dia('2026-12-16')).toContain('Teto aplicado');
  });

  it('sem limitações nem marcadores: nada extra', async () => {
    await montar(balance({ limitations: [], cap_kcal: 3000, days: [{ local_date: '2026-12-14', tdee_kcal: 2400, kcal: 2000, floor_applied: false, cap_applied: false, fixed: false }] }));
    expect(host.querySelector('[data-testid="weekly-balance-limitation"]')).toBeNull();
    expect(norm(host.querySelector('[data-testid="weekly-balance-summary"]')?.textContent)).toContain('Teto: 3.000 kcal');
    expect(dia('2026-12-14')).not.toMatch(/aplicado|fechado/);
  });

  it('rotula a coluna com o estágio do número (#610)', async () => {
    await montar(balance());
    expect(host.textContent).toContain('Alvo após o equilíbrio, antes do ciclo de carboidratos');
  });
});

describe('WeeklyBalanceTable: fase fixa (#623)', () => {
  it('marca o dia de fase de manutenção e mostra o bloco de déficit', async () => {
    await montar(balance({
      prescribed_weekly_deficit_kcal: 3850, target_weekly_deficit_kcal: 3700,
      days: [{ local_date: '2026-12-21', tdee_kcal: 2500, kcal: 2500, floor_applied: false, cap_applied: false, fixed: false, phase_fixed: true }],
    }));
    expect(dia('2026-12-21')).toContain('Fase de manutenção');
    expect(host.querySelector('[data-testid="weekly-deficit-summary"]')).not.toBeNull();
  });
});
