"""130 - tokens pessoais do servidor MCP (#417, lote 1: leitura).

    mcp_tokens
      id            BIGINT AUTO_INCREMENT PK
      user_id       BIGINT NOT NULL -> users(id) ON DELETE CASCADE
      name          VARCHAR(120) NOT NULL
      token_hash    CHAR(64) NOT NULL UNIQUE   SHA-256 do token cru (o cru nunca e gravado)
      token_prefix  VARCHAR(16) NOT NULL       primeiros caracteres, so para exibir
      access        VARCHAR(5) NOT NULL DEFAULT 'read'   'read' | 'write' (so 'read' e emitido neste lote)
      domains       VARCHAR(64) NOT NULL       csv entre treino, nutricao, evolucao
      created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
      expires_at    DATETIME NULL
      last_used_at  DATETIME NULL
      revoked_at    DATETIME NULL
      INDEX idx_mcp_tokens_user (user_id)

Aditiva e idempotente: tabela existente -> 0 statements. `plan(db)` so LE `information_schema`.
Data API: um statement por chamada, sem literal com dois-pontos; modulo autocontido.
"""

from __future__ import annotations

TABLE = "mcp_tokens"

CREATE_SQL = f"""
CREATE TABLE IF NOT EXISTS {TABLE} (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  user_id BIGINT NOT NULL,
  name VARCHAR(120) NOT NULL,
  token_hash CHAR(64) NOT NULL,
  token_prefix VARCHAR(16) NOT NULL,
  access VARCHAR(5) NOT NULL DEFAULT 'read',
  domains VARCHAR(64) NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  expires_at DATETIME NULL,
  last_used_at DATETIME NULL,
  revoked_at DATETIME NULL,
  UNIQUE KEY uq_mcp_tokens_hash (token_hash),
  KEY idx_mcp_tokens_user (user_id),
  CONSTRAINT fk_mcp_tokens_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
"""

DROP_SQL = f"DROP TABLE IF EXISTS {TABLE}"


def _exists(db) -> bool:
    return bool(
        db.query(
            "SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s",
            (TABLE,),
        )
    )


def plan(db) -> list[tuple[str, tuple | None]]:
    return [] if _exists(db) else [(CREATE_SQL, None)]


def plan_down(db) -> list[tuple[str, tuple | None]]:
    return [(DROP_SQL, None)] if _exists(db) else []


def up(db):
    for sql, params in plan(db):
        db.execute(sql, params)


def down(db):
    for sql, params in plan_down(db):
        db.execute(sql, params)
