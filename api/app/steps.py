"""Passos diarios (#590): ingestao por token proprio, leitura por periodo e gestao dos tokens.

Regras (teto, fonte, maior valor do dia, media de 7 dias, ausencia != 0) no dono
`domain/steps.py`; aqui so I/O. O token de ingestao (`mfs_...`) autentica SO
`POST /ingest/steps` (dependencia propria, sem `get_current_identity`); em toda outra
rota `security.resolve_identity` o recusa com 401. Gestao dos tokens exige sessao de
usuario (token MCP, dispositivo ou token mestre nao criam nem revogam).
"""

from __future__ import annotations

import hashlib
import logging
import secrets
from datetime import date, timedelta
from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator

from .access import require_permission, service as access_service
from .body_measurements import local_date_max
from .db import transaction
from .domain import steps as dono
from .intelligence.dashboard.time_windows import user_today_for
from .security import STEPS_INGEST_TOKEN_PREFIX, Identity, _auth_backend_unavailable

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/steps", tags=["steps"])
ingest_router = APIRouter(tags=["steps-ingest"])

STEPS_INGEST_TOKEN_RANDOM_BYTES = 32
STEPS_INGEST_TOKEN_DISPLAY_PREFIX_LENGTH = 8
STEPS_INGEST_TOKEN_MAX_ACTIVE_PER_USER = 5
STEPS_LOCAL_DATE_MIN = date(2000, 1, 1)

INVALID_TOKEN_DETAIL = "Token de ingestão inválido."
SESSION_ONLY_DETAIL = "Somente a sessão do usuário gerencia tokens de ingestão de passos."
TOKEN_NOT_FOUND_DETAIL = "Token de ingestão não encontrado ou já revogado."
TOKEN_LIMIT_DETAIL = (
    f"Limite de {STEPS_INGEST_TOKEN_MAX_ACTIVE_PER_USER} tokens de ingestão ativos atingido. "
    "Revogue algum para criar outro."
)


def _hash(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class StepsIn(BaseModel):
    """Corpo da ingestao e do registro: `{date, steps, source}`."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    local_date: date = Field(..., alias="date")
    steps: StrictInt
    source: str = Field(..., max_length=dono.STEPS_SOURCE_MAX_LENGTH * 2)

    @field_validator("local_date")
    @classmethod
    def _data(cls, value: date) -> date:
        # Nao futura, com 1 dia de tolerancia de fuso (mesma regra das medidas corporais).
        upper = local_date_max()
        if value < STEPS_LOCAL_DATE_MIN or value > upper:
            raise ValueError(f"date deve estar entre {STEPS_LOCAL_DATE_MIN.isoformat()} e {upper.isoformat()}")
        return value

    @field_validator("steps")
    @classmethod
    def _passos(cls, value: int) -> int:
        return dono.validate_steps(value)

    @field_validator("source")
    @classmethod
    def _fonte(cls, value: str) -> str:
        return dono.normalize_source(value)


def upsert_steps(cur, user_id: int, body: StepsIn) -> dict[str, Any]:
    """Grava o dia guardando o MAIOR valor por (usuario, dia, fonte); reenvio menor nao reduz."""
    cur.execute(
        "INSERT INTO daily_steps (user_id, local_date, source, steps) VALUES (%s, %s, %s, %s) "
        "ON DUPLICATE KEY UPDATE steps = GREATEST(steps, VALUES(steps))",
        (user_id, body.local_date, body.source, body.steps),
    )
    cur.execute(
        "SELECT local_date, source, steps, updated_at FROM daily_steps "
        "WHERE user_id = %s AND local_date = %s AND source = %s",
        (user_id, body.local_date, body.source),
    )
    row = cur.fetchone() or {}
    return {
        "status": "ok",
        "local_date": body.local_date.isoformat(),
        "source": body.source,
        "steps": row.get("steps", body.steps),
        "received_steps": body.steps,
    }


def load_daily_steps(conn_or_cur, user_id: int, start: date, end: date) -> list[dict[str, Any]]:
    """Linhas cruas (`local_date`, `source`, `steps`) do usuario em [start, end]; regra no dono
    (`domain.steps.steps_for_day` / `summarize_period`). Aceita conexao ou cursor aberto."""
    sql = (
        "SELECT local_date, source, steps FROM daily_steps "
        "WHERE user_id = %s AND local_date BETWEEN %s AND %s ORDER BY local_date, source"
    )
    if not hasattr(conn_or_cur, "cursor"):  # ja e um cursor
        conn_or_cur.execute(sql, (user_id, start, end))
        return list(conn_or_cur.fetchall() or [])
    with conn_or_cur.cursor() as cur:
        cur.execute(sql, (user_id, start, end))
        return list(cur.fetchall() or [])


def _load_latest(conn, user_id: int, end: date) -> list[dict[str, Any]]:
    """Linhas do ultimo dia registrado ate `end` (todas as fontes dele)."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT local_date, source, steps FROM daily_steps WHERE user_id = %s AND local_date = "
            "(SELECT MAX(local_date) FROM daily_steps WHERE user_id = %s AND local_date <= %s)",
            (user_id, user_id, end),
        )
        return list(cur.fetchall() or [])


# --- ingestao (token proprio) -------------------------------------------------------------------


def resolve_ingest_token(raw: str) -> Optional[int]:
    """Token cru -> user_id do dono, ou None (invalido, revogado, usuario inativo)."""
    if not raw or not raw.startswith(STEPS_INGEST_TOKEN_PREFIX):
        return None
    try:
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT t.id, t.user_id, u.is_active FROM steps_ingest_tokens t "
                    "JOIN users u ON u.id = t.user_id "
                    "WHERE t.token_hash = %s AND t.revoked_at IS NULL LIMIT 1",
                    (_hash(raw),),
                )
                row = cur.fetchone()
                if not row or not row["is_active"]:
                    return None
                cur.execute("UPDATE steps_ingest_tokens SET last_used_at = CURRENT_TIMESTAMP WHERE id = %s", (row["id"],))
                return int(row["user_id"])
    except Exception as exc:  # noqa: BLE001 - falha de consulta vira 503, nunca 401
        raise _auth_backend_unavailable("steps_ingest_token", exc) from exc


def require_ingest_token(authorization: Optional[str] = Header(default=None)) -> int:
    """`Authorization: Bearer mfs_...` -> user_id. O dono vem so do token, nunca do corpo."""
    scheme, _, raw = (authorization or "").partition(" ")
    user_id = resolve_ingest_token(raw.strip()) if scheme.lower() == "bearer" else None
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=INVALID_TOKEN_DETAIL,
            headers={"WWW-Authenticate": "Bearer"},
        )
    # RBAC reavaliado a cada chamada, pela mesma funcao do require_permission (403 generico).
    perms = access_service.resolve_permissions(Identity(user_id=user_id, role="regular", source="session"))
    access_service.require(perms, "corpo.indicadores", "editar")
    return user_id


@ingest_router.post("/ingest/steps")
def ingest_steps(body: StepsIn, user_id: int = Depends(require_ingest_token)):
    with transaction() as conn:
        with conn.cursor() as cur:
            return upsert_steps(cur, user_id, body)


# --- rotas do usuario (RBAC corpo.indicadores) ---------------------------------------------------


@router.post("")
def log_steps(body: StepsIn, identity: Identity = Depends(require_permission("corpo.indicadores", "editar"))):
    """Mesmo registro da ingestao, pela sessao ou pelo MCP (`registrar_passos`)."""
    with transaction() as conn:
        with conn.cursor() as cur:
            return upsert_steps(cur, identity.user_id, body)


@router.get("")
def list_steps(
    date_from: Optional[date] = Query(default=None),
    date_to: Optional[date] = Query(default=None),
    identity: Identity = Depends(require_permission("corpo.indicadores", "ver")),
):
    """Dias do periodo (sem registro = `steps: null`), ultimo registro com data e media de 7 dias, prontos do dono."""
    with transaction() as conn:
        today = user_today_for(conn, identity.user_id)
    end = date_to or today
    start = date_from or end - timedelta(days=dono.STEPS_PERIOD_DEFAULT_DAYS - 1)
    if start > end or (end - start).days + 1 > dono.STEPS_PERIOD_MAX_DAYS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Período inválido: date_from <= date_to e no máximo {dono.STEPS_PERIOD_MAX_DAYS} dias.",
        )
    window_start = min(start, end - timedelta(days=dono.STEPS_AVG_WINDOW_DAYS - 1))
    with transaction() as conn:
        rows = load_daily_steps(conn, identity.user_id, window_start, end)
        # Sem nada no periodo, o ultimo registro pode ser anterior: so a data e o valor dele entram.
        if not rows:
            rows = _load_latest(conn, identity.user_id, end)
    return {**dono.summarize_period(rows, start, end, today=today), "today": today.isoformat()}


# --- gestao dos tokens de ingestao ---------------------------------------------------------------


def _require_session(identity: Identity = Depends(require_permission("corpo.indicadores", "editar"))) -> Identity:
    if identity.source != "session":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=SESSION_ONLY_DETAIL)
    return identity


def _require_session_read(identity: Identity = Depends(require_permission("corpo.indicadores", "ver"))) -> Identity:
    if identity.source != "session":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=SESSION_ONLY_DETAIL)
    return identity


@router.get("/ingest-tokens")
def list_ingest_tokens(identity: Identity = Depends(_require_session_read)):
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, prefix, created_at, last_used_at, revoked_at FROM steps_ingest_tokens "
                "WHERE user_id = %s ORDER BY created_at DESC, id DESC",
                (identity.user_id,),
            )
            rows = cur.fetchall() or []
    return {"items": [{**row, "revoked": row["revoked_at"] is not None} for row in rows]}


@router.post("/ingest-tokens")
def create_ingest_token(identity: Identity = Depends(_require_session)):
    raw = STEPS_INGEST_TOKEN_PREFIX + secrets.token_urlsafe(STEPS_INGEST_TOKEN_RANDOM_BYTES)
    prefix = raw[:STEPS_INGEST_TOKEN_DISPLAY_PREFIX_LENGTH]
    with transaction() as conn:
        with conn.cursor() as cur:
            # shortcut: contagem e insert sem trava; duas criacoes simultaneas podem passar do teto por 1.
            cur.execute(
                "SELECT COUNT(*) AS total FROM steps_ingest_tokens WHERE user_id = %s AND revoked_at IS NULL",
                (identity.user_id,),
            )
            if (cur.fetchone() or {}).get("total", 0) >= STEPS_INGEST_TOKEN_MAX_ACTIVE_PER_USER:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=TOKEN_LIMIT_DETAIL)
            cur.execute(
                "INSERT INTO steps_ingest_tokens (user_id, token_hash, prefix) VALUES (%s, %s, %s)",
                (identity.user_id, _hash(raw), prefix),
            )
            token_id = cur.lastrowid
    # Unico momento em que o token cru e exposto: o cliente deve guarda-lo.
    return {"status": "ok", "id": token_id, "prefix": prefix, "token": raw}


@router.delete("/ingest-tokens/{token_id}")
def revoke_ingest_token(token_id: int, identity: Identity = Depends(_require_session)):
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE steps_ingest_tokens SET revoked_at = CURRENT_TIMESTAMP "
                "WHERE id = %s AND user_id = %s AND revoked_at IS NULL",
                (token_id, identity.user_id),
            )
            if cur.rowcount == 0:
                # Token alheio responde igual a inexistente.
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=TOKEN_NOT_FOUND_DETAIL)
    return {"status": "ok", "id": token_id, "revoked": True}
