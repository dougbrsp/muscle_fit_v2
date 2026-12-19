// Constantes de nutrição (Lote L1 do plano `docs/nutricao/PLANO_NUTRICAO_2026-10-14.md`).
//
// Códigos, rótulos pt-BR, faixas de formulário, campos da RDC 429 e porções
// caseiras NÃO são escritos aqui. O dono é `api/app/domain/nutrition/`
// (`export_for_frontend()`), exportado para o bloco `nutrition` de
// `motor-constants.generated.json` por `api/tests/unit/test_m76_lote1b_espelhos_fe.py --gravar`.
// A guarda (`rotulo_estrategia`, `fator_atividade`, `kcal_por_grama`...) recusa
// cópia em `frontend/src/lib/nutrition-*`. O FE não calcula nutrição: metas,
// macros e o preview da refeição vêm prontos da API (decisão E9 do plano).

import motorConstants from './motor-constants.generated.json';

const NUTRITION = motorConstants.nutrition;

/** Código de um enum do motor (a API valida; o FE não enumera à mão). */
export type NutritionCode = string;

/** Opção de Select: código do motor + rótulo do dono. */
export type NutritionOption = { value: NutritionCode; label: string };

/** Campo da tabela nutricional (RDC 429/2020) na ordem do dono. */
export type Rdc429Field = { code: string; label: string; unit: string; required: boolean };

/** Medida caseira genérica (colher, xícara) em ml; a conversão é da API. */
export type GenericPortion = { code: NutritionCode; label: string; ml: number };

/** Faixas e defaults dos formulários de perfil e de plano, exatamente como o dono exporta. */
export type NutritionFormRanges = typeof NUTRITION.form_ranges;

function optionsOf(
  codes: ReadonlyArray<NutritionCode>,
  labels: Readonly<Record<NutritionCode, string>>,
): ReadonlyArray<NutritionOption> {
  return codes.map((value) => ({ value, label: labels[value] ?? value }));
}

export const NUTRITION_ENGINE_VERSION: string = NUTRITION.engine_version;

export const SEX_OPTIONS = optionsOf(NUTRITION.sexes, NUTRITION.sex_labels);
export const ACTIVITY_LEVEL_OPTIONS = optionsOf(NUTRITION.activity_levels, NUTRITION.activity_level_labels);
export const STRATEGY_OPTIONS = optionsOf(NUTRITION.strategies, NUTRITION.strategy_labels);
export const PROTEIN_BASIS_OPTIONS = optionsOf(NUTRITION.protein_bases, NUTRITION.protein_basis_labels);
// N1 (2026-11-02): prioridade de macros e vocabulário da validação de gramas e da projeção (só exibição).
export const MACRO_PRIORITY_OPTIONS = optionsOf(NUTRITION.macro_priorities, NUTRITION.macro_priority_labels);
export const RANGE_STATUS_OPTIONS = optionsOf(NUTRITION.range_statuses, NUTRITION.range_status_labels);
export const GOAL_KIND_OPTIONS = optionsOf(NUTRITION.goal_kinds, NUTRITION.goal_kind_labels);
export const PROJECTION_STATUS_OPTIONS = optionsOf(NUTRITION.projection_statuses, NUTRITION.projection_status_labels);
export const DAY_KIND_OPTIONS = optionsOf(NUTRITION.day_kinds, NUTRITION.day_kind_labels);
/** Dias da semana do ciclo de carbo: código "0" (segunda) … "6" (domingo), rótulo do dono. */
export const WEEKDAY_OPTIONS = optionsOf(Object.keys(NUTRITION.weekday_names), NUTRITION.weekday_names);
/** Política do ciclo de carboidratos (#242): opções, dica de cada uma e padrão, do dono. */
export const CARB_CYCLE_POLICY_OPTIONS = optionsOf(NUTRITION.carb_cycle_policies, NUTRITION.carb_cycle_policy_labels);
export const CARB_CYCLE_POLICY_HINTS: Readonly<Record<NutritionCode, string>> = NUTRITION.carb_cycle_policy_hints;
export const DEFAULT_CARB_CYCLE_POLICY: NutritionCode = NUTRITION.default_carb_cycle_policy;
/** Código do dia normal do ciclo (dono: `carb_cycling`). */
export const DEFAULT_DAY_KIND: NutritionCode = NUTRITION.default_day_kind;
export const DEFAULT_MACRO_PRIORITY: NutritionCode = NUTRITION.default_macro_priority;
/** Gramas manuais e treino (N2 rodada 4): código, rótulo e explicação de cada modo, do dono. */
export const MANUAL_TRAINING_MODE_OPTIONS = optionsOf(NUTRITION.manual_training_modes, NUTRITION.manual_training_mode_labels);
export const MANUAL_TRAINING_MODE_HINTS: Readonly<Record<NutritionCode, string>> = NUTRITION.manual_training_mode_hints;
export const DEFAULT_MANUAL_TRAINING_MODE: NutritionCode = NUTRITION.default_manual_training_mode;
/** Modos das gramas manuais que valem para cada modo de gasto do treino (dono: `plan.manual_training_modes_for`). */
export const MANUAL_TRAINING_MODES_BY_TDEE_MODE: Readonly<Record<NutritionCode, ReadonlyArray<NutritionCode>>> =
  NUTRITION.manual_training_modes_by_tdee_mode;
export const MEAL_SLOT_OPTIONS = optionsOf(NUTRITION.meal_slots, NUTRITION.meal_slot_labels);
export const BMR_FORMULA_OPTIONS = optionsOf(NUTRITION.bmr_formulas, NUTRITION.bmr_formula_labels);
export const TDEE_MODE_OPTIONS = optionsOf(NUTRITION.tdee_modes, NUTRITION.tdee_mode_labels);
/** Frase sob o seletor do gasto: diz se o fator da conta inclui ou não o exercício (dono: `labels.TDEE_MODE_HINTS`). */
export const TDEE_MODE_HINTS: Readonly<Record<NutritionCode, string>> = NUTRITION.tdee_mode_hints;
/** "Rotina fora do exercício" do modo automático (dono: `labels.ROUTINE_LEVEL_LABELS`; o fator é o de não-exercício). */
export const ROUTINE_LEVEL_OPTIONS = optionsOf(NUTRITION.routine_levels, NUTRITION.routine_level_labels);
export const DEFAULT_ROUTINE_LEVEL: NutritionCode = NUTRITION.default_routine_level;
export const AUTO_TDEE_MODE: NutritionCode = NUTRITION.auto_tdee_mode;
/** Modo NEAT por passos (#591) e a janela da média de passos, do dono `neat` (espelho). */
export const NEAT_TDEE_MODE: NutritionCode = NUTRITION.neat_tdee_mode;
export const NEAT_STEPS_AVG_WINDOW_DAYS: number = NUTRITION.neat_steps_avg_window_days;
/** Constantes do coeficiente padrão (só para o texto da fórmula; a conta é do motor). */
export const NEAT_DEFAULT_COEFFICIENT: Readonly<{ kcal_per_kg_per_km: number; stride_height_ratio: number }> =
  NUTRITION.neat_default_coefficient;
/** Como o relógio informa as calorias dos exercícios no modo adaptativo (dono: `energy_params.watch_calorie_mode`). */
export const WATCH_CALORIE_MODE_OPTIONS = optionsOf(NUTRITION.watch_calorie_modes, NUTRITION.watch_calorie_mode_labels);
export const SESSION_KIND_OPTIONS = optionsOf(NUTRITION.session_kinds, NUTRITION.session_kind_labels);
/** Natureza da kcal do treino (informada × estimada por MET). A proveniência
 * (manual × Intervals) não é deste bloco: é de `domain/calories_source.py` (L0). */
export const TRAINING_KCAL_NATURE_OPTIONS = optionsOf(
  NUTRITION.training_kcal_natures,
  NUTRITION.training_kcal_nature_labels,
);
/** Natureza dos totais da refeição (DERIVED/ESTIMATED de `DataNature` + MIXED).
 * A natureza e a qualidade comuns (OBSERVED, HIGH...) não são deste bloco: são
 * de `api/app/domain/data_nature.py`, com rótulos em `dashboard-status.ts`. */
export const MEAL_NATURE_OPTIONS = optionsOf(NUTRITION.meal_natures, NUTRITION.meal_nature_labels);
/** Método da leitura de %G (bioimpedância ou circunferências). */
export const BODY_FAT_METHOD_OPTIONS = optionsOf(NUTRITION.body_fat_methods, NUTRITION.body_fat_method_labels);
export const PHASE_KIND_OPTIONS = optionsOf(NUTRITION.phase_kinds, NUTRITION.phase_kind_labels);
export const BREAK_PROTOCOL_OPTIONS = optionsOf(NUTRITION.break_protocols, NUTRITION.break_protocol_labels);
/** Estado do plano do aluno (rascunho, vigente, substituído) — L2b. */
export const PLAN_STATE_OPTIONS = optionsOf(NUTRITION.plan_states, NUTRITION.plan_state_labels);

export const DEFAULT_TDEE_MODE: NutritionCode = NUTRITION.default_tdee_mode;
/** Fórmula da TMB que o motor usa quando o plano não fixa uma (seleção automática). */
export const DEFAULT_BMR_FORMULA: NutritionCode = NUTRITION.default_bmr_formula;
/** Unidades aceitas no item da refeição (g, ml, unidade, porção e medidas caseiras). */
export const MEAL_UNITS: ReadonlyArray<NutritionCode> = NUTRITION.units;
export const GENERIC_PORTIONS: ReadonlyArray<GenericPortion> = NUTRITION.generic_portions;
export const RDC429_FIELDS: ReadonlyArray<Rdc429Field> = NUTRITION.rdc429_fields;
export const NUTRITION_FORM_RANGES: NutritionFormRanges = NUTRITION.form_ranges;

/**
 * Faixas e defaults do formulário de UMA estratégia (bloco `form_ranges.<código>`
 * do dono). Os campos presentes dizem o que a estratégia usa: só o cutting tem
 * ritmo semanal; só o bulking tem superávit e carbo mínimo. Valores na unidade
 * do motor (fração, g/kg) — a tela só converte fração em % para exibir.
 */
export type StrategyFormRanges = {
  protein_basis: NutritionCode;
  protein_g_per_kg: ReadonlyArray<number>;
  protein_g_per_kg_default: number;
  fat_kcal_share: ReadonlyArray<number>;
  fat_kcal_share_default: number;
  weekly_rate_share?: ReadonlyArray<number>;
  weekly_rate_share_default?: number;
  surplus_share?: ReadonlyArray<number>;
  surplus_share_default?: number;
  surplus_share_advanced?: ReadonlyArray<number>;
  surplus_share_default_advanced?: number;
  carb_min_g_per_kg?: ReadonlyArray<number>;
  carb_min_g_per_kg_default?: number;
};

export function strategyFormRanges(strategy: NutritionCode | null | undefined): StrategyFormRanges | null {
  if (!strategy || !NUTRITION.strategies.includes(strategy)) return null;
  const blocos = NUTRITION.form_ranges as unknown as Record<string, StrategyFormRanges | undefined>;
  return blocos[strategy] ?? null;
}

/** Ajuste calórico percentual (#372): chaves, teto da fração por estratégia, faixa de aviso da gordura, casas e rótulos, do dono. */
export const CALORIE_BALANCE_RANGES = NUTRITION.form_ranges.calorie_balance;
const CALORIE_BALANCE_LABELS: Readonly<Record<string, string>> = CALORIE_BALANCE_RANGES.labels;

/** Texto do dono para um código do modo percentual (com sufixo de campo, como a API devolve). */
export function calorieBalanceLabel(code: string): string {
  return CALORIE_BALANCE_LABELS[code] ?? code;
}

/** Teto da fração do ajuste para a estratégia; `null` = o modo não se aplica (manutenção). */
export function calorieBalanceShareMax(strategy: NutritionCode | null | undefined): number | null {
  return (CALORIE_BALANCE_RANGES.share_max as Readonly<Record<string, number | undefined>>)[strategy ?? ''] ?? null;
}

/** Faixa de aviso da gordura em g/kg da estratégia, se o dono exportar uma. */
export function calorieBalanceFatWarningRange(strategy: NutritionCode | null | undefined): ReadonlyArray<number> | undefined {
  return (CALORIE_BALANCE_RANGES.fat_g_per_kg_warning_range as Readonly<Record<string, ReadonlyArray<number> | undefined>>)[strategy ?? ''];
}

/** Palavra da direção (do dono) para a estratégia que aceita o modo; `null` nas outras. */
export function calorieBalanceDirection(strategy: NutritionCode | null | undefined): string | null {
  const palavras = CALORIE_BALANCE_RANGES.direction_labels as Readonly<Record<string, string | undefined>>;
  return calorieBalanceShareMax(strategy) == null ? null : (palavras[strategy ?? ''] ?? null);
}

/** Estratégias que aceitam o modo (opções do seletor Déficit/Superávit), na ordem do dono. */
export const CALORIE_BALANCE_STRATEGIES: ReadonlyArray<NutritionCode> = NUTRITION.strategies.filter(
  (codigo) => calorieBalanceShareMax(codigo) != null,
);

/** Campo do plano -> a ÚNICA estratégia em que ele vale (dono: `plan.STRATEGY_ONLY_FIELDS`). */
export const STRATEGY_ONLY_FIELDS: Readonly<Record<string, NutritionCode>> = NUTRITION.strategy_only_fields;

/** O campo do formulário vale para a estratégia? Campo fora do mapa vale para todas. */
export function fieldAppliesToStrategy(field: string, strategy: NutritionCode | null | undefined): boolean {
  const dona = STRATEGY_ONLY_FIELDS[field];
  return dona === undefined || dona === strategy;
}

// ---------------------------------------------------------------------------
// Catálogo de alimentos (Lote L3a): dono `domain/nutrition/catalog.py` e
// `labels.py`. Regras de entrada (obrigatórios, faixas, Atwater) são da API;
// aqui só vocabulário, rótulos, campos e citações para exibir.
// ---------------------------------------------------------------------------

/** Fonte do alimento (TACO, USDA, cadastro próprio...). */
export const FOOD_SOURCE_OPTIONS = optionsOf(NUTRITION.food_sources, NUTRITION.food_source_labels);
/** Base da tabela do alimento: por 100 g ou por 100 ml. */
export const FOOD_BASIS_OPTIONS = optionsOf(NUTRITION.food_bases, NUTRITION.food_basis_labels);
export const DEFAULT_FOOD_BASIS: NutritionCode = NUTRITION.default_food_basis;
/** Base da tabela informada no cadastro (quantidade em g/ml): padrão, teto e casas, do dono (`catalog`). A API valida. */
export const FOOD_TABLE_BASE: {
  default: number;
  min: number;
  max: number;
  display_decimals: number;
  units: ReadonlyArray<NutritionCode>;
  unit_labels: Readonly<Record<NutritionCode, string>>;
} = NUTRITION.table_base;
/** Unidades da base da tabela (g/ml) com o rótulo do dono. */
export const FOOD_TABLE_BASE_UNIT_OPTIONS = optionsOf(FOOD_TABLE_BASE.units, FOOD_TABLE_BASE.unit_labels);
/** Natureza das refeições que misturam origens (código do dono). */
export const MIXED_MEAL_NATURE: NutritionCode = NUTRITION.meal_nature_mixed;

function rdc429Fields(codes: ReadonlyArray<string>): ReadonlyArray<Rdc429Field> {
  return codes
    .map((code) => RDC429_FIELDS.find((campo) => campo.code === code))
    .filter((campo): campo is Rdc429Field => campo !== undefined);
}

/** Campos por 100 g/ml do catálogo, na ordem da RDC 429, com rótulo e unidade do dono. */
export const FOOD_PER_100_FIELDS: ReadonlyArray<Rdc429Field> = rdc429Fields(NUTRITION.food_per_100_fields);
/** Campos da porção do rótulo (porção, medida caseira, porções por embalagem). */
export const FOOD_SERVING_FIELDS: ReadonlyArray<Rdc429Field> = rdc429Fields(NUTRITION.food_serving_fields);
/** Campos que o cadastro exige (a API confere de novo e responde 400 com o código do motor). */
export const FOOD_REQUIRED_FIELDS: ReadonlyArray<string> = NUTRITION.food_required_fields;
/** Citação obrigatória por fonte (rodapé da tela; cada item da API também traz a sua). */
export const FOOD_CITATIONS: Readonly<Record<string, string>> = NUTRITION.food_citations;
/** Licença de cada fonte (rodapé; a ODbL do Open Food Facts exige a atribuição, risco R4). */
export const FOOD_LICENSES: Readonly<Record<string, string>> = NUTRITION.food_licenses;
/** Tipos de dado do USDA FoodData Central que a importação aceita (L3b). */
export const USDA_DATA_TYPE_OPTIONS = optionsOf(NUTRITION.usda_data_types, NUTRITION.usda_data_type_labels);

// ---------------------------------------------------------------------------
// Diário de refeições (Lote L4): dono `domain/nutrition/meal_math.py`,
// `diary.py` e `labels.py`. Conversão de unidade, macros, totais, semana e
// balanço são da API; aqui só vocabulário, rótulos e faixas do formulário.
// ---------------------------------------------------------------------------

/** Unidade do item da refeição (g, ml, porção, medidas caseiras) com o rótulo do dono. */
export const UNIT_OPTIONS = optionsOf(NUTRITION.units, NUTRITION.unit_labels);
/** Unidades cuja quantidade vem de uma porção (cadastrada ou do rótulo): a tela mostra o seletor de porção. */
export const PORTION_UNITS: ReadonlyArray<NutritionCode> = NUTRITION.portion_units;
/** Nutrientes exibidos no diário, na ordem do dono, com rótulo e unidade da RDC 429. */
export const NUTRIENT_FIELDS: ReadonlyArray<Rdc429Field> = rdc429Fields(NUTRITION.nutrient_fields);
/** Colunas por item da refeição (energia + os três macros de Atwater), na ordem do dono. */
export const ITEM_NUTRIENT_FIELDS: ReadonlyArray<Rdc429Field> = rdc429Fields(NUTRITION.item_nutrient_fields);
/** Teto de itens de uma refeição (a API confere de novo). */
export const MEAL_ITEMS_LIMIT: number = NUTRITION.meal_max_items;

/** Código do nutriente de energia (RDC 429, `meal_math.ENERGY_FIELD`), chave dos totais e da semana. */
export const ENERGY_NUTRIENT: NutritionCode = NUTRITION.energy_field;

/** Rótulo e unidade de um nutriente do diário (`energy_kcal` -> Valor energético, kcal). */
export function nutrientField(code: string): Rdc429Field | null {
  return NUTRIENT_FIELDS.find((campo) => campo.code === code) ?? null;
}

// ---------------------------------------------------------------------------
// Leitura da refeição por IA (Lote L5b): dono `domain/nutrition/meal_parse.py`.
// A cota do dia vem da API (`GET /nutrition/meals/parse/quota`); o casamento,
// a quantidade proposta e os nutrientes do item estimado também.
// ---------------------------------------------------------------------------

const MEAL_PARSE = NUTRITION.meal_parse;
/** Teto de caracteres da descrição (a API confere de novo e responde 400 com o código do motor). */
export const MEAL_PARSE_TEXT_MAX_CHARS: number = MEAL_PARSE.text_max_chars;
/** Decisão do casamento de cada item lido (encontrado, escolher, estimado, não encontrado). */
export const MEAL_PARSE_STATUS_OPTIONS = optionsOf(MEAL_PARSE.match_statuses, MEAL_PARSE.match_status_labels);
/** Fonte do item estimado pela IA (`food_source` do item gravado). */
export const AI_ESTIMATE_SOURCE: NutritionCode = MEAL_PARSE.estimate_source;
/** Base da estimativa da IA (por 100 g): a base do item estimado no editor. */
export const AI_ESTIMATE_BASIS: NutritionCode = MEAL_PARSE.estimate_basis;
/** Texto do dono para a cota do dia esgotada (com o número da cota). */
export const MEAL_PARSE_QUOTA_EXCEEDED_LABEL: string = MEAL_PARSE.quota_exceeded_label;
/** Natureza do item conforme a origem escolhida no editor (selo pelo `MEAL_NATURE_OPTIONS`). */
export const CATALOG_ITEM_NATURE: NutritionCode = MEAL_PARSE.catalog_item_nature;
export const ESTIMATE_ITEM_NATURE: NutritionCode = MEAL_PARSE.estimate_item_nature;

/** Avisos das telas, com o texto do dono (`labels.NOTICE_LABELS`). */
export const NUTRITION_NOTICES: Readonly<Record<string, string>> = NUTRITION.notices;

/** Códigos do motor para os selos da atividade (classificação da kcal e origem Intervals); rótulos em `adaptiveLabel`. */
export const ACTIVITY_BADGE_CODES = {
  kcalAuto: NUTRITION.adaptive_codes.kcal_classification_auto,
  kcalManual: NUTRITION.adaptive_codes.kcal_classification_manual,
  sourceIntervals: NUTRITION.adaptive_codes.activity_source_intervals,
} as const;

/** Código do aviso "estimativa a conferir" do item da refeição (texto via `nutritionNotice`). */
export const MEAL_ITEM_LOW_CONFIDENCE_NOTICE: string = NUTRITION.adaptive_codes.notice_meal_item_low_confidence;

export function nutritionNotice(code: string): string {
  return NUTRITION_NOTICES[code] ?? code;
}

/** Rótulo do código na lista de opções; código desconhecido (payload mais novo que o
 * bundle) volta como o próprio código, nunca como texto inventado. */
export function nutritionLabel(
  options: ReadonlyArray<NutritionOption>,
  code: NutritionCode | null | undefined,
): string | null {
  if (code === null || code === undefined) return null;
  return options.find((option) => option.value === code)?.label ?? code;
}

// ---------------------------------------------------------------------------
// Foto do rótulo (Lote L6): dono `domain/nutrition/label_photo.py`. A tela
// reduz a foto por canvas com estes parâmetros (borda, qualidade, tipo); limite e
// tipo são conferidos pela API (413/415). Cota, leitura, revisão e avisos vêm
// prontos da API.
// ---------------------------------------------------------------------------

/** Parâmetros da redução e do upload da foto do rótulo, exatamente como o dono exporta. */
export type LabelPhotoParams = typeof NUTRITION.label_photo;

export const LABEL_PHOTO: LabelPhotoParams = NUTRITION.label_photo;

// Foto do prato (Lote L10): dono `domain/nutrition/meal_photo.py`. Mesma leitura do
// JSON gerado: limite, redução, retenção e o texto da cota esgotada são do motor.
export type MealPhotoParams = typeof NUTRITION.meal_photo;
export const MEAL_PHOTO: MealPhotoParams = NUTRITION.meal_photo;
/** Evidência do peso do item e incerteza (rótulos do dono, `meal_photo.py`). */
export const MEAL_PHOTO_EVIDENCE_OPTIONS = optionsOf(MEAL_PHOTO.evidences, MEAL_PHOTO.evidence_labels);
export const MEAL_PHOTO_UNCERTAINTY_OPTIONS = optionsOf(MEAL_PHOTO.uncertainties, MEAL_PHOTO.uncertainty_labels);
/** Legibilidade que a leitura devolve (tabela legível, parcial, ilegível). */
export const LABEL_LEGIBILITY_OPTIONS = optionsOf(NUTRITION.label_legibilities, NUTRITION.label_legibility_labels);

/** Equilíbrio semanal (#598): faixas, padrão do rascunho novo e modos de gasto variável, do dono (`weekly_balance`, espelho gerado). */
const WEEKLY_BALANCE = motorConstants.nutrition.weekly_balance;
export const WEEKLY_BALANCE_DEFAULT_FOR_NEW_DRAFT: boolean = WEEKLY_BALANCE.default_for_new_draft;
export const WEEKLY_BALANCE_FLOOR_RANGE: ReadonlyArray<number> = WEEKLY_BALANCE.floor_kcal_range;
export const WEEKLY_BALANCE_CAP_RANGE: ReadonlyArray<number> = WEEKLY_BALANCE.cap_kcal_range;
export const WEEKLY_BALANCE_TDEE_MODES: ReadonlyArray<NutritionCode> = WEEKLY_BALANCE.tdee_modes;
