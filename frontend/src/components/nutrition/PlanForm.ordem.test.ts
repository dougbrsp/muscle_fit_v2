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

// Editor do plano (#595): ordem dos campos e seções condicionais logo abaixo do controle que as aciona.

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
// Modo clássico que aceita o equilíbrio semanal (mostra fator de atividade e nível).
const MODO: string = W.tdee_modes.find((m: string) => m !== 'neat_steps' && m !== 'adaptive_balance' && m !== 'auto_intervals') ?? W.tdee_modes[0];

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

const rotulos = () => Array.from(host.querySelectorAll('label, .mantine-InputWrapper-label')).map((l) => (l.textContent ?? '').replace(/\s*\*$/, ''));
// Posição de cada prefixo na ordem renderizada (-1 = ausente).
const posicoes = (...prefixos: string[]) => {
  const r = rotulos();
  return prefixos.map((p) => r.findIndex((t) => t.startsWith(p)));
};
function emOrdem(...prefixos: string[]) {
  const pos = posicoes(...prefixos);
  expect(pos.every((p) => p >= 0), `ausente: ${JSON.stringify(prefixos.filter((_, i) => pos[i] < 0))}`).toBe(true);
  expect([...pos].sort((a, b) => a - b), `ordem: ${rotulos().join(' | ')}`).toEqual(pos);
}
const campo = (texto: string) => {
  const l = Array.from(host.querySelectorAll('label')).find((x) => x.textContent?.startsWith(texto));
  return l ? (document.getElementById(l.htmlFor) as HTMLInputElement | null) : null;
};
async function clicar(el: HTMLElement) {
  await act(async () => { el.click(); });
  await esperar(1);
}
async function escolher(rotuloCampo: string, opcao: string) {
  await clicar(campo(rotuloCampo)!);
  const o = Array.from(document.querySelectorAll('[role="option"]')).find((x) => x.textContent === opcao) as HTMLElement;
  await clicar(o);
}

describe('ordem do formulário do plano (#595)', () => {
  it('ritmo de perda: segue a ordem da issue, com cada seção logo abaixo do seu controle', async () => {
    await montar(plano({ cycle_days: { '0': 'high' } }));
    emOrdem(
      'Estratégia', 'Peso-alvo', '% de gordura alvo', 'Fator de atividade', 'Fator (número)',
      'Fórmula da TMB', 'Gasto do treino', 'Nível de atividade', 'Definir as gramas manualmente',
      'Como definir o déficit', 'Ritmo de perda', 'Unidade da gordura', 'Gordura (% das kcal)', 'Proteína (g/kg)',
      'Prioridade de macros', 'Equilibrar na semana', 'Piso diário', 'Teto diário', 'Dias de mais e menos gasto',
      'Protocolo de pausa', 'Dias de refeed', 'Refeições por dia', 'Observações',
    );
    // Piso e teto vêm imediatamente após a chave; o protocolo de pausa, depois do bloco dos dias.
    const r = rotulos();
    expect(posicoes('Piso diário')[0]).toBe(posicoes('Equilibrar na semana')[0] + 1);
    expect(posicoes('Teto diário')[0]).toBe(posicoes('Piso diário')[0] + 1);
    expect(r.findIndex((t) => t.startsWith('Protocolo de pausa'))).toBeGreaterThan(posicoes('Dias de mais e menos gasto')[0]);
  });

  it('gramas manuais abrem logo abaixo da chave, antes do déficit', async () => {
    await montar(plano({ manual_targets: { protein_g: 150, carb_g: 200, fat_g: 60, training_mode: 'add_training' } }));
    emOrdem('Definir as gramas manualmente', 'Gramas manuais e treino', 'Proteína (g)', 'Carboidrato (g)', 'Gordura (g)', 'Como definir o déficit');
  });

  it('percentual do gasto: direção, % e gordura em g/kg vêm logo abaixo do seletor do déficit', async () => {
    await montar(plano({}));
    await escolher('Como definir o déficit', 'Percentual do gasto');
    emOrdem('Definir as gramas manualmente', 'Como definir o déficit', 'Déficit (% do gasto)', 'Gordura (g/kg)', 'Prioridade de macros');
    expect(host.querySelector('[data-testid="ajuste-direcao"]')).not.toBeNull();
  });

  it('NEAT: campos do modo logo abaixo da linha do gasto', async () => {
    await montar(plano({ tdee_mode: motorConstants.nutrition.neat_tdee_mode ?? 'neat' }));
    emOrdem('Fórmula da TMB', 'Gasto do treino', 'kcal por passo', 'Definir as gramas manualmente');
  });

  it('adaptativo: Calorias do relógio logo abaixo da linha do gasto', async () => {
    await montar(plano({ tdee_mode: 'adaptive_balance' }));
    emOrdem('Fórmula da TMB', 'Gasto do treino', 'Calorias do relógio', 'Definir as gramas manualmente');
  });

  it('automático: Rotina fora do exercício logo abaixo da linha do gasto', async () => {
    await montar(plano({ tdee_mode: 'auto_intervals' }));
    emOrdem('Fórmula da TMB', 'Gasto do treino', 'Rotina fora do exercício', 'Definir as gramas manualmente');
  });

  it('superávit: Nível avançado logo após a Estratégia, e o campo Superávit', async () => {
    await montar(plano({ strategy: 'bulking', advanced: true }));
    expect(posicoes('Nível avançado')[0]).toBe(posicoes('Estratégia')[0] + 1);
    emOrdem('Estratégia', 'Nível avançado', 'Superávit');
  });
});
