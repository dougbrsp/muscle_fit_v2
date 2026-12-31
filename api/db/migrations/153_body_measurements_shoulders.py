"""153 - local de medida "Ombros" (`shoulders`, #743).

    body_measurements
      ~ site  ENUM(... os doze da 075 ..., 'shoulders') NOT NULL

Circunferência única em volta dos dois ombros, sem lado. Entra **no fim** do ENUM
da 075: preserva os índices internos dos valores existentes (alteração de
metadado no MySQL 8, sem reescrever linhas).

O vocabulário tem dono em `app/domain/body_measurement_sites.py`
(`MEASUREMENT_SITES`); o teste de plano desta migração compara os dois lados.
Este módulo repete a tupla porque migrações são autocontidas.

--- Fluxo -----------------------------------------------------------------

`plan(db)` só lê `information_schema`; `up(db)` executa o plano;
`down(db)`/`plan_down(db)` são o inverso, usados no DEV e nos testes (em
produção, reverter é sempre uma migração nova).

- ENUM da 075 -> 1 `MODIFY COLUMN`; ENUM desta migração -> 0 statements;
- outro ENUM, coluna ausente ou NULL permitido -> `BodyMeasurementShouldersError`
  antes do primeiro statement;
- tabela ausente: erro numa execução real; aceito em DRY-RUN;
- ENUM da 047 `NOT NULL` (075 pendente na mesma fila): erro numa execução real;
  em DRY-RUN, que não aplica a 075, lista o mesmo `MODIFY COLUMN`;
- `plan_down`: volta ao ENUM da 075 somente sem linhas `shoulders`; com o ENUM da
  047 (a 075 já desfeita) não há o que reverter.

Ordem do deploy: o schema precisa estar aplicado antes das Lambdas
(`RUN_DB_MIGRATIONS=true`); sem ele, gravar `shoulders` falha no banco.

Data API: um statement por chamada; módulo autocontido.
"""

from __future__ import annotations

TABLE = "body_measurements"
COLUMN = "site"

# ENUM da 075 (prefixo preservado) e o local acrescentado no fim.
SITES_075 = (
    "waist",
    "hip",
    "chest",
    "arm_l",
    "arm_r",
    "thigh_l",
    "thigh_r",
    "calf_l",
    "calf_r",
    "neck",
    "forearm_l",
    "forearm_r",
)
SITES_ADDED = ("shoulders",)
SITES_153 = SITES_075 + SITES_ADDED
# Os nove da 047: aceitos só pelo `down` (075 já desfeita) e pelo DRY-RUN (075 pendente).
SITES_047 = SITES_075[:9]


def _enum_values_sql(values: tuple[str, ...]) -> str:
    return ",".join(f"'{value}'" for value in values)


def _expected_type(values: tuple[str, ...]) -> str:
    return f"enum({_enum_values_sql(values)})"


EXPECTED_TYPE_BEFORE = _expected_type(SITES_075)
EXPECTED_TYPE_AFTER = _expected_type(SITES_153)

MODIFY_SQL = f"ALTER TABLE {TABLE} MODIFY COLUMN {COLUMN} ENUM({_enum_values_sql(SITES_153)}) NOT NULL"
REVERT_SQL = f"ALTER TABLE {TABLE} MODIFY COLUMN {COLUMN} ENUM({_enum_values_sql(SITES_075)}) NOT NULL"
COUNT_ADDED_SQL = f"SELECT COUNT(*) AS n FROM {TABLE} WHERE {COLUMN} IN ({', '.join(['%s'] * len(SITES_ADDED))})"


class BodyMeasurementShouldersError(Exception):
    """Estado incompatível; nenhum statement desta execução foi aplicado."""


def _fail(message: str) -> None:
    raise BodyMeasurementShouldersError(f"153: {message}. Nenhum statement executado.")


def _text(value) -> str:
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8")
    return "" if value is None else str(value)


def _normalize_type(column_type) -> str:
    return "".join(_text(column_type).split()).lower()


def _read(db) -> tuple[bool, dict | None]:
    tables = db.query(
        "SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s",
        (TABLE,),
    )
    exists = any(_text(row["TABLE_NAME"]) == TABLE for row in tables)
    if not exists:
        return False, None
    rows = db.query(
        "SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE FROM information_schema.COLUMNS "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s AND COLUMN_NAME = %s",
        (TABLE, COLUMN),
    )
    return True, (rows[0] if rows else None)


def _current_type(column: dict | None) -> str:
    if column is None:
        _fail(f"{TABLE}.{COLUMN} nao existe (a 075 precisa estar aplicada)")
    if _text(column["IS_NULLABLE"]) != "NO":
        _fail(f"{TABLE}.{COLUMN} tem IS_NULLABLE={_text(column['IS_NULLABLE'])}, esperado NO")
    current = _normalize_type(column["COLUMN_TYPE"])
    if current not in (EXPECTED_TYPE_BEFORE, EXPECTED_TYPE_AFTER):
        _fail(f"{TABLE}.{COLUMN} e {_text(column['COLUMN_TYPE'])}, esperado o ENUM da 075 ou o desta migracao")
    return current


def plan(db) -> list[tuple[str, tuple | None]]:
    """Somente leitura. Devolve [(sql, params)] a executar, na ordem."""
    exists, column = _read(db)
    if not exists:
        if bool(getattr(db, "dry_run", False)):
            return [(MODIFY_SQL, None)]
        _fail(f"tabela {TABLE} nao existe (a 075 precisa estar aplicada)")
    if (
        bool(getattr(db, "dry_run", False))
        and column is not None
        and _text(column["IS_NULLABLE"]) == "NO"
        and _normalize_type(column["COLUMN_TYPE"]) == _expected_type(SITES_047)
    ):
        return [(MODIFY_SQL, None)]
    if _current_type(column) == EXPECTED_TYPE_AFTER:
        return []
    return [(MODIFY_SQL, None)]


def plan_down(db) -> list[tuple[str, tuple | None]]:
    """Inverso de `plan`: volta ao ENUM da 075 se nenhuma linha usa o local novo."""
    exists, column = _read(db)
    if not exists or (column is not None and _normalize_type(column["COLUMN_TYPE"]) == _expected_type(SITES_047)):
        return []
    if _current_type(column) == EXPECTED_TYPE_BEFORE:
        return []
    rows = db.query(COUNT_ADDED_SQL, SITES_ADDED)
    row = rows[0] if rows else None
    used = int((row["n"] if isinstance(row, dict) else row[0]) or 0) if row is not None else 0
    if used:
        _fail(f"{used} linha(s) usam {', '.join(SITES_ADDED)}; o ENUM da 075 truncaria dados")
    return [(REVERT_SQL, None)]


def up(db):
    for sql, params in plan(db):
        db.execute(sql, params)


def down(db):
    for sql, params in plan_down(db):
        db.execute(sql, params)
