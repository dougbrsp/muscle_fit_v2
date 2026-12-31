// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { createElement, act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import motorConstants from '@/lib/motor-constants.generated.json';
import { ApiError } from '@/lib/api';
import type { NutritionPlan } from '@/lib/nutrition-types';
import { PlanForm } from './PlanForm';

// Editor do plano (#598): chave "Equilibrar na semana", piso e teto; faixas e padrão vêm do espelho.

const updatePlan = vi.hoisted(() => vi.fn());
const createPlan = vi.hoisted(() => vi.fn());
const previewDraft = vi.hoisted(() => vi.fn());
vi.mock('@/lib/nutrition-api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/lib/nutrition-api')>()),
  updateNutritionPlan: updatePlan,
  createNutritionPlan: createPlan,
  planPreviewQuery: (plan: { id: number }) => ({ queryKey: ['previa-teste', plan.id], queryFn: () => new Promise(() => {}) }),
}));
vi.mock('@/lib/nutrition-plan-suggestion', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/lib/nutrition-plan-suggestion')>()),
  previewPlanDraft: previewDraft,
  fetchPlanSuggestionUsage: () => new Promise(() => {}),
}));

const N = motorConstants.nutrition;
const W = motorConstants.nutrition.weekly_balance;
const MODO: string = W.tdee_modes[0];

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
  class RO {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
  (globalThis as { ResizeObserver?: unknown }).ResizeObserver ||= RO;
  window.HTMLElement.prototype.scrollIntoView ||= () => {};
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
  vi.clearAllMocks();
});

const esperar = async (vezes = 3) => {
  for (let i = 0; i < vezes; i++) await act(async () => { await new Promise((r) => setTimeout(r, 25)); });
};

function plano(sobre: Record<string, unknown>): NutritionPlan {
  return {
    id: 7,
    user_id: 1,
    state: 'draft',
    status: 'draft',
    strategy: 'cutting',
    advanced: false,
    protein_g_per_kg: 2,
    protein_basis: 'lean',
    fat_kcal_share: 0.25,
    weekly_rate_share: 0.005,
    surplus_share: null,
    carb_min_g_per_kg: null,
    bmr_formula: N.default_bmr_formula,
    tdee_mode: N.default_tdee_mode,
    activity_level: null,
    activity_factor: null,
    meals_per_day: null,
    goal_body_fat_percent: null,
    goal_weight_kg: null,
    macro_priority: N.default_macro_priority,
    manual_targets: null,
    cycle_days: null,
    notes: null,
    updated_at: 't',
    ...sobre,
  } as unknown as NutritionPlan;
}

async function montar(plan: NutritionPlan | null) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  root = createRoot(host);
  await act(async () => {
    root!.render(
      createElement(
        QueryClientProvider,
        { client },
        createElement(MantineProvider, { env: 'test' }, createElement(PlanForm, { userId: null, plan, onSaved: vi.fn(), onCancel: vi.fn() })),
      ),
    );
  });
  await esperar();
}

const sel = (id: string) => host.querySelector(`[data-testid="${id}"]`) as HTMLElement | null;
const campo = (texto: string) => {
  const l = Array.from(host.querySelectorAll('label')).find((x) => x.textContent?.startsWith(texto));
  return l ? (document.getElementById(l.htmlFor) as HTMLInputElement | null) : null;
};
const botaoSalvar = () => Array.from(host.querySelectorAll('button')).find((b) => b.textContent === 'Salvar rascunho') as HTMLButtonElement;
async function clicar(el: HTMLElement) {
  await act(async () => { el.click(); });
  await esperar(1);
}
async function escolher(rotuloCampo: string, opcao: string) {
  await clicar(campo(rotuloCampo)!);
  const o = Array.from(document.querySelectorAll('[role="option"]')).find((x) => x.textContent === opcao) as HTMLElement;
  await clicar(o);
}
const digitar = async (el: HTMLInputElement, valor: string) => {
  await act(async () => {
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!;
    setter.call(el, valor);
    el.dispatchEvent(new Event('input', { bubbles: true }));
  });
};
async function salvar() {
  await clicar(botaoSalvar());
  await esperar();
}



const fora = () => N.tdee_modes.find((m: string) => !(W.tdee_modes as string[]).includes(m));

describe('PlanForm: equilíbrio semanal (#598)', { timeout: 20_000 }, () => {
  it('rascunho novo: chave ligada pelo padrão do espelho, com piso e teto vazios (TMB / sem teto) (faixas do espelho só no 422 da API)', async () => {
    createPlan.mockResolvedValue({ ...plano({}), warnings: [] });
    previewDraft.mockResolvedValue({ limitations: [], target: { limitations: [] } });
    await montar(null);
    await escolher('Estratégia', (N.strategy_labels as Record<string, string>).maintenance);
    await escolher('Gasto do treino', (N.tdee_mode_labels as Record<string, string>)[MODO]);
    expect(sel('equilibrio-chave') as HTMLInputElement | null).not.toBeNull();
    expect((sel('equilibrio-chave') as HTMLInputElement).checked).toBe(W.default_for_new_draft);
    const piso = sel('equilibrio-piso') as HTMLInputElement;
    const teto = sel('equilibrio-teto') as HTMLInputElement;
    expect(piso.placeholder).toBe('TMB');
    expect(teto.placeholder).toBe('sem teto');
    expect(piso.value).toBe('');
  });

  it('modo fora do espelho: sem a chave e o corpo não leva as chaves do equilíbrio', async () => {
    const modoFora = fora();
    if (!modoFora) return;
    updatePlan.mockResolvedValue({ ...plano({ tdee_mode: modoFora }), warnings: [] });
    await montar(plano({ tdee_mode: modoFora }));
    expect(sel('equilibrio-semanal')).toBeNull();
    await salvar();
    expect(updatePlan.mock.calls[0][1]).not.toHaveProperty('weekly_balance');
  });

  it('plano gravado: carrega chave, piso e teto; desligar e religar preserva os valores e os outros campos; o corpo leva os três', async () => {
    updatePlan.mockResolvedValue({ ...plano({ tdee_mode: MODO }), warnings: [] });
    await montar(plano({ tdee_mode: MODO, notes: 'minha nota', protein_g_per_kg: 2.2, weekly_balance: true, weekly_balance_floor_kcal: 1600, weekly_balance_cap_kcal: 3000 }));
    expect((sel('equilibrio-piso') as HTMLInputElement).value).toBe('1600');
    expect((sel('equilibrio-teto') as HTMLInputElement).value).toBe('3000');
    await clicar(sel('equilibrio-chave')!);
    expect(sel('equilibrio-piso')).toBeNull();
    await salvar();
    expect(updatePlan.mock.calls[0][1]).toMatchObject({ weekly_balance: false, weekly_balance_floor_kcal: 1600, weekly_balance_cap_kcal: 3000, notes: 'minha nota', protein_g_per_kg: 2.2 });
    await clicar(sel('equilibrio-chave')!);
    expect((sel('equilibrio-piso') as HTMLInputElement).value).toBe('1600');
    await salvar();
    expect(updatePlan.mock.calls[1][1]).toMatchObject({ weekly_balance: true, weekly_balance_floor_kcal: 1600, weekly_balance_cap_kcal: 3000, notes: 'minha nota' });
  });

  it('plano gravado sem a chave (publicado antigo): desligada', async () => {
    await montar(plano({ tdee_mode: MODO }));
    expect((sel('equilibrio-chave') as HTMLInputElement).checked).toBe(false);
  });

  it('422 de piso, de teto e de teto abaixo do piso: o rótulo da API aparece no campo certo', async () => {
    const itens = [
      { code: 'param_out_of_range:weekly_balance_floor_kcal', label: 'Piso fora da faixa (rótulo da API).' },
      { code: 'weekly_balance_cap_below_floor', label: 'Teto menor que o piso (rótulo da API).' },
    ];
    updatePlan.mockRejectedValue(new ApiError('Plano inválido.', 422, { error: 'invalid_plan', message: 'Plano inválido.', errors: itens }));
    await montar(plano({ tdee_mode: MODO, weekly_balance: true }));
    await salvar();
    const descrito = (el: HTMLInputElement) => (el.getAttribute('aria-describedby') ?? '').split(' ').map((id) => document.getElementById(id)?.textContent ?? '').join(' ');
    expect(descrito(sel('equilibrio-piso') as HTMLInputElement)).toContain('Piso fora da faixa (rótulo da API).');
    expect(descrito(sel('equilibrio-teto') as HTMLInputElement)).toContain('Teto menor que o piso (rótulo da API).');
  });
});
