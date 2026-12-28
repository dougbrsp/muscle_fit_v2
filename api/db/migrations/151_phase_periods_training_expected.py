"""151 - "vai treinar nesses dias?" no refeed e na pausa (issue #695, `app/nutrition_phase_periods`).

    nutrition_phase_periods + training_expected TINYINT(1) NULL

NULL = nao informado (todo periodo existente fica assim, sem backfill): a meta segue como antes. Sem FK, sem `AFTER`
(ver 028 e 058).

Fluxo (padrao da 149): `plan(db)` so LE `information_schema`; `up(db)` executa o plano; coluna ja correta -> nada
(reexecucao: 0 statements); coluna com outro tipo/nulabilidade ou tabela ausente -> `PhaseTrainingExpectedError` ANTES
do primeiro statement. Em DRY-RUN (`db.dry_run`) a tabela ausente planeja o ADD e segue.

Rollback: `down(db)` = `DROP COLUMN` se existir (os periodos ficam; todos voltam a valer como nao informado).
Migracao aplicada nunca e editada (checksum): ajuste vira migracao nova.

Data API: sem PREPARE/SET/multi-statement; um statement por chamada; modulo autocontido.
"""

from __future__ import annotations

TABLE = "nutrition_phase_periods"
COLUMN = "training_expected"
COLUMN_TYPE = "tinyint(1)"
ADD_SQL = f"ALTER TABLE {TABLE} ADD COLUMN {COLUMN} TINYINT(1) NULL"
DROP_SQL = f"ALTER TABLE {TABLE} DROP COLUMN {COLUMN}"


class PhaseTrainingExpectedError(Exception):
    """Estado incompativel; nenhum statement desta execucao foi aplicado."""


def _fail(message: str) -> None:
    raise PhaseTrainingExpectedError(f"151: {message}. Nenhum statement executado.")


def _text(value) -> str:
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8")
    return "" if value is None else str(value)


def _read(db) -> tuple[bool, dict | None]:
    """(tabela existe?, linha da coluna em information_schema ou None)."""
    tables = db.query(
        "SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s",
        (TABLE,),
    )
    rows = db.query(
        "SELECT COLUMN_TYPE, IS_NULLABLE FROM information_schema.COLUMNS "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s AND COLUMN_NAME = %s",
        (TABLE, COLUMN),
    )
    return bool(list(tables)), next(iter(rows), None)


def plan(db) -> list[tuple[str, tuple | None]]:
    """Somente leitura. Devolve [(sql, params)] a executar, na ordem."""
    table, row = _read(db)
    if not table:
        if not getattr(db, "dry_run", False):  # em DRY-RUN as tabelas de migracoes anteriores ainda nao existem
            _fail(f"tabela {TABLE} nao existe")
        return [(ADD_SQL, None)]
    if row is None:
        return [(ADD_SQL, None)]
    found = _text(row["COLUMN_TYPE"]).strip().lower()
    if found != COLUMN_TYPE:
        _fail(f"{TABLE}.{COLUMN} e {found}, esperado {COLUMN_TYPE}")
    if _text(row["IS_NULLABLE"]).upper() != "YES":
        _fail(f"{TABLE}.{COLUMN} tem IS_NULLABLE={_text(row['IS_NULLABLE'])}, esperado YES")
    return []


def plan_down(db) -> list[tuple[str, tuple | None]]:
    """Inverso de `plan`: DROP COLUMN so se a coluna existir."""
    table, row = _read(db)
    return [(DROP_SQL, None)] if table and row is not None else []


def up(db):
    for sql, params in plan(db):
        db.execute(sql, params)


def down(db):
    for sql, params in plan_down(db):
        db.execute(sql, params)
