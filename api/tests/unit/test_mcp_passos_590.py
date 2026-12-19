"""#590: MCP de passos - leitura `passos` por periodo e escrita `registrar_passos` (secao evolucao, idempotente)."""

from __future__ import annotations

import json

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app import mcp_compact, mcp_server, mcp_write_log
from app.domain import steps as dono
from app.mcp_tokens import McpTokenRecord
from app.security import Identity, get_current_identity

RAW_W = "mfp_escrita-evolucao"
RAW_R = "mfp_leitura"
RAW_W_NUT = "mfp_escrita-so-nutricao"
RECORDS = {
    RAW_W: McpTokenRecord(1, 7, "regular", "write", ("evolucao",), ("evolucao",)),
    RAW_R: McpTokenRecord(2, 7, "regular", "read", ("evolucao",)),
    RAW_W_NUT: McpTokenRecord(3, 7, "regular", "write", ("nutricao", "evolucao"), ("nutricao",)),
}
ARGS = {"date": "2026-12-01", "steps": 8000, "source": "health_connect"}


class FakeLog:
    def __init__(self):
        self.rows: dict = {}

    def reserve(self, token_id, user_id, target_user_id, tool, key, req_hash):
        row = self.rows.get((token_id, key))
        if row is None:
            self.rows[(token_id, key)] = row = {"id": len(self.rows) + 1, "hash": req_hash, "done": False}
            return mcp_write_log.Novo(row["id"])
        if row["hash"] != req_hash:
            return mcp_write_log.Conflito("argumentos_diferentes")
        return mcp_write_log.Replay(row["http"], row["body"]) if row["done"] else mcp_write_log.Conflito("em_andamento")

    def complete(self, log_id, http_status, body, target_user_id=None):
        row = next(r for r in self.rows.values() if r["id"] == log_id)
        row.update(done=True, http=http_status, body=body)


@pytest.fixture
def ctx(monkeypatch):
    calls: list = []
    stub = FastAPI()

    @stub.get("/steps")
    def ler(date_from: str | None = None, date_to: str | None = None, identity: Identity = Depends(get_current_identity)):
        calls.append(("GET", {"date_from": date_from, "date_to": date_to, "user": identity.user_id}))
        return {"days": [{"local_date": "2026-12-01", "steps": None}], "avg_7d": {"value": None}}

    @stub.post("/steps")
    async def gravar(payload: dict, identity: Identity = Depends(get_current_identity)):
        calls.append(("POST", payload, identity.user_id))
        return {"status": "ok", "steps": payload["steps"]}

    log = FakeLog()
    monkeypatch.setattr(mcp_server, "resolve_mcp_token", lambda raw: RECORDS.get(raw))
    monkeypatch.setattr(mcp_server, "_target_app", lambda kind: stub)
    monkeypatch.setattr(mcp_write_log, "reserve", log.reserve)
    monkeypatch.setattr(mcp_write_log, "complete", log.complete)
    app = FastAPI()
    app.include_router(mcp_server.router)
    c = TestClient(app)
    c.calls = calls
    return c


def rpc(client, method, params=None, token=RAW_W):
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
    return client.post("/mcp", json=body, headers={"Authorization": f"Bearer {token}"}).json()


def call(client, name, arguments, token=RAW_W):
    return rpc(client, "tools/call", {"name": name, "arguments": arguments}, token)["result"]


def test_ferramentas_e_secao():
    assert mcp_server._SECTION_OF_TOOL["registrar_passos"] == "evolucao"
    tools = {t.name: t for t in mcp_server.all_tools()}
    assert tools["passos"].path == "/steps" and tools["passos"].method == "GET"
    assert tools["registrar_passos"].path == "/steps" and tools["registrar_passos"].method == "POST"
    assert any(str(dono.STEPS_MAX_PER_DAY) in p.description for p in tools["registrar_passos"].params)
    assert "registrar_passos" not in mcp_server._EXISTING_LOOKUP  # nao e "so cria": reenvio guarda o maior


def test_leitura_por_periodo(ctx):
    r = call(ctx, "passos", {"date_from": "2026-11-25", "date_to": "2026-12-01"}, RAW_R)
    assert r["isError"] is False, r
    assert ctx.calls == [("GET", {"date_from": "2026-11-25", "date_to": "2026-12-01", "user": 7})]
    out = mcp_compact.expand(json.loads(r["content"][0]["text"]))
    assert out["days"][0]["steps"] is None  # ausencia chega como null, nunca 0


def test_escrita_idempotente(ctx):
    r1 = call(ctx, "registrar_passos", {**ARGS, "idempotency_key": "chave-passos-1"})
    assert r1["isError"] is False, r1
    assert r1["structuredContent"]["steps"] == 8000
    r2 = call(ctx, "registrar_passos", {**ARGS, "idempotency_key": "chave-passos-1"})  # repeticao: replay, sem novo POST
    assert r2["isError"] is False and r2["structuredContent"] == r1["structuredContent"]
    assert ctx.calls == [("POST", ARGS, 7)]
    conflito = call(ctx, "registrar_passos", {**ARGS, "steps": 9000, "idempotency_key": "chave-passos-1"})
    assert conflito["isError"] and len(ctx.calls) == 1


def test_escrita_exige_chave_e_secao_evolucao(ctx):
    sem_chave = call(ctx, "registrar_passos", ARGS)
    assert sem_chave["isError"]
    for token in (RAW_R, RAW_W_NUT):
        negado = call(ctx, "registrar_passos", {**ARGS, "idempotency_key": "chave-passos-2"}, token)
        assert negado["isError"], token
    assert ctx.calls == []


def test_tools_list_por_secao(ctx):
    def nomes(token):
        return {t["name"] for t in rpc(ctx, "tools/list", token=token)["result"]["tools"]}

    assert {"passos", "registrar_passos"} <= nomes(RAW_W)
    assert "passos" in nomes(RAW_R) and "registrar_passos" not in nomes(RAW_R)
    assert "registrar_passos" not in nomes(RAW_W_NUT)
