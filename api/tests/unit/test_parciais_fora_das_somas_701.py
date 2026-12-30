"""#701: nas somas de LEITURA, a aplicação de repetições parciais fica fora de
reps e reps x kg (dono `set_types`); séries, equivalente e dose não mudam.

Os fragmentos SQL saem da consulta real de cada consumidor e rodam em SQLite.

Rodar: cd api && python -m pytest tests/unit/test_parciais_fora_das_somas_701.py
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date, datetime, timedelta

import pytest

from app import analytics, muscle_groups_mapped as mgm
from app import nutrition_targets_service as targets
from app.domain.nutrition import strength_energy
from app.domain.technique_accounting import LazyCatalog
from app.intelligence import slot_session_comparison as comparison
from app.intelligence import technique_volume
from app.intelligence.cardio_context_service import CardioAgentContextService
from app.intelligence.dashboard import adherence_service, engine_service
from app.intelligence.volume_service import VolumeService


def _aplicacoes(set_type, code):
    return [(set_type, code, 3, reps, kg) for reps, kg in ((5, 45), (4, 20))]


# (set_type, technique_code, anchor_set_number, reps, weight_kg)
BASE = [("working", None, None, 10, 45)] * 3
PARCIAIS = BASE + _aplicacoes("forced_rep", "partial_reps")
REST_PAUSE = BASE + _aplicacoes("rest_pause", "rest_pause")
ESPERADO = {"base": (BASE, 30, 1350), "parciais": (PARCIAIS, 30, 1350), "rest_pause": (REST_PAUSE, 39, 1655)}


def _sqlite(table, series):
    conn = sqlite3.connect(":memory:")
    conn.execute(
        f"CREATE TABLE {table} (id INTEGER PRIMARY KEY, set_type TEXT, technique_code TEXT,"
        " anchor_set_number INTEGER, reps INTEGER, weight_kg REAL, rpe REAL, measure TEXT, reps_pending INTEGER)"
    )
    conn.executemany(
        f"INSERT INTO {table} (set_type, technique_code, anchor_set_number, reps, weight_kg, rpe, reps_pending)"
        " VALUES (?, ?, ?, ?, ?, 8, 0)",
        series,
    )
    return conn


def _run(sql, column, series, table="es"):
    """Roda em SQLite a expressão `... AS column` (uma linha) da consulta real."""
    expr = re.search(rf"^\s*(.+?)\s+AS {column},?\s*$", sql, re.M).group(1)
    return _sqlite(table, series).execute(f"SELECT {expr} FROM {table} AS {table}").fetchone()[0]


def _capture(sink):
    def fetch(sql, params=None):
        sink.append(sql)
        return []

    return fetch


def _analytics_sql(monkeypatch, call):
    sink: list[str] = []
    monkeypatch.setattr(analytics, "_fetch_all", _capture(sink))
    monkeypatch.setattr(analytics, "_load_convention_expr", lambda: "NULL")
    monkeypatch.setattr(analytics, "_user_today", lambda user_id: date(2026, 12, 29))
    call()
    return next(sql for sql in sink if "AS reps_total" in sql)


def _volume_sql(method, **kwargs):
    sink: list[str] = []
    service = VolumeService()
    service.fetch_all = _capture(sink)
    service._days_ago = lambda user_id, days: date(2026, 12, 1)
    getattr(service, method)(**kwargs)
    return sink[0]


def _cardio_sql(monkeypatch):
    sink: list[str] = []
    service = CardioAgentContextService()
    service.fetch_all = _capture(sink)
    monkeypatch.setattr(service, "_days_ago", lambda user_id, days: date(2026, 12, 1), raising=False)
    service._get_recent_workouts(14, user_id=1)
    return sink[0]


@pytest.mark.parametrize("caso", ESPERADO)
def test_analytics_reps_e_volume(monkeypatch, caso):
    series, reps, kg = ESPERADO[caso]
    calls = (
        lambda: analytics.analytics_summary(days=30, identity=type("I", (), {"user_id": 1})()),
        lambda: analytics.compute_training_trend("week", 30, 1),
        lambda: analytics.compute_rolling_weekly_trend(30, 1),
    )
    for call in calls:
        sql = _analytics_sql(monkeypatch, call)
        assert _run(sql, "reps_total", series) == reps
        assert _run(sql, "volume_kg", series) == kg
        assert _run(sql, "sets_count", series) == len(series)


@pytest.mark.parametrize("caso", ESPERADO)
def test_cardio_e_volume_por_dia_e_equipamento(monkeypatch, caso):
    series, reps, kg = ESPERADO[caso]
    cardio = _cardio_sql(monkeypatch)
    trend = _volume_sql("get_volume_trend", days=30, user_id=1)
    equipment = _volume_sql("get_recent_exercise_volume", user_id=1)
    for sql in (cardio, trend):
        assert _run(sql, "reps_total", series) == reps
    for sql in (cardio, trend, equipment):
        assert _run(sql, "volume_kg", series) == kg
        assert _run(sql, "sets_count", series) == len(series)
    assert _run(equipment, "tonnage_n", series) == (3 if caso == "parciais" else len(series))


@pytest.mark.parametrize("caso", ESPERADO)
def test_aderencia_e_motor_total_reps(caso):
    series, reps, _ = ESPERADO[caso]
    for sql in (adherence_service.SESSION_EXERCISES_SQL, engine_service.PLAN_PERFORMED_SQL):
        assert _run(sql, "total_reps", series) == reps
        assert _run(sql, "total_sets", series) == len(series)


@pytest.mark.parametrize("caso", ESPERADO)
def test_mapa_muscular_reps_kg_e_metrica(caso):
    series, reps, kg = ESPERADO[caso]
    sc = {
        "activity_id": "id", "date_col": "local_date", "exercise_id": "id", "exercise_activity": "activity_id",
        "original_name": "original_name", "set_exercise": "exercise_id", "reps": "reps", "weight": "weight_kg",
        "set_type": "set_type", "technique_code": "technique_code", "anchor_set_number": "anchor_set_number",
    }
    sql = mgm._load_rows_sql(sc, bounded=False, by_user=False)
    linha = re.search(r"^\s*(.+?) AS reps,\s*$", sql, re.M).group(1)
    peso = re.search(r"^\s*(.+?) AS weight,\s*$", sql, re.M).group(1)
    conn = _sqlite("s", series)
    somas = ", ".join(re.search(rf"^\s*(.+?) AS {c},\s*$", sql, re.M).group(1)
                      for c in ("reps_sum", "volume_kg_sum", "volume_metric_sum", "weight_sum"))
    got = conn.execute(f"SELECT {somas} FROM (SELECT {linha} AS reps, {peso} AS weight FROM s) t").fetchone()
    assert got == (reps, kg, kg, sum(s[4] for s in series))

    # sem carga a métrica cai nas reps, e a parcial segue fora
    sem_carga = [(*s[:4], None) for s in series]
    conn = _sqlite("s", sem_carga)
    assert conn.execute(f"SELECT SUM({linha}) FROM s").fetchone()[0] == reps


def test_mapa_muscular_sem_colunas_de_tecnica_nao_filtra():
    sc = {
        "activity_id": "id", "date_col": "local_date", "exercise_id": "id", "exercise_activity": "activity_id",
        "original_name": "original_name", "set_exercise": "exercise_id", "reps": "reps", "set_type": "set_type",
    }
    sql = mgm._load_rows_sql(sc, bounded=False, by_user=False)
    assert "technique_code" not in sql and "anchor_set_number" not in sql


# --- onde a parcial CONTA: o corte não pode chegar aqui ---


def test_calorias_da_forca_contam_as_reps_da_parcial():
    linhas = [
        {"activity_id": 500, "set_type": t, "technique_code": c, "anchor_set_number": a, "reps": r, "weight_kg": kg}
        for t, c, a, r, kg in PARCIAIS
    ]
    cursor = type("C", (), {})()
    consultas: list[str] = []
    cursor.execute = lambda sql, params=None: consultas.append(sql)
    cursor.fetchall = lambda: linhas if consultas[-1] == targets.NEAT_SETS_SQL else [
        {"id": 500, "local_date": "2026-12-29", "duration_seconds": 3600}
    ]
    sessoes = targets.load_sessions(cursor, 1, date(2026, 12, 29), date(2026, 12, 29), strength_facts=True)
    sets = sessoes[date(2026, 12, 29)][0].sets
    assert strength_energy.execution_seconds(sets) == 117  # 39 reps (30 + 9 parciais) x 3 s
    # StrengthSet não leva técnica: o corte só poderia entrar pela consulta.
    assert "technique_code" not in targets.NEAT_SETS_SQL and "anchor_set_number" not in targets.NEAT_SETS_SQL


def test_unidades_de_trabalho_contam_a_parcial():
    # âncora preenchida em linha de trabalho: `counts_in_rep_totals` tiraria, a unidade de trabalho não.
    conn = _sqlite("es", BASE + [("working", "partial_reps", 3, 5, 45)])
    work = technique_volume.sql_work_unit("es.set_type")
    assert conn.execute(f"SELECT SUM({work}) FROM es AS es").fetchone()[0] == 4

    # a aplicação é somada à parte e a parcial segue valendo o equivalente dela.
    conn = _sqlite("exercise_sets", PARCIAIS)
    conn.row_factory = sqlite3.Row
    conn.execute("ALTER TABLE exercise_sets ADD COLUMN exercise_id INTEGER DEFAULT 1")
    conn.execute("ALTER TABLE exercise_sets ADD COLUMN set_number INTEGER")
    conn.execute("UPDATE exercise_sets SET set_number = id")
    units = technique_volume.application_units_by_exercise(
        lambda sql, params: [dict(r) for r in conn.execute(sql.replace("%s", "?"), params)], [1], CATALOG
    )
    assert units == pytest.approx({1: 0.45})


# --- somas em Python (séries, equivalente e dose fixados no código anterior) ---

CATALOG = {
    "rest_pause": {"activation_set_equivalent": 0.40, "max_equivalent_per_anchor": 1.00, "recovery_cost_factor": 1.10, "set_type": "rest_pause"},
    "partial_reps": {"activation_set_equivalent": 0.15, "max_equivalent_per_anchor": 0.50, "recovery_cost_factor": 1.05, "set_type": "forced_rep"},
}


def _rows(series):
    trained_at = (datetime.now() - timedelta(hours=6)).replace(microsecond=0)
    return [
        {
            "set_id": n, "exercise_id": 1, "exercise_row_id": 1, "activity_id": 500, "set_number": n,
            "set_type": set_type, "technique_code": code, "anchor_set_number": anchor, "reps": reps,
            "weight_kg": kg, "rpe": 8, "local_date": trained_at.date().isoformat(), "bucket_index": 0,
            "trained_at": trained_at.isoformat(), "mapping_id": None, "original_name": "Remada",
            "primary_group": "Costas", "secondary_group": None, "primary_group_id": None,
            "secondary_group_id": None, "secondary_participation": None, "muscle_pain": None, "joint_pain": 0,
        }
        for n, (set_type, code, anchor, reps, kg) in enumerate(series, start=1)
    ]


def _service():
    service = VolumeService()
    service._technique_catalog = LazyCatalog(lambda: CATALOG)
    return service


def _overview(series):
    service = _service()
    rows = _rows(series)
    service._fetch_window_sets = lambda days, user_id=None: [dict(r) for r in rows]
    service._fetch_full_history_sets = lambda user_id=None, history_days=None: [dict(r) for r in rows]
    service.fetch_all = lambda *a, **k: pytest.fail("teste unitário não toca o banco")
    return service.get_muscle_group_overview(days=14, limit=10, user_id=1, now_local=datetime.now())[0]


def _rolling(series):
    service = _service()
    service.fetch_all = lambda *a, **k: _rows(series)
    service._user_today = lambda user_id: date.today()
    service._fetch_contributions_by_mapping = lambda ids: {}
    return next(r for r in service.get_rolling_weekly_trend_by_muscle_group(days=7, user_id=1) if r["muscle_group"] == "Costas")


DOSE = ("sets_count", "direct_sets", "stimulus_equivalent_sets", "fatigue_equivalent_sets", "session_dose")
DOSE_ANTES = {
    "base": ((3, 3, 3.0, 3.0, 1.89), (3, 3, 3.0)),
    "parciais": ((5, 3.45, 3.45, 3.45, 3.14685), (5, 3.45, 3.45)),
    "rest_pause": ((5, 3.9, 3.9, 3.9, 3.2067), (5, 3.9, 3.9)),
}


@pytest.mark.parametrize("caso", ESPERADO)
def test_overview_e_tendencia_semanal(caso):
    series, reps, kg = ESPERADO[caso]
    for item in (_overview(series), _rolling(series)):
        assert (item["reps_total"], item["volume_kg"]) == (reps, kg)
    overview, rolling = _overview(series), _rolling(series)
    assert tuple(overview[c] for c in DOSE) == pytest.approx(DOSE_ANTES[caso][0])
    assert (rolling["sets_count"], rolling["direct_sets"], rolling["stimulus_equivalent_sets"]) == pytest.approx(DOSE_ANTES[caso][1])


# --- peso médio do mapa de calor ---


def _heat(**row):
    base = {"activity_id": 1, "local_date": "2026-12-29", "muscle_group": "Costas"}
    return comparison.build_heatmap([{**base, **row}])["levels"]["muscle_group"]["cells"][0]


def test_heatmap_peso_medio_na_mesma_populacao():
    sem = _heat(sets_count=3, volume_kg=1350.0, tonnage_n=3)
    com = _heat(sets_count=5, volume_kg=1350.0, tonnage_n=3)
    assert sem["avg_weight_kg"] == com["avg_weight_kg"] == 450
    assert com["sets_count"] == 5 and "tonnage_n" not in com
    assert _heat(sets_count=2, volume_kg=0.0, tonnage_n=0)["avg_weight_kg"] is None
    assert _heat(sets_count=5, volume_kg=1350.0)["avg_weight_kg"] == 270


def test_volume_por_equipamento_leva_a_contagem_na_linha():
    service = VolumeService()
    row = {"activity_id": 1, "exercise_id": 1, "local_date": "2026-12-29", "muscle_group": "Costas",
           "equipment_name": None, "sets_count": 5, "tonnage_n": 3, "volume_kg": 1350.0, "avg_rpe": None}
    service.fetch_all = lambda *a, **k: [row, {**row, "exercise_id": 2}]
    item = service.get_recent_exercise_volume(user_id=1)[0]
    assert (item["sets_count"], item["tonnage_n"], item["volume_kg"]) == (10, 6, 2700.0)
