"""132 - OAuth do servidor MCP (#417, lote 4).

Uma conexao OAuth e uma linha de `mcp_tokens` com kind='oauth' (dominios, acesso, revogacao e teto
iguais aos do token pessoal). O `token_hash` dessa linha e o hash de um aleatorio descartado: nunca
autentica. Os tokens emitidos ficam em `mcp_oauth_tokens`.

    mcp_tokens (+3 colunas)
      kind             VARCHAR(8) NOT NULL DEFAULT 'pessoal'   'pessoal' | 'oauth'
      oauth_client_id  VARCHAR(512) NULL
      client_name      VARCHAR(255) NULL

    mcp_oauth_clients
      id BIGINT PK, client_id VARCHAR(512) UNIQUE, registration VARCHAR(8) 'cimd' | 'dcr',
      client_name, client_uri, redirect_uris TEXT (JSON), metadata_fetched_at, created_at

    mcp_oauth_requests
      id CHAR(43) PK aleatorio (bin), client_id (bin), redirect_uri, code_challenge, state, resource, scope,
      expires_at, user_id NULL -> users ON DELETE CASCADE, granted_domains NULL, granted_access NULL
      (o que o consentimento escolheu; a conexao nasce so na troca do codigo), code_hash CHAR(64)
      NULL UNIQUE, code_expires_at NULL, connection_id NULL, used_at NULL, created_at

Identificadores (`mcp_oauth_requests.id`, `client_id` das duas tabelas e `mcp_tokens.oauth_client_id`)
em utf8mb4_0900_bin: comparacao exata, sem igualar maiusculas/minusculas nem acentos.

    mcp_oauth_tokens
      id BIGINT PK, token_hash CHAR(64) UNIQUE, kind VARCHAR(8) 'access' | 'refresh',
      connection_id -> mcp_tokens(id) ON DELETE CASCADE, expires_at, revoked_at NULL,
      replaced_by NULL (id do refresh que substituiu este), created_at, INDEX (connection_id)

Aditiva e idempotente: so cria o que falta. `plan(db)` so LE `information_schema`.
Data API: um statement por chamada, sem literal com dois-pontos; modulo autocontido.
"""

from __future__ import annotations

BASE_TABLE = "mcp_tokens"

COLUMNS: tuple[tuple[str, str], ...] = (
    ("kind", "VARCHAR(8) NOT NULL DEFAULT 'pessoal'"),
    ("oauth_client_id", "VARCHAR(512) COLLATE utf8mb4_0900_bin NULL"),
    ("client_name", "VARCHAR(255) NULL"),
)

_TAIL = ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci"

# Ordem de criacao (drop na ordem inversa).
TABLES: tuple[tuple[str, str], ...] = (
    (
        "mcp_oauth_clients",
        """
CREATE TABLE IF NOT EXISTS mcp_oauth_clients (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  client_id VARCHAR(512) COLLATE utf8mb4_0900_bin NOT NULL,
  registration VARCHAR(8) NOT NULL,
  client_name VARCHAR(255) NULL,
  client_uri VARCHAR(2048) NULL,
  redirect_uris TEXT NOT NULL,
  metadata_fetched_at DATETIME NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_mcp_oauth_clients_client (client_id)
"""
        + _TAIL,
    ),
    (
        "mcp_oauth_requests",
        """
CREATE TABLE IF NOT EXISTS mcp_oauth_requests (
  id CHAR(43) COLLATE utf8mb4_0900_bin NOT NULL PRIMARY KEY,
  client_id VARCHAR(512) COLLATE utf8mb4_0900_bin NOT NULL,
  redirect_uri TEXT NOT NULL,
  code_challenge VARCHAR(128) NOT NULL,
  state TEXT NULL,
  resource VARCHAR(2048) NULL,
  scope VARCHAR(1024) NULL,
  expires_at DATETIME NOT NULL,
  user_id BIGINT NULL,
  granted_domains VARCHAR(255) NULL,
  granted_access VARCHAR(8) NULL,
  code_hash CHAR(64) NULL,
  code_expires_at DATETIME NULL,
  connection_id BIGINT NULL,
  used_at DATETIME NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_mcp_oauth_requests_code (code_hash),
  KEY idx_mcp_oauth_requests_expires (expires_at),
  CONSTRAINT fk_mcp_oauth_requests_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
"""
        + _TAIL,
    ),
    (
        "mcp_oauth_tokens",
        """
CREATE TABLE IF NOT EXISTS mcp_oauth_tokens (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  token_hash CHAR(64) NOT NULL,
  kind VARCHAR(8) NOT NULL,
  connection_id BIGINT NOT NULL,
  expires_at DATETIME NOT NULL,
  revoked_at DATETIME NULL,
  replaced_by BIGINT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_mcp_oauth_tokens_hash (token_hash),
  KEY idx_mcp_oauth_tokens_connection (connection_id),
  CONSTRAINT fk_mcp_oauth_tokens_connection FOREIGN KEY (connection_id) REFERENCES mcp_tokens(id) ON DELETE CASCADE
"""
        + _TAIL,
    ),
)


class McpOAuthMigrationError(Exception):
    """Estado incompativel; nenhum statement desta execucao foi aplicado."""


def _table_exists(db, table: str) -> bool:
    return bool(
        db.query(
            "SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s",
            (table,),
        )
    )


def _column_exists(db, column: str) -> bool:
    return bool(
        db.query(
            "SELECT COLUMN_NAME FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s AND COLUMN_NAME = %s",
            (BASE_TABLE, column),
        )
    )


def add_column_sql(column: str, ddl: str) -> str:
    return f"ALTER TABLE {BASE_TABLE} ADD COLUMN {column} {ddl}"


def plan(db) -> list[tuple[str, tuple | None]]:
    """Somente leitura. Devolve [(sql, params)] a executar, na ordem."""
    base = _table_exists(db, BASE_TABLE)
    if not base and not getattr(db, "dry_run", False):
        raise McpOAuthMigrationError(
            f"132: tabela {BASE_TABLE} nao existe. Nenhum statement executado."
        )
    steps: list[tuple[str, tuple | None]] = [
        (add_column_sql(col, ddl), None)
        for col, ddl in COLUMNS
        if not base or not _column_exists(db, col)
    ]
    steps += [(sql, None) for table, sql in TABLES if not _table_exists(db, table)]
    return steps


def plan_down(db) -> list[tuple[str, tuple | None]]:
    steps: list[tuple[str, tuple | None]] = [
        (f"DROP TABLE IF EXISTS {table}", None)
        for table, _ in reversed(TABLES)
        if _table_exists(db, table)
    ]
    if _table_exists(db, BASE_TABLE):
        steps += [
            (f"ALTER TABLE {BASE_TABLE} DROP COLUMN {col}", None)
            for col, _ in COLUMNS
            if _column_exists(db, col)
        ]
    return steps


def up(db):
    for sql, params in plan(db):
        db.execute(sql, params)


def down(db):
    for sql, params in plan_down(db):
        db.execute(sql, params)
