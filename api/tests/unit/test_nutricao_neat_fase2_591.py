"""#591 fase 2: passos reais no modo NEAT (ADR 0084). Dono dos passos: `domain/steps`; política do dia: `neat`."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app import nutrition_checkins as chk
from app import nutrition_targets_service as svc
from app.domain.nutrition import daily_target as dt
from app.domain.nutrition import energy_expenditure as ee
from app.domain.nutrition import neat
from app.domain.nutrition import plan as plan_mod
from app.domain.nutrition.anthropometrics import ActivityLevel, Sex, Subject

HOJE = date(2026, 12, 16)
SUJEITO = Subject(Sex.MALE, 35, 180.0, 90.0, body_fat_percent=15.0, activity_level=ActivityLevel.MODERATE)


def _semana(valor=8000):
    return {HOJE - timedelta(days=i): valor for i in range(1, 8)}


def test_hoje_abaixo_da_media_usa_a_media():
    passos = {**_semana(), HOJE: 1500}
    r = neat.resolve_steps(passos, HOJE, HOJE)
    assert (r.steps, r.source) == (8000.0, "avg7") and r.last_date == HOJE


def test_hoje_acima_da_media_usa_o_registrado():
    r = neat.resolve_steps({**_semana(), HOJE: 12000}, HOJE, HOJE)
    assert (r.steps, r.source) == (12000.0, "day")


def test_hoje_sem_registro_usa_a_media_e_so_hoje_sem_media_e_dia():
    assert neat.resolve_steps(_semana(), HOJE, HOJE).source == "avg7"
    assert neat.resolve_steps({HOJE: 3000}, HOJE, HOJE) == neat.StepsInput(3000.0, "day", HOJE)


def test_passado_com_e_sem_registro():
    dia = HOJE - timedelta(days=3)
    passos = {**_semana(), dia: 5000}
    assert neat.resolve_steps(passos, dia, HOJE).steps == 5000.0
    sem = {d: v for d, v in passos.items() if d != dia}
    r = neat.resolve_steps(sem, dia, HOJE)
    assert (r.steps, r.source) == (8000.0, "avg7") and r.last_date == dia - timedelta(days=1)


def test_futuro_usa_a_media_dos_7_dias_ate_hoje():
    passos = {HOJE: 10000, **{HOJE - timedelta(days=i): 7000 for i in range(1, 7)}, HOJE - timedelta(days=7): 100000}
    r = neat.resolve_steps(passos, HOJE + timedelta(days=2), HOJE)
    assert (r.steps, r.source, r.last_date) == (7429.0, "avg7", HOJE)  # media de 7 dias com hoje, meio para cima


def test_sem_registros_continua_bloqueado():
    for dia in (HOJE - timedelta(days=2), HOJE, HOJE + timedelta(days=1)):
        assert neat.resolve_steps({}, dia, HOJE) == neat.NO_STEPS
    assert neat.resolve_steps({HOJE: 0}, HOJE, HOJE) == neat.NO_STEPS  # 0 nao e registro


def _meta(steps):
    ctx = dt.DayContext(day=HOJE, steps=steps)
    params = plan_mod.build_plan_settings(strategy="cutting", tdee_mode="neat_steps", activity_level="moderate").settings
    return dt.compute_daily_target(SUJEITO, params.plan_params(), ctx)


def test_publicacao_liberada_com_registro_e_bloqueada_sem():
    com = _meta(svc.steps_input_for_day({HOJE: 9000}, HOJE, HOJE))
    assert plan_mod.neat_publish_errors(com) == ()
    coef = neat.default_kcal_per_step(90.0, 180.0)
    assert com.tdee.kcal == pytest.approx(com.bmr.kcal + 9000 * coef)
    assert plan_mod.neat_publish_errors(_meta(svc.steps_input_for_day({}, HOJE, HOJE))) == (ee.LIMIT_NEAT_STEPS_MISSING,)


def test_provedor_le_daily_steps_com_maior_valor_do_dia(monkeypatch):
    linhas = [
        {"local_date": HOJE, "source": "a", "steps": 4000},
        {"local_date": HOJE, "source": "b", "steps": 6000},
        {"local_date": HOJE - timedelta(days=1), "source": "a", "steps": 7000},
    ]
    monkeypatch.setattr(svc, "_has_tables", lambda cur, tabelas: True)
    monkeypatch.setattr(svc, "load_daily_steps", lambda cur, uid, ini, fim: linhas)
    assert svc.load_steps_by_day(object(), 1, HOJE, HOJE) == {HOJE: 6000, HOJE - timedelta(days=1): 7000}
    monkeypatch.setattr(svc, "_has_tables", lambda cur, tabelas: False)  # schema anterior a #590
    assert svc.load_steps_by_day(object(), 1, HOJE, HOJE) == {}


CAMINHADA = ee.ExtraActivity(kind="cardio", calories_kcal=250.0, label="Morning Walk", duration_seconds=3600,
                             start=datetime(2026, 12, 16, 7, 0), activity_id="9")
BIKE = ee.ExtraActivity(kind="cardio", calories_kcal=400.0, label="Ride", duration_seconds=3600,
                        start=datetime(2026, 12, 16, 18, 0), activity_id="10")


def test_contagem_de_importadas_no_neat_conta_as_que_geram_passos():  # #603: entram pelo extra
    assert svc.imported_counted_from_extras((CAMINHADA, BIKE)) == 2
    assert svc.imported_counted_from_extras((CAMINHADA, BIKE), credit_step_activities=True) == 2


def test_checkin_recebe_os_passos_reais(monkeypatch):
    chamadas = []
    monkeypatch.setattr(chk, "load_steps_by_day", lambda cur, aluno, ini, fim: chamadas.append((ini, fim)) or {HOJE: 12000, **_semana()})
    r = chk._checkin_steps(object(), 1, HOJE)
    assert (r.steps, r.source) == (12000.0, "day")
    assert chamadas == [(HOJE - timedelta(days=7), HOJE)]


@pytest.mark.parametrize("texto", ["Brunch", "Prune", "Trunk lift", "Runway"])
def test_generates_steps_sem_falso_positivo(texto):
    assert not neat.generates_steps(texto)
    assert not neat.generates_steps(None, texto)


@pytest.mark.parametrize("tipo,nome", [("Run", None), ("TrailRun", None), ("VirtualRun", ""), (None, "Virtual Run"),
                                       ("Walk", "x"), (None, "Caminhada leve"), ("Hike", None), (None, "Esteira")])
def test_generates_steps_casa_termo_inteiro(tipo, nome):
    assert neat.generates_steps(tipo, nome)


@pytest.mark.parametrize("texto", ["Caminhadas matinais", "Corridas", "Runs", "Hikes", "Walks", "Trilhas", "Corridinha",
                                   "Longrun", "TrailRun", "VirtualRun", "Corrida na esteira", "Caminhada rápida"])
def test_generates_steps_plurais_e_compostos(texto):
    assert neat.generates_steps(texto)


def test_empate_hoje_igual_a_media_usa_o_dia():
    r = neat.resolve_steps({**_semana(8000), HOJE: 8000}, HOJE, HOJE)
    assert (r.steps, r.source) == (8000.0, "day")


@pytest.mark.parametrize("date_from,esperado_ini", [
    (HOJE - timedelta(days=10), HOJE - timedelta(days=17)),
    (HOJE, HOJE - timedelta(weeks=4, days=7)),  # #606: hoje na janela de plano NEAT: os 28 dias da previsao pedem os passos deles
    (HOJE + timedelta(days=5), HOJE - timedelta(days=7)),
])
def test_faixa_de_datas_dos_passos_no_load_user_inputs(monkeypatch, date_from, esperado_ini):
    chamadas = []
    monkeypatch.setattr(svc, "load_steps_by_day", lambda cur, uid, ini, fim: chamadas.append((ini, fim)) or {})

    cur = MagicMock()
    cur.fetchone.return_value = {}
    cur.fetchall.return_value = []
    plano = SimpleNamespace(is_neat=True, weekly_balance_active=False, is_adaptive=False, strategy=None, is_auto_intervals=False, sums_extra_activities=False)
    svc.load_user_inputs(cur, 1, date_from, date_from + timedelta(days=3), HOJE, [plano])
    assert chamadas == [(esperado_ini, min(date_from + timedelta(days=3), HOJE))]
