"""Issue #356 fase B: a linha da ficha pode ser qualquer opcao da posicao."""
from __future__ import annotations

import json
from typing import Any

import pytest

from app.generation.freeze_mode_b import match_rows_to_model_items, substitution_audit_for_row
from app.generation.deterministic_prescription import PairRequest
from app.generation.plan_goal_stamp import resolve_row_goals

GROUP = 2


def _item(order: int, mapping: int, equip: int, alts: Any = None, **extra: Any) -> dict[str, Any]:
    item = {"item_order": order, "item_kind": "equipment", "muscle_group_id": GROUP,
            "mapping_id": mapping, "equipment_id": equip, **extra}
    if alts is not None:
        item["alternatives_json"] = alts
    return item


ALTS = [{"mapping_id": 20, "equipment_id": 8}, {"mapping_id": 30, "equipment_id": 9}]


def _row(row_id: int, mapping: int, sequence: int) -> dict[str, Any]:
    return {"workout_plan_exercise_id": row_id, "mapping_id": mapping, "sequence": sequence}


@pytest.fixture(autouse=True)
def _primary(monkeypatch):
    from app import progression_state as ps

    monkeypatch.setattr(ps, "load_primary_groups", lambda conn, ids: ({}, {}))


@pytest.mark.parametrize("mapping", [20, 30])
@pytest.mark.parametrize("fmt", ["list", "text", "bytes"])
def test_linha_da_opcao_2_e_3_casa_com_a_posicao(mapping, fmt):
    alts = {"list": ALTS, "text": json.dumps(ALTS), "bytes": json.dumps(ALTS).encode()}[fmt]
    matched = match_rows_to_model_items(None, [_row(1, mapping, 1)], [_item(1, 10, 7, alts)])
    assert matched[1]["item_order"] == 1


def test_sem_alternativas_ou_sem_chave_nada_muda():
    items = [_item(1, 10, 7), _item(2, 11, 7, None)]
    matched = match_rows_to_model_items(None, [_row(1, 20, 1)], items)
    assert 1 not in matched


def test_opcao_1_vence_a_alternativa_de_outra_posicao():
    # A posicao 1 tem 20 como alternativa; a posicao 2 tem 20 como opcao 1.
    items = [_item(1, 10, 7, [{"mapping_id": 20, "equipment_id": 8}]), _item(2, 20, 8)]
    matched = match_rows_to_model_items(None, [_row(1, 20, 1), _row(2, 10, 2)], items)
    assert matched[1]["item_order"] == 2
    assert matched[2]["item_order"] == 1


def test_alternativa_nao_consome_item_ja_casado():
    items = [_item(1, 10, 7, ALTS), _item(2, 40, 7, ALTS)]
    matched = match_rows_to_model_items(None, [_row(1, 20, 1), _row(2, 20, 2)], items)
    assert (matched[1]["item_order"], matched[2]["item_order"]) == (1, 2)


def _req(exercise: int, equipment: int) -> PairRequest:
    return PairRequest(exercise_id=exercise, equipment_id=equipment, muscle_group_id=GROUP)


def test_alternativa_legitima_nao_e_substituicao():
    item = _item(1, 10, 7, ALTS)
    assert substitution_audit_for_row(item, _req(20, 8), {"preferred_equipment_id": 5}) is None
    assert substitution_audit_for_row(item, _req(30, 9), {"preferred_equipment_id": 5}) is None
    assert substitution_audit_for_row(item, _req(10, 7), {"preferred_equipment_id": 5}) is None


def test_opcao_2_com_outro_equipamento_e_troca_de_equipamento_da_opcao_2():
    audit = substitution_audit_for_row(_item(1, 10, 7, json.dumps(ALTS)), _req(20, 99), {"preferred_equipment_id": 5})
    assert audit["kind"] == "EQUIPMENT"
    assert (audit["from_exercise_id"], audit["from_equipment_id"], audit["to_equipment_id"]) == (20, 8, 99)


def test_exercicio_fora_das_opcoes_segue_como_m6():
    audit = substitution_audit_for_row(_item(1, 10, 7, ALTS), _req(55, 3), {"preferred_equipment_id": 5})
    assert audit["kind"] == "EXERCISE"
    assert (audit["from_exercise_id"], audit["from_equipment_id"], audit["to_exercise_id"]) == (10, 7, 55)


def test_resolve_row_goals_da_linha_da_opcao_2():
    plan = {
        "volume_mode": "equipment_series",
        "items": [_item(1, 10, 7, ALTS, training_goal="STRENGTH")],
    }
    from app.generation import plan_goal_stamp as pgs

    goals = resolve_row_goals(None, [_row(1, 20, 1)], plan)
    assert goals[1] == pgs.resolved_goal_value("STRENGTH", None)
    assert goals[1] != pgs.resolved_goal_value(None, None)
