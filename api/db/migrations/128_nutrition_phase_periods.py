"""128 - fases do dia da nutricao: periodos de refeed/diet break e dias fixos de refeed (#385, L93c2).

    nutrition_phase_periods
      id            BIGINT AUTO_INCREMENT PK
      user_id       BIGINT NOT NULL -> users(id) ON DELETE CASCADE
      kind          ENUM('refeed','diet_break') NOT NULL
      starts_on     DATE NOT NULL      primeiro dia (fuso do aluno)
      ends_on       DATE NOT NULL      ultimo dia (inclusive)
      created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
      cancelled_at  DATETIME NULL      NULL = ativo; cancelar nao apaga
      KEY idx_npp_user_period (user_id, starts_on, ends_on)

    nutrition_plans
      + refeed_weekdays VARCHAR(16) NULL DEFAULT NULL   dias da semana (0=segunda), ex. "5,6"

`nutrition_plans.diet_break_pattern` (078) NAO e alterada: passa a guardar o protocolo.

Decisoes (mesmo padrao da 094 e da 123): sem UNIQUE de periodo (sobreposicao e regra de intervalo, validada na
aplicacao); FK so para `users` (nunca `exercise_catalog`, a 028 recusa); ADD COLUMN com ALGORITHM=INSTANT; NULL
sem backfill (nenhum comportamento muda sem refeed configurado).

`plan(db)` so LE `information_schema`; `up(db)` executa o plano; `down(db)`/`plan_down(db)` sao o inverso.
Tabela ausente -> CREATE; coluna ausente -> ADD; forma divergente -> erro antes do primeiro statement;
convergido -> 0 statements; `users`/`nutrition_plans` ausentes: erro numa execucao real, aceito em DRY-RUN.

Data API: sem PREPARE/SET/USE/multi-statement; um statement por chamada; nenhuma literal com dois-pontos;
modulo autocontido.
"""

from __future__ import annotations

import re

TABLE = "nutrition_phase_periods"
USERS_TABLE = "users"
PLANS_TABLE = "nutrition_plans"
COLUMN = "refeed_weekdays"
COLUMN_DDL = "VARCHAR(16) NULL DEFAULT NULL"
EXPECTED_COLUMN_TYPE = "varchar(16)"

KIND_VALUES: tuple[str, ...] = ("refeed", "diet_break")
_ENUM_SQL = "ENUM(" + ",".join(f"'{v}'" for v in KIND_VALUES) + ")"
EXPECTED_KIND_TYPE = "enum(" + ",".join(f"'{v}'" for v in KIND_VALUES) + ")"

IDX_USER_PERIOD = "idx_npp_user_period"
FK_USER = "fk_npp_user"

CREATE_SQL = f"""
CREATE TABLE IF NOT EXISTS {TABLE} (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  user_id BIGINT NOT NULL,
  kind {_ENUM_SQL} NOT NULL,
  starts_on DATE NOT NULL,
  ends_on DATE NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  cancelled_at DATETIME NULL,
  KEY {IDX_USER_PERIOD} (user_id, starts_on, ends_on),
  CONSTRAINT {FK_USER} FOREIGN KEY (user_id) REFERENCES {USERS_TABLE}(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
"""

DROP_TABLE_SQL = f"DROP TABLE IF EXISTS {TABLE}"
ADD_COLUMN_SQL = f"ALTER TABLE {PLANS_TABLE} ADD COLUMN {COLUMN} {COLUMN_DDL}, ALGORITHM=INSTANT"
DROP_COLUMN_SQL = f"ALTER TABLE {PLANS_TABLE} DROP COLUMN {COLUMN}"

# coluna -> (tipo normalizado, IS_NULLABLE)
EXPECTED_COLUMNS: dict[str, tuple[str, str]] = {
    "id": ("bigint", "NO"),
    "user_id": ("bigint", "NO"),
    "kind": (EXPECTED_KIND_TYPE, "NO"),
    "starts_on": ("date", "NO"),
    "ends_on": ("date", "NO"),
    "created_at": ("datetime", "NO"),
    "cancelled_at": ("datetime", "YES"),
}
EXPECTED_INDEX_COLUMNS = ("user_id", "starts_on", "ends_on")

_INT_DISPLAY_WIDTH_RE = re.compile(r"^(tinyint|smallint|mediumint|int|bigint)\((?!1\))\d+\)")


class NutritionPhasePeriodsError(Exception):
    """Estado incompativel; nenhum statement desta execucao foi aplicado."""


def _fail(message: str) -> None:
    raise NutritionPhasePeriodsError(f"128: {message}. Nenhum statement executado.")


def _text(value) -> str:
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8")
    return "" if value is None else str(value)


def _normalize_type(column_type) -> str:
    text = "".join(_text(column_type).split()).lower()
    return _INT_DISPLAY_WIDTH_RE.sub(r"\1", text)


def _read(db):
    """({tabela: ENGINE}, {(tabela, coluna): linha}, [linhas do indice])."""
    names = (TABLE, USERS_TABLE, PLANS_TABLE)
    placeholders = ", ".join(["%s"] * len(names))
    engines = {
        _text(row["TABLE_NAME"]): _text(row["ENGINE"])
        for row in db.query(
            "SELECT TABLE_NAME, ENGINE FROM information_schema.TABLES "
            f"WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN ({placeholders})",
            names,
        )
    }
    columns = {
        (_text(row["TABLE_NAME"]), _text(row["COLUMN_NAME"])): row
        for row in db.query(
            "SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_KEY, COLUMN_DEFAULT "
            f"FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN ({placeholders}) "
            "AND (TABLE_NAME IN (%s, %s) OR COLUMN_NAME = %s)",
            (*names, TABLE, USERS_TABLE, COLUMN),
        )
    }
    index_rows = db.query(
        "SELECT INDEX_NAME, SEQ_IN_INDEX, COLUMN_NAME FROM information_schema.STATISTICS "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s AND INDEX_NAME = %s",
        (TABLE, IDX_USER_PERIOD),
    )
    return engines, columns, list(index_rows)


def _check_users(engines, columns) -> None:
    if engines[USERS_TABLE].lower() != "innodb":
        _fail(f"{USERS_TABLE} usa ENGINE={engines[USERS_TABLE]}, esperado InnoDB")
    info = columns.get((USERS_TABLE, "id"))
    if info is None:
        _fail(f"{USERS_TABLE}.id nao existe")
    if _normalize_type(info["COLUMN_TYPE"]) != "bigint":
        _fail(f"{USERS_TABLE}.id e {_text(info['COLUMN_TYPE'])}, esperado bigint")
    if _text(info["COLUMN_KEY"]) != "PRI":
        _fail(f"{USERS_TABLE}.id nao e PRIMARY KEY")


def _check_table(engines, columns, index_rows) -> None:
    if engines[TABLE].lower() != "innodb":
        _fail(f"{TABLE} usa ENGINE={engines[TABLE]}, esperado InnoDB")
    for name, (expected_type, expected_nullable) in EXPECTED_COLUMNS.items():
        info = columns.get((TABLE, name))
        if info is None:
            _fail(f"{TABLE}.{name} nao existe")
        if _normalize_type(info["COLUMN_TYPE"]) != expected_type:
            _fail(f"{TABLE}.{name} e {_text(info['COLUMN_TYPE'])}, esperado {expected_type}")
        if _text(info["IS_NULLABLE"]) != expected_nullable:
            _fail(f"{TABLE}.{name} tem IS_NULLABLE={_text(info['IS_NULLABLE'])}, esperado {expected_nullable}")
    found = tuple(_text(r["COLUMN_NAME"]) for r in sorted(index_rows, key=lambda r: int(r["SEQ_IN_INDEX"])))
    if found != EXPECTED_INDEX_COLUMNS:
        _fail(f"{TABLE}.{IDX_USER_PERIOD} cobre {found}, esperado {EXPECTED_INDEX_COLUMNS}")


def _check_column(info) -> None:
    found = _normalize_type(info["COLUMN_TYPE"])
    nullable = _text(info["IS_NULLABLE"]).upper()
    default = info.get("COLUMN_DEFAULT")
    if found != EXPECTED_COLUMN_TYPE or nullable != "YES" or default is not None:
        _fail(
            f"{PLANS_TABLE}.{COLUMN} e {found} (nullable={nullable}, default={default!r}), "
            f"esperado {EXPECTED_COLUMN_TYPE} NULL DEFAULT NULL"
        )


def plan(db) -> list[tuple[str, tuple | None]]:
    """Somente leitura. Devolve [(sql, params)] a executar, na ordem."""
    engines, columns, index_rows = _read(db)
    dry_run = bool(getattr(db, "dry_run", False))
    statements: list[tuple[str, tuple | None]] = []

    if USERS_TABLE not in engines:
        if not dry_run:
            _fail(f"tabela {USERS_TABLE} nao existe")
        statements.append((CREATE_SQL, None))
    else:
        _check_users(engines, columns)
        if TABLE in engines:
            _check_table(engines, columns, index_rows)
        else:
            statements.append((CREATE_SQL, None))

    if PLANS_TABLE not in engines:
        if not dry_run:
            _fail(f"tabela {PLANS_TABLE} nao existe")
        statements.append((ADD_COLUMN_SQL, None))
    else:
        info = columns.get((PLANS_TABLE, COLUMN))
        if info is None:
            statements.append((ADD_COLUMN_SQL, None))
        else:
            _check_column(info)
    return statements


def plan_down(db) -> list[tuple[str, tuple | None]]:
    """Inverso de `plan`: solta a coluna (se existe) e a tabela (se existe)."""
    engines, columns, _index_rows = _read(db)
    statements: list[tuple[str, tuple | None]] = []
    if PLANS_TABLE in engines and (PLANS_TABLE, COLUMN) in columns:
        statements.append((DROP_COLUMN_SQL, None))
    if TABLE in engines:
        statements.append((DROP_TABLE_SQL, None))
    return statements


def up(db):
    for sql, params in plan(db):
        db.execute(sql, params)


def down(db):
    for sql, params in plan_down(db):
        db.execute(sql, params)
