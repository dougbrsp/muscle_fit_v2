"""Leitura da medida do exercício que entrou na troca (#754,
`generation/exercise_measure.py`), com cursor fake."""

from __future__ import annotations

from app.domain.deload import sql_not_deload
from app.domain.form_practice import sql_counts_for_progression
from app.domain.session_status import SESSION_STATUS_DONE
from app.domain.set_measures import SetMeasure
from app.generation import exercise_measure


class _Conn:
    def __init__(self, *results):
        self.results, self.queries = list(results), []

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, sql, params=()):
        self.queries.append((sql, params))

    def fetchall(self):
        return self.results.pop(0)


def test_sem_troca_nao_consulta():
    conn = _Conn()
    assert exercise_measure.load_entered_measures(conn, 1, []) == {}
    assert conn.queries == []


def test_exercicio_de_reps_nao_le_historico():
    conn = _Conn([{"id": 5, "default_measure": None}])
    assert exercise_measure.load_entered_measures(conn, 1, [5]) == {5: (None, [])}
    assert len(conn.queries) == 1


def test_historico_so_dos_exercicios_por_tempo():
    duration = SetMeasure.DURATION.value
    conn = _Conn(
        [{"id": 5, "default_measure": None}, {"id": 8, "default_measure": duration}],
        [{"exercise_id": 8, "duration_seconds": 40}, {"exercise_id": 8, "duration_seconds": 60}],
    )
    assert exercise_measure.load_entered_measures(conn, 7, [8, 5, 8]) == {
        5: (None, []),
        8: (duration, [40, 60]),
    }
    sql, params = conn.queries[1]
    assert params[0] == 7 and params[1] == duration and params[-1] == 8 and 5 not in params[4:]
    assert sql.count("%s") == len(params)
    # as exclusões do dono da sessão anterior e a ordem dele
    assert sql_not_deload("a") in sql and sql_counts_for_progression("e") in sql
    assert f"a.session_status = '{SESSION_STATUS_DONE}'" in sql
    assert "ORDER BY a.local_date DESC, a.id DESC" in sql
