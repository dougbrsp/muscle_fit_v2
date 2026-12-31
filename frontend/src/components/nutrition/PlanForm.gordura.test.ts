// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { createElement, act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '@/lib/api';
import motorConstants from '@/lib/motor-constants.generated.json';
import type { NutritionPlan } from '@/lib/nutrition-types';
import { PlanForm } from './PlanForm';

// Gordura em g/kg em todos os modos com o campo de gordura (#450): seletor de unidade, casas do espelho, payload,
// reabrir preservando a unidade e incompatibilidades visíveis. Nenhuma conta na tela.

const updatePlan = vi.hoisted(() => vi.fn());
const createPlan = vi.hoisted(() => vi.fn());
vi.mock('@/lib/nutrition-api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/lib/nutrition-api')>()),
  updateNutritionPlan: updatePlan,
  createNutritionPlan: createPlan,
  // A prévia do rascunho salvo não é o assunto aqui: fica pendente.
  planPreviewQuery: (plan: { id: number }) => ({ queryKey: ['previa-teste', plan.id], queryFn: () => new Promise(() => {}) }),
}));
vi.mock('@/lib/nutrition-plan-suggestion', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/lib/nutrition-plan-suggestion')>()),
  fetchPlanSuggestionUsage: () => new Promise(() => {}),
}));

const N = motorConstants.nutrition;
const FG = N.form_ranges.fat_g_per_kg;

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
  (globalThis as { ResizeObserver?: unknown }).ResizeObserver ||= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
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
    weekly_rate_share: null,
    surplus_share: null,
    carb_min_g_per_kg: null,
    bmr_formula: N.default_bmr_formula,
    tdee_mode: N.default_tdee_mode,
    activity_level: null,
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

const rotulos = () => Array.from(host.querySelectorAll('label')).map((l) => l.textContent ?? '');
const temCampo = (texto: string) => rotulos().some((t) => t.startsWith(texto));
const campo = (texto: string) => {
  const l = Array.from(host.querySelectorAll('label')).find((x) => x.textContent?.startsWith(texto));
  return l ? (document.getElementById(l.htmlFor) as HTMLInputElement | null) : null;
};
const sel = (id: string) => host.querySelector(`[data-testid="${id}"]`) as HTMLElement | null;
async function clicar(el: HTMLElement) {
  await act(async () => { el.click(); });
  await esperar(1);
}
async function salvar() {
  const botao = Array.from(host.querySelectorAll('button')).find((b) => b.textContent === 'Salvar rascunho')!;
  await clicar(botao);
  await esperar();
}

// O modo de déficit é um Select: "marcado" = valor exibido igual ao rótulo.
const modoSelect = () => sel('deficit-modo') as HTMLInputElement;
const radioModo = (rotulo: string) => ({
  get checked() { return modoSelect().value === rotulo; },
  click: async () => {
    await clicar(modoSelect());
    const o = Array.from(document.querySelectorAll('[role="option"]')).find((x) => x.textContent === rotulo) as HTMLElement;
    await clicar(o);
  },
});


async function unidade(rotulo: string) {
  await clicar(sel('gordura-unidade')!);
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

describe('PlanForm: gordura em g/kg (#450)', () => {
  it('plano existente abre em % das kcal; trocar para g/kg mostra o campo com as casas do espelho', async () => {
    await montar(plano({ weekly_rate_share: 0.005 }));
    expect(temCampo('Gordura (% das kcal)')).toBe(true);
    expect(temCampo('Gordura (g/kg)')).toBe(false);
    await unidade('g/kg');
    expect(temCampo('Gordura (% das kcal)')).toBe(false);
    expect(temCampo('Gordura (g/kg)')).toBe(true);
    // Prioridade de macros fica travada com o motivo do espelho.
    expect(campo('Prioridade de macros')?.disabled).toBe(true);
    expect(host.textContent).toContain(FG.labels.fat_g_per_kg_with_macro_priority);
  });

  it('salvar em g/kg manda só manual_targets.fat_g_per_kg (valor digitado) e prioridade padrão; em % não manda', async () => {
    updatePlan.mockResolvedValue({ ...plano({}), warnings: [] });
    await montar(plano({ weekly_rate_share: 0.005, macro_priority: 'carb_first' }));
    await unidade('g/kg');
    await digitar(campo('Gordura (g/kg)')!, '0,85');
    await salvar();
    const corpo = updatePlan.mock.calls[0][1];
    expect(corpo.manual_targets).toEqual({ [FG.key]: 0.85 });
    expect(corpo.macro_priority).toBe(N.default_macro_priority);
    expect(corpo.manual_training_mode).toBeNull();
    await unidade('% das kcal');
    await salvar();
    expect(updatePlan.mock.calls[1][1].manual_targets).toBeNull();
  });

  it('reabre em g/kg com o valor salvo (qualquer estratégia, inclusive no ritmo de perda)', async () => {
    await montar(plano({ weekly_rate_share: 0.005, fat_g_per_kg: 0.8 }));
    expect(radioModo('Ritmo de perda').checked).toBe(true);
    expect(campo('Gordura (g/kg)')?.value).toBe('0,8');
    expect(temCampo('Gordura (% das kcal)')).toBe(false);
  });

  it('com gramas manuais a gordura em g/kg não vai no corpo e a tela avisa', async () => {
    updatePlan.mockResolvedValue({ ...plano({}), warnings: [] });
    await montar(plano({ fat_g_per_kg: 0.8, manual_targets: { protein_g: 150, carb_g: 200, fat_g: 60, training_mode: 'fixed' } }));
    expect(host.textContent).toContain(FG.labels.fat_g_per_kg_with_balance_or_manual_targets);
    await salvar();
    expect(updatePlan.mock.calls[0][1].manual_targets).toEqual({ protein_g: 150, carb_g: 200, fat_g: 60 });
  });

  it('g/kg com o campo vazio: erro no campo e Salvar bloqueado (não envia null)', async () => {
    await montar(plano({ weekly_rate_share: 0.005 }));
    await unidade('g/kg');
    const botao = () => Array.from(host.querySelectorAll('button')).find((b) => b.textContent === 'Salvar rascunho') as HTMLButtonElement;
    expect(botao().getAttribute('aria-disabled')).toBe('true');
    expect(host.textContent).toContain(FG.labels['param_out_of_range:fat_g_per_kg']);
    await digitar(campo('Gordura (g/kg)')!, '0,8');
    expect(botao().getAttribute('aria-disabled')).not.toBe('true');
    expect(updatePlan).not.toHaveBeenCalled();
  });

  it('bulking com g/kg: oculta o carbo mínimo e envia carb_min_g_per_kg null', async () => {
    updatePlan.mockResolvedValue({ ...plano({}), warnings: [] });
    await montar(plano({ strategy: 'bulking', surplus_share: 0.1, carb_min_g_per_kg: 3, fat_g_per_kg: 0.8 }));
    expect(temCampo('Carboidrato mínimo')).toBe(false);
    await salvar();
    expect(updatePlan.mock.calls[0][1].carb_min_g_per_kg).toBeNull();
    await unidade('% das kcal');
    expect(temCampo('Carboidrato mínimo')).toBe(true);
    await salvar();
    expect(updatePlan.mock.calls[1][1].carb_min_g_per_kg).toBe(3);
  });

  it('erro da API param_out_of_range:fat_g_per_kg aparece no campo', async () => {
    const code = 'param_out_of_range:fat_g_per_kg';
    updatePlan.mockRejectedValue(new ApiError('Plano inválido.', 400, { error: 'invalid_plan', message: 'Plano inválido.', errors: [{ code, label: FG.labels[code as keyof typeof FG.labels] }] }));
    await montar(plano({ fat_g_per_kg: 9 }));
    await salvar();
    expect(host.textContent).toContain(FG.labels[code as keyof typeof FG.labels]);
  });
});
