"""Renovacao do OAuth do MCP (#465, ADR 0061): a conexao sobrevive a muitos ciclos de refresh,
tolera a reapresentacao do mesmo refresh por MCP_OAUTH_REFRESH_REUSE_GRACE_SECONDS mantendo uma
so cadeia viva e, no reuso fora da janela ou na cadeia bifurcada, so recusa sem revogar (ADR 0064). Relogio controlado em `store._now`; banco falso do teste do store.
Rodar: cd api && python -m pytest tests/unit/test_mcp_oauth_refresh_renovacao.py -q --tb=line
"""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from app import mcp_oauth
from app import mcp_oauth_store as store
from tests.unit.test_mcp_oauth_store import CLIENT, REDIRECT, VERIFIER, DupError, FakeDb, _challenge

GRACE = timedelta(seconds=store.MCP_OAUTH_REFRESH_REUSE_GRACE_SECONDS)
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
    code = store.approve_request(rid, 1, ["nutricao", "treino"], access)
    return store.exchange_code(code, CLIENT, REDIRECT, VERIFIER)


def _post_refresh(raw, client_id=CLIENT) -> dict:
    form = {"grant_type": "refresh_token", "client_id": client_id, "refresh_token": raw}
    return json.loads(mcp_oauth._token_sync(form, "203.0.113.9", "https://api/mcp").body)


def _vivo(t) -> bool:
    return store.resolve_oauth_access_token(t.access_token) is not None


def _linha(db, t) -> dict:
    return next(o for o in db.otokens if o["token_hash"] == store._hash(t.refresh_token))


def _cadeia_unica(db, t) -> None:
    """So o refresh de `t` vive na conexao; access de pares substituidos valem ate vencer (ADR 0064)."""
    vivos = [o for o in db.otokens if o["revoked_at"] is None and o["kind"] == "refresh"]
    assert [o["token_hash"] for o in vivos] == [store._hash(t.refresh_token)]
    assert _linha(db, t)["revoked_at"] is None and _vivo(t)


def test_passa_de_12h_em_varios_ciclos_com_escopo_inalterado(db, relogio):
    t = _conectar()
    antes = store.resolve_oauth_access_token(t.access_token)
    for _ in range(15):  # 15 ciclos de ~1h: mais de 12h conectada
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


def test_retry_na_janela_substitui_o_sucessor(db, relogio):
    t1 = _conectar()
    relogio.anda(ACCESS_TTL)
    t2 = store.refresh(t1.refresh_token, CLIENT)
    relogio.anda(GRACE - timedelta(seconds=1))  # resposta perdida: o cliente reapresenta t1
    novo = store.refresh(t1.refresh_token, CLIENT)
    assert novo and novo.refresh_token != t2.refresh_token and novo.access == "write"
    assert db.tokens[0]["revoked_at"] is None
    assert _linha(db, t2)["revoked_at"] is not None and _vivo(t2)  # refresh morto; access vale ate vencer
    _cadeia_unica(db, novo)
    id_novo = _linha(db, novo)["id"]
    assert _linha(db, t1)["replaced_by"] == id_novo and _linha(db, t2)["replaced_by"] == id_novo
    assert store.refresh(novo.refresh_token, CLIENT)  # a cadeia nova segue renovando


def test_n_reapresentacoes_deixam_uma_cadeia_viva(db, relogio):
    t1 = _conectar()
    store.refresh(t1.refresh_token, CLIENT)
    for _ in range(5):
        relogio.anda(timedelta(seconds=5))
        ultimo = store.refresh(t1.refresh_token, CLIENT)
        assert ultimo
        _cadeia_unica(db, ultimo)
    assert db.tokens[0]["revoked_at"] is None


def test_reapresentar_o_sucessor_revogado_na_janela_segue_funcionando(db, relogio):
    t1 = _conectar()
    t2 = store.refresh(t1.refresh_token, CLIENT)
    novo1 = store.refresh(t1.refresh_token, CLIENT)  # thread A: retry de t1 revoga t2
    relogio.anda(timedelta(seconds=2))
    novo2 = store.refresh(t2.refresh_token, CLIENT)  # thread B: tinha t2 e o reapresenta
    assert novo2 and db.tokens[0]["revoked_at"] is None
    assert _vivo(novo1) and _linha(db, novo1)["replaced_by"] == _linha(db, novo2)["id"]
    _cadeia_unica(db, novo2)


def test_sucessor_ja_trocado_so_recusa(db, relogio):
    t1 = _conectar()
    t2 = store.refresh(t1.refresh_token, CLIENT)
    t3 = store.refresh(t2.refresh_token, CLIENT)  # o dono de t2 ja seguiu a cadeia
    relogio.anda(timedelta(seconds=5))
    body = _post_refresh(t1.refresh_token)  # t1 na janela: cadeia bifurcada
    assert body["error"] == "invalid_grant" and "access_token" not in body
    assert db.tokens[0]["revoked_at"] is None  # ADR 0064: nada revogado
    assert _vivo(t3) and store.refresh(t3.refresh_token, CLIENT)


def test_substituicao_na_janela_nao_revoga_o_access_do_par_substituido(db, relogio):
    """Producao 08/12: o refresh 64 apresentado duas vezes (17:03:45 e 17:03:50) revogava o
    access 67 emitido pela primeira apresentacao. ADR 0064: o access vale ate vencer."""
    t1 = _conectar()
    t2 = store.refresh(t1.refresh_token, CLIENT)
    relogio.anda(timedelta(seconds=5))
    novo = store.refresh(t1.refresh_token, CLIENT)
    assert novo and _linha(db, t2)["revoked_at"] is not None  # refresh substituido revogado
    assert [o["token_hash"] for o in db.otokens if o["kind"] == "refresh" and o["revoked_at"] is None] == [
        store._hash(novo.refresh_token)
    ]  # uma so cadeia de refresh viva
    assert _vivo(t1) and _vivo(t2) and _vivo(novo)
    relogio.anda(ACCESS_TTL + ACCESS_GRACE - timedelta(seconds=6))  # t2 a 1 s do fim da tolerancia
    assert _vivo(t2)
    relogio.anda(timedelta(seconds=1))
    assert not _vivo(t2) and not _vivo(t1)


def test_corrida_perdida_substitui_o_vencedor(db, relogio, monkeypatch):
    t1 = _conectar()
    with db.transaction() as conn:
        with conn.cursor() as cur:
            velho = store._lookup_token(cur, t1.refresh_token)  # leu antes da outra rotacao
    t2 = store.refresh(t1.refresh_token, CLIENT)
    with monkeypatch.context() as m:
        m.setattr(store, "_lookup_token", lambda cur, raw: dict(velho))
        novo = store.refresh(t1.refresh_token, CLIENT)  # UPDATE ... rowcount 0
    assert novo and db.tokens[0]["revoked_at"] is None
    assert _vivo(t2) and _linha(db, t2)["revoked_at"] is not None
    _cadeia_unica(db, novo)


def test_janela_nao_tolera_cliente_errado_nem_conexao_revogada(db, relogio):
    t1 = _conectar()
    store.refresh(t1.refresh_token, CLIENT)
    assert store.refresh(t1.refresh_token, "https://outro.example/mcp.json") is None
    db.tokens[0]["revoked_at"] = store._now()  # revogada no Perfil
    assert store.refresh(t1.refresh_token, CLIENT) is None


def test_refresh_revogado_sem_sucessor_nunca_e_tolerado(db, relogio):
    t1 = _conectar()
    db.otokens[1]["revoked_at"] = store._now()
    assert store.refresh(t1.refresh_token, CLIENT) is None
    assert db.tokens[0]["revoked_at"] is None


def test_reuso_fora_da_janela_so_recusa(db, relogio):
    t1 = _conectar()
    t2 = store.refresh(t1.refresh_token, CLIENT)
    relogio.anda(GRACE + timedelta(seconds=1))
    body = _post_refresh(t1.refresh_token)
    assert body["error"] == "invalid_grant" and "access_token" not in body
    assert db.tokens[0]["revoked_at"] is None  # ADR 0064: a conexao segue viva
    assert _vivo(t2) and store.refresh(t2.refresh_token, CLIENT)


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


def _substituido(relogio):
    t1 = _conectar()
    store.refresh(t1.refresh_token, CLIENT)
    relogio.anda(timedelta(seconds=5))
    return t1, store.refresh(t1.refresh_token, CLIENT)


def test_revogacao_corta_a_cadeia_substituta(db, relogio):
    _, novo = _substituido(relogio)
    db.tokens[0]["revoked_at"] = store._now()
    assert not _vivo(novo) and store.refresh(novo.refresh_token, CLIENT) is None


def test_reuso_fora_da_janela_depois_da_substituicao_so_recusa(db, relogio):
    t1, novo = _substituido(relogio)
    relogio.anda(GRACE)
    assert store.refresh(t1.refresh_token, CLIENT) is None
    assert db.tokens[0]["revoked_at"] is None  # ADR 0064: a cadeia substituta segue viva
    assert _vivo(novo) and store.refresh(novo.refresh_token, CLIENT)
