"""#603: no modo NEAT o cardio que gera passos entra pelo extra = líquido menos o crédito de passos. Dono: `neat`."""

from __future__ import annotations

from datetime import datetime

import pytest

from app.domain.nutrition import energy_expenditure as ee
from app import nutrition_targets_service as svc
from app.domain.nutrition import labels, neat

KPS = 0.035
BMR = 1800.0


def _extra(net, **kw):
    return ee.ExtraActivity(kind="cardio", calories_kcal=net, start=datetime(2026, 12, 16, 7, 0), activity_id="1", **kw)


def _sessao(sport, label, minutos, kcal, cadencia=None):
    return neat.step_session(sport, label, cadencia, minutos, kcal, KPS)


@pytest.mark.parametrize("sport,label,minutos,liquido,esperado", [
    ("Walk", "Caminhada", 14, 61.0, 61.0 - 14 * 110 * KPS),
    ("Run", "Corrida", 27, 203.0, 203.0 - 27 * 170 * KPS),
    ("Walk", "Caminhada", 43, 109.0, 0.0),
    ("Walk", "Zona 2 inclinada", 60, 500.0, 500.0 - 60 * 110 * KPS),
])
def test_exemplos_da_issue(sport, label, minutos, liquido, esperado):
    s = _sessao(sport, label, minutos, liquido)
    assert s.estimated and s.extra_kcal == pytest.approx(esperado)


def test_cadencia_real_prevalece_e_nao_e_estimada():
    s = _sessao("Walk", "Caminhada", 43, 400.0, cadencia=51)
    assert s.steps == 51 * 2 * 43 and not s.estimated
    assert s.extra_kcal == pytest.approx(400.0 - 4386 * KPS)


def test_limites_e_invariante():
    for liquido in (10.0, 50.0, 300.0):
        s = _sessao("Run", None, 30, liquido)
        assert 0.0 <= s.extra_kcal <= liquido
        if s.credit_kcal < liquido:
            assert s.extra_kcal + s.credit_kcal == pytest.approx(liquido)
    assert _sessao("Run", None, 30, 10.0).extra_kcal == 0.0


def test_sem_passos_ou_sem_duracao_nao_se_aplica():
    assert _sessao("Ride", "Pedal", 60, 400.0) is None
    assert _sessao("Walk", None, None, 400.0) is None


def test_no_motor_so_o_neat_desconta_e_cardio_sem_passos_e_integral():
    caminhada = _extra(250.0, label="Morning Walk", duration_seconds=3600, sport_type="Walk")
    bike = ee.ExtraActivity(kind="cardio", calories_kcal=400.0, label="Ride", duration_seconds=3600, sport_type="Ride",
                            start=datetime(2026, 12, 16, 18, 0), activity_id="2")
    neat_res = ee.extra_activity_kcal((caminhada, bike), BMR, credit_step_activities=True, kcal_per_step=KPS)
    comum = ee.extra_activity_kcal((caminhada, bike), BMR)
    linha = next(l for l in neat_res.lines if l.item.label == "Morning Walk")
    outra = next(l for l in neat_res.lines if l.item.label == "Ride")
    assert linha.step_session.extra_kcal == linha.net_kcal < linha.step_session.net_kcal
    assert outra.step_session is None and outra.net_kcal == next(l for l in comum.lines if l.item.label == "Ride").net_kcal
    assert neat_res.kcal == pytest.approx(linha.net_kcal + outra.net_kcal)
    dados = linha.to_dict()
    assert dados["steps_credit_kcal"] == linha.step_session.credit_kcal and dados["steps_estimated"] is True
    assert "steps" not in next(l for l in comum.lines if l.item.label == "Morning Walk").to_dict()  # outros modos: hash igual


def test_cadencia_do_item_vem_do_intervals_com_tempo_em_movimento():
    item = ee.ExtraActivity(kind="cardio", calories_kcal=300.0, label="Walk", sport_type="Walk", duration_seconds=3600,
                            moving_seconds=1800, average_cadence=50.0, activity_id="3", start=datetime(2026, 12, 16, 7, 0))
    linha = ee.extra_activity_kcal((item,), None, credit_step_activities=True, kcal_per_step=KPS).lines[0]
    assert linha.step_session.steps == 50 * 2 * 30 and not linha.step_session.estimated


def test_rotulos_da_linha():
    assert set(labels.activity_block_labels()["step_session"]) == {"activity_net", "steps_credit", "steps", "steps_estimated", "extra"}


def test_rotulo_legado_do_motivo_antigo_so_para_exibicao():
    assert labels.EXCLUDED_ACTIVITY_REASON_LABELS[ee.EXCLUDED_STEPS_COUNTED_LEGACY] == "Contada nos passos (regra anterior)"


@pytest.mark.parametrize("bruto,esperado", [("null", None), (None, None), ("51", 51.0)])
def test_load_user_inputs_le_a_cadencia_do_json(monkeypatch, bruto, esperado):
    from datetime import date
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    dia = date(2026, 12, 16)
    monkeypatch.setattr(svc, "load_corrections", lambda cur, uid: [])
    monkeypatch.setattr(svc, "load_steps_by_day", lambda *a: {})
    ultimo: list[str] = []
    cur = MagicMock()
    cur.execute.side_effect = lambda sql, params=None: ultimo.append(sql)
    cur.fetchone.return_value = {}
    linha = {"id": 1, "external_id": "e1", "start_time": datetime(2026, 12, 16, 7, 0), "activity_date": dia, "sport_type": "Walk",
             "name": "Walk", "calories_kcal": 250.0, "elapsed_time_seconds": 3600, "moving_time_seconds": 3500,
             "average_cadence": bruto}
    cur.fetchall.side_effect = lambda: [linha] if ultimo[-1] == svc.EXTRA_ACTIVITIES_SQL else []
    plano = SimpleNamespace(is_neat=False, weekly_balance_active=False, is_adaptive=False, strategy=None,
                            is_auto_intervals=False, sums_extra_activities=True)
    entradas = svc.load_user_inputs(cur, 1, dia, dia, dia, [plano])
    assert [a.average_cadence for a in entradas.extra_activities[dia]] == [esperado]
