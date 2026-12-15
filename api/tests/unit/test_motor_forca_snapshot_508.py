"""Motor de forca (#508, entrega 4): `services._strength_rows_snapshots` (congelamento das series
previstas) e a prioridade dele no `_freeze_plan_prescriptions`.
Rodar: cd api && python -m pytest tests/unit/test_motor_forca_snapshot_508.py
"""

from __future__ import annotations

from datetime import datetime

from app import engine_decision_context, services
from app.domain.strength.set_plan import BASIS_ANCHOR, BASIS_E1RM, TYPE_BACK_OFF, TYPE_TOP_SET
from app.generation import mode_b

MAPPING, GYM, EQUIPMENT = 11, 5, 3
PLANO = [
    {"type": TYPE_TOP_SET, "load_pct": 100, "load_basis": BASIS_E1RM, "reps_min": 3, "reps_max": 3, "rpe": 9},
    {"type": TYPE_BACK_OFF, "load_pct": 90, "load_basis": BASIS_ANCHOR, "reps_min": 5, "reps_max": 5, "rpe": 9},
]


class _Cur:
    def __init__(self):
        self.sql = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.sql.append((sql, params))

    def fetchall(self):
        return [{"id": GYM, "equipment_id": EQUIPMENT}]


class _Conn:
    def __init__(self):
        self.cur = _Cur()

    def cursor(self):
        return self.cur


def _row(row_id=1, plan=PLANO, mapping=MAPPING):
    import json

    return {
        "workout_plan_exercise_id": row_id, "sequence": row_id, "exercise_name": "X", "mapping_id": mapping,
        "preferred_equipment_id": GYM, "sets_count": 2, "reps_target": "3", "rpe_target": "9",
        "set_plan_json": json.dumps(plan) if plan else None,
    }


def _snap(monkeypatch, rows, *, e1rm=None, teto=None):
    visto = {}

    def inputs(conn, uid, pairs):
        visto["pairs"] = list(pairs)
        return ({(MAPPING, EQUIPMENT): e1rm} if e1rm else {}), {EQUIPMENT: 2.5}

    monkeypatch.setattr(mode_b, "strength_load_inputs", inputs)
    monkeypatch.setattr(engine_decision_context, "read_pair_load_ceiling", lambda *a: teto)
    out = services._strength_rows_snapshots(
        _Conn(), rows, user_id=1, safety_by_row={}, source="plan_created", frozen_at=datetime(2026, 12, 15)
    )
    return out, visto


def test_com_e1rm_as_series_saem_do_dono(monkeypatch):
    out, visto = _snap(monkeypatch, [_row()], e1rm=100.0)
    assert [s["load_kg"] for s in out[1]["series"]] == [100.0, 90.0]
    # chave do e1RM = (mapping_id, equipment.id), a mesma da geracao (`mode_b`: `(mapping_id, equipment_id)`)
    assert visto["pairs"] == [(MAPPING, EQUIPMENT)]


def test_sem_e1rm_a_carga_prevista_e_none(monkeypatch):
    out, _ = _snap(monkeypatch, [_row()])
    assert [s["load_kg"] for s in out[1]["series"]] == [None, None]


def test_teto_de_carga_corta_a_serie(monkeypatch):
    out, _ = _snap(monkeypatch, [_row()], e1rm=100.0, teto=95)
    assert [s["load_kg"] for s in out[1]["series"]] == [95.0, 90.0]


def test_linha_sem_set_plan_fica_fora(monkeypatch):
    out, _ = _snap(monkeypatch, [_row(1), _row(2, plan=None)], e1rm=100.0)
    assert set(out) == {1}
    assert _snap(monkeypatch, [_row(2, plan=None)])[0] == {}


def test_forca_tem_prioridade_sobre_laboral_deterministic_e_manual(monkeypatch):
    from app.generation import freeze_mode_a, freeze_mode_b, plan_goal_stamp

    class Cur(_Cur):
        def fetchall(self):
            return [{"workout_plan_exercise_id": 1}]

    class Conn:
        def __init__(self):
            self.cur = Cur()

        def cursor(self):
            return self.cur

    monkeypatch.setattr(plan_goal_stamp, "stamp_plan_row_goals", lambda conn, plan_id, r: r)
    monkeypatch.setattr(services, "_safety_by_exercise_row", lambda conn, r: {})
    monkeypatch.setattr(freeze_mode_a, "freeze_mode_a", lambda *a, **k: None)
    monkeypatch.setattr(freeze_mode_b, "freeze_mode_b", lambda *a, **k: {1: {"engine_version": "DET", "warnings": [], "requires_user_choice": False}})
    monkeypatch.setattr(services, "_laboral_rows_snapshots", lambda *a, **k: {1: {"engine_version": "LAB", "warnings": [], "requires_user_choice": False}})
    monkeypatch.setattr(services, "_manual_rows_snapshots", lambda *a, **k: {1: {"engine_version": "MAN", "warnings": [], "requires_user_choice": False}})
    monkeypatch.setattr(services, "_strength_rows_snapshots", lambda *a, **k: {1: {"engine_version": "FORCA", "warnings": [], "requires_user_choice": False}})
    conn = Conn()
    services._freeze_plan_prescriptions(conn, 9, user_id=1, plan_type=None)
    gravados = [str(p) for sql, p in conn.cur.sql if sql.startswith("UPDATE")]
    assert gravados and "FORCA" in gravados[0] and "LAB" not in gravados[0] and "DET" not in gravados[0]
