"""Tokens pessoais do servidor MCP (#417, leitura e escrita).

O token cru (`mfp_...`) e devolvido uma unica vez na criacao; so o hash SHA-256
e persistido. Gestao (criar, listar, revogar) exige sessao de usuario: token
mestre, dispositivo ou token MCP nunca criam nem revogam tokens.
`resolve_mcp_token` e o ponto de entrada do servidor MCP para autenticar.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator, model_validator

from .db import transaction
from .security import MCP_TOKEN_PREFIX, Identity, _auth_backend_unavailable, get_current_identity

router = APIRouter(tags=["mcp-tokens"])

MCP_TOKEN_MAX_ACTIVE_PER_USER = 20
MCP_TOKEN_RANDOM_BYTES = 32
MCP_TOKEN_DISPLAY_PREFIX_LENGTH = 8
MCP_TOKEN_NAME_MAX_LENGTH = 120
MCP_TOKEN_MAX_EXPIRES_DAYS = 3650
MCP_ACCESS_READ = "read"
MCP_ACCESS_WRITE = "write"
MCP_DOMAINS: tuple[str, ...] = ("treino", "nutricao", "evolucao")
# Escrita por secao (#526): secao -> (rotulo pt-BR, dominio exigido). Fonte unica; a ordem e a canonica da coluna.
MCP_WRITE_SECTIONS_META: dict[str, tuple[str, str]] = {
    "treino_ao_vivo": ("Treino ao vivo (sessão e séries)", "treino"),
    "exercicios": ("Catálogo de exercícios e equipamentos das academias", "treino"),
    "nutricao": ("Refeições", "nutricao"),
    "alimentos_receitas": ("Alimentos e receitas", "nutricao"),
    "evolucao": ("Medidas, composição, sono, check-in e passos", "evolucao"),
}
MCP_WRITE_SECTIONS: tuple[str, ...] = tuple(MCP_WRITE_SECTIONS_META)
MCP_WRITE_SECTION_DOMAIN: dict[str, str] = {k: v[1] for k, v in MCP_WRITE_SECTIONS_META.items()}
MCP_WRITE_SECTION_LABELS: dict[str, str] = {k: v[0] for k, v in MCP_WRITE_SECTIONS_META.items()}

MCP_TOKEN_SESSION_ONLY_DETAIL = "Somente a sessão do usuário gerencia tokens MCP."
MCP_TOKEN_NOT_FOUND_DETAIL = "Token MCP não encontrado ou já revogado."
MCP_SECTION_DOMAIN_DETAIL = "Cada seção de escrita exige o domínio dela concedido: {itens}."
MCP_TOKEN_LIMIT_DETAIL = (
    f"Limite de {MCP_TOKEN_MAX_ACTIVE_PER_USER} tokens MCP ativos atingido. Revogue algum para criar outro."
)


MCP_ACCESS_REMOVED_DETAIL = "O campo `access` foi removido: use `write_sections` para liberar escrita por seção."


def reject_legacy_access(data):
    """Validador `before`: cliente antigo com `access` nao recebe token so de leitura em silencio (422)."""
    if isinstance(data, dict) and "access" in data:
        raise ValueError(MCP_ACCESS_REMOVED_DETAIL)
    return data


class McpTokenIn(BaseModel):
    @model_validator(mode="before")
    @classmethod
    def _sem_access(cls, data):
        return reject_legacy_access(data)

    name: str = Field(..., max_length=MCP_TOKEN_NAME_MAX_LENGTH)
    domains: list[Literal["treino", "nutricao", "evolucao"]] = Field(..., min_length=1)
    expires_in_days: int | None = Field(default=None, ge=1, le=MCP_TOKEN_MAX_EXPIRES_DAYS)
    write_sections: list[str] = Field(default_factory=list, max_length=len(MCP_WRITE_SECTIONS))

    @field_validator("name")
    @classmethod
    def _name_obrigatorio(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Informe o nome do token.")
        return value


@dataclass(frozen=True)
class McpTokenRecord:
    token_id: int
    user_id: int
    role: str
    access: str  # derivado: 'write' se houver alguma secao
    domains: tuple[str, ...]
    write_sections: tuple[str, ...] = ()


class McpSectionError(ValueError):
    """Secao desconhecida ou sem o dominio concedido."""


def normalize_write_sections(sections, domains) -> list[str]:
    """Secoes na ordem canonica, sem repeticao; cada uma precisa do dominio concedido (`McpSectionError`)."""
    sections = set(sections or ())
    invalid = sorted(s for s in sections if MCP_WRITE_SECTION_DOMAIN.get(s) not in set(domains))
    if invalid:
        raise McpSectionError(MCP_SECTION_DOMAIN_DETAIL.format(itens=", ".join(invalid)))
    return [s for s in MCP_WRITE_SECTIONS if s in sections]


def split_csv(value) -> tuple[str, ...]:
    return tuple(x for x in (value or "").split(",") if x)


def access_for(sections) -> str:
    return MCP_ACCESS_WRITE if sections else MCP_ACCESS_READ


def write_sections_catalog() -> list[dict[str, str]]:
    """O que o frontend le para montar as caixas de selecao (id, rotulo e dominio de cada secao)."""
    return [{"id": k, "label": v[0], "domain": v[1]} for k, v in MCP_WRITE_SECTIONS_META.items()]


def _hash(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def count_active_mcp_tokens(cur, user_id: int) -> int:
    """Tokens pessoais e conexões OAuth ativos do usuário: o teto é um só."""
    cur.execute(
        "SELECT COUNT(*) AS total FROM mcp_tokens WHERE user_id = %s AND revoked_at IS NULL "
        "AND (expires_at IS NULL OR expires_at > NOW())",
        (user_id,),
    )
    return (cur.fetchone() or {}).get("total", 0)


def require_session_credential(identity: Identity = Depends(get_current_identity)) -> Identity:
    if identity.source != "session":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=MCP_TOKEN_SESSION_ONLY_DETAIL)
    return identity


@router.post("/mcp-tokens")
def create_mcp_token(payload: McpTokenIn, identity: Identity = Depends(require_session_credential)):
    raw = MCP_TOKEN_PREFIX + secrets.token_urlsafe(MCP_TOKEN_RANDOM_BYTES)
    prefix = raw[:MCP_TOKEN_DISPLAY_PREFIX_LENGTH]
    domains = [d for d in MCP_DOMAINS if d in payload.domains]
    try:
        sections = normalize_write_sections(payload.write_sections, domains)
    except McpSectionError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    access = access_for(sections)
    expires_at = (
        (datetime.now(timezone.utc) + timedelta(days=payload.expires_in_days)).replace(tzinfo=None)
        if payload.expires_in_days
        else None
    )
    with transaction() as conn:
        with conn.cursor() as cur:
            # shortcut: contagem e insert sem trava; duas criações simultâneas podem passar do teto por 1.
            if count_active_mcp_tokens(cur, identity.user_id) >= MCP_TOKEN_MAX_ACTIVE_PER_USER:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=MCP_TOKEN_LIMIT_DETAIL)
            cur.execute(
                "INSERT INTO mcp_tokens (user_id, name, token_hash, token_prefix, access, domains, write_sections, "
                "expires_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                (identity.user_id, payload.name, _hash(raw), prefix, access, ",".join(domains), ",".join(sections),
                 expires_at),
            )
            token_id = cur.lastrowid
    return {
        "status": "ok",
        "id": token_id,
        "name": payload.name,
        "token_prefix": prefix,
        "access": access,
        "domains": domains,
        "write_sections": sections,
        "expires_at": expires_at,
        # Único momento em que o token cru é exposto: o cliente deve guardá-lo.
        "token": raw,
    }


@router.get("/mcp-tokens")
def list_mcp_tokens(identity: Identity = Depends(require_session_credential)):
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, name, token_prefix, access, domains, write_sections, kind, client_name, "
                "created_at, expires_at, last_used_at, revoked_at "
                "FROM mcp_tokens WHERE user_id = %s ORDER BY created_at DESC, id DESC",
                (identity.user_id,),
            )
            rows = cur.fetchall() or []
    now = datetime.now(timezone.utc).replace(tzinfo=None)  # mesmo relógio (UTC naive) da criação
    return {
        "write_sections_catalog": write_sections_catalog(),
        "items": [
            {
                **row,
                "domains": list(split_csv(row.get("domains"))),
                "write_sections": list(split_csv(row.get("write_sections"))),
                "revoked": row["revoked_at"] is not None,
                "expired": row["expires_at"] is not None and row["expires_at"] <= now,
            }
            for row in rows
        ]
    }


@router.delete("/mcp-tokens/{token_id}")
def revoke_mcp_token(token_id: int, identity: Identity = Depends(require_session_credential)):
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE mcp_tokens SET revoked_at = CURRENT_TIMESTAMP "
                "WHERE id = %s AND user_id = %s AND revoked_at IS NULL",
                (token_id, identity.user_id),
            )
            if cur.rowcount == 0:
                # Token alheio responde igual a inexistente.
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=MCP_TOKEN_NOT_FOUND_DETAIL)
    return {"status": "ok", "id": token_id, "revoked": True}


def revoke_all_mcp_tokens(cur, user_id: int) -> None:
    """Revoga todos os tokens MCP ativos do usuario (pessoais e conexoes OAuth) no cursor (e
    transacao) do chamador. Os tokens OAuth morrem junto: access e refresh checam a conexao."""
    cur.execute(
        "UPDATE mcp_tokens SET revoked_at = CURRENT_TIMESTAMP WHERE user_id = %s AND revoked_at IS NULL",
        (user_id,),
    )


def record_from_row(row: dict, token_id: int) -> McpTokenRecord:
    """Registro do token/conexao: a escrita vale pelas secoes (so as de dominio concedido); `access` e derivado."""
    domains = split_csv(row["domains"])
    sections = tuple(s for s in split_csv(row.get("write_sections")) if MCP_WRITE_SECTION_DOMAIN.get(s) in domains)
    return McpTokenRecord(token_id, row["user_id"], row["role"], access_for(sections), domains, sections)


def resolve_mcp_token(raw: str) -> McpTokenRecord | None:
    """Token MCP cru -> registro, ou None (inválido, revogado, expirado, usuário
    inativo ou com troca de senha pendente). Falha de banco levanta o 503 de
    `security.AuthBackendUnavailable`."""
    if not raw or not raw.startswith(MCP_TOKEN_PREFIX):
        return None
    try:
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT t.id, t.user_id, t.write_sections, t.domains, u.role, u.is_active, u.must_change_password
                    FROM mcp_tokens t
                    JOIN users u ON u.id = t.user_id
                    WHERE t.token_hash = %s AND t.kind = 'pessoal' AND t.revoked_at IS NULL
                      AND (t.expires_at IS NULL OR t.expires_at > NOW())
                    LIMIT 1
                    """,
                    (_hash(raw),),
                )
                row = cur.fetchone()
                if not row or not row["is_active"] or row.get("must_change_password"):
                    return None
                cur.execute("UPDATE mcp_tokens SET last_used_at = CURRENT_TIMESTAMP WHERE id = %s", (row["id"],))
                return record_from_row(row, row["id"])
    except Exception as exc:  # noqa: BLE001 - falha de consulta vira 503, nunca 401
        raise _auth_backend_unavailable("mcp_token", exc) from exc
