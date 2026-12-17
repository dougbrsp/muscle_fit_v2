"""Motor de forca (#508, entrega 5): o historico de forca fora da progressao de hipertrofia.

DONO da regra "esta execucao vem de item de ficha com plano por serie?"
(decisao do usuario de 2026-12-17). Python puro; o leitor do item atual
(`current_item_is_strength`) recebe o cursor do chamador.

A execucao de item com `set_plan_json` (o mesmo criterio da sessao,
`strength.live.read_plan`, via `exercises.workout_plan_exercise_id`):

- EXCLUI: a progressao de hipertrofia (veredito, lote, painel sem
  progressao, progressoes por sessao, sessoes recentes da IA) e, quando o
  item atual NAO e de forca, a sessao anterior do Modo Treino e o veredito do
  briefing (item de forca le o historico completo: `sql_progression_reference`).
- MANTEM: e1RM, recorde, recuperacao e o painel de forca. Por isso a regra
  NAO mora em `form_practice.sql_counts_for_progression`, que tambem protege
  recorde e e1RM.

Treino livre (`workout_plan_exercise_id` NULL) nao e forca.
"""

from __future__ import annotations

import re

_SQL_ALIAS_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def sql_counts_for_hypertrophy_progression(alias: str) -> str:
    """A linha `alias` de `exercises` NAO veio de item de ficha com plano por
    serie (motor de forca). Subconsulta propria (o leitor nao precisa do JOIN
    com `workout_plan_exercises`), sem parametro, `{}` nem `%`: entra em
    templates com `.format` e `%s` posicionais sem mexer nos parametros."""
    if not _SQL_ALIAS_RE.match(alias or ""):
        raise ValueError(f"Alias SQL invalido para o historico de forca: {alias!r}")
    inner = f"{alias}_sp"
    return (
        f"NOT EXISTS (SELECT 1 FROM workout_plan_exercises {inner} "
        f"WHERE {inner}.id = {alias}.workout_plan_exercise_id AND {inner}.set_plan_json IS NOT NULL)"
    )


# Leitor por item (#508 E5, decisao do Tech Lead): a referencia de um item de
# FORCA e o historico completo (inclusive a sessao de forca anterior); so item
# de hipertrofia ou treino livre filtra. Classificacao do item atual: a linha
# `exercises` da sessao (a 1a pela ordem, se o exercicio repetir) e, sem ela
# (antes da 1a serie), a linha da ficha da sessao (mesmo caminho do objetivo).
CURRENT_ITEM_FROM_SESSION_ROW_SQL = (
    "SELECT wpe.set_plan_json IS NOT NULL AS is_strength FROM exercises e "
    "LEFT JOIN workout_plan_exercises wpe ON wpe.id = e.workout_plan_exercise_id "
    "LEFT JOIN exercise_legacy_id_map elm ON elm.old_exercise_id = e.mapping_id "
    "WHERE e.activity_id = %s AND COALESCE(elm.canonical_exercise_id, e.mapping_id) = %s "
    "ORDER BY e.sequence ASC, e.id ASC LIMIT 1"
)
CURRENT_ITEM_FROM_PLAN_SQL = (
    "SELECT wpe.set_plan_json IS NOT NULL AS is_strength FROM activities a "
    "JOIN workout_plan_exercises wpe ON wpe.plan_id = a.workout_plan_id "
    "LEFT JOIN exercise_legacy_id_map elm ON elm.old_exercise_id = wpe.mapping_id "
    "WHERE a.id = %s AND COALESCE(elm.canonical_exercise_id, wpe.mapping_id) = %s "
    "ORDER BY wpe.sequence ASC, wpe.id ASC LIMIT 1"
)


def is_strength_item(set_plan: object) -> bool:
    """Item de ficha (ja lido, `set_plan` canonico ou `None`) e do motor de forca.
    A gravacao guarda plano vazio como NULL, o mesmo criterio do `IS NOT NULL`."""
    return bool(set_plan)


def current_item_is_strength(cur: object, activity_id: object, canonical_mapping_id: object) -> bool:
    """O item do exercicio na sessao `activity_id` e de forca? Sem sessao/linha: nao."""
    if activity_id is None or canonical_mapping_id is None:
        return False
    params = (int(activity_id), int(canonical_mapping_id))
    for sql in (CURRENT_ITEM_FROM_SESSION_ROW_SQL, CURRENT_ITEM_FROM_PLAN_SQL):
        cur.execute(sql, params)
        row = cur.fetchone()
        if row:
            return bool(row.get("is_strength"))
    return False


def sql_progression_reference(alias: str, *, strength_item: bool) -> str:
    """Predicado da referencia de progressao de um item: item de forca le tudo
    (`1 = 1`); hipertrofia/livre deixam o historico de forca de fora."""
    if strength_item:
        return "1 = 1"
    return sql_counts_for_hypertrophy_progression(alias)
