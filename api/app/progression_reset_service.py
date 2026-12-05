"""Reiniciar a progressao de um exercicio (issue #421, ADR 0056).

`POST /exercises/{exercise_id}/progression-reset`. Em duas transacoes:

Etapa 1 (uma transacao, confirmada antes da etapa 2):
1. canonico por `equipment_pair.canonical_exercise_ids`; fora do catalogo = 404;
2. treino em andamento (`session_status = 'in_progress'`) com o canonico lancado
   ou planejado na ficha da sessao = 409;
3. INSERT do reinicio com `reset_at = time_windows.user_now(fuso do usuario)`;
4. DELETE das `progression_tracks` do canonico e dos ids legados (as decisoes
   caem em cascata pela FK `track_id`, migracao 036).

Etapa 2 (transacao NOVA, so depois do commit da 1): recongela as linhas do exercicio
nas fichas `planned` de hoje (fuso do usuario) em diante: `load_target = NULL` +
`services._freeze_plan_prescriptions` restrito as linhas + `sync_load_target_from_frozen_suggestion`,
a mesma sequencia da troca de equipamento (M8). Sem isso a ficha seguiria sugerindo a carga
congelada da trilha apagada. Depois do commit porque o congelamento tem leitores com conexao
propria (`list_exercise_logs` abre `transaction()`), que nao veriam o INSERT ainda nao
confirmado e recongelariam a carga antiga.
Se a etapa 2 falhar, o reinicio continua aplicado: `logger.exception`, a etapa 2 inteira
sofre rollback (`refrozen_plans = 0`) e a resposta 200 traz `refreeze_failed: true` para o
front avisar. Sem retentativa: reabrir a ficha ou o refresh existente recongela.
Custo: proporcional as linhas planejadas do exercicio (medido 05/12: 1 ficha).

Sem reavaliacao sincrona (~525 comandos SQL pela Data API arriscam o limite de 29 s):
sem trilha a sugestao fica "sem referencia" e a proxima execucao valida cria a base
nova pelo `on_session_finish`; `rebuild_for_user` ja respeita o corte.

A regra "a execucao ficou antes do reinicio" e do dono
`domain/progression_reset.py`; aqui so se grava a linha (pelo SQL do dono, `sql_insert_reset`).
"""

from __future__ import annotations

import json
import logging
from time import monotonic
from typing import Any

from . import progression_state, services
from .domain import prescription as prescription_domain
from .db import transaction
from .domain.equipment_pair import canonical_exercise_ids
from .domain.progression_reset import sql_insert_reset
from .intelligence.dashboard.time_windows import user_now, user_timezone
from .workout_plan_edit_rules import PLANNED_PLAN_STATUS

logger = logging.getLogger(__name__)

ACTIVE_WORKOUT_MESSAGE = "Finalize o treino em andamento para reiniciar a progressão deste exercício."

# Gravado por `POST /workout-sessions/start` (workout_sessions.py); NULL e sessao legada, nao em andamento.
_SESSION_STATUS_IN_PROGRESS = "in_progress"


class ActiveWorkoutError(RuntimeError):
    """Ha treino em andamento com o exercicio: o reinicio espera ele terminar."""


def _exercise_ids(cur: Any, canonical: int) -> list[int]:
    """Canonico + ids legados que apontam para ele (`exercise_legacy_id_map`)."""
    cur.execute(
        "SELECT old_exercise_id FROM exercise_legacy_id_map WHERE canonical_exercise_id = %s",
        (canonical,),
    )
    return sorted({canonical, *(int(row["old_exercise_id"]) for row in cur.fetchall() or [])})


def _sessions_with(
    cur: Any, user_id: int, ids: list[int], status: str, columns: str
) -> list[dict[str, Any]]:
    """Sessoes do usuario no `status` com alguma linha do exercicio, mais antiga primeiro. Exercicio da linha = `COALESCE(e.mapping_id, wpe.mapping_id)`, como no dono."""
    marks = ", ".join(["%s"] * len(ids))
    cur.execute(
        f"SELECT {columns} FROM activities a "
        "JOIN exercises e ON e.activity_id = a.id "
        "LEFT JOIN workout_plan_exercises wpe ON wpe.id = e.workout_plan_exercise_id "
        f"WHERE a.user_id = %s AND a.session_status = %s AND COALESCE(e.mapping_id, wpe.mapping_id) IN ({marks}) "
        "ORDER BY a.local_date, a.started_at, a.id LIMIT 1",
        (user_id, status, *ids),
    )
    return cur.fetchall() or []


def _planned_in_progress(cur: Any, user_id: int, ids: list[int]) -> bool:
    """Exercicio PLANEJADO na ficha da sessao em andamento (ainda sem linha em `exercises`)."""
    marks = ", ".join(["%s"] * len(ids))
    cur.execute(
        "SELECT a.id FROM activities a "
        "JOIN workout_plan_exercises wpe ON wpe.plan_id = a.workout_plan_id "
        f"WHERE a.user_id = %s AND a.session_status = %s AND wpe.mapping_id IN ({marks}) LIMIT 1",
        (user_id, _SESSION_STATUS_IN_PROGRESS, *ids),
    )
    return bool(cur.fetchall())


def _refreeze_planned_rows(conn: Any, user_id: int, ids: list[int], today: Any) -> int:
    """Recongela as linhas do exercicio nas fichas planejadas de `today` em diante; devolve quantas fichas."""
    marks = ", ".join(["%s"] * len(ids))
    with conn.cursor() as cur:
        cur.execute(
            "SELECT wp.id AS plan_id, wp.plan_type, wpe.id AS row_id FROM workout_plans wp "
            "JOIN workout_plan_exercises wpe ON wpe.plan_id = wp.id "
            f"WHERE wp.user_id = %s AND wp.status = %s AND wp.plan_date >= %s AND wpe.mapping_id IN ({marks}) "
            "ORDER BY wp.id, wpe.id",
            (user_id, PLANNED_PLAN_STATUS, today, *ids),
        )
        rows = cur.fetchall() or []
    plans: dict[int, tuple[Any, list[int]]] = {}
    for row in rows:
        plans.setdefault(int(row["plan_id"]), (row.get("plan_type"), []))[1].append(int(row["row_id"]))
    for plan_id, (plan_type, row_ids) in plans.items():
        marks = ", ".join(["%s"] * len(row_ids))
        with conn.cursor() as cur:
            # a carga escrita na linha veio da trilha apagada: sai antes de recongelar (como no M8)
            cur.execute(f"UPDATE workout_plan_exercises SET load_target = NULL WHERE id IN ({marks})", tuple(row_ids))
        services._freeze_plan_prescriptions(
            conn,
            plan_id,
            user_id=user_id,
            plan_type=plan_type,
            exercise_ids=row_ids,
            source=prescription_domain.SOURCE_REFRESH,
        )
        for row_id in row_ids:
            services.sync_load_target_from_frozen_suggestion(conn, row_id)
    return len(plans)


def reset_progression(exercise_id: int, *, user_id: int) -> dict[str, Any] | None:
    """Reinicia a progressao do exercicio canonico do usuario. `None` = exercicio
    fora do catalogo (404); `ActiveWorkoutError` = treino em andamento (409)."""
    owner = int(user_id)
    started = monotonic()
    with transaction() as conn:
        with conn.cursor() as cur:
            canonical = canonical_exercise_ids(cur, [exercise_id]).get(int(exercise_id))
            if canonical is None:
                return None
            cur.execute("SELECT id FROM exercise_catalog WHERE id = %s", (canonical,))
            if not cur.fetchone():
                return None
            ids = _exercise_ids(cur, canonical)
            if _sessions_with(cur, owner, ids, _SESSION_STATUS_IN_PROGRESS, "a.id") or _planned_in_progress(
                cur, owner, ids
            ):
                raise ActiveWorkoutError(ACTIVE_WORKOUT_MESSAGE)

            reset_at = user_now(user_timezone(conn, owner)).replace(microsecond=0)
            cur.execute(sql_insert_reset(), (owner, canonical, reset_at))
            marks = ", ".join(["%s"] * len(ids))
            cur.execute(
                f"DELETE FROM {progression_state.TRACKS_TABLE} WHERE user_id = %s AND exercise_id IN ({marks})",
                (owner, *ids),
            )
            removed_tracks = max(0, int(cur.rowcount))  # Data API: numberOfRecordsUpdated

    # Etapa 2 so depois do commit: leitores com conexao propria ja enxergam o reinicio.
    refrozen_plans, refreeze_failed = 0, False
    try:
        with transaction() as conn:
            refrozen_plans = _refreeze_planned_rows(conn, owner, ids, reset_at.date())
    except Exception:
        refrozen_plans, refreeze_failed = 0, True  # rollback da etapa 2 inteira; o reinicio fica
        logger.exception("Reinicio da progressao aplicado, mas o recongelamento falhou (user_id=%s, exercise_id=%s)", owner, canonical)

    duration_ms = round((monotonic() - started) * 1000)
    logger.info(
        json.dumps(
            {
                "event": "progression.reset",
                "user_id": owner,
                "exercise_id": canonical,
                "removed_tracks": removed_tracks,
                "refrozen_plans": refrozen_plans,
                "refreeze_failed": refreeze_failed,
                "duration_ms": duration_ms,
            },
            ensure_ascii=False,
        )
    )
    return {
        "exercise_id": canonical,
        "reset_at": reset_at,
        "removed_tracks": removed_tracks,
        "refrozen_plans": refrozen_plans,
        "refreeze_failed": refreeze_failed,
    }


__all__ = ["ACTIVE_WORKOUT_MESSAGE", "ActiveWorkoutError", "reset_progression"]
