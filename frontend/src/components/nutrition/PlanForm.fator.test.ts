// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { createElement, act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '@/lib/api';
import motorConstants from '@/lib/motor-constants.generated.json';
import { ADAPTIVE_TDEE_MODE } from '@/lib/nutrition-dashboard';
import { ACTIVITY_FACTOR_RANGE_MESSAGE } from '@/lib/nutrition-plan-form';
import type { NutritionPlan } from '@/lib/nutrition-types';
import { PlanForm } from './PlanForm';

// Editor do plano (#587): o fator de atividade entra pela escala de nível ou como número (faixa do espelho). A base em
// kcal e o rótulo vêm prontos da prévia da API (`POST /nutrition/plan-preview`); a tela não faz conta.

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
const F = N.activity_factor_input;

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
async function modo(rotulo: 'Escala de nível' | 'Número') {
  await clicar(sel('fator-modo')!);
  const o = Array.from(document.querySelectorAll('[role="option"]')).find((x) => x.textContent === rotulo) as HTMLElement;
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

// Prazo maior: a suíte do PlanForm em paralelo deixa o jsdom lento (o teste da prévia espera o debounce).
describe('PlanForm: fator de atividade informado (#587)', { timeout: 20_000 }, () => {
  it('plano sem fator abre na escala e envia activity_factor null', async () => {
    updatePlan.mockResolvedValue({ ...plano({}), warnings: [] });
    await montar(plano({}));
    expect(sel('fator-atividade')).not.toBeNull();
    expect(sel('fator-numero')).toBeNull();
    await salvar();
    expect(updatePlan.mock.calls[0][1]).toHaveProperty('activity_factor', null);
  });

  it('número: base e rótulo prontos da prévia, envia o número; voltar à escala envia null sem perder o rascunho', async () => {
    updatePlan.mockResolvedValue({ ...plano({}), warnings: [] });
    previewDraft.mockResolvedValue({ target: { tdee: { base_kcal: 2235, activity_factor_label: 'fator 1,11 (informado)' } } });
    await montar(plano({}));
    await digitar(campo('Proteína')!, '2,2');
    await modo('Número');
    await digitar(campo('Fator (número)')!, '1,11');
    await esperar(30);
    expect(previewDraft).toHaveBeenCalled();
    expect(previewDraft.mock.calls.at(-1)![0].activity_factor).toBe(1.11);
    expect(sel('fator-base')!.textContent).toContain('fator 1,11 (informado)');
    expect(sel('fator-base')!.textContent).toMatch(/2\.235/);
    await salvar();
    expect(updatePlan.mock.calls[0][1].activity_factor).toBe(1.11);
    expect(updatePlan.mock.calls[0][1].protein_g_per_kg).toBe(2.2);

    await modo('Escala de nível');
    expect(sel('fator-numero')).toBeNull();
    await salvar();
    expect(updatePlan.mock.calls[1][1].activity_factor).toBeNull();
    expect(updatePlan.mock.calls[1][1].protein_g_per_kg).toBe(2.2);
    // O número digitado fica guardado: voltar ao modo número o traz de volta.
    await modo('Número');
    expect(campo('Fator (número)')!.value).toBe('1,11');
  });

  it('fora da faixa ou vazio: mensagem clara e Salvar bloqueado', async () => {
    await montar(plano({}));
    await modo('Número');
    expect(host.textContent).toContain('Informe o fator de atividade.');
    expect(botaoSalvar().getAttribute('aria-disabled')).toBe('true');
    await digitar(campo('Fator (número)')!, String(F.max + 1).replace('.', ','));
    expect(host.textContent).toContain(ACTIVITY_FACTOR_RANGE_MESSAGE);
    expect(botaoSalvar().getAttribute('aria-disabled')).toBe('true');
    expect(updatePlan).not.toHaveBeenCalled();
  });

  it('422 do servidor aparece no campo', async () => {
    const msg = 'Fator de atividade deve ser um número entre 1,00 e 2,50, com no máximo duas casas decimais.';
    updatePlan.mockRejectedValue(new ApiError('422', 422, [{ loc: ['body', 'activity_factor'], msg: `Value error, ${msg}`, type: 'value_error' }]));
    previewDraft.mockReturnValue(new Promise(() => {}));
    await montar(plano({ activity_factor: 1.11 }));
    expect(campo('Fator (número)')!.value).toBe('1,11');
    await salvar();
    expect(host.textContent).toContain(msg);
  });

  it('adaptativo: sem o controle, e o corpo leva null', async () => {
    updatePlan.mockResolvedValue({ ...plano({}), warnings: [] });
    await montar(plano({ tdee_mode: ADAPTIVE_TDEE_MODE, activity_factor: null }));
    expect(sel('fator-atividade')).toBeNull();
    await salvar();
    expect(updatePlan.mock.calls[0][1]).toHaveProperty('activity_factor', null);
  });

  it('automático: avisa que o número vale para a rotina fora do exercício nos dias sincronizados', async () => {
    previewDraft.mockReturnValue(new Promise(() => {}));
    await montar(plano({ tdee_mode: N.auto_tdee_mode, activity_level: N.default_routine_level, activity_factor: 1.11 }));
    expect(sel('fator-numero')).not.toBeNull();
    expect(host.textContent).toContain('rotina fora do exercício nos dias sincronizados');
  });
});
