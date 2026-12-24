"""Rótulos pt-BR e vocabulário RDC 429 (dono `app/domain/nutrition/labels.py`)
e o bloco `nutrition` de `export_for_frontend()` (o FE só lê o JSON gerado)."""

from __future__ import annotations

import json
from enum import Enum

import pytest

from app.domain import nutrition
from app.domain.nutrition import labels as lb
from app.domain.nutrition.anthropometrics import ActivityLevel, Sex
from app.domain.nutrition.bmr import BmrFormula
from app.domain.nutrition.body_composition import BodyFatMethod
from app.domain.nutrition.carb_cycling import DayKind
from app.domain.nutrition.catalog import FoodSource
from app.domain.nutrition.energy_expenditure import SessionKind, TdeeMode, TrainingKcalNature
from app.domain.nutrition.external_sources import UsdaDataType
from app.domain.nutrition.label_photo import LabelLegibility
from app.domain.nutrition.meal_math import MealNature
from app.domain.nutrition import ai_usage as _ai
from app.domain.nutrition import anthropometrics as _an
from app.domain.nutrition import bmr as _bmr
from app.domain.nutrition import body_composition as _bc
from app.domain.nutrition import carb_cycling as _cc
from app.domain.nutrition import catalog as _cat
from app.domain.nutrition import meal_math as _mm
from app.domain.nutrition import daily_target as _dt
from app.domain.nutrition import energy_expenditure as _ee
from app.domain.nutrition import external_sources as _ext
from app.domain.nutrition import label_photo as _lp
from app.domain.nutrition import phases as _phases
from app.domain.nutrition import plan_suggestion as _ps
from app.domain.nutrition import expenditure_check as _check
from app.domain.nutrition import macros as _macros
from app.domain.nutrition import manual_targets as _mt
from app.domain.nutrition import diary as _diary
from app.domain.nutrition import plan as _plan
from app.domain.nutrition import recipe as _recipe
from app.domain.nutrition import strategy as _st
from app.domain.nutrition import weekly_budget as _wb
from app.domain.nutrition.phases import BreakProtocol, PhaseKind
from app.domain.nutrition.plan import PlanState
from app.domain.nutrition.strategy import ProteinBasis, Strategy

ROTULOS = [
    (Sex, lb.SEX_LABELS, "sexes", "sex_labels"),
    (ActivityLevel, lb.ACTIVITY_LEVEL_LABELS, "activity_levels", "activity_level_labels"),
    (Strategy, lb.STRATEGY_LABELS, "strategies", "strategy_labels"),
    (ProteinBasis, lb.PROTEIN_BASIS_LABELS, "protein_bases", "protein_basis_labels"),
    (DayKind, lb.DAY_KIND_LABELS, "day_kinds", "day_kind_labels"),
    (lb.MealSlot, lb.MEAL_SLOT_LABELS, "meal_slots", "meal_slot_labels"),
    (BmrFormula, lb.BMR_FORMULA_LABELS, "bmr_formulas", "bmr_formula_labels"),
    (TdeeMode, lb.TDEE_MODE_LABELS, "tdee_modes", "tdee_mode_labels"),
    (SessionKind, lb.SESSION_KIND_LABELS, "session_kinds", "session_kind_labels"),
    (TrainingKcalNature, lb.TRAINING_KCAL_NATURE_LABELS, "training_kcal_natures", "training_kcal_nature_labels"),
    (MealNature, lb.MEAL_NATURE_LABELS, "meal_natures", "meal_nature_labels"),
    (BodyFatMethod, lb.BODY_FAT_METHOD_LABELS, "body_fat_methods", "body_fat_method_labels"),
    (PhaseKind, lb.PHASE_KIND_LABELS, "phase_kinds", "phase_kind_labels"),
    (BreakProtocol, lb.BREAK_PROTOCOL_LABELS, "break_protocols", "break_protocol_labels"),
    (PlanState, lb.PLAN_STATE_LABELS, "plan_states", "plan_state_labels"),
    (FoodSource, lb.FOOD_SOURCE_LABELS, "food_sources", "food_source_labels"),
    (UsdaDataType, lb.USDA_DATA_TYPE_LABELS, "usda_data_types", "usda_data_type_labels"),
    (LabelLegibility, lb.LABEL_LEGIBILITY_LABELS, "label_legibilities", "label_legibility_labels"),
]
IDS = [chave for _, _, chave, _ in ROTULOS]


@pytest.mark.parametrize(("enum_cls", "rotulos", "_codigos", "_rotulos"), ROTULOS, ids=IDS)
def test_todo_codigo_tem_rotulo_unico_e_nao_vazio(enum_cls: type[Enum], rotulos, _codigos, _rotulos):
    assert set(rotulos) == set(enum_cls)
    assert all(isinstance(texto, str) and texto.strip() == texto and texto for texto in rotulos.values())
    assert len(set(rotulos.values())) == len(rotulos)


def test_mesmo_conceito_mesmo_rotulo():
    for estrategia in Strategy:
        assert lb.PHASE_KIND_LABELS[PhaseKind(estrategia.value)] == lb.STRATEGY_LABELS[estrategia]


def test_rotulo_da_kcal_do_treino_e_natureza_nao_proveniencia():
    textos = " ".join(lb.TRAINING_KCAL_NATURE_LABELS.values()).lower()
    assert "intervals" not in textos and "manual" not in textos


def test_labels_by_code():
    assert lb.labels_by_code(lb.STRATEGY_LABELS) == {"cutting": "Cutting", "bulking": "Bulking", "maintenance": "Manutenção"}


def test_rdc429():
    codigos = [campo.code for campo in lb.RDC429_FIELDS]
    assert len(codigos) == len(set(codigos))
    obrigatorios = {campo.code for campo in lb.RDC429_FIELDS if campo.required}
    assert {"energy_kcal", "carbohydrates_g", "total_sugars_g", "added_sugars_g", "protein_g", "total_fat_g",
            "saturated_fat_g", "trans_fat_g", "fiber_g", "sodium_mg", "serving_size"} <= obrigatorios
    assert all(campo.label and campo.unit for campo in lb.RDC429_FIELDS)
    json.dumps([campo.to_dict() for campo in lb.RDC429_FIELDS])


def test_export_for_frontend():
    bloco = nutrition.export_for_frontend()
    # L1: 34; L2b: + plan_states, plan_state_labels, default_bmr_formula, strategy_only_fields, notices;
    # L3a: + food_sources, food_source_labels, food_bases, food_basis_labels, default_food_basis,
    # food_per_100_fields, food_serving_fields, food_required_fields, food_citations;
    # L3b: + food_licenses, usda_data_types, usda_data_type_labels;
    # L4: + unit_labels, portion_units, nutrient_fields, energy_field, item_nutrient_fields, hunger_levels,
    # hunger_labels, water_ml_range, meal_max_items
    # L5b: + meal_parse (teto do texto e a decisão de cada item; a cota vem da API)
    # L6: + label_photo, label_legibilities, label_legibility_labels
    # L10: + meal_photo (redução, upload, retenção e o texto da cota; a cota vem da API)
    # N2 rodada 4: + manual_training_modes, manual_training_mode_labels, manual_training_mode_hints, default_manual_training_mode
    # D1/D2 (2026-11-04): + quick_entry, table_base
    assert len(bloco) == 110  # 2026-12-19 (#591): + neat_tdee_mode, kcal_per_step_input, neat_default_coefficient, neat_steps_avg_window_days. 2026-12-18 (#587): + activity_factor_input. 2026-11-25 (L54): + fat_compensation_ignored_manual. 2026-11-22 (#248): + default_day_kind. 2026-11-20 (#242): + carb_cycle_policies/labels/hints, default_carb_cycle_policy. 2026-11-06 (Lote G): + adaptive_codes. 2026-11-06 (Lote C): + adaptive_tdee_mode, adaptive_field_hints, watch_calorie_modes/labels, default_watch_calorie_mode. 2026-11-05: + tdee_mode_hints, routine_levels/labels/factors, default_routine_level, auto_tdee_mode, intervals_sync_max_age_minutes; + adaptive_energy_labels (grupos confidence_level, calorie_mode, activity_flag, data_quality_flag, suspension_reason, unavailable_reason)
    from app.domain.nutrition import meal_parse as _mp

    assert bloco["meal_parse"] == {
        "text_max_chars": _mp.TEXT_MAX_CHARS,
        "match_statuses": [s.value for s in _mp.MatchStatus],
        "match_status_labels": {s.value: lb.MEAL_PARSE_MATCH_STATUS_LABELS[s] for s in _mp.MatchStatus},
        "estimate_source": _cat.FoodSource.AI_ESTIMATE.value,
        "estimate_basis": _mp.ESTIMATE_BASIS.value,
        "catalog_item_nature": _mp.CATALOG_ITEM_NATURE.value,
        "estimate_item_nature": _mp.ESTIMATE_ITEM_NATURE.value,
        "quota_exceeded_label": lb.ai_quota_exceeded_label("meal_parse"),
    }
    assert bloco["energy_field"] == _mm.ENERGY_FIELD and bloco["item_nutrient_fields"][0] == bloco["energy_field"]
    assert bloco["item_nutrient_fields"][1:] == list(_mm.ATWATER_MACRO_FIELDS)
    assert set(bloco["item_nutrient_fields"]) <= set(bloco["nutrient_fields"])
    # Selos e dicas do diário com o MESMO texto das limitações do motor.
    for codigo in (_dt.LIMIT_TARGET_BACKFILLED, _wb.LIMIT_INCOMPLETE_INTAKE_DAYS, _dt.LIMIT_TRAINING_UNKNOWN_FUTURE_DAY):
        assert bloco["notices"][codigo] == lb.limitation_label(codigo)
    assert str(_dt.TARGET_FREEZE_LAG_DAYS) in bloco["notices"][lb.NOTICE_TARGET_FROZEN]
    assert set(bloco["unit_labels"]) == set(bloco["units"])
    assert bloco["portion_units"] == ["unit", "portion"] and set(bloco["portion_units"]) < set(bloco["units"])
    assert set(bloco["nutrient_fields"]) <= set(bloco["food_per_100_fields"])
    assert "hunger_levels" not in bloco and "water_ml_range" not in bloco  # água e fome saíram do produto
    assert bloco["meal_max_items"] == _diary.MEAL_MAX_ITEMS
    for porcao in bloco["generic_portions"]:
        assert bloco["unit_labels"][porcao["code"]] == porcao["label"]  # mesmo rótulo da medida caseira
    rdc = {campo.code for campo in lb.RDC429_FIELDS}
    assert set(bloco["food_per_100_fields"]) <= rdc and set(bloco["food_serving_fields"]) <= rdc
    assert set(bloco["food_required_fields"]) <= set(bloco["food_per_100_fields"])
    assert bloco["food_bases"] == ["g", "ml"] and bloco["default_food_basis"] in bloco["food_bases"]
    assert set(bloco["food_basis_labels"]) == set(bloco["food_bases"])
    assert bloco["food_citations"] == {
        "taco": _cat.TACO_CITATION, "usda": _cat.USDA_CITATION, "off": _cat.OFF_CITATION,
        "fatsecret": _cat.FATSECRET_CITATION}  # #618: + fatsecret (citação e licença; contagem do bloco inalterada)
    assert bloco["food_licenses"] == {
        "taco": _cat.TACO_LICENSE, "usda": _cat.USDA_LICENSE, "off": _cat.OFF_LICENSE,
        "fatsecret": _cat.FATSECRET_LICENSE}
    assert bloco["usda_data_types"] == [t.value for t in _ext.USDA_DATA_TYPES]
    assert bloco["default_bmr_formula"] == _bmr.DEFAULT_BMR_FORMULA.value
    assert bloco["default_bmr_formula"] == _plan.build_plan_settings(strategy="maintenance").settings.bmr_formula.value
    assert bloco["strategy_only_fields"] == {campo: e.value for campo, e in _plan.STRATEGY_ONLY_FIELDS.items()}
    for campo, estrategia in bloco["strategy_only_fields"].items():
        assert campo in bloco["form_ranges"][estrategia]  # o campo existe no formulário da estratégia dona
        outras = [e for e in bloco["strategies"] if e != estrategia]
        assert all(campo not in bloco["form_ranges"][e] for e in outras)
    assert bloco["notices"] == dict(lb.NOTICE_LABELS)
    assert f"{_bmr.SCALE_BMR_DEVIATION_WARN_SHARE:.0%}" in bloco["notices"][lb.NOTICE_SCALE_BMR_DEVIATION]
    assert bloco["form_ranges"]["weight_kg"] == [_an.WEIGHT_KG_RANGE[0], _an.WEIGHT_KG_RANGE[1]]
    for estrategia in Strategy:
        base = _st.StrategyParams.defaults_for(estrategia).protein_basis.value
        assert bloco["form_ranges"][estrategia.value]["protein_basis"] == base
    assert bloco["engine_version"] == nutrition.ENGINE_VERSION
    for enum_cls, rotulos, chave_codigos, chave_rotulos in ROTULOS:
        assert bloco[chave_codigos] == [m.value for m in enum_cls]
        assert bloco[chave_rotulos] == lb.labels_by_code(rotulos)
    assert bloco["default_tdee_mode"] in bloco["tdee_modes"]
    assert set(bloco["form_ranges"]["stop_body_fat_percent"]) == {"bulking", "cutting"}
    assert [p["code"] for p in bloco["generic_portions"]] == [c for c in bloco["units"] if c.startswith(("colher", "xicara"))]
    assert [c["code"] for c in bloco["rdc429_fields"]] == [c.code for c in lb.RDC429_FIELDS]
    texto = json.dumps(bloco, ensure_ascii=False)
    assert json.loads(texto) == bloco
    assert "keytel" not in texto.lower()
    # Proveniência da kcal (manual × Intervals) é de `domain/calories_source.py` (L0), não deste bloco.
    assert not [chave for chave in bloco if "kcal_source" in chave or "calories_source" in chave]


# ---------------------------------------------------------------------------
# L2b: texto das limitações (a API devolve `{code, label}`; o FE só exibe)
# ---------------------------------------------------------------------------

_PREFIXADOS = {
    _st.LIMIT_PARAM_OUT_OF_RANGE,
    _plan.ERR_INVALID_CODE,
    _plan.ERR_PARAM_NOT_APPLICABLE,
    _bc.LIMIT_BODY_FAT_OUT_OF_RANGE,
    # L3a: catálogo (`<código>:<campo da RDC 429>`).
    _cat.ERR_MISSING_FIELD,
    _cat.ERR_INVALID_VALUE,
    _cat.ERR_ABOVE_BASIS,
    _cat.WARN_SUBTOTAL_ABOVE_TOTAL,
    # L4: diário (`<código>:<campo da RDC 429>`, regra do macro ausente e totais).
    _mm.LIMIT_MACRO_INFERRED_ZERO,
    _mm.LIMIT_NUTRIENT_UNKNOWN,
    _mm.LIMIT_TOTAL_INCOMPLETE,
    # L6: foto do rótulo (`<código>:<campo da RDC 429>`).
    _lp.WARN_LABEL_DERIVED_FROM_SERVING,
    _lp.WARN_LABEL_SERVING_INCONSISTENT,
    _lp.WARN_LABEL_NOT_SIGNIFICANT,
    # N1: gramas manuais (D6) e dias do ciclo de carbo (D5).
    _mt.MANUAL_INVALID_VALUE,
    _mt.MANUAL_BELOW_RANGE,
    _mt.MANUAL_ABOVE_RANGE,
    _mt.MANUAL_BLOCKED_BELOW,
    _mt.MANUAL_BLOCKED_ABOVE,
    _mt.MANUAL_BELOW_BMR,
    _mt.MANUAL_DIFFERS_FROM_TARGET,
    _mt.LIMIT_MISSING_BASE,
    _cc.ERR_INVALID_WEEKDAY,
    _cc.ERR_DUPLICATE_WEEKDAY,
    _cc.ERR_INVALID_DAY_KIND,
    _ps.ERR_SUGGESTION_FIELD_FORBIDDEN,
    _ps.ERR_SUGGESTION_FIELD_MISSING,
    _ps.ERR_SUGGESTION_FIELD_INVALID,
    _diary.ERR_QUICK_ABOVE_WEIGHT,
    _diary.ERR_QUICK_VALUE_TOO_HIGH,
    # #385 L93c2: dias de refeed do plano (`<código>:<campo>`).
    _phases.ERR_REFEED_WEEKDAY_INVALID,
    _phases.ERR_REFEED_WEEKDAY_REPEATED,
    _phases.ERR_REFEED_WEEKDAYS_TOO_MANY,
    # L37: receita (`<código>:<índice ou campo>`).
    _recipe.ERR_INVALID_INGREDIENT_AMOUNT,
    _recipe.ERR_OVERRIDE_VALUE,
    _recipe.LIMIT_INCOMPLETE,
    _recipe.ERR_INGREDIENT_NOT_FOUND,
    "recipe_ingredient_amount_out_of_range",
    _recipe.ERR_INGREDIENT_IS_RECIPE,
    _recipe.ERR_INGREDIENT_PORTION_NOT_FOUND,
    _mm.LIMIT_ASSUMED_DENSITY,  # limitação de UM ingrediente da receita: `assumed_density:<índice>`
    _mm.LIMIT_MISSING_QUANTITY,
    _diary.ERR_UNIT_WITHOUT_CONVERSION,
    _diary.ERR_ITEM_AMOUNT_OUT_OF_RANGE,
    # #372: ajuste calórico percentual (`<código>:<campo>`).
    _plan.ERR_BALANCE_INCOMPLETE,
    _plan.ERR_BALANCE_REPLACES_FIELD,
    _plan.ERR_BALANCE_PROTEIN_FAT_EXCESS,
    _plan.ERR_BALANCE_BLOCKED_BELOW,
    _plan.ERR_BALANCE_BLOCKED_ABOVE,
    _plan.ERR_BALANCE_PROTEIN_FAT_EXCESS_REST_DAY,
    _plan.ERR_BALANCE_BLOCKED_BELOW_REST_DAY,
    _plan.ERR_BALANCE_BLOCKED_ABOVE_REST_DAY,
    _plan.WARN_BALANCE_BELOW_RANGE,
    _plan.WARN_BALANCE_ABOVE_RANGE,
    _plan.ERR_FAT_G_PER_KG_REPLACES_FIELD,
}


def _codigos_do_motor() -> set[str]:
    codigos: set[str] = set()
    for modulo in (_bmr, _bc, _cc, _dt, _ee, _macros, _mt, _plan, _st, _cat, _ext, _mm, _wb, _diary, _ai, _lp, _ps, _check):
        for nome, valor in vars(modulo).items():
            if nome.startswith(("LIMIT_", "CLAMP_", "ERR_", "WARN_")) and isinstance(valor, str):
                codigos.add(valor)
    return codigos


def test_todo_codigo_de_limitacao_da_meta_e_do_plano_tem_texto():
    sem_texto = sorted(c for c in _codigos_do_motor() if c not in lb.LIMITATION_LABELS and c not in _PREFIXADOS and c not in lb.CYCLE_FAT_LABELS)
    assert sem_texto == []
    assert set(lb.PREFIXED_LIMITATION_LABELS) == _PREFIXADOS


def test_todo_codigo_de_receita_tem_rotulo_pt_br():
    do_motor = {v for n, v in vars(_recipe).items() if n.startswith(("ERR_", "LIMIT_")) and isinstance(v, str)}
    das_rotas = {"food_is_recipe"}  # os demais códigos da rota moram no motor (`recipe.ERR_INGREDIENT_*`, `ERR_VERSION_CONFLICT`)
    assert do_motor and {_recipe.ERR_VERSION_CONFLICT, _recipe.ERR_INGREDIENT_NOT_FOUND} <= do_motor
    # Erro de chave de substituição não ecoa a chave recebida: rótulo sem campo.
    assert "{" not in lb.limitation_label(_recipe.ERR_OVERRIDE_FIELD)
    assert lb.limitation_label(f"{_recipe.ERR_OVERRIDE_FIELD}:<script>") == f"{_recipe.ERR_OVERRIDE_FIELD}:<script>"
    for codigo in do_motor | das_rotas:
        rotulo = lb.LIMITATION_LABELS.get(codigo) or lb.PREFIXED_LIMITATION_LABELS.get(codigo)
        assert rotulo, codigo
        assert rotulo != codigo and "_" not in rotulo, codigo


def test_erros_de_quantidade_do_ingrediente_tem_rotulo_com_indice():
    codigos = set(_diary._AMOUNT_ERRORS.values()) | {_diary.ERR_ITEM_AMOUNT_OUT_OF_RANGE}
    assert len(codigos) == 3
    for codigo in codigos:
        texto = lb.limitation_label(f"{codigo}:2")
        assert texto != f"{codigo}:2" and "_" not in texto, codigo
        assert texto.startswith("Ingrediente 3: "), codigo  # código 0-based, texto 1-based
        assert lb.limitation_label(f"{codigo}:0").startswith("Ingrediente 1: "), codigo
        assert lb.limitation_label(codigo) == lb.LIMITATION_LABELS[codigo]  # diário inalterado


def test_codigo_com_campo_recebe_o_rotulo_do_campo():
    assert lb.limitation_label("param_out_of_range:protein_g_per_kg") == "Proteína (g/kg): fora da faixa da fonte."
    assert lb.limitation_label("invalid_code:bmr_formula") == "Fórmula da TMB: código inválido."
    assert "Circunferências" in lb.limitation_label("body_fat_out_of_range:navy")
    assert lb.limitation_label("codigo_que_nao_existe") == "codigo_que_nao_existe"
    assert lb.limitation_label("param_out_of_range:campo_novo") == "campo_novo: fora da faixa da fonte."


def test_diario_rotula_os_codigos_com_campo_e_numeros_do_dono():
    assert lb.limitation_label("macro_inferred_zero:protein_g").startswith("Proteínas (g): ausente na tabela")
    assert lb.limitation_label("nutrient_unknown:energy_kcal").startswith("Valor energético (kcal)")
    assert lb.limitation_label("total_incomplete:sodium_mg").startswith("Sódio (mg): total incompleto")
    assert str(_diary.MEAL_MAX_ITEMS) in lb.limitation_label(_diary.ERR_TOO_MANY_ITEMS)
    assert f"{_diary.ITEM_AMOUNT_MAX:g}" in lb.limitation_label(_diary.ERR_ITEM_AMOUNT_OUT_OF_RANGE)
    assert f"{_wb.MAX_DAILY_CARRYOVER_SHARE:.0%}" in lb.limitation_label(_wb.CLAMP_DAILY_CARRYOVER)
    assert f"{_wb.MAX_WEEKLY_BANK_SHARE:.0%}" in lb.limitation_label(_wb.CLAMP_WEEKLY_BANK)


def test_numero_no_texto_vem_do_dono():
    assert str(_bmr.FFM_FRESHNESS_MAX_DAYS) in lb.limitation_label(_bmr.LIMIT_FFM_STALE)
    assert f"{_st.CUT_MAX_DEFICIT_SHARE:.0%}" in lb.limitation_label(_st.CLAMP_MAX_DEFICIT_SHARE)
    assert f"{_mm.ATWATER_TOLERANCE_SHARE:.0%}" in lb.limitation_label(_cat.WARN_ATWATER)
    assert f"{_cat.PORTION_AMOUNT_MAX:g}" in lb.limitation_label(_cat.ERR_INVALID_PORTION_AMOUNT)


def test_catalogo_rotulos_de_base_e_campo_da_rdc429():
    assert set(lb.FOOD_BASIS_LABELS) == set(_cat.FOOD_BASES)
    assert len(set(lb.FOOD_BASIS_LABELS.values())) == len(lb.FOOD_BASIS_LABELS)
    assert lb.limitation_label("missing_field:energy_kcal") == "Valor energético (kcal): obrigatório."
    assert lb.limitation_label("subtotal_above_total:total_sugars_g").startswith("Açúcares totais (g)")
    assert set(lb.RDC429_FIELD_LABELS) == {campo.code for campo in lb.RDC429_FIELDS}


def test_limitation_items_preserva_ordem_sem_repetir():
    itens = lb.limitation_items(["missing_sex", "missing_weight", "missing_sex"])
    assert [i["code"] for i in itens] == ["missing_sex", "missing_weight"]
    assert all(i["label"] for i in itens)
    assert lb.limitation_items(None) == []


def test_campos_do_plano_tem_rotulo():
    campos = set(_plan.PlanSettings.__dataclass_fields__) - {"advanced", "carb_cycling_enabled"}
    assert campos <= set(lb.PLAN_FIELD_LABELS)
    assert _dt.LIMIT_TRAINING_UNKNOWN_FUTURE_DAY in lb.LIMITATION_LABELS
    assert _ee.LIMIT_MISSING_ACTIVITY_LEVEL in lb.LIMITATION_LABELS
    assert _macros.LIMIT_MISSING_PROTEIN_BASIS in lb.LIMITATION_LABELS
    assert _cc.LIMIT_CARB_FLOOR_PREVENTS_CYCLE in lb.LIMITATION_LABELS


def test_densidade_assumida_de_ingrediente_da_receita_diz_qual_ingrediente_e_cita_a_densidade_do_dono():
    texto = lb.limitation_label(f"{_mm.LIMIT_ASSUMED_DENSITY}:1")
    assert texto.startswith("Ingrediente 2: ") and f"{_mm.DEFAULT_DENSITY_G_PER_ML:g} g por ml" in texto
    assert lb.limitation_label(_mm.LIMIT_ASSUMED_DENSITY) == lb.LIMITATION_LABELS[_mm.LIMIT_ASSUMED_DENSITY]  # diário inalterado


def test_rotulo_do_teto_do_ingrediente_da_receita_cita_o_teto_do_motor():
    from app.domain.nutrition import recipe

    texto = lb.limitation_label(f"{recipe.ERR_INGREDIENT_AMOUNT_OUT_OF_RANGE}:2")
    assert texto.startswith("Ingrediente 3: ") and f"{recipe.RECIPE_INGREDIENT_AMOUNT_MAX:g}" in texto


def test_rotulos_da_gordura_do_ciclo_citam_dia_e_fracao():
    from app.domain.nutrition import carb_cycling as cc
    from app.domain.nutrition import plan as plan_mod

    assert lb.limitation_label(cc.LIMIT_FAT_COMPENSATION_CARB_LIMITED) != cc.LIMIT_FAT_COMPENSATION_CARB_LIMITED
    assert lb.limitation_label(cc.LIMIT_FAT_COMPENSATION_CYCLE_SKIPPED) == (
        "gordura base fora da faixa da estratégia: ciclo não aplicado neste dia"
    )
    for codigo in (plan_mod.ERR_CYCLE_FAT_ABOVE_MAX, plan_mod.WARN_CYCLE_FAT_BELOW_RANGE, plan_mod.WARN_CYCLE_FAT_ABOVE_RANGE):
        texto = lb.limitation_label(f"{codigo}:low:46")
        assert "Ciclo de carboidrato" in texto and "dia baixo" in texto and "46%" in texto
    assert lb.limitation_label(f"{plan_mod.ERR_CYCLE_FAT_BELOW_MIN}:xx:4") == f"{plan_mod.ERR_CYCLE_FAT_BELOW_MIN}:xx:4"
