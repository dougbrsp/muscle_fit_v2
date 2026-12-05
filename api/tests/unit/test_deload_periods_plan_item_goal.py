"""`session_plan_item_goal_safe`: a consulta junta a ficha por `wpe.plan_id`
(a coluna `workout_plan_id` nao existe em `workout_plan_exercises`)."""

from __future__ import annotations

from app import deload_periods


class _Cur:
    def __init__(self, row):
        self.row = row
        self.sql = None

    def execute(self, sql, params=None):
        self.sql = sql

    def fetchone(self):
        return self.row


def test_sql_junta_pela_coluna_plan_id():
    assert "wpe.plan_id = a.workout_plan_id" in deload_periods.SESSION_PLAN_ITEM_GOAL_SQL
    assert "wpe.workout_plan_id" not in deload_periods.SESSION_PLAN_ITEM_GOAL_SQL


def test_linha_existente_devolve_objetivo_resolvido():
    cur = _Cur({"training_goal": "strength", "prescription_json": None})
    assert deload_periods.session_plan_item_goal_safe(cur, 1, 2, 3) == "strength"
    frozen = _Cur({"training_goal": "strength", "prescription_json": {"training_goal": "hypertrophy"}})
    assert deload_periods.session_plan_item_goal_safe(frozen, 1, 2, 3) == "hypertrophy"


def test_sem_linha_devolve_none():
    assert deload_periods.session_plan_item_goal_safe(_Cur(None), 1, 2, 3) is None
