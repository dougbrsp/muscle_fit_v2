"""#483 - semana da rotacao escolhida na geracao a partir de um Modelo.

Conta no dono `generation/alternative_rotation.py`; aqui: funcoes puras, o
consumo em `mode_b` (`rotation_week`), a auditoria `generation_audit.rotation`,
a rota `GET /workout-plan-templates/{id}/rotation-weeks` e a validacao do campo.
"""

from __future__ import annotations

import copy
from contextlib import contextmanager
from datetime import date

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app import plan_generation_core, workout_plan_templates, workout_plan_templates_engine
from app.generation import alternative_rotation as rotation
from app.generation import mode_b
from app.models import WorkoutPlanGenerateIn
from app.security import Identity
from tests.unit.test_mode_b_alternativas import (
    ALTS,
    BARRA,
    DIRETA,
    HALTER,
    MARTELO,
    SCOTT,
    SUPINO,
    FakeConn,
    _audit,
    _gerar,
    _item,
)

BASE = date(2026, 11, 2)  # segunda; semana 1


# --- dono -------------------------------------------------------------------


def test_cycle_length_mmc_e_sem_rotacao():
    assert rotation.cycle_length([2, 3]) == 6
    assert rotation.cycle_length([1, 3, 3]) == 3
    assert rotation.cycle_length([1, 1]) == rotation.cycle_length([]) == rotation.NO_ROTATION_CYCLE == 1


def test_week_option_index_igual_ao_option_index_da_data():
    for weeks_after in range(-3, 10):
        plan_day = date.fromordinal(BASE.toordinal() + 7 * weeks_after + 3)
        for n in (1, 2, 3):
            idx, week = rotation.option_index(BASE, plan_day, n)
            assert rotation.week_option_index(week, n) == idx


def test_offered_weeks_seis_semanas_a_partir_da_padrao():
    out = rotation.offered_weeks(BASE, date(2026, 11, 11), 6)  # semana 2
    assert out["has_rotation"] is True and out["default_week"] == 2 and out["cycle_length"] == 6
    assert [w["week"] for w in out["weeks"]] == [2, 3, 4, 5, 6, 7]
    assert [w["cycle_position"] for w in out["weeks"]] == [2, 3, 4, 5, 6, 1]
    assert out["weeks"][0] == {"week": 2, "monday": "2026-11-09", "sunday": "2026-11-15", "cycle_position": 2}


def test_offered_weeks_sem_rotacao_lista_vazia():
    out = rotation.offered_weeks(BASE, date(2026, 11, 11), 1)
    assert out["has_rotation"] is False and out["weeks"] == []


def test_data_anterior_a_base_oferece_semana_equivalente_no_ciclo():
    out = rotation.offered_weeks(BASE, date(2026, 10, 28), 2)  # semana 0
    assert out["default_week"] == 2  # mesma posicao (e mesmas opcoes) que a semana 0
    assert rotation.week_option_index(0, 2) == rotation.week_option_index(2, 2)


def test_week_reference_auto_e_user():
    assert rotation.week_reference(BASE, date(2026, 11, 11), None) == {
        "week": 2, "monday": "2026-11-09", "source": "auto",
    }
    assert rotation.week_reference(BASE, date(2026, 11, 11), 4) == {
        "week": 4, "monday": "2026-11-23", "source": "user",
    }


# --- geracao (mode_b) -------------------------------------------------------

AB = [{"mapping_id": SCOTT, "equipment_id": HALTER}]  # Modelo A/B: direta, scott


@pytest.mark.parametrize("week,esperado", [(1, DIRETA), (2, SCOTT), (3, DIRETA)])
def test_modelo_ab_semana_escolhida(monkeypatch, week, esperado):
    draft, _, _ = _gerar(monkeypatch, [_item(DIRETA, BARRA, 1, AB)], plan_date="2026-11-04", rotation_week=week)
    assert draft["exercises"][0]["mapping_id"] == esperado
    assert _audit(draft)["rotation"] == {
        "week": week, "monday": rotation.rotation_week_monday(BASE, BASE, week).isoformat(), "source": "user",
    }
    assert _audit(draft)["alternative_rotations"][0]["rotation_week"] == week


def test_mesma_semana_duas_vezes_mesmo_resultado(monkeypatch):
    a, _, _ = _gerar(monkeypatch, [_item(DIRETA, BARRA, 1, AB)], rotation_week=2)
    b, _, _ = _gerar(monkeypatch, [_item(DIRETA, BARRA, 1, AB)], rotation_week=2)
    assert a["exercises"] == b["exercises"] and _audit(a) == _audit(b)


def test_posicoes_de_2_e_3_opcoes_ciclo_6(monkeypatch):
    items = [_item(DIRETA, BARRA, 1, ALTS), _item(SUPINO, BARRA, 2, [{"mapping_id": 21, "equipment_id": 1}])]
    vistos = []
    for week in range(1, 7):
        draft, _, _ = _gerar(monkeypatch, copy.deepcopy(items), rotation_week=week)
        vistos.append(tuple(e["mapping_id"] for e in draft["exercises"]))
    assert vistos == [(DIRETA, SUPINO), (SCOTT, 21), (MARTELO, SUPINO), (DIRETA, 21), (SCOTT, SUPINO), (MARTELO, 21)]
    assert len(set(vistos)) == rotation.cycle_length([3, 2]) == 6


def test_sem_rotation_week_identico_ao_de_antes_mais_a_semana_auto(monkeypatch):
    draft, _, _ = _gerar(monkeypatch, [_item(DIRETA, BARRA, 1, ALTS)], plan_date="2026-11-10")
    assert draft["exercises"][0]["mapping_id"] == SCOTT
    assert _audit(draft)["rotation"] == {"week": 2, "monday": "2026-11-09", "source": "auto"}
    escolhida, _, _ = _gerar(monkeypatch, [_item(DIRETA, BARRA, 1, ALTS)], plan_date="2026-11-10", rotation_week=2)
    auditoria = {k: v for k, v in _audit(escolhida).items() if k != "rotation"}
    assert escolhida["exercises"] == draft["exercises"]
    assert auditoria == {k: v for k, v in _audit(draft).items() if k != "rotation"}


def test_modelo_sem_alternativas_sem_chave_rotation(monkeypatch):
    draft, conn, _ = _gerar(monkeypatch, [_item(DIRETA, BARRA, 1)], rotation_week=3)
    assert "rotation" not in _audit(draft) and conn.queries == []


def test_indisponivel_na_semana_escolhida_segue_o_fallback(monkeypatch):
    draft, _, _ = _gerar(
        monkeypatch, [_item(DIRETA, BARRA, 1, ALTS)], gym_id=9, inactive=frozenset({(SCOTT, HALTER)}), rotation_week=2
    )
    registro = _audit(draft)["alternative_rotations"][0]
    assert registro["predicted_option"] == 2 and registro["chosen_option"] == 3
    assert registro["reason"] == rotation.REASON_OPTION_UNAVAILABLE_IN_GYM
    assert _audit(draft)["rotation"]["week"] == 2 and _audit(draft)["rotation"]["source"] == "user"


def test_core_repassa_rotation_week(monkeypatch):
    recebido = {}
    monkeypatch.setattr(
        plan_generation_core,
        "resolve_template_and_slot",
        lambda tid, uid, seq: ({"id": tid, "volume_mode": "equipment_series"}, {"items": []}),
    )
    monkeypatch.setattr(mode_b, "generate_plan_draft_from_equipment_template", lambda **k: recebido.update(k) or {})
    plan_generation_core._dispatch_plan_generation(WorkoutPlanGenerateIn(template_id=3, rotation_week=5), 1)
    assert recebido["rotation_week"] == 5


# --- campo ------------------------------------------------------------------


@pytest.mark.parametrize("valor", [0, -1, rotation.MAX_ROTATION_WEEK + 1])
def test_rotation_week_invalida(valor):
    with pytest.raises(ValidationError):
        WorkoutPlanGenerateIn(template_id=1, rotation_week=valor)


def test_rotation_week_opcional_e_no_dump_do_job():
    assert WorkoutPlanGenerateIn(template_id=1).rotation_week is None
    payload = WorkoutPlanGenerateIn(template_id=1, rotation_week=rotation.MAX_ROTATION_WEEK).model_dump(mode="json")
    assert WorkoutPlanGenerateIn(**payload).rotation_week == rotation.MAX_ROTATION_WEEK


# --- rota -------------------------------------------------------------------


def _template(items, volume_mode="equipment_series"):
    return {"id": 3, "volume_mode": volume_mode, "slots": [{"items": items}, {"items": [_item(SUPINO, BARRA, 1)]}]}


def _rota(monkeypatch, template, plan_date=date(2026, 11, 10), conn=None):
    conn = conn or FakeConn({"plan_date": BASE, "created_at": None})

    @contextmanager
    def fake_transaction():
        yield conn

    monkeypatch.setattr(workout_plan_templates, "transaction", fake_transaction)
    monkeypatch.setattr(
        workout_plan_templates_engine, "get_template_if_assigned", lambda tid, uid: template if uid == 1 else None
    )
    ident = Identity(user_id=1, role="regular", source="session")
    return workout_plan_templates.get_template_rotation_weeks(3, plan_date, ident)


def test_rota_default_week_igual_a_do_gerador(monkeypatch):
    conn = FakeConn({"plan_date": BASE, "created_at": None})
    out = _rota(monkeypatch, _template([_item(DIRETA, BARRA, 1, ALTS)]), plan_date=date(2026, 11, 18), conn=conn)
    draft, _, _ = _gerar(monkeypatch, [_item(DIRETA, BARRA, 1, ALTS)], plan_date="2026-11-18", conn=conn)
    assert out["default_week"] == _audit(draft)["rotation"]["week"] == 3
    assert out["cycle_length"] == 3 and [w["week"] for w in out["weeks"]] == [3, 4, 5]


def test_rota_sem_plan_date_usa_hoje_do_usuario(monkeypatch):
    from app.intelligence.dashboard import time_windows

    monkeypatch.setattr(time_windows, "user_today_for", lambda c, user_id: date(2026, 11, 9))
    out = _rota(monkeypatch, _template([_item(DIRETA, BARRA, 1, ALTS)]), plan_date=None)
    assert out["default_week"] == 2


def test_rota_sem_rotacao(monkeypatch):
    out = _rota(monkeypatch, _template([_item(DIRETA, BARRA, 1)]))
    assert out["has_rotation"] is False and out["weeks"] == [] and out["cycle_length"] == 1


def test_rota_modo_a_sem_rotacao(monkeypatch):
    out = _rota(monkeypatch, _template([_item(DIRETA, BARRA, 1, ALTS)], volume_mode="percent_budget"))
    assert out["has_rotation"] is False


def test_rota_modelo_de_outro_usuario_404(monkeypatch):
    monkeypatch.setattr(workout_plan_templates_engine, "get_template_if_assigned", lambda tid, uid: None)
    with pytest.raises(HTTPException) as exc:
        workout_plan_templates.get_template_rotation_weeks(3, None, Identity(user_id=2, role="regular", source="session"))
    assert exc.value.status_code == 404


def test_rota_nao_muda_a_base_apos_gerar_com_semana_escolhida(monkeypatch):
    conn = FakeConn({"plan_date": BASE, "created_at": None})
    tpl = _template([_item(DIRETA, BARRA, 1, ALTS)])
    antes = _rota(monkeypatch, tpl, plan_date=date(2026, 11, 18), conn=conn)["default_week"]
    _gerar(monkeypatch, [_item(DIRETA, BARRA, 1, ALTS)], plan_date="2026-11-18", rotation_week=2, conn=conn)
    assert _rota(monkeypatch, tpl, plan_date=date(2026, 11, 18), conn=conn)["default_week"] == antes == 3


def test_overflow_de_data_vira_value_error_e_422(monkeypatch):
    with pytest.raises(ValueError):
        rotation.rotation_week_monday(date(9999, 12, 1), date(9999, 12, 1), 2000)
    with pytest.raises(ValueError):
        rotation.week_reference(date(9999, 12, 1), date(9999, 12, 1), 2000)
    with pytest.raises(HTTPException) as exc:
        _rota(monkeypatch, _template([_item(DIRETA, BARRA, 1, ALTS)]), plan_date=date(9999, 12, 27), conn=FakeConn({"plan_date": date(9999, 12, 27), "created_at": None}))
    assert exc.value.status_code == 422
