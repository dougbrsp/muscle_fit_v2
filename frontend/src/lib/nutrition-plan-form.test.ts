import { describe, expect, it } from 'vitest';
import motorConstants from './motor-constants.generated.json';
import {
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
