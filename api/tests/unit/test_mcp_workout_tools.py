"""Servidor MCP, lote 3 (#417): treino ao vivo (sessão ativa, iniciar, exercício, série, correção, finalizar)."""

from __future__ import annotations

import re

import pytest
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient

from app import mcp_server, mcp_write_log
from app.mcp_tokens import McpTokenRecord
from app.security import Identity, get_current_identity
from app.workout_sessions import CLIENT_KEY_MAX_LENGTH, CLIENT_KEY_PATTERN
from tests.unit import test_mcp_write_tools as lote2
from tests.unit.test_mcp_write_tools import FakeLog, dados, tool_names, writes

RAW_W = "mfp_treino-escrita"
RAW_R = "mfp_treino-leitura"


def call(client, name, arguments, token=RAW_W):
    return lote2.call(client, name, arguments, token)


def rpc(client, method, params=None, token=RAW_W):
    return lote2.rpc(client, method, params, token)



RECORDS = {
    RAW_W: McpTokenRecord(1, 1, "regular", "write", ("treino",), ("treino_ao_vivo", "exercicios")),
    RAW_R: McpTokenRecord(2, 1, "regular", "read", ("treino",)),
}
READ = {"treino_ativo", "sessao_treino"}
WRITE = {"iniciar_treino", "adicionar_exercicio", "registrar_serie", "corrigir_serie", "finalizar_treino"}
KEY = "chave-treino-01"
SERIE = {"set_number": 1, "set_type": "working", "reps": 10, "weight_kg": 40, "rpe": 8, "client_key": None}


def _stub(calls: list, state: dict) -> FastAPI:
    app = FastAPI()

    def ident(identity: Identity = Depends(get_current_identity)) -> Identity:
        return identity

    @app.get("/workout-sessions/active")
    def ativa(identity: Identity = Depends(ident)):
        calls.append(("GET", "/workout-sessions/active", None))
        return {"session": state["ativa"]}

    @app.get("/workout-sessions/{session_id}")
    def detalhe(session_id: int, identity: Identity = Depends(ident)):
        calls.append(("GET", f"/workout-sessions/{session_id}", None))
        if session_id != 10:
            raise HTTPException(status_code=404, detail="Sessão de treino não encontrada.")
        return {"id": 10, "exercises": [{"id": 5, "sets": [dict(s) for s in state["sets"]]}]}

    @app.post("/workout-sessions/start")
    async def start(payload: dict, identity: Identity = Depends(ident)):
        calls.append(("POST", "/workout-sessions/start", payload))
        return {"id": 10, "session_status": "in_progress"}

    @app.post("/workout-sessions/{session_id}/exercises")
    async def exercicio(session_id: int, payload: dict, identity: Identity = Depends(ident)):
        calls.append(("POST", f"/workout-sessions/{session_id}/exercises", payload))
        return {"id": 5}

    @app.post("/workout-sessions/{session_id}/exercises/{exercise_id}/sets")
    async def serie(session_id: int, exercise_id: int, payload: dict, identity: Identity = Depends(ident)):
        calls.append(("POST", f"/workout-sessions/{session_id}/exercises/{exercise_id}/sets", payload))
        return {"set_number": 1}

    @app.patch("/workout-sessions/{session_id}/exercises/{exercise_id}/sets/{set_number}")
    async def corrige(session_id: int, exercise_id: int, set_number: int, payload: dict, identity: Identity = Depends(ident)):
        calls.append(("PATCH", f"/workout-sessions/{session_id}/exercises/{exercise_id}/sets/{set_number}", payload))
        return {"set_number": set_number}

    @app.post("/workout-sessions/{session_id}/finish")
    async def fim(session_id: int, payload: dict, identity: Identity = Depends(ident)):
        calls.append(("POST", f"/workout-sessions/{session_id}/finish", payload))
        return {"id": session_id, "already_finished": True}

    return app


@pytest.fixture
def ctx(monkeypatch):
    calls: list = []
    log = FakeLog()
    state = {"ativa": None, "sets": [dict(SERIE)]}
    stub = _stub(calls, state)
    monkeypatch.setattr(mcp_server, "resolve_mcp_token", lambda raw: RECORDS.get(raw))
    monkeypatch.setattr(mcp_server, "_target_app", lambda kind: stub)
    monkeypatch.setattr(mcp_write_log, "reserve", log.reserve)
    monkeypatch.setattr(mcp_write_log, "complete", log.complete)
    app = FastAPI()
    app.include_router(mcp_server.router)
    c = TestClient(app)
    c.calls, c.log, c.state = calls, log, state
    return c


def _serie_args(**kw):
    return {"session_id": 10, "exercise_id": 5, "reps": 10, "weight_kg": 42.5, "rpe": 8, "idempotency_key": KEY, **kw}


def test_token_read_ve_so_a_leitura(ctx):
    assert READ <= tool_names(ctx, RAW_R) and not tool_names(ctx, RAW_R) & WRITE
    assert READ | WRITE <= tool_names(ctx, RAW_W)
    r = call(ctx, "registrar_serie", _serie_args(), RAW_R)["result"]
    assert dados(r)["status"] == 403 and ctx.calls == []


def test_sessao_treino_traz_a_versao_de_cada_serie(ctx):
    r = call(ctx, "sessao_treino", {"session_id": 10}, RAW_R)["result"]
    serie = dados(r)["exercises"][0]["sets"][0]
    assert serie.pop("version") == mcp_write_log.request_hash(serie) == mcp_write_log.request_hash(SERIE)
    assert dados(call(ctx, "treino_ativo", {}, RAW_R)["result"]) == {"session": None}


def test_replay_nao_chama_a_rota_de_novo(ctx):
    primeira = call(ctx, "registrar_serie", _serie_args())["result"]
    assert primeira == call(ctx, "registrar_serie", _serie_args())["result"] and primeira["isError"] is False
    assert len(writes(ctx)) == 1


def test_sessao_ativa_impede_iniciar_sem_post(ctx):
    ctx.state["ativa"] = {"id": 33, "name": "Peito"}
    r = call(ctx, "iniciar_treino", {"name": "Costas", "idempotency_key": KEY})["result"]
    sc = dados(r)
    assert sc["status"] == 409 and sc["motivo"] == "sessao_ativa" and sc["atual"]["id"] == 33
    assert "version" not in sc
    assert writes(ctx) == [] and ctx.log.completed[0][1] == 409


def test_sem_sessao_ativa_inicia_com_o_corpo_validado(ctx):
    r = call(ctx, "iniciar_treino", {"name": "Costas", "deload": False, "idempotency_key": KEY})["result"]
    assert r["isError"] is False
    assert writes(ctx) == [("POST", "/workout-sessions/start", {"name": "Costas", "deload": False})]


def test_iniciar_sem_name_envia_nome_padrao_mcp(ctx):
    assert call(ctx, "iniciar_treino", {"idempotency_key": KEY})["result"]["isError"] is False
    assert writes(ctx) == [("POST", "/workout-sessions/start", {"name": "Treino (MCP)"})]


def test_client_key_derivado_e_estavel_e_valido(ctx):
    record = RECORDS[RAW_W]
    ck = mcp_server._client_key(record, KEY)
    assert ck == mcp_server._client_key(record, KEY) != mcp_server._client_key(record, "outra-chave-01")
    assert ck != mcp_server._client_key(RECORDS[RAW_R], KEY)  # outro token, outra chave
    assert ck.startswith("mcp:") and len(ck) <= CLIENT_KEY_MAX_LENGTH and re.fullmatch(CLIENT_KEY_PATTERN, ck)
    call(ctx, "adicionar_exercicio", {"session_id": 10, "original_name": "Supino", "idempotency_key": KEY})
    call(ctx, "registrar_serie", _serie_args(idempotency_key="outra-chave-01"))
    ck2 = mcp_server._client_key(record, "outra-chave-01")
    assert [c[2]["client_key"] for c in writes(ctx)] == [ck, ck2]
    assert writes(ctx)[1][2] == {"reps": 10, "weight_kg": 42.5, "rpe": 8, "client_key": ck2}


def test_campo_desconhecido_da_422_sem_reserva(ctx):
    for nome, args in (
        ("registrar_serie", _serie_args(client_key="x")),
        ("corrigir_serie", {**_serie_args(), "set_number": 1, "expected_version": "v", "set_type": "drop"}),
        ("iniciar_treino", {"source_name": "x", "idempotency_key": KEY}),
    ):
        assert dados(call(ctx, nome, args)["result"])["status"] == 422, nome
    assert ctx.calls == [] and ctx.log.rows == {}


def _corrigir(version, set_number=1):
    return {"session_id": 10, "exercise_id": 5, "set_number": set_number, "expected_version": version, "reps": 9,
            "idempotency_key": KEY}


def test_corrigir_serie_com_versao_divergente_da_409_sem_patch(ctx):
    r = dados(call(ctx, "corrigir_serie", _corrigir("0" * 64))["result"])
    assert r["status"] == 409 and r["motivo"] == "conflito_versao"
    assert r["atual"]["reps"] == 10 and r["version"] == mcp_write_log.request_hash(SERIE)
    assert writes(ctx) == []


def test_corrigir_serie_com_versao_certa_faz_o_patch(ctx):
    version = dados(call(ctx, "sessao_treino", {"session_id": 10})["result"])["exercises"][0]["sets"][0]["version"]
    assert call(ctx, "corrigir_serie", _corrigir(version))["result"]["isError"] is False
    assert writes(ctx) == [("PATCH", "/workout-sessions/10/exercises/5/sets/1", {"reps": 9})]


def test_corrigir_serie_inexistente_da_404(ctx):
    r = dados(call(ctx, "corrigir_serie", _corrigir("v", set_number=7))["result"])
    assert r["status"] == 404 and writes(ctx) == []


def test_finalizar_repassa_already_finished(ctx):
    r = call(ctx, "finalizar_treino", {"session_id": 10, "duration_seconds": 3600, "idempotency_key": KEY})["result"]
    assert dados(r)["already_finished"] is True
    assert writes(ctx) == [("POST", "/workout-sessions/10/finish", {"duration_seconds": 3600})]


def test_nenhuma_ferramenta_de_exclusao():
    for tool in mcp_server.all_tools():
        if tool.name == "desassociar_equipamento_academia":  # #746: desativacao reversivel
            continue
        assert tool.method != "DELETE", tool.name
        assert not any(p in tool.name for p in ("excluir", "apagar", "remover", "deletar", "cancelar")), tool.name


def test_ferramentas_de_treino_conferem_com_o_openapi_do_app_real():
    from app import main

    spec = main.app.openapi()
    schemas = spec["components"]["schemas"]
    for tool in mcp_server.all_tools():
        if tool.name not in READ | WRITE:
            continue
        op = spec["paths"].get(tool.path, {}).get(tool.method.lower())
        assert op is not None, f"{tool.name}: {tool.method} {tool.path} não existe"
        assert {p.name for p in tool.params if p.in_path} == {p["name"] for p in op.get("parameters", []) if p["in"] == "path"}
        if not tool.write:
            continue
        corpo = schemas[op["requestBody"]["content"]["application/json"]["schema"]["$ref"].rsplit("/", 1)[1]]
        enviados = {p.name for p in tool.params if p.in_body}
        if tool.name in mcp_server._CLIENT_KEY_TOOLS:
            enviados.add("client_key")
        assert enviados <= set(corpo["properties"]), f"{tool.name}: {enviados - set(corpo['properties'])}"
        assert set(corpo.get("required", [])) <= {p.name for p in tool.params if p.in_body and p.required}, tool.name


def test_registrar_serie_ponta_a_ponta_contra_o_app_real_com_rbac_real(monkeypatch):
    from app import main
    from app.access import service as access_service
    from tests.unit.test_catalogos_exercicios_permissoes_rbac import FakePermissoes
    from tests.unit.test_client_key_sessao_idempotente import FakeSessionDB, _install

    fake = _install(monkeypatch, FakeSessionDB())
    exercise_id = fake.add_exercise()
    perms = FakePermissoes()
    perms.por_usuario[1] = FakePermissoes._sint([("treino.modo_treino", "ver"), ("treino.modo_treino", "editar")])
    perms.por_usuario[2] = FakePermissoes._sint([("treino.modo_treino", "ver")])
    log = FakeLog()
    monkeypatch.setattr(access_service, "_db", perms)
    monkeypatch.setattr(mcp_write_log, "reserve", log.reserve)
    monkeypatch.setattr(mcp_write_log, "complete", log.complete)
    monkeypatch.setitem(RECORDS, "mfp_so-ver", McpTokenRecord(3, 2, "regular", "write", ("treino",), ("treino_ao_vivo", "exercicios")))
    monkeypatch.setattr(mcp_server, "resolve_mcp_token", lambda raw: RECORDS.get(raw))
    monkeypatch.setattr(mcp_server, "_target_app", lambda kind: main.app)
    mcp = FastAPI()
    mcp.include_router(mcp_server.router)
    c = TestClient(mcp)

    ok = call(c, "registrar_serie", _serie_args(exercise_id=exercise_id))["result"]
    assert ok["isError"] is False, ok
    assert [s["client_key"] for s in fake.sets] == [mcp_server._client_key(RECORDS[RAW_W], KEY)]

    negado = call(c, "registrar_serie", _serie_args(exercise_id=exercise_id), "mfp_so-ver")["result"]
    assert negado["isError"] and dados(negado)["category"] == "permissao"
    assert len(fake.sets) == 1


def test_tools_list_da_escrita_de_treino_exige_chave(ctx):
    ferramentas = {t["name"]: t for t in rpc(ctx, "tools/list").json()["result"]["tools"]}
    schema = ferramentas["corrigir_serie"]["inputSchema"]
    assert schema["additionalProperties"] is False and {"idempotency_key", "expected_version"} <= set(schema["required"])
