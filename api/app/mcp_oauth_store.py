"""Camada de banco do OAuth do servidor MCP (#417, lote 4). Sem HTTP.

Uma conexao OAuth e uma linha de `mcp_tokens` com kind='oauth' (dominios, acesso, teto e
revogacao no Perfil iguais aos do token pessoal), criada so na troca do codigo: o consentimento
grava no pedido os dominios e o acesso escolhidos. Codigo, access (`mfa_`) e refresh (`mfr_`)
sao aleatorios; so o hash SHA-256 e gravado. Expiracoes no relogio da aplicacao (UTC naive),
o mesmo das gravacoes.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .db import is_duplicate_key_error, transaction
from .mcp_tokens import (
    MCP_DOMAINS,
    MCP_TOKEN_MAX_ACTIVE_PER_USER,
    MCP_TOKEN_NAME_MAX_LENGTH,
    McpTokenRecord,
    _hash,
    count_active_mcp_tokens,
)
from .security import _auth_backend_unavailable

logger = logging.getLogger(__name__)

MCP_OAUTH_ACCESS_TTL_SECONDS = 3600
MCP_OAUTH_REFRESH_TTL_DAYS = 30
# ADR 0061: cobre o teto de 29 s do API Gateway REST/Lambda (com ate 20 s de retomada do Aurora
# pela Data API) mais o retry do cliente; reapresentacao depois disso revoga a conexao.
MCP_OAUTH_REFRESH_REUSE_GRACE_SECONDS = 60
MCP_OAUTH_CODE_TTL_SECONDS = 60
MCP_OAUTH_REQUEST_TTL_SECONDS = 600
MCP_OAUTH_REQUEST_CLEANUP_LIMIT = 100  # linhas apagadas por create_request
MCP_OAUTH_ACCESS_PREFIX = "mfa_"
MCP_OAUTH_REFRESH_PREFIX = "mfr_"
MCP_OAUTH_RANDOM_BYTES = 32
MCP_OAUTH_CONNECTION_PREFIX = "oauth"  # token_prefix exibido no Perfil
MCP_OAUTH_CLIENT_NAME_MAX_LENGTH = 255
MCP_OAUTH_REGISTRATIONS = ("cimd", "dcr")
MCP_OAUTH_ACCESS_LEVELS = ("read", "write")
# RFC 7636 4.1/4.2: code_verifier e code_challenge, 43 a 128 caracteres nao reservados.
PKCE_VALUE_RE = re.compile(r"[A-Za-z0-9\-._~]{43,128}")

KIND_ACCESS = "access"
KIND_REFRESH = "refresh"


class McpOAuthLimitError(Exception):
    """Teto `MCP_TOKEN_MAX_ACTIVE_PER_USER` atingido; nada foi gravado."""


@dataclass(frozen=True)
class OAuthTokens:
    access_token: str
    refresh_token: str
    expires_in: int
    access: str  # 'read' | 'write' da conexao: a resposta do /token nao rele o banco


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def valid_pkce_value(value: object) -> bool:
    return isinstance(value, str) and PKCE_VALUE_RE.fullmatch(value) is not None


def _pkce_s256(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii", "replace")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _pkce_matches(verifier: str, challenge: str | None) -> bool:
    if not valid_pkce_value(verifier) or not valid_pkce_value(challenge):
        return False
    return hmac.compare_digest(_pkce_s256(verifier).encode("ascii"), challenge.encode("ascii"))


# ---------------------------------------------------------------- clientes


def save_client(
    client_id: str,
    registration: str,
    client_name: str | None,
    client_uri: str | None,
    redirect_uris: list[str],
) -> None:
    """Cria o cliente; se ja existe com o mesmo `registration`, atualiza os metadados."""
    if registration not in MCP_OAUTH_REGISTRATIONS:
        raise ValueError("registration invalido")
    name = client_name[:MCP_OAUTH_CLIENT_NAME_MAX_LENGTH] if client_name else None
    uris = json.dumps(list(redirect_uris))
    now = _now()
    try:
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO mcp_oauth_clients (client_id, registration, client_name, client_uri, "
                    "redirect_uris, metadata_fetched_at) VALUES (%s, %s, %s, %s, %s, %s)",
                    (client_id, registration, name, client_uri, uris, now),
                )
        return
    except Exception as exc:  # noqa: BLE001 - so a violacao do UNIQUE vira atualizacao
        if not is_duplicate_key_error(exc):
            raise
    # Duplicata: a transacao do INSERT ja foi desfeita; a atualizacao roda numa nova.
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE mcp_oauth_clients SET client_name = %s, client_uri = %s, redirect_uris = %s, "
                "metadata_fetched_at = %s WHERE client_id = %s AND registration = %s",
                (name, client_uri, uris, now, client_id, registration),
            )


def get_client(client_id: str) -> dict | None:
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT client_id, registration, client_name, client_uri, redirect_uris, metadata_fetched_at, "
                "created_at FROM mcp_oauth_clients WHERE client_id = %s",
                (client_id,),
            )
            row = cur.fetchone()
    if not row:
        return None
    return {**row, "redirect_uris": json.loads(row["redirect_uris"] or "[]")}


# ---------------------------------------------------------------- pedidos de autorizacao


def create_request(
    client_id: str,
    redirect_uri: str,
    code_challenge: str,
    state: str | None,
    resource: str | None,
    scope: str | None,
) -> str:
    """Grava o pedido pendente (validado pelo chamador) e devolve o id aleatorio (43 caracteres)."""
    request_id = secrets.token_urlsafe(MCP_OAUTH_RANDOM_BYTES)
    now = _now()
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO mcp_oauth_requests (id, client_id, redirect_uri, code_challenge, state, resource, "
                "scope, expires_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    request_id,
                    client_id,
                    redirect_uri,
                    code_challenge,
                    state,
                    resource,
                    scope,
                    now + timedelta(seconds=MCP_OAUTH_REQUEST_TTL_SECONDS),
                ),
            )
    # Limpeza oportunista, so de pedidos nunca aprovados (code_hash NULL): o pedido com codigo
    # fica, porque e ele que permite revogar a conexao quando o codigo e reapresentado.
    try:
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM mcp_oauth_requests WHERE expires_at < %s AND code_hash IS NULL "
                    f"LIMIT {int(MCP_OAUTH_REQUEST_CLEANUP_LIMIT)}",  # constante inteira: sem LIMIT ligado
                    (now,),
                )
    except Exception as exc:  # noqa: BLE001 - best-effort: a limpeza nunca derruba o /authorize
        logger.warning("limpeza de pedidos OAuth falhou: %s", type(exc).__name__)  # so o tipo, sem dados
    return request_id


def get_request(request_id: str) -> dict | None:
    """Pedido pendente (nem aprovado, nem negado) e nao expirado; senao None."""
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, client_id, redirect_uri, code_challenge, state, resource, scope, expires_at, "
                "user_id, used_at FROM mcp_oauth_requests WHERE id = %s",
                (request_id,),
            )
            row = cur.fetchone()
    if (
        not row
        or row["user_id"] is not None
        or row["used_at"] is not None
        or row["expires_at"] <= _now()
    ):
        return None
    return row


def approve_request(
    request_id: str, user_id: int, domains: list[str], access: str
) -> str | None:
    """Grava no pedido o usuario, os dominios e o acesso escolhidos e devolve o codigo cru (uso
    unico). A conexao so nasce na troca (`exchange_code`). None se o pedido nao esta mais
    pendente; `McpOAuthLimitError` no teto (checado aqui para o 409 sair cedo e de novo na troca)."""
    doms = [d for d in MCP_DOMAINS if d in domains]
    if not doms or access not in MCP_OAUTH_ACCESS_LEVELS:
        raise ValueError("dominios ou acesso invalidos")
    now = _now()
    code = secrets.token_urlsafe(MCP_OAUTH_RANDOM_BYTES)
    with transaction() as conn:
        with conn.cursor() as cur:
            # A conexao ativa do mesmo app sera revogada na troca: nao ocupa vaga (reconectar no teto).
            cur.execute(
                "SELECT COUNT(*) AS total FROM mcp_tokens WHERE user_id = %s AND kind = 'oauth' "
                "AND revoked_at IS NULL AND (expires_at IS NULL OR expires_at > NOW()) "
                "AND oauth_client_id = (SELECT client_id FROM mcp_oauth_requests WHERE id = %s)",
                (user_id, request_id),
            )
            replaced = (cur.fetchone() or {}).get("total", 0)
            if count_active_mcp_tokens(cur, user_id) - replaced >= MCP_TOKEN_MAX_ACTIVE_PER_USER:
                raise McpOAuthLimitError
            # Reserva atomica: dois envios do consentimento nao geram dois codigos.
            cur.execute(
                "UPDATE mcp_oauth_requests SET user_id = %s, granted_domains = %s, granted_access = %s, "
                "code_hash = %s, code_expires_at = %s WHERE id = %s AND user_id IS NULL "
                "AND used_at IS NULL AND expires_at > %s",
                (
                    user_id,
                    ",".join(doms),
                    access,
                    _hash(code),
                    now + timedelta(seconds=MCP_OAUTH_CODE_TTL_SECONDS),
                    request_id,
                    now,
                ),
            )
            if cur.rowcount == 0:
                return None
    return code


def deny_request(request_id: str) -> bool:
    """Encerra o pedido ainda pendente. False se ja foi aprovado ou encerrado."""
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE mcp_oauth_requests SET used_at = %s WHERE id = %s AND used_at IS NULL "
                "AND user_id IS NULL",
                (_now(), request_id),
            )
            return cur.rowcount > 0


# ---------------------------------------------------------------- tokens


def _revoke_connection(cur, connection_id: int) -> None:
    cur.execute(
        "UPDATE mcp_tokens SET revoked_at = CURRENT_TIMESTAMP WHERE id = %s AND revoked_at IS NULL",
        (connection_id,),
    )


def _insert_token(
    cur, connection_id: int, kind: str, raw: str, expires_at: datetime
) -> int:
    cur.execute(
        "INSERT INTO mcp_oauth_tokens (token_hash, kind, connection_id, expires_at) VALUES (%s, %s, %s, %s)",
        (_hash(raw), kind, connection_id, expires_at),
    )
    return cur.lastrowid


def _refresh_expires_at(now: datetime) -> datetime:
    return now + timedelta(days=MCP_OAUTH_REFRESH_TTL_DAYS)


def _issue_pair(
    cur, connection_id: int, access_level: str, now: datetime
) -> tuple[OAuthTokens, int]:
    """Emite access + refresh; devolve os crus e o id do refresh."""
    access = MCP_OAUTH_ACCESS_PREFIX + secrets.token_urlsafe(MCP_OAUTH_RANDOM_BYTES)
    refresh_raw = MCP_OAUTH_REFRESH_PREFIX + secrets.token_urlsafe(
        MCP_OAUTH_RANDOM_BYTES
    )
    _insert_token(
        cur,
        connection_id,
        KIND_ACCESS,
        access,
        now + timedelta(seconds=MCP_OAUTH_ACCESS_TTL_SECONDS),
    )
    refresh_id = _insert_token(
        cur,
        connection_id,
        KIND_REFRESH,
        refresh_raw,
        _refresh_expires_at(now),
    )
    tokens = OAuthTokens(access, refresh_raw, MCP_OAUTH_ACCESS_TTL_SECONDS, access_level)
    return tokens, refresh_id


def _lookup_token(cur, raw: str) -> dict | None:
    cur.execute(
        "SELECT o.id, o.kind, o.connection_id, o.expires_at, o.revoked_at, o.replaced_by, t.user_id, t.access, "
        "t.domains, t.kind AS connection_kind, t.oauth_client_id, t.revoked_at AS connection_revoked_at, "
        "t.expires_at AS connection_expires_at, "
        "u.role, u.is_active, u.must_change_password FROM mcp_oauth_tokens o "
        "JOIN mcp_tokens t ON t.id = o.connection_id JOIN users u ON u.id = t.user_id WHERE o.token_hash = %s",
        (_hash(raw),),
    )
    return cur.fetchone()


def _connection_usable(row: dict) -> bool:
    return (
        row["connection_kind"] == "oauth"
        and row["connection_revoked_at"] is None
        and (row["connection_expires_at"] is None or row["connection_expires_at"] > _now())
        and bool(row["is_active"])
        and not row.get("must_change_password")
    )


def exchange_code(
    code_raw: str, client_id: str, redirect_uri: str, code_verifier: str
) -> OAuthTokens | None:
    """Troca o codigo (uso unico, PKCE S256) por access + refresh, criando a conexao. Reuso do
    codigo revoga a conexao. Teto atingido na troca: None (invalid_grant), codigo consumido.

    Risco aceito: um codigo ja aprovado sobrevive a `revoke_all_mcp_tokens` por ate
    MCP_OAUTH_CODE_TTL_SECONDS. Explora-lo exige sessao ja comprometida, e a troca de senha
    derruba a sessao do atacante; por isso a revogacao geral nao apaga pedidos aprovados."""
    if not code_raw or not code_verifier:
        return None
    now = _now()
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT r.id, r.client_id, r.redirect_uri, r.code_challenge, r.code_expires_at, r.connection_id, "
                "r.used_at, r.user_id, r.granted_domains, r.granted_access, c.client_name "
                "FROM mcp_oauth_requests r LEFT JOIN mcp_oauth_clients c ON c.client_id = r.client_id "
                "WHERE r.code_hash = %s",
                (_hash(code_raw),),
            )
            row = cur.fetchone()
            if not row:
                return None
            if (
                row["used_at"] is not None
            ):  # RFC 6749 4.1.2: codigo repetido derruba o que ele emitiu
                if row["connection_id"] is not None:
                    _revoke_connection(cur, row["connection_id"])
                return None
            # Consome antes de conferir: tentativa com PKCE errado tambem queima o codigo.
            cur.execute(
                "UPDATE mcp_oauth_requests SET used_at = %s WHERE id = %s AND used_at IS NULL",
                (now, row["id"]),
            )
            if cur.rowcount == 0:
                return None
            ok = (
                row["client_id"] == client_id
                and row["redirect_uri"] == redirect_uri
                and row["code_expires_at"] is not None
                and row["code_expires_at"] > now
                and row["user_id"] is not None
                and row["granted_access"] in MCP_OAUTH_ACCESS_LEVELS
                and bool(row["granted_domains"])
                and _pkce_matches(code_verifier, row["code_challenge"])
            )
            if not ok:
                return None
            user_id = row["user_id"]
            # Reconectar o mesmo app substitui a conexao anterior (antes do teto: nao ocupa vaga).
            cur.execute(
                "UPDATE mcp_tokens SET revoked_at = CURRENT_TIMESTAMP WHERE user_id = %s AND kind = 'oauth' "
                "AND oauth_client_id = %s AND revoked_at IS NULL",
                (user_id, row["client_id"]),
            )
            # shortcut: contagem e insert sem trava (como em mcp_tokens); corrida passa do teto por 1.
            if count_active_mcp_tokens(cur, user_id) >= MCP_TOKEN_MAX_ACTIVE_PER_USER:
                return None
            client_name = (row["client_name"] or "")[:MCP_OAUTH_CLIENT_NAME_MAX_LENGTH] or None
            # expires_at da conexao = expiracao do refresh (janela deslizante no refresh): sem
            # refresh vivo, a conexao sai do teto e aparece expirada no Perfil.
            cur.execute(
                "INSERT INTO mcp_tokens (user_id, name, token_hash, token_prefix, access, domains, kind, "
                "oauth_client_id, client_name, expires_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    user_id,
                    (client_name or row["client_id"])[:MCP_TOKEN_NAME_MAX_LENGTH],
                    _hash(secrets.token_urlsafe(MCP_OAUTH_RANDOM_BYTES)),  # cru descartado: nunca autentica
                    MCP_OAUTH_CONNECTION_PREFIX,
                    row["granted_access"],
                    row["granted_domains"],
                    "oauth",
                    row["client_id"],
                    client_name,
                    _refresh_expires_at(now),
                ),
            )
            connection_id = cur.lastrowid
            # O pedido aponta para a conexao: e o que permite revoga-la no reuso do codigo.
            cur.execute(
                "UPDATE mcp_oauth_requests SET connection_id = %s WHERE id = %s",
                (connection_id, row["id"]),
            )
            tokens, _ = _issue_pair(cur, connection_id, row["granted_access"], now)
    return tokens


_SELECT_ROTATION = "SELECT revoked_at, replaced_by FROM mcp_oauth_tokens WHERE id = %s FOR UPDATE"


def _supersede_successor(cur, row: dict, now: datetime) -> int | None:
    """Reapresentacao de um refresh ja trocado (retry ou corrida perdida). Dentro de
    MCP_OAUTH_REFRESH_REUSE_GRACE_SECONDS, revoga o sucessor ainda nao trocado e os access vivos
    da conexao, para que o par emitido em seguida seja a unica cadeia viva (ADR 0061). Devolve o
    id do sucessor revogado, ou None quando nao ha o que tolerar (a conexao ja foi revogada se
    for reuso fora da janela ou cadeia bifurcada)."""
    # Releitura travada: a linha do _lookup_token pode ser anterior a rotacao concorrente
    # (snapshot do REPEATABLE READ), e a trava serializa retries simultaneos do mesmo refresh.
    cur.execute(_SELECT_ROTATION, (row["id"],))
    fresh = cur.fetchone()
    successor_id = fresh and fresh["replaced_by"]
    if successor_id is None:  # revogado por outro motivo: nunca tolera
        return None
    if now - fresh["revoked_at"] > timedelta(seconds=MCP_OAUTH_REFRESH_REUSE_GRACE_SECONDS):
        _revoke_connection(cur, row["connection_id"])
        logger.warning("mcp_oauth: reuso de refresh revogou a conexao %s", row["connection_id"])
        return None
    cur.execute(_SELECT_ROTATION, (successor_id,))
    successor = cur.fetchone()
    if successor is None or successor["revoked_at"] is not None:
        # O sucessor ja foi trocado: duas cadeias disputam a conexao.
        _revoke_connection(cur, row["connection_id"])
        logger.warning("mcp_oauth: cadeia de refresh bifurcada revogou a conexao %s", row["connection_id"])
        return None
    cur.execute(
        "UPDATE mcp_oauth_tokens SET revoked_at = %s WHERE id = %s AND revoked_at IS NULL",
        (now, successor_id),
    )
    # Nenhuma coluna liga o access ao refresh do mesmo par (created_at e do relogio do banco, por
    # statement, e ids nao sao garantidamente consecutivos); com uma so cadeia por conexao, os
    # access vivos sao todos dela. Custo: no maximo um 401 seguido de renovacao.
    cur.execute(
        "UPDATE mcp_oauth_tokens SET revoked_at = %s WHERE connection_id = %s AND kind = %s "
        "AND revoked_at IS NULL",
        (now, row["connection_id"], KIND_ACCESS),
    )
    logger.info("mcp_oauth: refresh reapresentado na janela substituiu a cadeia da conexao %s", row["connection_id"])
    return successor_id


def refresh(refresh_raw: str, client_id: str) -> OAuthTokens | None:
    """Rotaciona o refresh. Reapresentar um refresh ja trocado ate
    MCP_OAUTH_REFRESH_REUSE_GRACE_SECONDS depois da troca (resposta perdida no timeout ou
    renovacao concorrente do cliente) substitui o sucessor ainda nao trocado por um par novo,
    mantendo uma so cadeia viva (ADR 0061); fora da janela, ou se o sucessor ja foi trocado, o
    reuso revoga a conexao inteira."""
    if not refresh_raw or not refresh_raw.startswith(MCP_OAUTH_REFRESH_PREFIX):
        return None
    now = _now()
    with transaction() as conn:
        with conn.cursor() as cur:
            row = _lookup_token(cur, refresh_raw)
            if not row or row["kind"] != KIND_REFRESH:
                return None
            if row["revoked_at"] is not None and (
                row["replaced_by"] is None  # revogado por outro motivo: nunca tolera
                or now - row["revoked_at"] > timedelta(seconds=MCP_OAUTH_REFRESH_REUSE_GRACE_SECONDS)
            ):
                if row["replaced_by"] is not None:  # reuso fora da janela: o refresh vazou
                    _revoke_connection(cur, row["connection_id"])
                    logger.warning("mcp_oauth: reuso de refresh revogou a conexao %s", row["connection_id"])
                return None
            if (
                row["oauth_client_id"] != client_id
                or row["expires_at"] <= now
                or not _connection_usable(row)
            ):
                return None
            superseded_id = None
            rotated = row["revoked_at"] is not None
            if not rotated:
                cur.execute(
                    "UPDATE mcp_oauth_tokens SET revoked_at = %s WHERE id = %s AND revoked_at IS NULL",
                    (now, row["id"]),
                )
                rotated = cur.rowcount == 0  # outra rotacao venceu a corrida agora mesmo
            if rotated:
                superseded_id = _supersede_successor(cur, row, now)
                if superseded_id is None:
                    return None
            tokens, new_refresh_id = _issue_pair(cur, row["connection_id"], row["access"], now)
            if superseded_id is None:
                cur.execute(
                    "UPDATE mcp_oauth_tokens SET replaced_by = %s WHERE id = %s",
                    (new_refresh_id, row["id"]),
                )
            else:  # apresentado e sucessor revogado apontam o novo: reapresentar qualquer um cai aqui
                cur.execute(
                    "UPDATE mcp_oauth_tokens SET replaced_by = %s WHERE id IN (%s, %s)",
                    (new_refresh_id, row["id"], superseded_id),
                )
            cur.execute(  # janela deslizante: a conexao vive enquanto houver refresh vivo
                "UPDATE mcp_tokens SET expires_at = %s WHERE id = %s",
                (_refresh_expires_at(now), row["connection_id"]),
            )
    return tokens


def resolve_oauth_access_token(raw: str) -> McpTokenRecord | None:
    """Access token cru -> registro da conexao, ou None (invalido, expirado, revogado, conexao
    revogada, usuario inativo ou com troca de senha pendente). Falha de banco levanta o 503."""
    if not raw or not raw.startswith(MCP_OAUTH_ACCESS_PREFIX):
        return None
    try:
        with transaction() as conn:
            with conn.cursor() as cur:
                row = _lookup_token(cur, raw)
                if (
                    not row
                    or row["kind"] != KIND_ACCESS
                    or row["revoked_at"] is not None
                    or row["expires_at"] <= _now()
                    or not _connection_usable(row)
                ):
                    return None
                cur.execute(
                    "UPDATE mcp_tokens SET last_used_at = CURRENT_TIMESTAMP WHERE id = %s",
                    (row["connection_id"],),
                )
                return McpTokenRecord(
                    token_id=row["connection_id"],
                    user_id=row["user_id"],
                    role=row["role"],
                    access=row["access"],
                    domains=tuple(d for d in (row["domains"] or "").split(",") if d),
                )
    except Exception as exc:  # noqa: BLE001 - falha de consulta vira 503, nunca 401
        raise _auth_backend_unavailable("mcp_oauth_token", exc) from exc
