"""Dono `domain/progression_reset.py` (#421) e composicao no predicado-dono `form_practice`."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.domain.form_practice import counts_for_progression, sql_counts_for_progression
from app.domain.progression_reset import (
    PROGRESSION_RESETS_TABLE,
    SESSION_INSTANT_SQL,
    excluded_by_reset,
    sql_excluded_by_reset,
)


@pytest.mark.parametrize("valor", [None, 0, False, "0", "", "nao", Decimal("0"), 0.0, object()])
def test_valor_ausente_ou_falso_nao_exclui(valor):
    assert excluded_by_reset(valor) is False


@pytest.mark.parametrize("valor", [1, True, "1", " TRUE ", Decimal("1"), 1.0])
def test_valor_verdadeiro_exclui(valor):
    assert excluded_by_reset(valor) is True


def test_fragmento_autocontido_sem_placeholder():
    sql = sql_excluded_by_reset("e")
    assert "%s" not in sql and ":" not in sql
    assert "COALESCE(pr_elm.canonical_exercise_id, e.mapping_id, pr_wpe.mapping_id)" in sql
    assert f"{SESSION_INSTANT_SQL} < pr_r.reset_at" in sql
    assert sql.count("(") == sql.count(")")


def test_fragmento_comeca_pela_pk_e_termina_no_indice_dos_reinicios():
    # P1 (#421): `pr_a` pela PK; `pr_r` por ultimo, com o ON nas 3 colunas do indice (ref, nao varredura).
    sql = sql_excluded_by_reset("e")
    assert sql.startswith("EXISTS (SELECT 1 FROM activities pr_a LEFT JOIN workout_plan_exercises pr_wpe")
    assert sql.endswith(" WHERE pr_a.id = e.activity_id)")
    assert sql.index("pr_elm") < sql.index(f"JOIN {PROGRESSION_RESETS_TABLE} pr_r ON pr_r.user_id = pr_a.user_id")
    assert "STRAIGHT_JOIN" not in sql  # a ordem vem das dependencias, e o SQLite do discriminante aceita


def test_instante_da_sessao_em_hora_de_parede_sem_created_at():
    # `created_at` e UTC (+3 h em producao); sem inicio nem fim, vale o dia local a meia-noite.
    assert "created_at" not in SESSION_INSTANT_SQL
    assert SESSION_INSTANT_SQL == "COALESCE(pr_a.ended_at, pr_a.started_at, CAST(pr_a.local_date AS DATETIME))"


def test_alias_invalido_falha():
    with pytest.raises(ValueError):
        sql_excluded_by_reset("e; DROP TABLE x")


def test_predicado_sql_compoe_tecnica_e_reinicio():
    assert sql_counts_for_progression("e2") == f"(e2.form_practice = 0 AND NOT {sql_excluded_by_reset('e2')})"


@pytest.mark.parametrize(
    ("form_practice", "reset", "conta"),
    [(0, None, True), (0, 0, True), (0, 1, False), (1, None, False), (1, 1, False)],
)
def test_predicado_python_compoe(form_practice, reset, conta):
    assert counts_for_progression(form_practice, reset) is conta


def test_predicado_python_exige_o_reinicio():
    # Sem default: chamada nova que esqueca a coluna do reinicio quebra na hora.
    with pytest.raises(TypeError):
        counts_for_progression(0)  # type: ignore[call-arg]


def test_sql_insert_e_ultimo_reset():
    from app.domain.progression_reset import PROGRESSION_RESETS_TABLE, sql_insert_reset, sql_latest_reset_at

    assert sql_insert_reset() == (
        f"INSERT INTO {PROGRESSION_RESETS_TABLE} (user_id, canonical_exercise_id, reset_at) VALUES (%s, %s, %s)"
    )
    assert sql_latest_reset_at() == (
        f"SELECT MAX(reset_at) AS reset_at FROM {PROGRESSION_RESETS_TABLE}"
        " WHERE user_id = %s AND canonical_exercise_id = %s"
    )
