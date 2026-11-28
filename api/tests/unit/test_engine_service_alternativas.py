"""Issue #356 fase B: coluna PLANEJADO reconhece a linha da opcao 2/3."""
from __future__ import annotations

import json

from app.intelligence.dashboard import engine_service as es

ALTS = [{"mapping_id": 20, "equipment_id": 8}, {"mapping_id": 30, "equipment_id": 9}]


def _t(item_id: int, exercise: int, equip: int, alts=None, sets: int = 3) -> dict:
    row = {"template_item_id": item_id, "item_order": item_id, "item_kind": "equipment",
           "exercise_id": exercise, "equipment_id": equip, "sets_count": sets}
    if alts is not None:
        row["alternatives_json"] = alts
    return row


def _match(exercise, rows):
    usados: set[int] = set()
    return es.match_planned(exercise_id=exercise, template_rows=rows, used_template_items=usados), usados


def test_linha_da_opcao_2_casa_e_mostra_o_planejado_da_posicao():
    planejado, usados = _match(20, [_t(1, 10, 7, json.dumps(ALTS))])
    assert planejado["source"] is es.EnginePlannedSource.TEMPLATE_ITEM
    assert planejado["exercise_id"] == 10 and planejado["equipment_id"] == 7
    assert usados == {1}


def test_opcao_1_de_outra_posicao_tem_precedencia():
    rows = [_t(1, 10, 7, ALTS, sets=3), _t(2, 20, 8, sets=5)]
    planejado, usados = _match(20, rows)
    assert planejado["sets_count"] == 5 and usados == {2}


def test_posicao_casada_nao_casa_de_novo():
    rows = [_t(1, 10, 7, ALTS)]
    usados: set[int] = set()
    es.match_planned(exercise_id=20, template_rows=rows, used_template_items=usados)
    outra = es.match_planned(exercise_id=30, template_rows=rows, used_template_items=usados)
    assert outra["source"] is es.EnginePlannedSource.UNAVAILABLE


def test_linha_sem_relacao_ou_sem_alternativas_segue_indisponivel():
    assert _match(99, [_t(1, 10, 7, ALTS)])[0]["source"] is es.EnginePlannedSource.UNAVAILABLE
    assert _match(20, [_t(1, 10, 7)])[0]["source"] is es.EnginePlannedSource.UNAVAILABLE
