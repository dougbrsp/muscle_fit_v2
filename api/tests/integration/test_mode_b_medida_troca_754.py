"""#754 ponta a ponta: o substituto é por tempo e a ficha salva sai em
segundos, com o alvo da última execução por tempo do usuário."""

from __future__ import annotations

import pytest

from app.domain.deload import DeloadSource
from app.domain.set_measures import SetMeasure
from tests.integration.test_m6_substituicao_exercicio_mesmo_grupo import (  # noqa: F401 - fixtures
    _flags,
    _generate,
    _item,
    _save,
    _sem_rede,
    _template,
    academia,
)


@pytest.fixture(autouse=True)
def _limpeza(db_conn, catalog):
    yield
    with db_conn.cursor() as cur:
        mine = "SELECT id FROM activities WHERE user_id = %s"
        rows = f"SELECT id FROM exercises WHERE activity_id IN ({mine})"
        cur.execute(f"DELETE FROM exercise_sets WHERE exercise_id IN ({rows})", (catalog.user_id,))
        cur.execute(f"DELETE FROM exercises WHERE activity_id IN ({mine})", (catalog.user_id,))
        cur.execute("DELETE FROM activities WHERE user_id = %s", (catalog.user_id,))
        # o `catalog` seguinte não limpa estas, e os ids de `equipment` são reaproveitados
        for table in (
            "workout_plans",
            "workout_plan_templates",
            "equipment_technique_compatibility",
            "progression_decisions",
            "progression_tracks",
            "progression_group_states",
        ):
            cur.execute(f"DELETE FROM {table}")
        cur.execute("UPDATE exercise_catalog SET default_measure = NULL")
    db_conn.commit()


def _execucao(cur, catalog, local_date, segundos, deload_source=None):
    cur.execute(
        "INSERT INTO activities (user_id, local_date, name, session_status, deload_source) "
        "VALUES (%s, %s, 'Treino', 'done', %s)",
        (catalog.user_id, local_date, deload_source),
    )
    cur.execute(
        "INSERT INTO exercises (activity_id, sequence, original_name, mapping_id) VALUES (%s, 1, 'Supino', %s)",
        (cur.lastrowid, catalog.exercises["Supino reto"]),
    )
    exercise_row = cur.lastrowid
    for number, value in enumerate(segundos, start=1):
        cur.execute(
            "INSERT INTO exercise_sets (exercise_id, set_number, measure, duration_seconds) VALUES (%s, %s, %s, %s)",
            (exercise_row, number, SetMeasure.DURATION.value, value),
        )


@pytest.mark.parametrize(
    ("historico", "alvo"),
    [
        ([("2026-12-01", [90, 90]), ("2026-12-20", [50, 40])], 40),
        # a sessão de deload, mais recente, não é a última execução
        ([("2026-12-20", [50, 40]), ("2026-12-27", [20, 20], DeloadSource.MANUAL.value)], 40),
        ([], None),
    ],
)
def test_substituto_por_tempo(db_conn, catalog, academia, historico, alvo):  # noqa: F811
    with db_conn.cursor() as cur:
        cur.execute(
            "UPDATE exercise_catalog SET default_measure = %s WHERE id = %s",
            (SetMeasure.DURATION.value, catalog.exercises["Supino reto"]),
        )
        # sem a marca, o drop-set recusa o substituto e não há troca
        cur.execute(
            "INSERT INTO equipment_technique_compatibility (equipment_id, technique_code, is_compatible) "
            "VALUES (%s, 'drop_set', 1)",
            (catalog.equipment["Banco reto"],),
        )
        for execucao in historico:
            _execucao(cur, catalog, *execucao)
    db_conn.commit()
    template, slot = _template(db_conn, catalog, [_item(catalog, reps_target="10-12", advanced_technique="drop_set")])

    row = _save(_generate(template, slot, catalog), catalog, template["id"])["exercises"][0]

    assert row["mapping_id"] == catalog.exercises["Supino reto"]
    assert row["measure"] == SetMeasure.DURATION.value
    assert row["duration_seconds_target"] == alvo
    assert row["reps_target"] is None
    snapshot = row["prescription"]
    assert snapshot["measure"] == SetMeasure.DURATION.value
    assert snapshot["reps_target"] is None and snapshot["suggested_reps"] is None
    assert snapshot["advanced_technique"] is None
