"""139 - escrita do MCP por secao (issue #526; dono das secoes `app/mcp_tokens.py`).

    mcp_tokens          + write_sections         VARCHAR(255) NOT NULL DEFAULT ''   (CSV de secoes)
    mcp_oauth_requests  + granted_write_sections VARCHAR(255) NOT NULL DEFAULT ''   (CSV de secoes)

`mcp_tokens` guarda tanto o token pessoal quanto a conexao OAuth (kind='oauth'); o pedido OAuth guarda
o que o consentimento escolheu ate a troca do codigo.

Backfill (idempotente: roda em toda execucao, so em quem ainda tem secoes vazias; o ALTER faz commit
implicito, entao um UPDATE que falhou e refeito na reexecucao, que depois do primeiro nao afeta nenhuma linha): todo registro com
access/granted_access = 'write' recebe as secoes que ja escrevia, limitadas aos dominios concedidos:
treino -> treino_ao_vivo,exercicios; nutricao -> nutricao; evolucao -> evolucao. `alimentos_receitas`
(nova) nasce desmarcada. O snapshot abaixo e historico: a lista vigente vive em `app/mcp_tokens.py`.
Dominios e secoes sao CSV; `FIND_IN_SET` lida com a lista.

Sem FK e sem `AFTER` (ver 028 e 058). Fluxo (padrao da 138): `plan(db)` so LE `information_schema`;
coluna com tipo/nulabilidade diferente ou tabela ausente -> `McpSecoesEscritaError` ANTES do primeiro
statement; em DRY-RUN a tabela ausente planeja o ADD e o backfill e segue.

Rollback: `down(db)` = 1 `DROP COLUMN` por coluna existente (as conexoes ficam sem secoes: escrita
some ate o usuario marcar de novo). Migracao aplicada nunca e editada (checksum).
Data API: um statement por chamada, sem literal com dois-pontos; modulo autocontido.
"""

from __future__ import annotations

# (tabela, coluna, coluna de dominios, coluna de acesso)
COLUMNS = (
    ("mcp_tokens", "write_sections", "domains", "access"),
    ("mcp_oauth_requests", "granted_write_sections", "granted_domains", "granted_access"),
)
COLUMN_TYPE = "varchar(255)"
COLUMN_DDL = "VARCHAR(255) NOT NULL DEFAULT ''"

# Snapshot do que cada dominio escrevia antes das secoes (ordem canonica das secoes).
LEGACY_SECTIONS_BY_DOMAIN = (
    ("treino", "treino_ao_vivo,exercicios"),
    ("nutricao", "nutricao"),
    ("evolucao", "evolucao"),
)


class McpSecoesEscritaError(Exception):
    """Estado incompativel; nenhum statement desta execucao foi aplicado."""


def _fail(message: str) -> None:
    raise McpSecoesEscritaError(f"139: {message}. Nenhum statement executado.")


def _text(value) -> str:
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8")
    return "" if value is None else str(value)


def backfill_sql(table: str, column: str, domains: str, access: str) -> str:
    partes = ", ".join(f"IF(FIND_IN_SET('{d}', {domains}), '{s}', NULL)" for d, s in LEGACY_SECTIONS_BY_DOMAIN)
    return f"UPDATE {table} SET {column} = CONCAT_WS(',', {partes}) WHERE {access} = 'write' AND {column} = ''"


def _read(db) -> tuple[set[str], dict[tuple[str, str], dict]]:
    wanted = sorted({t for t, *_ in COLUMNS})
    marks = ",".join(["%s"] * len(wanted))
    tables = {
        _text(r["TABLE_NAME"])
        for r in db.query(
            f"SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN ({marks})",
            tuple(wanted),
        )
    }
    names = sorted({c for _, c, *_ in COLUMNS})
    cmarks = ",".join(["%s"] * len(names))
    found: dict[tuple[str, str], dict] = {}
    for r in db.query(
        "SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE FROM information_schema.COLUMNS "
        f"WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN ({marks}) AND COLUMN_NAME IN ({cmarks})",
        tuple(wanted) + tuple(names),
    ):
        found[(_text(r["TABLE_NAME"]), _text(r["COLUMN_NAME"]))] = r
    return tables, found


def plan(db) -> list[tuple[str, tuple | None]]:
    """Somente leitura. Devolve [(sql, params)] a executar, na ordem."""
    tables, found = _read(db)
    dry_run = bool(getattr(db, "dry_run", False))
    statements: list[tuple[str, tuple | None]] = []
    for table, column, domains, access in COLUMNS:
        row = found.get((table, column))
        if table not in tables and not dry_run:
            _fail(f"tabela {table} nao existe")
        if row is None:
            statements.append((f"ALTER TABLE {table} ADD COLUMN {column} {COLUMN_DDL}", None))
            statements.append((backfill_sql(table, column, domains, access), None))
            continue
        found_type = _text(row["COLUMN_TYPE"]).strip().lower()
        if found_type != COLUMN_TYPE:
            _fail(f"{table}.{column} e {found_type}, esperado {COLUMN_TYPE}")
        if _text(row["IS_NULLABLE"]).upper() != "NO":
            _fail(f"{table}.{column} tem IS_NULLABLE={_text(row['IS_NULLABLE'])}, esperado NO")
        statements.append((backfill_sql(table, column, domains, access), None))  # reexecucao apos falha do UPDATE
    return statements


def plan_down(db) -> list[tuple[str, tuple | None]]:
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
