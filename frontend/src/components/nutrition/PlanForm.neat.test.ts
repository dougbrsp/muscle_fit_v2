// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { createElement, act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import motorConstants from '@/lib/motor-constants.generated.json';
import { formatDateBR } from '@/lib/physical-indicators-types';
import { KCAL_PER_STEP_RANGE_MESSAGE, NEAT_STEPS_SOURCE_HINT } from '@/lib/nutrition-plan-form';
import type { NutritionPlan } from '@/lib/nutrition-types';
import { PlanForm } from './PlanForm';

// Editor do plano (#591): modo NEAT por passos. kcal por passo com faixa do espelho; composição, rótulos e avisos
// vêm prontos da prévia da API (`POST /nutrition/plan-preview`); a tela não faz conta.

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
const K = N.kcal_per_step_input;
const NEAT = N.neat_tdee_mode;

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


const previaNeat = (sobre: Record<string, unknown> = {}) => ({
  limitations: [],
  target: {
    limitations: [],
    kcal: 2100,
    kcal_delta: -400,
    tdee: {
      mode: NEAT,
      activity_factor: null,
      neat: { steps: 8000, steps_source: 'day', steps_last_date: null, kcal_per_step: 0.03, kcal_per_step_source: 'informed', kcal_per_step_nature: 'net', neat_kcal: 240, activity_parcels: [] },
      neat_label: '8.000 passos (do dia) × 0,0300 kcal/passo (informado, líquido, acima do repouso) = 240 kcal',
    },
    tdee_breakdown: { parts: [{ code: 'base', label: 'TMB', kcal: 1800 }, { code: 'neat', label: 'Passos (NEAT)', kcal: 240 }], notes: [], total_kcal: 2500 },
  },
  ...sobre,
});

describe('PlanForm: modo NEAT por passos (#591)', { timeout: 20_000 }, () => {
  it('plano NEAT esconde o fator e envia kcal_per_step null (padrão) e activity_factor null', async () => {
    updatePlan.mockResolvedValue({ ...plano({ tdee_mode: NEAT }), warnings: [] });
    previewDraft.mockResolvedValue(previaNeat());
    await montar(plano({ tdee_mode: NEAT, kcal_per_step: null }));
    expect(sel('fator-atividade')).toBeNull();
    expect(sel('neat-passos')).not.toBeNull();
    expect(campo('kcal por passo')!.value).toBe('');
    await salvar();
    const corpo = updatePlan.mock.calls[0][1];
    expect(corpo).toMatchObject({ tdee_mode: NEAT, kcal_per_step: null, activity_factor: null });
  });

  it('ajustar o coeficiente recalcula a prévia; composição e alvo vêm da API; voltar ao padrão envia null', async () => {
    updatePlan.mockResolvedValue({ ...plano({ tdee_mode: NEAT }), warnings: [] });
    previewDraft.mockResolvedValue(previaNeat());
    await montar(plano({ tdee_mode: NEAT }));
    await digitar(campo('kcal por passo')!, '0,03');
    await esperar(30);
    expect(previewDraft.mock.calls.at(-1)![0].kcal_per_step).toBe(0.03);
    expect(sel('neat-rotulo')!.textContent).toContain('0,0300 kcal/passo (informado');
    expect(sel('gasto-composicao-linhas')!.textContent).toContain('Passos (NEAT)');
    expect(sel('neat-alvo')!.textContent).toMatch(/2\.100/);
    expect(sel('neat-alvo')!.textContent).toContain('-400');
    await salvar();
    expect(updatePlan.mock.calls[0][1].kcal_per_step).toBe(0.03);
    await clicar(sel('neat-coeficiente-padrao')!);
    expect(campo('kcal por passo')!.value).toBe('');
    await salvar();
    expect(updatePlan.mock.calls[1][1].kcal_per_step).toBeNull();
  });

  it('passos pela média: aviso com a janela do espelho e a data do último registro', async () => {
    const tdee = previaNeat().target.tdee;
    previewDraft.mockResolvedValue(previaNeat({
      target: { ...previaNeat().target, tdee: { ...tdee, neat: { ...tdee.neat, steps_source: 'avg7', steps_last_date: '2026-12-17' } } },
    }));
    await montar(plano({ tdee_mode: NEAT }));
    await esperar(30);
    expect(sel('neat-media')!.textContent).toBe(
      `NEAT pela média dos últimos ${N.neat_steps_avg_window_days} dias registrados (último registro em ${formatDateBR('2026-12-17')})`,
    );
  });

  it('sem passos: mostra o rótulo da API e de onde os passos virão', async () => {
    previewDraft.mockResolvedValue({ limitations: [{ code: 'neat_steps_missing', label: 'Modo NEAT sem passos.' }], target: { limitations: [], tdee: { mode: NEAT, kcal: null, neat_label: '0,0300 kcal/passo (padrão por peso e altura, líquido)', neat: { steps: null, steps_source: null, steps_last_date: null, kcal_per_step: 0.03, kcal_per_step_source: 'default', kcal_per_step_nature: 'net', neat_kcal: null, activity_parcels: [] } } } });
    await montar(plano({ tdee_mode: NEAT }));
    await esperar(30);
    expect(sel('neat-sem-passos')!.textContent).toBe(`Modo NEAT sem passos. ${NEAT_STEPS_SOURCE_HINT}`);
    expect(sel('neat-rotulo')!.textContent).toContain('0,0300 kcal/passo (padrão');
    expect(sel('neat-alvo')).toBeNull();
  });

  it('fora da faixa do espelho: mensagem do dono e Salvar bloqueado; vazio vale', async () => {
    await montar(plano({ tdee_mode: NEAT }));
    await digitar(campo('kcal por passo')!, String(K.max * 2).replace('.', ','));
    await esperar(1);
    expect(host.textContent).toContain(KCAL_PER_STEP_RANGE_MESSAGE);
    expect(botaoSalvar().getAttribute('aria-disabled')).toBe('true');
    await clicar(sel('neat-coeficiente-padrao')!);
    expect(botaoSalvar().getAttribute('aria-disabled')).not.toBe('true');
  });

  it('alternar entre os modos não perde o rascunho; fora do NEAT o corpo não leva kcal_per_step', async () => {
    updatePlan.mockResolvedValue({ ...plano({}), warnings: [] });
    previewDraft.mockResolvedValue(previaNeat());
    await montar(plano({}));
    await digitar(campo('Proteína')!, '2,2');
    await escolher('Gasto do treino', N.tdee_mode_labels.neat_steps);
    expect(sel('fator-atividade')).toBeNull();
    await digitar(campo('kcal por passo')!, '0,03');
    await escolher('Gasto do treino', N.tdee_mode_labels[N.default_tdee_mode as keyof typeof N.tdee_mode_labels]);
    expect(sel('fator-atividade')).not.toBeNull();
    await salvar();
    expect(updatePlan.mock.calls[0][1]).not.toHaveProperty('kcal_per_step');
    expect(updatePlan.mock.calls[0][1].protein_g_per_kg).toBe(2.2);
    await escolher('Gasto do treino', N.tdee_mode_labels.neat_steps);
    expect(campo('kcal por passo')!.value).toBe('0,03');
  });
});
