// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { createElement, act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import * as sug from '@/lib/nutrition-plan-suggestion';
import { PlanSuggestionPanel } from './PlanSuggestionPanel';

vi.mock('@/lib/nutrition-plan-suggestion', async (orig) => {
  const real = await orig<typeof import('@/lib/nutrition-plan-suggestion')>();
  return { ...real, fetchPlanSuggestionUsage: vi.fn(), requestPlanSuggestion: vi.fn(), previewPlanDraft: vi.fn() };
});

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
  vi.clearAllMocks();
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

const ALVO = {
  kcal: 2400,
  kcal_delta: -300,
  protein_g: 160,
  carbs_g: 250,
  fat_g: 70,
  fiber_g: 30,
  protein_per_meal_g: 40,
  training_known: true,
  bmr: { kcal: 1700, formula: 'mifflin', requested_formula: 'mifflin', ffm_kg: null },
  scale_comparison: null,
  training: { kcal: 400, kcal_nature: 'reported', nature: null, quality: null },
  kcal_target: { kcal: 2400, delta_kcal: -300, rate_applied: null, clamped_by: [] },
  tdee: { kcal: 2700, mode: 'explicit_training', activity_factor: 1.4, bmr_kcal: 1700, training_kcal: 400 },
};

async function fluxo(preview: Record<string, unknown>) {
  vi.mocked(sug.fetchPlanSuggestionUsage).mockResolvedValue({ allowed: true, remaining: 3, limit: 5 } as never);
  vi.mocked(sug.requestPlanSuggestion).mockResolvedValue({ fields: {}, reasons: [], changes: [] } as never);
  vi.mocked(sug.previewPlanDraft).mockResolvedValue({ target: ALVO, blocking: [], warnings: [], ...preview } as never);
  root = createRoot(host);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  await act(async () => {
    root!.render(
      createElement(
        QueryClientProvider,
        { client },
        createElement(
          MantineProvider,
          { env: 'test' },
          createElement(PlanSuggestionPanel, {
            userId: null,
            current: {} as never,
            draft: { strategy: 'x' } as never,
            onApply: vi.fn(),
            onUndo: vi.fn(),
            onKeep: vi.fn(),
            onPendingChange: vi.fn(),
          }),
        ),
      ),
    );
  });
  await act(async () => {
    (host.querySelector('button') as HTMLElement).click();
  });
  // Espera o atraso da prévia (500 ms) e a resposta.
  await vi.waitFor(() => expect(sug.previewPlanDraft).toHaveBeenCalled(), { timeout: 3000 });
}

describe('PlanSuggestionPanel: texto de uso da prévia', () => {
  it('repassa adjustment_usage_label da prévia ao card e o exibe', async () => {
    await fluxo({ adjustment_usage_label: 'Simulação: ainda não está em uso' });
    expect(vi.mocked(sug.previewPlanDraft)).toHaveBeenCalled();
    await vi.waitFor(() =>
      expect(host.querySelector('[data-testid="plano-uso-adaptativo"]')?.textContent).toBe('Simulação: ainda não está em uso'),
    );
  });

  it('sem o campo na prévia: nenhum selo de uso', async () => {
    await fluxo({});
    await vi.waitFor(() => expect(host.textContent).toContain('Alvo calórico')); // card renderizado antes de afirmar a ausência
    expect(host.querySelector('[data-testid="plano-uso-adaptativo"]')).toBeNull();
  });
});
