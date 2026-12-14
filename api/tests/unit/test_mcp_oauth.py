"""OAuth 2.1 do servidor MCP (#417 lote 4): camada HTTP com o store falso (sem banco)."""

from __future__ import annotations

import base64
import hashlib
import socket
import ssl
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from app import mcp_oauth
from app import mcp_oauth_store as store
from app.cors_config import cors_middleware_kwargs
from app import mcp_tokens
from app.mcp_tokens import McpTokenRecord
from app.security import Identity, get_current_identity

BASE = "http://testserver"
RESOURCE = BASE + "/mcp"
REDIRECT = "https://cliente.exemplo.com/cb"
VERIFIER = "v" * 50
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).rstrip(b"=").decode()
SESSAO = Identity(user_id=7, role="regular", source="session")
_IP_ATTEMPT_REAL, _IP_BLOCKED_REAL = mcp_oauth._ip_attempt, mcp_oauth._ip_blocked


class FakeStore:
    def __init__(self):
        self.clients: dict[str, dict] = {}
        self.requests: dict[str, dict] = {}
        self.codes: dict[str, dict] = {}
        self.refreshes: dict[str, str] = {}
        self.access: dict[str, McpTokenRecord] = {}
        self.limite = False

    def save_client(self, client_id, registration, client_name, client_uri, redirect_uris):
        self.clients[client_id] = {
            "client_id": client_id, "registration": registration, "client_name": client_name,
            "client_uri": client_uri, "redirect_uris": list(redirect_uris), "metadata_fetched_at": datetime.utcnow(),
        }

    def get_client(self, client_id):
        return self.clients.get(client_id)

    def create_request(self, client_id, redirect_uri, code_challenge, state, resource, scope):
        rid = f"pedido{len(self.requests)}"
        self.requests[rid] = {"id": rid, "client_id": client_id, "redirect_uri": redirect_uri,
                              "code_challenge": code_challenge, "state": state, "resource": resource,
                              "scope": scope, "fechado": False}
        return rid

    def get_request(self, rid):
        r = self.requests.get(rid)
        return None if r is None or r["fechado"] else r

    def approve_request(self, rid, user_id, domains, write_sections=None):
        if self.limite:
            raise store.McpOAuthLimitError
        if not domains:
            raise ValueError
        sections = tuple(mcp_tokens.normalize_write_sections(write_sections, domains))
        access = mcp_tokens.access_for(sections)
        r = self.requests[rid]
        r["fechado"] = True
        code = f"code-{rid}"
        self.codes[code] = {**r, "user_id": user_id, "access": access, "domains": tuple(domains), "sections": sections}
        return code

    def deny_request(self, rid):
        self.requests[rid]["fechado"] = True
        return True

    def _par(self, info):
        n = len(self.access)
        acc, ref = f"mfa_a{n}", f"mfr_r{n}"
        self.access[acc] = McpTokenRecord(n, info["user_id"], "regular", info["access"], info["domains"], info["sections"])
        self.refreshes[ref] = info
        return store.OAuthTokens(acc, ref, store.MCP_OAUTH_ACCESS_TTL_SECONDS, info["access"])

    def exchange_code(self, code, client_id, redirect_uri, verifier):
        info = self.codes.pop(code, None)  # uso unico
        if not info or info["client_id"] != client_id or info["redirect_uri"] != redirect_uri:
            return None
        if store._pkce_s256(verifier) != info["code_challenge"]:
            return None
        return self._par(info)

    def refresh(self, raw, client_id):
        info = self.refreshes.pop(raw, None)
        return self._par(info) if info and info["client_id"] == client_id else None

    def resolve_oauth_access_token(self, raw):
        raise AssertionError("o /token nao rele o access: a resposta vem de OAuthTokens")


@pytest.fixture
def fake(monkeypatch):
    f = FakeStore()
    for nome in ("save_client", "get_client", "create_request", "get_request", "approve_request",
                 "deny_request", "exchange_code", "refresh", "resolve_oauth_access_token"):
        monkeypatch.setattr(store, nome, getattr(f, nome))
    monkeypatch.setattr(mcp_oauth, "_ip_blocked", lambda ip, scope: False)
    monkeypatch.setattr(mcp_oauth, "_ip_attempt", lambda ip, scope: False)
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
    mcp_oauth._cimd_negative.clear()
    monkeypatch.setenv("APP_BASE_URL", "https://app.exemplo.com")
    monkeypatch.delenv("MCP_PUBLIC_BASE_URL", raising=False)
    f.save_client("dcr-1", "dcr", "Cliente", "https://cliente.exemplo.com", [REDIRECT])
    return f


def _app(identity=SESSAO):
    app = FastAPI()
    app.add_middleware(CORSMiddleware, **cors_middleware_kwargs())
    app.include_router(mcp_oauth.router)
    if identity is not None:
        app.dependency_overrides[get_current_identity] = lambda: identity
    return app


@pytest.fixture
def client(fake):
    return TestClient(_app(), follow_redirects=False)


def _authorize(client, **over):
    params = {"response_type": "code", "client_id": "dcr-1", "redirect_uri": REDIRECT, "code_challenge": CHALLENGE,
              "code_challenge_method": "S256", "state": "st", "resource": RESOURCE, "scope": "mcp:read mcp:write"}
    params.update(over)
    return client.get("/oauth/authorize", params={k: v for k, v in params.items() if v is not None})


def _query(url):
    return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}


def _code(client, access="read", sections=None):
    pedido = _query(_authorize(client).headers["location"])["pedido"]
    r = client.post(f"/oauth/authorize/requests/{pedido}/decisao", json={"approve": True, "domains": ["nutricao"], "write_sections": sections if sections is not None else (["nutricao"] if access == "write" else [])})
    return _query(r.json()["redirect_url"])["code"]


# ---------------------------------------------------------------- descoberta


def test_descoberta(client, monkeypatch):
    for path in ("/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp"):
        pr = client.get(path).json()
        assert pr["resource"] == RESOURCE and pr["authorization_servers"] == [BASE]
        assert pr["scopes_supported"] == ["mcp:read", "mcp:write"] and pr["bearer_methods_supported"] == ["header"]
    md = client.get("/.well-known/oauth-authorization-server").json()
    assert md["issuer"] == BASE and md["token_endpoint"] == BASE + "/oauth/token"
    assert md["authorization_endpoint"] == BASE + "/oauth/authorize" and md["registration_endpoint"] == BASE + "/oauth/register"
    assert md["code_challenge_methods_supported"] == ["S256"] and md["token_endpoint_auth_methods_supported"] == ["none"]
    assert md["client_id_metadata_document_supported"] is True and md["authorization_response_iss_parameter_supported"] is True
    # proxy: X-Forwarded-*; env tem precedencia
    fwd = client.get("/.well-known/oauth-protected-resource", headers={"X-Forwarded-Proto": "https", "X-Forwarded-Host": "api.x.com"})
    assert fwd.json()["resource"] == "https://api.x.com/mcp"
    monkeypatch.setenv("MCP_PUBLIC_BASE_URL", "https://api.musclefit.com.br/")
    assert client.get("/.well-known/oauth-authorization-server").json()["issuer"] == "https://api.musclefit.com.br"


def test_cors_descoberta_e_token_para_origem_fora_da_lista(client):
    origem = {"Origin": "https://claude.ai"}
    r = client.get("/.well-known/oauth-authorization-server", headers=origem)
    assert r.headers["access-control-allow-origin"] == "*"
    t = client.post("/oauth/token", data={"grant_type": "x"}, headers=origem)
    assert t.headers["access-control-allow-origin"] == "*" and t.headers["cache-control"] == "no-store"
    # medido: o middleware tambem poe Allow-Credentials: true; com ACAO "*" o navegador so aceita sem credenciais
    # preflight de origem fora da lista continua recusado pelo middleware (register JSON nao e "simples")
    pre = client.options("/oauth/register", headers={**origem, "Access-Control-Request-Method": "POST"})
    assert pre.status_code == 400


# ---------------------------------------------------------------- DCR


def test_dcr_valido_e_invalidos(client, fake):
    r = client.post("/oauth/register", json={"redirect_uris": ["http://127.0.0.1:5555/cb", REDIRECT], "client_name": "X"})
    assert r.status_code == 201 and r.json()["token_endpoint_auth_method"] == "none"
    assert fake.clients[r.json()["client_id"]]["registration"] == "dcr"
    for uris in (["http://cliente.exemplo.com/cb"], ["https://cliente.exemplo.com/cb#frag"], [], "x"):
        bad = client.post("/oauth/register", json={"redirect_uris": uris})
        assert bad.status_code == 400 and bad.json()["error"] == "invalid_redirect_uri", uris
    segredo = client.post("/oauth/register", json={"redirect_uris": [REDIRECT], "token_endpoint_auth_method": "client_secret_basic"})
    assert segredo.json()["error"] == "invalid_client_metadata"
    assert client.post("/oauth/register", json={"redirect_uris": [REDIRECT], "client_name": "n" * 300}).status_code == 400
    assert client.post("/oauth/register", json={"redirect_uris": [REDIRECT], "grant_types": [{}]}).status_code == 400


def test_dcr_bloqueado_por_ip(client, monkeypatch):
    monkeypatch.setattr(mcp_oauth, "_ip_attempt", lambda ip, scope: True)
    assert client.post("/oauth/register", json={"redirect_uris": [REDIRECT]}).status_code == 429


# ---------------------------------------------------------------- CIMD


CIMD_ID = "https://cliente.exemplo.com/oauth/client.json"


def test_cimd_ssrf_ip_privado_bloqueado(client, fake, monkeypatch):
    monkeypatch.setattr(mcp_oauth, "_resolve", lambda host: ["10.0.0.5"])
    conectou = []
    monkeypatch.setattr(mcp_oauth, "_PinnedHTTPSConnection", lambda *a, **k: conectou.append(a))
    r = _authorize(client, client_id=CIMD_ID)
    assert r.status_code == 400 and "location" not in r.headers and not conectou
    nat64_6to4 = ("64:ff9b::a00:1", "64:ff9b::808:808", "64:ff9b:1::1", "2002:a00:1::1", "2002:808:808::1")
    for ip in ("127.0.0.1", "169.254.169.254", "::ffff:10.0.0.1", "100.64.0.1", "224.0.0.1", "0.0.0.0", "fd00::1", *nat64_6to4):
        assert not mcp_oauth._public_ip(ip), ip
    assert mcp_oauth._public_ip("8.8.8.8") and mcp_oauth._public_ip("2606:4700:4700::1111")
    with pytest.raises(mcp_oauth.CimdError):
        mcp_oauth._fetch_json("http://cliente.exemplo.com/c.json")  # so https


def test_cimd_documento_valido_e_invalido(client, fake, monkeypatch):
    docs = {"doc": {"client_id": "https://outro.com/c.json", "redirect_uris": [REDIRECT]}}
    monkeypatch.setattr(mcp_oauth, "_fetch_json", lambda url: docs["doc"])
    assert _authorize(client, client_id=CIMD_ID).status_code == 400  # client_id diferente da URL
    docs["doc"] = {"client_id": CIMD_ID, "redirect_uris": [REDIRECT]}
    assert _authorize(client, client_id=CIMD_ID).status_code == 400  # cache negativo: nem busca
    mcp_oauth._cimd_negative.clear()
    docs["doc"] = {"client_id": CIMD_ID, "redirect_uris": ["http://evil.com/cb"]}
    assert _authorize(client, client_id=CIMD_ID).status_code == 400
    mcp_oauth._cimd_negative.clear()
    docs["doc"] = {"client_id": CIMD_ID, "redirect_uris": [REDIRECT], "client_name": "Claude"}
    r = _authorize(client, client_id=CIMD_ID)
    assert r.status_code == 302 and fake.clients[CIMD_ID]["registration"] == "cimd"


# ---------------------------------------------------------------- authorize


def test_authorize_cliente_ou_redirect_invalido_nao_redireciona(client):
    assert _authorize(client, client_id="https://h:abc/x").status_code == 400  # URL malformada: sem 500 e sem rede
    assert _authorize(client, client_id="desconhecido").status_code == 400
    r = _authorize(client, redirect_uri="https://cliente.exemplo.com/outro")
    assert r.status_code == 400 and "location" not in r.headers


@pytest.mark.parametrize(
    "over,erro",
    [
        ({"code_challenge": None}, "invalid_request"),
        ({"code_challenge_method": "plain"}, "invalid_request"),
        ({"resource": "https://outro/mcp"}, "invalid_target"),
        ({"resource": None}, "invalid_target"),
        ({"response_type": "token"}, "unsupported_response_type"),
        ({"scope": "admin"}, "invalid_scope"),
    ],
)
def test_authorize_erros_redirecionam_com_state_e_iss(client, fake, over, erro):
    fake.save_client(CIMD_ID, "cimd", "Claude", None, [REDIRECT])  # fresco: sem busca
    r = _authorize(client, client_id=CIMD_ID, **over)
    assert r.status_code == 302
    q = _query(r.headers["location"])
    assert r.headers["location"].startswith(REDIRECT) and q["error"] == erro and q["state"] == "st" and q["iss"] == BASE


@pytest.mark.parametrize(
    "over",
    [{"code_challenge": None}, {"code_challenge": "c" * 129}, {"code_challenge": "ç" * 43}, {"resource": "https://outro/mcp"},
     {"response_type": "token"}, {"scope": "admin"}, {"scope": "mcp:read " * 40}],
)
def test_authorize_dcr_erro_vira_pagina_sem_302(client, fake, over):
    r = _authorize(client, **over)  # RFC 9700 4.11.2: cliente DCR nao e redirecionado em erro
    assert r.status_code == 400 and "location" not in r.headers and not fake.requests


def test_authorize_limitado_por_ip_e_state_longo(client, fake, monkeypatch):
    assert _authorize(client, state="s" * (mcp_oauth.STATE_MAX_LENGTH + 1)).status_code == 400
    monkeypatch.setattr(mcp_oauth, "_ip_attempt", lambda ip, scope: True)
    r = _authorize(client)
    assert r.status_code == 429 and "location" not in r.headers and not fake.requests


def test_authorize_scope_deduplicado(client, fake):
    r = _authorize(client, scope="mcp:write mcp:read mcp:write")
    assert fake.requests[_query(r.headers["location"])["pedido"]]["scope"] == "mcp:write mcp:read"


def test_authorize_valido_vai_para_o_consentimento(client, fake):
    r = _authorize(client)
    assert r.status_code == 302 and r.headers["location"].startswith("https://app.exemplo.com/conectar?pedido=")
    pedido = fake.requests[_query(r.headers["location"])["pedido"]]
    assert pedido["resource"] == RESOURCE and pedido["code_challenge"] == CHALLENGE


# ---------------------------------------------------------------- consentimento


def test_consentimento_exige_sessao(fake):
    c = TestClient(_app(Identity(user_id=7, role="regular", source="mcp_token")), follow_redirects=False)
    pedido = _query(_authorize(c).headers["location"])["pedido"]
    assert c.get(f"/oauth/authorize/requests/{pedido}").status_code == 403
    assert c.post(f"/oauth/authorize/requests/{pedido}/decisao", json={"approve": True, "domains": ["nutricao"]}).status_code == 403


def test_consentimento_info_aprovar_e_negar(client, fake):
    pedido = _query(_authorize(client).headers["location"])["pedido"]
    info = client.get(f"/oauth/authorize/requests/{pedido}").json()
    assert info["client_name"] == "Cliente" and info["redirect_host"] == "cliente.exemplo.com"
    assert info["registration"] == "dcr" and info["write_requested"] is True
    assert info["verified"] is False and info["client_id_host"] is None
    assert [c["id"] for c in info["write_sections_catalog"]] == list(mcp_tokens.MCP_WRITE_SECTIONS)
    r = client.post(f"/oauth/authorize/requests/{pedido}/decisao", json={"approve": True, "domains": ["nutricao"], "write_sections": ["nutricao"]})
    q = _query(r.json()["redirect_url"])
    assert q["code"] and q["state"] == "st" and q["iss"] == BASE
    assert client.get(f"/oauth/authorize/requests/{pedido}").status_code == 404  # encerrado

    outro = _query(_authorize(client, scope="mcp:read").headers["location"])["pedido"]
    sem_escrita = client.post(f"/oauth/authorize/requests/{outro}/decisao", json={"approve": True, "domains": ["nutricao"], "write_sections": ["nutricao"]})
    assert sem_escrita.status_code == 400
    fake.limite = True
    assert client.post(f"/oauth/authorize/requests/{outro}/decisao", json={"approve": True, "domains": ["nutricao"]}).status_code == 409
    negado = _query(client.post(f"/oauth/authorize/requests/{outro}/decisao", json={"approve": False}).json()["redirect_url"])
    assert negado == {"error": "access_denied", "state": "st", "iss": BASE}
    assert client.get("/oauth/authorize/requests/nao-existe").status_code == 404


# ---------------------------------------------------------------- token


def test_detalhe_cimd_verificado_com_hosts_em_punycode(client, fake):
    cimd = "https://café.example/c.json"
    fake.save_client(cimd, "cimd", "Claude", None, ["https://bücher.example/cb"])
    pedido = _query(_authorize(client, client_id=cimd, redirect_uri="https://bücher.example/cb").headers["location"])["pedido"]
    info = client.get(f"/oauth/authorize/requests/{pedido}").json()
    assert info["verified"] is True and info["client_id_host"] == "xn--caf-dma.example"
    assert info["redirect_host"] == "xn--bcher-kva.example"
    assert not mcp_oauth.valid_redirect_uri("https://" + "x" * 64 + ".com/cb")  # host que nao converte
    assert not mcp_oauth._is_cimd_client_id("https://" + "x" * 64 + ".com/c.json")
    assert mcp_oauth.valid_redirect_uri("http://[::1]:8080/cb")


def test_negar_depois_de_aprovar_da_410(client, fake, monkeypatch):
    pedido = _query(_authorize(client).headers["location"])["pedido"]
    monkeypatch.setattr(store, "deny_request", lambda rid: False)  # o store nao toca pedido ja aprovado
    assert client.post(f"/oauth/authorize/requests/{pedido}/decisao", json={"approve": False}).status_code == 410


def test_em_lambda_sem_base_publica_falha_fechado(client, fake, monkeypatch):
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "musclefit-api-core")
    fwd = {"X-Forwarded-Host": "evil.com", "X-Forwarded-Proto": "https"}
    assert client.get("/.well-known/oauth-protected-resource/mcp", headers=fwd).status_code == 503
    assert client.get("/.well-known/oauth-authorization-server", headers=fwd).status_code == 503
    assert _authorize(client).status_code == 503 and not fake.requests
    assert _token(client, grant_type="refresh_token", client_id="dcr-1", refresh_token="mfr_x").status_code == 503
    monkeypatch.setenv("MCP_PUBLIC_BASE_URL", "https://api.musclefit.com.br")
    assert client.get("/.well-known/oauth-authorization-server").json()["issuer"] == "https://api.musclefit.com.br"


def _token(client, **form):
    return client.post("/oauth/token", data=form)


def test_token_pkce_reuso_refresh_e_grant_invalido(client):
    code = _code(client, access="write")
    base = {"grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT, "client_id": "dcr-1", "resource": RESOURCE}
    assert _token(client, **base, code_verifier="errado" * 10).json()["error"] == "invalid_grant"  # PKCE errado consome o codigo
    code = _code(client, access="write")
    ok = _token(client, **{**base, "code": code}, code_verifier=VERIFIER)
    body = ok.json()
    assert ok.status_code == 200 and ok.headers["cache-control"] == "no-store"
    assert body["token_type"] == "Bearer" and body["access_token"].startswith("mfa_") and body["refresh_token"].startswith("mfr_")
    assert body["expires_in"] == 86400 and body["scope"] == "mcp:read mcp:write"
    reuso = _token(client, **{**base, "code": code}, code_verifier=VERIFIER)
    assert reuso.status_code == 400 and reuso.json()["error"] == "invalid_grant"

    novo = _token(client, grant_type="refresh_token", refresh_token=body["refresh_token"], client_id="dcr-1", resource=RESOURCE)
    assert novo.status_code == 200 and novo.json()["access_token"] != body["access_token"]
    assert _token(client, grant_type="refresh_token", refresh_token=body["refresh_token"], client_id="dcr-1").json()["error"] == "invalid_grant"

    assert _token(client, grant_type="password", client_id="dcr-1").json()["error"] == "unsupported_grant_type"
    assert _token(client, grant_type="authorization_code", client_id="dcr-1").json()["error"] == "invalid_request"
    assert _token(client, **{**base, "client_id": "nenhum"}, code_verifier=VERIFIER).json()["error"] == "invalid_client"
    assert _token(client, **{**base, "resource": "https://x/mcp"}, code_verifier=VERIFIER).json()["error"] == "invalid_target"


def test_token_bloqueado_por_ip(client, monkeypatch):
    monkeypatch.setattr(mcp_oauth, "_ip_blocked", lambda ip, scope: True)
    assert _token(client, grant_type="refresh_token").status_code == 429


# ---------------------------------------------------------------- prazo total do CIMD


class _ConexaoLenta:
    def __init__(self, ler):
        self.sock = SimpleNamespace(settimeout=lambda t: None)
        self._ler = ler

    def request(self, *a, **k):
        pass

    def getresponse(self):
        return SimpleNamespace(status=200, read1=self._ler)

    def close(self):
        pass

    def abort(self):
        pass


@pytest.fixture
def prazo_curto(monkeypatch):
    monkeypatch.setattr(mcp_oauth, "CIMD_TOTAL_DEADLINE_SECONDS", 0.3)
    monkeypatch.setattr(mcp_oauth, "_resolve", lambda host: ["8.8.8.8"])


def _estoura_no_prazo():
    inicio = time.monotonic()
    with pytest.raises(mcp_oauth.CimdError):
        mcp_oauth._fetch_json(CIMD_ID)
    assert time.monotonic() - inicio < 1.0


def test_cimd_dns_lento_respeita_o_prazo_total(prazo_curto, monkeypatch):
    monkeypatch.setattr(mcp_oauth, "_resolve", lambda host: time.sleep(1.5) or ["8.8.8.8"])
    _estoura_no_prazo()


def test_cimd_leitura_lenta_respeita_o_prazo_total(prazo_curto, monkeypatch):
    monkeypatch.setattr(mcp_oauth, "_PinnedHTTPSConnection", lambda *a: _ConexaoLenta(lambda n: time.sleep(0.05) or b" "))
    _estoura_no_prazo()


def test_cimd_prazo_derruba_o_socket_preso(prazo_curto, monkeypatch):
    acordou = threading.Event()

    class Presa(_ConexaoLenta):
        def getresponse(self):  # servidor que pinga os cabecalhos: recv nunca estoura sozinho
            acordou.wait(5)
            raise OSError("socket derrubado")

        def abort(self):
            acordou.set()

    monkeypatch.setattr(mcp_oauth, "_PinnedHTTPSConnection", lambda *a: Presa(None))
    _estoura_no_prazo()
    assert acordou.wait(1)


def test_cimd_le_em_blocos_ate_o_teto(prazo_curto, monkeypatch):
    monkeypatch.setattr(mcp_oauth, "_PinnedHTTPSConnection", lambda *a: _ConexaoLenta(lambda n: b"x" * n))
    with pytest.raises(mcp_oauth.CimdError, match="grande"):
        mcp_oauth._fetch_json(CIMD_ID)
    partes = [b'{"client_id": ', b'"x"}', b""]
    monkeypatch.setattr(mcp_oauth, "_PinnedHTTPSConnection", lambda *a: _ConexaoLenta(lambda n: partes.pop(0)))
    assert mcp_oauth._fetch_json(CIMD_ID) == {"client_id": "x"}


# ---------------------------------------------------------------- limite por IP


def test_limite_por_ip_registra_antes_de_contar(monkeypatch):
    """Duas requisicoes concorrentes: as duas gravam antes de contar, entao nenhuma passa do teto."""
    gravadas: list[str] = []
    ordem: list[str] = []

    class Cur:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, sql, params):
            ordem.append(sql.split()[0])
            if sql.startswith("INSERT"):
                gravadas.append(params[1])

        def fetchone(self):
            return {"n": len(gravadas)}

    @contextmanager
    def tx():
        yield SimpleNamespace(cursor=Cur)

    monkeypatch.setattr(mcp_oauth, "transaction", tx)
    monkeypatch.setattr(mcp_oauth.random, "randrange", lambda n: 0)  # determinístico: sempre limpa
    teto = mcp_oauth.THROTTLE_MAX_PER_IP
    assert [mcp_oauth._ip_attempt("1.2.3.4", mcp_oauth.THROTTLE_SCOPE_TOKEN) for _ in range(teto)] == [False] * teto
    assert ordem[:3] == ["INSERT", "DELETE", "SELECT"]  # limpeza oportunista entre o INSERT e o COUNT
    assert mcp_oauth._ip_attempt("1.2.3.4", mcp_oauth.THROTTLE_SCOPE_TOKEN) is True
    # corrida: com teto-1 gravadas, outra requisicao concorrente grava entre o INSERT e o COUNT
    # desta; a contagem ja ve as duas e esta e recusada (no check-then-insert antigo, ambas passavam).
    gravadas[:] = ["h"] * (teto - 1)
    real = Cur.execute

    def com_concorrente(self, sql, params):
        real(self, sql, params)
        if sql.startswith("INSERT"):
            gravadas.append("concorrente")

    monkeypatch.setattr(Cur, "execute", com_concorrente)
    assert mcp_oauth._ip_attempt("1.2.3.4", mcp_oauth.THROTTLE_SCOPE_TOKEN) is True


def test_baldes_por_rota_authorize_nao_bloqueia_o_token(client, monkeypatch):
    escopos = (mcp_oauth.THROTTLE_SCOPE_REGISTER, mcp_oauth.THROTTLE_SCOPE_AUTHORIZE, mcp_oauth.THROTTLE_SCOPE_TOKEN)
    assert len(set(escopos)) == 3 and all(len(s) <= 16 for s in escopos)  # VARCHAR(16)
    linhas: list[tuple] = []

    class Cur:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, sql, params):
            self._n = sum(1 for linha in linhas if linha[:2] == params[:2])
            if sql.startswith("INSERT"):
                linhas.append(params)

        def fetchone(self):
            return {"n": self._n}

    @contextmanager
    def tx():
        yield SimpleNamespace(cursor=Cur)

    monkeypatch.setattr(mcp_oauth, "transaction", tx)
    monkeypatch.setattr(mcp_oauth, "_ip_attempt", _IP_ATTEMPT_REAL)  # a fixture `fake` neutraliza
    monkeypatch.setattr(mcp_oauth, "_ip_blocked", _IP_BLOCKED_REAL)
    for _ in range(mcp_oauth.THROTTLE_MAX_PER_IP + 1):
        _authorize(client)
    assert _authorize(client).status_code == 429  # o authorize se esgotou
    r = _token(client, grant_type="refresh_token", client_id="dcr-1", refresh_token="mfr_x")
    assert r.status_code == 400 and r.json()["error"] == "invalid_grant"  # o token segue no seu balde
    assert {linha[0] for linha in linhas} == {mcp_oauth.THROTTLE_SCOPE_AUTHORIZE, mcp_oauth.THROTTLE_SCOPE_TOKEN}


def test_cimd_prazo_ou_rede_sem_cache_negativo_e_com_fallback(client, fake, monkeypatch):
    def cai(url):
        raise mcp_oauth.CimdTransientError("prazo total esgotado")

    monkeypatch.setattr(mcp_oauth, "_fetch_json", cai)
    assert _authorize(client, client_id=CIMD_ID).status_code == 400  # sem linha antiga: recusa
    assert CIMD_ID not in mcp_oauth._cimd_negative  # prazo/rede nao entram no cache negativo
    fake.save_client(CIMD_ID, "cimd", "Claude", None, [REDIRECT])
    fake.clients[CIMD_ID]["metadata_fetched_at"] = datetime.utcnow() - timedelta(hours=mcp_oauth.CIMD_MAX_AGE_HOURS + 1)
    assert _authorize(client, client_id=CIMD_ID).status_code == 302  # linha vencida serve de fallback
    assert CIMD_ID not in mcp_oauth._cimd_negative


def test_cimd_fallback_velho_demais_e_recusado(client, fake, monkeypatch):
    def cai(url):
        raise mcp_oauth.CimdTransientError("rede")

    monkeypatch.setattr(mcp_oauth, "_fetch_json", cai)
    fake.save_client(CIMD_ID, "cimd", "Claude", None, [REDIRECT])
    fake.clients[CIMD_ID]["metadata_fetched_at"] = datetime.utcnow() - timedelta(days=mcp_oauth.CIMD_STALE_FALLBACK_MAX_DAYS, hours=1)
    assert _authorize(client, client_id=CIMD_ID).status_code == 400
    fake.clients[CIMD_ID]["metadata_fetched_at"] = datetime.utcnow() - timedelta(days=mcp_oauth.CIMD_STALE_FALLBACK_MAX_DAYS - 1)
    assert _authorize(client, client_id=CIMD_ID).status_code == 302


def test_cimd_dns_temporario_e_transitorio_com_fallback(client, fake, monkeypatch):
    def cai(host, path, deadline, opened):
        raise socket.gaierror(socket.EAI_AGAIN, "temporario")

    monkeypatch.setattr(mcp_oauth, "_fetch_blocking", cai)
    with pytest.raises(mcp_oauth.CimdTransientError):
        mcp_oauth._fetch_json(CIMD_ID)
    fake.save_client(CIMD_ID, "cimd", "Claude", None, [REDIRECT])
    fake.clients[CIMD_ID]["metadata_fetched_at"] = datetime.utcnow() - timedelta(hours=mcp_oauth.CIMD_MAX_AGE_HOURS + 1)
    assert _authorize(client, client_id=CIMD_ID).status_code == 302  # fallback no cache velho
    assert CIMD_ID not in mcp_oauth._cimd_negative


@pytest.mark.parametrize("erro", [ssl.SSLCertVerificationError("bad cert"), socket.gaierror(socket.EAI_NONAME, "nxdomain")])
def test_cimd_certificado_invalido_e_nxdomain_sao_definitivos(client, fake, monkeypatch, erro):
    def cai(host, path, deadline, opened):
        raise erro

    monkeypatch.setattr(mcp_oauth, "_fetch_blocking", cai)
    with pytest.raises(mcp_oauth.CimdError):
        mcp_oauth._fetch_json(CIMD_ID)
    fake.save_client(CIMD_ID, "cimd", "Claude", None, [REDIRECT])
    fake.clients[CIMD_ID]["metadata_fetched_at"] = datetime.utcnow() - timedelta(hours=mcp_oauth.CIMD_MAX_AGE_HOURS + 1)
    assert _authorize(client, client_id=CIMD_ID).status_code == 400  # sem fallback
    assert CIMD_ID in mcp_oauth._cimd_negative  # entra no cache negativo


def test_limpeza_de_tentativas_e_chamada_e_falha_dela_nao_bloqueia(monkeypatch):
    sqls: list[str] = []
    delete_params: list = []
    falha = {"limpeza": False}
    monkeypatch.setattr(mcp_oauth.random, "randrange", lambda n: 0)  # determinístico: sempre limpa

    class Cur:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, sql, params):
            sqls.append(sql)
            if sql.startswith("DELETE"):
                delete_params.append(params)
            if sql.startswith("DELETE") and falha["limpeza"]:
                raise RuntimeError("segredo")

        def fetchone(self):
            return {"n": 1}

    @contextmanager
    def tx():
        yield SimpleNamespace(cursor=Cur)

    monkeypatch.setattr(mcp_oauth, "transaction", tx)
    assert mcp_oauth._ip_attempt("1.2.3.4", mcp_oauth.THROTTLE_SCOPE_TOKEN) is False
    apagou = next(s for s in sqls if s.startswith("DELETE"))
    assert f"LIMIT {mcp_oauth.THROTTLE_CLEANUP_LIMIT}" in apagou and "scope IN (%s, %s, %s)" in apagou
    assert set(delete_params[0][:3]) == {
        mcp_oauth.THROTTLE_SCOPE_REGISTER, mcp_oauth.THROTTLE_SCOPE_AUTHORIZE, mcp_oauth.THROTTLE_SCOPE_TOKEN}
    monkeypatch.setattr(mcp_oauth.random, "randrange", lambda n: 1)  # fora da amostra: nao limpa
    sqls.clear()
    mcp_oauth._ip_attempt("1.2.3.4", mcp_oauth.THROTTLE_SCOPE_TOKEN)
    assert not any(s.startswith("DELETE") for s in sqls)
    monkeypatch.setattr(mcp_oauth.random, "randrange", lambda n: 0)
    falha["limpeza"] = True
    sqls.clear()
    assert mcp_oauth._ip_attempt("1.2.3.4", mcp_oauth.THROTTLE_SCOPE_TOKEN) is False  # a tentativa segue
    assert any(s.startswith("SELECT") for s in sqls)


def test_redirect_uri_loopback_e_fragmento():
    assert mcp_oauth.valid_redirect_uri("http://localhost:33418/cb")
    assert mcp_oauth.valid_redirect_uri("http://[::1]:8080/cb")
    assert not mcp_oauth.valid_redirect_uri("http://192.168.0.2/cb")
    assert not mcp_oauth.valid_redirect_uri("https://a.com/cb#x")
    assert not mcp_oauth.valid_redirect_uri("https://user:pw@a.com/cb")
    assert not mcp_oauth.valid_redirect_uri("javascript:alert(1)")


def test_consentimento_secao_fora_do_dominio_e_422_e_secao_valida_vira_escrita(client, fake):
    pedido = _query(_authorize(client).headers["location"])["pedido"]
    url = f"/oauth/authorize/requests/{pedido}/decisao"
    ruim = client.post(url, json={"approve": True, "domains": ["nutricao"], "write_sections": ["treino_ao_vivo"]})
    assert ruim.status_code == 422 and fake.requests[pedido]["fechado"] is False
    ok = client.post(url, json={"approve": True, "domains": ["nutricao"], "write_sections": ["alimentos_receitas"]})
    assert ok.status_code == 200
    code = _query(ok.json()["redirect_url"])["code"]
    assert fake.codes[code]["sections"] == ("alimentos_receitas",) and fake.codes[code]["access"] == "write"


def test_consentimento_secao_sem_scope_write_e_400(client, fake):
    pedido = _query(_authorize(client, scope="mcp:read").headers["location"])["pedido"]
    r = client.post(f"/oauth/authorize/requests/{pedido}/decisao",
                    json={"approve": True, "domains": ["nutricao"], "write_sections": ["nutricao"]})
    assert r.status_code == 400
