"""Registro e idempotencia das escritas do servidor MCP (#417, lote 2).

Cada escrita reserva (token, chave) antes de executar e completa depois. Repetir
a mesma chave com os mesmos argumentos devolve a resposta gravada (Replay), sem
reexecutar. As linhas ficam como auditoria; so o corpo da resposta expira.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass
from typing import Literal

from .db import is_duplicate_key_error, transaction

logger = logging.getLogger("fitness.mcp_write_log")

MCP_IDEMPOTENCY_TTL_HOURS = 24
# A RDS Data API limita o resultado a ~1 MiB; corpo maior que isto nao e guardado (NULL).
MCP_WRITE_LOG_MAX_BODY_BYTES = 256_000
MCP_WRITE_LOG_PURGE_BATCH = 500
MCP_PENDING_STALE_SECONDS = 120
MCP_IDEMPOTENCY_KEY_MIN_LENGTH = 8
MCP_IDEMPOTENCY_KEY_MAX_LENGTH = 64
_KEY_RE = re.compile(r"[A-Za-z0-9_-]+")

STATUS_PENDING = "pending"
STATUS_DONE = "done"


@dataclass(frozen=True)
class Novo:
    id: int


@dataclass(frozen=True)
class Replay:
    http_status: int | None
    body: str | None


@dataclass(frozen=True)
class Conflito:
    motivo: Literal[
        "em_andamento", "argumentos_diferentes", "expirada", "resultado_desconhecido"
    ]


ReserveResult = Novo | Replay | Conflito


def is_valid_idempotency_key(key: object) -> bool:
    return (
        isinstance(key, str)
        and MCP_IDEMPOTENCY_KEY_MIN_LENGTH <= len(key) <= MCP_IDEMPOTENCY_KEY_MAX_LENGTH
        and _KEY_RE.fullmatch(key) is not None
    )


def request_hash(args: dict) -> str:
    canonical = json.dumps(
        args, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _purge_expired_bodies() -> None:
    """Limpeza oportunista e global (limitada): o corpo expira, a linha fica como auditoria."""
    try:
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE mcp_write_log SET response_body = NULL WHERE response_body IS NOT NULL "
                    "AND created_at < DATE_SUB(NOW(), INTERVAL %s HOUR) ORDER BY created_at LIMIT %s",
                    (MCP_IDEMPOTENCY_TTL_HOURS, MCP_WRITE_LOG_PURGE_BATCH),
                )
    except Exception as exc:  # noqa: BLE001 - best-effort: nunca bloqueia a escrita
        logger.warning("mcp_write_log: purga falhou (%s)", type(exc).__name__)


def _try_insert(token_id, user_id, target_user_id, tool, key, req_hash) -> int | None:
    """INSERT numa transacao propria; duplicata sai como excecao (rollback) e vira None."""
    try:
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO mcp_write_log (token_id, user_id, target_user_id, tool, idempotency_key, "
                    "request_hash, status) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (
                        token_id,
                        user_id,
                        target_user_id,
                        tool,
                        key,
                        req_hash,
                        STATUS_PENDING,
                    ),
                )
                return cur.lastrowid
    except Exception as exc:  # noqa: BLE001 - so a violacao do UNIQUE vira decisao
        if not is_duplicate_key_error(exc):
            raise
        return None


def reserve(
    token_id: int,
    user_id: int,
    target_user_id: int | None,
    tool: str,
    key: str,
    req_hash: str,
) -> ReserveResult:
    if not is_valid_idempotency_key(key):
        raise ValueError(
            "Chave de idempotência inválida: use 8 a 64 caracteres em A-Z, a-z, 0-9, _ ou -."
        )
    _purge_expired_bodies()
    log_id = _try_insert(token_id, user_id, target_user_id, tool, key, req_hash)
    if log_id is not None:
        return Novo(id=log_id)
    # Duplicata: a transacao do INSERT ja foi desfeita; a linha existente e lida numa nova.
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT request_hash, status, http_status, response_body, "
                "(created_at < DATE_SUB(NOW(), INTERVAL %s HOUR)) AS expired, "
                "(created_at < DATE_SUB(NOW(), INTERVAL %s SECOND)) AS stale "
                "FROM mcp_write_log WHERE token_id = %s AND idempotency_key = %s",
                (MCP_IDEMPOTENCY_TTL_HOURS, MCP_PENDING_STALE_SECONDS, token_id, key),
            )
            row = cur.fetchone()
    if row is None:  # linha apagada entre o INSERT e o SELECT (token excluido)
        return Conflito("em_andamento")
    if row["request_hash"] != req_hash:
        return Conflito("argumentos_diferentes")
    if row["expired"]:
        return Conflito("expirada")
    if row["status"] != STATUS_DONE:
        return Conflito("resultado_desconhecido" if row["stale"] else "em_andamento")
    if (
        row["http_status"] or 0
    ) >= 500:  # a escrita pode ter ocorrido depois do erro/timeout
        return Conflito("resultado_desconhecido")
    return Replay(http_status=row["http_status"], body=row["response_body"])


def complete(
    log_id: int, http_status: int, body: str | None, target_user_id: int | None = None
) -> None:
    if body is not None and len(body.encode("utf-8")) > MCP_WRITE_LOG_MAX_BODY_BYTES:
        body = None
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE mcp_write_log SET status = %s, http_status = %s, response_body = %s, "
                "target_user_id = COALESCE(%s, target_user_id), completed_at = CURRENT_TIMESTAMP "
                "WHERE id = %s",
                (STATUS_DONE, http_status, body, target_user_id, log_id),
            )
