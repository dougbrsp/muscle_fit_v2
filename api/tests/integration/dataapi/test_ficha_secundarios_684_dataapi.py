"""#684 contra MySQL real, nos DOIS backends: `get_workout_plan` devolve
`secondary_muscles` pela participacao muscular, resolvendo o id legado para o
canonico, sem gravar nada.
"""

from __future__ import annotations

import pytest

# Importado no topo de proposito: `use_dataapi` so troca o backend de modulos
# `app.*` JA importados (ver tests/support/dataapi_backend.py).
from app import services
from app.intelligence import muscle_contribution_resolver
from tests.support.isolamento_v3 import truncar

pytestmark = [pytest.mark.integration, pytest.mark.dataapi]

PUXADA = 42
PUXADA_LEGADA = 900


@pytest.fixture
def seed(raw, conceder_grupo):
    truncar(raw, extras=("user_access_groups",))
    with raw.cursor() as cur:
        cur.execute("INSERT INTO users (username, password_hash, role) VALUES ('aluno_684', 'x', 'regular')")
        user_id = cur.lastrowid
        conceder_grupo(cur, user_id, "regular")
        groups = []
        for name in ("Costas", "Bíceps", "Glúteos", "Antebraço"):
            cur.execute("INSERT INTO muscle_groups (name) VALUES (%s)", (name,))
            groups.append((cur.lastrowid, name))
        for exercise_id, active in ((PUXADA, 1), (PUXADA_LEGADA, 0)):
            cur.execute(
                "INSERT INTO exercise_catalog (id, name, is_active) VALUES (%s, %s, %s)",
                (exercise_id, f"Puxada {exercise_id}", active),
            )
        cur.execute(
            "INSERT INTO exercise_legacy_id_map (old_exercise_id, canonical_exercise_id) VALUES (%s, %s)",
            (PUXADA_LEGADA, PUXADA),
        )
        for (group_id, _), role, weight in zip(
            groups, ("PRIMARY", "SECONDARY", "SECONDARY", "STABILIZER"), (1.0, 0.4, 0.7, 0.25)
        ):
            cur.execute(
                "INSERT INTO exercise_muscle_contributions "
                "(exercise_id, muscle_group_id, role, stimulus_weight, fatigue_weight, is_active) "
                "VALUES (%s, %s, %s, %s, %s, 1)",
                (PUXADA, group_id, role, weight, weight),
            )
        cur.execute("INSERT INTO workout_plans (user_id, name, status) VALUES (%s, 'Ficha 684', 'planned')", (user_id,))
        plan_id = cur.lastrowid
        for sequence, mapping_id in ((1, PUXADA), (2, PUXADA_LEGADA), (3, None)):
            cur.execute(
                "INSERT INTO workout_plan_exercises (plan_id, sequence, exercise_name, mapping_id, sets_count) "
                "VALUES (%s, %s, 'Puxada', %s, 3)",
                (plan_id, sequence, mapping_id),
            )
    raw.commit()
    return {"user_id": user_id, "plan_id": plan_id, "groups": [name for _, name in groups]}


def test_ficha_entrega_os_secundarios_da_participacao(db_backend, seed):
    plan = services.get_workout_plan(seed["plan_id"], user_id=seed["user_id"])
    by_sequence = {ex["sequence"]: ex for ex in plan["exercises"]}
    esperado = [seed["groups"][2], seed["groups"][1]]

    assert by_sequence[1]["secondary_muscles"] == esperado
    assert by_sequence[2]["secondary_muscles"] == esperado
    assert by_sequence[3]["secondary_muscles"] == []
    assert all(ex["muscle_secondary"] is None for ex in plan["exercises"])


def test_falha_na_participacao_usa_o_gravado_e_mantem_a_conexao(db_backend, seed, raw, monkeypatch):
    with raw.cursor() as cur:
        cur.execute("UPDATE workout_plan_exercises SET muscle_secondary = 'Antebraço' WHERE plan_id = %s", (seed["plan_id"],))
    raw.commit()

    def _leitura_quebrada(cursor, mapping_ids, group_names=None):
        cursor.execute("SELECT coluna_inexistente FROM exercise_muscle_contributions")

    apos_a_falha = []
    original = services._suppress_incoherent_equipment_pairs

    def _consulta_e_segue(conn, exercises, **kwargs):
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS total FROM workout_plan_exercises WHERE plan_id = %s", (seed["plan_id"],))
            apos_a_falha.append(cur.fetchone()["total"])
        original(conn, exercises, **kwargs)

    monkeypatch.setattr(muscle_contribution_resolver, "resolve_muscle_contributions_with_cursor", _leitura_quebrada)
    monkeypatch.setattr(services, "_suppress_incoherent_equipment_pairs", _consulta_e_segue)

    plan = services.get_workout_plan(seed["plan_id"], user_id=seed["user_id"])

    assert [ex["secondary_muscles"] for ex in plan["exercises"]] == [["Antebraço"]] * 3
    assert apos_a_falha == [3]
