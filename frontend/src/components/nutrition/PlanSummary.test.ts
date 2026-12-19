// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core';
import { createElement, act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest';
import motorConstants from '@/lib/motor-constants.generated.json';
import type { NutritionPlan } from '@/lib/nutrition-types';
import type { AdaptiveEnergyState } from '@/lib/nutrition-dashboard';
import { PlanSummary } from './PlanSummary';

// Card "Plano": no modo adaptativo mostra o modo da kcal do relógio e a versão do modelo; nos legados nada muda.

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

function plano(sobre: Record<string, unknown>): NutritionPlan {
  return {
    id: 1,
    strategy: 'cutting',
    protein_g_per_kg: 2,
    protein_basis: 'lean',
    fat_kcal_share: 0.25,
    weekly_rate_share: 0.005,
    bmr_formula: 'mifflin',
    tdee_mode: 'explicit_training',
    activity_level: null,
    meals_per_day: 4,
    goal_weight_kg: null,
    macro_priority: 'protein_first',
    manual_targets: null,
    cycle_days: null,
    state: 'current',
    ...sobre,
  } as unknown as NutritionPlan;
}

async function montar(p: NutritionPlan, energy: AdaptiveEnergyState | null = null, activityFactorLabel: string | null = null, activityFactorSource: string | null = null, neatLabel: string | null = null) {
  root = createRoot(host);
  await act(async () => {
    root!.render(createElement(MantineProvider, { env: 'test' }, createElement(PlanSummary, { plan: p, energy, activityFactorLabel, activityFactorSource, neatLabel })));
  });
}

describe('PlanSummary: modelo energético', () => {
  it('legado: sem as linhas do adaptativo', async () => {
    await montar(plano({}));
    expect(host.textContent).not.toContain('Calorias do relógio');
    expect(host.textContent).not.toContain('Modelo energético');
  });

  it('adaptativo publicado: rótulo do modo da kcal e versão do modelo', async () => {
    await montar(plano({ tdee_mode: 'adaptive_balance', energy_params: { watch_calorie_mode: 'active' }, energy_model_version: 'adaptive-v1' }));
    const rotulos = motorConstants.nutrition.adaptive_energy_labels.calorie_mode as Record<string, string>;
    expect(host.textContent).toContain(`Calorias do relógio${rotulos.active}`);
    expect(host.textContent).toContain('Modelo energéticoadaptive-v1');
  });

  it('adaptativo em rascunho: versão ainda não gravada', async () => {
    await montar(plano({ tdee_mode: 'adaptive_balance', energy_model_version: null }));
    expect(host.textContent).toContain('Definido ao publicar');
  });

  it('adaptativo com `energy`: mostra a confiança e os dias válidos', async () => {
    await montar(plano({ tdee_mode: 'adaptive_balance' }), { confidence_level: 'high', valid_days: 18, window_days: 21 });
    expect(host.textContent).toContain('Confiança do gastoAlta (18 de 21 dias válidos)');
  });

  it('legado com `energy` informado por engano: não mostra confiança', async () => {
    await montar(plano({}), { confidence_level: 'high', valid_days: 18, window_days: 21 });
    expect(host.textContent).not.toContain('Confiança do gasto');
  });
  it('política do ciclo (#242): rótulo do espelho só com ciclo; sem o campo, nada novo', async () => {
    const rotulos = motorConstants.nutrition.carb_cycle_policy_labels as Record<string, string>;
    const fat = motorConstants.nutrition.carb_cycle_policies[1];
    await montar(plano({ cycle_days: { '0': 'high' }, carb_cycle_policy: fat }));
    expect(host.textContent).toContain(`Política do ciclo${rotulos[fat]}`);
    await act(async () => {
      root?.unmount();
    });
    await montar(plano({ cycle_days: { '0': 'high' } }));
    expect(host.textContent).not.toContain('Política do ciclo');
  });

  it('ajuste percentual (#372): déficit/superávit em % do gasto, proteína e gordura em g/kg, sem prioridade', async () => {
    await montar(plano({ weekly_rate_share: null, calorie_balance: { share: 0.075, fat_g_per_kg: 0.8 } }));
    expect(host.textContent).toContain('Ajuste calóricoDéficit de 7,5% do gasto');
    expect(host.textContent).toContain('Gordura0,8 g/kg');
    expect(host.textContent).toContain('Proteína2');
    expect(host.textContent).not.toContain('Prioridade de macros');
    expect(host.textContent).not.toContain('das kcal');
    await act(async () => {
      root?.unmount();
    });
    await montar(plano({ strategy: 'bulking', weekly_rate_share: null, calorie_balance: { share: 0.1, fat_g_per_kg: 1 } }));
    expect(host.textContent).toContain('Ajuste calóricoSuperávit de 10% do gasto');
    expect(host.textContent).toContain('Gordura1 g/kg');
  });

  it('gordura em g/kg de nível de plano (#450): mostra g/kg sem o ajuste percentual; sem o campo, % das kcal', async () => {
    await montar(plano({ fat_g_per_kg: 0.85 }));
    expect(host.textContent).toContain('Gordura0,85 g/kg');
    expect(host.textContent).not.toContain('Ajuste calórico');
    await act(async () => {
      root?.unmount();
    });
    await montar(plano({ fat_g_per_kg: null }));
    expect(host.textContent).toContain('das kcal');
  });
});

describe('PlanSummary: fator de atividade informado (#587)', () => {
  it('com o rótulo pronto da API, mostra o rótulo no lugar do nível', async () => {
    await montar(plano({ activity_factor: 1.11, activity_level: 'light' }), null, 'fator 1,11 (informado)', 'informed');
    expect(host.textContent).toContain('fator 1,11 (informado)');
  });

  it('rótulo "(pela escala)" e plano sem fator: mostra o nível, não o rótulo', async () => {
    await montar(plano({ activity_factor: null }), null, 'fator 1,375 (pela escala)', 'level');
    expect(host.textContent).not.toContain('(pela escala)');
    expect(host.textContent).toContain('O do perfil');
  });

  it('sem a prévia, mostra só o número gravado, sem texto de rótulo', async () => {
    await montar(plano({ activity_factor: 1.11 }));
    expect(host.textContent).toContain('1,11');
    expect(host.textContent).not.toContain('(informado)');
    expect(host.textContent).not.toContain('O do perfil');
  });

  it('plano sem fator informado: o nível como antes', async () => {
    await montar(plano({ activity_factor: null }));
    expect(host.textContent).toContain('O do perfil');
    expect(host.textContent).not.toContain('(informado)');
  });
});

describe('PlanSummary: modo NEAT (#591)', () => {
  const NEAT = motorConstants.nutrition.neat_tdee_mode;
  const rotuloModo = motorConstants.nutrition.tdee_mode_labels.neat_steps;

  it('sem coeficiente informado: modo NEAT e o padrão, sem nível nem fator', async () => {
    await montar(plano({ tdee_mode: NEAT, kcal_per_step: null }));
    expect(host.textContent).toContain(`Gasto do treino${rotuloModo}`);
    expect(host.textContent).toContain('kcal por passoPadrão (peso e altura)');
    expect(host.textContent).not.toContain('Nível de atividade');
  });

  it('coeficiente informado: o número gravado com as casas do espelho; com o rótulo da API, ele', async () => {
    await montar(plano({ tdee_mode: NEAT, kcal_per_step: 0.03 }));
    expect(host.textContent).toContain('kcal por passo0,0300');
    await act(async () => {
      root?.unmount();
    });
    await montar(plano({ tdee_mode: NEAT, kcal_per_step: 0.03 }), null, null, null, '8.000 passos (do dia) × 0,0300 kcal/passo');
    expect(host.textContent).toContain('kcal por passo8.000 passos (do dia) × 0,0300 kcal/passo');
  });

  it('outros modos: sem a linha do NEAT', async () => {
    await montar(plano({}));
    expect(host.textContent).not.toContain('kcal por passo');
  });
});

describe('PlanSummary: equilíbrio semanal (#598)', () => {
  it('ativo: linha com piso e teto; sem piso/teto mostra TMB e sem teto', async () => {
    await montar(plano({ weekly_balance: true, weekly_balance_active: true, weekly_balance_floor_kcal: 1600, weekly_balance_cap_kcal: 3000 }));
    expect((host.textContent ?? '').replace(/\u00a0/g, ' ')).toContain('Equilíbrio semanalLigado · piso 1.600 kcal · teto 3.000 kcal');
  });

  it('ativo sem piso e teto: TMB e sem teto', async () => {
    await montar(plano({ weekly_balance: true, weekly_balance_active: true }));
    expect(host.textContent).toContain('piso TMB · teto sem teto');
  });

  it('ligado mas inativo (gramas manuais) ou legado: sem a linha', async () => {
    await montar(plano({ weekly_balance: true, weekly_balance_active: false }));
    expect(host.textContent).not.toContain('Equilíbrio semanal');
  });
});
