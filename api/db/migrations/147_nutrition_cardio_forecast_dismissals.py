"""147 - dispensa manual da previsao do extra de cardio do modo NEAT, por dia (#606, ADR 0084).

    nutrition_cardio_forecast_dismissals
      id          BIGINT AUTO_INCREMENT PK
      user_id     BIGINT NOT NULL -> users(id) ON DELETE CASCADE
      local_date  DATE NOT NULL        dia local do aluno em que a previsao foi dispensada
      created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
      UNIQUE uq_ncfd_user_day (user_id, local_date)

Decisoes (mesmo padrao da 129): aditiva; FK so para `users`; um registro por dia (UNIQUE); desfazer apaga a linha.
A dispensa so remove a previsao daquele dia: o historico (as sessoes reais) nao muda.

`plan(db)` so LE `information_schema`; `up(db)` executa o plano; `down(db)`/`plan_down(db)` sao o inverso.
Tabela ausente -> CREATE; forma divergente -> erro antes do primeiro statement; convergido -> 0 statements;
`users` ausente: erro numa execucao real, aceito em DRY-RUN.

Data API: sem PREPARE/SET/USE/multi-statement; um statement por chamada; nenhuma literal com dois-pontos;
modulo autocontido.
"""

from __future__ import annotations

import re

TABLE = "nutrition_cardio_forecast_dismissals"
USERS_TABLE = "users"

UQ_USER_DAY = "uq_ncfd_user_day"
FK_USER = "fk_ncfd_user"

CREATE_SQL = f"""
CREATE TABLE IF NOT EXISTS {TABLE} (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  user_id BIGINT NOT NULL,
  local_date DATE NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY {UQ_USER_DAY} (user_id, local_date),
  CONSTRAINT {FK_USER} FOREIGN KEY (user_id) REFERENCES {USERS_TABLE}(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
"""

DROP_TABLE_SQL = f"DROP TABLE IF EXISTS {TABLE}"

# coluna -> (tipo normalizado, IS_NULLABLE)
EXPECTED_COLUMNS: dict[str, tuple[str, str]] = {
    "id": ("bigint", "NO"),
    "user_id": ("bigint", "NO"),
    "local_date": ("date", "NO"),
    "created_at": ("datetime", "NO"),
}
EXPECTED_INDEX_COLUMNS = ("user_id", "local_date")

_INT_DISPLAY_WIDTH_RE = re.compile(r"^(tinyint|smallint|mediumint|int|bigint)\((?!1\))\d+\)")


class NutritionCardioForecastDismissalsError(Exception):
    """Estado incompativel; nenhum statement desta execucao foi aplicado."""


def _fail(message: str) -> None:
    raise NutritionCardioForecastDismissalsError(f"147: {message}. Nenhum statement executado.")


def _text(value) -> str:
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8")
    return "" if value is None else str(value)


def _normalize_type(column_type) -> str:
    text = "".join(_text(column_type).split()).lower()
    return _INT_DISPLAY_WIDTH_RE.sub(r"\1", text)


def _read(db):
    """({tabela: ENGINE}, {(tabela, coluna): linha}, [linhas do indice unico])."""
    names = (TABLE, USERS_TABLE)
    engines = {
        _text(row["TABLE_NAME"]): _text(row["ENGINE"])
        for row in db.query(
            "SELECT TABLE_NAME, ENGINE FROM information_schema.TABLES "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN (%s, %s)",
            names,
        )
    }
    columns = {
        (_text(row["TABLE_NAME"]), _text(row["COLUMN_NAME"])): row
        for row in db.query(
            "SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_KEY "
            "FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN (%s, %s)",
            names,
        )
    }
    index_rows = db.query(
        "SELECT INDEX_NAME, SEQ_IN_INDEX, COLUMN_NAME, NON_UNIQUE FROM information_schema.STATISTICS "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s AND INDEX_NAME = %s",
        (TABLE, UQ_USER_DAY),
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
    ordered = sorted(index_rows, key=lambda r: int(r["SEQ_IN_INDEX"]))
    found = tuple(_text(r["COLUMN_NAME"]) for r in ordered)
    if found != EXPECTED_INDEX_COLUMNS or any(int(r["NON_UNIQUE"]) != 0 for r in ordered):
        _fail(f"{TABLE}.{UQ_USER_DAY} cobre {found}, esperado UNIQUE {EXPECTED_INDEX_COLUMNS}")


def plan(db) -> list[tuple[str, tuple | None]]:
    """Somente leitura. Devolve [(sql, params)] a executar, na ordem."""
    engines, columns, index_rows = _read(db)
    if USERS_TABLE not in engines:
        if not bool(getattr(db, "dry_run", False)):
            _fail(f"tabela {USERS_TABLE} nao existe")
        return [(CREATE_SQL, None)]
    _check_users(engines, columns)
    if TABLE in engines:
        _check_table(engines, columns, index_rows)
        return []
    return [(CREATE_SQL, None)]


def plan_down(db) -> list[tuple[str, tuple | None]]:
    """Inverso de `plan`: solta a tabela (se existe)."""
    engines, _columns, _index_rows = _read(db)
    return [(DROP_TABLE_SQL, None)] if TABLE in engines else []


def up(db):
    for sql, params in plan(db):
        db.execute(sql, params)


def down(db):
    for sql, params in plan_down(db):
        db.execute(sql, params)
