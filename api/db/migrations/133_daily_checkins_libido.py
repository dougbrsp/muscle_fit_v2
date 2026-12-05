"""133 - Libido no check-in diario (#423).

    daily_checkins.libido TINYINT NULL   (1..5 validado no CRUD, como os outros escores; sem CHECK, sem FK)

Campo so informativo: nao entra em calculo, prontidao nem sinal de recuperacao.
Aditiva e idempotente (ADD COLUMN so se faltar). `plan(db)` so LE `information_schema`.
Data API: um statement por chamada; modulo autocontido.
"""

from __future__ import annotations

TABLE = "daily_checkins"
COLUMN = "libido"
DDL = "TINYINT NULL"


class DailyCheckinsLibidoMigrationError(Exception):
    """Estado incompativel; nenhum statement desta execucao foi aplicado."""


def _table_exists(db) -> bool:
    return bool(
        db.query(
            "SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s",
            (TABLE,),
        )
    )


def _column_exists(db) -> bool:
    return bool(
        db.query(
            "SELECT COLUMN_NAME FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s AND COLUMN_NAME = %s",
            (TABLE, COLUMN),
        )
    )


def plan(db) -> list[tuple[str, tuple | None]]:
    """Somente leitura. Devolve [(sql, params)] a executar."""
    table = _table_exists(db)
    if not table and not getattr(db, "dry_run", False):
        raise DailyCheckinsLibidoMigrationError(
            f"133: tabela {TABLE} nao existe (050). Nenhum statement executado."
        )
    if table and _column_exists(db):
        return []
    return [(f"ALTER TABLE {TABLE} ADD COLUMN {COLUMN} {DDL}", None)]


def plan_down(db) -> list[tuple[str, tuple | None]]:
    if _table_exists(db) and _column_exists(db):
        return [(f"ALTER TABLE {TABLE} DROP COLUMN {COLUMN}", None)]
    return []


def up(db):
    for sql, params in plan(db):
        db.execute(sql, params)


def down(db):
    for sql, params in plan_down(db):
        db.execute(sql, params)
