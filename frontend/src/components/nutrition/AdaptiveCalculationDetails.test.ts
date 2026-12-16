// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core';
import { createElement, act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest';
import type { AdaptiveEnergy } from '@/lib/nutrition-dashboard';
import { AdaptiveCalculationDetails } from './AdaptiveCalculationDetails';

let root: Root | null = null;
let host: HTMLElement;

beforeAll(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  window.matchMedia ||= ((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addListener() {},
    removeListener() {},
    addEventListener() {},
    removeEventListener() {},
    dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
});

beforeEach(() => {
  host = document.createElement('div');
  document.body.appendChild(host);
});

afterEach(async () => {
  await act(async () => {
    root?.unmount();
  });
  root = null;
  host.remove();
  document.body.innerHTML = '';
});

async function montar(energy: AdaptiveEnergy | null) {
  root = createRoot(host);
  await act(async () => {
    root!.render(createElement(MantineProvider, { env: 'test' }, createElement(AdaptiveCalculationDetails, { energy })));
  });
}

const sel = (id: string) => host.querySelector(`[data-testid="${id}"]`);
const texto = (id: string) => (sel(id)?.textContent ?? '').replace(/\u00a0/g, ' ');

const ENERGIA: AdaptiveEnergy = {
  available: true,
  applied: false,
  state: {
    observed_tdee: 2800,
    adaptive_tdee: 2750,
    bootstrap_mean_tdee: 2600,
    base_tdee: 2700,
    mix_weight: 0.6,
    confidence: 0.7,
    confidence_level: 'medium',
    window_days: 42,
    window_selection_reason: 'window_extended_low_sampling',
    weight_slope_kg_per_week: -0.4,
    weight_slope_kg_per_day: -0.057,
    observed_uncertainty_kcal: 150,
    quality_components: { quality_weighin_gap: 0.7, quality_intake_coverage: 1 },
    suspension_reasons: [{ code: 'complete_days_below_min', have: 5, need: 10 }],
    observed_terms: { intake_mean_kcal: 2300, intake_days: 20, energy_density_kcal_per_kg: 7700, slope_term_kcal: -500, slope_kg_per_week: -0.35, slope_kg_per_day: -0.05 },
  },
};

describe('AdaptiveCalculationDetails', () => {
  it('sem energia ou indisponível: estado vazio', async () => {
    await montar({ available: false, applied: false });
    expect(sel('calculo-vazio')).not.toBeNull();
    expect(sel('calculo-passos')).toBeNull();
  });

  it('mostra os números reais de cada passo, vindos do estado', async () => {
    await montar(ENERGIA);
    expect(texto('calculo-ingestao')).toContain('2.300 kcal');
    expect(texto('calculo-ingestao')).toContain('20 dia(s)');
    expect(texto('calculo-termo')).toContain('7.700 kcal/kg');
    expect(texto('calculo-termo')).toContain('-500 kcal');
    expect(texto('calculo-observado')).toContain('2.800 kcal');
    expect(texto('calculo-observado')).toContain('± 150 kcal');
    expect(texto('calculo-suavizado')).toContain('2.750 kcal');
    expect(texto('calculo-mistura')).toContain('60%');
    expect(texto('calculo-mistura')).toContain('2.600 kcal');
    expect(texto('calculo-mistura')).toContain('2.700 kcal');
    expect(texto('calculo-janela')).toContain('42 dias');
    expect(host.querySelectorAll('[data-testid="calculo-componente"]').length).toBe(2);
    expect(texto('calculo-suspensao')).toContain('5 de 10');
  });

  it('passo 2 usa a inclinação dos termos (não a do estado), mesmo em suspensão, e cita a janela', async () => {
    await montar(ENERGIA);
    const t = texto('calculo-termo');
    expect(t).toContain('-0,35 kg/semana');
    expect(t).toContain('-0,05 kg/dia');
    expect(t).not.toContain('-0,40');
    expect(t).toContain('janela do adaptativo (42 dias)');
  });

  it('dia antigo sem observed_terms mas com gasto observado: detalhe disponível depois', async () => {
    await montar({ available: true, applied: false, state: { ...ENERGIA.state, observed_terms: null, observed_tdee: 2800 } });
    expect(texto('calculo-ingestao')).toContain('próxima atualização');
    expect(texto('calculo-termo')).toContain('próxima atualização');
  });

  it('sem observed_terms: passos de ingestão e termo caem em "sem dado" e sem suspensão não há o passo 8', async () => {
    await montar({ available: true, applied: false, state: { ...ENERGIA.state, observed_terms: null, observed_tdee: null, suspension_reasons: [] } });
    expect(texto('calculo-ingestao')).toContain('sem dado');
    expect(texto('calculo-observado')).toContain('sem dado');
    expect(sel('calculo-passo-suspensao')).toBeNull();
  });
});

describe('AdaptiveCalculationDetails: meta média (#542)', () => {
  it('mostra a meta média e a janela vindas do backend; sem ela, omite o passo', async () => {
    root = createRoot(host);
    await act(async () => {
      root!.render(createElement(MantineProvider, { env: 'test' }, createElement(AdaptiveCalculationDetails, { energy: ENERGIA, averageTarget: { kcal: 2400, days_with_target: 25, window_days: 28 } })));
    });
    expect(texto('calculo-meta-media')).toContain('28 dias');
    expect(texto('calculo-meta-media')).toContain('25 dia(s) com meta');
    await act(async () => {
      root!.render(createElement(MantineProvider, { env: 'test' }, createElement(AdaptiveCalculationDetails, { energy: ENERGIA })));
    });
    expect(sel('calculo-passo-meta-media')).toBeNull();
  });
});
