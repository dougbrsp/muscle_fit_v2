"""#622 (opção A): gasto do dia previsto pelo histórico (#598) decomposto em base do modo + passos + previsão estimada.
Só apresentação: total, meta e hash não mudam. Donos: `energy_expenditure` (parcelas), `weekly_balance` (previsão),
`labels` (rótulos). Fixture sintética (números do exemplo público da issue)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from datetime import date
from types import SimpleNamespace

import pytest

from app import nutrition_days
from app import nutrition_targets_service as svc
from app.domain.nutrition import daily_target as dt
from app.domain.nutrition import energy_expenditure as ee
from app.domain.nutrition import labels
from app.domain.nutrition import neat
from app.domain.nutrition import plan as plan_mod
from app.domain.nutrition import weekly_balance as wb
from app.domain.nutrition.anthropometrics import ActivityLevel, Sex, Subject
from tests.support.nutrition_fake import FakeNutritionDB
from tests.unit import test_nutricao_equilibrio_semanal_598 as e598

# inputs_json.tdee gravado de um dia NEAT previsto: TMB 2.000,8 + NEAT 354; total = previsão 3.161,9 (exemplo da issue).
GRAVADO_PREVISTO = {
    "kcal": 3161.9, "mode": "neat_steps", "activity_factor": None, "bmr_kcal": 2000.8, "training_kcal": None,
    "limitations": [],
    "neat": {"steps": 8850.0, "steps_source": "day", "kcal_per_step": 0.04, "kcal_per_step_source": "default",
             "neat_kcal": 354.0, "activity_parcels": []},
}


def _partes(quebra):
    return {p.code: p.kcal for p in quebra.parts}


def test_previsao_neat_tmb_passos_e_residuo_fecham_o_total():
    quebra = ee.tdee_breakdown_from_stored(GRAVADO_PREVISTO, None, ee.TdeeBasis.NEAT_STEPS, history_forecast=True)
    assert _partes(quebra) == {"base": 2001.0, "neat": 354.0, "history_forecast": 807.0}
    assert quebra.base == ee.BreakdownBase.BMR
    assert sum(p.kcal for p in quebra.parts) == quebra.total_kcal == 3162.0


def test_sem_previsao_base_inalterada_e_sem_parcela_nova():
    antes = ee.tdee_breakdown_from_stored(GRAVADO_PREVISTO, None, ee.TdeeBasis.NEAT_STEPS)
    assert _partes(antes) == {"base": 2808.0, "neat": 354.0}  # comportamento de hoje: a base absorve o resto


def test_sessao_importada_usa_gasto_real_sem_previsao():
    real = {**GRAVADO_PREVISTO, "kcal": 2000.8 + 354.0 + 423.0, "training_kcal": 423.0}
    quebra = ee.tdee_breakdown_from_stored(real, None, ee.TdeeBasis.NEAT_STEPS)
    assert _partes(quebra) == {"base": 2001.0, "neat": 354.0, "training": 423.0}
    assert "history_forecast" not in _partes(quebra)


def test_residuo_negativo_entra_com_sinal_e_fecha():
    baixo = {**GRAVADO_PREVISTO, "kcal": 2300.0}
    quebra = ee.tdee_breakdown_from_stored(baixo, None, ee.TdeeBasis.NEAT_STEPS, history_forecast=True)
    assert _partes(quebra) == {"base": 2001.0, "neat": 354.0, "history_forecast": -55.0}
    assert sum(p.kcal for p in quebra.parts) == quebra.total_kcal


SUJEITO = Subject(Sex.MALE, 35, 180.0, 90.0, body_fat_percent=15.0, activity_level=ActivityLevel.MODERATE)
# Gerado com o código ANTES do #622 (develop 308d5690): tdee, meta do dia e hash das entradas não mudam.
LINHA_DE_BASE = {
    ("neat_steps", None): (2342.4, 2022.4, "186f02745305256a"),
    ("neat_steps", 3161.9): (3161.9, 2613.5401673640167, "57cd6ebe36838755"),
    ("explicit_training", None): (2831.36, 2283.0001673640168, "52312794184a5e22"),
    ("explicit_training", 3161.9): (3161.9, 2613.5401673640167, "6eda0f759bcef36e"),
    ("included_in_factor", None): (3134.7200000000003, 2586.360167364017, "6443b6c00eee7818"),
    ("included_in_factor", 3161.9): (3161.9, 2613.5401673640167, "cc1572082c0ef8ce"),
    ("adaptive_balance", None): (2426.9, 2022.4, "c9499f580bbad860"),
    ("adaptive_balance", 3161.9): (3161.9, 2613.5401673640167, "f4f956e9a07efa96"),
}


def _meta(modo, override):
    kw = {"kcal_per_step": 0.04} if modo == "neat_steps" else {}
    validacao = plan_mod.build_plan_settings(strategy="cutting", tdee_mode=modo, activity_level="moderate", **kw)
    assert validacao.ok, validacao.errors
    ctx = dt.DayContext(day=date(2026, 12, 28), tdee_override_kcal=override, steps=neat.StepsInput(8000.0, "day"))
    meta = dt.compute_daily_target(SUJEITO, validacao.settings.plan_params(), ctx)
    corpo = {"target": meta.to_dict(), "context": ctx.to_dict(), "plan": validacao.settings.fingerprint_dict()}
    return meta, hashlib.sha256(json.dumps(corpo, sort_keys=True, default=str).encode()).hexdigest()[:16]


@pytest.mark.parametrize("chave", sorted(LINHA_DE_BASE, key=str))
def test_meta_e_hash_identicos_a_linha_de_base(chave):
    meta, hash_ = _meta(*chave)
    assert (meta.tdee.kcal, meta.kcal_target.kcal, hash_) == LINHA_DE_BASE[chave]


@pytest.mark.parametrize("modo", ["neat_steps", "explicit_training", "included_in_factor", "adaptive_balance"])
def test_todos_os_modos_base_do_modo_mais_residuo_fecham(modo):
    meta, _ = _meta(modo, 3161.9)
    quebra = ee.tdee_breakdown(meta.tdee, meta.extra_activity.kcal, meta.tdee_basis, (), history_forecast=True)
    assert quebra.parts[0].code == "base" and quebra.parts[0].kcal == ee._round_step(meta.tdee.base_kcal)
    assert sum(p.kcal for p in quebra.parts) == quebra.total_kcal == 3162.0
    assert any(p.code == ee.BREAKDOWN_HISTORY_FORECAST for p in quebra.parts)


def test_forecast_expoe_n_e_tipo_do_dia():
    hoje = date(2026, 12, 21)
    historico = [(date(2026, 12, 14), True, 3000.0), (date(2026, 12, 7), True, 3200.0), (date(2026, 11, 30), False, 2500.0)]
    previsao = wb.forecast_expenditure(True, historico, hoje)
    assert (previsao.source, previsao.tdee_kcal, previsao.sample_size, previsao.day_kind) == ("history", 3100.0, 2, "training")


def test_rotulos_da_previsao():
    assert labels.history_forecast_label(0, wb.FORECAST_DAY_TRAINING, 4) == (
        "Previsão pelo histórico (média de 4 segundas com treino, estimada)"
    )
    assert labels.history_forecast_label(5, wb.FORECAST_DAY_REST, 1) == "Previsão pelo histórico (média de 1 sábado sem treino de força, estimada)"
    assert labels.history_forecast_label(6, wb.FORECAST_DAY_REST) == "Previsão pelo histórico (média dos domingos sem treino de força, estimada)"
    assert labels.history_forecast_label(0, None) == "Previsão pelo histórico (estimada)"
    quebra = ee.tdee_breakdown_from_stored(GRAVADO_PREVISTO, None, ee.TdeeBasis.NEAT_STEPS, history_forecast=True)
    parte = labels.tdee_breakdown_public(quebra, "X")["parts"][-1]
    assert parte == {"code": "history_forecast", "label": "X", "kcal": 807.0, "estimated": True}


def _detalhe(override, dia, hoje, marcador=None):
    meta = {"tdee_basis": "neat_steps", "extra_activity": None}
    gravado = svc.StoredEnergy(GRAVADO_PREVISTO, override, marcador)
    return nutrition_days.energy_detail(None, 1, dia, hoje, meta, SimpleNamespace(series=None), gravado)


def test_detalhe_do_dia_previsto_traz_marcador_gravado_e_parcela():
    marcador = {"source": "history", "sample_size": 4, "day_kind": "training"}
    detalhe = _detalhe(3161.9, date(2026, 12, 21), date(2026, 12, 21), marcador)  # segunda
    assert detalhe["forecast"]["source"] == "history" and detalhe["forecast"]["day_kind"] == "training"
    assert detalhe["forecast"]["sample_size"] == 4
    partes = {p["code"]: p for p in detalhe["breakdown"]["parts"]}
    assert partes["base"]["kcal"] == 2001.0 and partes["history_forecast"]["kcal"] == 807.0
    assert partes["history_forecast"]["label"] == "Previsão pelo histórico (média de 4 segundas com treino, estimada)"


def test_detalhe_dia_passado_congelado_com_override_tambem_decompoe():
    detalhe = _detalhe(3161.9, date(2026, 12, 14), date(2026, 12, 21))  # linha antiga: sem marcador
    assert detalhe["forecast"]["day_kind"] is None and detalhe["forecast"]["sample_size"] is None
    partes = {p["code"]: p for p in detalhe["breakdown"]["parts"]}
    assert partes["history_forecast"]["label"] == "Previsão pelo histórico (estimada)"
    assert partes["base"]["kcal"] == 2001.0


def test_detalhe_sem_previsao_fica_como_antes():
    detalhe = _detalhe(None, date(2026, 12, 21), date(2026, 12, 21))
    assert "forecast" not in detalhe
    assert {p["code"]: p["kcal"] for p in detalhe["breakdown"]["parts"]} == {"base": 2808.0, "neat": 354.0}


def test_marcador_so_na_previsao_pelo_historico():
    assert wb.Forecast(wb.FORECAST_PLANNED, planned_minutes=60.0).marker() is None
    assert wb.Forecast(wb.FORECAST_HISTORY, 3100.0, sample_size=2, day_kind="rest").marker() == {
        "source": "history", "sample_size": 2, "day_kind": "rest"
    }


def test_caminho_real_servico_gravacao_e_detalhe():
    """compute_day (semana equilibrada, treino futuro pelo histórico) → upsert no fake → energy_detail relê 1 SELECT."""
    hoje, dia = e598.SEMANA[0], e598.SEMANA[2]  # quarta: treino do Modelo, ainda sem sessão
    comp = svc.compute_day(e598._entradas_modelo(), e598._settings(weekly_balance=True), dia, hoje)
    assert comp.forecast is not None and comp.forecast.source == "history" and comp.context.tdee_override_kcal is not None
    impressao = svc.inputs_fingerprint(7, comp)
    assert impressao == svc.inputs_fingerprint(7, replace(comp, forecast=None))  # o marcador fica fora do hash
    db = FakeNutritionDB()
    cursor = db.conn().cursor()
    cursor.executemany(svc._UPSERT_SQL, [svc._upsert_params(1, 7, comp, impressao)])
    linha = next(iter(db.targets.values()))
    n = comp.forecast.sample_size
    assert n and linha["inputs_json"]["forecast"] == {"source": "history", "sample_size": n, "day_kind": "training"}
    assert "forecast" not in linha["inputs_json"]["day_context"]
    consultas: list[str] = []
    original = cursor.execute
    cursor.execute = lambda sql, params=None: (consultas.append(sql), original(sql, params))[1]
    meta = {"tdee_basis": comp.target.tdee_basis.value, "extra_activity": comp.target.extra_activity.to_dict()}
    detalhe = nutrition_days.energy_detail(cursor, linha["user_id"], dia, hoje, meta)
    assert consultas.count(svc._STORED_TDEE_SQL) == 1
    assert detalhe["forecast"]["sample_size"] == n and detalhe["forecast"]["day_kind"] == "training"
    partes = {p["code"]: p for p in detalhe["breakdown"]["parts"]}
    assert partes["history_forecast"]["label"] == f"Previsão pelo histórico (média de {n} quartas com treino, estimada)"
    assert sum(p["kcal"] for p in detalhe["breakdown"]["parts"]) == detalhe["breakdown"]["total_kcal"]


def test_sem_previsao_nao_grava_marcador():
    hoje = e598.SEMANA[0]
    comp = svc.compute_day(e598._entradas(), e598._settings(weekly_balance=True), e598.SEMANA[1], hoje)
    params = dict(zip(svc.UPSERT_COLUMNS, svc._upsert_params(1, 7, comp, svc.inputs_fingerprint(7, comp))))
    assert "forecast" not in params["inputs_json"]
