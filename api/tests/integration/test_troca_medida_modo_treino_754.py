"""#754, botão "Trocar": `item_measure` com as consultas reais (item da ficha do
usuário, medida do catálogo e última execução por tempo)."""

from __future__ import annotations

import json

import pytest

from app import services
from app.domain.prescription_service import LOAD_SOURCE_KEEP_TIMED
from app.domain.set_measures import SetMeasure, duration_target_from_last_execution

SEGUNDOS = [50, 40]
PESO = 22.5


@pytest.fixture(autouse=True)
def _limpeza(db_conn, catalog):
    yield
    with db_conn.cursor() as cur:
        mine = "SELECT id FROM activities WHERE user_id = %s"
        rows = f"SELECT id FROM exercises WHERE activity_id IN ({mine})"
        cur.execute(f"DELETE FROM exercise_sets WHERE exercise_id IN ({rows})", (catalog.user_id,))
        cur.execute(f"DELETE FROM exercises WHERE activity_id IN ({mine})", (catalog.user_id,))
        cur.execute("DELETE FROM activities WHERE user_id = %s", (catalog.user_id,))
        # o `catalog` seguinte não limpa estas
        for table in ("workout_plans", "progression_decisions", "progression_tracks", "progression_group_states"):
            cur.execute(f"DELETE FROM {table}")
        cur.execute("UPDATE exercise_catalog SET default_measure = NULL")
    db_conn.commit()


def test_item_measure_na_troca(db_conn, catalog):
    original = catalog.exercises["Supino reto"]
    novo = catalog.exercises["Crucifixo"]  # servido pela "Polia"
    with db_conn.cursor() as cur:
        cur.execute("INSERT INTO users (username, password_hash, role) VALUES ('outro_754', 'x', 'admin')")
        outro = cur.lastrowid
        cur.execute(
            "UPDATE exercise_catalog SET default_measure = %s WHERE id = %s", (SetMeasure.DURATION.value, novo)
        )
        cur.execute("INSERT INTO workout_plans (user_id, name) VALUES (%s, 'Ficha 754')", (catalog.user_id,))
        plan_id = cur.lastrowid
        cur.execute(
            "INSERT INTO workout_plan_exercises (plan_id, sequence, exercise_name, mapping_id, prescription_json) "
            "VALUES (%s, 1, 'Supino reto', %s, %s)",
            (plan_id, original, json.dumps({"reps_target": "8-12"})),
        )
        item_id = cur.lastrowid
        cur.execute(
            "INSERT INTO activities (user_id, local_date, name, session_status) "
            "VALUES (%s, '2026-12-20', 'Treino', 'done')",
            (catalog.user_id,),
        )
        cur.execute(
            "INSERT INTO exercises (activity_id, sequence, original_name, mapping_id) VALUES (%s, 1, 'Novo', %s)",
            (cur.lastrowid, novo),
        )
        exercise_row = cur.lastrowid
        # aparelho do exercício que entra (o `catalog` apaga gym_equipment)
        cur.execute(
            "INSERT INTO gym_equipment (gym_id, mapping_id, equipment_id) VALUES (%s, %s, %s)",
            (catalog.gym_id, novo, catalog.equipment["Polia"]),
        )
        aparelho = cur.lastrowid
        cur.execute("UPDATE exercises SET equipment_id = %s WHERE id = %s", (aparelho, exercise_row))
        cur.execute(
            "INSERT INTO workout_plan_exercises (plan_id, sequence, exercise_name, mapping_id, measure) "
            "VALUES (%s, 2, 'Novo', %s, %s)",
            (plan_id, novo, SetMeasure.DURATION.value),
        )
        item_por_tempo = cur.lastrowid
        for number, seconds in enumerate(SEGUNDOS, start=1):
            cur.execute(
                "INSERT INTO exercise_sets (exercise_id, set_number, measure, duration_seconds) "
                "VALUES (%s, %s, %s, %s)",
                (exercise_row, number, SetMeasure.DURATION.value, seconds),
            )
    db_conn.commit()

    def sugestao(mapping_id, user_id=catalog.user_id, item=item_id):
        return services.suggested_progression_for_mapping(
            mapping_id, user_id=user_id, workout_plan_exercise_id=item, gym_equipment_id=aparelho
        )

    assert sugestao(novo)["item_measure"] == {
        "measure": SetMeasure.DURATION.value,
        "duration_seconds_target": duration_target_from_last_execution(SEGUNDOS),
        "time_window_seconds": None,
    }
    assert sugestao(novo)["reps_target"] == ""
    assert sugestao(novo)["suggested_reps"] is None
    assert sugestao(original)["item_measure"] is None
    assert "item_measure" not in sugestao(novo, user_id=outro)

    # série por tempo sem peso: carga vazia
    for item in (item_id, item_por_tempo):
        sem_peso = sugestao(novo, item=item)
        assert sem_peso.get("suggested_load_kg") is None and sem_peso["load_target"] == ""

    with db_conn.cursor() as cur:
        cur.execute("UPDATE exercise_sets SET weight_kg = %s WHERE exercise_id = %s", (PESO, exercise_row))
    db_conn.commit()
    # troca de exercício e troca só de aparelho num item por tempo: a carga da série por tempo
    for item in (item_id, item_por_tempo):
        com_peso = sugestao(novo, item=item)
        assert com_peso["load_source"] == LOAD_SOURCE_KEEP_TIMED
        assert com_peso["suggested_load_kg"] == PESO
        assert com_peso["reps_target"] == "" and com_peso["suggested_reps"] is None
    assert sugestao(novo, item=item_por_tempo)["item_measure"] is None
