"""Aplicacao de tecnica (rest-pause, drop set, repeticao forcada) fora da media
de RPE nos consumidores do dashboard e do relatorio; series/reps/volume da
mesma agregacao seguem com ela (o predicado nao vai ao WHERE/JOIN). Dono:
`app.set_types.sql_counts_for_rpe`. Sem banco: o SQL e lido das constantes."""

from __future__ import annotations

import pytest

from app.intelligence.dashboard import adherence_service as ad
from app.intelligence.dashboard import engine_service as en
from app.intelligence.dashboard import exposure_service as ex
from app.intelligence.dashboard import muscle_summary_service as ms
from app.intelligence.report import daily_breakdown as db
from app.set_types import sql_counts_for_rpe, sql_is_working

CONTA = sql_counts_for_rpe("es.set_type")
SOMA = f"AND {CONTA} AND es.rpe IS NOT NULL THEN es.rpe ELSE 0 END) AS rpe_sum"
CONTAGEM = f"AND {CONTA} AND es.rpe IS NOT NULL THEN 1 ELSE 0 END)      AS rpe_n"


def _linha(sql: str, alias: str) -> str:
    (linha,) = [line for line in sql.splitlines() if line.rstrip().rstrip(",").endswith(f"AS {alias}")]
    return linha


@pytest.mark.parametrize(
    ("nome", "sql", "colunas_intactas"),
    [
        ("adherence.SESSION_TOTALS_SQL", ad.SESSION_TOTALS_SQL, ["physical_sets"]),
        ("adherence.SESSION_EXERCISES_SQL", ad.SESSION_EXERCISES_SQL, ["total_sets", "working_sets", "total_reps"]),
        ("engine.PLAN_PERFORMED_SQL", en.PLAN_PERFORMED_SQL, ["total_sets", "working_sets", "total_reps"]),
        ("muscle.ROLE_TOTALS_SQL", ms.ROLE_TOTALS_SQL, ["sets_count", "stimulus_sets", "fatigue_sets"]),
        ("muscle.DAILY_GROUP_TOTALS_SQL", ms.DAILY_GROUP_TOTALS_SQL, ["physical_sets", "stimulus_sets"]),
        ("muscle.session_equipment_sql", ms.session_equipment_sql("NULL"), ["physical_sets", "tonnage_kg"]),
        ("report.EQUIPMENT_DAILY_SQL_TEMPLATE", db.EQUIPMENT_DAILY_SQL_TEMPLATE, ["physical_sets", "work_units", "reps_sum", "tonnage_kg"]),
        ("report.SESSION_RPE_SQL", db.SESSION_RPE_SQL, ["physical_sets"]),
    ],
)
def test_media_de_rpe_sem_aplicacao_de_tecnica(nome, sql, colunas_intactas):
    assert CONTA in _linha(sql, "rpe_sum"), nome
    assert CONTA in _linha(sql, "rpe_n"), nome
    assert "es.rpe IS NOT NULL" in _linha(sql, "rpe_n"), nome
    # Series/reps/volume nao ganham o predicado do RPE.
    for coluna in colunas_intactas:
        assert CONTA not in _linha(sql, coluna), (nome, coluna)
    # O predicado nao filtra a linha (WHERE/JOIN): so as duas expressoes de RPE.
    assert sql.count(CONTA) == 2, nome


def test_adherence_e_engine_mantem_fora_o_preparatorio():
    for sql in (ad.SESSION_TOTALS_SQL, ad.SESSION_EXERCISES_SQL, en.PLAN_PERFORMED_SQL):
        assert ad._NOT_PREPARATORY in _linha(sql, "rpe_sum")
        assert ad._NOT_PREPARATORY in _linha(sql, "rpe_n")


def test_soma_e_contagem_identicas_nas_duas_consultas_da_adesao():
    for sql in (ad.SESSION_TOTALS_SQL, ad.SESSION_EXERCISES_SQL, en.PLAN_PERFORMED_SQL):
        assert SOMA in sql
        assert CONTAGEM in sql


def test_exposicoes_ja_leem_so_series_de_trabalho():
    # O RPE medio/alto da exposicao (`_summarize_sets`) nasce de series
    # `working`: a aplicacao de tecnica nao chega a lista `rpes`.
    for hypertrophy_progression in (True, False):
        template = ex._exposures_sql_template("", 0, hypertrophy_progression=hypertrophy_progression)
        assert sql_is_working("es.set_type") in template
