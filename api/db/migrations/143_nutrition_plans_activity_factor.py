"""143 - fator de atividade informado como numero no plano alimentar (issue #587, ADR 0082; faixa em
`app/domain/nutrition/energy_expenditure.ACTIVITY_FACTOR_INPUT_*`).

    nutrition_plans  + activity_factor  DECIMAL(4,2) NULL

Por que: quem tem TMB alta e rotina pouco ativa precisa de base sem exercicio abaixo do piso da escala (1,2).
NULL = fator pela escala do nivel (todo plano existente: nada muda). Sem backfill, sem FK, sem `AFTER`
(ver 028 e 058): a coluna vai para o fim.

Fluxo (padrao da 138/141): `plan(db)` so LE `information_schema`; `up(db)` executa o plano;
coluna ja correta -> nada (reexecucao: 0 statements); coluna com outro tipo/nulabilidade
ou tabela ausente -> `ActivityFactorError` ANTES do primeiro statement. Em DRY-RUN
(`db.dry_run`) a tabela ausente planeja o ADD e segue (padrao da 105).

Rollback: `down(db)` = 1 `DROP COLUMN` se existir (os planos voltam ao fator pela escala).
Migracao aplicada nunca e editada (checksum): ajuste vira migracao nova.

Data API: sem PREPARE/SET/multi-statement; um statement por chamada; modulo autocontido.
"""

from __future__ import annotations

# (tabela, coluna, tipo esperado, IS_NULLABLE esperado, DDL da coluna)
COLUMNS = (("nutrition_plans", "activity_factor", "decimal(4,2)", "YES", "DECIMAL(4,2) NULL"),)


class ActivityFactorError(Exception):
    """Estado incompativel; nenhum statement desta execucao foi aplicado."""


def _fail(message: str) -> None:
    raise ActivityFactorError(f"143: {message}. Nenhum statement executado.")


def _text(value) -> str:
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8")
    return "" if value is None else str(value)


def _read(db) -> tuple[set[str], dict[tuple[str, str], dict]]:
    tables_wanted = sorted({t for t, *_ in COLUMNS})
    marks = ",".join(["%s"] * len(tables_wanted))
    tables = {
        _text(row["TABLE_NAME"])
        for row in db.query(
            f"SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN ({marks})",
            tuple(tables_wanted),
        )
    }
    names = sorted({c for _, c, *_ in COLUMNS})
    cmarks = ",".join(["%s"] * len(names))
    found: dict[tuple[str, str], dict] = {}
    for row in db.query(
        "SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE "
        "FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() "
        f"AND TABLE_NAME IN ({marks}) AND COLUMN_NAME IN ({cmarks})",
        tuple(tables_wanted) + tuple(names),
    ):
        found[(_text(row["TABLE_NAME"]), _text(row["COLUMN_NAME"]))] = row
    return tables, found


def plan(db) -> list[tuple[str, tuple | None]]:
    """Somente leitura. Devolve [(sql, params)] a executar, na ordem."""
    tables, found = _read(db)
    dry_run = bool(getattr(db, "dry_run", False))
    statements: list[tuple[str, tuple | None]] = []
    for table, column, ctype, nullable, ddl in COLUMNS:
        if table not in tables:
            if dry_run:  # lote em DRY-RUN: tabelas de migracoes anteriores ainda nao existem
                statements.append((f"ALTER TABLE {table} ADD COLUMN {column} {ddl}", None))
                continue
            _fail(f"tabela {table} nao existe")
        row = found.get((table, column))
        if row is None:
            statements.append((f"ALTER TABLE {table} ADD COLUMN {column} {ddl}", None))
            continue
        found_type = _text(row["COLUMN_TYPE"]).strip().lower()
        if found_type != ctype:
            _fail(f"{table}.{column} e {found_type}, esperado {ctype}")
        if _text(row["IS_NULLABLE"]).upper() != nullable:
            _fail(f"{table}.{column} tem IS_NULLABLE={_text(row['IS_NULLABLE'])}, esperado {nullable}")
    return statements


def plan_down(db) -> list[tuple[str, tuple | None]]:
    """Inverso de `plan`: DROP COLUMN so das colunas que existem."""
    tables, found = _read(db)
    return [
        (f"ALTER TABLE {table} DROP COLUMN {column}", None)
        for table, column, *_ in COLUMNS
        if table in tables and (table, column) in found
    ]


def up(db):
    for sql, params in plan(db):
        db.execute(sql, params)


def down(db):
    for sql, params in plan_down(db):
        db.execute(sql, params)
