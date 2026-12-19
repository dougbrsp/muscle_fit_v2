import { describe, expect, it } from 'vitest';
import motorConstants from './motor-constants.generated.json';
import { ApiError } from './api';
import {
  KCAL_PER_STEP_MAX,
  KCAL_PER_STEP_MIN,
  KCAL_PER_STEP_RANGE_MESSAGE,
  kcalPerStepClientError,
  kcalPerStepPayload,
  NEAT_STEPS_MISSING_CODE,
  neatAvg7Text,
  neatStepsMissing,
  fieldServerError,
  ACTIVITY_FACTOR_DECIMALS,
  ACTIVITY_FACTOR_MAX,
  ACTIVITY_FACTOR_MIN,
  ACTIVITY_FACTOR_RANGE_MESSAGE,
  ACTIVITY_FACTOR_STEP,
  activityFactorClientError,
  activityFactorFormFields,
  activityFactorPayload,
  activityFactorServerError,
  balanceFormFields,
  balancePercentToShare,
  balanceShareToPercent,
  FAT_G_PER_KG_DECIMALS,
  fatFormFields,
  fatGPerKgWarningRange,
  withFatGPerKg,
  fieldErrorText,
  formatBalancePercent,
  formatGPerKg,
  withCalorieBalance,
  weeklyBalanceApplies,
  weeklyBalanceFormFields,
  weeklyBalancePayload,
} from './nutrition-plan-form';
import type { NutritionPlanSettingsPayload } from './nutrition-types';

// Ajuste calórico percentual (#372): só transporte e conversão de UNIDADE do campo (% digitado <-> fração da API).

const N = motorConstants.nutrition;

const BASE: NutritionPlanSettingsPayload = {
  strategy: 'cutting',
  advanced: true,
  protein_g_per_kg: 2,
  fat_kcal_share: 0.25,
  weekly_rate_share: 0.005,
  surplus_share: 0.1,
  carb_min_g_per_kg: 3,
  bmr_formula: N.default_bmr_formula,
  tdee_mode: N.default_tdee_mode,
  activity_level: null,
  meals_per_day: 4,
  goal_body_fat_percent: null,
  goal_weight_kg: null,
  macro_priority: 'protein_first',
  manual_targets: { protein_g: 180, carb_g: 200, fat_g: 70 },
  manual_training_mode: N.default_manual_training_mode,
  cycle_days: null,
  carb_cycle_policy: null,
  maintenance_kcal_adjust: null,
  notes: null,
};

describe('conversão % <-> fração do ajuste percentual', () => {
  it('7,5% <-> 0,075 e 10% <-> 0,1, sem erro de ponto flutuante', () => {
    expect(balancePercentToShare(7.5)).toBe(0.075);
    expect(balancePercentToShare('7,5')).toBe(0.075);
    expect(balancePercentToShare(10)).toBe(0.1);
    expect(balancePercentToShare(7.25)).toBe(0.0725);
    expect(balanceShareToPercent(0.075)).toBe(7.5);
    expect(balanceShareToPercent(0.1)).toBe(10);
    expect(balanceShareToPercent(0.0725)).toBe(7.25);
    expect(balancePercentToShare('')).toBeNull();
    expect(balancePercentToShare('abc')).toBeNull();
    expect(balanceShareToPercent(null)).toBeNull();
  });

  it('formata nas casas do espelho', () => {
    expect(N.form_ranges.calorie_balance.percent_decimals).toBe(2);
    expect(formatBalancePercent(0.075)).toBe('7,5%');
    expect(formatGPerKg(0.85)).toBe('0,85 g/kg');
    expect(formatBalancePercent(null)).toBe('-');
  });
});

describe('estado <-> corpo com o modo ligado', () => {
  it('déficit: manual_targets só com calorie_balance e os campos recusados vão nulos/padrão', () => {
    const corpo = withCalorieBalance(BASE, true, '7,5', '0,8');
    expect(corpo.manual_targets).toEqual({ calorie_balance: { share: 0.075, fat_g_per_kg: 0.8 } });
    expect(corpo).toMatchObject({
      strategy: 'cutting',
      protein_g_per_kg: 2,
      advanced: false,
      fat_kcal_share: null,
      weekly_rate_share: null,
      surplus_share: null,
      carb_min_g_per_kg: null,
      macro_priority: N.default_macro_priority,
      manual_training_mode: null,
    });
  });

  it('anula exatamente os campos da lista do espelho (replaces_fields)', () => {
    const lista = N.form_ranges.calorie_balance.replaces_fields;
    expect(lista.length).toBeGreaterThan(0);
    const corpo = withCalorieBalance(BASE, true, 7.5, 0.8) as Record<string, unknown>;
    for (const campo of lista) {
      expect((BASE as Record<string, unknown>)[campo]).not.toBeNull();
      expect(corpo[campo]).toBeNull();
    }
  });

  it('superávit: mesma forma, com a estratégia do corpo', () => {
    const corpo = withCalorieBalance({ ...BASE, strategy: 'bulking' }, true, 10, 1);
    expect(corpo.strategy).toBe('bulking');
    expect(corpo.manual_targets).toEqual({ calorie_balance: { share: 0.1, fat_g_per_kg: 1 } });
  });

  it('campo vazio vai null (a API responde calorie_balance_incomplete:<campo>)', () => {
    expect(withCalorieBalance(BASE, true, '', '').manual_targets).toEqual({ calorie_balance: { share: null, fat_g_per_kg: null } });
  });

  it('desligado: o corpo volta igual (troca de modo sem perder os outros valores)', () => {
    expect(withCalorieBalance(BASE, false, 10, 1)).toBe(BASE);
  });

  it('ida e volta: plano com calorie_balance abre no modo com os valores, e o corpo devolve a mesma fração', () => {
    for (const balance of [{ share: 0.075, fat_g_per_kg: 0.8 }, { share: 0.1, fat_g_per_kg: 1.25 }]) {
      const campos = balanceFormFields(balance);
      expect(campos.balanceOn).toBe(true);
      const corpo = withCalorieBalance(BASE, campos.balanceOn, campos.balancePercent, campos.balanceFat);
      expect(corpo.manual_targets).toEqual({ calorie_balance: balance });
    }
    expect(balanceFormFields(null)).toEqual({ balanceOn: false, balancePercent: '', balanceFat: '' });
  });
});

describe('erro por campo', () => {
  it('casa o sufixo depois de ":" e junta os rótulos sem repetir', () => {
    const itens = [
      { code: 'param_out_of_range:balance_share', label: 'Fora da faixa.' },
      { code: 'calorie_balance_protein_fat_above_target:fat_g_per_kg', label: 'Reduza a gordura.' },
      { code: 'calorie_balance_protein_fat_above_target:fat_g_per_kg', label: 'Reduza a gordura.' },
      { code: 'calorie_balance_with_manual_targets', label: 'Geral.' },
    ];
    expect(fieldErrorText(itens, 'balance_share')).toBe('Fora da faixa.');
    expect(fieldErrorText(itens, 'fat_g_per_kg')).toBe('Reduza a gordura.');
    expect(fieldErrorText(itens, 'protein_g_per_kg')).toBeUndefined();
  });
});

describe('gordura em g/kg de nível de plano (#450)', () => {
  const FG = N.form_ranges.fat_g_per_kg;
  it('corpo: só a chave do espelho, prioridade padrão e sem modo de treino; desligado, como veio', () => {
    const corpo = withFatGPerKg({ ...BASE, macro_priority: 'carb_first' }, true, '0,85');
    expect(corpo.manual_targets).toEqual({ [FG.key]: 0.85 });
    expect(corpo.macro_priority).toBe(N.default_macro_priority);
    expect(corpo.manual_training_mode).toBeNull();
    expect(withFatGPerKg(BASE, false, '0,85')).toBe(BASE);
    expect(withFatGPerKg(BASE, true, '').manual_targets).toEqual({ [FG.key]: null });
  });
  it('reabrir: unidade pelo campo do plano; casas e faixa vêm do espelho', () => {
    expect(fatFormFields(null)).toEqual({ fatUnit: 'percent', fatGPerKg: '' });
    expect(fatFormFields(0.8)).toEqual({ fatUnit: 'gkg', fatGPerKg: 0.8 });
    expect(FAT_G_PER_KG_DECIMALS).toBe(FG.decimals);
    expect(fatGPerKgWarningRange('bulking')).toEqual(FG.warning_range.bulking);
    expect(fatGPerKgWarningRange('cutting')).toBeUndefined();
  });
});

describe('fator de atividade informado (#587)', () => {
  const F = N.activity_factor_input;

  it('faixa e passo vêm do espelho gerado', () => {
    expect([ACTIVITY_FACTOR_MIN, ACTIVITY_FACTOR_MAX, ACTIVITY_FACTOR_STEP]).toEqual([F.min, F.max, F.step]);
    expect(ACTIVITY_FACTOR_DECIMALS).toBe(F.decimals);
  });

  it('formulário a partir do plano: sem valor, escala; com valor, número', () => {
    expect(activityFactorFormFields(null)).toEqual({ activityFactorUnit: 'level', activityFactor: '' });
    expect(activityFactorFormFields(F.min)).toEqual({ activityFactorUnit: 'number', activityFactor: F.min });
  });

  it('corpo: número só no modo número e onde se aplica; senão null (volta à escala)', () => {
    expect(activityFactorPayload(true, 'number', F.min)).toBe(F.min);
    expect(activityFactorPayload(true, 'number', String(F.max).replace('.', ','))).toBe(F.max);
    expect(activityFactorPayload(true, 'level', F.min)).toBeNull();
    expect(activityFactorPayload(false, 'number', F.min)).toBeNull();
  });

  it('validação no cliente com a faixa e as casas do espelho', () => {
    expect(activityFactorClientError(F.min)).toBeUndefined();
    expect(activityFactorClientError(F.max)).toBeUndefined();
    expect(activityFactorClientError(F.min - F.step)).toBe(ACTIVITY_FACTOR_RANGE_MESSAGE);
    expect(activityFactorClientError(F.max + F.step)).toBe(ACTIVITY_FACTOR_RANGE_MESSAGE);
    expect(activityFactorClientError('')).toBe('Informe o fator de atividade.');
    expect(ACTIVITY_FACTOR_RANGE_MESSAGE).toBe(F.error_message);
  });

  it('422 do servidor: a mensagem do campo sem o prefixo do Pydantic', () => {
    const msg = 'Fator de atividade deve ser um número entre X e Y.';
    const erro = new ApiError('422', 422, [{ loc: ['body', 'activity_factor'], msg: `Value error, ${msg}`, type: 'value_error' }]);
    expect(activityFactorServerError(erro)).toBe(msg);
    expect(activityFactorServerError(new ApiError('422', 422, [{ loc: ['body', 'notes'], msg: 'x' }]))).toBeUndefined();
    expect(activityFactorServerError(new Error('x'))).toBeUndefined();
  });
});

describe('kcal por passo do modo NEAT (#591)', () => {
  const K = motorConstants.nutrition.kcal_per_step_input;

  it('faixa e mensagem vêm do espelho', () => {
    expect([KCAL_PER_STEP_MIN, KCAL_PER_STEP_MAX, KCAL_PER_STEP_RANGE_MESSAGE]).toEqual([K.min, K.max, K.error_message]);
  });

  it('payload: número no NEAT, vazio = null (padrão); fora do NEAT, null', () => {
    expect(kcalPerStepPayload(true, 0.03)).toBe(0.03);
    expect(kcalPerStepPayload(true, '')).toBeNull();
    expect(kcalPerStepPayload(false, 0.03)).toBeNull();
  });

  it('erro do cliente: vazio vale; fora da faixa, a mensagem do dono', () => {
    expect(kcalPerStepClientError('')).toBeUndefined();
    expect(kcalPerStepClientError(K.min)).toBeUndefined();
    expect(kcalPerStepClientError(K.max)).toBeUndefined();
    expect(kcalPerStepClientError(K.max * 2)).toBe(K.error_message);
    expect(kcalPerStepClientError(K.min / 2)).toBe(K.error_message);
  });

  it('erro do servidor pelo campo', () => {
    const erro = new ApiError('422', 422, [{ loc: ['body', 'kcal_per_step'], msg: `Value error, ${K.error_message}` }]);
    expect(fieldServerError(erro, 'kcal_per_step')).toBe(K.error_message);
    expect(fieldServerError(erro, 'activity_factor')).toBeUndefined();
  });

  it('sem passos: acha o código na prévia (geral ou da meta de hoje)', () => {
    const item = { code: NEAT_STEPS_MISSING_CODE, label: 'x' };
    expect(neatStepsMissing({ limitations: [item], target: { limitations: [] } })).toEqual(item);
    expect(neatStepsMissing({ limitations: [], target: { limitations: [item] } })).toEqual(item);
    expect(neatStepsMissing({ limitations: [], target: { limitations: [] } })).toBeNull();
    expect(neatStepsMissing(undefined)).toBeNull();
  });

  it('aviso da média só com avg7, com a janela do espelho', () => {
    expect(neatAvg7Text({ steps_source: 'day', steps_last_date: null })).toBeNull();
    expect(neatAvg7Text(null)).toBeNull();
    expect(neatAvg7Text({ steps_source: 'avg7', steps_last_date: '2026-12-17' })).toContain(
      `últimos ${motorConstants.nutrition.neat_steps_avg_window_days} dias registrados (último registro em 17/12/2026)`,
    );
  });
});

describe('equilíbrio semanal (#598)', () => {
  const W = motorConstants.nutrition.weekly_balance;
  const modo = W.tdee_modes[0];

  it('a chave só vale nos modos do espelho', () => {
    for (const m of W.tdee_modes) expect(weeklyBalanceApplies(m)).toBe(true);
    expect(weeklyBalanceApplies('fator_inexistente')).toBe(false);
  });

  it('rascunho novo: ligado pelo padrão do espelho, piso e teto vazios; plano gravado: o que ele tem (sem a chave, desligado)', () => {
    expect(weeklyBalanceFormFields(null)).toEqual({ weeklyBalance: W.default_for_new_draft, weeklyFloor: '', weeklyCap: '' });
    expect(weeklyBalanceFormFields({})).toEqual({ weeklyBalance: false, weeklyFloor: '', weeklyCap: '' });
    expect(weeklyBalanceFormFields({ weekly_balance: true, weekly_balance_floor_kcal: 1600, weekly_balance_cap_kcal: 3000 })).toEqual({
      weeklyBalance: true, weeklyFloor: 1600, weeklyCap: 3000,
    });
  });

  it('corpo: vazio vira null (TMB, sem teto); fora dos modos do espelho as chaves não vão', () => {
    expect(weeklyBalancePayload(modo, true, '', '')).toEqual({ weekly_balance: true, weekly_balance_floor_kcal: null, weekly_balance_cap_kcal: null });
    expect(weeklyBalancePayload(modo, false, '1600', 3000)).toEqual({ weekly_balance: false, weekly_balance_floor_kcal: 1600, weekly_balance_cap_kcal: 3000 });
    expect(weeklyBalancePayload('fator_inexistente', true, 1600, 3000)).toEqual({});
  });
});
