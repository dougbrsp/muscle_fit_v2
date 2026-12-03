"""#417 lote 3: leituras do treino ao vivo (`GET /workout-sessions/active` e `/{id}`).

So leem o gravado, so do dono; nenhuma regra nova.
"""

from __future__ import annotations

import datetime as _dt
from decimal import Decimal

import pytest
from fastapi import HTTPException

from app import workout_sessions
from app.access import EffectivePermissions
from app.security import Identity
from tests.support.fake_db import NullContext, fake_transaction

IDENTITY = Identity(user_id=7, role="regular", source="session")

SESSION_ROW = {
    "id": 55,
    "external_id": "live-55",
    "session_status": "in_progress",
    "started_at": _dt.datetime(2026, 12, 3, 18, 0),
    "ended_at": None,
    "local_date": _dt.date(2026, 12, 3),
    "workout_plan_id": 9,
    "name": "Treino A",
    "deload_source": None,
}
EXERCISE_ROWS = [
    {"id": 1, "client_key": "ex-1", "original_name": "Supino", "mapping_id": 4, "equipment_id": 2,
     "sequence": 1, "form_practice": 0},
    {"id": 2, "client_key": None, "original_name": "Crucifixo", "mapping_id": None, "equipment_id": None,
     "sequence": 2, "form_practice": 1},
]
SET_ROWS = [
    {"exercise_id": 1, "set_number": 1, "set_type": "working", "reps": 10, "weight_kg": Decimal("80.00"),
     "rpe": Decimal("8.50"), "reps_left": None, "reps_right": None, "rpe_left": None, "rpe_right": None,
     "measure": "reps", "duration_seconds": None, "client_key": "s-1", "technique_code": None,
     "anchor_set_number": None},
    {"exercise_id": 1, "set_number": 2, "set_type": "working", "reps": 8, "weight_kg": Decimal("80.00"),
     "rpe": Decimal("9.00"), "reps_left": 8, "reps_right": 9, "rpe_left": Decimal("9.00"),
     "rpe_right": Decimal("8.00"), "measure": "reps", "duration_seconds": None, "client_key": None,
     "technique_code": "drop_set", "anchor_set_number": 1},
]


class _Cursor(NullContext):
    def __init__(self, session=None, exercises=(), sets=()):
        self.session, self.exercises, self.sets = session, list(exercises), list(sets)
        self.executed: list[tuple[str, tuple]] = []
        self._rows: list = []

    def execute(self, sql, params=()):
        self.executed.append((sql, params))
        if "FROM activities a" in sql:
            self._rows = [self.session] if self.session else []
        elif "FROM exercise_sets" in sql:
            self._rows = self.sets
        elif "FROM exercises" in sql:
            self._rows = self.exercises
        else:
            self._rows = []

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


def _usar(monkeypatch, cur):
    monkeypatch.setattr(workout_sessions, "transaction", fake_transaction(cur))


def test_ativa_devolve_a_sessao_in_progress_do_usuario(monkeypatch):
    cur = _Cursor(session=SESSION_ROW)
    _usar(monkeypatch, cur)
    out = workout_sessions.get_active_session(identity=IDENTITY)["session"]
    assert out["id"] == 55 and out["session_status"] == "in_progress"
    assert out["started_at"] == "2026-12-03T18:00:00" and out["ended_at"] is None
    assert out["local_date"] == "2026-12-03" and out["workout_plan_id"] == 9
    assert out["deload"]["active"] is False and "exercises" not in out
    sql, params = cur.executed[0]
    assert "a.user_id = %s" in sql and "in_progress" in sql and params == (7,)


def test_ativa_sem_sessao_devolve_null(monkeypatch):
    _usar(monkeypatch, _Cursor())
    assert workout_sessions.get_active_session(identity=IDENTITY) == {"session": None}


def test_detalhe_traz_exercicios_e_series(monkeypatch):
    cur = _Cursor(session=SESSION_ROW, exercises=EXERCISE_ROWS, sets=SET_ROWS)
    _usar(monkeypatch, cur)
    out = workout_sessions.get_session_detail(55, identity=IDENTITY)
    assert out["id"] == 55 and out["name"] == "Treino A" and out["external_id"] == "live-55"
    assert [e["id"] for e in out["exercises"]] == [1, 2]
    primeiro, segundo = out["exercises"]
    assert primeiro["client_key"] == "ex-1" and primeiro["mapping_id"] == 4 and primeiro["equipment_id"] == 2
    assert segundo["sets"] == []
    s1, s2 = primeiro["sets"]
    assert s1["weight_kg"] == 80.0 and s1["rpe"] == 8.5 and s1["client_key"] == "s-1"
    assert s2["technique_code"] == "drop_set" and s2["anchor_set_number"] == 1
    assert (s2["reps_left"], s2["reps_right"], s2["rpe_left"], s2["rpe_right"]) == (8, 9, 9.0, 8.0)
    assert cur.executed[0][1] == (7, 55)


def test_detalhe_de_sessao_alheia_e_404(monkeypatch):
    _usar(monkeypatch, _Cursor())
    with pytest.raises(HTTPException) as erro:
        workout_sessions.get_session_detail(55, identity=IDENTITY)
    assert erro.value.status_code == 404


@pytest.mark.parametrize("rota", ["/workout-sessions/active", "/workout-sessions/{session_id}"])
def test_sem_permissao_modo_treino_ver_e_negado(monkeypatch, rota):
    from app.access import deps

    route = next(r for r in workout_sessions.router.routes if r.path == rota and "GET" in r.methods)
    guards = [d.call for d in route.dependant.dependencies if deps.permission_of(d.call)]
    assert [deps.permission_of(g) for g in guards] == [("treino.modo_treino", "ver")]
    monkeypatch.setattr(deps, "permissions_for_request", lambda request, identity: EffectivePermissions())
    with pytest.raises(HTTPException) as erro:
        guards[0](request=object(), identity=IDENTITY)
    assert erro.value.status_code == 403


def test_ativa_e_declarada_antes_da_rota_com_id():
    paths = [r.path for r in workout_sessions.router.routes if "GET" in getattr(r, "methods", ())]
    assert paths.index("/workout-sessions/active") < paths.index("/workout-sessions/{session_id}")
