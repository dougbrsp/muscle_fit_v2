"""#587: fator de atividade informado como número no plano (ADR 0082). Dono: `energy_expenditure`."""

from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from app import nutrition_plans
from app.domain.nutrition import daily_target as dt
from app.domain.nutrition import energy_expenditure as ee
from app.domain.nutrition import labels
from app.domain.nutrition import plan as plan_mod
from app.domain.nutrition.anthropometrics import ActivityLevel, Sex, Subject
from app.nutrition_targets_service import settings_from_row
from app.request_models import NutritionPlanSettingsIn

TMB = 2014.0
SUJEITO = Subject(Sex.MALE, 35, 180.0, 90.0, body_fat_percent=15.0, activity_level=ActivityLevel.MODERATE)


def _settings(**kw):
    validacao = plan_mod.build_plan_settings(strategy="maintenance", **kw)
    assert validacao.ok, validacao.errors
    return validacao.settings


# --- faixa, passo e 422 ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("valor, esperado", [(1.11, 1.11), (1, 1.0), (2.5, 2.5), ("1.5", None), (0.99, None),
                                             (2.51, None), (1.111, None), (True, None), (float("nan"), None)])
def test_faixa_e_passo_no_dono(valor, esperado):
    assert ee.activity_factor_input(valor) == esperado


@pytest.mark.parametrize("valor", [0.99, 2.51, 1.115, True])
def test_request_422_com_mensagem_em_portugues(valor):
    with pytest.raises(ValidationError) as erro:
        NutritionPlanSettingsIn(strategy="maintenance", activity_factor=valor)
    assert ee.ACTIVITY_FACTOR_INPUT_ERROR_MESSAGE in str(erro.value)
    assert "entre 1,00 e 2,50" in ee.ACTIVITY_FACTOR_INPUT_ERROR_MESSAGE


def test_request_aceita_e_normaliza():
    assert NutritionPlanSettingsIn(strategy="maintenance", activity_factor=1.11).activity_factor == 1.11
    assert NutritionPlanSettingsIn(strategy="maintenance").activity_factor is None


def test_motor_recusa_fora_da_faixa_e_no_adaptativo():
    assert "param_out_of_range:activity_factor" in plan_mod.build_plan_settings(strategy="maintenance", activity_factor=3).errors
    adaptativo = plan_mod.build_plan_settings(strategy="maintenance", tdee_mode="adaptive_balance", activity_factor=1.11)
    assert "param_not_applicable:activity_factor" in adaptativo.errors


# --- regra no dono ----------------------------------------------------------------------------------------------------
def test_explicito_tmb_vezes_fator_mais_treino():
    r = ee.tdee(TMB, ActivityLevel.LIGHT, ee.TdeeMode.EXPLICIT_TRAINING, 460.0, informed_factor=1.11)
    assert r.kcal == pytest.approx(TMB * 1.11 + 460.0)
    assert r.base_kcal == pytest.approx(TMB * 1.11)
    assert r.activity_factor_source == ee.ACTIVITY_FACTOR_SOURCE_INFORMED
    assert r.to_dict()["activity_factor_source"] == "informed"


def test_classico_embutido_substitui_a_escala_e_ignora_treino():
    r = ee.tdee(TMB, ActivityLevel.MODERATE, ee.TdeeMode.INCLUDED_IN_FACTOR, 460.0, informed_factor=1.6)
    assert r.kcal == pytest.approx(TMB * 1.6)


def test_fator_informado_sem_nivel_nao_gera_limitacao():
    r = ee.tdee(TMB, None, ee.TdeeMode.EXPLICIT_TRAINING, 0.0, informed_factor=1.11)
    assert r.kcal == pytest.approx(TMB * 1.11) and r.limitations == ()


def test_sem_campo_origem_escala_e_to_dict_identico():
    r = ee.tdee(TMB, ActivityLevel.LIGHT, ee.TdeeMode.EXPLICIT_TRAINING, 100.0)
    assert r.activity_factor_source == ee.ACTIVITY_FACTOR_SOURCE_LEVEL
    assert "activity_factor_source" not in r.to_dict()
    assert ee.tdee_result_from_stored(r.to_dict()).factor_informed is False
    informado = ee.tdee(TMB, None, ee.TdeeMode.EXPLICIT_TRAINING, 0.0, informed_factor=1.11)
    assert ee.tdee_result_from_stored(informado.to_dict()).activity_factor_source == "informed"


def test_adaptativo_ignora_fator():
    assert ee.activity_factor_for(None, ee.TdeeMode.ADAPTIVE_BALANCE, 1.11) is None
    assert ee.informed_factor_for_day(ee.TdeeMode.ADAPTIVE_BALANCE, 1.11, ee.TdeeMode.ADAPTIVE_BALANCE) is None


def test_automatico_substitui_rotina_so_sincronizado():
    auto = ee.TdeeMode.AUTO_INTERVALS
    assert ee.informed_factor_for_day(auto, 1.11, ee.TdeeMode.EXPLICIT_TRAINING) == 1.11
    assert ee.informed_factor_for_day(auto, 1.11, ee.TdeeMode.INCLUDED_IN_FACTOR) is None
    assert ee.rest_tdee(TMB, ActivityLevel.ACTIVE, auto, ActivityLevel.LIGHT, informed_factor=1.11).kcal == pytest.approx(TMB * 1.11)


# --- meta do dia (compute_daily_target) -------------------------------------------------------------------------------
def _dia(settings, sync=None, kcal=460.0):
    ctx = dt.DayContext(day=date(2026, 12, 18), is_training_day=True, training_kcal_reported=kcal, intervals_in_sync=sync)
    return dt.compute_daily_target(SUJEITO, settings.plan_params(), ctx)


def test_meta_do_dia_explicita_com_fator_informado():
    meta = _dia(_settings(tdee_mode="explicit_training", activity_level="light", activity_factor=1.11))
    assert meta.tdee.activity_factor == 1.11 and meta.tdee.factor_informed
    assert meta.tdee.kcal == pytest.approx(meta.bmr.kcal * 1.11 + meta.tdee.training_kcal)
    partes = {p.code: p.kcal for p in ee.tdee_breakdown(meta.tdee, 0.0, meta.tdee_basis).parts}
    assert partes[ee.BREAKDOWN_BASE] == pytest.approx(round(meta.bmr.kcal * 1.11), abs=1)


def test_meta_do_dia_automatico_fallback_usa_escala():
    s = _settings(tdee_mode="auto_intervals", activity_level="light", activity_factor=1.11)
    assert _dia(s, sync=True).tdee.activity_factor == 1.11
    assert _dia(s, sync=False).tdee.factor_informed is False


@pytest.mark.parametrize("modo", ["explicit_training", "included_in_factor", "auto_intervals"])
def test_replay_sem_campo_identico(modo):
    s = _settings(tdee_mode=modo, activity_level="light")
    assert "activity_factor" not in s.to_dict() and "activity_factor" not in s.plan_params().to_dict()
    antes = _dia(s, sync=True).to_dict()
    assert _dia(_settings(tdee_mode=modo, activity_level="light", activity_factor=None), sync=True).to_dict() == antes
    assert "activity_factor_source" not in str(antes)


# --- persistência e rótulo --------------------------------------------------------------------------------------------
def test_linha_sem_coluna_e_com_decimal():
    from decimal import Decimal
    base = {"strategy": "maintenance", "training_kcal_mode": "explicit_training", "activity_level": "light"}
    assert settings_from_row(base).activity_factor is None
    assert settings_from_row({**base, "activity_factor": Decimal("1.11")}).activity_factor == 1.11


def test_sql_sem_a_143_e_o_de_antes():
    assert "activity_factor" not in nutrition_plans._BY_ID_NO_FACTOR_SQL
    assert "activity_factor" in nutrition_plans._BY_ID_SQL
    # #591: a 145 vem depois da 143; sem a 143 também falta a 145.
    assert nutrition_plans._INSERT_NO_FACTOR_SQL.count("%s") + 1 == nutrition_plans._INSERT_NO_STEP_SQL.count("%s")
    assert nutrition_plans._INSERT_NO_STEP_SQL.count("%s") + 1 == nutrition_plans._INSERT_NO_BALANCE_SQL.count("%s")  # #598: a 146 vem depois da 145
    assert nutrition_plans._INSERT_NO_BALANCE_SQL.count("%s") + 3 == nutrition_plans._INSERT_SQL.count("%s")
    assert len(nutrition_plans._settings_write_values(_settings(), None)) == len(nutrition_plans._SETTINGS_WRITE_COLUMNS)


def test_rotulo():
    assert labels.activity_factor_label(1.11, "informed") == "fator 1,11 (informado)"
    assert labels.activity_factor_label(None, None) is None


def test_migracao_143_idempotente_e_reversivel():
    path = Path(__file__).resolve().parents[2] / "db" / "migrations" / "143_nutrition_plans_activity_factor.py"
    spec = importlib.util.spec_from_file_location("m143", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)

    class DB:
        def __init__(self, existe):
            self.existe, self.executed = existe, []

        def query(self, sql, params=None):
            if "information_schema.TABLES" in sql:
                return [{"TABLE_NAME": "nutrition_plans"}]
            linha = {"TABLE_NAME": "nutrition_plans", "COLUMN_NAME": "activity_factor", "COLUMN_TYPE": "decimal(4,2)", "IS_NULLABLE": "YES"}
            return [linha] if self.existe else []

        def execute(self, sql, params=None):
            self.executed.append(sql)

    db = DB(False)
    m.up(db)
    assert db.executed == ["ALTER TABLE nutrition_plans ADD COLUMN activity_factor DECIMAL(4,2) NULL"]
    db = DB(True)
    m.up(db)
    assert db.executed == []
    m.down(db)
    assert db.executed == ["ALTER TABLE nutrition_plans DROP COLUMN activity_factor"]


def test_edicao_herda_o_fator_mas_nao_ao_trocar_para_o_adaptativo():
    gravado = _settings(tdee_mode="explicit_training", activity_level="light", activity_factor=1.11)
    herdado = nutrition_plans._validate_payload(
        NutritionPlanSettingsIn(strategy="maintenance", tdee_mode="explicit_training", activity_level="light"), gravado
    )
    assert herdado.activity_factor == 1.11
    adaptativo = nutrition_plans._validate_payload(
        NutritionPlanSettingsIn(strategy="maintenance", tdee_mode="adaptive_balance"), gravado
    )
    assert adaptativo.activity_factor is None


# --- rodada 1 da revisão ---------------------------------------------------------------------------------------------
def test_inteiro_enorme_e_invalido_nao_estoura():
    assert ee.activity_factor_input(10**400) is None
    assert ee.activity_factor_input(float("inf")) is None


@pytest.mark.parametrize("modo, vale", [("adaptive_balance", False), (" ADAPTIVE_BALANCE ", False),
                                        (ee.TdeeMode.ADAPTIVE_BALANCE, False), ("explicit_training", True),
                                        ("included_in_factor", True), (None, True)])
def test_predicado_do_dono(modo, vale):
    assert ee.activity_factor_applies(modo) is vale


def test_tdee_informado_marca_origem():
    r = ee.tdee(TMB, None, ee.TdeeMode.EXPLICIT_TRAINING, informed_factor=1.4)
    assert r.factor_informed is True and r.activity_factor == 1.4


def test_sugestao_repassa_fator_na_referencia():
    from app.domain.nutrition import plan_suggestion as ps
    assert ps.reference_settings({"activity_factor": 1.45}).activity_factor == 1.45
    assert ps.normalize_current({"activity_factor": 9})["activity_factor"] is None


def test_espelho_exporta_decimals_e_mensagem():
    from app.domain import nutrition
    f = nutrition.export_for_frontend()["activity_factor_input"]
    assert f["decimals"] == ee.ACTIVITY_FACTOR_INPUT_DECIMALS and f["error_message"] == ee.ACTIVITY_FACTOR_INPUT_ERROR_MESSAGE


def test_sugestao_no_adaptativo_com_fator_informado_nao_e_recusada():
    from app.domain.nutrition import plan_suggestion as ps
    atual = ps.normalize_current({"tdee_mode": "adaptive_balance", "activity_factor": 1.45})
    assert atual["activity_factor"] is None
    assert ps.normalize_current({"tdee_mode": "explicit_training", "activity_factor": 1.45})["activity_factor"] == 1.45
    sugestao = {
        "strategy": "cutting", "advanced": False, "protein_g_per_kg": 2.0, "fat_kcal_share": 0.25,
        "weekly_rate_share": 0.5, "surplus_share": None, "carb_min_g_per_kg": None,
        "macro_priority": "balanced", "meals_per_day": 4, "reason_codes": ["goal_weight_below_current"],
    }
    revisao = ps.review_suggestion(sugestao, current=atual)
    assert "param_not_applicable:activity_factor" not in revisao.errors
