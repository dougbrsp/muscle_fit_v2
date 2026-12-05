"""134 - reinicio da progressao por exercicio (#421, ADR 0056).

    exercise_progression_resets
      id                     BIGINT AUTO_INCREMENT PK
      user_id                BIGINT NOT NULL -> users(id) ON DELETE CASCADE
      canonical_exercise_id  BIGINT NOT NULL            exercicio canonico (sem FK, como apos a 028)
      reset_at               DATETIME NOT NULL          hora de parede do usuario (`time_windows.user_now`)
      created_at             DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
      KEY (user_id, canonical_exercise_id, reset_at)

Regra de leitura no dono `api/app/domain/progression_reset.py`: execucao do
mesmo usuario e canonico com instante da sessao anterior a `reset_at` sai da
progressao, recorde, e1RM e referencia de carga. Tabela vazia = nada muda.

Aditiva e idempotente: tabela existente -> 0 statements. `plan(db)` so LE `information_schema`.
Data API: um statement por chamada, sem literal com dois-pontos; modulo autocontido.
Down: `DROP TABLE` (perde os reinicios gravados; a progressao volta a ler todo o historico).
"""

from __future__ import annotations

TABLE = "exercise_progression_resets"

CREATE_SQL = f"""
CREATE TABLE IF NOT EXISTS {TABLE} (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  user_id BIGINT NOT NULL,
  canonical_exercise_id BIGINT NOT NULL,
  reset_at DATETIME NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_exercise_progression_resets_lookup (user_id, canonical_exercise_id, reset_at),
  CONSTRAINT fk_exercise_progression_resets_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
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
