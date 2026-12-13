"""#483/#510 - ciclo da rotacao escolhido na geracao a partir de um Modelo.

Conta no dono `generation/alternative_rotation.py`; aqui: funcoes puras, o
consumo em `mode_b` (`rotation_week`, o ciclo escolhido), a auditoria `generation_audit.rotation`,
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
from app.workout_plan_ai import WorkoutPlanGenerationError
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

# --- dono -------------------------------------------------------------------


def test_cycle_length_maximo_e_sem_rotacao():
    assert rotation.cycle_length([2, 3]) == 3
    assert rotation.cycle_length([1, 3, 3]) == 3
    assert rotation.cycle_length([2]) == 2
    assert rotation.cycle_length([1, 1]) == rotation.cycle_length([]) == rotation.NO_ROTATION_CYCLE == 1


def test_offered_weeks_lista_os_ciclos_1_a_n():
    out = rotation.offered_weeks(2, 3)
    assert out["has_rotation"] is True and out["default_week"] == 2 and out["cycle_length"] == 3
    assert [w["week"] for w in out["weeks"]] == [1, 2, 3]
    assert [w["cycle_position"] for w in out["weeks"]] == [1, 2, 3]
    assert out["weeks"][0] == {"week": 1, "cycle_position": 1}  # sem monday/sunday


def test_offered_weeks_padrao_legado_e_normalizado():
    out = rotation.offered_weeks(5, 3)
    assert out["default_week"] == 2 and [w["week"] for w in out["weeks"]] == [1, 2, 3]


def test_offered_weeks_sem_rotacao_lista_vazia():
    out = rotation.offered_weeks(1, 1)
    assert out["has_rotation"] is False and out["weeks"] == []


def test_offered_weeks_ciclo_padrao_invalido_vira_1_e_respeita_o_teto():
    assert rotation.offered_weeks(0, 2)["default_week"] == 1
    assert rotation.offered_weeks(-5, 2)["default_week"] == 1
    teto = rotation.offered_weeks(rotation.MAX_ROTATION_WEEK, 3)
    assert teto["default_week"] == rotation.normalize_cycle(rotation.MAX_ROTATION_WEEK, 3)
    assert [w["week"] for w in teto["weeks"]] == [1, 2, 3]


def test_week_reference_auto_e_user():
    assert rotation.week_reference(2, None, 3) == {"week": 2, "cycle": 2, "source": "auto"}
    assert rotation.week_reference(2, 3, 3) == {"week": 3, "cycle": 3, "source": "user"}
    assert rotation.week_reference(2, 4, 3) == {"week": 1, "cycle": 1, "source": "user"}  # 4 com N=3 vira 1


@pytest.mark.parametrize("cycle,chosen", [(0, None), (rotation.MAX_ROTATION_WEEK + 1, None), (2, 0), (2, -1), (2, rotation.MAX_ROTATION_WEEK + 1)])
def test_week_reference_fora_do_intervalo(cycle, chosen):
    with pytest.raises(ValueError):
        rotation.week_reference(cycle, chosen, 3)


# --- geracao (mode_b) -------------------------------------------------------

AB = [{"mapping_id": SCOTT, "equipment_id": HALTER}]  # Modelo A/B: direta, scott


@pytest.mark.parametrize("week,esperado,ciclo", [(1, DIRETA, 1), (2, SCOTT, 2), (3, DIRETA, 1)])
def test_modelo_ab_ciclo_escolhido(monkeypatch, week, esperado, ciclo):  # N=2: o ciclo 3 volta ao 1
    draft, _, _ = _gerar(monkeypatch, [_item(DIRETA, BARRA, 1, AB)], rotation_week=week)
    assert draft["exercises"][0]["mapping_id"] == esperado
    assert _audit(draft)["rotation"] == {"week": ciclo, "cycle": ciclo, "source": "user"}
    assert _audit(draft)["alternative_rotations"][0]["rotation_week"] == ciclo


def test_mesmo_ciclo_duas_vezes_mesmo_resultado(monkeypatch):
    a, _, _ = _gerar(monkeypatch, [_item(DIRETA, BARRA, 1, AB)], rotation_week=2)
    b, _, _ = _gerar(monkeypatch, [_item(DIRETA, BARRA, 1, AB)], rotation_week=2)
    assert a["exercises"] == b["exercises"] and _audit(a) == _audit(b)


def test_posicoes_de_2_e_3_opcoes_ciclo_3(monkeypatch):
    items = [_item(DIRETA, BARRA, 1, ALTS), _item(SUPINO, BARRA, 2, [{"mapping_id": 21, "equipment_id": 1}])]
    vistos = []
    for week in range(1, 5):
        draft, _, _ = _gerar(monkeypatch, copy.deepcopy(items), rotation_week=week)
        vistos.append(tuple(e["mapping_id"] for e in draft["exercises"]))
    # 3 opcoes: 1, 2, 3; 2 opcoes: 1, 2, 1; o ciclo 4 volta ao 1
    assert vistos == [(DIRETA, SUPINO), (SCOTT, 21), (MARTELO, SUPINO), (DIRETA, SUPINO)]
    assert len(set(vistos[:3])) == rotation.cycle_length([3, 2]) == 3


def test_sem_rotation_week_identico_ao_de_antes_mais_o_ciclo_auto(monkeypatch):
    draft, _, _ = _gerar(monkeypatch, [_item(DIRETA, BARRA, 1, ALTS)], ciclo=2)
    assert draft["exercises"][0]["mapping_id"] == SCOTT
    assert _audit(draft)["rotation"] == {"week": 2, "cycle": 2, "source": "auto"}
    escolhida, _, _ = _gerar(monkeypatch, [_item(DIRETA, BARRA, 1, ALTS)], ciclo=2, rotation_week=2)
    auditoria = {k: v for k, v in _audit(escolhida).items() if k != "rotation"}
    assert escolhida["exercises"] == draft["exercises"]
    assert auditoria == {k: v for k, v in _audit(draft).items() if k != "rotation"}


def test_modelo_sem_alternativas_sem_chave_rotation(monkeypatch):
    draft, conn, _ = _gerar(monkeypatch, [_item(DIRETA, BARRA, 1)], rotation_week=3)
    assert "rotation" not in _audit(draft) and conn.queries == []


def test_indisponivel_no_ciclo_escolhido_segue_o_fallback(monkeypatch):
    draft, _, _ = _gerar(
        monkeypatch, [_item(DIRETA, BARRA, 1, ALTS)], gym_id=9, inactive=frozenset({(SCOTT, HALTER)}), rotation_week=2
    )
    registro = _audit(draft)["alternative_rotations"][0]
    assert registro["predicted_option"] == 2 and registro["chosen_option"] == 3
    assert registro["reason"] == rotation.REASON_OPTION_UNAVAILABLE_IN_GYM
    assert _audit(draft)["rotation"]["week"] == 2 and _audit(draft)["rotation"]["source"] == "user"


def test_ciclo_escolhido_fora_do_intervalo_falha_a_geracao(monkeypatch):
    with pytest.raises(WorkoutPlanGenerationError):
        _gerar(monkeypatch, [_item(DIRETA, BARRA, 1, AB)], rotation_week=rotation.MAX_ROTATION_WEEK + 1)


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
    return {
        "id": 3,
        "volume_mode": volume_mode,
        "slots": [{"sequence": 1, "items": items}, {"sequence": 2, "items": [_item(SUPINO, BARRA, 1)]}],
    }


def _rota(monkeypatch, template, ciclo=None, conn=None, **query):
    conn = conn or FakeConn([{"template_slot_sequence": 1, "rotation_cycle": str(ciclo)}] if ciclo else [])

    @contextmanager
    def fake_transaction():
        yield conn

    monkeypatch.setattr(workout_plan_templates, "transaction", fake_transaction)
    monkeypatch.setattr(
        workout_plan_templates_engine, "get_template_if_assigned", lambda tid, uid: template if uid == 1 else None
    )
    # sem `template_slot_sequence` a rota usa o proximo slot automatico (aqui, o primeiro)
    monkeypatch.setattr(
        workout_plan_templates_engine,
        "resolve_next_slot",
        lambda tpl, uid, seq=None: next((s for s in tpl["slots"] if seq is None or s["sequence"] == seq), None),
    )
    ident = Identity(user_id=1, role="regular", source="session")
    return workout_plan_templates.get_template_rotation_weeks(3, query.get("template_slot_sequence"), query.get("plan_date"), ident)


def test_rota_default_week_igual_ao_do_gerador(monkeypatch):
    conn = FakeConn([{"template_slot_sequence": 1, "rotation_cycle": "3"}])
    tpl = _template([_item(DIRETA, BARRA, 1, ALTS)])
    out = _rota(monkeypatch, tpl, conn=conn)
    draft, _, _ = _gerar(monkeypatch, [_item(DIRETA, BARRA, 1, ALTS)], conn=conn, template=tpl)
    assert out["default_week"] == _audit(draft)["rotation"]["week"] == 3
    assert out["cycle_length"] == 3 and [w["week"] for w in out["weeks"]] == [1, 2, 3]


def test_rota_depois_do_ultimo_ciclo_volta_ao_1(monkeypatch):
    conn = FakeConn([{"template_slot_sequence": 2, "rotation_cycle": "3"}])
    tpl = _template([_item(DIRETA, BARRA, 1, ALTS)])
    assert _rota(monkeypatch, tpl, conn=conn, template_slot_sequence=1)["default_week"] == 1
    assert _rota(monkeypatch, tpl, conn=conn, template_slot_sequence=2)["default_week"] == 3


def test_rota_sem_historico_ciclo_1(monkeypatch):
    out = _rota(monkeypatch, _template([_item(DIRETA, BARRA, 1, ALTS)]))
    assert out["default_week"] == 1 and "monday" not in out["weeks"][0]


def test_rota_com_slot_escolhido_usa_a_posicao_dele(monkeypatch):
    # o ciclo 2 ja tem ficha do slot 2 (posicao 2): o slot 1 (posicao 1) vai ao ciclo 3
    conn = FakeConn([{"template_slot_sequence": 2, "rotation_cycle": "2"}])
    tpl = _template([_item(DIRETA, BARRA, 1, ALTS)])
    assert _rota(monkeypatch, tpl, conn=conn, template_slot_sequence=1)["default_week"] == 3
    assert _rota(monkeypatch, tpl, conn=conn, template_slot_sequence=2)["default_week"] == 2


def test_rota_slot_inexistente_422(monkeypatch):
    with pytest.raises(HTTPException) as exc:
        _rota(monkeypatch, _template([_item(DIRETA, BARRA, 1, ALTS)]), template_slot_sequence=99)
    assert exc.value.status_code == 422


def test_rota_plan_date_e_ignorado(monkeypatch):
    tpl = _template([_item(DIRETA, BARRA, 1, ALTS)])
    assert _rota(monkeypatch, tpl, ciclo=2, plan_date=date(2030, 1, 1))["default_week"] == 2


def test_rota_sem_rotacao_nao_consulta_nem_valida_slot(monkeypatch):
    conn = FakeConn()
    out = _rota(monkeypatch, _template([_item(DIRETA, BARRA, 1)]), conn=conn, template_slot_sequence=99)
    assert out["has_rotation"] is False and out["weeks"] == [] and out["cycle_length"] == 1
    assert conn.queries == []


def test_rota_modo_a_sem_rotacao(monkeypatch):
    out = _rota(monkeypatch, _template([_item(DIRETA, BARRA, 1, ALTS)], volume_mode="percent_budget"))
    assert out["has_rotation"] is False


def test_rota_modelo_de_outro_usuario_404(monkeypatch):
    monkeypatch.setattr(workout_plan_templates_engine, "get_template_if_assigned", lambda tid, uid: None)
    with pytest.raises(HTTPException) as exc:
        workout_plan_templates.get_template_rotation_weeks(3, None, None, Identity(user_id=2, role="regular", source="session"))
    assert exc.value.status_code == 404


def test_rota_nao_muda_o_ciclo_apos_gerar_com_ciclo_escolhido(monkeypatch):
    conn = FakeConn([{"template_slot_sequence": 1, "rotation_cycle": "3"}])
    tpl = _template([_item(DIRETA, BARRA, 1, ALTS)])
    antes = _rota(monkeypatch, tpl, conn=conn)["default_week"]
    _gerar(monkeypatch, [_item(DIRETA, BARRA, 1, ALTS)], rotation_week=2, conn=conn, template=tpl)
    assert _rota(monkeypatch, tpl, conn=conn)["default_week"] == antes == 3
