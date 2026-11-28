"""127 - alternativas de exercicio por posicao do slot (issue #356, fase A).

    workout_plan_template_slot_items
      + alternatives_json  JSON NULL

Por que: cada posicao (card) de um slot passa a aceitar ate 3 opcoes de
exercicio em rotacao semanal. A linha do item continua sendo a opcao 1
(`mapping_id` + `equipment_id`); a coluna guarda so as opcoes 2 e 3, como lista
ordenada de `{mapping_id, equipment_id}`.

--- Decisoes do DDL -------------------------------------------------------

1. **JSON, nao tabela filha.** Sao no maximo 2 opcoes extras, sempre lidas e
   gravadas junto do item, nunca consultadas por si (sem JOIN, sem indice). A
   validacao do formato e do limite e do contrato da API (Pydantic) e do dono
   do motor, nao do banco.
2. **Sem FK.** `mapping_id`/`equipment_id` aqui sao dados dentro de um JSON (o
   MySQL nao tem FK em JSON) e a 028 recusa FK nova para `exercise_catalog`;
   ver 093.
3. **NULL, sem DEFAULT, sem backfill.** Item antigo = posicao com uma opcao so =
   NULL; nenhum plano ou Modelo existente muda de comportamento.
4. **Sem `AFTER`** (ver 058): a coluna vai para o fim.

Fluxo (padrao da 058/126): `plan(db)` so LE `information_schema`; `up(db)`
executa o plano; `down(db)`/`plan_down(db)` sao o inverso.

- coluna ausente -> 1 `ALTER TABLE ... ADD COLUMN`;
- coluna `json` NULL -> nada (reexecucao: 0 statements);
- outro tipo/nulabilidade, ou tabela ausente -> `TemplateItemAlternativesError`
  ANTES do primeiro statement.

`down` -> 1 `DROP COLUMN` se a coluna existe (perde as opcoes 2 e 3; a posicao
volta a ter so a opcao 1). Migracao aplicada nunca e editada (checksum): ajuste
vira migracao nova.

Data API: sem PREPARE/SET/multi-statement; um statement por chamada; modulo
autocontido (nao importa codigo do app).
"""

from __future__ import annotations

TABLE = "workout_plan_template_slot_items"
COLUMN = "alternatives_json"

ADD_COLUMN_SQL = f"ALTER TABLE {TABLE} ADD COLUMN {COLUMN} JSON NULL"
DROP_COLUMN_SQL = f"ALTER TABLE {TABLE} DROP COLUMN {COLUMN}"

EXPECTED_TYPE = "json"
EXPECTED_NULLABLE = "YES"


class TemplateItemAlternativesError(Exception):
    """Estado incompativel; nenhum statement desta execucao foi aplicado."""


def _fail(message: str) -> None:
    raise TemplateItemAlternativesError(f"127: {message}. Nenhum statement executado.")


def _text(value) -> str:
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8")
    return "" if value is None else str(value)


def _read(db) -> tuple[set[str], dict | None]:
    tables = {
        _text(row["TABLE_NAME"])
        for row in db.query(
            "SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN (%s)",
            (TABLE,),
        )
    }
    column = None
    for row in db.query(
        "SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE "
        "FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() "
        "AND TABLE_NAME IN (%s) AND COLUMN_NAME IN (%s)",
        (TABLE, COLUMN),
    ):
        if _text(row["TABLE_NAME"]) == TABLE and _text(row["COLUMN_NAME"]) == COLUMN:
            column = row
    return tables, column


def plan(db) -> list[tuple[str, tuple | None]]:
    """Somente leitura. Devolve [(sql, params)] a executar, na ordem."""
    tables, column = _read(db)
    if TABLE not in tables:
        _fail(f"tabela {TABLE} nao existe")
    if column is None:
        return [(ADD_COLUMN_SQL, None)]
    found_type = _text(column["COLUMN_TYPE"]).strip().lower()
    if found_type != EXPECTED_TYPE:
        _fail(f"{TABLE}.{COLUMN} e {found_type}, esperado {EXPECTED_TYPE}")
    if _text(column["IS_NULLABLE"]).upper() != EXPECTED_NULLABLE:
        _fail(f"{TABLE}.{COLUMN} tem IS_NULLABLE={_text(column['IS_NULLABLE'])}, esperado {EXPECTED_NULLABLE}")
    return []


def plan_down(db) -> list[tuple[str, tuple | None]]:
    """Inverso de `plan`: DROP COLUMN so se a coluna existe."""
    tables, column = _read(db)
    if TABLE in tables and column is not None:
        return [(DROP_COLUMN_SQL, None)]
    return []


def up(db):
    for sql, params in plan(db):
        db.execute(sql, params)


def down(db):
    for sql, params in plan_down(db):
        db.execute(sql, params)
