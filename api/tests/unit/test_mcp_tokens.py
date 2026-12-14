"""Tokens MCP pessoais (#417): criacao, listagem, revogacao, resolucao.

Banco falso em memoria que avalia as quatro instrucoes que `app.mcp_tokens` emite.
Rodar: cd api && python -m pytest tests/unit/test_mcp_tokens.py -q --tb=line
"""

from __future__ import annotations

import hashlib
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import auth, mcp_tokens
from app.security import MCP_TOKEN_SOURCE, AuthBackendUnavailable, Identity, get_current_identity


class FakeDb:
    def __init__(self):
        self.tokens: list[dict] = []
        self.otokens: list[dict] = []  # mcp_oauth_tokens
        self.users = {1: {"role": "regular", "is_active": 1, "must_change_password": 0},
                      2: {"role": "regular", "is_active": 1, "must_change_password": 0}}
        self.fail = False

    @contextmanager
    def transaction(self):
        if self.fail:
            raise RuntimeError("banco fora")
        yield SimpleNamespace(cursor=lambda: _Cur(self))


class _Cur:
    def __init__(self, db):
        self.db, self.rowcount, self.lastrowid, self._rows = db, 1, None, []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        flat = " ".join(sql.split())
        t = self.db.tokens
        if flat.startswith("INSERT"):
            uid, name, h, prefix, access, domains, sections, exp = params
            t.append({"id": len(t) + 1, "user_id": uid, "name": name, "token_hash": h, "token_prefix": prefix,
                      "access": access, "domains": domains, "write_sections": sections, "created_at": datetime.now(), "expires_at": exp,
                      "last_used_at": None, "revoked_at": None, "kind": "pessoal", "client_name": None})
            self.lastrowid = len(t)
        elif flat.startswith("SELECT COUNT(*)"):
            self._rows = [{"total": sum(
                1 for r in t if r["user_id"] == params[0] and r["revoked_at"] is None
                and (r["expires_at"] is None or r["expires_at"] > datetime.now()))}]
        elif flat.startswith("SELECT id, name"):
            self._rows = [{k: r[k] for k in ("id", "name", "token_prefix", "access", "domains", "write_sections", "kind",
                                             "client_name", "created_at", "expires_at", "last_used_at",
                                             "revoked_at")}
                          for r in t if r["user_id"] == params[0]]
        elif flat.startswith("UPDATE mcp_tokens SET revoked_at") and "WHERE user_id" in flat:
            hit = [r for r in t if r["user_id"] == params[0] and r["revoked_at"] is None]
            for r in hit:
                r["revoked_at"] = datetime.now()
            self.rowcount = len(hit)
        elif flat.startswith("UPDATE mcp_tokens SET revoked_at"):
            hit = [r for r in t if r["id"] == params[0] and r["user_id"] == params[1] and r["revoked_at"] is None]
            for r in hit:
                r["revoked_at"] = datetime.now()
            self.rowcount = len(hit)
        elif flat.startswith("SELECT t.id"):
            assert "t.kind = 'pessoal'" in flat
            rows = [r for r in t if r["token_hash"] == params[0] and r["kind"] == "pessoal" and r["revoked_at"] is None
                    and (r["expires_at"] is None or r["expires_at"] > datetime.now())]
            self._rows = [{**r, "role": self.db.users[r["user_id"]]["role"],
                           "is_active": self.db.users[r["user_id"]]["is_active"],
                           "must_change_password": self.db.users[r["user_id"]]["must_change_password"]}
                          for r in rows]
        elif flat.startswith("UPDATE mcp_tokens SET last_used_at"):
            for r in t:
                if r["id"] == params[0]:
                    r["last_used_at"] = datetime.now()
        else:
            raise AssertionError(flat)

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None


@pytest.fixture
def env(monkeypatch):
    db = FakeDb()
    monkeypatch.setattr(mcp_tokens, "transaction", db.transaction)
    app = FastAPI()
    app.include_router(mcp_tokens.router)
    ident = {"v": Identity(user_id=1, role="regular", source="session")}
    app.dependency_overrides[get_current_identity] = lambda: ident["v"]
    return db, TestClient(app), ident


def _criar(client, **extra):
    return client.post("/mcp-tokens", json={"name": " Claude ", "domains": ["nutricao", "treino"], **extra})


def test_criacao_guarda_so_hash_e_prefixo(env):
    db, client, _ = env
    r = _criar(client)
    assert r.status_code == 200
    body = r.json()
    raw = body["token"]
    assert raw.startswith("mfp_") and body["token_prefix"] == raw[:8]
    assert body["name"] == "Claude" and body["domains"] == ["treino", "nutricao"] and body["access"] == "read"
    row = db.tokens[0]
    assert row["token_hash"] == hashlib.sha256(raw.encode()).hexdigest()
    assert raw not in str(row)


def test_teto_de_tokens_ativos_por_usuario(env):
    db, client, ident = env
    for _ in range(mcp_tokens.MCP_TOKEN_MAX_ACTIVE_PER_USER):
        assert _criar(client).status_code == 200
    r = _criar(client)
    assert r.status_code == 409 and "Limite" in r.json()["detail"]
    # revogado e expirado nao contam; outro usuario tem o proprio teto.
    db.tokens[0]["revoked_at"] = datetime.now()
    db.tokens[1]["expires_at"] = datetime.now() - timedelta(days=1)
    assert _criar(client).status_code == 200
    assert _criar(client).status_code == 200
    assert _criar(client).status_code == 409
    ident["v"] = Identity(user_id=2, role="regular", source="session")
    assert _criar(client).status_code == 200


def test_criacao_com_secoes_deriva_access_e_listagem_devolve_secoes(env):
    db, client, _ = env
    r = _criar(client, write_sections=["alimentos_receitas", "treino_ao_vivo"])
    # ordem canonica, access derivado, coluna em CSV
    assert r.status_code == 200 and r.json()["access"] == "write"
    assert r.json()["write_sections"] == ["treino_ao_vivo", "alimentos_receitas"]
    assert db.tokens[0]["access"] == "write" and db.tokens[0]["write_sections"] == "treino_ao_vivo,alimentos_receitas"
    leitura = _criar(client).json()
    assert leitura["access"] == "read" and leitura["write_sections"] == []
    body = client.get("/mcp-tokens").json()
    assert {i["access"] for i in body["items"]} == {"read", "write"}
    assert {tuple(i["write_sections"]) for i in body["items"]} == {(), ("treino_ao_vivo", "alimentos_receitas")}
    # o frontend le o catalogo (id, rotulo, dominio) daqui
    assert [c["id"] for c in body["write_sections_catalog"]] == list(mcp_tokens.MCP_WRITE_SECTIONS)
    assert all(c["label"] and c["domain"] in mcp_tokens.MCP_DOMAINS for c in body["write_sections_catalog"])


def test_secao_fora_do_dominio_concedido_e_422_e_nao_grava(env):
    db, client, _ = env
    r = client.post("/mcp-tokens", json={"name": "x", "domains": ["treino"], "write_sections": ["nutricao"]})
    assert r.status_code == 422 and "nutricao" in r.json()["detail"]
    assert client.post("/mcp-tokens", json={"name": "x", "domains": ["treino"], "write_sections": ["inexistente"]}).status_code == 422
    assert db.tokens == []


def test_resolve_deriva_access_das_secoes_e_ignora_secao_sem_dominio(env):
    db, client, _ = env
    raw = _criar(client, write_sections=["nutricao", "exercicios"]).json()["token"]
    rec = mcp_tokens.resolve_mcp_token(raw)
    assert rec.access == "write" and rec.write_sections == ("exercicios", "nutricao")
    # linha adulterada/antiga: secao de dominio nao concedido nao vale
    db.tokens[0]["write_sections"] = "evolucao"
    rec = mcp_tokens.resolve_mcp_token(raw)
    assert rec.access == "read" and rec.write_sections == ()


def test_acesso_e_dominio_invalido_recusados(env):
    _, client, _ = env
    assert client.post("/mcp-tokens", json={"name": "x", "domains": ["admin"]}).status_code == 422
    assert client.post("/mcp-tokens", json={"name": "x", "domains": []}).status_code == 422


def test_listagem_isolada_sem_hash_e_com_flag_revogado(env):
    db, client, ident = env
    _criar(client)
    ident["v"] = Identity(user_id=2, role="regular", source="session")
    _criar(client)
    items = client.get("/mcp-tokens").json()["items"]
    assert len(items) == 1 and "token_hash" not in items[0] and items[0]["revoked"] is False
    ident["v"] = Identity(user_id=1, role="regular", source="session")
    client.delete("/mcp-tokens/1")
    items = client.get("/mcp-tokens").json()["items"]
    assert items[0]["revoked"] is True and items[0]["domains"] == ["treino", "nutricao"]


def test_revogacao_propria_e_alheia(env):
    _, client, ident = env
    _criar(client)
    ident["v"] = Identity(user_id=2, role="regular", source="session")
    assert client.delete("/mcp-tokens/1").status_code == 404
    ident["v"] = Identity(user_id=1, role="regular", source="session")
    assert client.delete("/mcp-tokens/1").status_code == 200
    assert client.delete("/mcp-tokens/1").status_code == 404


def test_listagem_marca_expirado(env):
    db, client, _ = env
    _criar(client)
    _criar(client, expires_in_days=7)
    _criar(client, expires_in_days=7)
    db.tokens[2]["expires_at"] = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=1)
    items = {i["id"]: i["expired"] for i in client.get("/mcp-tokens").json()["items"]}
    assert items == {1: False, 2: False, 3: True}


@pytest.mark.parametrize("source", ["master_token", "device", MCP_TOKEN_SOURCE])
def test_credencial_nao_sessao_recusada(env, source):
    _, client, ident = env
    ident["v"] = Identity(user_id=1, role="admin", source=source)
    assert _criar(client).status_code == 403
    assert client.get("/mcp-tokens").status_code == 403
    assert client.delete("/mcp-tokens/1").status_code == 403


def test_resolve_ok_atualiza_last_used(env):
    db, client, _ = env
    raw = _criar(client).json()["token"]
    rec = mcp_tokens.resolve_mcp_token(raw)
    assert rec == mcp_tokens.McpTokenRecord(1, 1, "regular", "read", ("treino", "nutricao"), ())
    assert db.tokens[0]["last_used_at"] is not None


def test_resolve_recusas(env):
    db, client, _ = env
    raw = _criar(client).json()["token"]
    assert mcp_tokens.resolve_mcp_token("abc") is None
    assert mcp_tokens.resolve_mcp_token("mfp_desconhecido") is None
    db.users[1]["must_change_password"] = 1
    assert mcp_tokens.resolve_mcp_token(raw) is None
    db.users[1]["must_change_password"] = 0
    db.users[1]["is_active"] = 0
    assert mcp_tokens.resolve_mcp_token(raw) is None
    db.users[1]["is_active"] = 1
    db.tokens[0]["expires_at"] = datetime.now() - timedelta(seconds=1)
    assert mcp_tokens.resolve_mcp_token(raw) is None
    db.tokens[0]["expires_at"] = None
    client.delete("/mcp-tokens/1")
    assert mcp_tokens.resolve_mcp_token(raw) is None


def test_resolve_falha_de_banco_vira_503(env):
    db, client, _ = env
    raw = _criar(client).json()["token"]
    db.fail = True
    with pytest.raises(AuthBackendUnavailable):
        mcp_tokens.resolve_mcp_token(raw)


def test_expires_in_days_define_expiracao(env):
    db, client, _ = env
    _criar(client, expires_in_days=7)
    assert db.tokens[0]["expires_at"] > datetime.now() + timedelta(days=6)
    assert _criar(client, expires_in_days=0).status_code == 422


def test_revoke_all_revoga_so_os_ativos_do_usuario(env):
    db, client, ident = env
    for _ in range(2):
        _criar(client)
    ident["v"] = Identity(user_id=2, role="regular", source="session")
    _criar(client)
    db.tokens[0]["revoked_at"] = datetime(2020, 1, 1)
    with db.transaction() as conn, conn.cursor() as cur:
        mcp_tokens.revoke_all_mcp_tokens(cur, 1)
    assert db.tokens[0]["revoked_at"] == datetime(2020, 1, 1)  # ja revogado: intacto
    assert db.tokens[1]["revoked_at"] is not None
    assert db.tokens[2]["revoked_at"] is None  # outro usuario


class _Rec:
    """Cursor permissivo: grava o SQL; todo SELECT devolve uma linha generica."""

    rowcount = 1

    def __init__(self):
        self.sqls: list[str] = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def cursor(self):
        return self

    def execute(self, sql, params=None):
        self.sqls.append(" ".join(sql.split()))

    def fetchone(self):
        return {"id": 7, "user_id": 7, "username": "u", "role": "regular", "is_active": 1,
                "password_hash": auth.hash_password("SenhaAtual12345"), "locked_until": None}

    def fetchall(self):
        return []

    def mcp_updates(self):
        return [q for q in self.sqls if q.startswith("UPDATE mcp_tokens SET revoked_at")]


def _spy(monkeypatch, module, cur):
    chamadas = []
    monkeypatch.setattr(module, "transaction", lambda: cur)
    monkeypatch.setattr(module, "revoke_all_mcp_tokens", lambda c, uid: chamadas.append(uid))
    return chamadas


def _req():
    return SimpleNamespace(headers={}, client=SimpleNamespace(host="1.1.1.1"), cookies={})


def test_troca_de_senha_revoga_tokens_mcp(monkeypatch):
    cur = _Rec()
    chamadas = _spy(monkeypatch, auth, cur)
    app = FastAPI()
    app.include_router(auth.router)
    app.dependency_overrides[get_current_identity] = lambda: Identity(user_id=7, role="regular", source="session")
    r = TestClient(app, raise_server_exceptions=False, headers={"X-API-Token": "t"}).post(
        "/auth/change-password", json={"current_password": "SenhaAtual12345", "new_password": "SenhaNovaDoUsuario9"})
    assert r.status_code == 200 and chamadas == [7]


def test_recuperacao_de_senha_revoga_tokens_mcp(monkeypatch):
    from app import password_reset

    cur = _Rec()
    chamadas = _spy(monkeypatch, password_reset, cur)
    monkeypatch.setattr(password_reset, "_throttle", lambda *a, **k: False)
    password_reset.confirm_password_reset(
        password_reset.ResetConfirmIn(token="x" * 40, new_password="SenhaNovaDoUsuario9"), _req())
    assert chamadas == [7]


def test_reset_administrativo_revoga_tokens_mcp(monkeypatch):
    from app import users

    cur = _Rec()
    chamadas = _spy(monkeypatch, users, cur)
    monkeypatch.setattr(users, "require_additional_permission", lambda *a, **k: None)
    users.reset_user_password(7, _req(), Identity(user_id=1, role="admin", source="session"))
    assert chamadas == [7]


def test_logout_nao_revoga_tokens_mcp(monkeypatch):
    cur = _Rec()
    chamadas = _spy(monkeypatch, auth, cur)
    app = FastAPI()
    app.include_router(auth.router)
    r = TestClient(app, raise_server_exceptions=False).post("/auth/logout", headers={"X-API-Token": "t"})
    assert r.status_code == 200 and chamadas == [] and cur.mcp_updates() == []


def _conexao_oauth(db, user_id=1):
    """Linha oauth como `mcp_oauth_store.exchange_code` grava, com um access e um refresh."""
    cid = len(db.tokens) + 1
    db.tokens.append({"id": cid, "user_id": user_id, "name": "Cliente", "token_hash": "h" * 64,
                      "token_prefix": "oauth", "access": "read", "domains": "treino", "write_sections": "", "created_at": datetime.now(),
                      "expires_at": None, "last_used_at": None, "revoked_at": None, "kind": "oauth",
                      "client_name": "Cliente"})
    db.otokens += [{"connection_id": cid, "revoked_at": None}, {"connection_id": cid, "revoked_at": None}]
    return cid


def test_listagem_devolve_kind_e_client_name(env):
    db, client, _ = env
    _criar(client)
    _conexao_oauth(db)
    items = {i["kind"]: i["client_name"] for i in client.get("/mcp-tokens").json()["items"]}
    assert items == {"pessoal": None, "oauth": "Cliente"}


def test_linha_oauth_nunca_autentica_como_token_pessoal(env):
    db, _, _ = env
    _conexao_oauth(db)
    raw = "mfp_qualquer"
    db.tokens[0]["token_hash"] = hashlib.sha256(raw.encode()).hexdigest()  # mesmo com hash coincidente
    assert mcp_tokens.resolve_mcp_token(raw) is None


def test_revogar_conexao_oauth_revoga_a_linha_dela(env):
    # O efeito sobre access e refresh esta provado em test_mcp_oauth_store.
    db, client, _ = env
    _criar(client)
    cid = _conexao_oauth(db)
    assert client.delete(f"/mcp-tokens/{cid}").status_code == 200
    assert db.tokens[cid - 1]["revoked_at"] is not None and db.tokens[0]["revoked_at"] is None


def test_revoke_all_revoga_conexoes_oauth(env):
    db, _, _ = env
    _conexao_oauth(db, user_id=1)
    _conexao_oauth(db, user_id=2)
    with db.transaction() as conn, conn.cursor() as cur:
        mcp_tokens.revoke_all_mcp_tokens(cur, 1)
    assert db.tokens[0]["revoked_at"] is not None and db.tokens[1]["revoked_at"] is None
