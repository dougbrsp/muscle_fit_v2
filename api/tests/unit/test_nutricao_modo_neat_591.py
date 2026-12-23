"""#591: modo NEAT no plano nutricional (ADR 0084). Dono: `energy_expenditure` + `neat`."""

from __future__ import annotations

import dataclasses
import hashlib
import importlib.util
import json
from datetime import date, datetime
from pathlib import Path

import pytest

from app.domain.nutrition import daily_target as dt
from app.domain.nutrition import energy_expenditure as ee
from app.domain.nutrition import neat
from app.domain.nutrition import plan as plan_mod
from app.domain.nutrition.anthropometrics import ActivityLevel, Sex, Subject

SUJEITO = Subject(Sex.MALE, 35, 180.0, 90.0, body_fat_percent=15.0, activity_level=ActivityLevel.MODERATE)
DIA = date(2026, 12, 16)  # quarta
CAMINHADA = ee.ExtraActivity(kind="cardio", calories_kcal=250.0, label="Morning Walk", duration_seconds=3600,
                             start=datetime(2026, 12, 16, 7, 0), activity_id="9")
BIKE = ee.ExtraActivity(kind="cardio", calories_kcal=400.0, label="Ride", duration_seconds=3600,
                        start=datetime(2026, 12, 16, 18, 0), activity_id="10")
SESSAO = ee.SessionKcal(calories_kcal=380.0, duration_min=60.0, start=datetime(2026, 12, 16, 12, 0))
CICLO = {"0": "high", "1": "low", "2": "high", "3": "low", "4": "high", "5": "low", "6": "low"}


def _ctx(**kw):
    return dt.DayContext(day=DIA, **kw)


CONTEXTOS = {
    "descanso": lambda: _ctx(),
    "treino": lambda: _ctx(is_training_day=True, training_sessions=(SESSAO,), training_kcal_reported=380.0,
                           training_duration_min=60.0),
    "extras": lambda: _ctx(extra_activities=(CAMINHADA, BIKE), intervals_in_sync=True),
}
MODOS_ATUAIS = ("explicit_training", "included_in_factor", "auto_intervals", "adaptive_balance")


def _settings(mode: str = "explicit_training", strategy: str = "cutting", **kw):
    validacao = plan_mod.build_plan_settings(strategy=strategy, tdee_mode=mode, activity_level="moderate", **kw)
    assert validacao.ok, validacao.errors
    return validacao.settings


def _variantes(mode: str):
    yield "base", _settings(mode)
    yield "ciclo", _settings(mode, cycle_days=CICLO)
    if mode != "adaptive_balance":
        yield "fator", _settings(mode, activity_factor=1.11)


def replay_hashes() -> dict[str, str]:
    saida: dict[str, str] = {}
    for modo in MODOS_ATUAIS:
        for nome, settings in _variantes(modo):
            for chave, fabrica in CONTEXTOS.items():
                contexto = fabrica()
                meta = dt.compute_daily_target(SUJEITO, settings.plan_params(), contexto)
                corpo = {"target": meta.to_dict(), "context": contexto.to_dict(), "plan": settings.fingerprint_dict()}
                texto = json.dumps(corpo, sort_keys=True, default=str)
                saida[f"{modo}/{nome}/{chave}"] = hashlib.sha256(texto.encode()).hexdigest()[:16]
    return saida


# Gerado com o código ANTES do modo NEAT (develop 8842a955): os modos atuais têm de sair bit a bit iguais.
GOLDEN: dict[str, str] = {
    "adaptive_balance/base/descanso": "985f1515511f98b3",
    "adaptive_balance/base/extras": "c71037342d1da8f7",
    "adaptive_balance/base/treino": "7acb9ecd235bb010",
    "adaptive_balance/ciclo/descanso": "6dcb85129f27c876",
    "adaptive_balance/ciclo/extras": "8dc839a75493bd8b",
    "adaptive_balance/ciclo/treino": "f74cf3c4ecd505ad",
    "auto_intervals/base/descanso": "7804a31a9c0c4920",
    "auto_intervals/base/extras": "268e701f9c0ddaa0",
    "auto_intervals/base/treino": "bff709732f4c991f",
    "auto_intervals/ciclo/descanso": "c77c27c4e412fb1c",
    "auto_intervals/ciclo/extras": "c52e74c86d9198c2",
    "auto_intervals/ciclo/treino": "a525010a744eb1b7",
    "auto_intervals/fator/descanso": "5f6c4243ca843633",
    "auto_intervals/fator/extras": "ad71fabac2b0ecdc",
    "auto_intervals/fator/treino": "a5995cc26f1f16c6",
    "explicit_training/base/descanso": "599349a9b3326962",
    "explicit_training/base/extras": "378f15b3712f955d",
    "explicit_training/base/treino": "d1e209eb39b73aa9",
    "explicit_training/ciclo/descanso": "660bda055149351c",
    "explicit_training/ciclo/extras": "53d37e33ec6ba019",
    "explicit_training/ciclo/treino": "e3138ee285f6f73e",
    "explicit_training/fator/descanso": "d49b8eb3e8bd0e2e",
    "explicit_training/fator/extras": "2709b8da7ed6fcb0",
    "explicit_training/fator/treino": "3b63d74c64aa3c86",
    "included_in_factor/base/descanso": "149b796c257efdff",
    "included_in_factor/base/extras": "700f6635683ff1b4",
    "included_in_factor/base/treino": "8192db7d678729db",
    "included_in_factor/ciclo/descanso": "049568c17eaea215",
    "included_in_factor/ciclo/extras": "e9b6d527655d6056",
    "included_in_factor/ciclo/treino": "c0e8ad57c8875105",
    "included_in_factor/fator/descanso": "1a53ed30e6eb5d6a",
    "included_in_factor/fator/extras": "741ab7e3585643f4",
    "included_in_factor/fator/treino": "07abc92bb9468b35",
}


def test_replay_modos_atuais_identico():
    assert replay_hashes() == GOLDEN


# --- coeficiente ----------------------------------------------------------------------------------------------------
def test_coeficiente_padrao_formula():
    assert neat.default_kcal_per_step(80, 178) == round(0.5 * 80 * (0.415 * 1.78) / 1000, 4) == 0.0295
    assert neat.default_kcal_per_step(None, 178) is None


@pytest.mark.parametrize("valor, esperado", [(0.0295, 0.0295), (0.005, 0.005), (0.1, 0.1), (0.00499, None),
                                             (0.1001, None), (0.02955, None), (True, None), ("0.03", None)])
def test_faixa_do_coeficiente(valor, esperado):
    assert neat.kcal_per_step_input(valor) == esperado


def test_coeficiente_so_no_modo_neat():
    assert "param_not_applicable:kcal_per_step" in plan_mod.build_plan_settings(
        strategy="maintenance", kcal_per_step=0.03).errors
    assert "param_not_applicable:activity_factor" in plan_mod.build_plan_settings(
        strategy="maintenance", tdee_mode="neat_steps", activity_factor=1.2).errors
    assert not ee.activity_factor_applies("neat_steps")
    assert _settings("neat_steps", kcal_per_step=0.03).plan_params().kcal_per_step == 0.03


# --- passos -----------------------------------------------------------------------------------------------------------
def test_resolve_passos_dia_avg7_e_sem_dados():  # a regra por data tem os testes da fase 2 (test_nutricao_neat_fase2_591.py)
    hoje = date(2026, 12, 16)
    assert neat.resolve_steps({date(2026, 12, 15): 9000}, date(2026, 12, 15), hoje) == neat.StepsInput(9000.0, "day")
    assert neat.resolve_steps({}, hoje, hoje) == neat.NO_STEPS


def test_caminhada_gera_passos_bike_nao():
    assert neat.generates_steps("Walk", "Morning Walk") and neat.generates_steps(None, "Corrida")
    assert not neat.generates_steps("Ride", "Pedal") and not neat.generates_steps("Swim")


# --- meta do dia ------------------------------------------------------------------------------------------------------
def _neat(steps=neat.StepsInput(10000.0, "day"), **kw):
    contexto = _ctx(is_training_day=True, training_sessions=(SESSAO,), training_kcal_reported=380.0,
                    training_duration_min=60.0, extra_activities=(CAMINHADA, BIKE), steps=steps)
    return dt.compute_daily_target(SUJEITO, _settings("neat_steps", **kw).plan_params(), contexto)


def test_meta_tmb_mais_neat_mais_forca_mais_cardio_sem_passos():
    meta = _neat()
    coef = neat.default_kcal_per_step(90.0, 180.0)
    caminhada = next(l for l in meta.extra_activity.lines if l.item.label == "Morning Walk")
    assert caminhada.excluded_reason is None and caminhada.step_session is not None  # #603: entra pelo extra, não é excluída
    assert caminhada.net_kcal == caminhada.step_session.extra_kcal
    esperado = meta.bmr.kcal + 10000 * coef + meta.training_kcal.kcal + meta.extra_activity.kcal
    assert meta.tdee.kcal == pytest.approx(esperado)
    assert meta.tdee.activity_factor is None and meta.tdee.neat.neat_kcal == pytest.approx(10000 * coef)
    assert meta.tdee.to_dict()["neat"]["steps_source"] == "day"
    quebra = ee.tdee_breakdown(meta.tdee, meta.extra_activity.kcal, meta.tdee_basis, meta.extra_activity.to_dict()["items"])
    assert quebra.base == ee.BreakdownBase.BMR and sum(p.kcal for p in quebra.parts) == quebra.total_kcal
    assert {p.code for p in quebra.parts} >= {"base", "neat", "training"}
    reconstruido = ee.tdee_result_from_stored(meta.tdee.to_dict())
    assert reconstruido.neat == meta.tdee.neat


def test_coeficiente_informado_vale():
    assert _neat(kcal_per_step=0.04).tdee.neat.kcal_per_step_source == "informed"
    assert _neat(kcal_per_step=0.04).tdee.neat.neat_kcal == pytest.approx(400.0)


def test_avg7_sinaliza():
    meta = _neat(steps=neat.StepsInput(8000.0, "avg7", date(2026, 12, 15)))
    assert ee.LIMIT_NEAT_STEPS_AVG7 in meta.limitations and meta.tdee.neat.steps_last_date == "2026-12-15"


def test_sem_passos_bloqueia():
    meta = _neat(steps=None)
    assert meta.tdee.kcal is None and ee.LIMIT_NEAT_STEPS_MISSING in meta.limitations
    assert plan_mod.neat_publish_errors(meta) == (ee.LIMIT_NEAT_STEPS_MISSING,)
    assert plan_mod.neat_publish_errors(_neat()) == ()


def test_sem_passos_traz_coeficiente_efetivo():
    from app.domain.nutrition import labels
    meta = _neat(steps=None)
    n = meta.tdee.to_dict()["neat"]
    assert n["steps"] is None and n["neat_kcal"] is None
    assert n["kcal_per_step"] == neat.default_kcal_per_step(90.0, 180.0)
    assert n["kcal_per_step_source"] == "default" and n["kcal_per_step_nature"] == "net"
    assert "kcal/passo" in labels.neat_label(meta.tdee.neat)
    assert _neat(steps=None, kcal_per_step=0.04).tdee.neat.kcal_per_step_source == "informed"


def test_sugestao_normaliza_coeficiente_so_no_neat():
    from app.domain.nutrition import plan_suggestion as ps
    assert ps.normalize_current({"tdee_mode": "neat_steps", "kcal_per_step": 0.03})["kcal_per_step"] == 0.03
    assert ps.normalize_current({"tdee_mode": "neat_steps", "kcal_per_step": 9})["kcal_per_step"] is None
    assert ps.normalize_current({"tdee_mode": "explicit_training", "kcal_per_step": 0.03})["kcal_per_step"] is None
    from app.request_models import PlanSuggestionCurrentIn
    assert PlanSuggestionCurrentIn(kcal_per_step=0.03).kcal_per_step == 0.03


@pytest.mark.parametrize("estrategia", ["cutting", "bulking"])
def test_ajuste_deficit_e_superavit_sobre_o_gasto(estrategia):
    meta = _neat(strategy=estrategia)
    if estrategia == "cutting":
        assert meta.kcal_target.kcal < meta.tdee.kcal
    else:
        assert meta.kcal_target.kcal > meta.tdee.kcal


def test_ciclo_de_carboidratos():
    alto = _neat(cycle_days=CICLO)  # quarta = high
    sem = _neat()
    assert alto.day_kind.value == "high" and alto.macros.carb_g > sem.macros.carb_g


# --- migração ---------------------------------------------------------------------------------------------------------
def _migracao():
    caminho = Path(__file__).resolve().parents[2] / "db" / "migrations" / "145_nutrition_plans_kcal_per_step.py"
    spec = importlib.util.spec_from_file_location("m145", caminho)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_migracao_145_coluna_decimal_5_4_nula():
    assert _migracao().COLUMNS == (("nutrition_plans", "kcal_per_step", "decimal(5,4)", "YES", "DECIMAL(5,4) NULL"),)


def test_atividade_tardia_no_neat_ignora_caminhada_mas_o_explicito_conta():
    hoje = DIA.replace(day=20)  # dia congelado
    args = (DIA, hoje, 0.0, (CAMINHADA,), 1900.0)
    assert dt.late_activity_kcal(*args, credit_step_activities=True, kcal_per_step=0.05) is None  # extra 0: crédito cobre o líquido
    assert dt.late_activity_kcal(*args) is not None
    assert dt.late_activity_kcal(DIA, hoje, 0.0, (BIKE,), 1900.0, credit_step_activities=True) is not None


if __name__ == "__main__":
    print(json.dumps(replay_hashes(), indent=1, sort_keys=True))


# --- calibração líquido × bruto (#591, comentário de 19/12) ------------------------------------------------------------
def _parcela(meta, codigo):
    return next(p for p in meta.tdee.to_dict()["neat"]["activity_parcels"] if p["code"] == codigo)


def test_coeficiente_declarado_liquido():
    from app.domain.nutrition import labels

    assert neat.NEAT_COEFFICIENT_NATURE == neat.ENERGY_NATURE_NET == "net"
    meta = _neat()
    assert meta.tdee.to_dict()["neat"]["kcal_per_step_nature"] == "net"
    quebra = ee.tdee_breakdown(meta.tdee, meta.extra_activity.kcal, meta.tdee_basis, meta.extra_activity.to_dict()["items"])
    parte = next(p for p in labels.tdee_breakdown_public(quebra)["parts"] if p["code"] == "neat")
    assert parte["energy_nature"] == "net" and parte["resting_discount_kcal"] == 0.0
    assert "líquido" in labels.neat_label(meta.tdee.neat)


def test_parcela_liquida_sem_desconto():
    # #643: a informada só vence o modelo de força quando digitada à mão; aí segue ativa (ADR 0016), entra inteira
    contexto = _ctx(is_training_day=True, training_sessions=(dataclasses.replace(SESSAO, manual_kcal=True),),
                    training_kcal_reported=380.0, training_duration_min=60.0, extra_activities=(CAMINHADA, BIKE),
                    steps=neat.StepsInput(10000.0, "day"))
    meta = dt.compute_daily_target(SUJEITO, _settings("neat_steps").plan_params(), contexto)
    forca = _parcela(meta, ee.BREAKDOWN_STRENGTH)
    assert forca == {"code": "training", "energy_nature": "net", "gross_kcal": 380.0, "resting_discount_kcal": 0.0,
                     "kcal": 380.0, "rest_not_discounted": False}
    assert _parcela(meta, ee.BREAKDOWN_EXTRAS)["energy_nature"] == "net"


def test_parcela_bruta_met_desconta_repouso_da_duracao():
    contexto = _ctx(is_training_day=True, training_sessions=(ee.SessionKcal(duration_min=60.0),), training_duration_min=60.0,
                    steps=neat.StepsInput(10000.0, "day"))
    meta = dt.compute_daily_target(SUJEITO, _settings("neat_steps").plan_params(), contexto)
    forca = _parcela(meta, ee.BREAKDOWN_STRENGTH)
    bruto = ee.training_kcal_met(90.0, 60.0, ee.met_for_session(None))
    repouso = meta.bmr.kcal / 1440 * 60
    assert forca["energy_nature"] == "gross" and not forca["rest_not_discounted"]
    assert forca["gross_kcal"] == pytest.approx(bruto)
    assert forca["resting_discount_kcal"] == pytest.approx(repouso)
    assert forca["kcal"] == pytest.approx(bruto - repouso)
    coef = neat.default_kcal_per_step(90.0, 180.0)
    assert meta.tdee.kcal == pytest.approx(meta.bmr.kcal + 10000 * coef + bruto - repouso)
    quebra = ee.tdee_breakdown(meta.tdee, meta.extra_activity.kcal, meta.tdee_basis, ())
    parte = next(p for p in quebra.parts if p.code == "training")
    assert parte.energy_nature == "gross" and parte.resting_discount_kcal == pytest.approx(repouso)
    assert ee.tdee_result_from_stored(meta.tdee.to_dict()).neat == meta.tdee.neat


def test_parcela_bruta_sem_duracao_nao_desconta_e_sinaliza():
    from app.domain.nutrition import labels

    treino = ee.resolve_training_kcal(reported_kcal=300.0, bmr_kcal=1800.0, calorie_mode="gross")
    (parcela,) = ee.neat_activity_parcels(treino, None)
    assert parcela == {"code": "training", "energy_nature": "gross", "gross_kcal": 300.0, "resting_discount_kcal": 0.0,
                       "kcal": 300.0, "rest_not_discounted": True}
    assert ee.LIMIT_REST_NOT_DISCOUNTED in treino.limitations
    partes = dataclasses.replace(_neat().tdee.neat, activity_parcels=(parcela,))
    assert "repouso não descontado" in labels.neat_label(partes)


def test_fora_do_neat_sem_natureza_na_quebra():
    meta = dt.compute_daily_target(SUJEITO, _settings("explicit_training").plan_params(), CONTEXTOS["treino"]())
    quebra = ee.tdee_breakdown(meta.tdee, meta.extra_activity.kcal, meta.tdee_basis, ())
    assert all(p.energy_nature is None and p.resting_discount_kcal is None for p in quebra.parts)
    assert "neat" not in meta.tdee.to_dict()


def test_extras_por_atividade_trazem_natureza_e_desconto_no_neat():
    from app.domain.nutrition import labels

    t = datetime(2026, 12, 16, 7, 0)
    extras = (
        ee.ExtraActivity(kind="cardio", calories_kcal=250.0, label="Yoga Flow", duration_seconds=3600, start=t, activity_id="21"),
        ee.ExtraActivity(kind="cardio", calories_kcal=400.0, label="Ride", duration_seconds=3600, start=t, activity_id="22"),
    )
    ctx = _ctx(extra_activities=extras, intervals_in_sync=True, steps=neat.StepsInput(8000.0, "day"))
    meta = dt.compute_daily_target(SUJEITO, _settings("neat_steps").plan_params(), ctx)
    itens = meta.extra_activity.to_dict()["items"]
    quebra = ee.tdee_breakdown(meta.tdee, meta.extra_activity.kcal, meta.tdee_basis, itens)
    ativ = [p for p in quebra.parts if p.code.startswith(ee.BREAKDOWN_ACTIVITY_PREFIX)]
    assert [p.code for p in ativ] == ["activity_0", "activity_1"]
    assert all(p.energy_nature in ("net", "gross") and p.resting_discount_kcal is not None for p in ativ)
    for p, item in zip(ativ, itens):
        assert p.resting_discount_kcal == pytest.approx(item["resting_discount_kcal"])
        assert (p.energy_nature == "gross") == (item["resting_discount_kcal"] > 0)
    publico = labels.tdee_breakdown_public(quebra)["parts"]
    assert all(p["energy_nature"] and p["energy_nature_label"] for p in publico if p["code"].startswith("activity_"))
