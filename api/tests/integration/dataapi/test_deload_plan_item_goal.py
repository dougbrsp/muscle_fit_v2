"""`deload_periods.session_plan_item_goal_safe` roda a consulta real: a sessao
liga ao item da ficha por `workout_plan_exercises.plan_id` (regressao: o join
usava a coluna inexistente `workout_plan_id` e a funcao sempre devolvia None)."""

from __future__ import annotations

import app.db as appdb
from app import deload_periods


def _seed(raw):
    with raw.cursor() as cur:
        cur.execute("INSERT INTO users (username, password_hash, role) VALUES ('dono_dl', 'x', 'admin')")
        user_id = cur.lastrowid
        cur.execute("INSERT INTO workout_plans (user_id, name) VALUES (%s, 'Ficha dl')", (user_id,))
        plan_id = cur.lastrowid
        cur.execute(
            "INSERT INTO workout_plan_exercises (plan_id, sequence, exercise_name, training_goal) "
            "VALUES (%s, 1, 'Supino reto', 'strength')",
            (plan_id,),
        )
        item_id = cur.lastrowid
        cur.execute(
            "INSERT INTO activities (user_id, local_date, name, activity_type, workout_plan_id) "
            "VALUES (%s, CURDATE(), 'Treino', 'Musculacao', %s)",
            (user_id, plan_id),
        )
        session_id = cur.lastrowid
    return user_id, session_id, item_id


def test_objetivo_do_item_da_ficha_da_sessao(raw, dataapi_db):
    user_id, session_id, item_id = _seed(raw)
    with appdb.transaction() as conn:
        with conn.cursor() as cur:
            assert deload_periods.session_plan_item_goal_safe(cur, user_id, session_id, item_id) == "strength"
            assert deload_periods.session_plan_item_goal_safe(cur, user_id, session_id, item_id + 999) is None
