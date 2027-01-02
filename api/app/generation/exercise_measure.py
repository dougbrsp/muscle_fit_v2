"""Leitura da medida do exercício que entrou numa troca (#754): na geração e no
botão "Trocar" do Modo Treino.

Só I/O: a regra é de `domain/set_measures.item_for_entered_exercise`."""

from __future__ import annotations

import logging
from typing import Any, Iterable

from ..domain.deload import sql_not_deload
from ..domain.effective_intensity import frozen_snapshot
from ..domain.form_practice import sql_counts_for_progression
from ..domain.session_status import SESSION_STATUS_DONE
from ..domain.set_measures import (
    DURATION_SECONDS_MAX,
    DURATION_SECONDS_MIN,
    SetMeasure,
    normalize_measure,
    planned_item_source,
    swapped_item_measure,
)
from ..set_types import sql_is_working, sql_set_confirmed

logger = logging.getLogger(__name__)

_SWAPPED_ITEM_SQL = """
SELECT COALESCE(elm.canonical_exercise_id, wpe.mapping_id) AS item_exercise_id,
       wpe.measure, wpe.duration_seconds_target, wpe.time_window_seconds, wpe.prescription_json
FROM workout_plan_exercises wpe
JOIN workout_plans wp ON wp.id = wpe.plan_id
LEFT JOIN exercise_legacy_id_map elm ON elm.old_exercise_id = wpe.mapping_id
WHERE wpe.id = %s AND wp.user_id = %s
"""

_CANONICAL = "COALESCE(elm.canonical_exercise_id, e.mapping_id, wpe.mapping_id)"


def load_entered_measures(
    conn: Any, user_id: int, exercise_ids: Iterable[int]
) -> dict[int, tuple[Any, list[Any]]]:
    """`exercise_id` -> (`default_measure` do catálogo, segundos das séries de
    trabalho por tempo da última sessão concluída do usuário, em qualquer
    máquina). Sem ids, nenhum SELECT; o histórico só é lido para os exercícios
    por tempo."""
    ids = sorted({int(value) for value in exercise_ids})
    if not ids:
        return {}
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT id, default_measure FROM exercise_catalog WHERE id IN ({', '.join(['%s'] * len(ids))})",
            tuple(ids),
        )
        measures = {int(row["id"]): row.get("default_measure") for row in cur.fetchall() or []}
        seconds: dict[int, list[Any]] = {}
        timed = [i for i in ids if normalize_measure(measures.get(i)) is SetMeasure.DURATION]
        if timed:
            # Objetivo de treino nao filtra (alvo em segundos nao e carga); o reinicio vem no predicado do dono.
            cur.execute(
                f"""
                SELECT exercise_id, duration_seconds FROM (
                    SELECT {_CANONICAL} AS exercise_id, es.duration_seconds,
                           DENSE_RANK() OVER (
                               PARTITION BY {_CANONICAL}
                               ORDER BY a.local_date DESC, a.id DESC
                           ) AS recency
                    FROM activities a
                    JOIN exercises e ON e.activity_id = a.id
                    LEFT JOIN workout_plan_exercises wpe ON wpe.id = e.workout_plan_exercise_id
                    LEFT JOIN exercise_legacy_id_map elm
                           ON elm.old_exercise_id = COALESCE(e.mapping_id, wpe.mapping_id)
                    JOIN exercise_sets es ON es.exercise_id = e.id
                    WHERE a.user_id = %s AND a.session_status = '{SESSION_STATUS_DONE}'
                      AND {sql_not_deload('a')} AND {sql_counts_for_progression('e')}
                      AND es.measure = %s AND es.duration_seconds BETWEEN %s AND %s
                      AND {sql_is_working('es.set_type')} AND {sql_set_confirmed('es.reps_pending')}
                      AND {_CANONICAL} IN ({', '.join(['%s'] * len(timed))})
                ) ranked
                WHERE recency = 1
                """,
                (int(user_id), SetMeasure.DURATION.value, DURATION_SECONDS_MIN, DURATION_SECONDS_MAX, *timed),
            )
            for row in cur.fetchall() or []:
                seconds.setdefault(int(row["exercise_id"]), []).append(row["duration_seconds"])
    return {i: (measures.get(i), seconds.get(i, [])) for i in ids}


def load_swapped_item_measure(
    conn: Any, user_id: int, workout_plan_exercise_id: int, exercise_id: int
) -> tuple[dict[str, Any], Any]:
    """(chave `item_measure` para juntar à resposta, medida efetiva da linha).

    Chave: objeto = medida do exercício canônico `exercise_id` no lugar do item
    da ficha do usuário; None = a do item (mesmo exercício ou item sem
    exercício), e a medida efetiva é a do próprio item. Sem a chave e sem medida
    = não deu para saber (item inexistente ou de outro usuário, ou falha na
    leitura; a sugestão de carga não cai por causa da medida)."""
    try:
        with conn.cursor() as cur:
            cur.execute(_SWAPPED_ITEM_SQL, (int(workout_plan_exercise_id), int(user_id)))
            line = cur.fetchone()
        if not line:
            return {}, None
        original = line.get("item_exercise_id")
        frozen = frozen_snapshot(line.get("prescription_json"))
        if original is None or int(original) == int(exercise_id):
            return {"item_measure": None}, planned_item_source(line, frozen).get("measure")
        entered = load_entered_measures(conn, user_id, [exercise_id])[int(exercise_id)]
        swapped = swapped_item_measure(line, frozen, *entered)
        return {"item_measure": swapped}, swapped["measure"]
    except Exception:  # noqa: BLE001 - contexto opcional da troca
        logger.exception("set_measures.swapped_item_read_failed")
        return {}, None
