// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core';
import { createElement, act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeAll, describe, expect, it } from 'vitest';
import type { ProjectionCurves } from '@/lib/nutrition-dashboard';
import { ProjectionCurvesChart } from './ProjectionCurvesChart';

let root: Root | null = null;
beforeAll(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  window.matchMedia ||= ((q: string) => ({ matches: false, media: q, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {}, dispatchEvent: () => false })) as unknown as typeof window.matchMedia;
  (globalThis as { ResizeObserver?: unknown }).ResizeObserver ||= class { observe() {} unobserve() {} disconnect() {} };
});
afterEach(async () => {
  await act(async () => root?.unmount());
  root = null;
  document.body.innerHTML = '';
});

const base = { reason: null, weeks: 10, eta_date: '2027-03-01', points: [], reason_items: [] };
const curves: ProjectionCurves = {
  plan: { ...base, status: 'projected', weekly_rate_kg: -0.4, source_label: 'ritmo do plano: 0,5% do peso por semana' },
  observed: { ...base, status: 'projected', weekly_rate_kg: -0.2, source_label: 'ritmo da janela passada de 28 dias', warning_items: [{ code: 'execution_diverges', label: 'Execução diverge do plano' }] },
};

async function montar(extra: Record<string, unknown>) {
  const host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => {
    root!.render(createElement(MantineProvider, { env: 'test' }, createElement(ProjectionCurvesChart, { curves, points: [], goal: 75, ...extra })));
  });
}
const txt = (id: string) => (document.querySelector(`[data-testid="${id}"]`)?.textContent ?? '').replace(/ /g, ' ');

describe('ProjectionCurvesChart (#542)', () => {
  it('mostra peso de partida com origem, ritmo, rótulos de origem e avisos', async () => {
    await montar({ startWeightKg: 82.3, startWeightSource: 'last_weighing' });
    expect(txt('curva-peso-partida')).toContain('82,3 kg');
    expect(txt('curva-peso-partida')).toContain('última pesagem');
    expect(txt('curva-plano')).toContain('-0,4 kg/semana');
    expect(txt('curva-plano-origem')).toContain('ritmo do plano');
    expect(txt('curva-ritmo-origem')).toContain('janela passada de 28 dias');
    expect(txt('curva-ritmo-aviso')).toBe('Execução diverge do plano');
    expect(txt('curva-plano-explica')).toContain('come a meta');
  });
  it('ritmo real sem adaptativo: mostra o rótulo do período da tela vindo do backend', async () => {
    const observed = { ...curves.observed, source: { kind: 'screen_period' as const }, source_label: 'ritmo do período selecionado na tela', warning_items: [] };
    await montar({ curves: { ...curves, observed } });
    expect(txt('curva-ritmo-origem')).toBe('ritmo do período selecionado na tela');
    expect(document.querySelector('[data-testid="curva-ritmo-aviso"]')).toBeNull();
  });
  it('sem peso de partida (backend antigo): omite a linha', async () => {
    await montar({});
    expect(document.querySelector('[data-testid="curva-peso-partida"]')).toBeNull();
  });
});
