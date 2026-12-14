"""138 - fronteira do motor de forca (issue #508, entrega 1; dono `app/domain/strength`).

    workout_plan_templates            + training_engine ENUM('standard','strength_v1') NOT NULL DEFAULT 'standard'
    workout_plan_template_versions    + training_engine ENUM('standard','strength_v1') NOT NULL DEFAULT 'standard'
    workout_plan_template_slot_items  + set_plan_json   JSON NULL

Por que: o Modelo ganha um motor proprio (padrao | forca v1); so o `strength_v1` usa
o motor novo. Vocabulario distinto do `training_goal` (093). O plano por serie do item (top set, back-off, piramide, aquecimento)
fica em JSON, validado pelo dono (`set_plan.py`).

Decisoes do DDL (padrao da 093 e da 127):

1. **Default `standard`** (motor padrao): todo Modelo/versao existente fica como esta; nenhuma
   versao espuria nasce (a forma canonica so traz o motor quando difere do padrao).
2. **`set_plan_json` NULL, sem backfill**: item antigo = sem plano por serie.
3. **Sem FK, sem `AFTER`** (ver 028 e 058): as colunas vao para o fim.
4. Independe de `training_goal` (093): o objetivo `strength` antigo nao muda.

Fluxo (padrao da 127): `plan(db)` so LE `information_schema`; `up(db)` executa o
plano; coluna ja correta -> nada (reexecucao: 0 statements); coluna com outro
tipo/nulabilidade ou tabela ausente -> `MotorForcaFronteiraError` ANTES do
primeiro statement. Excecao (padrao da 105): em DRY-RUN (`db.dry_run`) a tabela
ausente planeja o ADD e segue, pois o lote simulado nao criou as anteriores.

Rollback: `down(db)` = 1 `DROP COLUMN` por coluna existente (perde o motor
`strength_v1` dos Modelos e os planos por serie; o motor volta ao padrao).
Migracao aplicada nunca e editada (checksum): ajuste vira migracao nova.

Data API: sem PREPARE/SET/multi-statement; um statement por chamada; modulo
autocontido (nao importa codigo do app).
"""

from __future__ import annotations

ENGINE_TYPE = "enum('standard','strength_v1')"
ENGINE_DEFAULT = "standard"
# So a palavra-chave do tipo vai em maiusculas; os valores do ENUM ficam em minusculas.
ENGINE_DDL = "ENUM('standard','strength_v1')"

# (tabela, coluna, tipo esperado, IS_NULLABLE esperado, DDL da coluna)
COLUMNS = (
    (
        "workout_plan_templates",
        "training_engine",
        ENGINE_TYPE,
        "NO",
        f"{ENGINE_DDL} NOT NULL DEFAULT '{ENGINE_DEFAULT}'",
    ),
    (
        "workout_plan_template_versions",
        "training_engine",
        ENGINE_TYPE,
        "NO",
        f"{ENGINE_DDL} NOT NULL DEFAULT '{ENGINE_DEFAULT}'",
    ),
    ("workout_plan_template_slot_items", "set_plan_json", "json", "YES", "JSON NULL"),
)


class MotorForcaFronteiraError(Exception):
    """Estado incompativel; nenhum statement desta execucao foi aplicado."""


def _fail(message: str) -> None:
    raise MotorForcaFronteiraError(f"138: {message}. Nenhum statement executado.")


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
