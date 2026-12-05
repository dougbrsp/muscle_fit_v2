"""Reinicio da progressao por exercicio (issue #421, ADR 0056).

DONO da regra "esta execucao ficou antes do reinicio da progressao do
exercicio?". Python puro, sem banco. O reinicio vale para o exercicio
CANONICO inteiro (todos os aparelhos e academias) e e gravado em
`exercise_progression_resets` (migracao 134, `reset_at` em hora de parede do
usuario). Uma execucao fica de fora quando o instante da sessao
(`SESSION_INSTANT_SQL`: `ended_at`, senao `started_at`, senao `local_date` a
meia-noite) e anterior a algum reinicio do mesmo usuario para o mesmo canonico.
Fuso: `started_at`/`ended_at`/`local_date` estao em hora de parede, como
`reset_at`; `created_at` esta em UTC (medido em producao em 04/12: +3 h) e por
isso NAO entra no instante.

A execucao anterior ao reinicio sai de tudo o que o aprimoramento de tecnica
tira (progressao, recorde, e1RM, referencia de carga, exposicoes); o diario,
o volume e a recuperacao-dose ficam como estao.

Consumidores NAO usam este modulo direto para decidir: o predicado-dono
`form_practice.sql_counts_for_progression(alias)` (SQL) ja compoe
`sql_excluded_by_reset(alias)`, e `form_practice.counts_for_progression(valor,
reset_excluded)` compoe `excluded_by_reset(valor)`. Leitor Python projeta
`{sql_excluded_by_reset('e')} AS {PROGRESSION_RESET_COLUMN}` e passa o valor
ao predicado. Nome da tabela so aqui (`PROGRESSION_RESETS_TABLE`) e no servico
de escrita.
"""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any, Final

PROGRESSION_RESETS_TABLE: Final[str] = "exercise_progression_resets"

# Coluna projetada pelos leitores Python (1 = execucao anterior ao reinicio).
PROGRESSION_RESET_COLUMN: Final[str] = "progression_reset"

# Instante da sessao comparado com `reset_at`, tudo em hora de parede. Sem
# `created_at` (UTC); sessao sem inicio nem fim cai no dia local a meia-noite.
SESSION_INSTANT_SQL: Final[str] = (
    "COALESCE(pr_a.ended_at, pr_a.started_at, CAST(pr_a.local_date AS DATETIME))"
)

_TRUE_TEXT = frozenset({"1", "true"})
_SQL_ALIAS_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _alias(alias: str) -> str:
    if not _SQL_ALIAS_RE.match(alias or ""):
        raise ValueError(f"Alias SQL invalido para progression_reset: {alias!r}")
    return alias


def sql_excluded_by_reset(alias: str) -> str:
    """EXISTS autocontido: a linha `alias` de `exercises` e anterior a um
    reinicio da progressao do seu exercicio canonico? Sem placeholder (nao
    muda os parametros do leitor); subaliases `pr_` para nao colidir.
    Canonico = `COALESCE(legacy.canonical, e.mapping_id, wpe.mapping_id)`,
    como em `training_history.SESSIONS_SQL`.

    Ordem forcada pelas dependencias (sem STRAIGHT_JOIN): `pr_a` pela PK de
    `e.activity_id`, os LEFT JOINs pela PK e, por ultimo, `pr_r`, cujo ON usa
    os tres e por isso vira `ref` no indice (user_id, canonical_exercise_id,
    reset_at). Por linha: 3 buscas por PK + 1 por indice, independente do
    tamanho da tabela de reinicios (a versao anterior, com `pr_r` primeiro,
    varria o indice inteiro dela por linha - EXPLAIN no DEV em 04/12)."""
    e = _alias(alias)
    return (
        f"EXISTS (SELECT 1 FROM activities pr_a"
        f" LEFT JOIN workout_plan_exercises pr_wpe ON pr_wpe.id = {e}.workout_plan_exercise_id"
        f" LEFT JOIN exercise_legacy_id_map pr_elm"
        f" ON pr_elm.old_exercise_id = COALESCE({e}.mapping_id, pr_wpe.mapping_id)"
        f" JOIN {PROGRESSION_RESETS_TABLE} pr_r ON pr_r.user_id = pr_a.user_id"
        f" AND pr_r.canonical_exercise_id = COALESCE(pr_elm.canonical_exercise_id, {e}.mapping_id, pr_wpe.mapping_id)"
        f" AND {SESSION_INSTANT_SQL} < pr_r.reset_at"
        f" WHERE pr_a.id = {e}.activity_id)"
    )


def sql_insert_reset() -> str:
    """INSERT do reinicio (user_id, canonical_exercise_id, reset_at)."""
    return (
        f"INSERT INTO {PROGRESSION_RESETS_TABLE} (user_id, canonical_exercise_id, reset_at)"
        " VALUES (%s, %s, %s)"
    )


def sql_latest_reset_at() -> str:
    """Ultimo reinicio do usuario para o canonico (params: user_id, canonical)."""
    return (
        f"SELECT MAX(reset_at) AS reset_at FROM {PROGRESSION_RESETS_TABLE}"
        " WHERE user_id = %s AND canonical_exercise_id = %s"
    )


def excluded_by_reset(value: Any) -> bool:
    """Leitura tolerante da coluna projetada (pymysql, Data API, JSON):
    None/ausente, 0, False, "0" e ilegivel = nao excluida (sem reinicio)."""
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float, Decimal)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in _TRUE_TEXT
    return False


__all__ = [
    "PROGRESSION_RESETS_TABLE",
    "PROGRESSION_RESET_COLUMN",
    "SESSION_INSTANT_SQL",
    "excluded_by_reset",
    "sql_excluded_by_reset",
    "sql_insert_reset",
    "sql_latest_reset_at",
]
