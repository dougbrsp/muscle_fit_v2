// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { createElement, act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import motorConstants from '@/lib/motor-constants.generated.json';
import { ApiError } from '@/lib/api';
import type { NutritionPlan } from '@/lib/nutrition-types';
import { Linha, PlanForm } from './PlanForm';

// Editor do plano (#609): grade única, rolagem das seções condicionais e foco no primeiro campo inválido.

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
const W = motorConstants.nutrition.weekly_balance;
// Modo clássico que aceita o equilíbrio semanal (mostra fator de atividade e nível).
const MODO: string = W.tdee_modes.find((m: string) => m !== 'neat_steps' && m !== 'adaptive_balance' && m !== 'auto_intervals') ?? W.tdee_modes[0];

let rolar: ReturnType<typeof vi.fn>;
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
  
});

beforeEach(() => {
  rolar = vi.fn();
  window.HTMLElement.prototype.scrollIntoView = rolar as unknown as typeof window.HTMLElement.prototype.scrollIntoView;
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
    id: 7, user_id: 1, state: 'draft', status: 'draft', strategy: 'cutting', advanced: false,
    protein_g_per_kg: 2, protein_basis: 'lean', fat_kcal_share: 0.25, weekly_rate_share: 0.005, surplus_share: null,
    carb_min_g_per_kg: null, bmr_formula: N.default_bmr_formula, tdee_mode: MODO, activity_level: null,
    activity_factor: 1.5, meals_per_day: null, goal_body_fat_percent: null, goal_weight_kg: null,
    macro_priority: N.default_macro_priority, manual_targets: null, cycle_days: null, notes: null, updated_at: 't',
    weekly_balance: true, ...sobre,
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

const campo = (texto: string) => {
  const l = Array.from(host.querySelectorAll('label')).find((x) => x.textContent?.startsWith(texto));
  return l ? (document.getElementById(l.htmlFor) as HTMLInputElement | null) : null;
};
async function clicar(el: HTMLElement) {
  await act(async () => { el.click(); });
  await esperar(1);
}

describe('layout do formulário do plano (#609)', () => {
  it('abrir uma seção condicional rola suavemente até o primeiro campo novo; fechar não rola', async () => {
    await montar(plano({}));
    expect(rolar).not.toHaveBeenCalled();
    await clicar(campo('Definir as gramas manualmente')!);
    const alvo = campo('Gramas manuais e treino')!;
    expect(alvo).not.toBeNull();
    expect(rolar).toHaveBeenCalledTimes(1);
    expect(rolar.mock.instances[0]).toBe(alvo);
    expect(rolar).toHaveBeenCalledWith({ block: 'nearest', behavior: 'smooth' });
    await clicar(campo('Definir as gramas manualmente')!);
    expect(rolar).toHaveBeenCalledTimes(1);
  });

  it('salvar com o déficit vazio rola até o campo, foca e não envia', async () => {
    await montar(null);
    await clicar(campo('Estratégia')!);
    await clicar(Array.from(document.querySelectorAll('[role="option"]')).find((x) => x.textContent === 'Cutting') as HTMLElement);
    rolar.mockClear();
    const salvar = Array.from(host.querySelectorAll('button')).find((b) => b.textContent === 'Salvar rascunho') as HTMLButtonElement;
    await clicar(salvar);
    const deficit = host.querySelector('[data-testid="deficit-modo"]') as HTMLElement;
    expect(rolar.mock.instances).toContain(deficit);
    expect(document.activeElement).toBe(deficit);
    expect(host.textContent).toContain('Escolha como definir o déficit: percentual do gasto ou ritmo de perda');
    expect(createPlan).not.toHaveBeenCalled();
  });

  it('Linha: 1, 2 e 3 filhos viram colunas de 12, 6 e 4 (sm)', async () => {
    for (const [n, span] of [[1, 12], [2, 6], [3, 4]] as const) {
      const filhos = Array.from({ length: n }, (_, i) => createElement('div', { key: i }, `c${i}`));
      await act(async () => {
        root = createRoot(host);
        root.render(createElement(MantineProvider, { env: 'test' }, createElement(Linha, null, ...filhos)));
      });
      const cols = Array.from(host.querySelectorAll('.mantine-Grid-col')) as HTMLElement[];
      expect(cols).toHaveLength(n);
      // Em sm+ a base da coluna é span/12; abaixo disso, 100% (uma coluna).
      const base = host.innerHTML.match(/@media\(min-width: 48em\)\{\.__m__-r\w+\{--col-flex-grow:[^;]+;--col-flex-basis:([\d.]+)%/)!;
      expect(Number(base[1])).toBeCloseTo((span / 12) * 100, 2);
      await act(async () => { root!.unmount(); });
      root = null;
    }
  });

  const botaoSalvar = () => Array.from(host.querySelectorAll('button')).find((b) => b.textContent === 'Salvar rascunho') as HTMLButtonElement;
  const digitar = async (el: HTMLInputElement, valor: string) => {
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(el, valor);
      el.dispatchEvent(new Event('input', { bubbles: true }));
    });
  };

  it('salvar com o fator fora da faixa foca o campo e não envia; segundo clique também', async () => {
    await montar(plano({ weekly_rate_share: 0.005 }));
    const fator = campo('Fator (número)')!;
    await digitar(fator, String(F.max + 1).replace('.', ','));
    await clicar(botaoSalvar());
    await clicar(botaoSalvar());
    expect(document.activeElement).toBe(campo('Fator (número)'));
    expect(createPlan).not.toHaveBeenCalled();
    expect(updatePlan).not.toHaveBeenCalled();
  });

  it('salvar com g/kg vazio foca o campo e não envia', async () => {
    await montar(plano({ weekly_rate_share: 0.005 }));
    const sel = campo('Unidade da gordura')!;
    await clicar(sel);
    await clicar(Array.from(document.querySelectorAll('[role="option"]')).find((x) => x.textContent === 'g/kg') as HTMLElement);
    await clicar(botaoSalvar());
    expect(document.activeElement).toBe(campo('Gordura (g/kg)'));
    expect(createPlan).not.toHaveBeenCalled();
    expect(updatePlan).not.toHaveBeenCalled();
  });

  it('o primeiro campo rolado pela seção aberta não é o rádio oculto do equilíbrio', async () => {
    await montar(plano({}));
    await clicar(campo('Definir as gramas manualmente')!);
    const alvo = rolar.mock.instances[0] as HTMLElement;
    expect(alvo.getAttribute('type')).not.toBe('radio');
  });
});
