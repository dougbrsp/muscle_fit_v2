"""Camada de banco do OAuth do MCP (#417, lote 4): pedidos, codigo, PKCE, rotacao e resolucao.

Banco falso em memoria que avalia as instrucoes que `app.mcp_oauth_store` emite.
Rodar: cd api && python -m pytest tests/unit/test_mcp_oauth_store.py -q --tb=line
"""

from __future__ import annotations

import base64
import hashlib
import importlib
from contextlib import contextmanager
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from app import mcp_oauth_store as store
from app import mcp_tokens
from app.security import AuthBackendUnavailable

CLIENT = "https://cliente.example/mcp.json"
REDIRECT = "https://cliente.example/callback"
VERIFIER = "v" * 50


def _challenge(verifier: str) -> str:
    return (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .rstrip(b"=")
        .decode()
    )


class DupError(Exception):
    pass


class FakeDb:
    def __init__(self):
        self.clients: list[dict] = []
        self.requests: dict[str, dict] = {}
        self.tokens: list[dict] = []  # mcp_tokens
        self.otokens: list[dict] = []  # mcp_oauth_tokens
        self.users = {1: {"role": "regular", "is_active": 1, "must_change_password": 0}}
        self.fail = False

    @contextmanager
    def transaction(self):
        if self.fail:
            raise RuntimeError("banco fora")
        yield SimpleNamespace(cursor=lambda: _Cur(self))

    def token(self, tid):
        return next((t for t in self.tokens if t["id"] == tid), None)


class _Cur:
    def __init__(self, db):
        self.db, self.rowcount, self.lastrowid, self._rows = db, 1, None, []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def execute(self, sql, params=None):  # noqa: C901 - roteiro do fake
        db, q = self.db, " ".join(sql.split())
        now = datetime.now()
        self._rows, self.rowcount = [], 1
        if q.startswith("INSERT INTO mcp_oauth_clients"):
            if any(c["client_id"] == params[0] for c in db.clients):
                raise DupError("duplicate")
            keys = (
                "client_id",
                "registration",
                "client_name",
                "client_uri",
                "redirect_uris",
                "metadata_fetched_at",
            )
            db.clients.append({**dict(zip(keys, params)), "created_at": now})
        elif q.startswith("UPDATE mcp_oauth_clients"):
            for c in db.clients:
                if c["client_id"] == params[4] and c["registration"] == params[5]:
                    c.update(
                        client_name=params[0],
                        client_uri=params[1],
                        redirect_uris=params[2],
                        metadata_fetched_at=params[3],
                    )
        elif q.startswith("SELECT client_id, registration"):
            self._rows = [dict(c) for c in db.clients if c["client_id"] == params[0]]
        elif q.startswith("INSERT INTO mcp_oauth_requests"):
            keys = (
                "id",
                "client_id",
                "redirect_uri",
                "code_challenge",
                "state",
                "resource",
                "scope",
                "expires_at",
            )
            db.requests[params[0]] = {
                **dict(zip(keys, params)),
                "user_id": None,
                "granted_domains": None,
                "granted_access": None,
                "granted_write_sections": "",
                "code_hash": None,
                "code_expires_at": None,
                "connection_id": None,
                "used_at": None,
            }
        elif q.startswith("DELETE FROM mcp_oauth_requests"):
            assert "code_hash IS NULL" in q and "LIMIT" in q
            velhos = [
                k
                for k, r in db.requests.items()
                if r["expires_at"] < params[0] and r["code_hash"] is None
            ][: store.MCP_OAUTH_REQUEST_CLEANUP_LIMIT]
            for k in velhos:
                del db.requests[k]
        elif q.startswith("SELECT id, client_id, redirect_uri"):
            r = db.requests.get(params[0])
            self._rows = [dict(r)] if r else []
        elif q.startswith("UPDATE mcp_oauth_requests SET user_id"):
            r = db.requests.get(params[6])
            ok = (
                r
                and r["user_id"] is None
                and r["used_at"] is None
                and r["expires_at"] > params[7]
            )
            if ok:
                r.update(
                    user_id=params[0],
                    granted_domains=params[1],
                    granted_access=params[2],
                    granted_write_sections=params[3],
                    code_hash=params[4],
                    code_expires_at=params[5],
                )
            self.rowcount = int(bool(ok))
        elif q.startswith("SELECT COUNT(*)"):
            # com "oauth_client_id": conexao ativa do mesmo app do pedido (params = user, pedido)
            same = db.requests[params[1]]["client_id"] if "oauth_client_id" in q else None
            self._rows = [
                {
                    "total": sum(
                        1
                        for t in db.tokens
                        if t["user_id"] == params[0]
                        and t["revoked_at"] is None
                        and (t["expires_at"] is None or t["expires_at"] > now)
                        and (same is None or (t["kind"] == "oauth" and t["oauth_client_id"] == same))
                    )
                }
            ]
        elif q.startswith("INSERT INTO mcp_tokens"):
            keys = (
                "user_id",
                "name",
                "token_hash",
                "token_prefix",
                "access",
                "domains",
                "write_sections",
                "kind",
                "oauth_client_id",
                "client_name",
                "expires_at",
            )
            db.tokens.append(
                {
                    "expires_at": None,
                    **dict(zip(keys, params)),
                    "id": len(db.tokens) + 1,
                    "revoked_at": None,
                    "last_used_at": None,
                }
            )
            self.lastrowid = len(db.tokens)
        elif q.startswith("UPDATE mcp_oauth_requests SET connection_id"):
            db.requests[params[1]]["connection_id"] = params[0]
        elif q.startswith("UPDATE mcp_oauth_requests SET used_at"):
            r = db.requests.get(params[1])
            ok = r and r["used_at"] is None
            if "user_id IS NULL" in q:  # negar: so pedido ainda nao aprovado
                ok = ok and r["user_id"] is None
            if ok:
                r["used_at"] = params[0]
            self.rowcount = int(bool(ok))
        elif q.startswith("SELECT r.id, r.client_id"):
            r = next(
                (r for r in db.requests.values() if r["code_hash"] == params[0]), None
            )
            if r:
                assert "LEFT JOIN mcp_oauth_clients" in q
                c = next((c for c in db.clients if c["client_id"] == r["client_id"]), {})
                self._rows = [{**r, "client_name": c.get("client_name")}]
        elif q.startswith("INSERT INTO mcp_oauth_tokens"):
            db.otokens.append(
                {
                    "id": len(db.otokens) + 1,
                    "token_hash": params[0],
                    "kind": params[1],
                    "connection_id": params[2],
                    "expires_at": params[3],
                    "revoked_at": None,
                    "replaced_by": None,
                }
            )
            self.lastrowid = len(db.otokens)
        elif q.startswith("SELECT o.id, o.kind"):
            o = next((o for o in db.otokens if o["token_hash"] == params[0]), None)
            if o:
                t, u = db.token(o["connection_id"]), None
                u = db.users[t["user_id"]]
                self._rows = [
                    {
                        **o,
                        "user_id": t["user_id"],
                        "access": t["access"],
                        "domains": t["domains"],
                        "write_sections": t.get("write_sections", ""),
                        "connection_kind": t["kind"],
                        "oauth_client_id": t["oauth_client_id"],
                        "connection_revoked_at": t["revoked_at"],
                        "connection_expires_at": t["expires_at"],
                        **u,
                    }
                ]
        elif q.startswith("UPDATE mcp_oauth_tokens SET revoked_at = %s WHERE connection_id"):
            hit = [
                o
                for o in db.otokens
                if o["connection_id"] == params[1] and o["kind"] == params[2] and o["revoked_at"] is None
            ]
            for o in hit:
                o["revoked_at"] = params[0]
            self.rowcount = len(hit)
        elif q.startswith("DELETE FROM mcp_oauth_tokens"):
            assert "connection_id = %s" in q and "LIMIT" in q
            velhos = [o for o in db.otokens if o["connection_id"] == params[0] and o["expires_at"] < params[1]]
            for o in velhos[: store.MCP_OAUTH_TOKEN_CLEANUP_LIMIT]:
                db.otokens.remove(o)
        elif q.startswith("UPDATE mcp_oauth_tokens SET replaced_by"):
            next(o for o in db.otokens if o["id"] == params[1])["replaced_by"] = params[0]
        elif q.startswith("UPDATE mcp_tokens SET expires_at"):
            db.token(params[1])["expires_at"] = params[0]
        elif q.startswith("UPDATE mcp_tokens SET revoked_at"):
            if "oauth_client_id" in q:  # reconexao do mesmo app
                assert "kind = 'oauth'" in q
                hit = [
                    t
                    for t in db.tokens
                    if t["user_id"] == params[0]
                    and t["kind"] == "oauth"
                    and t["oauth_client_id"] == params[1]
                ]
            elif "WHERE user_id" in q:
                hit = [t for t in db.tokens if t["user_id"] == params[0]]
            else:
                hit = [db.token(params[0])]
            for t in hit:
                if t["revoked_at"] is None:
                    t["revoked_at"] = now
        elif q.startswith("UPDATE mcp_tokens SET last_used_at"):
            db.token(params[0])["last_used_at"] = now
        else:
            raise AssertionError(q)


@pytest.fixture
def db(monkeypatch):
    fake = FakeDb()
    monkeypatch.setattr(store, "transaction", fake.transaction)
    monkeypatch.setattr(
        store, "is_duplicate_key_error", lambda exc: isinstance(exc, DupError)
    )
    return fake


def _pedido(db, verifier=VERIFIER, client=CLIENT):
    store.save_client(
        client, "cimd", "Cliente X", "https://cliente.example", [REDIRECT]
    )
    return store.create_request(
        client, REDIRECT, _challenge(verifier), "st", "https://api/mcp", None
    )


def _aprovado(db):
    rid = _pedido(db)
    code = store.approve_request(rid, 1, ["nutricao", "treino"], ["treino_ao_vivo", "nutricao"])
    return rid, code


def _tokens(db):
    _, code = _aprovado(db)
    return store.exchange_code(code, CLIENT, REDIRECT, VERIFIER)


def test_cliente_salvo_e_atualizado_na_duplicata(db):
    store.save_client(CLIENT, "cimd", "A", None, [REDIRECT])
    store.save_client(CLIENT, "cimd", "B", None, [REDIRECT, "http://127.0.0.1/cb"])
    store.save_client(
        CLIENT, "dcr", "Invasor", None, ["https://mal/cb"]
    )  # outro registro nao sobrescreve
    c = store.get_client(CLIENT)
    assert c["client_name"] == "B" and c["redirect_uris"] == [
        REDIRECT,
        "http://127.0.0.1/cb",
    ]
    assert store.get_client("x") is None
    with pytest.raises(ValueError):
        store.save_client("y", "outro", None, None, [])


def test_criar_e_consumir_pedido(db):
    rid = _pedido(db)
    assert len(rid) == 43
    assert store.get_request(rid)["redirect_uri"] == REDIRECT
    code = store.approve_request(rid, 1, ["treino"], [])
    assert code and store.get_request(rid) is None  # nao esta mais pendente
    assert (
        store.approve_request(rid, 1, ["treino"], []) is None
    )  # segunda aprovacao nao cria outra conexao
    assert db.tokens == []  # aprovar nao cria conexao: ela nasce na troca
    assert db.requests[rid]["granted_domains"] == "treino" and db.requests[rid]["granted_access"] == "read"
    assert db.requests[rid]["code_hash"] == hashlib.sha256(code.encode()).hexdigest()
    assert code not in str(db.requests[rid])


def test_pedido_expirado_ou_negado(db):
    rid = _pedido(db)
    db.requests[rid]["expires_at"] = store._now() - timedelta(seconds=1)
    assert store.get_request(rid) is None
    assert store.approve_request(rid, 1, ["treino"], []) is None
    tardio = _pedido(db)
    assert store.approve_request(tardio, 1, ["treino"], [])
    assert store.deny_request(tardio) is False  # negar depois de aprovar nao mexe no pedido
    assert db.requests[tardio]["used_at"] is None
    rid2 = _pedido(db)
    assert store.deny_request(rid2) is True and store.deny_request(rid2) is False
    assert (
        store.get_request(rid2) is None
        and store.approve_request(rid2, 1, ["treino"], []) is None
    )


def test_troca_cria_conexao_oauth_inutilizavel_como_token(db):
    rid, code = _aprovado(db)
    assert db.tokens == []
    t = store.exchange_code(code, CLIENT, REDIRECT, VERIFIER)
    assert t.access == "write" and db.requests[rid]["connection_id"] == 1
    conn = db.tokens[0]
    assert (
        conn["kind"] == "oauth"
        and conn["oauth_client_id"] == CLIENT
        and conn["client_name"] == "Cliente X"
    )
    assert conn["domains"] == "treino,nutricao" and conn["access"] == "write"
    assert conn["write_sections"] == "treino_ao_vivo,nutricao"  # ordem canonica, sem alimentos_receitas
    assert db.requests[rid]["granted_write_sections"] == "treino_ao_vivo,nutricao"
    assert (
        len(conn["token_hash"]) == 64
        and conn["token_hash"] != hashlib.sha256(code.encode()).hexdigest()
    )
    with pytest.raises(ValueError):
        store.approve_request(_pedido(db), 1, ["admin"], [])
    with pytest.raises(ValueError):
        store.approve_request(_pedido(db), 1, ["treino"], ["nutricao"])  # secao fora do dominio


def test_teto_no_aprovar_e_de_novo_na_troca(db):
    teto = mcp_tokens.MCP_TOKEN_MAX_ACTIVE_PER_USER
    clientes = [f"{CLIENT}?app={i}" for i in range(teto + 1)]  # apps distintos: nao se substituem
    codes = [store.approve_request(_pedido(db, client=c), 1, ["treino"], []) for c in clientes]
    assert all(codes) and db.tokens == []  # pendentes nao ocupam o teto
    trocas = [store.exchange_code(code, c, REDIRECT, VERIFIER) for code, c in zip(codes, clientes)]
    assert all(trocas[:teto]) and trocas[teto] is None  # a troca confere o teto de novo
    assert len(db.tokens) == teto
    rid = _pedido(db)
    with pytest.raises(store.McpOAuthLimitError):  # o aprovar devolve o 409 cedo
        store.approve_request(rid, 1, ["treino"], [])
    assert db.requests[rid]["user_id"] is None
    db.tokens[0]["revoked_at"] = datetime.now()
    assert store.approve_request(rid, 1, ["treino"], [])


def test_no_teto_reconecta_o_mesmo_app_mas_nao_conecta_app_novo(db):
    teto = mcp_tokens.MCP_TOKEN_MAX_ACTIVE_PER_USER
    clientes = [f"{CLIENT}?app={i}" for i in range(teto)]
    for c in clientes:
        assert store.exchange_code(store.approve_request(_pedido(db, client=c), 1, ["treino"], []), c, REDIRECT, VERIFIER)
    with pytest.raises(store.McpOAuthLimitError):
        store.approve_request(_pedido(db, client=CLIENT), 1, ["treino"], [])
    code = store.approve_request(_pedido(db, client=clientes[0]), 1, ["treino"], [])
    assert code and store.exchange_code(code, clientes[0], REDIRECT, VERIFIER)


def test_conexao_vencida_recusa_access_e_refresh_com_token_valido(db):
    t = _tokens(db)
    assert store.resolve_oauth_access_token(t.access_token)
    db.tokens[0]["expires_at"] = store._now() - timedelta(seconds=1)  # tokens em si ainda validos
    _recusa_access_e_refresh(t)


def test_reconectar_o_mesmo_app_revoga_a_conexao_anterior(db):
    t1 = _tokens(db)
    outro = "https://outro.example/mcp.json"
    store.exchange_code(store.approve_request(_pedido(db, client=outro), 1, ["treino"], []), outro, REDIRECT, VERIFIER)
    t2 = _tokens(db)  # mesmo usuario e mesmo app: substitui so a primeira
    assert t2 and [t["revoked_at"] is not None for t in db.tokens] == [True, False, False]
    assert store.resolve_oauth_access_token(t1.access_token) is None
    assert store.resolve_oauth_access_token(t2.access_token).token_id == 3


def test_conexao_expira_com_o_refresh_e_desliza_no_refresh(db):
    t1 = _tokens(db)
    conn = db.tokens[0]
    assert conn["expires_at"] == db.otokens[1]["expires_at"]  # expiracao do refresh
    conn["expires_at"] -= timedelta(days=1)
    t2 = store.refresh(t1.refresh_token, CLIENT)
    assert t2 and conn["expires_at"] == db.otokens[3]["expires_at"]  # renovada no refresh
    conn["expires_at"] = store._now() - timedelta(days=1)  # sem refresh vivo: fora do teto
    with db.transaction() as c, c.cursor() as cur:
        assert mcp_tokens.count_active_mcp_tokens(cur, 1) == 0


def test_codigo_troca_uma_vez(db):
    tokens = _tokens(db)
    assert tokens.access_token.startswith("mfa_") and tokens.refresh_token.startswith(
        "mfr_"
    )
    assert tokens.expires_in == store.MCP_OAUTH_ACCESS_TTL_SECONDS and tokens.access == "write"
    assert {o["kind"] for o in db.otokens} == {"access", "refresh"}
    assert tokens.access_token not in str(db.otokens)


def test_codigo_repetido_revoga_a_conexao(db):
    _, code = _aprovado(db)
    t = store.exchange_code(code, CLIENT, REDIRECT, VERIFIER)
    assert t and store.exchange_code(code, CLIENT, REDIRECT, VERIFIER) is None
    assert db.tokens[0]["revoked_at"] is not None
    assert store.resolve_oauth_access_token(t.access_token) is None
    assert store.refresh(t.refresh_token, CLIENT) is None


@pytest.mark.parametrize(
    "client, redirect, verifier",
    [
        (CLIENT, REDIRECT, "errado" * 10),
        (CLIENT, REDIRECT, "é" * 50),  # fora do alfabeto da RFC 7636: recusa, sem 500
        (CLIENT, REDIRECT, "v" * 42),  # curto demais
        (CLIENT, REDIRECT, "v" * 129),  # longo demais
        ("outro", REDIRECT, VERIFIER),
        (CLIENT, "https://mal/cb", VERIFIER),
    ],
)
def test_codigo_recusado_e_queimado(db, client, redirect, verifier):
    _, code = _aprovado(db)
    assert store.exchange_code(code, client, redirect, verifier) is None
    assert (
        store.exchange_code(code, CLIENT, REDIRECT, VERIFIER) is None
    )  # tentativa errada queima o codigo
    assert store.exchange_code("desconhecido", CLIENT, REDIRECT, VERIFIER) is None


def test_pkce_desafio_fora_do_formato_nao_quebra(db):
    rid, code = _aprovado(db)
    db.requests[rid]["code_challenge"] = "ç" * 43
    assert store.exchange_code(code, CLIENT, REDIRECT, VERIFIER) is None
    assert not store.valid_pkce_value(None) and store.valid_pkce_value("a-._~" * 9)


def test_criar_pedido_limpa_expirados_nunca_aprovados(db):
    velho, aprovado = _pedido(db), _pedido(db)
    store.approve_request(aprovado, 1, ["treino"], [])
    for rid in (velho, aprovado):
        db.requests[rid]["expires_at"] = store._now() - timedelta(seconds=1)
    novo = _pedido(db)
    assert velho not in db.requests  # lixo de pedido nunca aprovado sai
    assert aprovado in db.requests and novo in db.requests  # o com codigo fica (reuso revoga)


def test_limpeza_falhando_nao_derruba_o_pedido(db, monkeypatch):
    real = _Cur.execute

    def quebra_delete(self, sql, params=None):
        if sql.startswith("DELETE"):
            raise RuntimeError("banco lento")
        return real(self, sql, params)

    monkeypatch.setattr(_Cur, "execute", quebra_delete)
    avisos = []
    monkeypatch.setattr(store.logger, "warning", lambda *a: avisos.append(a))
    assert _pedido(db) in db.requests
    assert avisos == [("limpeza de pedidos OAuth falhou: %s", "RuntimeError")]  # so o tipo


def test_codigo_expirado(db):
    rid, code = _aprovado(db)
    db.requests[rid]["code_expires_at"] = store._now() - timedelta(seconds=1)
    assert store.exchange_code(code, CLIENT, REDIRECT, VERIFIER) is None
    assert db.otokens == []


def test_refresh_rotaciona(db):
    t1 = _tokens(db)
    t2 = store.refresh(t1.refresh_token, CLIENT)
    assert t2 and t2.refresh_token != t1.refresh_token and t2.access == "write"
    old = db.otokens[1]
    assert old["revoked_at"] is None and old["replaced_by"] == 4  # ADR 0067: rotacao nao revoga
    assert t2.expires_in == 86400
    assert store.resolve_oauth_access_token(t2.access_token).token_id == 1
    assert store.refresh(t2.refresh_token, "outro") is None
    assert store.refresh(t1.access_token, CLIENT) is None  # access nao serve de refresh


def test_reuso_de_refresh_ja_trocado_gera_par_novo_sem_revogar(db):
    t1 = _tokens(db)
    t2 = store.refresh(t1.refresh_token, CLIENT)
    t3 = store.refresh(t1.refresh_token, CLIENT)  # ADR 0067: reuso de qualquer idade renova
    assert t3 and t3.refresh_token != t2.refresh_token
    assert db.tokens[0]["revoked_at"] is None
    assert all(o["revoked_at"] is None for o in db.otokens)
    assert store.resolve_oauth_access_token(t2.access_token) is not None
    assert store.refresh(t2.refresh_token, CLIENT) is not None


def test_refresh_apaga_so_linhas_vencidas_da_propria_conexao(db):
    t1 = _tokens(db)
    t2 = store.refresh(t1.refresh_token, CLIENT)  # 4 linhas da conexao
    margem = store.MCP_OAUTH_TOKEN_CLEANUP_MARGIN
    outra = {"id": 99, "connection_id": 2, "kind": "access", "token_hash": "x", "revoked_at": None,
             "replaced_by": None, "expires_at": store._now() - margem - timedelta(days=9)}
    db.otokens.append(outra)
    db.otokens[0]["expires_at"] = store._now() - margem - timedelta(seconds=1)  # vencida alem da margem
    db.otokens[1]["expires_at"] = store._now() - margem + timedelta(seconds=60)  # vencida, dentro da margem
    assert store.refresh(t2.refresh_token, CLIENT)
    restantes = [o["token_hash"] for o in db.otokens]
    assert len(db.otokens) == 6 and outra in db.otokens  # 4 -1 apagada +2 do par novo, +1 de outra conexao
    assert len([o for o in db.otokens if o["connection_id"] == db.tokens[0]["id"]]) == 5
    assert restantes.count("x") == 1


def test_refresh_expirado(db):
    t1 = _tokens(db)
    db.otokens[1]["expires_at"] = store._now() - timedelta(seconds=1)
    assert store.refresh(t1.refresh_token, CLIENT) is None


def test_resolve_access_valido_expirado_e_revogado(db):
    t = _tokens(db)
    rec = store.resolve_oauth_access_token(t.access_token)
    assert rec == mcp_tokens.McpTokenRecord(
        1, 1, "regular", "write", ("treino", "nutricao"), ("treino_ao_vivo", "nutricao")
    )
    assert db.tokens[0]["last_used_at"] is not None
    assert store.resolve_oauth_access_token(t.refresh_token) is None
    assert store.resolve_oauth_access_token("mfp_x") is None
    db.users[1]["must_change_password"] = 1
    assert store.resolve_oauth_access_token(t.access_token) is None
    db.users[1].update(must_change_password=0, is_active=0)
    assert store.resolve_oauth_access_token(t.access_token) is None
    db.users[1]["is_active"] = 1
    db.otokens[0]["expires_at"] = store._now() - timedelta(seconds=store.MCP_OAUTH_ACCESS_EXPIRY_GRACE_SECONDS + 1)
    assert store.resolve_oauth_access_token(t.access_token) is None
    db.otokens[0]["expires_at"] = store._now() + timedelta(seconds=60)
    db.tokens[0]["revoked_at"] = datetime.now()  # conexao revogada no Perfil
    assert store.resolve_oauth_access_token(t.access_token) is None


@pytest.mark.parametrize("vencido_ha, aceito", [(30, True), (130, False)])
def test_access_vencido_aceito_so_dentro_da_tolerancia(db, vencido_ha, aceito):
    t = _tokens(db)
    db.otokens[0]["expires_at"] = store._now() - timedelta(seconds=vencido_ha)
    assert (store.resolve_oauth_access_token(t.access_token) is not None) is aceito


def test_tolerancia_do_access_nao_vale_para_revogado_nem_conexao_revogada(db):
    t = _tokens(db)
    db.otokens[0]["expires_at"] = store._now() - timedelta(seconds=10)
    db.otokens[0]["revoked_at"] = store._now()
    assert store.resolve_oauth_access_token(t.access_token) is None
    db.otokens[0]["revoked_at"] = None
    db.tokens[0]["revoked_at"] = store._now()
    assert store.resolve_oauth_access_token(t.access_token) is None


def _recusa_access_e_refresh(t):
    assert store.resolve_oauth_access_token(t.access_token) is None
    assert store.refresh(t.refresh_token, CLIENT) is None


def test_revogar_conexao_pelo_perfil_corta_access_e_refresh(db, monkeypatch):
    monkeypatch.setattr(mcp_tokens, "transaction", db.transaction)
    t = _tokens(db)
    assert store.resolve_oauth_access_token(t.access_token)
    mcp_tokens.revoke_mcp_token(1, SimpleNamespace(user_id=1))
    _recusa_access_e_refresh(t)


def test_revoke_all_corta_access_e_refresh(db):
    t = _tokens(db)
    with db.transaction() as conn, conn.cursor() as cur:
        mcp_tokens.revoke_all_mcp_tokens(cur, 1)
    _recusa_access_e_refresh(t)


def test_resolve_falha_de_banco_vira_503(db):
    t = _tokens(db)
    db.fail = True
    with pytest.raises(AuthBackendUnavailable):
        store.resolve_oauth_access_token(t.access_token)


def _migracao():
    return importlib.import_module("db.migrations.132_mcp_oauth")


class _SchemaDb:
    def __init__(self, tables, columns):
        self.tables, self.columns = set(tables), set(columns)

    def query(self, sql, params):
        if "information_schema.TABLES" in sql:
            return [{"TABLE_NAME": params[0]}] if params[0] in self.tables else []
        return [{"COLUMN_NAME": params[1]}] if params[1] in self.columns else []


def test_migracao_idempotente():
    m = _migracao()
    vazio = m.plan(_SchemaDb({"mcp_tokens"}, set()))
    assert len(vazio) == 6 and all(
        sql.count(";") == 0 and ":" not in sql for sql, _ in vazio
    )
    pronto = _SchemaDb(
        {"mcp_tokens", "mcp_oauth_clients", "mcp_oauth_requests", "mcp_oauth_tokens"},
        {"kind", "oauth_client_id", "client_name"},
    )
    assert m.plan(pronto) == []
    assert len(m.plan_down(pronto)) == 6
    with pytest.raises(m.McpOAuthMigrationError):
        m.plan(_SchemaDb(set(), set()))


def test_limpeza_falhando_nao_desfaz_o_refresh(db, monkeypatch):
    t1 = _tokens(db)
    real = _Cur.execute

    def quebra_delete(self, sql, params=None):
        if sql.startswith("DELETE"):
            raise RuntimeError("deadlock")
        return real(self, sql, params)

    monkeypatch.setattr(_Cur, "execute", quebra_delete)
    avisos = []
    monkeypatch.setattr(store.logger, "warning", lambda *a: avisos.append(a))
    t2 = store.refresh(t1.refresh_token, CLIENT)
    assert t2 is not None and len(db.otokens) == 4  # par novo persistido
    assert avisos == [("limpeza de tokens OAuth falhou: %s", "RuntimeError")]  # so o tipo
