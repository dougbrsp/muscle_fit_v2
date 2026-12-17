"""Reinicio da progressao nos leitores (#421): teste POSITIVO.

Cada SQL leitor e renderizado e precisa conter o fragmento do dono
(`progression_reset.sql_excluded_by_reset`) com o alias certo: os 10 herdeiros
via predicado-dono `form_practice.sql_counts_for_progression`, e os leitores
Python que projetam a coluna `progression_reset`.
"""

from __future__ import annotations

import contextlib
import datetime as _dt
import inspect

from app import analytics, services
from app.domain import training_history as th
from app.domain.progression_reset import PROGRESSION_RESET_COLUMN, sql_excluded_by_reset
from app.intelligence import progression_service as prog
from app.intelligence import volume_service as vs
from app.intelligence.dashboard import exposure_service, session_records, strength_panel

PROJECAO = f"{sql_excluded_by_reset('e')} AS {PROGRESSION_RESET_COLUMN}"


def _filtra(alias):
    return f"AND NOT {sql_excluded_by_reset(alias)}"


class _Cursor:
    def __init__(self):
        self.sql: list[str] = []

    def execute(self, sql, params=None):
        self.sql.append(sql)

    def fetchone(self):
        return None

    def fetchall(self):
        return []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _transaction(cur):
    class _Conn:
        def cursor(self):
            return cur

    return lambda: contextlib.nullcontext(_Conn())


# ---------------------------------------------------------------------------
# Herdeiros (10): o predicado-dono ja traz o corte
# ---------------------------------------------------------------------------


def test_exposicoes_herdam_com_alias_e2():
    for sql in (
        exposure_service.EXPOSURES_SQL_TEMPLATE,
        exposure_service.EXPOSURES_ALL_GOALS_SQL_TEMPLATE,
        exposure_service.BATCH_EXPOSURES_SQL_TEMPLATE,
        exposure_service.SESSION_PROGRESSION_SQL_TEMPLATE,
    ):
        assert _filtra("e2") in sql


def test_recorde_e_painel_de_forca_herdam():
    assert _filtra("e") in session_records.HISTORY_SQL_TEMPLATE
    assert _filtra("e") in session_records.history_sql("NULL")
    assert _filtra("e") in strength_panel.MAIN_LIFTS_SQL


def test_tela_de_progresso_e_e1rm_por_grupo_herdam(monkeypatch):
    for with_goal in (True, False):
        assert _filtra("e") in analytics._exercise_progress_match_sql(with_goal)
    capturado: list[str] = []
    monkeypatch.setattr(analytics, "_fetch_all", lambda sql, params=None: capturado.append(sql) or [])
    d = _dt.date(2026, 11, 1)
    analytics._fetch_group_e1rm_rows(
        1, {"current_from": d, "current_to": d, "previous_from": d, "previous_to": d}, load_convention_expr="NULL"
    )
    (sql,) = capturado
    assert _filtra("e") in sql


def test_sessoes_recentes_da_ia_herdam(monkeypatch):
    capturado: list[str] = []
    servico = prog.ProgressionService.__new__(prog.ProgressionService)
    monkeypatch.setattr(servico, "fetch_all", lambda sql, params=None: capturado.append(sql) or [], raising=False)
    monkeypatch.setattr(servico, "_days_ago", lambda user_id, days: _dt.date(2026, 11, 1), raising=False)
    servico.get_recent_sessions(30, user_id=1)
    (sql,) = capturado
    assert _filtra("e") in sql


def test_sessao_anterior_do_modo_treino_herda(monkeypatch):
    cur = _Cursor()
    monkeypatch.setattr(services, "transaction", _transaction(cur))
    monkeypatch.setattr(services, "_resolve_canonical_exercise_id", lambda mapping_id, cur: mapping_id)
    monkeypatch.setattr(services, "load_convention_select_expr", lambda cur: "NULL")
    assert services.get_last_session_sets(22, 1, user_id=1, training_goal="hypertrophy") is None
    # #508 E5: a classificacao do item atual vem antes; a sessao anterior e a do `global_equipment_id`.
    anterior = next(sql for sql in cur.sql if "global_equipment_id" in sql)
    assert _filtra("e") in anterior


# ---------------------------------------------------------------------------
# Leitores Python: projetam a coluna (sem filtrar) e passam ao predicado
# ---------------------------------------------------------------------------


def test_historico_da_progressao_projeta():
    assert PROJECAO in th.SESSIONS_SQL


def test_series_do_grafico_projetam(monkeypatch):
    for kwargs in ({"mapping_id": 22}, {"exercise_name": "supino"}):  # ramo do id e ramo LIKE
        capturado: list[str] = []
        monkeypatch.setattr(analytics, "_fetch_all", lambda sql, params=None: capturado.append(sql) or [])
        analytics._fetch_exercise_set_rows(1, 90, **kwargs)
        (sql,) = capturado
        assert f"{sql_excluded_by_reset('e')} AS {PROGRESSION_RESET_COLUMN}" in sql
        assert _filtra("e") not in sql


def test_historico_completo_do_volume_projeta():
    sql = vs.VolumeService._FULL_HISTORY_EXERCISE_SELECT.format(
        trained_at="NULL", progression_reset=sql_excluded_by_reset("e")
    )
    assert f"{sql_excluded_by_reset('e')} AS {PROGRESSION_RESET_COLUMN}" in sql
    # o unico `format` do template passa o fragmento do dono
    fonte = inspect.getsource(vs)
    assert fonte.count("_FULL_HISTORY_EXERCISE_SELECT.format(") == 1
    assert 'progression_reset=sql_excluded_by_reset("e")' in fonte


def test_logs_da_prescricao_projetam_sem_filtrar(monkeypatch):
    cur = _Cursor()
    monkeypatch.setattr(services, "transaction", _transaction(cur))
    services.list_exercise_logs(user_id=1)
    assert PROJECAO in cur.sql[0]
    assert _filtra("e") not in cur.sql[0]


def test_janela_do_volume_e_recuperacao_dose_nao_cortam():
    assert PROGRESSION_RESET_COLUMN not in vs.VolumeService._WINDOW_EXERCISE_SELECT
