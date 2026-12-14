"""Renovacao do OAuth do MCP (#465, ADR 0061 e 0067): a conexao sobrevive a muitos ciclos de
refresh e todo refresh valido apresentado, mesmo ja trocado e de qualquer idade, gera um par novo
sem revogar nada (ADR 0067). Relogio controlado em `store._now`; banco falso do teste do store.
Rodar: cd api && python -m pytest tests/unit/test_mcp_oauth_refresh_renovacao.py -q --tb=line
"""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from app import mcp_oauth
from app import mcp_oauth_store as store
from tests.unit.test_mcp_oauth_store import CLIENT, REDIRECT, VERIFIER, DupError, FakeDb, _challenge

ACCESS_TTL = timedelta(seconds=store.MCP_OAUTH_ACCESS_TTL_SECONDS)
ACCESS_GRACE = timedelta(seconds=store.MCP_OAUTH_ACCESS_EXPIRY_GRACE_SECONDS)


class Relogio:
    def __init__(self, inicio):
        self.agora = inicio

    def __call__(self):
        return self.agora

    def anda(self, delta: timedelta) -> None:
        self.agora += delta


@pytest.fixture
def db(monkeypatch):
    fake = FakeDb()
    monkeypatch.setattr(store, "transaction", fake.transaction)
    monkeypatch.setattr(store, "is_duplicate_key_error", lambda exc: isinstance(exc, DupError))
    monkeypatch.setattr(mcp_oauth, "_ip_blocked", lambda ip, scope: False)
    monkeypatch.setattr(mcp_oauth, "_ip_attempt", lambda ip, scope: False)
    return fake


@pytest.fixture
def relogio(monkeypatch):
    r = Relogio(store._now())
    monkeypatch.setattr(store, "_now", r)
    return r


def _conectar(access="write"):
    store.save_client(CLIENT, "cimd", "Cliente X", "https://cliente.example", [REDIRECT])
    rid = store.create_request(CLIENT, REDIRECT, _challenge(VERIFIER), "st", "https://api/mcp", None)
    secoes = ["nutricao", "treino_ao_vivo", "exercicios"] if access == "write" else []
    code = store.approve_request(rid, 1, ["nutricao", "treino"], secoes)
    return store.exchange_code(code, CLIENT, REDIRECT, VERIFIER)


def _post_refresh(raw, client_id=CLIENT) -> dict:
    form = {"grant_type": "refresh_token", "client_id": client_id, "refresh_token": raw}
    return json.loads(mcp_oauth._token_sync(form, "203.0.113.9", "https://api/mcp").body)


def _vivo(t) -> bool:
    return store.resolve_oauth_access_token(t.access_token) is not None


def _linha(db, t) -> dict:
    return next(o for o in db.otokens if o["token_hash"] == store._hash(t.refresh_token))


def _nada_revogado(db) -> None:
    assert db.tokens[0]["revoked_at"] is None
    assert [o for o in db.otokens if o["revoked_at"] is not None] == []


def test_passa_de_15_dias_em_varios_ciclos_com_escopo_inalterado(db, relogio):
    t = _conectar()
    antes = store.resolve_oauth_access_token(t.access_token)
    for _ in range(15):  # 15 ciclos de ~24 h: mais de 15 dias conectada
        relogio.anda(ACCESS_TTL + ACCESS_GRACE + timedelta(seconds=1))
        assert not _vivo(t)  # o access nunca vive alem do TTL mais a tolerancia
        body = _post_refresh(t.refresh_token)
        assert body["scope"] == "mcp:read mcp:write" and body["expires_in"] == store.MCP_OAUTH_ACCESS_TTL_SECONDS
        t = store.OAuthTokens(body["access_token"], body["refresh_token"], body["expires_in"], "write")
        rec = store.resolve_oauth_access_token(t.access_token)
        assert rec and (rec.access, rec.domains, rec.token_id) == (antes.access, antes.domains, antes.token_id)
    assert db.tokens[0]["revoked_at"] is None


def test_escopo_de_leitura_segue_leitura_na_renovacao(db, relogio):
    t = _conectar(access="read")
    relogio.anda(ACCESS_TTL)
    body = _post_refresh(t.refresh_token)
    assert body["scope"] == "mcp:read"
    assert store.resolve_oauth_access_token(body["access_token"]).access == "read"


def test_inatividade_dentro_da_validade_do_refresh(db, relogio):
    t = _conectar()
    relogio.anda(timedelta(days=store.MCP_OAUTH_REFRESH_TTL_DAYS) - timedelta(hours=1))
    assert not _vivo(t)
    body = _post_refresh(t.refresh_token)
    assert body["access_token"].startswith("mfa_")


def test_refresh_expirado_da_invalid_grant_sem_acesso(db, relogio):
    t = _conectar()
    relogio.anda(timedelta(days=store.MCP_OAUTH_REFRESH_TTL_DAYS, seconds=1))
    body = _post_refresh(t.refresh_token)
    assert body["error"] == "invalid_grant" and "access_token" not in body
    assert len(db.otokens) == 2  # nada emitido


def test_access_dura_24h():
    assert store.MCP_OAUTH_ACCESS_TTL_SECONDS == 86400


def test_caso_medido_conexao_11_reuso_nao_derruba_nenhum_worker(db, relogio):
    """Producao 09/12, conexao 11: o refresh 80 apresentado duas vezes (08:05:38 e 08:05:46)
    gerou 82 e 84; o 82 reapresentado as 08:47 era recusado. ADR 0067: todos renovam."""
    t1 = _conectar()
    relogio.anda(ACCESS_TTL - timedelta(seconds=25))
    r80 = store.refresh(t1.refresh_token, CLIENT)
    relogio.anda(timedelta(seconds=30))
    r82 = store.refresh(r80.refresh_token, CLIENT)
    relogio.anda(timedelta(seconds=8))
    r84 = store.refresh(r80.refresh_token, CLIENT)  # mesmo refresh de novo, outro worker
    assert r82 and r84 and r82.refresh_token != r84.refresh_token
    _nada_revogado(db)
    relogio.anda(timedelta(hours=5))  # fora de qualquer janela antiga
    for t in (r82, r84, r80, t1):
        assert store.refresh(t.refresh_token, CLIENT)
    assert all(_vivo(t) for t in (r80, r82, r84))  # nenhum access revogado
    _nada_revogado(db)
    assert _linha(db, r80)["replaced_by"] is not None  # rastreio da rotacao


def test_reuso_com_linha_de_lookup_obsoleta(db, relogio, monkeypatch):
    t1 = _conectar()
    with db.transaction() as conn:
        with conn.cursor() as cur:
            velho = store._lookup_token(cur, t1.refresh_token)  # leu antes da outra rotacao
    t2 = store.refresh(t1.refresh_token, CLIENT)
    with monkeypatch.context() as m:
        m.setattr(store, "_lookup_token", lambda cur, raw: dict(velho))
        novo = store.refresh(t1.refresh_token, CLIENT)
    assert novo and _vivo(t2) and _vivo(novo)
    _nada_revogado(db)
    assert store.refresh(t2.refresh_token, CLIENT) and store.refresh(novo.refresh_token, CLIENT)


def test_rotacao_legada_revogada_com_sucessor_segue_renovando(db, relogio):
    """Linhas rotacionadas antes da ADR 0067 tem revoked_at e replaced_by: seguem validas."""
    t1 = _conectar()
    t2 = store.refresh(t1.refresh_token, CLIENT)
    _linha(db, t1)["revoked_at"] = store._now() - timedelta(hours=3)
    assert _linha(db, t1)["replaced_by"] == _linha(db, t2)["id"]
    relogio.anda(timedelta(hours=1))
    assert store.refresh(t1.refresh_token, CLIENT)


def test_reuso_nao_tolera_cliente_errado_nem_conexao_revogada(db, relogio):
    t1 = _conectar()
    store.refresh(t1.refresh_token, CLIENT)
    assert store.refresh(t1.refresh_token, "https://outro.example/mcp.json") is None
    assert _post_refresh(t1.access_token)["error"] == "invalid_grant"  # access nao serve de refresh
    db.tokens[0]["revoked_at"] = store._now()  # revogada no Perfil
    assert store.refresh(t1.refresh_token, CLIENT) is None


def test_refresh_revogado_sem_sucessor_nunca_e_tolerado(db, relogio):
    t1 = _conectar()
    db.otokens[1]["revoked_at"] = store._now()
    assert store.refresh(t1.refresh_token, CLIENT) is None
    assert db.tokens[0]["revoked_at"] is None


def test_refresh_ja_trocado_vencido_e_recusado(db, relogio):
    t1 = _conectar()
    store.refresh(t1.refresh_token, CLIENT)
    relogio.anda(timedelta(days=store.MCP_OAUTH_REFRESH_TTL_DAYS, seconds=1))
    assert store.refresh(t1.refresh_token, CLIENT) is None


def test_access_anterior_vale_na_tolerancia_depois_de_renovar(db, relogio):
    """Conexao 10 do Muse (08/12): renova ~25 s antes do vencimento e uma chamada paralela ainda
    usa o access anterior logo depois do expires_at dele."""
    t1 = _conectar()
    relogio.anda(ACCESS_TTL - timedelta(seconds=25))
    body = _post_refresh(t1.refresh_token)
    t2 = store.OAuthTokens(body["access_token"], body["refresh_token"], body["expires_in"], "write")
    relogio.anda(timedelta(seconds=25 + 60))  # access anterior vencido ha 60 s
    assert _vivo(t1) and _vivo(t2)
    relogio.anda(ACCESS_GRACE)  # vencido ha 180 s: fora da tolerancia
    assert not _vivo(t1) and _vivo(t2)


def test_revogacao_corta_access_e_refresh(db, relogio):
    t1 = _conectar()
    relogio.anda(ACCESS_TTL)
    t2 = store.refresh(t1.refresh_token, CLIENT)
    db.tokens[0]["revoked_at"] = store._now()
    assert not _vivo(t2) and store.refresh(t2.refresh_token, CLIENT) is None
    assert _post_refresh(t2.refresh_token)["error"] == "invalid_grant"
