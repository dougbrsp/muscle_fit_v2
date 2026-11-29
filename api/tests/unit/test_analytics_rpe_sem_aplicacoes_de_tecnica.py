"""Issue #366: media de RPE e RPE alto de `analytics.py` ignoram as aplicacoes
de tecnica (regra de `services.compute_exercise_stats`). Sem banco: inspeciona o
SQL emitido; a semantica real so a integracao (MySQL, no CI) prova."""
from __future__ import annotations

from datetime import date

import pytest

from app import analytics
from app.security import Identity
from app.set_types import TECHNIQUE_APPLICATION_SET_TYPES, sql_avg_rpe, sql_counts_for_rpe

NAO_TECNICA = sql_counts_for_rpe('es.set_type')


@pytest.fixture
def capturado(monkeypatch):
    sqls: list[str] = []
    monkeypatch.setattr(analytics, "_fetch_all", lambda sql, params=None: sqls.append(sql) or [])
    monkeypatch.setattr(analytics, "_load_convention_expr", lambda: "NULL")
    monkeypatch.setattr(analytics, "_user_today", lambda user_id: date(2026, 11, 1))
    return sqls


def _chamadas():
    ident = Identity(user_id=1, role="regular", source="session")
    return {
        "summary": lambda: analytics.analytics_summary(days=30, identity=ident),
        "trend": lambda: analytics.compute_training_trend("week", 30, user_id=1),
        "rolling": lambda: analytics.compute_rolling_weekly_trend(30, user_id=1),
    }


@pytest.mark.parametrize("nome", ["summary", "trend", "rolling"])
def test_rpe_medio_e_alto_excluem_tecnica_sem_tocar_volume(capturado, nome):
    _chamadas()[nome]()
    sql = capturado[0]
    assert f"{sql_avg_rpe('es.set_type')} AS avg_rpe" in sql
    assert f"es.rpe >= {analytics._high_rpe_min()} AND {NAO_TECNICA} THEN 1 ELSE 0 END) AS high_rpe_sets" in sql
    # Serie de trabalho comum continua contando; contagem/reps nao filtram por tecnica.
    assert "COUNT(es.id) AS sets_count" in sql
    assert "COALESCE(SUM(COALESCE(es.reps, 0)), 0) AS reps_total" in sql
    # O filtro so existe dentro das agregacoes de RPE (nunca no ON/WHERE).
    assert sql.count(NAO_TECNICA) == 2
    for tipo in TECHNIQUE_APPLICATION_SET_TYPES:
        assert f"'{tipo}'" in sql


def test_distribuicao_de_rpe_exclui_tecnica_e_mantem_demais_filtros(capturado):
    ident = Identity(user_id=1, role="regular", source="session")
    analytics.rpe_distribution(days=30, identity=ident)
    sql = capturado[0]
    assert f"AND {NAO_TECNICA}" in sql
    assert sql.count(NAO_TECNICA) == 1
    assert "es.rpe IS NOT NULL" in sql
    assert "COUNT(*) AS sets_count" in sql
