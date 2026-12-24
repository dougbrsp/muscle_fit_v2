"""Motor de nutrição (Lote L1 do plano `docs/nutricao/PLANO_NUTRICAO_2026-10-14.md`).

Fonte única da verdade de toda regra, constante e rótulo de nutrição (mapa
`docs/motores/FONTES_DA_VERDADE.md` §3.7; guarda
`api/tests/unit/test_guarda_fontes_da_verdade.py`). Python puro, sem I/O:
constantes `Final`, dataclasses `frozen=True` com `to_dict()`, `None` = não
calculável (+ código em `limitations`).

Módulos (um dono por regra):
- `anthropometrics`: sexo, idade, IMC, nível/fatores de atividade, `Subject`.
- `bmr`: Mifflin-St Jeor, Katch-McArdle, Cunningham, Harris-Benedict; seleção.
- `energy_expenditure`: kcal do treino (informada > MET; sem Keytel, D-K), TDEE.
- `body_composition`: %G Marinha dos EUA (forma métrica em cm), MLG, FFMI, cintura/altura, peso-alvo.
- `energy_density`: Hall 2008 / Forbes (kcal por kg de variação de peso).
- `expenditure_check`: divergência entre o gasto estimado pelo plano e o indicado pela
  ingestão e pela balança, com margem de 95% (#643; só leitura).
- `daily_routine`: passos da rotina diária, dia a fechar, janela de recálculo e elegibilidade (#643).
- `strategy`: cutting / bulking / manutenção, faixas, defaults, alvo calórico.
- `macros`: Atwater, fibra, divisão em gramas, proteína por refeição.
- `carb_cycling`: distribuição semanal do carbo com média preservada; dias
  escolhidos pelo usuário e proposta a partir do Modelo (N1).
- `manual_targets`: gramas manuais validadas (dentro / aviso / bloqueio, N1).
- `phases`: calendário (MATADOR, ICECAP, refeeds, teto de semanas, %G de parada)
  e projeção até o alvo de peso ou de %G (N1).
- `adaptive_tdee`: gasto observado; só SUGERE recálculo (D-J).
- `weekly_budget`: orçamento, banco e aderência da semana.
- `meal_math`: gramas por unidade/porção, macros de item/refeição, consistência.
- `food_text`: normalização de nome, sinônimos pt-BR, matching e busca (L3a).
- `catalog`: catálogo de alimentos — fontes, citação/licença, base, campos por
  100 g/ml da RDC 429 e regras de entrada de alimento e porção (L3a).
- `external_sources`: USDA FoodData Central e Open Food Facts — ids/chaves de
  nutriente, conversões, escolha da energia, código de barras e limite diário
  de consultas ao OFF (L3b).
- `diary`: diário de refeições — refeição (`MealSlot`), origem, entrada da
  refeição e do item, água e fome do dia (L4).
- `favorites`: alimentos preferidos do usuário — teto da lista, porção padrão (pela
  matemática do diário: `meal_math` + `diary`) e ordem (N3).
- `labels`: rótulos pt-BR, vocabulário RDC 429 e texto das limitações.
- `daily_target`: orquestrador `compute_daily_target`, `ENGINE_VERSION`,
  congelamento da meta materializada e contexto do dia (L2b).
- `plan`: parâmetros do plano do aluno (defaults + validação), estado e vigência (L2b).
- `subject`: `Subject` do dia a partir das leituras de perfil/bioimpedância/fita (L2b).
- `ai_usage`: uso e cota de IA das features de nutrição — features, status,
  cota diária, job type de cada feature e custo por modelo (L5a).
- `meal_parse`: leitura da refeição por IA — vocabulário da IA, estimativa por
  100 g, casamento com o catálogo e o item estimado no diário (L5b).
- `label_photo`: foto do rótulo — upload (tamanho, tipo), chave e retenção no
  S3, redução no navegador e a revisão da leitura da IA (L6).

`export_for_frontend()` gera o bloco `nutrition` de
`frontend/src/lib/motor-constants.generated.json` (via
`api/tests/unit/test_m76_lote1b_espelhos_fe.py --gravar`): rótulos, códigos,
faixas de formulário, campos da RDC 429, porções genéricas e slots de refeição.
Nenhum coeficiente de cálculo vai para o FE — o frontend não recalcula.

Consumidores em runtime (L2b, mapa §47): `api/app/nutrition_targets_service.py`
(materialização via `compute_daily_target`) e `api/app/nutrition_plans.py`
(rotas do plano, que validam com `plan.build_plan_settings`). L3a (mapa §48):
`api/app/nutrition_foods.py` (catálogo: busca por `food_text`, entrada por
`catalog`) e `api/app/nutrition_access.py` (quem edita/promove um alimento).
L3b (mapa §49): `api/app/nutrition_external_foods.py` (código de barras e USDA,
pelo `external_sources`) e o cliente HTTP `api/app/external_food_sources.py`.
L4 (mapa §52): `api/app/nutrition_meals.py` (refeições: `meal_math` + `diary`),
`api/app/nutrition_days.py` (dia e semana: `weekly_budget`, `daily_target`,
`energy_expenditure`) e `nutrition_targets_service.ensure_diary_targets`.
L5a (mapa §54): `api/app/nutrition_ai_quota.py` (`ai_usage_log`: cota, reserva,
fechamento e sweep, pelo `ai_usage`).
L5b (mapa §55): `api/app/nutrition_meal_parse.py` (rota 202 + cota),
`api/app/nutrition_meal_parse_ai.py` (prompt e schema), o worker
`api/app/nutrition_meal_parse_worker.py` e o item estimado em `nutrition_meals.py`.
L6 (mapa §56): `api/app/nutrition_label_photo.py` (upload e 202),
`api/app/nutrition_label_storage.py` (S3) e o worker `api/app/nutrition_label_ai.py`
(leitura pela IA + `label_photo.review_reading`). L10 (mapa §80): a foto do prato,
com o dono `meal_photo`, em `api/app/nutrition_meal_photo.py` (upload e 202),
`api/app/nutrition_meal_photo_storage.py` (S3) e `api/app/nutrition_meal_photo_ai.py`.
"""

from __future__ import annotations

from typing import Any

from . import (  # noqa: F401  (reexport dos módulos do pacote)
    activity_energy,
    adaptive_energy,
    adaptive_tdee,
    ai_usage,
    anthropometrics,
    bmr,
    body_composition,
    carb_cycling,
    catalog,
    daily_routine,
    daily_target,
    diary,
    energy_density,
    energy_expenditure,
    expenditure_check,
    external_sources,
    food_text,
    label_photo,
    meal_photo,
    neat,
    weekly_balance,
    plan_suggestion,
    labels,
    macros,
    manual_targets,
    meal_math,
    meal_parse,
    phases,
    plan,
    strategy,
    strength_energy,
    subject,
    weekly_budget,
    weight_trend,
)
from .daily_target import ENGINE_VERSION, DailyTarget, DayContext, PlanParams, compute_daily_target  # noqa: F401

__all__ = [
    "ENGINE_VERSION",
    "DailyTarget",
    "DayContext",
    "PlanParams",
    "compute_daily_target",
    "export_for_frontend",
]


def _codes(enum_cls: Any) -> list[str]:
    return [member.value for member in enum_cls]


def _range(bounds: tuple[Any, Any]) -> list[Any]:
    return [bounds[0], bounds[1]]


def export_for_frontend() -> dict[str, Any]:
    """Bloco `nutrition` de `motor-constants.generated.json` (só exibição e
    validação de formulário; nenhum coeficiente de cálculo)."""
    lb = labels
    st = strategy
    return {
        "engine_version": ENGINE_VERSION,
        "sexes": _codes(anthropometrics.Sex),
        "sex_labels": lb.labels_by_code(lb.SEX_LABELS),
        "activity_levels": _codes(anthropometrics.ActivityLevel),
        "activity_level_labels": lb.labels_by_code(lb.ACTIVITY_LEVEL_LABELS),
        "strategies": _codes(st.Strategy),
        "strategy_labels": lb.labels_by_code(lb.STRATEGY_LABELS),
        "protein_bases": _codes(st.ProteinBasis),
        "protein_basis_labels": lb.labels_by_code(lb.PROTEIN_BASIS_LABELS),
        "macro_priorities": _codes(strategy.MacroPriority),
        "macro_priority_labels": lb.labels_by_code(lb.MACRO_PRIORITY_LABELS),
        "default_macro_priority": strategy.DEFAULT_MACRO_PRIORITY.value,
        "manual_training_modes": _codes(manual_targets.ManualTrainingMode),
        "manual_training_mode_labels": lb.labels_by_code(lb.MANUAL_TRAINING_MODE_LABELS),
        "manual_training_mode_hints": lb.labels_by_code(lb.MANUAL_TRAINING_MODE_HINTS),
        "default_manual_training_mode": manual_targets.DEFAULT_MANUAL_TRAINING_MODE.value,
        # Modos das gramas manuais que valem para cada modo de gasto do treino (a tela só oferece estes).
        "manual_training_modes_by_tdee_mode": {
            modo.value: [m.value for m in plan.manual_training_modes_for(modo)] for modo in energy_expenditure.TdeeMode
        },
        "range_statuses": _codes(manual_targets.RangeStatus),
        "range_status_labels": lb.labels_by_code(lb.RANGE_STATUS_LABELS),
        "goal_kinds": _codes(phases.GoalKind),
        "goal_kind_labels": lb.labels_by_code(lb.GOAL_KIND_LABELS),
        "projection_statuses": _codes(phases.ProjectionStatus),
        "projection_status_labels": lb.labels_by_code(lb.PROJECTION_STATUS_LABELS),
        "weekday_names": {str(indice): nome for indice, nome in lb.WEEKDAY_LABELS.items()},
        "carb_cycle_policies": _codes(carb_cycling.CarbCyclePolicy),
        "carb_cycle_policy_labels": lb.labels_by_code(lb.CARB_CYCLE_POLICY_LABELS),
        "carb_cycle_policy_hints": lb.labels_by_code(lb.CARB_CYCLE_POLICY_HINTS),
        "default_carb_cycle_policy": carb_cycling.DEFAULT_CARB_CYCLE_POLICY.value,
        # Avisos do ciclo com compensação de gordura (L53): o FE só compara o código, sem regra numérica.
        "fat_compensation_carb_limited": carb_cycling.LIMIT_FAT_COMPENSATION_CARB_LIMITED,
        "fat_compensation_cycle_skipped": carb_cycling.LIMIT_FAT_COMPENSATION_CYCLE_SKIPPED,
        "fat_compensation_ignored_manual": carb_cycling.LIMIT_FAT_COMPENSATION_IGNORED_MANUAL,
        "fat_compensation_ignored_manual_label": lb.limitation_label(carb_cycling.LIMIT_FAT_COMPENSATION_IGNORED_MANUAL),
        "fat_compensation_policy": carb_cycling.CarbCyclePolicy.FAT_COMPENSATION.value,
        "day_kinds": _codes(carb_cycling.DayKind),
        "default_day_kind": carb_cycling.DayKind.NORMAL.value,
        "day_kind_labels": lb.labels_by_code(lb.DAY_KIND_LABELS),
        "meal_slots": _codes(lb.MealSlot),
        "meal_slot_labels": lb.labels_by_code(lb.MEAL_SLOT_LABELS),
        "bmr_formulas": _codes(bmr.BmrFormula),
        "bmr_formula_labels": lb.labels_by_code(lb.BMR_FORMULA_LABELS),
        "default_bmr_formula": bmr.DEFAULT_BMR_FORMULA.value,
        "tdee_modes": _codes(energy_expenditure.TdeeMode),
        "tdee_mode_labels": lb.labels_by_code(lb.TDEE_MODE_LABELS),
        "tdee_mode_hints": lb.labels_by_code(lb.TDEE_MODE_HINTS),
        "routine_levels": _codes(anthropometrics.ActivityLevel),
        "routine_level_labels": lb.labels_by_code(lb.ROUTINE_LEVEL_LABELS),
        "routine_level_factors": {
            nivel.value: fator for nivel, fator in anthropometrics.NON_EXERCISE_ACTIVITY_FACTORS.items()
        },
        "default_routine_level": energy_expenditure.ROUTINE_ACTIVITY_LEVEL_DEFAULT.value,
        # #587: faixa e passo do fator de atividade informado como número (dono: `energy_expenditure`).
        "activity_factor_input": {
            "min": energy_expenditure.ACTIVITY_FACTOR_INPUT_MIN,
            "max": energy_expenditure.ACTIVITY_FACTOR_INPUT_MAX,
            "step": energy_expenditure.ACTIVITY_FACTOR_INPUT_STEP,
            "decimals": energy_expenditure.ACTIVITY_FACTOR_INPUT_DECIMALS,
            "error_message": energy_expenditure.ACTIVITY_FACTOR_INPUT_ERROR_MESSAGE,
        },
        # #591: modo NEAT, faixa do kcal/passo informado e a fórmula do padrão (só para o texto; o número padrão do
        # usuário vem pronto da prévia em `tdee.neat.kcal_per_step`). Dono: `neat`.
        "neat_tdee_mode": energy_expenditure.TdeeMode.NEAT_STEPS.value,
        "kcal_per_step_input": {
            "min": neat.KCAL_PER_STEP_MIN,
            "max": neat.KCAL_PER_STEP_MAX,
            "step": neat.KCAL_PER_STEP_STEP,
            "decimals": neat.KCAL_PER_STEP_DECIMALS,
            "error_message": neat.KCAL_PER_STEP_ERROR_MESSAGE,
        },
        "neat_default_coefficient": {
            "kcal_per_kg_per_km": neat.NEAT_KCAL_PER_KG_PER_KM,
            "stride_height_ratio": neat.STRIDE_HEIGHT_RATIO,
        },
        "neat_steps_avg_window_days": neat.STEPS_AVG_WINDOW_DAYS,
        # #598: equilíbrio semanal (dono: `weekly_balance`); o front só exibe e valida a faixa.
        "weekly_balance": {
            "spread_share": weekly_balance.WEEKLY_BALANCE_SPREAD_SHARE,
            "default_for_new_draft": weekly_balance.WEEKLY_BALANCE_DEFAULT_FOR_NEW_DRAFT,
            "floor_kcal_range": list(weekly_balance.WEEKLY_BALANCE_FLOOR_RANGE_KCAL),
            "cap_kcal_range": list(weekly_balance.WEEKLY_BALANCE_CAP_RANGE_KCAL),
            "tdee_modes": sorted(m.value for m in weekly_balance.WEEKLY_BALANCE_TDEE_MODES),
        },
        "auto_tdee_mode": energy_expenditure.TdeeMode.AUTO_INTERVALS.value,
        # Modo adaptativo (Lote C): o frontend usa o código para mostrar os campos e as dicas; sem regra numérica.
        "adaptive_tdee_mode": energy_expenditure.TdeeMode.ADAPTIVE_BALANCE.value,
        "adaptive_field_hints": dict(lb.ADAPTIVE_FIELD_HINTS),
        "watch_calorie_modes": _codes(activity_energy.CalorieMode),
        "watch_calorie_mode_labels": lb.labels_by_code(lb.CALORIE_MODE_LABELS),
        "default_watch_calorie_mode": plan.DEFAULT_WATCH_CALORIE_MODE.value,
        "intervals_sync_max_age_minutes": energy_expenditure.INTERVALS_SYNC_MAX_AGE_MINUTES,
        "default_tdee_mode": energy_expenditure.DEFAULT_TDEE_MODE.value,
        "session_kinds": _codes(energy_expenditure.SessionKind),
        "session_kind_labels": lb.labels_by_code(lb.SESSION_KIND_LABELS),
        "training_kcal_natures": _codes(energy_expenditure.TrainingKcalNature),
        "training_kcal_nature_labels": lb.labels_by_code(lb.TRAINING_KCAL_NATURE_LABELS),
        "meal_natures": _codes(meal_math.MealNature),
        "meal_nature_labels": lb.labels_by_code(lb.MEAL_NATURE_LABELS),
        "meal_nature_mixed": meal_math.MealNature.MIXED.value,
        "body_fat_methods": _codes(body_composition.BodyFatMethod),
        "body_fat_method_labels": lb.labels_by_code(lb.BODY_FAT_METHOD_LABELS),
        "phase_kinds": _codes(phases.PhaseKind),
        "phase_kind_labels": lb.labels_by_code(lb.PHASE_KIND_LABELS),
        "break_protocols": _codes(phases.BreakProtocol),
        "break_protocol_labels": lb.labels_by_code(lb.BREAK_PROTOCOL_LABELS),
        "plan_states": _codes(plan.PlanState),
        "plan_state_labels": lb.labels_by_code(lb.PLAN_STATE_LABELS),
        # Campo do formulário -> a única estratégia em que ele vale (L2b).
        "strategy_only_fields": {campo: estrategia.value for campo, estrategia in plan.STRATEGY_ONLY_FIELDS.items()},
        # Gasto adaptativo em sombra (Lote A): só exibição; o frontend não recalcula nem classifica.
        # Rótulos pt-BR por grupo e código (`adaptive_energy_labels[grupo][codigo]`); o frontend só exibe.
        "adaptive_energy_labels": {
            "confidence_level": lb.labels_by_code(lb.CONFIDENCE_LEVEL_LABELS),
            "calorie_mode": lb.labels_by_code(lb.CALORIE_MODE_LABELS),
            "activity_flag": lb.labels_by_code(lb.ACTIVITY_FLAG_LABELS),
            "data_quality_flag": dict(lb.DATA_QUALITY_FLAG_LABELS),
            "suspension_reason": dict(lb.SUSPENSION_REASON_LABELS),
            "unavailable_reason": dict(lb.ADAPTIVE_UNAVAILABLE_LABELS),
            "day_sync_status": dict(lb.DAY_SYNC_STATUS_LABELS),
            "day_confirmation_source": dict(lb.DAY_CONFIRMATION_SOURCE_LABELS),
            "completeness_source": dict(lb.COMPLETENESS_SOURCE_LABELS),
            "report_adaptive_basis": dict(lb.REPORT_ADAPTIVE_BASIS_LABELS),
            "activity_correction_action": dict(lb.ACTIVITY_CORRECTION_ACTION_LABELS),
            "activity_correction_energy_kind": dict(lb.ACTIVITY_CORRECTION_ENERGY_KIND_LABELS),
            "activity_kcal_classification": dict(lb.ACTIVITY_KCAL_CLASSIFICATION_LABELS),
            "activity_source": dict(lb.ACTIVITY_SOURCE_LABELS),
            "adjustment_state": dict(lb.ADJUSTMENT_STATE_LABELS),
            "provisional_origin": dict(lb.PROVISIONAL_ORIGIN_LABELS),
            "provisional_kcal_nature": dict(lb.PROVISIONAL_KCAL_NATURE_LABELS),
            "adjustment_usage": dict(lb.ADJUSTMENT_USAGE_LABELS),
            "provisional_text": {"title": lb.PROVISIONAL_ACTIVITY_TITLE},
            "quality_component": dict(lb.QUALITY_COMPONENT_LABELS),
            "window_selection_reason": dict(lb.WINDOW_SELECTION_REASON_LABELS),
            "plan_event_kind": dict(lb.PLAN_EVENT_KIND_LABELS),
        },
        # Códigos que o frontend compara (sem repetir literais): origem da completude e tipo de energia da correção.
        "adaptive_codes": {
            "completeness_source_manual_close": adaptive_energy.COMPLETENESS_SOURCE_MANUAL_CLOSE,
            "completeness_source_intake_rule": adaptive_energy.COMPLETENESS_SOURCE_INTAKE_RULE,
            "completeness_source_auto_close": adaptive_energy.COMPLETENESS_SOURCE_AUTO_CLOSE,
            "close_source_manual": adaptive_energy.CLOSE_SOURCE_MANUAL,
            "close_source_auto": adaptive_energy.CLOSE_SOURCE_AUTO,
            "correction_action_exclude": activity_energy.CORRECTION_ACTION_EXCLUDE,
            "correction_action_reclassify": activity_energy.CORRECTION_ACTION_RECLASSIFY,
            "correction_energy_kind_active": activity_energy.CalorieMode.ACTIVE.value,
            "correction_energy_kind_gross": activity_energy.CalorieMode.GROSS.value,
            "kcal_classification_auto": activity_energy.KCAL_CLASSIFICATION_AUTO,
            "kcal_classification_manual": activity_energy.KCAL_CLASSIFICATION_MANUAL,
            "activity_source_intervals": activity_energy.FINGERPRINT_SOURCE_DEFAULT,
            "adjustment_state_provisional": adaptive_energy.ADJUSTMENT_STATE_PROVISIONAL,
            "adjustment_state_confirmed": adaptive_energy.ADJUSTMENT_STATE_CONFIRMED,
            "adjustment_state_no_data": adaptive_energy.ADJUSTMENT_STATE_NO_DATA,
            "provisional_origin_imported": lb.PROVISIONAL_ORIGIN_IMPORTED,
            "provisional_origin_app_only": lb.PROVISIONAL_ORIGIN_APP_ONLY,
            "provisional_kcal_nature_reported": lb.PROVISIONAL_KCAL_NATURE_REPORTED,
            "provisional_kcal_nature_estimated": lb.PROVISIONAL_KCAL_NATURE_ESTIMATED,
            "day_sync_status_confirmed": activity_energy.DAY_SYNC_STATUS_CONFIRMED,
            "day_sync_status_pending": activity_energy.DAY_SYNC_STATUS_PENDING,
            "notice_meal_item_low_confidence": lb.NOTICE_MEAL_ITEM_LOW_CONFIDENCE,
        },
        "notices": dict(lb.NOTICE_LABELS),
        "units": _codes(meal_math.Unit),
        "form_ranges": {
            "height_cm": _range(anthropometrics.HEIGHT_CM_RANGE),
            "weight_kg": _range(anthropometrics.WEIGHT_KG_RANGE),
            "body_fat_percent": _range(body_composition.BODY_FAT_RANGE_VALID),
            "meals_per_day": _range(macros.MEALS_PER_DAY_RANGE),
            "cutting": {
                "protein_basis": st.StrategyParams.defaults_for(st.Strategy.CUTTING).protein_basis.value,
                "weekly_rate_share": _range(st.CUT_WEEKLY_RATE_SHARE_RANGE),
                "weekly_rate_share_default": st.CUT_WEEKLY_RATE_SHARE_DEFAULT,
                "protein_g_per_kg": _range(st.CUT_PROTEIN_G_PER_KG_RANGE),
                "protein_g_per_kg_default": st.CUT_PROTEIN_G_PER_KG_DEFAULT,
                "fat_kcal_share": _range(st.CUT_FAT_KCAL_SHARE_RANGE),
                "fat_kcal_share_default": st.CUT_FAT_KCAL_SHARE_DEFAULT,
                "max_deficit_share": st.CUT_MAX_DEFICIT_SHARE,
                "min_intake_bmr_multiple": st.CUT_MIN_INTAKE_BMR_MULTIPLE,
            },
            "bulking": {
                "protein_basis": st.StrategyParams.defaults_for(st.Strategy.BULKING).protein_basis.value,
                "surplus_share": _range(st.BULK_SURPLUS_SHARE_RANGE),
                "surplus_share_default": st.BULK_SURPLUS_SHARE_DEFAULT,
                "surplus_share_advanced": _range(st.BULK_SURPLUS_SHARE_RANGE_ADVANCED),
                "surplus_share_default_advanced": st.BULK_SURPLUS_SHARE_DEFAULT_ADVANCED,
                "protein_g_per_kg": _range(st.BULK_PROTEIN_G_PER_KG_RANGE),
                "protein_g_per_kg_default": st.BULK_PROTEIN_G_PER_KG_DEFAULT,
                "fat_kcal_share": _range(st.BULK_FAT_KCAL_SHARE_RANGE),
                "fat_kcal_share_default": st.BULK_FAT_KCAL_SHARE_DEFAULT,
                "carb_min_g_per_kg": _range(st.BULK_CARB_MIN_G_PER_KG_RANGE),
                "carb_min_g_per_kg_default": st.BULK_CARB_MIN_G_PER_KG,
            },
            "maintenance": {
                "protein_basis": st.StrategyParams.defaults_for(st.Strategy.MAINTENANCE).protein_basis.value,
                "protein_g_per_kg": _range(st.MAINT_PROTEIN_G_PER_KG_RANGE),
                "protein_g_per_kg_default": st.MAINT_PROTEIN_G_PER_KG_DEFAULT,
                "fat_kcal_share": _range(st.MAINT_FAT_KCAL_SHARE_RANGE),
                "fat_kcal_share_default": st.MAINT_FAT_KCAL_SHARE_DEFAULT,
                "tolerance_share": st.MAINT_TOLERANCE_SHARE,
                "maintenance_kcal_adjust": _range(st.MAINT_KCAL_ADJUST_RANGE),
                "maintenance_kcal_adjust_default": st.MAINT_KCAL_ADJUST_DEFAULT,
            },
            # #372: ajuste calórico percentual, gravado em `manual_targets_json[key]` = `{share_key, fat_g_per_kg_key}`.
            # `share_max` = teto da fração por estratégia (manutenção não aceita o modo); `fat_g_per_kg_warning_range` = faixa
            # da estratégia (só aviso). Os bloqueios e avisos da meta vêm da prévia (`blocking`/`warnings`).
            "calorie_balance": {
                "key": plan.CALORIE_BALANCE_KEY,
                "share_key": plan.CALORIE_BALANCE_SHARE_KEY,
                "fat_g_per_kg_key": plan.CALORIE_BALANCE_FAT_KEY,
                # Campos que o modo substitui (a API recusa com `calorie_balance_replaces_field:<campo>`).
                "replaces_fields": list(plan.CALORIE_BALANCE_REPLACES_FIELDS),
                "share_max": {
                    s.value: st.balance_share_max_for(s) for s in (st.Strategy.CUTTING, st.Strategy.BULKING)
                },
                # Palavra da direção por estratégia ("Déficit"/"Superávit"): as mesmas chaves de `share_max`.
                "direction_labels": {
                    s.value: lb.BALANCE_DIRECTION_LABELS[s] for s in (st.Strategy.CUTTING, st.Strategy.BULKING)
                },
                "fat_g_per_kg_warning_range": {st.Strategy.BULKING.value: _range(st.BULK_FAT_G_PER_KG_RANGE)},
                "g_per_kg_decimals": plan.CALORIE_BALANCE_G_PER_KG_DECIMALS,
                "percent_decimals": plan.CALORIE_BALANCE_PERCENT_DECIMALS,
                "labels": {
                    codigo: lb.limitation_label(codigo)
                    for codigo in (
                        plan.ERR_BALANCE_WITH_MANUAL,
                        plan.ERR_BALANCE_WITH_PRIORITY,
                        plan.ERR_BALANCE_REQUIRES_WEIGHT,
                        plan.ERR_BALANCE_REQUIRES_TDEE,
                        f"{plan.ERR_PARAM_NOT_APPLICABLE}:{plan.FIELD_BALANCE_SHARE}",
                        *(
                            f"{prefixo}:{campo}"
                            for prefixo in (plan.ERR_BALANCE_INCOMPLETE, st.LIMIT_PARAM_OUT_OF_RANGE)
                            for campo in (plan.FIELD_BALANCE_SHARE, plan.FIELD_FAT_G_PER_KG)
                        ),
                        *(
                            f"{prefixo}:{campo}"
                            for prefixo in (plan.ERR_BALANCE_PROTEIN_FAT_EXCESS, plan.ERR_BALANCE_PROTEIN_FAT_EXCESS_REST_DAY)
                            for campo in macros.PROTEIN_FAT_EXCESS_FIELDS
                        ),
                        plan.WARN_BALANCE_WITH_CYCLE,
                    )
                },
            },
            # #450: gordura em g/kg de nível de plano (qualquer estratégia), gravada em `manual_targets_json[key]`; a
            # unidade escolhida = `fat_g_per_kg` preenchido (null = % das kcal). Bloqueios e avisos vêm da prévia.
            "fat_g_per_kg": {
                "key": plan.PLAN_FAT_G_PER_KG_KEY,
                "decimals": plan.CALORIE_BALANCE_G_PER_KG_DECIMALS,
                "warning_range": {st.Strategy.BULKING.value: _range(st.BULK_FAT_G_PER_KG_RANGE)},
                "labels": {
                    codigo: lb.limitation_label(codigo)
                    for codigo in (
                        plan.ERR_FAT_G_PER_KG_WITH_BALANCE_OR_MANUAL,
                        plan.ERR_FAT_G_PER_KG_WITH_PRIORITY,
                        f"{plan.ERR_FAT_G_PER_KG_REPLACES_FIELD}:carb_min_g_per_kg",
                        f"{st.LIMIT_PARAM_OUT_OF_RANGE}:{plan.FIELD_FAT_G_PER_KG}",
                    )
                },
            },
            "refeed_days_per_week_default": phases.REFEED_DAYS_PER_WEEK_DEFAULT,
            "max_refeed_weekdays": phases.MAX_REFEED_WEEKDAYS,
            "default_break_protocol": plan.DEFAULT_BREAK_PROTOCOL.value,
            "max_cut_weeks_without_break": phases.MAX_CUT_WEEKS_WITHOUT_BREAK,
            "stop_body_fat_percent": {
                st.Strategy.BULKING.value: {sex.value: valor for sex, valor in phases.BULK_STOP_BODY_FAT_PERCENT.items()},
                st.Strategy.CUTTING.value: {sex.value: valor for sex, valor in phases.CUT_STOP_BODY_FAT_PERCENT.items()},
            },
        },
        "rdc429_fields": [campo.to_dict() for campo in lb.RDC429_FIELDS],
        "generic_portions": [porcao.to_dict() for porcao in meal_math.GENERIC_PORTIONS.values()],
        # Catálogo de alimentos (L3a): vocabulário, campos e citações para a tela
        # `/nutricao/alimentos`; regras de entrada e permissões ficam na API.
        "food_sources": _codes(catalog.FoodSource),
        "food_source_labels": lb.labels_by_code(lb.FOOD_SOURCE_LABELS),
        "food_bases": [base.value for base in catalog.FOOD_BASES],
        "food_basis_labels": lb.labels_by_code(lb.FOOD_BASIS_LABELS),
        "default_food_basis": catalog.DEFAULT_FOOD_BASIS.value,
        "food_per_100_fields": list(catalog.PER_100_FIELDS),
        "food_serving_fields": list(catalog.SERVING_FIELDS),
        "food_required_fields": list(catalog.REQUIRED_PER_100_FIELDS),
        "food_citations": {fonte.value: texto for fonte, texto in catalog.SOURCE_CITATIONS.items()},
        # Fontes externas (L3b): licença de cada fonte para o rodapé (ODbL exige a
        # atribuição, R4) e os tipos de dado do USDA que a importação aceita.
        "food_licenses": {fonte.value: texto for fonte, texto in catalog.SOURCE_LICENSES.items()},
        "usda_data_types": _codes(external_sources.UsdaDataType),
        "usda_data_type_labels": lb.labels_by_code(lb.USDA_DATA_TYPE_LABELS),
        # Diário (L4): rótulos das unidades, campos de nutriente exibidos
        # e faixas do formulário; macros, totais e balanço vêm da API.
        "unit_labels": lb.labels_by_code(lb.UNIT_LABELS),
        "portion_units": [unidade.value for unidade in meal_math.PORTION_UNITS],
        "nutrient_fields": list(meal_math.NUTRIENT_FIELDS),
        "energy_field": meal_math.ENERGY_FIELD,
        "item_nutrient_fields": [meal_math.ENERGY_FIELD, *meal_math.ATWATER_MACRO_FIELDS],
        "meal_max_items": diary.MEAL_MAX_ITEMS,
        # Lançamento rápido (D2, 2026-11-04): campos, teto e natureza do item lançado à mão. A tela só
        # rotula e limita a digitação; obrigatoriedade e faixas são da API (`diary.validate_quick_entry`).
        "quick_entry": {
            "nutrient_fields": list(diary.QUICK_ENTRY_NUTRIENT_FIELDS),
            "name_max_chars": diary.QUICK_ENTRY_NAME_MAX_CHARS,
            "nature": diary.QUICK_ENTRY_NATURE.value,
            "source": diary.QUICK_ENTRY_SOURCE,
            "unit": diary.QUICK_ENTRY_UNIT.value,
        },
        # Base da tabela do alimento (D1): digitada por esta quantidade; o motor converte para por 100.
        "table_base": {
            "default": catalog.TABLE_BASE_DEFAULT,
            "min": catalog.TABLE_BASE_AMOUNT_MIN,
            "units": [base.value for base in catalog.FOOD_BASES],
            "unit_labels": lb.labels_by_code(lb.TABLE_BASE_UNIT_LABELS),
            "max": catalog.TABLE_BASE_AMOUNT_MAX,
            "display_decimals": catalog.TABLE_BASE_DISPLAY_DECIMALS,
        },
        # Leitura da refeição por IA (L5b): teto do texto e a decisão de cada item.
        # A cota do dia vem da API (`GET /nutrition/meals/parse/quota`), nunca daqui.
        "meal_parse": {
            "text_max_chars": meal_parse.TEXT_MAX_CHARS,
            "match_statuses": _codes(meal_parse.MatchStatus),
            "match_status_labels": lb.labels_by_code(lb.MEAL_PARSE_MATCH_STATUS_LABELS),
            "estimate_source": meal_parse.ESTIMATE_SOURCE.value,
            "estimate_basis": meal_parse.ESTIMATE_BASIS.value,
            # Natureza do item conforme a origem que a pessoa escolhe no editor.
            "catalog_item_nature": meal_parse.CATALOG_ITEM_NATURE.value,
            "estimate_item_nature": meal_parse.ESTIMATE_ITEM_NATURE.value,
            "quota_exceeded_label": lb.ai_quota_exceeded_label(ai_usage.AiFeature.MEAL_PARSE),
        },
        # Foto do rótulo (L6): parâmetros da redução por canvas e do upload (a API
        # confere de novo: 413/415) e a legibilidade que a leitura devolve.
        "label_photo": {
            "max_bytes": label_photo.LABEL_PHOTO_MAX_BYTES,
            "content_type": label_photo.LABEL_PHOTO_CONTENT_TYPE,
            "resize_max_edge_px": label_photo.RESIZE_MAX_EDGE_PX,
            "resize_quality": label_photo.RESIZE_JPEG_QUALITY,
            "retention_days": label_photo.LABEL_PHOTO_RETENTION_DAYS,
            # Fonte com que o formulário da leitura é salvo (`POST /nutrition/foods`).
            "food_source": catalog.FoodSource.LABEL_PHOTO.value,
        },
        # Foto do prato (L10): redução por canvas e upload com os parâmetros do dono
        # (a API confere de novo: 413/415). A cota do dia vem da API, nunca daqui.
        "meal_photo": {
            "max_bytes": meal_photo.MEAL_PHOTO_MAX_BYTES,
            # Várias fotos da mesma refeição (#325): quantas por leitura e o teto da soma.
            "images_per_reading": meal_photo.MEAL_PHOTO_IMAGES_PER_READING,
            "total_max_bytes": meal_photo.MEAL_PHOTO_TOTAL_MAX_BYTES,
            "count_invalid_label": lb.LIMITATION_LABELS[meal_photo.ERR_MEAL_PHOTO_COUNT_INVALID],
            "total_too_large_label": lb.LIMITATION_LABELS[meal_photo.ERR_MEAL_PHOTO_TOTAL_TOO_LARGE],
            "content_type": meal_photo.MEAL_PHOTO_CONTENT_TYPE,
            "resize_max_edge_px": label_photo.RESIZE_MAX_EDGE_PX,
            "resize_quality": label_photo.RESIZE_JPEG_QUALITY,
            "retention_days": meal_photo.MEAL_PHOTO_RETENTION_DAYS,
            "retention_label": lb.days_label(meal_photo.MEAL_PHOTO_RETENTION_DAYS),
            # Origem com que a refeição é gravada (`POST /nutrition/meals`, `ai_source`).
            "meal_source": diary.MealSource.AI_PHOTO.value,
            "quota_exceeded_label": lb.ai_quota_exceeded_label(ai_usage.AiFeature.MEAL_PHOTO),
            # Dicas opcionais da pessoa (#323): a API confere de novo (400) antes da cota.
            "description_max_chars": meal_photo.MEAL_PHOTO_DESCRIPTION_MAX_CHARS,
            "total_grams_max": meal_photo.MEAL_PHOTO_TOTAL_GRAMS_MAX,
            "total_grams_min": meal_photo.MEAL_PHOTO_TOTAL_GRAMS_MIN,
            "total_grams_invalid_label": lb.LIMITATION_LABELS[meal_photo.ERR_MEAL_PHOTO_TOTAL_GRAMS_INVALID],
            "description_too_long_label": lb.LIMITATION_LABELS[meal_photo.ERR_MEAL_PHOTO_DESCRIPTION_TOO_LONG],
            "edited_item_evidence": meal_photo.MEAL_PHOTO_EDITED_ITEM_EVIDENCE.value,
            "edited_item_keeps_range": meal_photo.MEAL_PHOTO_EDITED_ITEM_KEEPS_RANGE,
            "evidences": _codes(meal_photo.ItemEvidence),
            "evidence_labels": lb.labels_by_code(lb.MEAL_PHOTO_EVIDENCE_LABELS),
            "uncertainties": _codes(meal_photo.Uncertainty),
            # Código de "sem incerteza" (a tela não mostra aviso para ele).
            "uncertainty_none": meal_photo.Uncertainty.NONE.value,
            "uncertainty_labels": lb.labels_by_code(lb.MEAL_PHOTO_UNCERTAINTY_LABELS),
        },
        "label_legibilities": _codes(label_photo.LabelLegibility),
        "label_legibility_labels": lb.labels_by_code(lb.LABEL_LEGIBILITY_LABELS),
    }
