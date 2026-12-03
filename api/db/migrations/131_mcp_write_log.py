"""131 - registro e idempotencia das escritas do servidor MCP (#417, lote 2: escrita).

    mcp_write_log
      id               BIGINT AUTO_INCREMENT PK
      token_id         BIGINT NOT NULL -> mcp_tokens(id) ON DELETE CASCADE
      user_id          BIGINT NOT NULL -> users(id) ON DELETE CASCADE   dono do token
      target_user_id   BIGINT NULL                                      usuario afetado
      tool             VARCHAR(64) NOT NULL
      idempotency_key  VARCHAR(64) NOT NULL
      request_hash     CHAR(64) NOT NULL                                SHA-256 dos argumentos
      status           VARCHAR(16) NOT NULL DEFAULT 'pending'           'pending' | 'done'
      http_status      INT NULL
      response_body    MEDIUMTEXT NULL                                  anulado apos o TTL; a linha fica como auditoria
      created_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
      completed_at     DATETIME NULL
      UNIQUE (token_id, idempotency_key), INDEX (user_id, created_at), INDEX (created_at)

Aditiva e idempotente: tabela existente -> 0 statements. `plan(db)` so LE `information_schema`.
Data API: um statement por chamada, sem literal com dois-pontos; modulo autocontido.
"""

from __future__ import annotations

TABLE = "mcp_write_log"

CREATE_SQL = f"""
CREATE TABLE IF NOT EXISTS {TABLE} (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  token_id BIGINT NOT NULL,
  user_id BIGINT NOT NULL,
  target_user_id BIGINT NULL,
  tool VARCHAR(64) NOT NULL,
  idempotency_key VARCHAR(64) NOT NULL,
  request_hash CHAR(64) NOT NULL,
  status VARCHAR(16) NOT NULL DEFAULT 'pending',
  http_status INT NULL,
  response_body MEDIUMTEXT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  completed_at DATETIME NULL,
  UNIQUE KEY uq_mcp_write_log_key (token_id, idempotency_key),
  KEY idx_mcp_write_log_user (user_id, created_at),
  KEY idx_mcp_write_log_created (created_at),
  CONSTRAINT fk_mcp_write_log_token FOREIGN KEY (token_id) REFERENCES mcp_tokens(id) ON DELETE CASCADE,
  CONSTRAINT fk_mcp_write_log_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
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
