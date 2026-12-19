// Montagem do corpo do plano autogerido (N2). Só transporte: o FE não valida faixas nem calcula
// nada; o motor valida na API (400 com o código) e devolve os avisos. Aqui ficam apenas as regras
// de FORMULÁRIO: gramas manuais mandam sobre a prioridade, e dias desligados viram null.

import { ApiError } from './api';
import motorConstants from './motor-constants.generated.json';
import {
  CALORIE_BALANCE_RANGES,
  DEFAULT_MACRO_PRIORITY,
  DEFAULT_MANUAL_TRAINING_MODE,
  WEEKLY_BALANCE_DEFAULT_FOR_NEW_DRAFT,
  WEEKLY_BALANCE_TDEE_MODES,
  type NutritionCode,
} from './nutrition-constants';
import { diaryKeys, nutritionKeys } from './nutrition-api';
import { checkinKeys } from './nutrition-checkin';
import { dashboardKeys } from './nutrition-dashboard';
import { formatDateBR } from './physical-indicators-types';
import type { NutritionCalorieBalance, NutritionFatGPerKgInput, NutritionManualTargetsInput, NutritionPlanSettingsPayload } from './nutrition-types';

/** Valor de campo numérico do formulário: número, texto digitado ou vazio. */
export type FormNumber = number | string;

function numberOrNull(value: FormNumber): number | null {
  if (value === '' || value == null) return null;
  const n = typeof value === 'number' ? value : Number(String(value).replace(',', '.'));
  return Number.isFinite(n) ? n : null;
}

/**
 * Gramas manuais do corpo. Campo vazio vira `null` (a API responde `manual_invalid_value:<campo>`
 * em vez de o FE inventar 0); desligado, `null` (o plano volta ao cálculo automático).
 */
export function manualTargetsPayload(
  on: boolean,
  protein: FormNumber,
  carb: FormNumber,
  fat: FormNumber,
): NutritionManualTargetsInput | null {
  if (!on) return null;
  return {
    protein_g: numberOrNull(protein),
    carb_g: numberOrNull(carb),
    fat_g: numberOrNull(fat),
  };
}

const PERCENT_PER_UNIT = 100;
const { percent_decimals: BALANCE_PERCENT_DECIMALS, g_per_kg_decimals: BALANCE_G_PER_KG_DECIMALS } = CALORIE_BALANCE_RANGES;

/**
 * Conversão de UNIDADE do campo percentual do ajuste calórico (#372), e só isso: a pessoa digita "7,5" (%) e a API
 * recebe a fração 0,075; a API devolve 0,075 e o campo mostra 7,5. Arredonda nas casas do dono (`percent_decimals`)
 * para o erro de ponto flutuante não aparecer. Vazio ou inválido: `null`.
 */
export function balancePercentToShare(percent: FormNumber | null | undefined): number | null {
  const n = numberOrNull(percent ?? '');
  return n == null ? null : Number((n / PERCENT_PER_UNIT).toFixed(BALANCE_PERCENT_DECIMALS + 2));
}

/** Volta da {@link balancePercentToShare}: fração da API em % para o campo. */
export function balanceShareToPercent(share: number | null | undefined): number | null {
  return share == null || !Number.isFinite(share) ? null : Number((share * PERCENT_PER_UNIT).toFixed(BALANCE_PERCENT_DECIMALS));
}

/** Fração do ajuste como texto ("7,5%"), nas casas do dono. */
export function formatBalancePercent(share: number | null | undefined): string {
  const pct = balanceShareToPercent(share);
  return pct == null ? '-' : `${pct.toLocaleString('pt-BR', { maximumFractionDigits: BALANCE_PERCENT_DECIMALS })}%`;
}

/** g/kg como texto ("0,8 g/kg"), nas casas do dono. */
export function formatGPerKg(value: number | null | undefined): string {
  return value == null ? '-' : `${value.toLocaleString('pt-BR', { maximumFractionDigits: BALANCE_G_PER_KG_DECIMALS })} g/kg`;
}

/** Campos do modo percentual no formulário a partir do plano gravado (`calorie_balance` do GET). */
export function balanceFormFields(balance: NutritionCalorieBalance | null | undefined): {
  balanceOn: boolean;
  balancePercent: FormNumber;
  balanceFat: FormNumber;
} {
  return {
    balanceOn: balance != null,
    balancePercent: balanceShareToPercent(balance?.share) ?? '',
    balanceFat: balance?.fat_g_per_kg ?? '',
  };
}

/**
 * Corpo com o modo percentual ligado: `manual_targets` só com `calorie_balance`, e os campos que o motor recusa junto
 * (ritmo, superávit, carbo mínimo, gramas, prioridade fora do padrão) vão `null`/padrão, que para
 * `plan.build_plan_settings` é "não informado". A gordura em % das kcal também vai `null` (a gordura é a em g/kg).
 * Desligado, o corpo volta como veio. O formulário guarda os valores ocultos: desligar o modo os traz de volta.
 */
export function withCalorieBalance<T extends NutritionPlanSettingsPayload>(
  payload: T,
  on: boolean,
  percent: FormNumber,
  fatGPerKg: FormNumber,
): T {
  if (!on) return payload;
  const substituidos = Object.fromEntries(CALORIE_BALANCE_RANGES.replaces_fields.map((campo) => [campo, null]));
  return {
    ...payload,
    advanced: false,
    fat_kcal_share: null,
    ...substituidos,
    macro_priority: DEFAULT_MACRO_PRIORITY,
    manual_targets: { calorie_balance: { share: balancePercentToShare(percent), fat_g_per_kg: numberOrNull(fatGPerKg) } },
    manual_training_mode: null,
  };
}

/** Gordura em g/kg de nível de plano (#450): chave, casas e faixa de aviso do dono (espelho gerado). */
const FAT_G_PER_KG = motorConstants.nutrition.form_ranges.fat_g_per_kg;
export const FAT_G_PER_KG_DECIMALS: number = FAT_G_PER_KG.decimals;
export const FAT_G_PER_KG_LABELS: Readonly<Record<string, string>> = FAT_G_PER_KG.labels;

/** Faixa de aviso da gordura em g/kg para a estratégia (só onde o motor define); sem faixa, `undefined`. */
export function fatGPerKgWarningRange(strategy: NutritionCode | null | undefined): ReadonlyArray<number> | undefined {
  return (FAT_G_PER_KG.warning_range as Readonly<Record<string, ReadonlyArray<number> | undefined>>)[strategy ?? ''];
}

/** Campos da gordura no formulário a partir do plano gravado (`fat_g_per_kg` do GET): sem o valor, em % das kcal. */
export function fatFormFields(fatGPerKg: number | null | undefined): { fatUnit: 'percent' | 'gkg'; fatGPerKg: FormNumber } {
  return fatGPerKg == null ? { fatUnit: 'percent', fatGPerKg: '' } : { fatUnit: 'gkg', fatGPerKg };
}

/**
 * Corpo com a gordura em g/kg (#450): `manual_targets` só com a chave `fat_g_per_kg`; o motor recusa a prioridade de
 * macros fora do padrão e as gramas manuais junto, então vão o padrão/`null`. Desligado, o corpo volta como veio.
 */
export function withFatGPerKg<T extends NutritionPlanSettingsPayload>(payload: T, on: boolean, gPerKg: FormNumber): T {
  if (!on) return payload;
  return {
    ...payload,
    macro_priority: DEFAULT_MACRO_PRIORITY,
    manual_targets: { [FAT_G_PER_KG.key]: numberOrNull(gPerKg) } as NutritionFatGPerKgInput,
    manual_training_mode: null,
  };
}

/** Campo do formulário que um código da API aponta (`<código>:<campo>`). */
export type PlanFieldError = { code: string; label: string };

/** Rótulos dos erros/bloqueios da API que apontam o campo (sufixo depois de `:`), juntos; sem nenhum, `undefined`. */
export function fieldErrorText(items: ReadonlyArray<PlanFieldError>, field: string): string | undefined {
  const textos = items.filter((item) => item.code.split(':')[1] === field).map((item) => item.label);
  return textos.length ? [...new Set(textos)].join(' ') : undefined;
}

/** Modo das gramas manuais com o treino; sem gramas manuais, `null` (o motor recusa o modo sem gramas). */
export function manualTrainingModePayload(manualOn: boolean, mode: NutritionCode | null | undefined): NutritionCode | null {
  return manualOn ? (mode ?? DEFAULT_MANUAL_TRAINING_MODE) : null;
}

/** Com gramas manuais a prioridade de macros não se aplica (o motor recusa as duas): manda o padrão. */
export function macroPriorityPayload(manualOn: boolean, priority: NutritionCode): NutritionCode {
  return manualOn ? DEFAULT_MACRO_PRIORITY : priority;
}

/** Dias alto/normal/baixo do corpo; desligado, `null` (sem ciclo). */
export function cycleDaysPayload(
  on: boolean,
  days: Readonly<Record<string, NutritionCode>>,
): Record<string, NutritionCode> | null {
  return on ? { ...days } : null;
}

/**
 * Proposta do "puxar do Modelo" aplicada aos dias marcados: sem proposta (`null`: sem Modelo, Modelo parcial ou
 * que treina todo dia) o que o usuário marcou fica como está.
 */
export function applyTemplateProposal(
  current: Readonly<Record<string, NutritionCode>>,
  proposal: Readonly<Record<string, NutritionCode>> | null,
): Record<string, NutritionCode> {
  return proposal ? { ...current, ...proposal } : { ...current };
}

/**
 * Ajuste da manutenção (N7) que o formulário envia: o do rascunho em edição, ou, num rascunho NOVO, o do plano em
 * vigor (senão salvar um rascunho novo zeraria o que o check-in semanal já ajustou, e publicá-lo desfaria o ajuste).
 * Fora da manutenção é `null`. A tela não edita o valor; ele é do check-in.
 */
export function maintenanceAdjustPayload(
  applies: boolean,
  editing: { maintenance_kcal_adjust?: number } | null,
  inherited: number | null | undefined,
): number | null {
  if (!applies) return null;
  return editing ? (editing.maintenance_kcal_adjust ?? 0) : (inherited ?? 0);
}

/**
 * Caches que ficam velhos quando as metas mudam (publicar ou recalcular): o plano em vigor, o diário
 * (que lê a meta de cada dia; o card de hoje, `/nutrition/today`, mora sob `diaryKeys.all`) e o painel
 * `/dashboard/nutricao` (N5) e o check-in semanal (N7: a proposta é do plano que a gerou). Chaves do React Query.
 */
export function targetsChangedKeys(): ReadonlyArray<readonly unknown[]> {
  return [nutritionKeys.myPlan, diaryKeys.all, dashboardKeys.all, checkinKeys.all];
}

/** Padrão do protocolo e limite de dias de refeed: do motor (espelho gerado). */
export const DEFAULT_BREAK_PROTOCOL: NutritionCode = motorConstants.nutrition.form_ranges.default_break_protocol;
export const MAX_REFEED_WEEKDAYS: number = motorConstants.nutrition.form_ranges.max_refeed_weekdays;

/** Protocolo de diet break e dias de refeed do corpo (só no cutting; a tela decide). Dias em ordem crescente. */
export function breakRefeedPayload(
  protocol: NutritionCode,
  days: ReadonlyArray<number>,
): { break_protocol: NutritionCode; refeed_weekdays: number[] } {
  return { break_protocol: protocol, refeed_weekdays: [...days] };
}

/** Marca/desmarca um dia; o limite vem do motor (`max`). Acima dele o dia não entra e `exceeded` avisa a tela. */
export function toggleRefeedDay(
  days: ReadonlyArray<number>,
  day: number,
  max: number,
): { days: number[]; exceeded: boolean } {
  if (days.includes(day)) return { days: days.filter((d) => d !== day), exceeded: false };
  if (days.length >= max) return { days: [...days], exceeded: true };
  return { days: [...days, day], exceeded: false };
}

/** Fator de atividade informado (#587): faixa e passo do dono (`energy_expenditure.activity_factor_input`, espelho gerado). */
const ACTIVITY_FACTOR_INPUT = motorConstants.nutrition.activity_factor_input;
export const ACTIVITY_FACTOR_MIN: number = ACTIVITY_FACTOR_INPUT.min;
export const ACTIVITY_FACTOR_MAX: number = ACTIVITY_FACTOR_INPUT.max;
export const ACTIVITY_FACTOR_STEP: number = ACTIVITY_FACTOR_INPUT.step;
/** Casas do campo (`decimalScale`), do dono: o servidor rejeita (422) o que passar disso. */
export const ACTIVITY_FACTOR_DECIMALS: number = ACTIVITY_FACTOR_INPUT.decimals;

/** Como o fator entra no formulário: pela escala de nível ou pelo número digitado. */
export type ActivityFactorUnit = 'level' | 'number';

/** Campos do fator no formulário a partir do plano gravado (`activity_factor` do GET): sem o valor, pela escala. */
export function activityFactorFormFields(factor: number | null | undefined): { activityFactorUnit: ActivityFactorUnit; activityFactor: FormNumber } {
  return factor == null ? { activityFactorUnit: 'level', activityFactor: '' } : { activityFactorUnit: 'number', activityFactor: factor };
}

/**
 * `activity_factor` do corpo: o número no modo "Número"; `null` na escala e onde o fator não se aplica (adaptativo),
 * que para a API é "volta à escala". A chave vai sempre: omitida, a edição herdaria o valor gravado.
 */
export function activityFactorPayload(applies: boolean, unit: ActivityFactorUnit, value: FormNumber): number | null {
  return applies && unit === 'number' ? numberOrNull(value) : null;
}

/** Mensagem do campo fora da faixa: a do dono (a API responde o mesmo texto no 422). */
export const ACTIVITY_FACTOR_RANGE_MESSAGE: string = ACTIVITY_FACTOR_INPUT.error_message;

/** Erro do campo no cliente: só vazio e faixa do espelho (as casas são do `decimalScale` e do 422); válido, `undefined`. */
export function activityFactorClientError(value: FormNumber): string | undefined {
  const n = numberOrNull(value);
  if (n == null) return value === '' || value == null ? 'Informe o fator de atividade.' : ACTIVITY_FACTOR_RANGE_MESSAGE;
  return n < ACTIVITY_FACTOR_MIN || n > ACTIVITY_FACTOR_MAX ? ACTIVITY_FACTOR_RANGE_MESSAGE : undefined;
}

/** Mensagem do 422 do servidor para `activity_factor` (validação do Pydantic, sem o prefixo "Value error, "). */
export function activityFactorServerError(error: unknown): string | undefined {
  return fieldServerError(error, 'activity_factor');
}

/** kcal por passo do modo NEAT (#591): faixa, passo, casas e mensagem do dono (`neat.kcal_per_step_input`, espelho gerado). */
const KCAL_PER_STEP_INPUT = motorConstants.nutrition.kcal_per_step_input;
export const KCAL_PER_STEP_MIN: number = KCAL_PER_STEP_INPUT.min;
export const KCAL_PER_STEP_MAX: number = KCAL_PER_STEP_INPUT.max;
export const KCAL_PER_STEP_STEP: number = KCAL_PER_STEP_INPUT.step;
export const KCAL_PER_STEP_DECIMALS: number = KCAL_PER_STEP_INPUT.decimals;
export const KCAL_PER_STEP_RANGE_MESSAGE: string = KCAL_PER_STEP_INPUT.error_message;

/** `kcal_per_step` do corpo: o número digitado no NEAT; vazio (padrão do motor) e fora do NEAT, `null`. A chave vai sempre. */
export function kcalPerStepPayload(applies: boolean, value: FormNumber): number | null {
  return applies ? numberOrNull(value) : null;
}

/** Erro do campo no cliente: vazio é válido (padrão do motor); só a faixa do espelho. */
export function kcalPerStepClientError(value: FormNumber): string | undefined {
  if (value === '' || value == null) return undefined;
  const n = numberOrNull(value);
  return n == null || n < KCAL_PER_STEP_MIN || n > KCAL_PER_STEP_MAX ? KCAL_PER_STEP_RANGE_MESSAGE : undefined;
}

/** Mensagem do 422 do servidor para um campo (validação do Pydantic, sem o prefixo "Value error, "). */
export function fieldServerError(error: unknown, field: string): string | undefined {
  if (!(error instanceof ApiError) || !Array.isArray(error.detail)) return undefined;
  const item = (error.detail as { loc?: unknown[]; msg?: unknown }[]).find((d) => d?.loc?.includes(field));
  return typeof item?.msg === 'string' ? item.msg.replace(/^Value error,\s*/, '') : undefined;
}


/** Código do motor (#591): modo NEAT sem nenhum registro de passos; a meta não publica. */
export const NEAT_STEPS_MISSING_CODE = 'neat_steps_missing';
/** De onde os passos virão (fase 1 da #591: ainda sem leitura de passos). */
export const NEAT_STEPS_SOURCE_HINT = 'Os passos virão da integração de passos em Indicadores físicos.';

type LimitationItem = { code: string; label: string };

/** A limitação "NEAT sem passos" da prévia (geral ou da meta de hoje), com o rótulo da API; sem ela, `null`. */
export function neatStepsMissing(
  preview: { limitations: LimitationItem[]; target: { limitations: LimitationItem[] } } | null | undefined,
): LimitationItem | null {
  return [...(preview?.limitations ?? []), ...(preview?.target.limitations ?? [])].find((l) => l.code === NEAT_STEPS_MISSING_CODE) ?? null;
}

/** Aviso dos passos pela média (`steps_source='avg7'`): janela do espelho e data do último registro, da API. */
export function neatAvg7Text(neat: { steps_source: string | null; steps_last_date: string | null } | null | undefined): string | null {
  if (neat?.steps_source !== 'avg7') return null;
  const dias = motorConstants.nutrition.neat_steps_avg_window_days;
  return `NEAT pela média dos últimos ${dias} dias registrados (último registro em ${formatDateBR(neat.steps_last_date)})`;
}

/** Equilíbrio semanal (#598): a chave só aparece nos modos de gasto variável do espelho. */
export function weeklyBalanceApplies(tdeeMode: NutritionCode): boolean {
  return WEEKLY_BALANCE_TDEE_MODES.includes(tdeeMode);
}

/** Campos do equilíbrio no formulário: plano gravado, ou o padrão do dono num rascunho novo (`plan` nulo). */
export function weeklyBalanceFormFields(
  plan: { weekly_balance?: boolean; weekly_balance_floor_kcal?: number | null; weekly_balance_cap_kcal?: number | null } | null,
): { weeklyBalance: boolean; weeklyFloor: FormNumber; weeklyCap: FormNumber } {
  return {
    weeklyBalance: plan ? (plan.weekly_balance ?? false) : WEEKLY_BALANCE_DEFAULT_FOR_NEW_DRAFT,
    weeklyFloor: plan?.weekly_balance_floor_kcal ?? '',
    weeklyCap: plan?.weekly_balance_cap_kcal ?? '',
  };
}

/** Chaves do equilíbrio no corpo: só nos modos que o aceitam (os demais corpos não mudam); vazio = TMB / sem teto (`null`). */
export function weeklyBalancePayload(
  tdeeMode: NutritionCode,
  on: boolean,
  floor: FormNumber,
  cap: FormNumber,
): { weekly_balance?: boolean; weekly_balance_floor_kcal?: number | null; weekly_balance_cap_kcal?: number | null } {
  if (!weeklyBalanceApplies(tdeeMode)) return {};
  return { weekly_balance: on, weekly_balance_floor_kcal: numberOrNull(floor), weekly_balance_cap_kcal: numberOrNull(cap) };
}

/** Erro 422 do teto abaixo do piso (código sem campo, `weekly_balance_cap_below_floor`): rótulo da API. */
export const WEEKLY_BALANCE_CAP_BELOW_FLOOR_CODE = 'weekly_balance_cap_below_floor';
