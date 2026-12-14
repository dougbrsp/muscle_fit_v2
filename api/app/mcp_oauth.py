"""OAuth 2.1 do servidor MCP (#417, lote 4). Camada HTTP; o banco fica em `mcp_oauth_store`.

Conferido em https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization
(e /client-registration) em 2026-12-03:
- descoberta por RFC 9728 (protected resource) e RFC 8414 (authorization server);
- cliente publico com PKCE S256 obrigatorio; `resource` (RFC 8707) = URI canonica do /mcp;
- registro por Client ID Metadata Document (client_id = URL https) ou DCR (RFC 7591);
- `iss` na resposta de autorizacao, inclusive de erro (RFC 9207).

Base publica: env `MCP_PUBLIC_BASE_URL`. Em Lambda (`AWS_LAMBDA_FUNCTION_NAME`) ela e obrigatoria:
sem ela /oauth/* e /.well-known/* respondem 503 e o /mcp responde 401 sem `resource_metadata` (o
Host recebido pode ser falsificado ou ser o do API Gateway). Fora da Lambda (DEV) deriva de X-Forwarded-Proto/X-Forwarded-Host.

CORS: o CORSMiddleware do app so libera as origens de `CORS_ALLOWED_ORIGINS` (com credenciais).
Descoberta e token respondem `Access-Control-Allow-Origin: *` no proprio handler: GET e POST
form-urlencoded sao requisicoes "simples" (sem preflight), e `*` nunca vale com credenciais.
O POST JSON do /oauth/register exige preflight, que o middleware recusa para origem fora da
lista: clientes web de outra origem usam CIMD (o client_id e a propria URL).
"""

from __future__ import annotations

import hashlib
import http.client
import ipaddress
import json
import logging
import os
import random
import secrets
import socket
import ssl
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from urllib.parse import parse_qs, urlencode, urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field, model_validator
from starlette.concurrency import run_in_threadpool

from . import mcp_oauth_store as store
from .client_ip import client_ip
from .db import transaction
from .mcp_tokens import (
    MCP_WRITE_SECTIONS,
    McpSectionError,
    reject_legacy_access,
    require_session_credential,
    write_sections_catalog,
)
from .runtime_guard import em_lambda_real
from .security import Identity

router = APIRouter(tags=["mcp-oauth"])

PUBLIC_BASE_URL_ENV = "MCP_PUBLIC_BASE_URL"
APP_BASE_URL_ENV = "APP_BASE_URL"
CONSENT_PATH = "/conectar"
SCOPE_READ = "mcp:read"
SCOPE_WRITE = "mcp:write"
SCOPES = (SCOPE_READ, SCOPE_WRITE)
SCOPE_MAX_LENGTH = 256
STATE_MAX_LENGTH = 512
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "[::1]", "::1"})
DCR_MAX_REDIRECT_URIS = 10
URI_MAX_LENGTH = 2048
CLIENT_ID_MAX_LENGTH = 512
CIMD_MAX_AGE_HOURS = 24
CIMD_STALE_FALLBACK_MAX_DAYS = 7  # linha CIMD vencida so serve de fallback se buscada ha menos que isso
THROTTLE_CLEANUP_LIMIT = 500  # linhas apagadas por limpeza oportunista de password_reset_attempts
CIMD_TIMEOUT_SECONDS = 3.0  # por operacao de socket
CIMD_TOTAL_DEADLINE_SECONDS = 4.0  # relogio total da busca (DNS + conexao + leitura)
CIMD_MAX_BYTES = 32 * 1024
CIMD_READ_CHUNK_BYTES = 4096
CIMD_FETCH_WORKERS = 4
CIMD_NEGATIVE_CACHE_SECONDS = 300
CIMD_NEGATIVE_CACHE_MAX = 1000
# Um balde por rota (scope e VARCHAR(16) de password_reset_attempts): authorize nao bloqueia o token.
THROTTLE_CLEANUP_EVERY = 20  # a limpeza roda em ~1 de cada N tentativas
_DNS_DEFINITIVO = {socket.EAI_NONAME, *([socket.EAI_NODATA] if hasattr(socket, "EAI_NODATA") else [])}
THROTTLE_SCOPE_REGISTER ="mcp_oauth_reg"
THROTTLE_SCOPE_AUTHORIZE = "mcp_oauth_auth"  # authorize e busca CIMD
THROTTLE_SCOPE_TOKEN = "mcp_oauth_tok"  # so falhas do /oauth/token
THROTTLE_WINDOW_MINUTES = 15
THROTTLE_MAX_PER_IP = 30
# NAT64 (RFC 6052/8215) e 6to4 embutem um IPv4 arbitrario: recusados por inteiro.
BLOCKED_IPV6_NETWORKS = tuple(
    ipaddress.ip_network(n) for n in ("64:ff9b::/96", "64:ff9b:1::/48", "2002::/16")
)

logger = logging.getLogger(__name__)

NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}
CORS_PUBLIC = {"Access-Control-Allow-Origin": "*"}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)  # UTC naive, o relogio do store


# ---------------------------------------------------------------- base publica


def public_base_url(request: Request) -> str:
    forced = os.environ.get(PUBLIC_BASE_URL_ENV, "").strip().rstrip("/")
    if forced:
        return forced
    if em_lambda_real():  # falha fechada: nunca confiar no Host/X-Forwarded-Host em producao
        raise HTTPException(status_code=503, detail="Servidor OAuth sem base publica configurada.")
    proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower() or request.url.scheme
    host = request.headers.get("x-forwarded-host", "").split(",")[0].strip() or request.headers.get("host") or request.url.netloc
    return f"{proto}://{host}"


def resource_url(request: Request) -> str:
    return public_base_url(request) + "/mcp"


def resource_metadata_url(request: Request) -> str:
    return public_base_url(request) + "/.well-known/oauth-protected-resource/mcp"


# ---------------------------------------------------------------- limite por IP


def _throttle_hash(ip: str, scope: str) -> str:
    return hashlib.sha256(f"{scope}:{ip}".encode("utf-8")).hexdigest()


def _ip_count(ip: str, scope: str) -> int:
    since = _utcnow() - timedelta(minutes=THROTTLE_WINDOW_MINUTES)
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) AS n FROM password_reset_attempts "
                "WHERE scope = %s AND subject_hash = %s AND created_at >= %s",
                (scope, _throttle_hash(ip, scope), since),
            )
            row = cur.fetchone()
    return int((row or {}).get("n") or 0)


def _ip_blocked(ip: str, scope: str) -> bool:
    """So conta (nao registra): portao do /oauth/token, onde so falha conta."""
    return _ip_count(ip, scope) >= THROTTLE_MAX_PER_IP


def _ip_attempt(ip: str, scope: str) -> bool:
    """Registra a tentativa e so depois conta (inclusive ela): True = acima do limite.
    INSERT e COUNT em transacoes separadas: o COUNT ve as tentativas ja confirmadas das
    requisicoes concorrentes, entao N chamadas simultaneas nao passam todas."""
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO password_reset_attempts (scope, subject_hash, created_at) VALUES (%s, %s, %s)",
                (scope, _throttle_hash(ip, scope), _utcnow()),
            )
    if random.randrange(THROTTLE_CLEANUP_EVERY) == 0:  # limpeza amostrada: poupa idas ao banco
        _cleanup_attempts()
    return _ip_count(ip, scope) > THROTTLE_MAX_PER_IP


def _cleanup_attempts() -> None:
    """Best-effort: apaga tentativas OAuth fora da janela; nunca bloqueia a requisicao."""
    try:
        since = _utcnow() - timedelta(minutes=THROTTLE_WINDOW_MINUTES)
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM password_reset_attempts WHERE scope IN (%s, %s, %s) "
                    f"AND created_at < %s LIMIT {THROTTLE_CLEANUP_LIMIT}",
                    (THROTTLE_SCOPE_REGISTER, THROTTLE_SCOPE_AUTHORIZE, THROTTLE_SCOPE_TOKEN, since),
                )
    except Exception as exc:
        logger.warning("mcp_oauth: limpeza de tentativas falhou (%s)", type(exc).__name__)


def _too_many() -> JSONResponse:
    return JSONResponse(
        {"error": "slow_down", "error_description": "Muitas requisicoes. Tente novamente em alguns minutos."},
        status_code=429,
        headers={**NO_STORE, **CORS_PUBLIC},
    )


# ---------------------------------------------------------------- descoberta


def _protected_resource(request: Request) -> JSONResponse:
    return JSONResponse(
        {
            "resource": resource_url(request),
            "authorization_servers": [public_base_url(request)],
            "scopes_supported": list(SCOPES),
            "bearer_methods_supported": ["header"],
        },
        headers=CORS_PUBLIC,
    )


@router.get("/.well-known/oauth-protected-resource", include_in_schema=False)
def oauth_protected_resource(request: Request):
    return _protected_resource(request)


@router.get("/.well-known/oauth-protected-resource/mcp", include_in_schema=False)
def oauth_protected_resource_mcp(request: Request):
    return _protected_resource(request)


@router.get("/.well-known/oauth-authorization-server", include_in_schema=False)
def oauth_authorization_server(request: Request):
    base = public_base_url(request)
    return JSONResponse(
        {
            "issuer": base,
            "authorization_endpoint": base + "/oauth/authorize",
            "token_endpoint": base + "/oauth/token",
            "registration_endpoint": base + "/oauth/register",
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": ["none"],
            "scopes_supported": list(SCOPES),
            "client_id_metadata_document_supported": True,
            "authorization_response_iss_parameter_supported": True,
        },
        headers=CORS_PUBLIC,
    )


# ---------------------------------------------------------------- validacao de URIs


def ascii_host(host: Optional[str]) -> Optional[str]:
    """Host em punycode (IDNA), minusculo; None se nao converte (host nao ASCII invalido)."""
    if not host:
        return None
    try:
        return host.encode("idna").decode("ascii").lower()
    except UnicodeError:
        return None


def valid_redirect_uri(uri: Any) -> bool:
    """https, ou http so em loopback (qualquer porta); sem fragmento nem credenciais."""
    if not isinstance(uri, str) or not uri or len(uri) > URI_MAX_LENGTH:
        return False
    try:
        parts = urlsplit(uri)
        parts.port  # noqa: B018 - porta invalida levanta ValueError
    except ValueError:
        return False
    if "#" in uri or not parts.hostname or parts.username or parts.password or ascii_host(parts.hostname) is None:
        return False
    if parts.scheme == "https":
        return True
    return parts.scheme == "http" and (parts.hostname in LOOPBACK_HOSTS)


def _is_cimd_client_id(client_id: str) -> bool:
    try:
        parts = urlsplit(client_id)
    except ValueError:
        return False
    return (
        parts.scheme == "https"
        and ascii_host(parts.hostname) is not None
        and parts.path not in ("", "/")
    )


# ---------------------------------------------------------------- CIMD com protecao SSRF


class CimdError(Exception):
    pass


class CimdTransientError(CimdError):
    """Prazo esgotado ou erro de rede: nao entra no cache negativo (o documento pode estar bom)."""


def _public_ip(raw: str) -> bool:
    ip = ipaddress.ip_address(raw.split("%", 1)[0])
    if isinstance(ip, ipaddress.IPv6Address):
        if any(ip in net for net in BLOCKED_IPV6_NETWORKS):
            return False
        if ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or not ip.is_global
    )


def _resolve(host: str) -> list[str]:
    return [info[4][0] for info in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)]


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """Conecta no IP ja validado (sem nova resolucao: evita DNS rebinding); SNI/certificado do host."""

    def __init__(self, host: str, ip: str, timeout: float):
        super().__init__(host, 443, timeout=timeout, context=ssl.create_default_context())
        self._pinned_ip = ip

    def connect(self) -> None:
        raw = socket.create_connection((self._pinned_ip, self.port), self.timeout)
        self.live_sock = raw
        try:
            tls = self._context.wrap_socket(raw, server_hostname=self.host, do_handshake_on_connect=False)
        except Exception:
            try:
                raw.close()
            except OSError:
                pass
            raise
        self.live_sock = tls  # referencia propria: o http.client zera self.sock com Connection: close
        self.sock = tls
        tls.do_handshake()

    def abort(self) -> None:
        """Chamado de outra thread no fim do prazo: shutdown acorda o recv bloqueado."""
        try:
            self.live_sock.shutdown(socket.SHUT_RDWR)
        except (AttributeError, OSError):
            pass


# Pool proprio e limitado: a busca inteira roda nele e o chamador espera no maximo o prazo total;
# no fim do prazo o chamador derruba o socket (`abort`), o que libera o worker preso em recv.
# shortcut: um getaddrinfo lento nao e interrompivel e segura o worker ate o resolvedor desistir;
# com todos os workers presos, a busca seguinte so estoura o prazo (CIMD indisponivel, nunca a API).
_CIMD_POOL = ThreadPoolExecutor(max_workers=CIMD_FETCH_WORKERS, thread_name_prefix="cimd")


def _remaining(deadline: float) -> float:
    left = deadline - time.monotonic()
    if left <= 0:
        raise CimdTransientError("prazo total esgotado")
    return left


def _settimeout(conn: Any, deadline: float) -> None:
    sock = getattr(conn, "live_sock", None) or getattr(conn, "sock", None)
    left = _remaining(deadline)
    if sock is not None:
        sock.settimeout(left)


def _fetch_blocking(host: str, path: str, deadline: float, opened: list) -> bytes:
    ips = _resolve(host)
    if not ips or not all(_public_ip(ip) for ip in ips):
        raise CimdError("endereco nao publico")
    conn = _PinnedHTTPSConnection(host, ips[0], min(CIMD_TIMEOUT_SECONDS, _remaining(deadline)))
    opened.append(conn)
    try:
        conn.request("GET", path, headers={"Accept": "application/json", "User-Agent": "musclefit-mcp-oauth"})
        _settimeout(conn, deadline)
        resp = conn.getresponse()
        if resp.status != 200:  # http.client nao segue redirecionamento
            raise CimdError(f"status {resp.status}")
        body = bytearray()
        while True:
            _settimeout(conn, deadline)
            chunk = resp.read1(CIMD_READ_CHUNK_BYTES)
            if not chunk:
                return bytes(body)
            body += chunk
            if len(body) > CIMD_MAX_BYTES:
                raise CimdError("documento grande demais")
            _remaining(deadline)
    finally:
        conn.close()


def _fetch_json(url: str) -> Any:
    deadline = time.monotonic() + CIMD_TOTAL_DEADLINE_SECONDS
    parts = urlsplit(url)
    host = ascii_host(parts.hostname)
    if parts.scheme != "https" or not host or parts.port not in (None, 443) or parts.username:
        raise CimdError("client_id precisa ser URL https na porta padrao")
    path = parts.path + (f"?{parts.query}" if parts.query else "")
    if any(not 32 < ord(ch) < 127 for ch in path):
        raise CimdError("caminho invalido")
    opened: list = []
    future = _CIMD_POOL.submit(_fetch_blocking, host, path, deadline, opened)
    try:
        body = future.result(timeout=_remaining(deadline))
    except FutureTimeout as exc:
        future.cancel()
        for conn in opened:
            conn.abort()
        raise CimdTransientError("prazo total esgotado") from exc
    except ssl.SSLCertVerificationError as exc:  # certificado ruim: definitivo
        raise CimdError("certificado invalido") from exc
    except socket.gaierror as exc:
        if exc.errno in _DNS_DEFINITIVO:  # NXDOMAIN: definitivo; EAI_AGAIN/EAI_FAIL sao temporarios
            raise CimdError("host inexistente") from exc
        raise CimdTransientError("dns") from exc
    except (OSError, http.client.HTTPException) as exc:
        raise CimdTransientError("rede") from exc
    try:
        return json.loads(body)
    except ValueError as exc:
        raise CimdError("json invalido") from exc


def _str_or_none(value: Any, max_len: int) -> Optional[str]:
    return value[:max_len] if isinstance(value, str) and value else None


def _load_cimd(client_id: str) -> Optional[dict]:
    """Documento valido -> grava e devolve o cliente; senao None. Prazo/rede: CimdTransientError."""
    try:
        doc = _fetch_json(client_id)
    except CimdTransientError:
        raise
    except (CimdError, ValueError):  # ValueError: porta/URL malformada no urlsplit
        return None
    if not isinstance(doc, dict) or doc.get("client_id") != client_id:
        return None
    uris = doc.get("redirect_uris")
    if not isinstance(uris, list) or not uris or len(uris) > DCR_MAX_REDIRECT_URIS or not all(valid_redirect_uri(u) for u in uris):
        return None
    if doc.get("token_endpoint_auth_method", "none") != "none":
        return None
    name = _str_or_none(doc.get("client_name"), store.MCP_OAUTH_CLIENT_NAME_MAX_LENGTH)
    client_uri = _str_or_none(doc.get("client_uri"), URI_MAX_LENGTH)
    if client_uri and not client_uri.startswith("https://"):
        client_uri = None  # vai para a tela de consentimento: so https
    store.save_client(client_id, "cimd", name, client_uri, uris)
    return {"client_id": client_id, "registration": "cimd", "client_name": name, "client_uri": client_uri, "redirect_uris": uris}


# client_id -> monotonic de expiracao. Memoria do processo (cada Lambda tem a sua): serve para
# nao repetir a busca de um documento ruim a cada /authorize.
_cimd_negative: dict[str, float] = {}


def _cimd_recently_failed(client_id: str) -> bool:
    until = _cimd_negative.get(client_id)
    return until is not None and until > time.monotonic()


def _cimd_remember_failure(client_id: str) -> None:
    if len(_cimd_negative) >= CIMD_NEGATIVE_CACHE_MAX:  # client_id e do atacante: teto de memoria
        _cimd_negative.clear()
    _cimd_negative[client_id] = time.monotonic() + CIMD_NEGATIVE_CACHE_SECONDS


def _client_for_authorize(client_id: str) -> Optional[dict]:
    if not client_id or len(client_id) > CLIENT_ID_MAX_LENGTH:
        return None
    client = store.get_client(client_id)
    if not _is_cimd_client_id(client_id):
        return client
    fetched = (client or {}).get("metadata_fetched_at")
    fresh = isinstance(fetched, datetime) and fetched > _utcnow() - timedelta(hours=CIMD_MAX_AGE_HOURS)
    if client and client.get("registration") == "cimd" and fresh:
        return client
    if _cimd_recently_failed(client_id):
        return None
    try:
        loaded = _load_cimd(client_id)
    except CimdTransientError:  # sem cache negativo; a linha CIMD vencida so serve de fallback se recente
        recent = isinstance(fetched, datetime) and fetched > _utcnow() - timedelta(days=CIMD_STALE_FALLBACK_MAX_DAYS)
        return client if client and client.get("registration") == "cimd" and recent else None
    if loaded is None:
        _cimd_remember_failure(client_id)
    return loaded


# ---------------------------------------------------------------- DCR


def _dcr_error(code: str, description: str) -> JSONResponse:
    return JSONResponse({"error": code, "error_description": description}, status_code=400, headers=NO_STORE)


@router.post("/oauth/register", include_in_schema=False)
async def oauth_register(request: Request):
    if await run_in_threadpool(_ip_attempt, client_ip(request), THROTTLE_SCOPE_REGISTER):  # toda chamada conta
        return _too_many()
    try:
        meta = json.loads(await request.body())
    except ValueError:
        return _dcr_error("invalid_client_metadata", "JSON invalido.")
    if not isinstance(meta, dict):
        return _dcr_error("invalid_client_metadata", "Esperado objeto JSON.")
    uris = meta.get("redirect_uris")
    if not isinstance(uris, list) or not uris or len(uris) > DCR_MAX_REDIRECT_URIS:
        return _dcr_error("invalid_redirect_uri", "redirect_uris obrigatorio (1 a 10).")
    if not all(valid_redirect_uri(u) for u in uris):
        return _dcr_error("invalid_redirect_uri", "redirect_uri precisa ser https (ou http em loopback), sem fragmento.")
    if meta.get("token_endpoint_auth_method", "none") != "none":
        return _dcr_error("invalid_client_metadata", "So cliente publico: token_endpoint_auth_method 'none'.")
    grants, responses = meta.get("grant_types") or ["authorization_code"], meta.get("response_types") or ["code"]
    if not isinstance(grants, list) or not all(g in ("authorization_code", "refresh_token") for g in grants):
        return _dcr_error("invalid_client_metadata", "grant_types nao suportado.")
    if not isinstance(responses, list) or not all(r == "code" for r in responses):
        return _dcr_error("invalid_client_metadata", "response_types nao suportado.")
    name, client_uri = meta.get("client_name"), meta.get("client_uri")
    if name is not None and (not isinstance(name, str) or len(name) > store.MCP_OAUTH_CLIENT_NAME_MAX_LENGTH):
        return _dcr_error("invalid_client_metadata", "client_name invalido.")
    if client_uri is not None and (
        not isinstance(client_uri, str) or len(client_uri) > URI_MAX_LENGTH or not client_uri.startswith("https://")
    ):
        return _dcr_error("invalid_client_metadata", "client_uri invalido.")
    client_id = "mfc_" + secrets.token_urlsafe(24)
    await run_in_threadpool(store.save_client, client_id, "dcr", name or None, client_uri or None, uris)
    return JSONResponse(
        {
            "client_id": client_id,
            "client_id_issued_at": int(_utcnow().timestamp()),
            "redirect_uris": uris,
            "client_name": name,
            "client_uri": client_uri,
            "token_endpoint_auth_method": "none",
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
        },
        status_code=201,
        headers=NO_STORE,
    )


# ---------------------------------------------------------------- autorizacao


def _with_query(uri: str, params: dict[str, Any]) -> str:
    query = urlencode({k: v for k, v in params.items() if v is not None})
    return uri + ("&" if "?" in uri else "?") + query


def _redirect(uri: str, params: dict[str, Any]) -> RedirectResponse:
    return RedirectResponse(_with_query(uri, params), status_code=302)


def _authorize_page_error(message: str, status_code: int = 400) -> HTMLResponse:
    # Cliente ou redirect_uri invalidos: nunca redireciona (RFC 6749 4.1.2.1).
    return HTMLResponse(
        f"<!doctype html><meta charset='utf-8'><title>Conexao recusada</title><p>{message}</p>",
        status_code=status_code,
    )


def _normalize_scope(scope: Optional[str]) -> Optional[str]:
    """Escopo deduplicado na ordem recebida (vazio = mcp:read); None se invalido ou longo demais."""
    raw = (scope or "").strip()
    if len(raw) > SCOPE_MAX_LENGTH:
        return None
    parts = list(dict.fromkeys(raw.split())) or [SCOPE_READ]
    return " ".join(parts) if all(s in SCOPES for s in parts) else None


@router.get("/oauth/authorize", include_in_schema=False)
def oauth_authorize(
    request: Request,
    response_type: Optional[str] = None,
    client_id: Optional[str] = None,
    redirect_uri: Optional[str] = None,
    code_challenge: Optional[str] = None,
    code_challenge_method: Optional[str] = None,
    state: Optional[str] = None,
    resource: Optional[str] = None,
    scope: Optional[str] = None,
):
    iss = public_base_url(request)  # antes de qualquer busca: Lambda sem base falha aqui (503)
    if _ip_attempt(client_ip(request), THROTTLE_SCOPE_AUTHORIZE):  # cobre a busca CIMD e a gravacao do pedido
        return _authorize_page_error("Muitas requisicoes. Tente novamente em alguns minutos.", 429)
    if state is not None and len(state) > STATE_MAX_LENGTH:
        return _authorize_page_error("state grande demais.")
    client = _client_for_authorize(client_id or "")
    if client is None:
        return _authorize_page_error("Cliente desconhecido ou com metadados invalidos.")
    if not redirect_uri or redirect_uri not in client["redirect_uris"]:
        return _authorize_page_error("redirect_uri nao registrado para este cliente.")
    verified = client.get("registration") == "cimd"

    def fail(error: str, description: str):
        # RFC 9700 4.11.2: cliente DCR nao tem identidade verificada; erro vira pagina, nao 302.
        if not verified:
            return _authorize_page_error(f"Pedido de conexao invalido ({error}).")
        return _redirect(redirect_uri, {"error": error, "error_description": description, "state": state, "iss": iss})

    if response_type != "code":
        return fail("unsupported_response_type", "So response_type=code.")
    if code_challenge_method != "S256" or not store.valid_pkce_value(code_challenge):
        return fail("invalid_request", "PKCE S256 obrigatorio.")
    if (resource or "").rstrip("/") != resource_url(request):
        return fail("invalid_target", "resource precisa ser a URI canonica do servidor MCP.")
    normalized = _normalize_scope(scope)
    if normalized is None:
        return fail("invalid_scope", "Escopos suportados: mcp:read e mcp:write.")
    app_base = os.environ.get(APP_BASE_URL_ENV, "").strip().rstrip("/")
    if not app_base:
        return _authorize_page_error("Servico de consentimento indisponivel.", 503)
    request_id = store.create_request(client["client_id"], redirect_uri, code_challenge, state, resource_url(request), normalized)
    return RedirectResponse(f"{app_base}{CONSENT_PATH}?{urlencode({'pedido': request_id})}", status_code=302)


# ---------------------------------------------------------------- consentimento (so sessao)


class DecisaoIn(BaseModel):
    @model_validator(mode="before")
    @classmethod
    def _sem_access(cls, data):
        return reject_legacy_access(data)

    approve: bool
    domains: list[str] = Field(default_factory=list, max_length=10)
    write_sections: list[str] = Field(default_factory=list, max_length=len(MCP_WRITE_SECTIONS))


def _pending_or_404(request_id: str) -> dict:
    pedido = store.get_request(request_id)
    if pedido is None:
        raise HTTPException(status_code=404, detail="Pedido de conexao inexistente ou expirado.")
    return pedido


@router.get("/oauth/authorize/requests/{request_id}")
def oauth_request_info(request_id: str, identity: Identity = Depends(require_session_credential)):
    pedido = _pending_or_404(request_id)
    client = store.get_client(pedido["client_id"]) or {}
    scope = pedido.get("scope") or SCOPE_READ
    verified = client.get("registration") == "cimd"
    return {
        "client_id": pedido["client_id"],
        "client_name": client.get("client_name"),
        "client_uri": client.get("client_uri"),
        "registration": client.get("registration"),
        "verified": verified,  # CIMD: o client_id e uma URL https do proprio cliente
        "client_id_host": ascii_host(urlsplit(pedido["client_id"]).hostname) if verified else None,
        "redirect_host": ascii_host(urlsplit(pedido["redirect_uri"]).hostname),
        "scope": scope,
        "write_requested": SCOPE_WRITE in scope.split(),
        "write_sections_catalog": write_sections_catalog(),
    }


@router.post("/oauth/authorize/requests/{request_id}/decisao")
def oauth_request_decision(
    request_id: str, payload: DecisaoIn, request: Request, identity: Identity = Depends(require_session_credential)
):
    pedido = _pending_or_404(request_id)
    base = {"state": pedido.get("state"), "iss": public_base_url(request)}
    if not payload.approve:
        if not store.deny_request(request_id):
            raise HTTPException(status_code=410, detail="Pedido ja encerrado.")
        return {"redirect_url": _with_query(pedido["redirect_uri"], {"error": "access_denied", **base})}
    if payload.write_sections and SCOPE_WRITE not in (pedido.get("scope") or "").split():
        raise HTTPException(status_code=400, detail="O cliente nao pediu escrita (mcp:write).")
    try:
        code = store.approve_request(request_id, identity.user_id, payload.domains, payload.write_sections)
    except store.McpOAuthLimitError:
        raise HTTPException(status_code=409, detail="Limite de conexoes e tokens ativos atingido. Revogue um no Perfil.")
    except McpSectionError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except ValueError:
        raise HTTPException(status_code=400, detail="Escolha ao menos um dominio valido.")
    if code is None:
        raise HTTPException(status_code=410, detail="Pedido ja encerrado.")
    return {"redirect_url": _with_query(pedido["redirect_uri"], {"code": code, **base})}


# ---------------------------------------------------------------- token


def _token_error(error: str, description: str) -> JSONResponse:
    return JSONResponse({"error": error, "error_description": description}, status_code=400, headers={**NO_STORE, **CORS_PUBLIC})


def _token_response(tokens: store.OAuthTokens) -> JSONResponse:
    scope = SCOPE_READ + (" " + SCOPE_WRITE if tokens.access == "write" else "")
    return JSONResponse(
        {
            "access_token": tokens.access_token,
            "token_type": "Bearer",
            "expires_in": tokens.expires_in,
            "refresh_token": tokens.refresh_token,
            "scope": scope,
        },
        headers={**NO_STORE, **CORS_PUBLIC},
    )


def _token_sync(form: dict[str, str], ip: str, canonical: str) -> JSONResponse:
    # So falha conta (refresh legitimo de cliente hospedado sai de poucos IPs): portao so le,
    # e cada falha registra pelo helper atomico.
    if _ip_blocked(ip, THROTTLE_SCOPE_TOKEN):
        return _too_many()
    grant = form.get("grant_type")
    if grant not in ("authorization_code", "refresh_token"):
        return _token_error("unsupported_grant_type", "grant_type suportado: authorization_code ou refresh_token.")
    client_id = form.get("client_id", "")
    resource = form.get("resource")
    if not client_id:
        return _token_error("invalid_request", "client_id obrigatorio.")
    if resource is not None and resource.rstrip("/") != canonical:
        return _token_error("invalid_target", "resource precisa ser a URI canonica do servidor MCP.")
    if len(client_id) > CLIENT_ID_MAX_LENGTH or store.get_client(client_id) is None:
        _ip_attempt(ip, THROTTLE_SCOPE_TOKEN)
        return _token_error("invalid_client", "Cliente desconhecido.")
    if grant == "authorization_code":
        code, redirect_uri, verifier = form.get("code"), form.get("redirect_uri"), form.get("code_verifier")
        if not code or not redirect_uri or not verifier:
            return _token_error("invalid_request", "code, redirect_uri e code_verifier obrigatorios.")
        tokens = store.exchange_code(code, client_id, redirect_uri, verifier)
    else:
        refresh_raw = form.get("refresh_token")
        if not refresh_raw:
            return _token_error("invalid_request", "refresh_token obrigatorio.")
        tokens = store.refresh(refresh_raw, client_id)
    if tokens is None:
        _ip_attempt(ip, THROTTLE_SCOPE_TOKEN)
        return _token_error("invalid_grant", "Codigo ou refresh token invalido, expirado ou ja usado.")
    return _token_response(tokens)


@router.post("/oauth/token", include_in_schema=False)
async def oauth_token(request: Request):
    raw = (await request.body()).decode("utf-8", "replace")
    form = {k: v[0] for k, v in parse_qs(raw, keep_blank_values=False).items()}
    return await run_in_threadpool(_token_sync, form, client_ip(request), resource_url(request))
