"""144 - passos diarios e tokens de ingestao de passos (#590).

    daily_steps
      id          BIGINT AUTO_INCREMENT PK
      user_id     BIGINT NOT NULL -> users(id) ON DELETE CASCADE
      local_date  DATE NOT NULL
      source      VARCHAR(32) NOT NULL          fonte normalizada (domain/steps.normalize_source)
      steps       INT UNSIGNED NOT NULL         maior valor recebido no dia (GREATEST no upsert)
      created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
      updated_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
      UNIQUE (user_id, local_date, source)

    steps_ingest_tokens
      id            BIGINT AUTO_INCREMENT PK
      user_id       BIGINT NOT NULL -> users(id) ON DELETE CASCADE
      token_hash    CHAR(64) NOT NULL UNIQUE    SHA-256 do token cru (o cru nunca e gravado)
      prefix        VARCHAR(16) NOT NULL        primeiros caracteres, so para exibir
      created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
      last_used_at  DATETIME NULL
      revoked_at    DATETIME NULL

Aditiva e idempotente: tabela existente -> nada a fazer. `plan(db)` so LE `information_schema`.
Data API: um statement por chamada, sem literal com dois-pontos; modulo autocontido.
"""

from __future__ import annotations

STEPS_TABLE = "daily_steps"
TOKENS_TABLE = "steps_ingest_tokens"

CREATE_STEPS_SQL = f"""
CREATE TABLE IF NOT EXISTS {STEPS_TABLE} (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  user_id BIGINT NOT NULL,
  local_date DATE NOT NULL,
  source VARCHAR(32) NOT NULL,
  steps INT UNSIGNED NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uq_daily_steps_user_date_source (user_id, local_date, source),
  CONSTRAINT fk_daily_steps_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
"""

CREATE_TOKENS_SQL = f"""
CREATE TABLE IF NOT EXISTS {TOKENS_TABLE} (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  user_id BIGINT NOT NULL,
  token_hash CHAR(64) NOT NULL,
  prefix VARCHAR(16) NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  last_used_at DATETIME NULL,
  revoked_at DATETIME NULL,
  UNIQUE KEY uq_steps_ingest_tokens_hash (token_hash),
  KEY idx_steps_ingest_tokens_user (user_id),
  CONSTRAINT fk_steps_ingest_tokens_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
"""

_TABLES = ((STEPS_TABLE, CREATE_STEPS_SQL), (TOKENS_TABLE, CREATE_TOKENS_SQL))


def _exists(db, table: str) -> bool:
    return bool(
        db.query(
            "SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s",
            (table,),
        )
    )


def plan(db) -> list[tuple[str, tuple | None]]:
    return [(sql, None) for table, sql in _TABLES if not _exists(db, table)]


def plan_down(db) -> list[tuple[str, tuple | None]]:
    return [(f"DROP TABLE IF EXISTS {table}", None) for table, _ in reversed(_TABLES) if _exists(db, table)]


def up(db):
    for sql, params in plan(db):
        db.execute(sql, params)


def down(db):
    for sql, params in plan_down(db):
        db.execute(sql, params)
