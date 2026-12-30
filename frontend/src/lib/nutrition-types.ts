// Contratos do plano nutricional (Lote L2b do plano
// `docs/nutricao/PLANO_NUTRICAO_2026-10-14.md`), espelhando as respostas de
// `api/app/nutrition_plans.py` e `api/app/nutrition_targets_service.py`.
//
// Só tipos: códigos vêm do motor (`nutrition-constants.ts`, JSON gerado) e
// todo número (TMB, TDEE, alvo, macros) vem pronto da API. `null` = não
// calculável ou não informado — nunca 0.

import type { NutritionCode } from './nutrition-constants';
import type { AdaptiveEnergyDay, AdaptiveEnergyState, TargetBalanceRangeData } from './nutrition-dashboard';

/** Código + texto pt-BR de uma limitação/erro do motor (a API já rotula). */
export type NutritionLimitation = { code: string; label: string };

/** Como o relógio informa as calorias do exercício (`adaptive_energy_labels.calorie_mode`); só no modo adaptativo. */
export type NutritionWatchCalorieMode = 'active' | 'gross' | 'unknown';

/** Parâmetros do modelo energético do plano; só existem no modo adaptativo. */
export type NutritionEnergyParams = { watch_calorie_mode: NutritionWatchCalorieMode };

/** Configuração do plano no vocabulário do motor (`PlanSettings.to_dict`). */
export type NutritionPlanSettings = {
  strategy: NutritionCode;
  advanced: boolean;
  protein_g_per_kg: number;
  protein_basis: NutritionCode;
  fat_kcal_share: number;
  weekly_rate_share: number | null;
  surplus_share: number | null;
  carb_min_g_per_kg: number | null;
  bmr_formula: NutritionCode;
  tdee_mode: NutritionCode;
  activity_level: NutritionCode | null;
  /** Fator de atividade informado (#587); `null` = pela escala do nível. */
  activity_factor?: number | null;
  /** kcal por passo do modo NEAT (#591); `null` = padrão do motor (peso e altura). */
  kcal_per_step?: number | null;
  /** Equilíbrio semanal (#598) como gravado; `weekly_balance_active` = vale no modo e sem gramas manuais. */
  weekly_balance?: boolean;
  weekly_balance_floor_kcal?: number | null;
  weekly_balance_cap_kcal?: number | null;
  weekly_balance_active?: boolean;
  meals_per_day: number | null;
  goal_body_fat_percent: number | null;
  goal_weight_kg: number | null;
  carb_cycling_enabled: boolean;
  /** Prioridade de macros (N2); código de `MACRO_PRIORITY_OPTIONS`. */
  macro_priority: NutritionCode;
  /** Gramas manuais do dia (D6) ou null. */
  manual_targets: NutritionManualTargets | null;
  /** Dias alto/normal/baixo (D5): chave = dia 0..6 (segunda = 0), valor = código de `DAY_KIND_OPTIONS`. */
  cycle_days: Record<string, NutritionCode> | null;
  /** Política do ciclo (#242); código de `CARB_CYCLE_POLICY_OPTIONS`. Respostas antigas em cache podem não trazer. */
  carb_cycle_policy?: NutritionCode;
  /** Protocolo de diet break (#385, L93c2); só tem efeito no cutting. Respostas antigas podem não trazer. */
  break_protocol?: NutritionCode;
  /** Dias de refeed da semana (0 = segunda); só tem efeito no cutting. */
  refeed_weekdays?: number[];
  /** Ajuste de kcal/dia da manutenção (N7; 0 = sem ajuste). Quem o muda é o check-in semanal. */
  maintenance_kcal_adjust?: number;
  /** `null` nos legados e no adaptativo com o padrão do motor (`default_watch_calorie_mode`); o formulário usa o padrão. */
  energy_params?: NutritionEnergyParams | null;
  /** Versão do algoritmo gravada na publicação do adaptativo; null nos legados e nos rascunhos. */
  energy_model_version?: string | null;
  /** Ajuste calórico percentual (#372): só vem com o modo ligado. */
  calorie_balance?: NutritionCalorieBalance | null;
  /** Gordura em g/kg de nível de plano (#450); `null`/ausente = gordura em % das kcal (`fat_kcal_share`). */
  fat_g_per_kg?: number | null;
};

/** Ajuste calórico percentual (#372, `plan.CalorieBalance.to_dict`): `share` em fração (0,1 = 10% do gasto). */
export type NutritionCalorieBalance = { share: number; fat_g_per_kg: number };

/** O que a meta de hoje usou no modo percentual (prévia `calorie_balance`), tudo do motor. */
export type NutritionCalorieBalanceReference = Omit<NutritionCalorieBalance, 'share'> & {
  /** Ausente/null na gordura em g/kg de nível de plano (#450): não há ajuste percentual. */
  share?: number | null;
  protein_g_per_kg: number;
  tdee_kcal: number | null;
  weight_kg: number | null;
  weight_date: string | null;
};

/** `manual_targets` com o modo percentual: só a chave `calorie_balance` (sem gramas). Vazio vai `null`; a API recusa. */
export type NutritionCalorieBalanceInput = { calorie_balance: { share: number | null; fat_g_per_kg: number | null } };

/** `manual_targets` com a gordura em g/kg de nível de plano (#450): só a chave `fat_g_per_kg`. Vazio vai `null`; a API recusa. */
export type NutritionFatGPerKgInput = { fat_g_per_kg: number | null };

/** Gramas manuais de proteína, carboidrato e gordura. */
export type NutritionManualTargets = {
  protein_g: number;
  carb_g: number;
  fat_g: number;
  /** Código de `MANUAL_TRAINING_MODE_OPTIONS`: metas fixas todo dia ou somar o treino do dia em carboidrato. */
  training_mode: NutritionCode;
};

/** Gramas manuais como o formulário envia: campo vazio vai `null` e a API recusa com o código do motor. */
export type NutritionManualTargetsInput = { protein_g: number | null; carb_g: number | null; fat_g: number | null };

/** `GET /nutrition/plans` (itens), `POST/PUT` e `plan` das demais respostas. */
export type NutritionPlan = NutritionPlanSettings & {
  id: number;
  user_id: number;
  status: 'draft' | 'published';
  /** `draft` | `current` | `superseded` (rótulo em `PLAN_STATE_OPTIONS`). */
  state: NutritionCode;
  notes: string | null;
  engine_version: string | null;
  effective_from: string | null;
  superseded_at: string | null;
  /** Arquivar só oculta da lista (migração 105). Ausente em backend anterior = não arquivado. */
  archived?: boolean;
  archived_at?: string | null;
  /** Regra do backend (`plan.is_archivable_plan`): só o plano substituído e ainda visível. */
  can_archive?: boolean;
  published_at: string | null;
  created_by: number | null;
  published_by: number | null;
  created_at: string | null;
  updated_at: string | null;
};

export type NutritionPlanUser = { id: number; username: string; full_name: string | null };

export type NutritionPlanListResponse = { user: NutritionPlanUser; items: NutritionPlan[] };

/** `POST/PUT /nutrition/plans`: o plano e os avisos do motor (gramas manuais fora da faixa salvam com aviso, D6). */
export type NutritionPlanSaved = NutritionPlan & { warnings: NutritionLimitation[] };

/**
 * Corpo de `PUT /nutrition/plans/{id}` (`NutritionPlanSettingsIn`, `extra="forbid"`).
 * Campo `null` = default da estratégia no motor. Faixas e códigos são
 * validados pela API (400 com o código do motor).
 */
export type NutritionPlanSettingsPayload = {
  strategy: NutritionCode;
  advanced: boolean;
  protein_g_per_kg: number | null;
  fat_kcal_share: number | null;
  weekly_rate_share: number | null;
  surplus_share: number | null;
  carb_min_g_per_kg: number | null;
  bmr_formula: NutritionCode;
  tdee_mode: NutritionCode;
  activity_level: NutritionCode | null;
  /** Fator de atividade informado (#587); `null` = pela escala do nível. */
  activity_factor?: number | null;
  /** kcal por passo do modo NEAT (#591); `null` = padrão do motor (peso e altura). */
  kcal_per_step?: number | null;
  /** Equilíbrio semanal (#598): ausente em edição = herda o do plano; ausente em rascunho novo = ligado. */
  weekly_balance?: boolean;
  /** Piso diário em kcal; `null` = TMB. */
  weekly_balance_floor_kcal?: number | null;
  /** Teto diário em kcal; `null` = sem teto. */
  weekly_balance_cap_kcal?: number | null;
  meals_per_day: number | null;
  goal_body_fat_percent: number | null;
  goal_weight_kg: number | null;
  macro_priority: NutritionCode;
  manual_targets: NutritionManualTargetsInput | NutritionCalorieBalanceInput | NutritionFatGPerKgInput | null;
  /** Como as gramas manuais convivem com o treino; null quando não há gramas manuais. */
  manual_training_mode: NutritionCode | null;
  cycle_days: Record<string, NutritionCode> | null;
  /** Política do ciclo; com ciclo vai sempre explícita, sem ciclo `null`. */
  carb_cycle_policy?: NutritionCode | null;
  /** Só no cutting: fora dele a chave não vai (o backend herda/descarta). */
  break_protocol?: NutritionCode | null;
  refeed_weekdays?: number[] | null;
  /** Preserva o ajuste da manutenção que o check-in gravou (a tela não o edita); null fora da manutenção. */
  maintenance_kcal_adjust?: number | null;
  /** Só no modo adaptativo: legados NÃO enviam a chave. */
  energy_params?: NutritionEnergyParams | null;
  notes: string | null;
};

/** Corpo de `POST /nutrition/plans` (`NutritionPlanIn`); sem `user_id`, o próprio usuário. */
export type NutritionPlanPayload = NutritionPlanSettingsPayload & { user_id?: number };

/** Corpo de `POST /nutrition/plans/{id}/publish` (`NutritionPlanPublishIn`): obrigatório, pode ser null. */
export type NutritionPlanPublishPayload = { expected_current_id: number | null; expected_updated_at?: string | null };

/** Janela de materialização do motor (`daily_target.TargetWindow`). */
export type NutritionTargetWindow = { date_from: string; date_to: string; create_until: string };

/** Corpo de `POST /nutrition/targets/recompute` (`NutritionTargetsRecomputeIn`). */
export type NutritionRecomputePayload = { user_id?: number; date_from: string; date_to: string | null };

/** Sujeito do dia (`subject.ResolvedSubject.to_dict`). */
export type NutritionSubject = {
  day: string;
  sex: NutritionCode | null;
  age_years: number | null;
  height_cm: number | null;
  weight_kg: number | null;
  body_fat_percent: number | null;
  fat_free_mass_kg: number | null;
  activity_level: NutritionCode | null;
  bmi: number | null;
  body_fat_method: NutritionCode | null;
  body_fat_date: string | null;
  weight_date: string | null;
  ffm_age_days: number | null;
  ffm_kg: number | null;
  fat_mass_kg: number | null;
  scale_bmr_kcal: number | null;
  limitations: string[];
};

/** Fração (0-1) das kcal de cada macro, pelo motor (`manual_targets.macro_kcal_shares`). */
export type NutritionMacroKcalShares = { protein: number; carb: number; fat: number };

/** Dia do equilíbrio semanal (#598), tudo calculado pela API. */
export type NutritionWeeklyBalanceDay = {
  local_date: string;
  tdee_kcal: number | null;
  kcal: number | null;
  floor_applied: boolean;
  cap_applied: boolean;
  /** Dia passado com meta gravada: não muda. */
  fixed: boolean;
  /** #623: dia de fase de manutenção (refeed/diet break), fora da redistribuição. */
  phase_fixed?: boolean;
};

/** Bloco `weekly_balance` da meta e da prévia; só vem com o equilíbrio ativo. */
export type NutritionWeeklyBalance = {
  weekly_target_kcal: number | null;
  mean_target_kcal: number | null;
  mean_expenditure_kcal: number | null;
  /** Rótulo pronto da API para o gasto médio (dias em aberto). */
  mean_expenditure_label?: string;
  floor_kcal: number | null;
  cap_kcal: number | null;
  limitations: NutritionLimitation[];
  days: NutritionWeeklyBalanceDay[];
  /** #623: decomposição do déficit, em kcal/semana (positivo = abaixo do gasto); pronta da API. */
  prescribed_weekly_deficit_kcal?: number | null;
  phase_discount_kcal?: number | null;
  /** Positivo = o ciclo de carboidratos somou kcal (menos déficit). */
  cycle_delta_kcal?: number | null;
  target_weekly_deficit_kcal?: number | null;
  /** Fração do peso por semana, sem arredondamento. */
  effective_weekly_rate?: number | null;
  configured_rate?: number | null;
  energy_density_kcal_per_kg?: number | null;
};

/** Meta de um dia — calculada (preview) ou materializada (`nutrition_daily_targets`). */
export type NutritionDayTarget = {
  /** Só na prévia do plano; `null` sem energia. */
  macro_kcal_shares?: NutritionMacroKcalShares | null;
  local_date: string;
  plan_id: number | null;
  day_kind: NutritionCode;
  /** Política aplicada no dia (#242); ausente em respostas antigas. */
  carb_cycle_policy?: NutritionCode;
  /** Prioridade do dia (#272): rótulo e explicação prontos da API; ausentes/null em dia antigo ou indisponível. */
  nutrition_priority?: NutritionCode | null;
  nutrition_priority_label?: string | null;
  nutrition_priority_explanation?: string | null;
  is_training_day: boolean;
  /** `false` = dia futuro: o treino ainda não entrou no gasto. */
  training_known: boolean;
  phase_kind: NutritionCode | null;
  kcal: number | null;
  protein_g: number | null;
  carbs_g: number | null;
  fat_g: number | null;
  fiber_g: number | null;
  water_ml: number | null;
  bmr_kcal: number | null;
  bmr_formula: NutritionCode;
  tdee_kcal: number | null;
  training_kcal: number | null;
  training_kcal_nature: NutritionCode | null;
  limitations: NutritionLimitation[];
  /** Equilíbrio semanal (#598); só com o equilíbrio ativo. */
  weekly_balance?: NutritionWeeklyBalance | null;
  engine_version: string | null;
  computed_at: string | null;
  /** Congelada: já não muda (lag do motor após o dia). */
  frozen: boolean;
  /** L4: meta calculada depois do congelamento (o dia passou sem meta), marcada pelo motor. */
  backfilled?: boolean;
};

/** Parcela de atividade somada no NEAT (#591), com a natureza da fonte e o repouso descontado. */
export type NutritionNeatActivityParcel = {
  code: string;
  energy_nature: 'net' | 'gross';
  gross_kcal: number;
  resting_discount_kcal: number;
  kcal: number;
  rest_not_discounted: boolean;
};

/** `target.tdee.neat` (#591): passos usados e origem, coeficiente e origem, kcal dos passos. */
export type NutritionNeatParts = {
  /** `null` sem nenhum registro de passos: o coeficiente continua valendo. */
  steps: number | null;
  steps_source: 'day' | 'avg7' | null;
  steps_last_date: string | null;
  kcal_per_step: number;
  kcal_per_step_source: 'informed' | 'default';
  kcal_per_step_nature: 'net';
  neat_kcal: number | null;
  activity_parcels: NutritionNeatActivityParcel[];
};

export type NutritionTdeeBreakdown = {
  /** `energy_nature_label` e `resting_discount_kcal` só no modo NEAT (#591). */
  parts: Array<{ code: string; label: string; kcal: number; energy_nature_label?: string; resting_discount_kcal?: number | null; detail_label?: string | null }>;
  notes: Array<{ code: string; label: string }>;
  total_kcal: number;
};

/**
 * Gasto estimado × balança (#643, dono: `domain/nutrition/expenditure_check`): números e textos prontos;
 * sem dados, os números vêm `null` e `sentence` explica.
 */
export type ExpenditureCheckWindow = {
  window_days: number;
  /** Dias que entraram na conta; ausente em retrato antigo. */
  used_days?: number;
  status: 'within_margin' | 'estimate_above' | 'estimate_below' | 'insufficient_data';
  estimated_kcal: number | null;
  implied_kcal: number | null;
  divergence_kcal: number | null;
  margin_kcal: number | null;
  imprecise: boolean;
  limitations: Array<{ code: string; label: string }>;
  status_label: string;
  /** Período que entrou na conta, pronto para o cabeçalho. */
  title: string;
  sentence: string;
  imprecise_label: string | null;
};

export type ExpenditureCheckData = {
  windows: ExpenditureCheckWindow[];
  shadow_base: {
    kcal: number | null;
    confidence_level: string | null;
    last_update_day: string | null;
    algorithm_version: string | null;
    confidence_level_label: string | null;
    sentence: string;
  };
};

/** Retrato gravado no check-in: o valor daquela data. */
export type ExpenditureCheckSnapshot = ExpenditureCheckData & { recorded_label: string };

/** `GET /nutrition/expenditure-check`. `applicable` falso = não mostrar nada. */
export type ExpenditureCheckResponse = {
  user: { id: number; username: string; full_name: string | null };
  today: string;
  applicable: boolean;
  check: ExpenditureCheckData | null;
  unavailable_label: string | null;
};

/** Meta de hoje com o detalhe de cada etapa do motor (preview). */
export type NutritionTargetDetail = NutritionDayTarget & {
  bmr: { kcal: number | null; formula: NutritionCode; requested_formula: NutritionCode; ffm_kg: number | null };
  scale_comparison: { formula_kcal: number; scale_kcal: number; deviation_share: number; warn: boolean } | null;
  tdee: {
    kcal: number | null;
    mode: NutritionCode;
    activity_factor: number | null;
    /** Origem do fator (#587): digitado no plano ou pela escala; `null` sem fator. Ausente em backend antigo. */
    activity_factor_source?: 'informed' | 'level' | null;
    /** Base TMB × fator em kcal, pronta do motor (#587). */
    base_kcal?: number | null;
    /** Rótulo pronto, ex.: "fator 1,11 (informado)" (#587). */
    activity_factor_label?: string | null;
    bmr_kcal: number | null;
    training_kcal: number | null;
    /** Composição do NEAT (#591); só no modo `neat_steps`; sem passos traz só o coeficiente (`steps` e `neat_kcal` null). */
    neat?: NutritionNeatParts | null;
    /** Texto pronto da composição do NEAT (#591); `null` fora do NEAT; sem passos traz só o coeficiente. */
    neat_label?: string | null;
  };
  /** Composição do gasto total pronta do motor (soma das parcelas = total); ausente em backend antigo. */
  tdee_breakdown?: NutritionTdeeBreakdown | null;
  /** Retrato do gasto adaptativo do dia; só no plano adaptativo (mesmo formato do `state` do cartão do dashboard). */
  energy?: AdaptiveEnergyState | null;
  training: { kcal: number | null; kcal_nature: NutritionCode | null; nature: string | null; quality: string | null };
  kcal_target: {
    kcal: number | null;
    delta_kcal: number | null;
    rate_applied: number | null;
    clamped_by: NutritionLimitation[];
    limitations: string[];
  };
  macros: Record<string, unknown>;
  /** Diferença REAL entre a meta do dia e o gasto total (negativa = déficit), já com gramas manuais, ciclo e prioridade. */
  kcal_delta: number | null;
  protein_per_meal_g: number | null;
};

/** Meta de %G e peso correspondente (motor: `phases`, `body_composition`). */
export type NutritionGoal = {
  goal_body_fat_percent: number | null;
  goal_body_fat_is_default: boolean;
  goal_weight_kg: number | null;
  target_weight_for_goal_kg: number | null;
  should_stop: boolean | null;
};

/** `POST /nutrition/plans/{id}/preview` (200). */
export type NutritionPlanPreview = {
  plan: NutritionPlan;
  user: NutritionPlanUser;
  today: string;
  engine_version: string;
  subject: NutritionSubject;
  target: NutritionTargetDetail;
  goal: NutritionGoal;
  week: NutritionDayTarget[];
  /** Dias (ISO) que a publicação de hoje de fato cria: do dia de hoje ao fim da semana. */
  publish_days: string[];
  limitations: NutritionLimitation[];
  /** Projeção até o alvo do plano (`phases.project_goal`), toda calculada pela API. */
  projection: NutritionProjection;
  /** Bloqueios do motor (salvar já os recusaria): a tela desabilita Publicar com o motivo. */
  blocking: NutritionLimitation[];
  can_publish: boolean;
  /** Avisos que não impedem salvar nem publicar (ritmo derivado fora da faixa, gramas fora da faixa). */
  warnings: NutritionLimitation[];
  /** Checagem das gramas manuais contra o seu peso (null sem gramas manuais). */
  manual_check: NutritionManualCheck | null;
  /** Referência do ajuste percentual (#372); null sem o modo, ausente em backend antigo. */
  calorie_balance?: NutritionCalorieBalanceReference | null;
  /** Uso do cálculo adaptativo mostrado (`live` | `preview`) e o texto pronto; null fora do plano adaptativo, ausente em backend antigo. */
  adjustment_usage?: string | null;
  adjustment_usage_label?: string | null;
};

/** Um valor comparado (`plan_comparison.compare_value`): `diff` = rascunho − vigente e `diff_percent` sobre o vigente, prontos da API. */
export type NutritionComparedValue = {
  current: number | null;
  draft: number | null;
  diff: number | null;
  diff_percent: number | null;
};

export type NutritionComparisonContext = {
  day_kind: NutritionCode | null;
  is_training_day: boolean | null;
  carb_cycle_policy: NutritionCode | null;
};

/** Um dia comparado (`plan_comparison.compare_day`). */
export type NutritionComparisonDay = {
  local_date: string | null;
  values: Record<'kcal' | 'protein_g' | 'carbs_g' | 'fat_g', NutritionComparedValue>;
  current_context: NutritionComparisonContext;
  draft_context: NutritionComparisonContext;
  differs: boolean;
};

/** `POST /nutrition/plans/{id}/comparison` (#344): prévia do rascunho × a do vigente, mesma semana, sem gravar. */
export type NutritionPlanComparison = {
  status: 'ok' | 'no_current' | 'same_plan' | 'partial';
  /** Códigos (`current_failed:<cod>`, `draft_failed:<cod>`, `current_blocking`, `draft_blocking`, `reference_date_mismatch`). */
  reasons: string[];
  today: string;
  current: NutritionPlanPreview | null;
  draft: NutritionPlanPreview | null;
  comparison: {
    today: string | null;
    target: NutritionComparisonDay;
    days: NutritionComparisonDay[];
    only_current: string[];
    only_draft: string[];
  } | null;
};

/** `phases.GoalProjection.to_dict` + os motivos rotulados. */
export type NutritionProjection = {
  /** Código de `PROJECTION_STATUS_OPTIONS`. */
  status: NutritionCode;
  goal_kind: NutritionCode | null;
  current: number | null;
  target: number | null;
  target_weight_kg: number | null;
  weeks: number | null;
  eta_date: string | null;
  progress_percent: number | null;
  weekly_rate_share: number | null;
  reasons: string[];
  reason_items: NutritionLimitation[];
  /** Ritmo semanal em % do peso, pronto (calculado pela API). */
  weekly_rate_percent: number | null;
  /** Alvo de %G supõe a massa magra atual constante: o prazo é um limite inferior (otimista). */
  is_minimum_estimate: boolean;
};

/** `manual_targets.FieldCheck.to_dict`. */
export type NutritionManualField = {
  field: string;
  value: number | null;
  /** Código de `RANGE_STATUS_OPTIONS`. */
  status: NutritionCode;
  metric: string | null;
  metric_value: number | null;
  recommended: number[] | null;
  codes: string[];
  /** Texto pt-BR de cada código (avisos e bloqueios do motor). */
  code_items: NutritionLimitation[];
  label: string;
  base: string | null;
};

/** `manual_targets.ManualTargetsCheck.to_dict`. */
export type NutritionManualCheck = {
  kcal: number | null;
  fields: NutritionManualField[];
  status: NutritionCode;
  can_save: boolean;
  limitations: string[];
};

/** `GET /nutrition/cycle-days/from-template` ("puxar do Modelo", D5). */
export type NutritionCycleFromTemplate = {
  user_id: number;
  template: { id: number; name: string | null } | null;
  /** Dias 0..6 (segunda = 0) com treino no Modelo. */
  training_weekdays: number[] | null;
  cycle_days: Record<string, NutritionCode> | null;
  cycles: boolean;
  notes: NutritionLimitation[];
};

/** `detail` do 422 do preview/publish: dados do aluno que faltam. */
export type NutritionSubjectIncompleteDetail = {
  error: 'nutrition_subject_incomplete';
  message: string;
  missing: NutritionLimitation[];
  subject: NutritionSubject;
};

/** `detail` do 400 de validação do plano. */
export type NutritionInvalidPlanDetail = { error: 'invalid_plan'; message: string; errors: NutritionLimitation[] };

/** `POST /nutrition/plans/{id}/publish` (200). */
export type NutritionPublishResponse = {
  plan: NutritionPlan;
  window: NutritionTargetWindow;
  targets: NutritionDayTarget[];
};

/** `POST /nutrition/targets/recompute` (200). */
export type NutritionRecomputeResponse = NutritionTargetWindow & {
  user_id: number;
  targets: NutritionDayTarget[];
};

/** `GET /nutrition/me/plan` (200). */
export type NutritionMyPlan = {
  plan: NutritionPlan;
  today: string;
  subject: NutritionSubject;
  goal: NutritionGoal;
  today_target: NutritionDayTarget | null;
  week: { local_date: string; target: NutritionDayTarget | null }[];
  missing: NutritionLimitation[];
  /** Retrato do gasto adaptativo de hoje (só no plano adaptativo); ausente em backend antigo. */
  energy?: AdaptiveEnergyState | null;
};

// ---------------------------------------------------------------------------
// Catálogo de alimentos (Lote L3a): respostas de `api/app/nutrition_foods.py`.
// Valores por 100 g/ml com os códigos da RDC 429 do motor
// (`FOOD_PER_100_FIELDS`); `null` = a fonte não informa (nunca 0 inventado).
// Permissões vêm prontas da API (`nutrition_access`, decisão D-G).
// ---------------------------------------------------------------------------

export type FoodPer100 = Record<string, number | null>;

export type FoodServing = {
  serving_size: number | null;
  household_measure: string | null;
  servings_per_package: number | null;
};

export type FoodPermissions = { can_edit: boolean; can_add_portion: boolean; can_promote: boolean; can_delete?: boolean };

/**
 * Origem de valores do alimento que NÃO vieram da fonte da linha (M85,
 * `catalog.FieldSource`): hoje, os campos "em reavaliação" da TACO preenchidos
 * com o USDA FoodData Central. `note` e `detail` são frases prontas do motor
 * (`labels`); a tela só exibe.
 */
export type FoodFieldSource = {
  /** Códigos da RDC 429 (`FOOD_PER_100_FIELDS`) cujos valores vieram desta origem. */
  fields: string[];
  /** Código de `FOOD_SOURCE_OPTIONS` (usda...). */
  source: NutritionCode;
  source_label: string;
  source_id: string | null;
  source_version: string | null;
  name: string | null;
  /** Data da consulta à fonte (ISO). */
  retrieved_on: string | null;
  reason: string | null;
  citation: string | null;
  license: string | null;
  note: string;
  /** Nome na fonte, citação, licença e data da consulta, prontos para o tooltip. */
  detail: string;
};

export type FoodOrigin = { code: string; label: string };

export type FoodItem = {
  id: number;
  /** Código de `FOOD_SOURCE_OPTIONS` (taco, user...). */
  source: NutritionCode;
  source_id: string | null;
  source_version: string | null;
  /** Origem para a lista (IA, rótulo, código de barras, digitado...): decidida pelo motor; a tela só exibe. */
  origin?: FoodOrigin | null;
  barcode: string | null;
  name: string;
  brand: string | null;
  category: string | null;
  /** Base da tabela: código de `FOOD_BASIS_OPTIONS` (g | ml). */
  basis: NutritionCode;
  per_100: FoodPer100;
  /** Quantidade (g/ml) a que a tabela digitada se refere; 100 em alimento antigo ou por 100. Vem da API. */
  table_base_amount: number;
  /** Os mesmos campos de `per_100` na base digitada (pronto do motor); a edição reabre com ele. */
  per_table_base: FoodPer100;
  serving: FoodServing;
  /** Porção que a tela traz preenchida (editável) ao adicionar à refeição; decidida pelo motor. `null` = campo vazio. */
  default_portion?: { quantity: number; unit: NutritionCode } | null;
  license: string | null;
  citation: string | null;
  /** Valores que vieram de outra fonte (ex.: USDA nos campos "em reavaliação" da TACO); `[]` = todos da linha. */
  field_sources: FoodFieldSource[];
  is_public: boolean;
  is_own: boolean;
  is_active: boolean;
  permissions: FoodPermissions;
  created_at: string | null;
  updated_at: string | null;
};

/** Item de `GET /nutrition/foods/search`: nota e pré-seleção do motor (`food_text`). */
export type FoodSearchItem = FoodItem & {
  score: number;
  auto_accept: boolean;
  /** Preferido do usuário (N3): a API já põe os preferidos primeiro, antes do corte da lista. */
  is_favorite?: boolean;
};

export type FoodSearchResponse = { query: string; normalized: string; items: FoodSearchItem[] };

/** `visible` (públicos + os meus) ou `private_all` (admin: privados de todos, para promover). */
export type FoodSearchScope = 'visible' | 'private_all';

export type FoodPortion = {
  id: number;
  food_id: number;
  label: string;
  /** Quantidade na base do alimento (g, ou ml quando `basis` = ml). */
  amount: number;
  source: NutritionCode;
  is_public: boolean;
  is_own: boolean;
};

/** `GET /nutrition/foods/{id}`. */
export type FoodDetail = FoodItem & { portions: FoodPortion[] };

/** `POST /nutrition/foods` (201) e `PUT /nutrition/foods/{id}`: avisos do motor (não bloqueiam). */
export type FoodSaveResponse = FoodItem & {
  warnings: NutritionLimitation[];
  atwater: { declared_kcal: number; computed_kcal: number; deviation_share: number | null; consistent: boolean } | null;
};

/**
 * Corpo de `POST /nutrition/foods` e `PUT /nutrition/foods/{id}` (`FoodItemIn`,
 * `extra="forbid"`): nome, marca, categoria, base, os campos por 100 da RDC 429
 * e os da porção do rótulo. Obrigatórios e faixas são da API (400 com o código).
 */
export type FoodItemPayload = Record<string, string | number | null>;

/** Corpo de `POST /nutrition/foods/{id}/portions` (`FoodPortionIn`). */
export type FoodPortionPayload = { label: string; amount: number };

// ---------------------------------------------------------------------------
// Fontes externas do catálogo (Lote L3b): respostas de
// `api/app/nutrition_external_foods.py`. Mapeamento, conversões e validação
// são do motor (`domain/nutrition/external_sources`); aqui só o formato.
// ---------------------------------------------------------------------------

/** Alimento gravado/lido de uma fonte externa (OFF ou USDA), com os avisos do motor. */
export type ExternalFoodResponse = FoodSaveResponse & {
  /** Código de barras: `true` quando o produto já estava no catálogo (nenhuma consulta nova ao OFF). */
  from_cache?: boolean;
  /** Importação do USDA: `false` quando o item já tinha sido importado (idempotente). */
  created?: boolean;
  /** Código de barras: `true` = alimento salvo (cache ou existente). */
  persisted?: boolean;
};

/**
 * Código de barras, dado novo do OFF (#444): prévia mapeada pelo motor, NÃO gravada (`id: null`). O cadastro só
 * acontece depois da revisão, em `POST /nutrition/foods/barcode/{ean}`.
 */
export type BarcodePreview = Omit<ExternalFoodResponse, 'id' | 'persisted' | 'permissions' | 'per_table_base' | 'table_base_amount'> & {
  id: null;
  persisted: false;
  permissions?: FoodPermissions;
  per_table_base?: FoodPer100;
  table_base_amount?: number;
};

export type BarcodeLookupResponse = ExternalFoodResponse | BarcodePreview;

/** Item de `GET /nutrition/foods/usda/search`: nome em inglês e campos por 100 g já mapeados pelo motor. */
export type UsdaSearchItem = {
  fdc_id: number;
  name: string | null;
  /** Código de `USDA_DATA_TYPE_OPTIONS` (Foundation, SR Legacy). */
  data_type: NutritionCode;
  category: string | null;
  basis: NutritionCode;
  per_100: FoodPer100;
  energy_origin: string | null;
};

export type UsdaSearchResponse = { query: string; total_hits: number | null; items: UsdaSearchItem[] };

/** Item de `GET /nutrition/foods/fatsecret/search` (edição Basic: só nome, marca e descrição). */
export type FatSecretSearchItem = {
  food_id: string;
  name: string;
  brand: string | null;
  food_type: string | null;
  description: string | null;
};

/** `unavailable` = fonte fora do ar ou sem cota: `items` vem vazio e não é erro. */
export type FatSecretSearchResponse = {
  query: string;
  total_hits: number | null;
  items: FatSecretSearchItem[];
  unavailable: boolean;
  attribution: { text: string; url: string };
};

// ---------------------------------------------------------------------------
// Diário de refeições (Lote L4): respostas de `api/app/nutrition_meals.py` e
// `api/app/nutrition_days.py`. Nutrientes com os códigos da RDC 429 do motor
// (`NUTRIENT_FIELDS`); `null` = desconhecido (nunca 0). Totais, balanço,
// semana e kcal do treino vêm prontos do motor; a tela só exibe.
// ---------------------------------------------------------------------------

export type NutrientValues = Record<string, number | null>;

/** Total de uma refeição ou do dia (`meal_math.NutritionTotals`): campo em
 * `incomplete_fields` = há alimento sem esse valor; o número é um mínimo. */
export type NutritionTotals = {
  nutrients: NutrientValues;
  incomplete_fields: string[];
  complete: boolean;
  /** Código de `MEAL_NATURE_OPTIONS` (DERIVED, ESTIMATED, USER_ENTERED, MIXED). */
  nature: NutritionCode | null;
  item_count: number;
  limitations: NutritionLimitation[];
};

export type MealItem = {
  /** `null` no preview de um item novo. */
  id: number | null;
  position: number;
  food_id: number | null;
  portion_id: number | null;
  portion_label: string | null;
  label: string;
  /** `null` no lançamento rápido (não tem quantidade). */
  quantity: number | null;
  /** Código de `UNIT_OPTIONS`. */
  unit: NutritionCode;
  /** Quantidade na base do alimento (g ou ml), resolvida pelo motor; `null` no lançamento rápido. */
  amount: number | null;
  basis: NutritionCode;
  nutrients: NutrientValues;
  nature: NutritionCode;
  limitations: NutritionLimitation[];
  food_source: NutritionCode | null;
  citation: string | null;
  /** Origem dos valores do alimento congelada no item (M85); `[]` em itens gravados antes. */
  field_sources: FoodFieldSource[];
  /** Nota do casamento da leitura por IA (L5b); `null` no item manual ou estimado. */
  match_confidence?: number | null;
  /** Lançamento rápido: nome e os valores informados; `null` nos demais itens. */
  quick_entry?: QuickEntrySnapshot | null;
};

/** Lançamento rápido gravado (`item.quick_entry`): valores informados, sem peso (`weight_g` só em item antigo). */
export type QuickEntrySnapshot = {
  name: string;
  weight_g?: number;
  nutrients: NutrientValues;
};

/** Corpo do lançamento rápido (`MealItemIn.quick_entry`): nome e os 4 valores informados, sem peso. */
export type QuickEntryPayload = {
  name: string;
  /** Só reenvio do peso de item antigo; a tela não pede peso. */
  weight_g?: number;
  energy_kcal: number;
  protein_g: number;
  carbohydrates_g: number;
  total_fat_g: number;
};

/** `GET /nutrition/meals/slot-for-time?time=HH:MM`: a refeição da hora, decidida pelo motor. */
export type SlotForTime = { time: string; meal_slot: NutritionCode; meal_slot_label: string };

export type Meal = {
  id: number;
  user_id: number;
  local_date: string;
  meal_slot: NutritionCode;
  /** `HH:MM` ou `null`. */
  eaten_at: string | null;
  source: NutritionCode;
  /** Texto descrito na leitura por IA (L5b); `null` na refeição manual. */
  description_raw?: string | null;
  ai_job_id?: string | null;
  notes: string | null;
  totals: NutritionTotals;
  items: MealItem[];
  engine_version: string | null;
  created_at: string | null;
  updated_at: string | null;
};

/** Estimativa da IA por 100 g de um alimento fora do catálogo (`MealItemEstimateIn`, L5b):
 * a tela devolve o que a leitura entregou, sem calcular nada. */
export type MealItemEstimatePayload = {
  name: string;
  energy_kcal: number | null;
  protein_g: number | null;
  carbohydrates_g: number | null;
  total_fat_g: number | null;
  fiber_g: number | null;
};

/** Item do corpo de `POST/PUT /nutrition/meals` (`MealItemIn`, `extra="forbid"`): o FE nunca calcula macro.
 * Origem: um alimento do catálogo (`food_id`) OU a estimativa da IA (`estimate`; na edição, só o `id`). */
export type MealItemPayload = {
  /** Item já gravado da refeição (edição): reusa os valores congelados. */
  id?: number | null;
  food_id?: number | null;
  estimate?: MealItemEstimatePayload | null;
  /** Lançamento rápido: sem `food_id`, `quantity` nem `unit`. */
  quick_entry?: QuickEntryPayload | null;
  quantity?: number;
  unit?: NutritionCode;
  portion_id?: number | null;
  match_confidence?: number | null;
};

/** `PUT /nutrition/meals/{id}` (`MealBodyIn`). */
export type MealPayload = {
  local_date: string;
  meal_slot: NutritionCode;
  eaten_at: string | null;
  notes: string | null;
  items: MealItemPayload[];
};

/** `POST /nutrition/meals` (`MealIn`): `user_id` só quando admin/PT registra para um aluno;
 * `ai_job_id` e `description_raw` quando a refeição veio da leitura por IA (L5b). */
export type MealCreatePayload = MealPayload & {
  user_id?: number | null;
  ai_job_id?: string | null;
  /** Só a foto do prato (L10): `MEAL_PHOTO.meal_source`. */
  ai_source?: string | null;
  description_raw?: string | null;
};

/** `POST /nutrition/meals/preview` (`MealPreviewIn`): `meal_id` = refeição em edição. */
export type MealPreviewPayload = Omit<MealCreatePayload, 'meal_slot'> & {
  /** Pode faltar: os macros do item não dependem da refeição. */
  meal_slot: NutritionCode | null;
  meal_id?: number | null;
};

// ---------------------------------------------------------------------------
// Leitura da refeição por IA (Lote L5b): `POST /nutrition/meals/parse` (202) +
// polling em `GET /jobs/{id}`. A decisão de cada item é do motor (`meal_parse`).
// ---------------------------------------------------------------------------

/** `POST /nutrition/meals/parse` (`MealParseIn`). */
export type MealParsePayload = {
  text: string;
  local_date: string;
  meal_slot: NutritionCode | null;
  user_id?: number | null;
};

/** Cota de hoje de quem pede (`ai_usage.QuotaStatus`). */
export type AiQuota = { feature: string; limit: number; used: number; remaining: number; allowed: boolean };

/** Candidato do catálogo para um item lido, na ordem da nota do motor. */
export type MealParseCandidate = {
  candidate_id: number;
  food_id: number;
  name: string;
  score: number;
  auto_accept: boolean;
  basis: NutritionCode | null;
  source: NutritionCode | null;
  brand: string | null;
};

/** Um item lido: o que a IA entendeu, a decisão do motor e a proposta (alimento ou estimativa + quantidade). */
export type MealParseItem = {
  index: number;
  ai: {
    name: string;
    quantity: number | null;
    unit: NutritionCode | null;
    grams_estimate: number | null;
    preparation: string | null;
    confidence: number | null;
  };
  /** Código de `MEAL_PARSE_STATUS_OPTIONS`. */
  status: NutritionCode;
  candidates: MealParseCandidate[];
  /** Alimento pré-selecionado pelo motor (aceite automático) ou `null`. */
  food_id: number | null;
  match_confidence: number | null;
  quantity: number | null;
  unit: NutritionCode;
  estimate: MealItemEstimatePayload | null;
  candidate_for_catalog: boolean;
  /** A proposta do item é a estimativa da IA (decisão do motor). */
  uses_estimate: boolean;
  /** Confiança da IA abaixo do limiar do motor (calculado no backend). */
  low_confidence?: boolean;
  limitations: NutritionLimitation[];
};

/** `result` do job da leitura. */
export type MealParseResult = {
  items: MealParseItem[];
  limitations: NutritionLimitation[];
  notes: string | null;
  job_id: string | null;
  user_id: number;
  local_date: string | null;
  meal_slot: NutritionCode | null;
  model: string | null;
  prompt_version: string;
  engine_version: string;
};

/** `POST /nutrition/meals/photo` (`MealPhotoUploadIn`, L10): fotos reduzidas (1 a `MEAL_PHOTO.images_per_reading`) em base64 sem padding. */
export type MealPhotoPayload = {
  images_base64: string[];
  local_date: string;
  meal_slot: NutritionCode | null;
  user_id?: number | null;
  /** Descrição opcional da refeição (limite `MEAL_PHOTO.description_max_chars`); só vai quando preenchida. */
  description?: string;
  /** Peso total opcional em gramas (inteiro, teto `MEAL_PHOTO.total_grams_max`); só vai quando preenchido. */
  total_grams?: number;
};

/** `POST /nutrition/meals/photo` (202): o job e o prazo do polling (em segundos). */
export type MealPhotoDispatch = { job_id: string; status: string; poll_timeout_seconds: number | null };

/** Resultado do job da foto: a forma da leitura por texto, com o que a IA viu. Sem itens
 * (foto sem comida ou não identificada), o motivo vem em `limitations`. */
export type MealPhotoResult = Omit<MealParseResult, 'items'> & {
  items: MealPhotoItem[];
  plate_status: NutritionCode;
  /** Principal incerteza da leitura (`MEAL_PHOTO.uncertainties`); ausente na leitura v1. */
  main_uncertainty?: NutritionCode | null;
  /** Quantas fotos o servidor leu (ausente na leitura antiga: uma). */
  photos_read?: number;
};

/** Item da foto: a natureza da proposta (`MEAL_NATURE_OPTIONS`), `null` enquanto a pessoa não escolher.
 * Evidência, faixa e incerteza (v2) vêm do motor; ausentes na leitura v1. */
export type MealPhotoItem = MealParseItem & {
  nature: NutritionCode | null;
  evidence?: NutritionCode | null;
  grams_low?: number | null;
  grams_high?: number | null;
  uncertainty?: NutritionCode | null;
};

export type MealPreview = {
  user_id: number;
  local_date: string;
  /** `null` quando o preview foi pedido antes de escolher a refeição. */
  meal_slot: NutritionCode | null;
  items: MealItem[];
  totals: NutritionTotals;
  /** #730: fatia da meta do dia. `null` = falha no cálculo; ausente = API anterior. */
  target_share?: MealTargetShareData | null;
  engine_version: string;
};

/** Um nutriente da prévia (`weekly_budget.MealShareRow`): `before` = outras refeições do dia; `after` = before + meal. */
export type MealShareRow = {
  field: string;
  target: number | null;
  before: number;
  meal: number;
  after: number;
  /** Frações da meta; `null` sem meta ou com meta 0. */
  meal_share: number | null;
  after_share: number | null;
  remaining: number | null;
  excess: number | null;
  /** `false` = o valor é um mínimo (algum alimento sem o nutriente). */
  before_complete: boolean;
  meal_complete: boolean;
};
export type MealTargetShareData = { rows: MealShareRow[]; limitations: NutritionLimitation[] };

/** Um nutriente do dia: meta, ingestão (mínimo se incompleta), falta e fração da meta (`weekly_budget.BalanceRow`). */
export type BalanceRow = {
  field: string;
  target: number | null;
  intake: number | null;
  intake_complete: boolean;
  remaining: number | null;
  share: number | null;
  /** Partes do gráfico "consumido × a consumir" (N5): ingerido até a meta, falta e excesso, prontos do motor. */
  within_target: number | null;
  to_consume: number | null;
  excess: number | null;
  /** #730: consumido do dia (sem refeição: 0 e verdadeiro). Ausentes = API anterior. */
  consumed_share?: number | null;
  consumed_complete?: boolean;
};

export type DayBalance = {
  rows: BalanceRow[];
  tdee_kcal: number | null;
  /** Ingestão − gasto do dia (negativo = déficit); `null` sem gasto ou com ingestão incompleta. */
  energy_balance_kcal: number | null;
  limitations: NutritionLimitation[];
};

/** kcal do treino numa natureza (`energy_expenditure.TrainingKcal`). */
export type TrainingKcalValue = {
  kcal: number | null;
  /** Código de `TRAINING_KCAL_NATURE_OPTIONS` (reported, met). */
  kcal_nature: NutritionCode | null;
  nature: string | null;
  quality: string | null;
  limitations: string[];
};

export type TrainingSession = {
  id: number;
  name: string | null;
  calories_kcal: number | null;
  /** Proveniência (dono `domain/calories_source`): manual | intervals | null. */
  calories_source: string | null;
  calories_source_label: string | null;
  duration_seconds: number | null;
};

/** Uma natureza da kcal do treino na ordem da prioridade do motor, com o valor e se é a usada. */
export type TrainingKcalSide = { kcal_nature: NutritionCode; value: TrainingKcalValue; is_used: boolean };

/** Modelo de força por densidade do treino (#643, só em dia NEAT gravado com ele); `label` pronto do backend. */
export type StrengthModel = {
  model_version: string;
  met: number;
  density: number | null;
  minutes: number;
  duration_source: string;
  watch_kcal: number | null;
  label: string;
};

/** Cardio, caminhada e outras atividades do Intervals (fora do treino de força) somadas ao gasto do dia; pronto do motor. */
export type DayExtraActivity = {
  kcal: number;
  kcal_nature: NutritionCode | null;
  items: DayExtraActivityItem[];
};

/** Item de atividade extra. Os campos de líquido vêm prontos do motor (opcionais por compatibilidade com payload antigo). */
export type DayExtraActivityItem = {
  kind: string;
  calories_kcal: number | null;
  label: string | null;
  gross_kcal?: number | null;
  resting_discount_kcal?: number | null;
  /** O que somou ao gasto (0 se excluída). */
  net_kcal?: number | null;
  /** Código da exclusão (duplicada, acima do teto, sem kcal) ou null. */
  excluded_reason?: string | null;
  activity_id?: number | string | null;
  calorie_mode?: string | null;
  /** Só em força importada sem vínculo com treino do app, estimada pelo modelo (#643). */
  strength_model?: StrengthModel;
  /** Só presente quando uma correção manual foi aplicada. */
  correction?: { action: string; energy_kind?: string | null } | null;
  /** Só no modo NEAT, em cardio que gera passos (#603): `net_kcal` da linha é o `extra_kcal`. */
  step_session?: StepSession | null;
};

/** Conta da sessão com passos no modo NEAT, pronta do motor: líquido − crédito de passos = extra. */
export type StepSession = {
  activity_net_kcal: number;
  steps_credit_kcal: number;
  steps: number;
  steps_estimated: boolean;
  extra_kcal: number;
};

/** Rótulos da conta da sessão com passos (`labels.step_session`). */
export type StepSessionLabels = { activity_net: string; steps_credit: string; steps: string; steps_estimated: string; extra: string };

/** Atividade importada do Intervals que conta como treino realizado (ADR 0059); pronta do backend. */
export type RealizedImportedActivity = {
  id: number | string;
  name: string | null;
  kind: string | null;
  /** Início local (ISO). */
  start: string;
  duration_minutes: number | null;
  kcal: number | null;
};

export type DayTraining = {
  is_training_day: boolean;
  training_known: boolean;
  sessions: TrainingSession[];
  /** Informada × estimada por MET e a que o motor usa (`sides` já na ordem da prioridade). */
  comparison: {
    reported: TrainingKcalValue;
    estimated: TrainingKcalValue;
    used: TrainingKcalValue;
    /** kcal líquida do repouso da sessão que o motor somou (pronta do motor). */
    used_net_kcal?: number | null;
    sides: TrainingKcalSide[];
    /** Dia misto (sessão informada + sessão sem kcal): o usado é a soma por sessão e nenhum lado sozinho. */
    partial?: boolean;
    /** Explicação pronta do dia misto, só com `partial`; ausente em resposta antiga. */
    partial_label?: string;
    /** Modelo que gerou o lado estimado (#643); o do relógio vira referência. */
    strength_model?: StrengthModel;
  } | null;
  /** Como o gasto do dia foi montado (`classic`, `auto_synced`, `auto_fallback`) e o aviso do motor, quando há. */
  tdee_basis?: string;
  tdee_basis_note?: string | null;
  /** Bloco do treino: bruto, desconto de repouso e líquido usado (`kcal`), prontos do motor. */
  training_block?: { gross_kcal?: number | null; resting_discount_kcal?: number | null; kcal?: number | null };
  /** Rótulos prontos do motor (título do bloco e sufixo do líquido). */
  labels?: { activities_title: string; net_suffix: string; excluded_reasons: Record<string, string>; step_session?: StepSessionLabels };
  /** Atividades extras do dia (motor `extra_activity_kcal`); ausente em resposta antiga. */
  extra_activity?: DayExtraActivity;
  /** Treino + extra = total de atividade do dia, somado pelo motor (`total_kcal` nulo se o treino é desconhecido). */
  activity_kcal?: { training_kcal: number | null; extra_kcal: number; total_kcal: number | null };
  /** Treino previsto de hoje que vale (#385 L95a); `null` fora de hoje, com sessão concluída ou sem retrato. */
  planned_training?: PlannedTraining | null;
  /** Oferta do botão "Vou treinar hoje" (só hoje, sem sessão concluída e sem retrato). */
  planned_training_offer?: PlannedTrainingOffer | null;
  /** Dia passado congelado (#385 L95b): atividade que chegou depois e não entrou na meta; `label` pronto do backend. */
  late_activity?: LateActivity;
  /** Atividades importadas realizadas do dia; substituem o previsto. Ausente em resposta antiga. */
  realized_imported_activities?: RealizedImportedActivity[];
};

export type LateActivity = { kcal: number; label: string };

export type PlannedTrainingSource = 'button' | 'session_start';

export type PlannedTraining = {
  local_date?: string;
  slot: string | null;
  template_id: number | null;
  minutes: number | null;
  kcal: number | null;
  source: PlannedTrainingSource;
  created_at?: string | null;
};

/** Sugestão do backend: com `available` o slot e os minutos do próximo treino; sem, o código e o rótulo do motivo. */
export type PlannedTrainingOffer = {
  available: boolean;
  slot?: string | null;
  template_id?: number | null;
  minutes?: number | null;
  error?: string;
  message?: string;
};

export type DayLog = { notes: string | null; updated_at: string | null };

/** Decisão do motor sobre a meta do dia (`daily_target.TargetAction`). */
export type DayTargetAction = 'read' | 'materialize' | 'backfill' | 'skip';

/** Detalhe explicável do gasto do dia (`GET /nutrition/days/{date}` → `energy_detail`); cada bloco pode vir null. */
export type NutritionDayEnergyDetail = {
  /** Composição do gasto do dia montada pelo motor (mesmo formato de `tdee_breakdown`). */
  breakdown?: NutritionTdeeBreakdown | null;
  /** Atividades do dia normalizadas pelo motor, com o estado confirmado/pendente (mesmo formato de `adaptive_energy.days[]`). */
  activities?: AdaptiveEnergyDay | null;
  /** Retrato do gasto adaptativo do dia; só no plano adaptativo. */
  energy?: AdaptiveEnergyState | null;
};

/** Meta de um macro após o ajuste do dia (valores sem arredondar; `base` é a meta gravada). */
export type MacroTargetAdjustment = { base: number; adjusted: number; is_adjusted: boolean };
export type NutritionTargetAdjustment = {
  fat_g: MacroTargetAdjustment;
  carbs_g: MacroTargetAdjustment;
  /** Ausente em backend anterior ao transbordo para a proteína. */
  protein_g?: MacroTargetAdjustment;
};

/** `GET /nutrition/days/{date}`. */
export type NutritionDay = {
  /** Previsão de cardio de hoje dispensada (#606); só vem em hoje no plano NEAT, senão ausente. */
  cardio_forecast_dismissed?: boolean;
  /** Null sem meta; ausente em backend antigo. A meta ajustada já vem em `balance.rows[].target`. */
  target_adjustment?: NutritionTargetAdjustment | null;
  /** Faixa do balanço real da meta (#547); null fora do plano adaptativo ou sem meta; ausente em backend antigo. */
  target_balance_range?: TargetBalanceRangeData | null;
  user: NutritionPlanUser;
  local_date: string;
  today: string;
  target: NutritionDayTarget | null;
  target_action: DayTargetAction;
  target_notices: NutritionLimitation[];
  meals: Meal[];
  totals: NutritionTotals | null;
  balance: DayBalance;
  day_log: DayLog | null;
  training: DayTraining;
  /** Ausente em backend antigo; a tela do dia fica como antes sem ele. */
  energy_detail?: NutritionDayEnergyDetail | null;
  /** Fechamento manual do dia (Lote G); ausente em backend antigo. */
  closure?: DayClosure | null;
  /** Origem da completude do dia (`intake_rule` | `manual_close`); null se o dia não é completo. */
  completeness_source?: string | null;
};

/** `closure` do dia: se está fechado, quando e por quem (rótulo pronto do backend; ausente em API antiga). */
export type DayClosure = { closed: boolean; closed_at: string | null; source?: string | null; source_label?: string | null };

/** Corpo de `PUT /nutrition/days/{date}` (`NutritionDayIn`): substitui a linha do dia. */
export type DayLogPayload = { notes: string | null };

export type DayLogResponse = { user_id: number; local_date: string; day_log: DayLog | null };

export type WeekDay = {
  local_date: string;
  target: NutritionDayTarget | null;
  target_action: DayTargetAction;
  totals: NutritionTotals | null;
  /** kcal do dia só quando a energia do total é completa (`null` se incompleto ou sem refeição): a tela não decide. */
  intake_kcal: number | null;
  /** Dia com refeições de total completo (entra no banco e na aderência). */
  logged: boolean;
  /** Dia com refeição de total incompleto (fica fora do banco e da aderência). */
  intake_incomplete: boolean;
};

export type WeekReport = {
  days: string[];
  budget: { kcal: number | null; protein_g: number | null; carb_g: number | null; fat_g: number | null; days_with_target: number };
  bank: {
    balance_kcal: number | null;
    carryover_kcal: number | null;
    max_daily_carryover_kcal: number | null;
    max_weekly_bank_kcal: number | null;
    logged_days: number;
  };
  adherence: {
    kcal_share: number | null;
    protein_share: number | null;
    logged_days: number;
    valid_week: boolean;
    kcal_within_tolerance: boolean | null;
    protein_ok: boolean | null;
  };
  logged_days: string[];
  incomplete_days: string[];
  limitations: NutritionLimitation[];
};

/** `GET /nutrition/weeks`. */
export type NutritionWeek = {
  user: NutritionPlanUser;
  today: string;
  start: string;
  end: string;
  days: WeekDay[];
  report: WeekReport;
};

// ---------------------------------------------------------------------------
// Foto do rótulo (Lote L6): `api/app/nutrition_label_photo.py` (upload, 202) e o
// resultado do job (`nutrition_label_ai.job_result`). Leitura, revisão (Atwater,
// porção × por 100, kJ -> kcal) e avisos são da API e do motor
// (`domain/nutrition/label_photo`); aqui só o formato.
// ---------------------------------------------------------------------------

/** Corpo de `POST /nutrition/foods` (`FoodItemCreateIn`): o de `FoodItemPayload` + a fonte do cadastro e o EAN opcional (N3). */
export type FoodItemCreatePayload = FoodItemPayload & { source?: NutritionCode | null; barcode?: string | null };

/** Corpo de `POST /nutrition/foods/label-photo` (`LabelPhotoUploadIn`): a foto reduzida em base64, sem padding. */
export type LabelPhotoUploadPayload = { image_base64: string };

/** `POST /nutrition/foods/label-photo` (202): o job e o prazo do polling (o do worker perdido, em segundos). */
export type LabelPhotoDispatch = { job_id: string; status: string; poll_timeout_seconds: number | null };

/** Resultado do job da leitura do rótulo: formulário pré-preenchido + o que o usuário precisa conferir. */
export type LabelPhotoReading = {
  prompt_version: string;
  model: string;
  /** Código de `LABEL_LEGIBILITY_OPTIONS`. */
  legibility: NutritionCode;
  readable: boolean;
  barcode: string | null;
  /** Campos do cadastro (`FoodItemIn`), por 100 g/ml com os códigos da RDC 429; `null` = não lido. */
  food: FoodItemPayload;
  /** Valores da coluna da porção, como lidos. */
  per_serving: FoodPer100;
  /** Base (g/ml) a que `per_table_base` se refere, decidida pelo motor; leitura antiga sem o campo = 100. */
  table_base_amount?: number;
  /** Valores na base `table_base_amount`, prontos do motor; leitura antiga sem o campo = `food`. */
  per_table_base?: FoodPer100;
  /** Bloqueiam o cadastro até o usuário corrigir (regras do catálogo). */
  errors: NutritionLimitation[];
  /** Conferir antes de salvar (Atwater, porção × por 100, kJ, valor derivado da porção...). */
  warnings: NutritionLimitation[];
  /** Observações livres da IA sobre o que não deu para ler. */
  ai_notes: string[];
};

// ---------------------------------------------------------------------------
// Alimentos preferidos (Lote N3): respostas de `api/app/nutrition_favorites.py`.
// Teto, porção padrão (conversão do diário, `meal_math`) e ordem são do motor
// (`domain/nutrition/favorites`); aqui só o formato.
// ---------------------------------------------------------------------------

/** Porção padrão do favorito: a quantidade/unidade que entra no diário (a conta é do `meal_math`). */
export type FavoriteDefault = {
  quantity: number;
  /** Código de `UNIT_OPTIONS` (`meal_math.Unit`). */
  unit: NutritionCode;
  portion_id: number | null;
  portion_label: string | null;
  portion_amount: number | null;
};

export type FavoriteItem = {
  food: FoodItem;
  position: number;
  default: FavoriteDefault | null;
  created_at: string | null;
  updated_at: string | null;
};

/** `GET /nutrition/favorites` (e a resposta de `POST /reorder`): na ordem do usuário. */
export type FavoritesResponse = { items: FavoriteItem[]; max_items: number };

/** Corpo de `PUT /nutrition/favorites/{food_id}` (`FavoriteDefaultIn`); tudo `null` = sem porção padrão. */
export type FavoriteDefaultPayload = {
  default_quantity: number | null;
  default_unit: NutritionCode | null;
  default_portion_id: number | null;
};

/** Corpo de `POST /nutrition/favorites` (`FavoriteCreateIn`). */
export type FavoriteCreatePayload = { food_id: number } & Partial<FavoriteDefaultPayload>;

// ---------------------------------------------------------------------------
// Receitas (#286, fatia 1): formato de `api/app/nutrition_recipes.py` e `RecipeIngredientIn`,
// `RecipePreviewIn`, `RecipeSaveIn`. Todo cálculo (totais, por 100 g, rendimento) vem da API.
// ---------------------------------------------------------------------------

/** Ingrediente enviado: `unit` é código de `meal_math.Unit`; sem porção, `portion_id` ausente ou null. */
export type RecipeIngredientPayload = {
  food_id: number;
  quantity: number;
  unit: string;
  portion_id?: number | null;
};

/** Corpo de `POST /nutrition/recipes/preview`. `overrides`: valor por 100 g por campo (null = sem substituição). */
export type RecipePreviewPayload = {
  name?: string | null;
  ingredients: RecipeIngredientPayload[];
  /** Ausente/nulo só na prévia: o motor usa o peso cru (tudo em gramas) e devolve `final_weight_source: 'auto'`. */
  final_weight_g?: number | null;
  overrides?: Record<string, number | null> | null;
  serving_size?: number | null;
};

/** Corpo de `POST /nutrition/recipes` e `PUT /nutrition/recipes/{id}`: nome obrigatório. */
export type RecipeSavePayload = RecipePreviewPayload & {
  name: string;
  /** POST/PUT continuam exigindo o peso. */
  final_weight_g: number;
  instructions?: string | null;
  /** Só no PUT: true recalcula todos os ingredientes do catálogo atual (padrão da API: false). */
  refresh_ingredients?: boolean;
};

/** Situação do ingrediente frente ao catálogo atual (decidida pela API). */
export type RecipeCatalogStatus = 'current' | 'outdated' | 'unavailable';

/** Item de `GET /nutrition/recipes/{id}/versions`. */
export type RecipeVersionSummary = {
  version: number;
  created_at: string | null;
  final_weight_g: number | null;
  energy_kcal_per_100g: number | null;
};

export type RecipeIngredientView = {
  catalog_status?: RecipeCatalogStatus;
  position: number;
  food_id: number;
  portion_id: number | null;
  label: string | null;
  quantity: number | null;
  unit: string | null;
  amount: number | null;
  basis: string | null;
  per_100: FoodPer100 | null;
};

/** Resposta de `POST /nutrition/recipes/preview` (`_preview_public`). */
export type RecipePreview = {
  ingredients: RecipeIngredientView[];
  totals: FoodPer100;
  per_100_calculated: FoodPer100;
  per_100_effective: FoodPer100;
  overridden_fields: string[];
  raw_weight_g: number | null;
  final_weight_g: number | null;
  /** `auto`: o motor usou o peso cru; `informed`: veio do usuário. */
  final_weight_source?: 'auto' | 'informed';
  yield_percent: number | null;
  incomplete_fields: string[];
  missing_by_field: Record<string, unknown[]>;
  atwater: Record<string, unknown> | null;
  limitations: NutritionLimitation[];
  warnings: NutritionLimitation[];
  engine_version: string;
};

/** Versão corrente da receita (`_recipe_public`); `instructions` só vem para o dono. */
export type RecipeVersion = {
  version: number;
  created_at: string | null;
  final_weight_g: number | null;
  raw_weight_g: number | null;
  yield_percent: number | null;
  instructions: string | null;
  engine_version: string | null;
  calculation: Record<string, unknown> | null;
  limitations: NutritionLimitation[];
  effective: Record<string, unknown> | null;
  ingredients: RecipeIngredientView[];
};

/** Resposta de POST (201), GET e PUT por id: o alimento composto + a versão. */
export type RecipeDetail = FoodItem & { recipe: RecipeVersion };

/** Item de `GET /nutrition/recipes`. */
export type RecipeListItem = {
  id: number;
  name: string | null;
  per_100: FoodPer100;
  serving_size: number | null;
  version: number | null;
  version_created_at: string | null;
  is_public: boolean;
  is_own: boolean;
};

/** `scope` de `GET /nutrition/recipes`. */
export type RecipeScope = 'mine' | 'public' | 'favorites';

export type RecipeListResponse = { items: RecipeListItem[] };

/** Bloco `current_week_progress` de `GET /nutrition/dashboard` (#617): números prontos do motor `weekly_budget`. */
export type CurrentWeekProgress = {
  target_kcal: number | null;
  consumed_kcal: number;
  remaining_kcal: number | null;
  excess_kcal: number | null;
  /** Fração da meta (1 = 100%). */
  consumed_share: number | null;
  days: Array<{
    local_date: string;
    target_kcal: number | null;
    consumed_kcal: number | null;
    is_future: boolean;
    intake_incomplete: boolean;
  }>;
  limitations: NutritionLimitation[];
};

/** `NutritionDashboard` ainda sem o campo no tipo dono; ausente em backend antigo. */
export type WithWeekProgress = { current_week_progress?: CurrentWeekProgress | null };

/** #623: campos de déficit do check-in que a API traz além de `Checkin` (check-in antigo não os tem). */
export type CheckinWeeklyDeficitFields = {
  summary?: {
    prescribed_weekly_deficit_kcal?: number | null;
    target_weekly_deficit_kcal?: number | null;
    executed_weekly_deficit_kcal?: number | null;
  } | null;
  weekly_deficit_items?: NutritionLimitation[];
};
