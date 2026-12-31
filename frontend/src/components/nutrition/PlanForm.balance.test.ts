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

// Ajuste calórico percentual (#372) no formulário: campos por modo, teto do espelho por estratégia, erro por campo
// vindo da API, entrada decimal com vírgula e manutenção sem o modo. Nenhuma conta na tela.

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
const CB = N.form_ranges.calorie_balance;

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

const BALANCE = { calorie_balance: { share: 0.075, fat_g_per_kg: 0.8 } };

describe('PlanForm: ajuste calórico percentual', () => {
  it('reabre no modo com os valores (vírgula e casas do espelho) e troca os campos visíveis', async () => {
    await montar(plano(BALANCE));
    expect(radioModo('Percentual do gasto').checked).toBe(true);
    expect(campo('Déficit (% do gasto)')?.value).toBe('7,5%');
    expect(campo('Gordura (g/kg)')?.value).toBe('0,8');
    expect(temCampo('Proteína (g/kg)')).toBe(true);
    expect(temCampo('Gordura (% das kcal)')).toBe(false);
    expect(temCampo('Ritmo de perda (%')).toBe(false);
    expect(sel('ajuste-percentual-oculta')).not.toBeNull();
    expect(campo('Prioridade de macros')?.disabled).toBe(true);
    // A sugestão por IA fica oculta com o motivo.
    expect(sel('sugestao-indisponivel')).not.toBeNull();
    expect(Array.from(host.querySelectorAll('button')).some((b) => b.textContent === 'Sugerir com IA')).toBe(false);
  });

  it('o máximo do percentual vem do espelho por estratégia (déficit × superávit)', async () => {
    await montar(plano(BALANCE));
    const pct = (fracao: number) => (fracao * 100).toLocaleString('pt-BR');
    expect(host.textContent).toContain(`Máximo do motor: ${pct(CB.share_max.cutting)}%`);
    const superavit = Array.from(host.querySelectorAll('[data-testid="ajuste-direcao"] label')).find((l) => l.textContent === 'Superávit') as HTMLElement;
    await clicar(superavit);
    expect(temCampo('Superávit (% do gasto)')).toBe(true);
    expect(host.textContent).toContain(`Máximo do motor: ${pct(CB.share_max.bulking)}%`);
    // Superávit não traz o campo de superávit nem o carbo mínimo de volta; a faixa de aviso da gordura aparece.
    expect(temCampo('Carboidrato mínimo')).toBe(false);
    expect(host.textContent).toContain(`${CB.fat_g_per_kg_warning_range.bulking[0].toLocaleString('pt-BR')}–`);
    expect(campo('Superávit (% do gasto)')?.value).toBe('7,5%');
  });

  it('salvar manda manual_targets só com calorie_balance e omite o que o motor recusa', async () => {
    updatePlan.mockReturnValue(new Promise(() => {}));
    await montar(plano({ ...BALANCE, macro_priority: 'protein_first' }));
    await salvar();
    const corpo = updatePlan.mock.calls[0][1];
    expect(corpo.manual_targets).toEqual(BALANCE);
    expect(corpo).toMatchObject({ weekly_rate_share: null, surplus_share: null, carb_min_g_per_kg: null, manual_training_mode: null });
    expect(corpo.macro_priority).toBe(N.default_macro_priority);
  });

  it('erro da API por campo aparece no campo, com o rótulo do backend', async () => {
    const code = 'param_out_of_range:balance_share';
    const label = (CB.labels as Record<string, string>)[code];
    updatePlan.mockRejectedValue(new ApiError('Plano inválido.', 400, { error: 'invalid_plan', message: 'Plano inválido.', errors: [{ code, label }] }));
    await montar(plano(BALANCE));
    await salvar();
    const entrada = campo('Déficit (% do gasto)')!;
    expect(entrada.getAttribute('aria-invalid')).toBe('true');
    const descritos = (entrada.getAttribute('aria-describedby') ?? '').split(' ').map((id) => document.getElementById(id)?.textContent ?? '');
    expect(descritos.join(' ')).toContain(label);
  });

  it('erro do dia de descanso (sufixo de campo) aparece só no campo apontado', async () => {
    const code = 'calorie_balance_protein_fat_above_target_rest_day:fat_g_per_kg';
    const label = (CB.labels as Record<string, string>)[code];
    updatePlan.mockRejectedValue(new ApiError('Plano inválido.', 400, { error: 'invalid_plan', message: 'Plano inválido.', errors: [{ code, label }] }));
    await montar(plano(BALANCE));
    await salvar();
    const descrito = (el: HTMLInputElement) => (el.getAttribute('aria-describedby') ?? '').split(' ').map((id) => document.getElementById(id)?.textContent ?? '').join(' ');
    const gordura = campo('Gordura (g/kg)')!;
    expect(gordura.getAttribute('aria-invalid')).toBe('true');
    expect(descrito(gordura)).toContain(label);
    expect(campo('Proteína (g/kg)')!.getAttribute('aria-invalid')).not.toBe('true');
  });

  it('gramas manuais e ajuste percentual são exclusivos, sem perder os valores do outro modo', async () => {
    await montar(plano(BALANCE));
    await clicar(campo('Definir as gramas manualmente')!);
    expect(radioModo('Percentual do gasto').checked).toBe(false);
    expect(temCampo('Proteína (g)')).toBe(true);
    await radioModo('Percentual do gasto').click();
    expect(temCampo('Proteína (g)')).toBe(false);
    expect(campo('Déficit (% do gasto)')?.value).toBe('7,5%');
    expect(campo('Gordura (g/kg)')?.value).toBe('0,8');
  });

  it('manutenção: o modo fica indisponível com a explicação do espelho', async () => {
    await montar(plano({ strategy: 'maintenance' }));
    expect((sel('ajuste-percentual') as HTMLInputElement).disabled).toBe(true);
    expect(host.textContent).toContain((CB.labels as Record<string, string>)['param_not_applicable:balance_share']);
    expect(temCampo('Gordura (g/kg)')).toBe(false);
  });
});

describe('PlanForm: escolha do modo de déficit no cutting (L93b)', () => {
  const MSG = 'Escolha como definir o déficit: percentual do gasto ou ritmo de perda';
  const botaoSalvar = () => Array.from(host.querySelectorAll('button')).find((b) => b.textContent === 'Salvar rascunho') as HTMLButtonElement;
  const radio = radioModo;
  async function escolherEstrategia(rotulo: string) {
    await clicar(campo('Estratégia')!);
    const opcao = Array.from(document.querySelectorAll('[role="option"]')).find((o) => o.textContent === rotulo) as HTMLElement;
    await clicar(opcao);
  }

  it('plano novo em cutting: sem modo marcado, envio bloqueado com a mensagem; escolher mostra só os campos do modo', async () => {
    await montar(null);
    await escolherEstrategia('Cutting');
    expect(radio('Percentual do gasto').checked).toBe(false);
    expect(radio('Ritmo de perda').checked).toBe(false);
    expect(host.textContent).toContain(MSG);
    expect(botaoSalvar().getAttribute('aria-disabled')).toBe('true');
    expect(temCampo('Ritmo de perda (%')).toBe(false);

    await radio('Ritmo de perda').click();
    expect(botaoSalvar().getAttribute('aria-disabled')).not.toBe('true');
    expect(temCampo('Ritmo de perda (%')).toBe(true);
    expect(temCampo('Déficit (% do gasto)')).toBe(false);

    await radio('Percentual do gasto').click();
    expect(temCampo('Déficit (% do gasto)')).toBe(true);
    expect(temCampo('Ritmo de perda (%')).toBe(false);
  });

  it('percentual envia calorie_balance; ritmo envia weekly_rate_share sem calorie_balance', async () => {
    createPlan.mockResolvedValue({});
    await montar(null);
    await escolherEstrategia('Cutting');
    await radio('Percentual do gasto').click();
    await salvar();
    expect(createPlan.mock.calls[0][0].manual_targets.calorie_balance).toBeDefined();
    await radio('Ritmo de perda').click();
    await salvar();
    const corpo = createPlan.mock.calls[1][0];
    expect(corpo.weekly_rate_share).not.toBeNull();
    expect(corpo.manual_targets?.calorie_balance).toBeUndefined();
  });

  it('trocar a estratégia para cutting de novo volta ao estado sem escolha', async () => {
    await montar(null);
    await escolherEstrategia('Cutting');
    await radio('Ritmo de perda').click();
    await escolherEstrategia('Manutenção');
    await escolherEstrategia('Cutting');
    expect(radio('Ritmo de perda').checked).toBe(false);
    expect(botaoSalvar().getAttribute('aria-disabled')).toBe('true');
  });

  it('edição pré-seleciona o modo salvo; bulking não mostra a escolha', async () => {
    await montar(plano(BALANCE));
    expect(radio('Percentual do gasto').checked).toBe(true);
    await act(async () => root!.unmount());
    root = null;
    await montar(plano({ weekly_rate_share: 0.005 }));
    expect(radio('Ritmo de perda').checked).toBe(true);
    expect(botaoSalvar().getAttribute('aria-disabled')).not.toBe('true');
    await act(async () => root!.unmount());
    root = null;
    await montar(plano({ strategy: 'bulking' }));
    expect(temCampo('Percentual do gasto')).toBe(false);
    expect(host.textContent).not.toContain(MSG);
  });

  it('edição: de bulking para cutting exige escolher o modo', async () => {
    await montar(plano({ strategy: 'bulking' }));
    await escolherEstrategia('Cutting');
    expect(host.textContent).toContain(MSG);
    expect(botaoSalvar().getAttribute('aria-disabled')).toBe('true');
    await radio('Ritmo de perda').click();
    expect(botaoSalvar().getAttribute('aria-disabled')).not.toBe('true');
  });

  it('cutting mostra o Select e esconde o Switch; bulking mostra o Switch e não o Select', async () => {
    await montar(plano({ weekly_rate_share: 0.005 }));
    expect(sel('deficit-modo')).not.toBeNull();
    expect(sel('ajuste-percentual')).toBeNull();
    await act(async () => root!.unmount());
    root = null;
    await montar(plano({ strategy: 'bulking' }));
    expect(sel('deficit-modo')).toBeNull();
    expect(sel('ajuste-percentual')).not.toBeNull();
  });
});
