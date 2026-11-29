"""Aplicacao de tecnica (rest-pause, drop set, repeticao forcada) fora da media
de RPE e do RPE alto em todos os consumidores; series/reps/volume da mesma
agregacao seguem com ela. Dono: `app.set_types` (`sql_counts_for_rpe`,
`sql_avg_rpe`, `is_technique_application`). Sem banco."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import date

import pytest

from app import muscle_groups_mapped as mgm
from app import services
from app.intelligence import training_load_service as tls
from app.intelligence.cardio_context_service import CardioAgentContextService
from app.intelligence.volume_service import VolumeService
from app.set_types import sql_avg_rpe, sql_counts_for_rpe
from tests.unit.test_fase5_volume_realizado import RP, TRABALHO, _catalog, _overview_rows

AVG_ES = sql_avg_rpe("es.set_type")
CONTA_ES = sql_counts_for_rpe("es.set_type")


# --- SQL ---------------------------------------------------------------------


def test_resumo_semanal_media_e_rpe_alto_sem_tecnica(monkeypatch):
    sqls: list[str] = []

    def _fake(self, sql, params=()):
        sqls.append(sql)
        return []

    monkeypatch.setattr(tls.TrainingLoadService, "fetch_all", _fake)
    monkeypatch.setattr(tls.TrainingLoadService, "_load_convention_expr", staticmethod(lambda: "NULL"))
    monkeypatch.setattr(tls.TrainingLoadService, "_user_today", lambda self, user_id: date(2026, 11, 29))
    tls.TrainingLoadService().get_weekly_summary(user_id=1)
    (sql,) = [s for s in sqls if "high_rpe_sets" in s]
    assert f"{AVG_ES} AS avg_rpe" in sql
    assert f"AND {CONTA_ES} THEN 1 ELSE 0 END) AS high_rpe_sets" in sql
    assert "AVG(es.rpe)" not in sql
    # Series e volume seguem contando a linha (sem filtro de tecnica no JOIN).
    assert "COUNT(es.id) AS total_sets" in sql
    assert CONTA_ES not in sql.split("FROM activities")[1]


def test_contexto_cardio_media_sem_tecnica(monkeypatch):
    sqls: list[str] = []
    monkeypatch.setattr(CardioAgentContextService, "fetch_all", lambda self, sql, params=(): sqls.append(sql) or [])
    CardioAgentContextService()._get_recent_workouts(7, user_id=1, since=date(2026, 11, 22))
    sql = sqls[0]
    assert f"{AVG_ES} AS avg_rpe" in sql
    assert "COUNT(es.id) AS sets_count" in sql
    assert CONTA_ES not in sql.split("FROM activities")[1]


@pytest.mark.parametrize("metodo", ["recent", "trend"])
def test_volume_service_sql_media_sem_tecnica(metodo):
    sqls: list[str] = []
    service = VolumeService()
    service.fetch_all = lambda sql, params=(): sqls.append(sql) or []
    service._days_ago = lambda user_id, days: date(2026, 11, 1)
    if metodo == "recent":
        service.get_recent_exercise_volume(user_id=1, limit=10)
    else:
        service.get_volume_trend(days=30, user_id=1)
    sql = sqls[0]
    assert f"{AVG_ES} AS avg_rpe" in sql
    assert "AVG(es.rpe)" not in sql
    assert "COUNT(es.id) AS sets_count" in sql


class _Parou(Exception):
    pass


def test_ativacao_diaria_rpe_9_10_sem_tecnica():
    sqls: list[str] = []

    def _fake(sql, params=()):
        sqls.append(sql)
        raise _Parou

    service = VolumeService()
    service.fetch_all = _fake
    service._days_ago = lambda user_id, days: date(2026, 11, 1)
    with pytest.raises(_Parou):
        service.get_daily_muscle_activation(days=7, user_id=1)
    assert f"AND {CONTA_ES} THEN 1 ELSE 0 END) AS had_rpe_9_10" in sqls[0]
    # Series seguem com a tecnica: o predicado nao vai ao JOIN/WHERE.
    assert CONTA_ES not in sqls[0].split("FROM exercises")[1]


def test_sessoes_recentes_media_pelo_dono():
    from app.intelligence.progression_service import ProgressionService

    sqls: list[str] = []
    service = ProgressionService()
    service.fetch_all = lambda sql, params=(): sqls.append(sql) or []
    service._days_ago = lambda user_id, days: date(2026, 11, 1)
    service.get_recent_sessions(days=30, user_id=1)
    assert f"{AVG_ES} AS avg_rpe" in sqls[0]
    assert "AVG(es.rpe)" not in sqls[0]


def test_series_por_grupo_mapeado_rpe_sem_tecnica():
    sc = {
        "date_col": "local_date", "original_name": "original_name", "exercise_id": "id",
        "set_exercise": "exercise_id", "activity_id": "id", "exercise_activity": "activity_id",
        "reps": "reps", "weight": "weight_kg", "rpe": "rpe", "set_type": "set_type",
    }
    sql = mgm._load_rows_sql(sc, bounded=False, by_user=False)
    conta = sql_counts_for_rpe("s." + mgm.q("set_type"))
    assert f"CASE WHEN {conta} THEN s.{mgm.q('rpe')} END AS rpe" in sql
    # A linha da tecnica continua em series/volume: o predicado nao vai ao WHERE.
    assert conta not in sql.split("LEFT JOIN `exercise_legacy_id_map`")[1]
    assert "COUNT(*) AS set_count" in sql
    # Sem coluna set_type (schema antigo) o RPE segue cru.
    sem_tipo = mgm._load_rows_sql({**sc, "set_type": None}, bounded=False, by_user=False)
    assert conta not in sem_tipo
    assert f"s.{mgm.q('rpe')} AS rpe" in sem_tipo


def test_series_rpe_alto_sem_tecnica(monkeypatch):
    sqls: list[str] = []

    class _Cur:
        def execute(self, sql, params=()):
            sqls.append(sql)

        def fetchall(self):
            return []

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class _Conn:
        def cursor(self):
            return _Cur()

    @contextmanager
    def _tx():
        yield _Conn()

    monkeypatch.setattr(services, "transaction", _tx)
    services.high_rpe_sets(min_rpe=9, user_id=1)
    assert sql_counts_for_rpe("s.set_type") in sqls[0]


# --- Python (linha a linha) --------------------------------------------------


def _rows_rpe(trabalho_rpe=8, tecnica_rpe=10):
    rows = _overview_rows(TRABALHO + RP)
    for row in rows:
        row["rpe"] = tecnica_rpe if row["set_type"] == "rest_pause" else trabalho_rpe
    return rows


def _service(rows):
    service = VolumeService()
    service._technique_catalog = _catalog()
    service._fetch_window_sets = lambda days, user_id=None: [dict(r) for r in rows]
    service._fetch_full_history_sets = lambda user_id=None, history_days=None: [dict(r) for r in rows]
    service.fetch_all = lambda *a, **k: pytest.fail("teste unitario nao toca o banco")
    return service


def test_overview_media_de_rpe_sem_tecnica():
    from datetime import datetime

    items = {
        i["muscle_group"]: i
        for i in _service(_rows_rpe()).get_muscle_group_overview(days=14, limit=10, user_id=1, now_local=datetime.now())
    }
    costas, biceps = items["Costas"], items["Bíceps"]
    assert costas["avg_rpe"] == 8
    assert costas["direct_rpe_avg"] == 8
    assert biceps["indirect_rpe_avg"] == 8
    assert costas["sets_count"] == 4  # bruto, com a tecnica
    assert costas["direct_sets"] == 3


def test_timeline_media_de_rpe_sem_tecnica():
    service = _service(_rows_rpe())
    service._fetch_contributions_by_mapping = lambda ids: {}
    (sessao,) = service.get_workout_sessions_timeline(user_id=1, days=14)
    assert sessao["avg_rpe"] == 8
    assert sessao["sets_count"] == 4


def test_tendencia_semanal_media_de_rpe_sem_tecnica():
    trend_rows = [
        {
            "bucket_index": 0, "local_date": "2026-09-29", "exercise_row_id": 7, "set_id": n, "set_number": n,
            "set_type": set_type, "technique_code": code, "anchor_set_number": anchor, "reps": reps,
            "weight_kg": 40, "rpe": 10 if set_type == "rest_pause" else 8, "primary_group": "Costas",
            "secondary_group": None, "primary_group_id": None, "secondary_group_id": None,
            "mapping_id": None, "secondary_participation": None,
        }
        for n, (set_type, reps, code, anchor) in enumerate(TRABALHO + RP, start=1)
    ]
    service = VolumeService()
    service._technique_catalog = _catalog()
    service.fetch_all = lambda sql, params=(): trend_rows
    (linha,) = service.get_rolling_weekly_trend_by_muscle_group(days=7, user_id=1)
    assert linha["avg_rpe"] == 8
    assert linha["sets_count"] == 4
    assert linha["reps_total"] == 30
