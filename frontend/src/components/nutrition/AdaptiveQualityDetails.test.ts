// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core';
import { createElement, act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest';
import { adaptiveLabel, type AdaptiveEnergyState } from '@/lib/nutrition-dashboard';
import { AdaptiveQualityDetails } from './AdaptiveQualityDetails';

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

async function montar(state: AdaptiveEnergyState) {
  root = createRoot(host);
  await act(async () => {
    root!.render(createElement(MantineProvider, { env: 'test' }, createElement(AdaptiveQualityDetails, { state })));
  });
}

const sel = (id: string) => host.querySelector(`[data-testid="${id}"]`);
const texto = (id: string) => (sel(id)?.textContent ?? '').replace(/ /g, ' ');

const COMPLETO: AdaptiveEnergyState = {
  confidence_level: 'low',
  window_selection_reason: 'extended_low_sampling',
  quality_reasons: ['quality_weighin_gap', 'quality_intake_coverage'],
  observed_uncertainty_kcal: 180,
  max_weighin_gap_days: 5,
  estimate_age_days: 3,
  plan_events: [{ date: '2026-11-10', kind: 'strategy_change' }],
  event_steps_kg: [
    { date: '2026-11-10', kg: -0.8 },
    { date: '2026-11-12', kg: null },
  ],
  phase_excluded_days: ['2026-11-15', '2026-11-16'],
};

describe('AdaptiveQualityDetails', () => {
  it('payload antigo (sem nenhum campo de qualidade): não renderiza', async () => {
    await montar({ confidence_level: 'medium', valid_days: 12, window_days: 21, quality_reasons: [], plan_events: [], phase_excluded_days: [] });
    expect(sel('adaptativo-qualidade-toggle')).toBeNull();
    expect(host.textContent).not.toContain('Por que essa confiança?');
  });

  it('recolhido por padrão, com o botão acessível ligado ao painel', async () => {
    await montar(COMPLETO);
    const botao = sel('adaptativo-qualidade-toggle') as HTMLElement;
    expect(botao.textContent).toBe('Por que essa confiança?');
    expect(botao.getAttribute('aria-expanded')).toBe('false');
    const painel = document.getElementById(botao.getAttribute('aria-controls') ?? '');
    expect(painel?.hasAttribute('hidden')).toBe(true);
    expect(sel('adaptativo-qualidade')).toBeNull();
    await act(async () => {
      botao.click();
    });
    expect(botao.getAttribute('aria-expanded')).toBe('true');
    expect(painel?.hasAttribute('hidden')).toBe(false);
  });

  it('aberto: motivos na ordem do motor com o rótulo do backend, incerteza, lacuna, idade, eventos, degrau e fases', async () => {
    await montar(COMPLETO);
    await act(async () => {
      (sel('adaptativo-qualidade-toggle') as HTMLElement).click();
    });
    const motivos = Array.from(host.querySelectorAll('[data-testid="adaptativo-qualidade-motivo"]')).map((n) => n.textContent);
    expect(motivos).toEqual([adaptiveLabel('quality_component', 'quality_weighin_gap'), adaptiveLabel('quality_component', 'quality_intake_coverage')]);
    expect(texto('adaptativo-qualidade-janela')).toBe(`Janela usada: ${adaptiveLabel('window_selection_reason', 'extended_low_sampling')}`);
    expect(texto('adaptativo-qualidade-incerteza')).toBe('Incerteza do gasto observado: ± 180 kcal');
    expect(texto('adaptativo-qualidade-lacuna')).toBe('Maior intervalo sem pesagem: 5 dia(s)');
    expect(texto('adaptativo-qualidade-idade')).toBe('Idade da estimativa: 3 dia(s)');
    expect(texto('adaptativo-qualidade-evento')).toContain(adaptiveLabel('plan_event_kind', 'strategy_change'));
    // Degrau não estimado (kg null) não aparece.
    expect(host.querySelectorAll('[data-testid="adaptativo-qualidade-degrau"]')).toHaveLength(1);
    expect(texto('adaptativo-qualidade-degrau')).toContain('-0,8 kg');
    expect(texto('adaptativo-qualidade-fases')).toContain('15/11');
    expect(texto('adaptativo-qualidade-fases')).toContain('16/11');
  });

  it('só um campo (idade da estimativa 0): aparece, sem as linhas ausentes', async () => {
    await montar({ estimate_age_days: 0 });
    await act(async () => {
      (sel('adaptativo-qualidade-toggle') as HTMLElement).click();
    });
    expect(texto('adaptativo-qualidade-idade')).toBe('Idade da estimativa: 0 dia(s)');
    expect(sel('adaptativo-qualidade-motivo')).toBeNull();
    expect(sel('adaptativo-qualidade-incerteza')).toBeNull();
    expect(sel('adaptativo-qualidade-fases')).toBeNull();
  });
});
