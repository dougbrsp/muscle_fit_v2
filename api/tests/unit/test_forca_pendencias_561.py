"""#561: pendencias da E5 do motor de forca (#508).
Rodar: cd api && python -m pytest tests/unit/test_forca_pendencias_561.py
"""

from __future__ import annotations

import json
from decimal import Decimal

import pytest

from app import deload_periods, engine_decision_context, exercise_briefing
from app.domain import deload, effective_intensity, training_safety
from app.domain.progression_engine import cap_load_to_ceiling
from app.domain.strength import live
from app.domain.strength.generation import build_strength_item, increment_for_step
from app.domain.strength.prescription import from_executed_anchor, resolve_set_loads
from tests.unit.test_motor_forca_sessao_508 import TOP_BACKOFF

TETO = 50  # abaixo da carga prevista da top set (100)


def _ficha_item(max_load_kg=None, rpe_ceiling=None):
    """Item como a ficha o entrega: series congeladas e, como `services` faz, no teto vigente do par."""
    item = build_strength_item(TOP_BACKOFF, e1rm_kg=100, step_kg=2.5)
    series = [{**s, "load_kg": float(cap_load_to_ceiling(Decimal(str(s["load_kg"])), max_load_kg))} for s in item["series"]]
    return {
        "sets_count": 3,
        "load_increment_kg": 2.5,
        "set_plan": TOP_BACKOFF,
        "series": series,
        "max_load_kg": max_load_kg,
        "prescription": {"sets_count": 3, "effective_rpe_ceiling": rpe_ceiling, "suggested_load_kg": 90},
    }


def _presc():
    return deload.item_deload_prescription(track_working_load_kg=None, snapshot={"sets_count": 3, "suggested_load_kg": 90}, step_kg=2.5)


# 1. teto antes do fator: ficha e live iguais com carga acima do teto
def test_ficha_e_live_iguais_com_carga_acima_do_teto():
    ficha = deload.deload_plan_item(_ficha_item(TETO), _presc())
    ao_vivo = live.next_planned_set(TOP_BACKOFF, [], e1rm_kg=100, step_kg=2.5, max_load_kg=TETO, deload=True)
    assert ao_vivo["index"] == 0
    assert ao_vivo["load_kg"] == ficha["series"][0]["load_kg"] == deload.deload_load_kg(TETO, 2.5) == 30.0
    # a ordem antiga (fator, depois teto) daria 50
    assert float(cap_load_to_ceiling(Decimal(str(deload.deload_load_kg(100, 2.5))), TETO)) == 50.0


def test_teto_aplicado_pelo_dono_e_idempotente_sobre_a_ficha_ja_limitada():
    sem_teto_na_ficha = {**_ficha_item(None), "max_load_kg": TETO}
    assert deload.strength_item_deload(_presc(), sem_teto_na_ficha) == deload.strength_item_deload(_presc(), _ficha_item(TETO))


# 2. briefing e contexto de decisao: mesma carga de deload da ficha
def test_item_de_forca_carga_de_deload_e_a_da_ficha():
    item = _ficha_item(TETO)
    presc, series = deload.strength_item_deload(_presc(), item)
    ficha = deload.deload_plan_item(item, _presc())
    assert presc.load_kg == ficha["suggested_load_kg"] == series[0]["load_kg"] == 30.0
    assert presc.sets_count == ficha["sets_count"]
    # a prescricao pela faixa/sugerida (90 -> 55) e outra: o dono a troca pela ancora
    assert _presc().load_kg != presc.load_kg


def test_item_sem_series_mantem_a_prescricao():
    assert deload.strength_item_deload(_presc(), {"series": None}) == (_presc(), None)


def test_contexto_de_decisao_usa_a_carga_da_ficha(monkeypatch):
    item = _ficha_item(None)  # snapshot congelado sem o teto de hoje; o contexto aplica o teto do par
    snapshot = {**item["prescription"], "series": item["series"]}
    monkeypatch.setattr(deload_periods, "track_working_load_safe", lambda *a: None)
    monkeypatch.setattr(engine_decision_context, "read_pair_load_ceiling", lambda *a: Decimal(TETO))

    class Conn:
        def cursor(self):
            return self

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    out = engine_decision_context.load_deload_prescription(
        Conn(), 1, 5, 3, json.dumps(snapshot), Decimal("2.5"), "3",
        plan_row={"set_plan_json": json.dumps(TOP_BACKOFF)},
    )
    assert out.load_kg == deload.deload_plan_item(_ficha_item(TETO), _presc())["suggested_load_kg"] == 30.0


# 3. rpe_target com teto nao inteiro
@pytest.mark.parametrize(("teto", "esperado"), [(5.5, 5.5), (Decimal("5.5"), 5.5), (5, 5), (5.0, 5), (9, 6), (None, 6), (True, 6), ("5", 6)])
def test_rpe_target_sob_o_teto(teto, esperado):
    valor = deload._rpe_target_under(teto)
    assert valor == esperado and str(valor) == str(esperado)


def test_rpe_target_do_item_coerente_com_as_series_teto_5_5():
    out = deload.deload_plan_item(_ficha_item(None, rpe_ceiling=5.5), _presc())
    assert {s["rpe"] for s in out["series"] if s.get("rpe") is not None} == {5.5}
    assert out["rpe_target"] == "5.5" and out["deload"]["target_rpe"] == 5.5
    assert out["prescription"]["effective_rpe_target"] == 5.5


# 4. predicado do executado no dono
def test_predicado_bate_com_resolve_set_loads():
    inc = increment_for_step(2.5)
    sem = resolve_set_loads(TOP_BACKOFF, e1rm_kg=Decimal(100), increment=inc)
    com = resolve_set_loads(TOP_BACKOFF, anchor_kg=Decimal(110), e1rm_kg=Decimal(100), increment=inc)
    for i, s in enumerate(TOP_BACKOFF[1:], start=1):
        assert from_executed_anchor(s, Decimal(110)) is (sem[i] != com[i])
        assert from_executed_anchor(s, None) is False
    assert from_executed_anchor({**TOP_BACKOFF[1], "load_kg": 80}, Decimal(110)) is False
    assert live.from_executed_anchor is from_executed_anchor


# 5. intensidade em lote, no dono (GET da sessao)
class _BulkConn:
    def __init__(self, rows):
        self.rows, self.executes = rows, []

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params):
        self.executes.append((sql, params))

    def fetchall(self):
        return self.rows


def test_intensidade_em_lote_uma_leitura_e_a_mesma_regra(monkeypatch):
    seguranca = {(5, 3): object()}
    chamadas = []

    def bulk(conn, pairs):
        chamadas.append(set(pairs))
        return seguranca

    monkeypatch.setattr(training_safety, "resolve_training_safety_bulk", bulk)
    monkeypatch.setattr(effective_intensity, "intensity_for_row", lambda row, safety: (row["id"], safety))
    rows = [
        {"id": i, "mapping_id": 5, "catalog_equipment_id": 3, "workout_plan_exercise_id": 1} for i in range(1, 6)
    ] + [{"id": 6, "mapping_id": None, "catalog_equipment_id": None, "workout_plan_exercise_id": None}]
    conn = _BulkConn(rows)
    out = effective_intensity.resolve_for_logged_exercises(conn, [1, 2, 3, 4, 5, 6, 7])
    assert len(conn.executes) == 1 and len(chamadas) == 1  # nao cresce com N
    sql, params = conn.executes[0]
    assert params == (1, 2, 3, 4, 5, 6, 7) and sql.count("%s") == 7
    assert out[1] == (1, seguranca[(5, 3)]) and out[6] == (6, None)
    assert out[7] is effective_intensity.UNKNOWN_INTENSITY  # linha ausente, como a leitura unitaria
    assert effective_intensity.resolve_for_logged_exercises(conn, []) == {}


# 6. briefing: item de forca com teto = a carga de deload da ficha
def test_briefing_item_de_forca_carga_de_deload_e_a_da_ficha(monkeypatch):
    item = {**_ficha_item(TETO, rpe_ceiling=None), "workout_plan_exercise_id": 9, "mapping_id": 1, "preferred_equipment_id": 2}
    item["prescription"] = {**item["prescription"], "training_goal": "strength"}
    monkeypatch.setattr(exercise_briefing.services, "get_workout_plan", lambda *a, **k: {"exercises": [item]})

    class Cur:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class Conn(Cur):
        def cursor(self):
            return Cur()

    monkeypatch.setattr(exercise_briefing, "transaction", lambda: Conn())
    for nome, valor in {
        "_canonical_exercise_id": None, "_catalog_row": None, "_muscles": [], "_equipment": None,
        "_gym_context": None, "_track": None, "_last_execution": None, "_performance": {},
    }.items():
        monkeypatch.setattr(exercise_briefing, nome, lambda *a, _v=valor, **k: _v)
    monkeypatch.setattr(exercise_briefing, "_deload", lambda *a: {"active": True})
    out = exercise_briefing.get_exercise_briefing(1, 9, None, type("I", (), {"user_id": 1})(), None)
    esperado = deload.deload_plan_item(item, _presc())["suggested_load_kg"]
    assert out["deload"]["prescription"]["load_kg"] == esperado == 30.0
