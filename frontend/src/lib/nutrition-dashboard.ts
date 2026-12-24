// Dashboard de nutrição (N5, mapa `docs/motores/FONTES_DA_VERDADE.md` §82): tipos
// da resposta de `GET /nutrition/dashboard`, chamada e funções PURAS que só
// REMONTAM o JSON para os gráficos (recharts). Nenhuma regra numérica mora aqui:
// aderência, média móvel, ritmo, projeção e estados vazios vêm prontos da API
// (dono: `api/app/domain/nutrition/dashboard.py`). Só se converte UNIDADE para
// exibir (fração -> %, via `shareToPercent`) e se escolhe o rótulo/ordem.

import { apiFetch } from './api';
import motorConstants from './motor-constants.generated.json';
import { ENERGY_NUTRIENT, nutrientField } from './nutrition-constants';
import { shareToPercent } from './nutrition-format';
import type { BalanceRow, DayBalance, DayTargetAction, NutritionDayTarget, NutritionLimitation, NutritionTotals, NutritionWeek, WeekReport } from './nutrition-types';

// ---------------------------------------------------------------------------
// API
// ---------------------------------------------------------------------------

/** Estado do dia no dashboard (dono: `dashboard.DayState`). */
export type DashboardDayState = 'out_of_plan' | 'open_today' | 'no_record' | 'incomplete' | 'logged';

export type DashboardDay = {
  local_date: string;
  state: DashboardDayState;
  has_target: boolean;
  logged: boolean;
  intake_incomplete: boolean;
  /** Por código do nutriente (`energy_kcal`, `protein_g`, `carbohydrates_g`, `total_fat_g`). */
  macros: Record<string, BalanceRow>;
  kcal_share: number | null;
  protein_share: number | null;
  kcal_within_tolerance: boolean | null;
  protein_ok: boolean | null;
};

export type DashboardAdherence = {
  window_days: number;
  /** Dias fechados e dentro do plano (sem registro, incompletos e registrados). */
  counted_days: number;
  logged_days: number;
  /** Dias fechados sem nenhuma refeição: contados à parte, nunca "descumpridos". */
  no_record_days: number;
  /** Dias com refeição e sem meta calculada (sem backfill). */
  meal_days_without_target: number;
  kcal_within_tolerance_days: number;
  protein_ok_days: number;
  /** Hoje ainda não fechou: fica fora da aderência e do gasto observado. */
  open_today: boolean;
  incomplete_days: string[];
};

export type DashboardWeek = {
  start: string;
  end: string;
  /** A janela cobre só parte da semana. */
  partial: boolean;
  report: Omit<WeekReport, 'limitations'> & { limitations: NutritionLimitation[] };
};

export type BodyPoint = {
  local_date: string;
  weight_kg: number | null;
  /** Média móvel do peso (dono: `body_service.moving_average_points`). */
  weight_trend_kg: number | null;
  body_fat_percent: number | null;
  muscle_mass_kg: number | null;
};

export type WeightTrendSummary = {
  slope_kg_per_day: number | null;
  readings: number;
  span_days: number | null;
  weekly_change_kg: number | null;
  limitations: string[];
  limitation_items: NutritionLimitation[];
};

export type DashboardPlan = {
  id: number;
  strategy: string;
  effective_from: string;
  goal_weight_kg: number | null;
  goal_body_fat_percent: number | null;
};

/** Curva de peso até o alvo (dono: `phases.project_curves`); a tela só desenha os pontos prontos. */
export type ProjectionCurve = {
  status: 'projected' | 'goal_reached' | 'unavailable';
  reason: string | null;
  weeks: number | null;
  eta_date: string | null;
  weekly_rate_kg: number | null;
  points: { week: number; date: string | null; weight_kg: number }[];
  reason_items: NutritionLimitation[];
  /** Ritmo em kg/semana com sinal e a fração do peso (só no plano); ausentes em backend antigo (#542). */
  weekly_rate_share?: number | null;
  /** Origem do ritmo: `plan_rate` (plano), `past_window` (janela do adaptativo, `window_days`) ou `screen_period` (período da tela). */
  source?: { kind: 'plan_rate' | 'past_window' | 'screen_period';window_days?: number | null } | null;
  source_label?: string | null;
  warnings?: string[];
  warning_items?: { code: string; label: string }[];
};

/** Origem do peso de partida da projeção (dono: `phases.select_start_weight`). */
export type StartWeightSource = 'trend' | 'last_weighing';

export const START_WEIGHT_SOURCE_LABEL: Record<StartWeightSource, string> = {
  trend: 'peso de tendência',
  last_weighing: 'última pesagem',
};

/** `plan`: ritmo composto do plano; `observed`: ritmo real do peso. */
export type ProjectionCurves = { plan: ProjectionCurve; observed: ProjectionCurve };

/** Termos do gasto observado (#538): observado = ingestão média − termo da inclinação. Chegam prontos. */
export type ObservedTerms = {
  intake_mean_kcal: number | null;
  intake_days: number | null;
  energy_density_kcal_per_kg: number | null;
  slope_term_kcal: number | null;
  /** Inclinação usada no termo (em suspensão repete a do último observado válido); ausente em dia antigo. */
  slope_kg_per_day?: number | null;
  slope_kg_per_week?: number | null;
};

export type GoalProjection = {
  /** Curvas plano × ritmo real (#538); ausente em backend antigo. */
  curves?: ProjectionCurves | null;
  start_weight_kg?: number | null;
  start_weight_source?: StartWeightSource | null;
  status: 'projected' | 'goal_reached' | 'incoherent_with_strategy' | 'insufficient_data';
  goal_kind: 'weight' | 'body_fat' | null;
  current: number | null;
  target: number | null;
  target_weight_kg: number | null;
  weeks: number | null;
  eta_date: string | null;
  progress_percent: number | null;
  weekly_rate_share: number | null;
  reasons: string[];
  reason_items: NutritionLimitation[];
  /** Alvo de %G com a massa livre de gordura atual suposta constante: o prazo é otimista (limite inferior). */
  is_minimum_estimate: boolean;
};

export type ObservedTdee = {
  kcal: number | null;
  quality: string;
  window_days: number;
  logged_days: number;
  mean_intake_kcal: number | null;
  limitation_items: NutritionLimitation[];
};

export type TdeeSuggestion = {
  formula_kcal: number | null;
  observed_kcal: number | null;
  suggested_kcal: number | null;
  delta_kcal: number | null;
  should_suggest: boolean;
  limitation_items: NutritionLimitation[];
};

/** Atividade importada do Intervals com a kcal normalizada pelo motor (`adaptive_energy.days[].activities`). */
export type AdaptiveActivity = {
  id?: number | string | null;
  external_id?: string | null;
  start?: string | null;
  local_date?: string | null;
  duration_minutes?: number | null;
  kind?: string | null;
  name?: string | null;
  reported_kcal?: number | null;
  calorie_mode?: string | null;
  active_kcal?: number | null;
  counts_in_total?: boolean | null;
  flags?: string[] | null;
  duplicate_of?: string | number | null;
  possible_duplicate_of?: Array<string | number> | null;
  source?: string | null;
  /** Correção manual aplicada pelo motor (Lote G); null/ausente = sem correção. */
  correction?: ActivityCorrection | null;
  /** Atividade excluída pelo usuário: continua listada, mas não soma. */
  excluded?: boolean | null;
};

export type ActivityCorrectionAction = string;
/** Natureza da energia na reclassificação; códigos em `ADAPTIVE_CODES`, rótulo do backend. */
export type ActivityEnergyKind = string;
export type ActivityCorrection = { action: ActivityCorrectionAction; energy_kind?: ActivityEnergyKind | string | null };

export type AdaptiveEnergyDay = {
  day: string;
  confirmed?: boolean | null;
  /** Estado do dia pronto do motor (`confirmed` | `pending`); ausente em backend antigo (cai em `confirmed`). */
  sync_status?: string | null;
  /** De onde veio a confirmação (`sync_run` | `last_sync`); null se o dia não está confirmado. */
  confirmation_source?: string | null;
  active_kcal?: number | null;
  /** Total provisório do dia (soma das que contam, antes da confirmação); ausente em backend antigo. */
  provisional_active_kcal?: number | null;
  /** Só no dia pendente que ainda recebe ajuste provisório; ausente (rota do Diário) mantém o comportamento atual. */
  provisional_eligible?: boolean | null;
  counted_activities?: number | null;
  has_possible_duplicates?: boolean | null;
  reduced_precision?: boolean | null;
  activities?: AdaptiveActivity[] | null;
};

/** `have`/`need` só vêm numéricos nos motivos de contagem; `unit` é informativo (a tela não o exibe sem rótulo do backend). */
export type AdaptiveSuspensionReason = { code: string; have: number | null; need: number | null; unit?: string | null };

export type AdaptiveEnergyState = {
  date?: string | null;
  bmr?: number | null;
  bootstrap_tdee?: number | null;
  bootstrap_mean_tdee?: number | null;
  observed_tdee?: number | null;
  adaptive_tdee?: number | null;
  base_tdee?: number | null;
  activity_calories_today?: number | null;
  average_activity_calories?: number | null;
  activity_adjustment?: number | null;
  estimated_tdee_today?: number | null;
  confidence?: number | null;
  confidence_level?: string | null;
  valid_days?: number | null;
  window_days?: number | null;
  last_update_date?: string | null;
  trend_weight_kg?: number | null;
  weight_slope_kg_per_day?: number | null;
  weight_slope_kg_per_week?: number | null;
  suspension_reasons?: AdaptiveSuspensionReason[] | null;
  algorithm_version?: string | null;
  data_quality_flags?: string[] | null;
  /** Estado do ajuste de atividade (`provisional` | `confirmed` | `no_data`), pronto do motor; ausente em dados antigos (#364). */
  activity_adjustment_state?: string | null;
  /** Atividade computada até agora (provisória) e sua divisão por origem; só com provisório informado. */
  provisional_activity_calories?: number | null;
  provisional_imported_calories?: number | null;
  provisional_app_only_calories?: number | null;
  /** Sessões só do app na parcela e quantas tiveram a kcal estimada pela duração; null = não informado. */
  provisional_app_only_sessions?: number | null;
  provisional_app_only_estimated_sessions?: number | null;
  // Qualidade e incerteza (adaptive-v3+, `AdaptiveEnergyState._v3_dict`); ausentes em payload antigo.
  /** Código do motivo da janela escolhida (rótulo em `window_selection_reason`). */
  window_selection_reason?: string | null;
  intake_coverage?: Record<string, unknown> | null;
  /** Componente -> nota 0–1 (a qualidade é o menor). */
  quality_components?: Record<string, number | null> | null;
  /** Componentes abaixo de 1, do mais fraco ao mais forte (rótulo em `quality_component`). */
  quality_reasons?: string[] | null;
  quality_inputs?: Record<string, number | null> | null;
  weight_slope_se_kg_per_day?: number | null;
  max_weighin_gap_days?: number | null;
  /** Incerteza (±) do gasto observado, em kcal. */
  observed_uncertainty_kcal?: number | null;
  composition_sensitivity?: Record<string, unknown> | null;
  /** Dias desde a última atualização válida (0 = hoje; null = nunca). */
  estimate_age_days?: number | null;
  mix_weight?: number | null;
  /** Termos do gasto observado (#538); null/ausente sem observado ou em backend antigo. */
  observed_terms?: ObservedTerms | null;
  /** Eventos do plano na janela (v4); `kind` com rótulo em `plan_event_kind`. */
  plan_events?: { date: string; kind: string }[] | null;
  /** Degrau de peso estimado em cada evento (kg; null = não estimado). */
  event_steps_kg?: { date: string; kg: number | null }[] | null;
  /** Dias da janela fora do cálculo por refeed/pausa de dieta (v5). */
  phase_excluded_days?: string[] | null;
};

/** Gasto adaptativo em sombra: só calculado e exibido, nenhuma meta usa (`applied: false`). */
export type AdaptiveEnergy = {
  available: boolean;
  /** `true` quando o plano do usuário usa o gasto adaptativo (modo `adaptive_balance`). */
  applied: boolean;
  algorithm_version?: string | null;
  unavailable_reason?: string | null;
  /** Texto pronto do motivo (dono: backend). */
  unavailable_reason_label?: string | null;
  /** `live` (em uso no plano vigente) | `preview` (simulação) e o texto pronto; ausentes em backend antigo. */
  adjustment_usage?: string | null;
  adjustment_usage_label?: string | null;
  state?: AdaptiveEnergyState | null;
  days?: AdaptiveEnergyDay[] | null;
};

/** Faixa do balanço real da meta (#547); dono: `daily_target.target_balance_range`. `null` fora do plano adaptativo. */
export type TargetBalanceRangeStatus = 'ok' | 'near_maintenance' | 'crosses';
export type TargetBalanceRangeData = {
  low_kcal: number;
  high_kcal: number;
  status: TargetBalanceRangeStatus;
  direction: string;
  tolerance_kcal: number;
  label: string;
  detail: string;
};

export type AverageTarget = { kcal: number | null; days_with_target: number | null; window_days: number | null };

export type NutritionDashboard = {
  user: { id: number; username: string; full_name: string | null };
  today: string;
  start: string;
  end: string;
  window_days: number;
  /** Janelas oferecidas pela API (dias). */
  window_choices: number[];
  plan: DashboardPlan | null;
  empty_states: NutritionLimitation[];
  days: DashboardDay[];
  adherence: DashboardAdherence;
  weeks: DashboardWeek[];
  body: { points: BodyPoint[]; weight_trend: WeightTrendSummary };
  projection: GoalProjection | null;
  /** Meta média dos dias com meta na janela (#542); ausente em backend antigo. */
  average_target?: AverageTarget | null;
  target_balance_range?: TargetBalanceRangeData | null;
  /** Sempre `applied: false`: o dashboard só sugere, nunca altera o plano. */
  adaptive_tdee: { observed: ObservedTdee; suggestion: TdeeSuggestion; applied: false };
  /** Gasto adaptativo em sombra; ausente em backend antigo. */
  adaptive_energy?: AdaptiveEnergy | null;
};

// Rótulos do cartão de gasto adaptativo: o dono é o motor (`nutrition.adaptive_energy_labels[grupo][código]` do
// JSON gerado). Código sem rótulo (payload mais novo que o JSON) cai no próprio código.
/** Códigos do motor exportados (`nutrition.adaptive_codes`): a tela não repete esses literais. */
const ADAPTIVE_CODES_JSON = (motorConstants.nutrition as unknown as { adaptive_codes: Record<string, string> }).adaptive_codes;
export const ADAPTIVE_CODES = {
  manualClose: ADAPTIVE_CODES_JSON.completeness_source_manual_close,
  intakeRule: ADAPTIVE_CODES_JSON.completeness_source_intake_rule,
  closeSourceAuto: ADAPTIVE_CODES_JSON.close_source_auto,
  exclude: ADAPTIVE_CODES_JSON.correction_action_exclude,
  reclassify: ADAPTIVE_CODES_JSON.correction_action_reclassify,
  kindActive: ADAPTIVE_CODES_JSON.correction_energy_kind_active,
  kindGross: ADAPTIVE_CODES_JSON.correction_energy_kind_gross,
  stateProvisional: ADAPTIVE_CODES_JSON.adjustment_state_provisional,
  stateConfirmed: ADAPTIVE_CODES_JSON.adjustment_state_confirmed,
  stateNoData: ADAPTIVE_CODES_JSON.adjustment_state_no_data,
  originImported: ADAPTIVE_CODES_JSON.provisional_origin_imported,
  originAppOnly: ADAPTIVE_CODES_JSON.provisional_origin_app_only,
  daySyncConfirmed: ADAPTIVE_CODES_JSON.day_sync_status_confirmed,
  daySyncPending: ADAPTIVE_CODES_JSON.day_sync_status_pending,
  kcalNatureReported: ADAPTIVE_CODES_JSON.provisional_kcal_nature_reported,
  kcalNatureEstimated: ADAPTIVE_CODES_JSON.provisional_kcal_nature_estimated,
} as const;

export function adaptiveLabel(group: string, code: string | null | undefined): string {
  if (!code) return '-';
  const blocos = (motorConstants.nutrition as unknown as Record<string, unknown>).adaptive_energy_labels as
    | Record<string, Record<string, string> | undefined>
    | undefined;
  return blocos?.[group]?.[code] ?? code;
}

/** Balanço de hoje (`GET /nutrition/today`): o que o card da home mostra. */
export type NutritionToday = {
  user: { id: number; username: string; full_name: string | null };
  local_date: string;
  today: string;
  target: NutritionDayTarget | null;
  target_action: DayTargetAction;
  target_balance_range?: TargetBalanceRangeData | null;
  totals: NutritionTotals | null;
  balance: DayBalance;
};

export const todayKeys = {
  // Sob `diaryKeys.all` (`['nutrition-diary']`): salvar ou apagar refeição invalida o card junto com o diário.
  one: () => ['nutrition-diary', 'today'] as const,
};

export function fetchNutritionToday(): Promise<NutritionToday> {
  return apiFetch<NutritionToday>('/nutrition/today');
}

export const dashboardKeys = {
  all: ['nutrition-dashboard'] as const,
  window: (days: number | null) => ['nutrition-dashboard', days ?? 'padrao'] as const,
};

/** `days` ausente = a janela padrão da API. */
export function fetchNutritionDashboard(days: number | null): Promise<NutritionDashboard> {
  return apiFetch<NutritionDashboard>(days != null ? `/nutrition/dashboard?days=${days}` : '/nutrition/dashboard');
}

// ---------------------------------------------------------------------------
// Montagem dos gráficos (puras)
// ---------------------------------------------------------------------------

/** Ordem dos macros na tela (kcal primeiro); os códigos são os do `meal_math`. */
export const MACRO_ORDER: readonly string[] = [ENERGY_NUTRIENT, 'protein_g', 'carbohydrates_g', 'total_fat_g'];

/** Linhas do balanço do dia na ordem da tela; macro ausente na resposta é omitido. */
export function macroRows(rows: readonly BalanceRow[]): BalanceRow[] {
  return MACRO_ORDER.map((codigo) => rows.find((linha) => linha.field === codigo)).filter(
    (linha): linha is BalanceRow => linha !== undefined,
  );
}

export type RingPart = { key: 'within' | 'to_consume' | 'excess'; label: string; value: number };

const RING_LABELS: Record<RingPart['key'], string> = {
  within: 'Consumido',
  to_consume: 'Restante',
  excess: 'Acima da meta',
};

/** Partes da rosca de um macro, já prontas do motor; sem meta ou com ingestão incompleta = `null` (sem gráfico). */
export function ringParts(row: BalanceRow): RingPart[] | null {
  if (row.within_target == null || row.to_consume == null || row.excess == null) return null;
  const partes: RingPart[] = [
    { key: 'within', label: RING_LABELS.within, value: row.within_target },
    { key: 'to_consume', label: RING_LABELS.to_consume, value: row.to_consume },
    { key: 'excess', label: RING_LABELS.excess, value: row.excess },
  ];
  return partes.filter((parte) => parte.value > 0 || parte.key !== 'excess');
}

export type WeekBarRow = { date: string; label: string; consumido: number | null; meta: number | null; incompleto: boolean };

/** Barras da semana do diário: kcal consumida (só de dia com total completo) × meta, direto da semana da API. */
export function weekBarRows(week: NutritionWeek | undefined, label: (isoDate: string) => string): WeekBarRow[] {
  if (!week) return [];
  return week.days.map((dia) => ({
    date: dia.local_date,
    label: label(dia.local_date),
    // `intake_kcal` já vem nulo quando o dia é incompleto ou não tem refeição (decisão do motor).
    consumido: dia.intake_kcal,
    meta: dia.target?.kcal ?? null,
    incompleto: dia.intake_incomplete,
  }));
}

export type ShareRow = { date: string; label: string; percent: number | null; registrado: boolean; incompleto: boolean };

/** Fração da meta de um macro por dia, em % (a fração vem do motor; só muda a unidade). */
export function shareRows(days: readonly DashboardDay[], field: string, label: (isoDate: string) => string): ShareRow[] {
  return days.map((dia) => ({
    date: dia.local_date,
    label: label(dia.local_date),
    percent: shareToPercent(dia.macros[field]?.share),
    registrado: dia.logged,
    incompleto: dia.intake_incomplete,
  }));
}

export type WeekAdherenceRow = {
  start: string;
  label: string;
  kcal: number | null;
  proteina: number | null;
  parcial: boolean;
  /** Semana com dias registrados suficientes (`adherence.valid_week` do motor); senão, semana incompleta. */
  valida: boolean;
  diasRegistrados: number;
};

/** Aderência por semana (kcal e proteína, em % da meta), da `weekly_budget.week_report` de cada semana. */
export function weekAdherenceRows(weeks: readonly DashboardWeek[], label: (isoDate: string) => string): WeekAdherenceRow[] {
  return weeks.map((semana) => ({
    start: semana.start,
    label: label(semana.start),
    kcal: shareToPercent(semana.report.adherence.kcal_share),
    proteina: shareToPercent(semana.report.adherence.protein_share),
    parcial: semana.partial,
    valida: semana.report.adherence.valid_week,
    diasRegistrados: semana.report.adherence.logged_days,
  }));
}

export type BodyRow = { date: string; label: string; peso: number | null; media: number | null; gordura: number | null; musculo: number | null };

/** Séries de peso (com média móvel), %G e massa muscular; cada gráfico filtra os pontos que tem. */
export function bodyRows(points: readonly BodyPoint[], label: (isoDate: string) => string): BodyRow[] {
  return points.map((ponto) => ({
    date: ponto.local_date,
    label: label(ponto.local_date),
    peso: ponto.weight_kg,
    media: ponto.weight_trend_kg,
    gordura: ponto.body_fat_percent,
    musculo: ponto.muscle_mass_kg,
  }));
}

/** Há ao menos um ponto com o valor (o gráfico só aparece com dado). */
export function hasSeries(rows: readonly BodyRow[], key: 'peso' | 'gordura' | 'musculo'): boolean {
  return rows.some((linha) => linha[key] != null);
}

export type CurveRow = { date: string; label: string; plano: number | null; ritmo: number | null; peso: number | null };

/** Rótulos dos estados da curva (só apresentação; o estado vem pronto do motor). */
export const CURVE_STATUS_LABEL: Record<ProjectionCurve['status'], string> = {
  projected: 'Projetada',
  goal_reached: 'Já no alvo',
  unavailable: 'Indisponível',
};

/** Junta, por data, os pontos das duas curvas e as pesagens reais, em ordem de data. Só reorganiza valores prontos. */
export function curveRows(curves: ProjectionCurves, points: readonly BodyPoint[], label: (isoDate: string) => string): CurveRow[] {
  const porData = new Map<string, CurveRow>();
  const linha = (data: string) => {
    const dia = data.slice(0, 10);
    let l = porData.get(dia);
    if (!l) {
      l = { date: dia, label: label(dia), plano: null, ritmo: null, peso: null };
      porData.set(dia, l);
    }
    return l;
  };
  for (const p of points) if (p.weight_kg != null) linha(p.local_date).peso = p.weight_kg;
  for (const pt of curves.plan.points) if (pt.date) linha(pt.date).plano = pt.weight_kg;
  for (const pt of curves.observed.points) if (pt.date) linha(pt.date).ritmo = pt.weight_kg;
  const rows = [...porData.values()].sort((a, b) => a.date.localeCompare(b.date));
  // Intervalo cruzando o ano: rótulo com o ano, para não repetir dd/mm ambíguo. Só compara os anos das datas ISO.
  if (rows.length > 1 && rows[0].date.slice(0, 4) !== rows[rows.length - 1].date.slice(0, 4)) {
    for (const r of rows) r.label = dateLabelWithYear(r.date);
  }
  return rows;
}

/** Rótulo dd/mm/aa de uma data ISO, sem escorregar de fuso. */
export function dateLabelWithYear(isoDate: string): string {
  const [ano, mes, dia] = isoDate.slice(0, 10).split('-');
  return ano && mes && dia ? `${dia}/${mes}/${ano.slice(2)}` : isoDate;
}

/** Rótulo curto dd/mm de uma data ISO, sem escorregar de fuso. */
export function shortDateLabel(isoDate: string): string {
  const [, mes, dia] = isoDate.slice(0, 10).split('-');
  return mes && dia ? `${dia}/${mes}` : isoDate;
}

/** Rótulo do macro (nome da RDC 429) com a unidade, para o título do gráfico. */
export function macroTitle(field: string): string {
  const campo = nutrientField(field);
  return campo ? `${campo.label}` : field;
}

export function macroUnit(field: string): string {
  return nutrientField(field)?.unit ?? '';
}

/** Há ao menos um valor numérico na série (o gráfico só desenha eixos quando há dado). */
export function hasValues<T>(rows: readonly T[], pick: (row: T) => number | null | undefined): boolean {
  return rows.some((linha) => pick(linha) != null);
}

type NutritionJson = Record<string, unknown>;
const NUTRITION_JSON = motorConstants.nutrition as unknown as NutritionJson;

/** Código do 4º modo de gasto, do dono (`nutrition.adaptive_tdee_mode` do JSON gerado). */
export const ADAPTIVE_TDEE_MODE: string = NUTRITION_JSON.adaptive_tdee_mode as string;

/** Padrão do modo da kcal do relógio no adaptativo (`nutrition.default_watch_calorie_mode`). */
export const DEFAULT_WATCH_CALORIE_MODE = NUTRITION_JSON.default_watch_calorie_mode as 'active' | 'gross' | 'unknown';

/** Dica de um campo do plano no modo adaptativo (`nutrition.adaptive_field_hints[campo]`); sem texto do dono, sem dica. */
export function adaptiveFieldHint(field: string): string | undefined {
  return (NUTRITION_JSON.adaptive_field_hints as Record<string, string | undefined> | undefined)?.[field];
}
