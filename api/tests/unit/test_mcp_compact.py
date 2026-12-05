"""#431: formato compacto sem perda, envelope só com texto no sucesso, teto e paginação até D-7."""

from __future__ import annotations

import asyncio
import json
import time
from datetime import date, timedelta

import pytest
from fastapi import FastAPI, Query

from app import mcp_compact, mcp_server
from tests.unit.test_mcp_server import call, client, dados  # noqa: F401 - client é fixture

HOJE = date(2026, 12, 4)


def _dia(n: int) -> str:
    return (HOJE - timedelta(days=n)).isoformat()


def _metric(value, unit=None):
    return {"value": value, "unit": unit, "nature": "OBSERVED", "metric_version": "v1", "data_quality": "HIGH", "limitations": []}


def historico(n: int = 60) -> dict:
    return {
        "days": n,
        "items": [
            {
                "activity_id": 9000 + i, "local_date": _dia(i % 60), "name": f"Treino {'ABC'[i % 3]} – pernas e glúteos",
                "activity_type": "strength_training", "duration_seconds": 3600 + i, "trained_at": f"{_dia(i % 60)}T18:00:00",
                "deload_source": None, "training_goals": ["hipertrofia"], "exercises_count": 10, "sets_count": 40,
                "avg_rpe": 8.5, "stimulus_equivalent_sets": 31.25 + i / 100, "fatigue_equivalent_sets": 28.0,
            }
            for i in range(n)
        ],
    }


def _sets(n: int, base: float) -> list[dict]:
    return [
        {"set_number": s + 1, "reps": 10 - s, "weight_kg": base + 2.5 * s, "rpe": 8.0 + s / 2, "rest_seconds": 120,
         "notes": None, "measure": "reps", "duration_seconds": None, "measure_text": None}
        for s in range(n)
    ]


def progressao(n: int = 60) -> dict:
    chave = {"canonical_exercise_id": 31, "equipment_id": 4, "load_convention": "total", "equipment_agnostic": False}
    return {
        "window": {"kind": "custom", "date_from": _dia(n), "date_to": _dia(0)}, "metric_versions": {"e1rm": "v3"},
        "data_quality": "HIGH", "limitations": [], "exercise": {"id": 31, "name": "Agachamento livre"},
        "comparability_key": chave, "status": "PROGRESSING",
        "exposures": [
            {
                "activity_id": 9000 + i, "local_date": _dia(i), "started_at": f"{_dia(i)}T18:00:00",
                "equipment_id": 4, "equipment_name": "Rack – barra olímpica", "load_convention": "total",
                "load_convention_source": "catalog", "position_in_session": 1, "fatigue_context": None,
                "sets": _sets(4, 100 + i), "total_reps": 34, "best_load_kg": 107.5 + i, "avg_rpe": 8.75,
                "e1rm": 140.12 + i, "tonnage": 3500.0 + i, "comparability_key": chave, "e1rm_reps": 7,
                "e1rm_reliable": True, "has_non_rep_sets": False, "comparable_with_current": True,
                "mismatch_with_current": None,
            }
            for i in range(n)
        ],
    }


def nutricao_dia() -> dict:
    return {
        "local_date": _dia(7), "totals": {"energy_kcal": 2450.5, "protein_g": 180.25, "carbohydrates_g": 250.0},
        "meals": [
            {
                "id": 500 + m, "meal_slot": slot, "local_date": _dia(7), "eaten_at": None, "notes": None,
                "updated_at": "2026-11-27T12:00:00",
                "items": [
                    {"id": 7000 + m * 10 + k, "food_id": 300 + k, "food_name": f"Alimento {k} – pão de açúcar",
                     "quantity": 100.0 + k, "unit": "g", "portion_id": None, "energy_kcal": 120.5 + k,
                     "protein_g": 10.0, "carbohydrates_g": 15.25, "total_fat_g": 3.0, "quick_entry": None}
                    for k in range(8)
                ],
            }
            for m, slot in enumerate(("breakfast", "lunch", "snack", "dinner", "supper", "pre_workout"))
        ],
    }


def sessoes_grandes(n: int = 60) -> dict:
    """60 sessões com 10 exercícios e 4 séries cada (forma de sessao_treino)."""
    return {
        "items": [
            {
                "id": 9000 + i, "session_status": "finished", "local_date": _dia(i), "name": "Treino A – peito",
                "exercises": [
                    {"id": 50_000 + i * 10 + e, "client_key": None, "original_name": f"Exercício {e} – supino",
                     "mapping_id": 100 + e, "equipment_id": 4, "sequence": e + 1,
                     "sets": [{**s, "exercise_id": 50_000 + i * 10 + e, "set_type": "working", "client_key": None,
                               "technique_code": None, "anchor_set_number": None} for s in _sets(4, 60.0 + e)]}
                    for e in range(10)
                ],
            }
            for i in range(n)
        ]
    }


CASOS = {"historico_sessoes_treino": historico, "progressao_exercicio": progressao, "nutricao_dia": nutricao_dia,
         "60x10x4": sessoes_grandes}


def _bytes(payload) -> int:
    return len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode())


@pytest.mark.parametrize("nome", CASOS)
def test_compactacao_ida_e_volta_sem_perda_nem_reordenacao(nome):
    x = CASOS[nome]()
    ida = mcp_compact.expand(mcp_compact.compact(x))
    # Sem sort_keys: mesma ordem de chaves e registros; 1, 1.0 e True continuam distintos.
    assert json.dumps(ida, ensure_ascii=False) == json.dumps(x, ensure_ascii=False)
    assert _bytes(mcp_compact.compact(x)) < _bytes(x)


def test_valores_iguais_de_tipos_diferentes_e_registros_identicos_nao_se_fundem():
    x = [{"a": 1, "b": None}, {"a": 1.0, "b": None}, {"a": True, "b": None}, {"a": True, "b": None}]
    c = mcp_compact.compact(x)
    assert len(c["$rows"]) == 4 and "a" not in c["$const"]  # 1/1.0/True não viram constante
    assert json.dumps(mcp_compact.expand(c)) == json.dumps(x)
    aninhado = [{"m": {"v": 1, "u": "kg"}}, {"m": None}, {"m": {"v": 2, "u": "kg"}}]
    assert json.dumps(mcp_compact.expand(mcp_compact.compact(aninhado))) == json.dumps(aninhado)


def test_chaves_com_cifrao_desligam_a_compactacao():
    x = {"items": [{"$cols": 1}, {"$cols": 2}]}
    assert mcp_compact.compact(x) is x


def test_objeto_aninhado_com_um_unico_registro_nao_nulo():
    x = [{"m": {"v": 1, "u": "kg"}}, {"m": None}, {"m": None}]
    assert json.dumps(mcp_compact.expand(mcp_compact.compact(x))) == json.dumps(x)


def test_cifrao_em_nivel_aninhado_desliga_a_compactacao():
    x = {"items": [{"a": 1, "b": {"$x": 1}}, {"a": 2, "b": {"$x": 2}}]}
    assert mcp_compact.compact(x) is x


def _ler(payload) -> dict:
    return asyncio.run(mcp_server._read_result(200, payload, time.monotonic() + 25))


def test_empate_de_tamanho_mantem_o_json(monkeypatch):
    payload = {"a": 1}
    monkeypatch.setattr(mcp_compact, "compact", lambda v: {"b": 1})  # mesmo tamanho, texto diferente
    assert _ler(payload)["content"][0]["text"] == '{"a":1}'


def test_decimal_e_date_crus_nao_quebram_e_texto_final_igual_ao_json():
    from decimal import Decimal
    x = [{"d": date(2026, 12, 4), "v": Decimal("1.5")}, {"d": date(2026, 12, 4), "v": Decimal("2.5")}]
    texto = _ler(x)["content"][0]["text"]
    assert texto == mcp_server._dumps(x)


def test_next_offset_none_com_pagina_vazia_e_has_more():
    p = {"items": [], "offset": 40, "has_more": True}
    assert mcp_server._with_next_offset(p)["next_offset"] is None
    assert mcp_server._with_next_offset({"items": [1, 2], "offset": 40, "has_more": True})["next_offset"] == 42


def _envelope_antes(payload) -> int:
    # Forma anterior a #431: JSON com espaços no texto + cópia em structuredContent.
    result = {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
              "structuredContent": payload, "isError": False}
    return len(json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"resultType": "complete", **result}},
                          ensure_ascii=False, separators=(",", ":")).encode())


def _envelope_depois(payload) -> bytes:
    result = _ler(payload)
    return mcp_server._rpc_result(1, result, True).body


def medir(payload) -> dict:
    corpo = _envelope_depois(payload)
    return {
        "util": _bytes(payload),
        "antes": _envelope_antes(payload),
        "depois": len(corpo),
        "http_depois": len(json.dumps(corpo.decode()).encode()),  # o proxy serializa o corpo como string escapada
    }


@pytest.mark.parametrize("nome", CASOS)
def test_envelope_novo_e_menor_que_o_dado_util_e_bem_menor_que_o_antigo(nome):
    m = medir(CASOS[nome]())
    assert m["depois"] < m["util"] < m["antes"]
    assert m["depois"] * 2 < m["antes"]


def test_consulta_grande_que_estourava_pela_duplicacao_agora_cabe():
    x = sessoes_grandes(60)
    teto = mcp_server.MAX_RPC_RESPONSE_BYTES
    # Repete as 60 sessões até ~95% do teto (ids repetidos não importam para o tamanho).
    itens = x["items"] * (teto // _bytes(x) + 1)
    grande = {"items": itens[: int(len(itens) * teto * 0.95 / _bytes({"items": itens}))]}
    assert _bytes(grande) < teto  # a rota responde abaixo do teto interno
    assert _envelope_antes(grande) > teto  # antes: 413 só pela cópia dupla
    corpo = _envelope_depois(grande)
    assert len(corpo) <= teto and json.loads(corpo)["result"]["isError"] is False
    assert len(json.dumps(corpo.decode()).encode()) < 6 * 1024 * 1024  # resposta síncrona da Lambda


def _stub_nutricao(monkeypatch, texto: str) -> None:
    stub = FastAPI()
    stub.get("/nutrition/today")(lambda: {"texto": texto, "itens": [{"nome": "maçã", "g": 1}, {"nome": "pão", "g": 2.5}]})
    monkeypatch.setattr(mcp_server, "_target_app", lambda kind: stub)


def test_teto_abaixo_no_limite_e_acima_com_utf8(client, monkeypatch):  # noqa: F811
    _stub_nutricao(monkeypatch, "ção é \"ótimo\" – ü" * 50)
    resp = call(client, "nutricao_hoje")
    tamanho = len(resp.content)
    esperado = {"texto": "ção é \"ótimo\" – ü" * 50, "itens": [{"nome": "maçã", "g": 1}, {"nome": "pão", "g": 2.5}]}
    assert dados(resp.json()["result"]) == esperado
    for teto, erro in ((tamanho + 1, False), (tamanho, False), (tamanho - 1, True)):
        monkeypatch.setattr(mcp_server, "MAX_RPC_RESPONSE_BYTES", teto)
        r = call(client, "nutricao_hoje")
        assert r.json()["result"]["isError"] is erro, teto
        if erro:
            assert dados(r.json()["result"])["status"] == 413 and "reduza" in dados(r.json()["result"])["detail"]
            assert len(r.content) <= teto
        else:
            assert dados(r.json()["result"]) == esperado and len(r.content) == tamanho


CHECKINS = [{"id": i, "local_date": _dia(i), "energy": 3 + i % 3, "notes": "ótimo" if i % 2 else None} for i in range(10)]
TREINOS = [{"activity_id": 9000 + i, "local_date": _dia(i // 2), "name": f"Treino {i}"} for i in range(19)]


def _paginado(rows, limit, offset, total=True):
    page = rows[offset: offset + limit]
    body = {"items": page, "limit": limit, "offset": offset, "has_more": offset + len(page) < len(rows)}
    return {**body, "total": len(rows)} if total else body


@pytest.fixture
def stub_d7(monkeypatch):
    stub = FastAPI()

    @stub.get("/daily-checkins")
    def checkins(date_from: str, date_to: str, limit: int = Query(90), offset: int = Query(0)):
        rows = [r for r in CHECKINS if date_from <= r["local_date"] <= date_to]
        return _paginado(rows, limit, offset, total=False)

    @stub.get("/analytics/dashboard/workouts")
    def treinos(window: str, date_from: str, date_to: str, limit: int = Query(20), offset: int = Query(0)):
        assert window == "custom"
        rows = [r for r in TREINOS if date_from <= r["local_date"] <= date_to]
        return _paginado(rows, limit, offset)

    monkeypatch.setattr(mcp_server, "_target_app", lambda kind: stub)


@pytest.mark.parametrize(
    "ferramenta,fonte,extra",
    [("checkins_diarios", CHECKINS, {}), ("listar_treinos", TREINOS, {"window": "custom"})],
)
def test_paginacao_ate_d7_sem_lacuna_nem_duplicata(client, stub_d7, ferramenta, fonte, extra):  # noqa: F811
    args = {**extra, "date_from": _dia(7), "date_to": _dia(0), "limit": 3}
    vistos, offset, paginas = [], 0, 0
    while offset is not None:
        pagina = dados(call(client, ferramenta, {**args, "offset": offset}).json()["result"])
        vistos += pagina["items"]
        offset, paginas = pagina["next_offset"], paginas + 1
        assert paginas < 20
    esperado = [r for r in fonte if _dia(7) <= r["local_date"] <= _dia(0)]
    assert vistos == esperado and len({json.dumps(v) for v in vistos}) == len(vistos)
    assert min(v["local_date"] for v in vistos) == _dia(7)  # D-7 incluído
