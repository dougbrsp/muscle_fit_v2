"""Servidor MCP, lote 2 (#417): ferramentas de escrita, idempotência, precondição de versão e marca de escrita."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import date, datetime

import pytest
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient

from app import mcp_compact, mcp_server, mcp_write_log, security
from app.mcp_tokens import McpTokenRecord
from app.security import Identity, get_current_identity

def dados(result: dict) -> dict:
    """Escrita e erro: dois canais (texto JSON compacto == structuredContent); leitura: só texto, forma compacta (#431)."""
    if result["isError"]:
        return result["structuredContent"]
    if "structuredContent" in result:
        assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
        return result["structuredContent"]
    return mcp_compact.expand(json.loads(result["content"][0]["text"]))


RAW_W = "mfp_escrita"
RAW_R = "mfp_leitura"
RAW_W_NUT = "mfp_escrita-so-nutricao"
RECORDS = {
    RAW_W: McpTokenRecord(1, 7, "regular", "write", ("nutricao", "evolucao"), ("nutricao", "evolucao")),
    RAW_R: McpTokenRecord(2, 7, "regular", "read", ("nutricao", "evolucao")),
    RAW_W_NUT: McpTokenRecord(3, 7, "regular", "write", ("nutricao",), ("nutricao",)),
}
WRITE_TOOLS = {
    "registrar_refeicao", "corrigir_refeicao", "registrar_medida", "corrigir_medida",
    "registrar_composicao", "registrar_checkin_diario", "corrigir_composicao", "corrigir_checkin_diario",
    "registrar_sono", "corrigir_sono", "registrar_passos",
}
EVOLUCAO = ("/body-measurements", "/body-composition", "/daily-checkins", "/sleep-metrics")
KEY = "chave-0001"
MEDIDA = {"local_date": "2026-12-01", "site": "waist", "value_cm": 80.5}
UPDATED = "2026-12-01T10:00:00"


class FakeLog:
    """`mcp_write_log` em memória com a mesma semântica de reserve/complete."""

    def __init__(self):
        self.rows: dict[tuple[int, str], dict] = {}
        self.completed: list[tuple[int, int, str]] = []
        self.forced = None

    def reserve(self, token_id, user_id, target_user_id, tool, key, req_hash):
        if self.forced is not None:
            return self.forced
        row = self.rows.get((token_id, key))
        if row is None:
            row = {"id": len(self.rows) + 1, "hash": req_hash, "status": "pending", "http": None, "body": None}
            self.rows[(token_id, key)] = row
            return mcp_write_log.Novo(row["id"])
        if row["hash"] != req_hash:
            return mcp_write_log.Conflito("argumentos_diferentes")
        if row["status"] != "done":
            return mcp_write_log.Conflito("em_andamento")
        return mcp_write_log.Replay(row["http"], row["body"])

    def complete(self, log_id, http_status, body, target_user_id=None):
        self.completed.append((log_id, http_status, body, target_user_id))
        row = next(r for r in self.rows.values() if r["id"] == log_id)
        row.update(status="done", http=http_status, body=body)


def _stub_app(calls: list, rows: dict | None = None) -> FastAPI:
    app = FastAPI()
    rows = rows if rows is not None else {base: [] for base in EVOLUCAO}

    def ident(identity: Identity = Depends(get_current_identity)) -> Identity:
        return identity

    def recurso(base: str) -> None:
        @app.get(base)
        def listar(
            limit: int = 200, date_from: str | None = None, date_to: str | None = None, site: str | None = None,
            days: int | None = None, identity: Identity = Depends(ident),
        ):
            calls.append(("GET", base, {"limit": limit, "date_from": date_from, "date_to": date_to, "site": site, "days": days}))
            return {"items": [r for r in rows[base] if site is None or r.get("site") == site]}

        @app.get(base + "/{entry_id}")
        def obter(entry_id: int, identity: Identity = Depends(ident)):
            calls.append(("GET", f"{base}/{entry_id}", None))
            row = next((r for r in rows[base] if r["id"] == entry_id), None)
            if row is None:
                raise HTTPException(status_code=404, detail="Registro não encontrado.")
            return row

        @app.put(base + "/{entry_id}")
        async def corrigir(entry_id: int, payload: dict, identity: Identity = Depends(ident)):
            calls.append(("PUT", f"{base}/{entry_id}", payload))
            return {"status": "ok", "id": entry_id}

        if base != "/body-measurements":  # o POST de medida tem stub proprio abaixo

            @app.post(base)
            async def criar(payload: dict, identity: Identity = Depends(ident)):
                calls.append(("POST", base, payload))
                return {"status": "ok"}

    for base in EVOLUCAO:
        recurso(base)

    @app.post("/body-measurements")
    async def medida(payload: dict, identity: Identity = Depends(ident)):
        calls.append(("POST", "/body-measurements", payload))
        if payload.get("notes") == "explode":
            raise RuntimeError("falha interna")
        return {"status": "created", "item": {"id": 5, **payload}, "user": identity.user_id}

    @app.post("/nutrition/meals")
    async def refeicao(payload: dict, identity: Identity = Depends(ident)):
        calls.append(("POST", "/nutrition/meals", payload))
        if payload.get("notes") == "lento":
            await asyncio.sleep(2)
        return {"id": 9, "user_id": 11}

    @app.get("/nutrition/days/{local_date}")
    def dia(local_date: str, user_id: int | None = None, identity: Identity = Depends(ident)):
        calls.append(("GET", f"/nutrition/days/{local_date}", {"user_id": user_id}))
        return {"meals": [{"id": 9, "updated_at": UPDATED}]}

    @app.put("/nutrition/meals/{meal_id}")
    async def corrige(meal_id: int, payload: dict, identity: Identity = Depends(ident)):
        calls.append(("PUT", f"/nutrition/meals/{meal_id}", payload))
        return {"id": meal_id}

    return app


@pytest.fixture
def ctx(monkeypatch):
    calls: list = []
    log = FakeLog()
    rows = {base: [] for base in EVOLUCAO}
    stub = _stub_app(calls, rows)
    monkeypatch.setattr(mcp_server, "resolve_mcp_token", lambda raw: RECORDS.get(raw))
    monkeypatch.setattr(mcp_server, "_target_app", lambda kind: stub)
    monkeypatch.setattr(mcp_write_log, "reserve", log.reserve)
    monkeypatch.setattr(mcp_write_log, "complete", log.complete)
    app = FastAPI()
    app.include_router(mcp_server.router)
    c = TestClient(app)
    c.calls, c.log, c.stub, c.rows = calls, log, stub, rows
    return c


def writes(client):
    return [c for c in client.calls if c[0] != "GET"]


def rpc(client, method, params=None, token=RAW_W):
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
    return client.post("/mcp", json=body, headers={"Authorization": f"Bearer {token}"})


def call(client, name, arguments, token=RAW_W):
    return rpc(client, "tools/call", {"name": name, "arguments": arguments}, token).json()


def tool_names(client, token):
    return {t["name"] for t in rpc(client, "tools/list", token=token).json()["result"]["tools"]}


def test_token_read_nao_ve_nem_executa_escrita(ctx):
    assert not tool_names(ctx, RAW_R) & WRITE_TOOLS
    assert "buscar_alimentos" in tool_names(ctx, RAW_R)
    r = call(ctx, "registrar_medida", {**MEDIDA, "idempotency_key": KEY}, RAW_R)["result"]
    assert r["isError"] and dados(r)["status"] == 403 and "só leitura" in dados(r)["detail"]
    assert ctx.calls == [] and ctx.log.rows == {}


def test_token_write_sem_o_dominio_nao_ve(ctx):
    nomes = tool_names(ctx, RAW_W_NUT)
    assert {"registrar_refeicao", "corrigir_refeicao"} <= nomes and not nomes & {"registrar_medida", "corrigir_medida"}
    assert "error" in call(ctx, "registrar_medida", {**MEDIDA, "idempotency_key": KEY}, RAW_W_NUT)
    ferramentas = {t["name"]: t for t in rpc(ctx, "tools/list").json()["result"]["tools"]}
    schema = ferramentas["registrar_medida"]["inputSchema"]
    assert schema["additionalProperties"] is False and "idempotency_key" in schema["required"]
    assert ferramentas["registrar_medida"]["annotations"]["readOnlyHint"] is False


def test_replay_nao_chama_a_rota_de_novo(ctx):
    primeira = call(ctx, "registrar_medida", {**MEDIDA, "idempotency_key": KEY})["result"]
    segunda = call(ctx, "registrar_medida", {**MEDIDA, "idempotency_key": KEY})["result"]
    assert primeira["isError"] is False and segunda == primeira
    for r in (primeira, segunda):  # escrita e replay mantêm os dois canais
        assert "structuredContent" in r
        assert json.loads(r["content"][0]["text"]) == r["structuredContent"]
    assert len(writes(ctx)) == 1 and ctx.log.completed[0][1] == 200


def test_mesma_chave_com_argumentos_diferentes_da_409(ctx):
    call(ctx, "registrar_medida", {**MEDIDA, "idempotency_key": KEY})
    r = call(ctx, "registrar_medida", {**MEDIDA, "value_cm": 81, "idempotency_key": KEY})["result"]
    assert dados(r)["status"] == 409 and dados(r)["motivo"] == "argumentos_diferentes"
    # Mesma chave em outra ferramenta com argumentos que coincidem: o nome entra no hash.
    r = call(ctx, "registrar_checkin_diario", {"local_date": "2026-12-01", "idempotency_key": "chave-0002", "notes": "a"})
    r = call(ctx, "registrar_composicao", {"local_date": "2026-12-01", "idempotency_key": "chave-0002", "weight_kg": 80})
    assert dados(r["result"])["motivo"] == "argumentos_diferentes"
    assert [c[1] for c in writes(ctx)] == ["/body-measurements", "/daily-checkins"]


def test_em_andamento_da_409_sem_despacho(ctx):
    ctx.log.forced = mcp_write_log.Conflito("em_andamento")
    r = call(ctx, "registrar_medida", {**MEDIDA, "idempotency_key": KEY})["result"]
    assert dados(r)["status"] == 409 and dados(r)["motivo"] == "em_andamento"
    assert ctx.calls == []


def test_excecao_na_rota_completa_com_500(ctx):
    r = call(ctx, "registrar_medida", {**MEDIDA, "notes": "explode", "idempotency_key": KEY})["result"]
    assert dados(r)["status"] == 500
    assert [c[1] for c in ctx.log.completed] == [500]


def test_chave_invalida_ou_campo_desconhecido_viram_422_sem_reserva(ctx):
    for args in (
        MEDIDA,
        {**MEDIDA, "idempotency_key": "curta"},
        {**MEDIDA, "idempotency_key": KEY, "user_id": 3},
        {"local_date": "2026-12-01", "meal_slot": "lunch", "items": [{"food_id": 1, "extra": 1}], "idempotency_key": KEY},
        {"local_date": "2026-12-01", "meal_slot": "lunch", "items": [{"quick_entry": {"name": "x", "x": 1}}], "idempotency_key": KEY},
    ):
        nome = "registrar_refeicao" if "items" in args else "registrar_medida"
        assert dados(call(ctx, nome, args)["result"])["status"] == 422, args
    assert ctx.calls == [] and ctx.log.rows == {}


def test_registrar_refeicao_monta_o_corpo_so_com_argumentos_validados(ctx):
    itens = [{"food_id": 3, "quantity": 150, "unit": "g"}, {"quick_entry": {"name": "Pão", "energy_kcal": 120.5, "protein_g": 4}}]
    args = {"local_date": "2026-12-01", "meal_slot": "lunch", "items": itens, "user_id": 7, "idempotency_key": KEY}
    assert call(ctx, "registrar_refeicao", args)["result"]["isError"] is False
    assert ctx.calls == [("POST", "/nutrition/meals", {"local_date": "2026-12-01", "meal_slot": "lunch", "items": itens, "user_id": 7})]


def _corrigir(expected):
    return {
        "meal_id": 9, "expected_updated_at": expected, "user_id": 7, "local_date": "2026-12-01",
        "meal_slot": "lunch", "items": [{"id": 1}], "idempotency_key": KEY,
    }


def test_corrigir_refeicao_com_versao_divergente_da_409_sem_put(ctx):
    r = call(ctx, "corrigir_refeicao", _corrigir("2026-11-30T09:00:00"))["result"]
    assert dados(r)["status"] == 409 and dados(r)["motivo"] == "conflito_versao"
    assert [c[0] for c in ctx.calls] == ["GET"] and ctx.calls[0][2] == {"user_id": 7}
    assert ctx.log.completed[0][1] == 409  # o 409 da precondicao tambem completa a reserva


def test_corrigir_refeicao_com_versao_igual_faz_o_put_sem_campos_locais(ctx):
    assert call(ctx, "corrigir_refeicao", _corrigir(UPDATED))["result"]["isError"] is False
    assert ctx.calls[1] == ("PUT", "/nutrition/meals/9", {"local_date": "2026-12-01", "meal_slot": "lunch", "items": [{"id": 1}]})


def test_log_marca_escrita_e_prefixo_da_chave_sem_conteudo(ctx, caplog):
    with caplog.at_level(logging.INFO, logger="musclefit.events"):
        call(ctx, "registrar_medida", {**MEDIDA, "notes": "segredo", "idempotency_key": "abcdefgh-123456"})
    linha = next(r.getMessage() for r in caplog.records if mcp_server.MCP_EVENT_TOOL_CALL in r.getMessage())
    evento = json.loads(linha)
    assert evento["write"] is True and evento["idempotency_key_prefix"] == "abcdefgh"
    assert "segredo" not in linha and "abcdefgh-123456" not in linha and RAW_W not in linha


def test_nenhuma_ferramenta_de_exclusao():
    for tool in mcp_server.all_tools():
        if tool.name == "desassociar_equipamento_academia":  # #746: desativacao reversivel
            continue
        assert tool.method in ("GET", "POST", "PUT", "PATCH"), tool.name
        assert not any(p in tool.name for p in ("excluir", "apagar", "remover", "deletar", "publicar", "aceitar"))


def test_requisicao_interna_nao_get_sem_marca_de_escrita_e_negada():
    stub = _stub_app([])

    def chamar(method, path, body=b""):
        return asyncio.run(mcp_server._asgi_request(stub, method, path, "", marker, body))[0]

    corpo = json.dumps(MEDIDA).encode()
    with security.mcp_internal_identity(7, "regular") as marker:
        assert chamar("GET", "/nutrition/days/2026-12-01") == 200  # o setup autentica
        assert chamar("POST", "/body-measurements", corpo) == 403
    with security.mcp_internal_identity(7, "regular", write=True) as marker:
        assert chamar("POST", "/body-measurements", corpo) == 200


def test_ferramentas_de_escrita_conferem_com_o_openapi_do_app_real():
    from app import main

    spec = main.app.openapi()
    schemas = spec["components"]["schemas"]

    def resolve(s):
        for alt in s.get("anyOf", []):
            if "$ref" in alt:
                s = alt
        return schemas[s["$ref"].rsplit("/", 1)[1]] if "$ref" in s else s

    for tool in mcp_server.all_tools():
        if not tool.write:
            continue
        if tool.name == "desassociar_equipamento_academia":  # #746: o link_id e resolvido pelo servidor
            assert "delete" in spec["paths"][tool.path + "/{link_id}"] and not [p for p in tool.params if p.in_body]
            continue
        if any(p.kind == "json" for p in tool.params):
            continue  # corpo inteiro = model_json_schema() da rota: conferido em test_mcp_exercise_tools.py
        op = spec["paths"].get(tool.path, {}).get(tool.method.lower())
        assert op is not None, f"{tool.name}: {tool.method} {tool.path} não existe"
        path_params = {p["name"] for p in op.get("parameters", []) if p["in"] == "path"}
        if "requestBody" not in op:  # rota sem corpo (ex.: duplicar_receita): nada vai no corpo, só no path
            assert not [p for p in tool.params if p.in_body], tool.name
            assert {p.name for p in tool.params if p.in_path} == path_params, tool.name
            continue
        corpo = resolve(op["requestBody"]["content"]["application/json"]["schema"])
        if "properties" not in corpo:
            continue  # rota com corpo Dict livre (manutenção do catálogo, #453): conferido em test_mcp_exercise_tools.py
        enviados = {p.name for p in tool.params if p.in_body}
        assert enviados <= set(corpo["properties"]), f"{tool.name}: {enviados - set(corpo['properties'])}"
        assert set(corpo.get("required", [])) <= {p.name for p in tool.params if p.in_body and p.required}, tool.name
        assert {p.name for p in tool.params if p.in_path} == path_params, tool.name
        if "items" in enviados:
            item = resolve(corpo["properties"]["items"]["items"])
            assert {p.name for p in mcp_server._ITEM_PARAMS} <= set(item["properties"])
            quick = resolve(item["properties"]["quick_entry"])
            assert {p.name for p in mcp_server._QUICK_PARAMS} <= set(quick["properties"])


def test_registrar_medida_ponta_a_ponta_contra_o_app_real_com_rbac_real(monkeypatch):
    from app import body_measurements, main
    from app.access import service as access_service
    from tests.unit.test_catalogos_exercicios_permissoes_rbac import FakePermissoes, _Conn

    row = {
        "id": 5, "local_date": date(2026, 12, 1), "site": MEDIDA["site"], "value_cm": 80.5, "protocol_ok": 1,
        "notes": None, "source": "manual", "created_at": datetime(2026, 12, 1), "updated_at": datetime(2026, 12, 1),
    }
    lidas = iter([None, row])
    gravados: list = []
    perms = FakePermissoes()
    perms.por_usuario[9] = FakePermissoes._sint([("corpo.indicadores", "ver")])
    log = FakeLog()
    monkeypatch.setattr(access_service, "_db", perms)
    monkeypatch.setattr(body_measurements, "_connect", lambda: _Conn(gravados))
    monkeypatch.setattr(body_measurements, "has_body_measurements_table", lambda cur: True)
    monkeypatch.setattr(body_measurements, "_fetch_by_key", lambda *a: next(lidas))
    monkeypatch.setattr(mcp_write_log, "reserve", log.reserve)
    monkeypatch.setattr(mcp_write_log, "complete", log.complete)
    monkeypatch.setitem(RECORDS, "mfp_sem-editar", McpTokenRecord(4, 9, "regular", "write", ("evolucao",), ("evolucao",)))
    monkeypatch.setattr(mcp_server, "resolve_mcp_token", lambda raw: RECORDS.get(raw))
    monkeypatch.setattr(mcp_server, "_target_app", lambda kind: main.app)
    mcp = FastAPI()
    mcp.include_router(mcp_server.router)
    c = TestClient(mcp)

    ok = call(c, "registrar_medida", {**MEDIDA, "idempotency_key": KEY})["result"]
    assert ok["isError"] is False, ok
    assert dados(ok)["status"] == "created" and dados(ok)["item"]["id"] == 5
    assert any("INSERT INTO" in sql for sql in gravados)

    negado = call(c, "registrar_medida", {**MEDIDA, "idempotency_key": KEY}, "mfp_sem-editar")["result"]
    assert negado["isError"] and dados(negado)["category"] == "permissao"
    assert len([s for s in gravados if "INSERT INTO" in s]) == 1


MEDIDA_ROW = {"id": 5, "local_date": "2026-12-01", "site": "waist", "value_cm": 79.0, "updated_at": UPDATED}
COMP_ROW = {"id": 6, "local_date": "2026-12-01", "weight_kg": 80.1}  # sem updated_at
CHECKIN_ROW = {"id": 8, "local_date": "2026-12-01", "energy": 3, "notes": None, "updated_at": UPDATED}
SLEEP_ROW = {"id": 9, "local_date": "2026-12-01", "duration_hours": 7.5, "notes": None, "updated_at": UPDATED}
CASOS_REGISTRO = (
    ("registrar_sono", "/sleep-metrics", SLEEP_ROW, {"local_date": "2026-12-01", "duration_hours": 8}),
    ("registrar_medida", "/body-measurements", MEDIDA_ROW, MEDIDA),
    ("registrar_composicao", "/body-composition", COMP_ROW, {"local_date": "2026-12-01", "weight_kg": 81}),
    ("registrar_checkin_diario", "/daily-checkins", CHECKIN_ROW, {"local_date": "2026-12-01", "energy": 4}),
)
CASOS_CORRECAO = (
    ("corrigir_sono", "/sleep-metrics", SLEEP_ROW, {"duration_hours": 6.5}),
    ("corrigir_medida", "/body-measurements", MEDIDA_ROW, {"value_cm": 80}),
    ("corrigir_composicao", "/body-composition", COMP_ROW, {"weight_kg": 80.5}),
    ("corrigir_checkin_diario", "/daily-checkins", CHECKIN_ROW, {"energy": 5}),
)


@pytest.mark.parametrize("nome, base, row, args", CASOS_REGISTRO)
def test_registrar_com_registro_do_dia_da_409_ja_existe_sem_post(ctx, nome, base, row, args):
    ctx.rows[base].append(row)
    r = call(ctx, nome, {**args, "idempotency_key": KEY})["result"]
    sc = dados(r)
    assert r["isError"] and sc["status"] == 409 and sc["motivo"] == "ja_existe"
    assert sc["atual"] == row and sc["version"] == (row.get("updated_at") or mcp_write_log.request_hash(row))
    assert sc["version"] in r["content"][0]["text"]
    assert writes(ctx) == [] and ctx.log.completed[0][1] == 409
    if nome == "registrar_medida":
        assert ctx.calls[0][2]["site"] == "waist" and ctx.calls[0][2]["date_from"] == "2026-12-01"


@pytest.mark.parametrize("nome, base, row, args", CASOS_REGISTRO)
def test_registrar_sem_registro_do_dia_faz_o_post(ctx, nome, base, row, args):
    ctx.rows[base].append({**row, "local_date": "2026-11-30"})  # outro dia nao bloqueia
    sc = dados(call(ctx, nome, {**args, "idempotency_key": KEY})["result"])
    assert sc.get("motivo") != "ja_existe" and ctx.calls[0][:2] == ("GET", base)
    assert [c[:2] for c in writes(ctx)] == [("POST", base)]


@pytest.mark.parametrize("nome, base, row, args", CASOS_CORRECAO)
def test_corrigir_com_versao_divergente_da_409_sem_put(ctx, nome, base, row, args):
    ctx.rows[base].append(row)
    r = call(ctx, nome, {"entry_id": row["id"], "expected_version": "velha", **args, "idempotency_key": KEY})["result"]
    sc = dados(r)
    assert sc["status"] == 409 and sc["motivo"] == "conflito_versao" and sc["atual"] == row
    assert writes(ctx) == []


@pytest.mark.parametrize("nome, base, row, args", CASOS_CORRECAO)
def test_corrigir_com_versao_certa_faz_o_put_sem_campo_local(ctx, nome, base, row, args):
    ctx.rows[base].append(row)
    versao = row.get("updated_at") or mcp_write_log.request_hash(row)
    r = call(ctx, nome, {"entry_id": row["id"], "expected_version": versao, **args, "idempotency_key": KEY})["result"]
    assert r["isError"] is False, r
    assert writes(ctx) == [("PUT", f"{base}/{row['id']}", args)]


def test_corrigir_sem_versao_da_422_sem_reserva(ctx):
    r = call(ctx, "corrigir_medida", {"entry_id": 5, "value_cm": 80, "idempotency_key": KEY})["result"]
    assert dados(r)["status"] == 422 and ctx.calls == [] and ctx.log.rows == {}


def test_timeout_da_504_e_completa_com_504(ctx, monkeypatch):
    monkeypatch.setattr(mcp_server, "DISPATCH_TIMEOUT_SECONDS", 0.05)
    args = {"local_date": "2026-12-01", "meal_slot": "lunch", "items": [{"food_id": 1}], "notes": "lento"}
    r = call(ctx, "registrar_refeicao", {**args, "idempotency_key": KEY})["result"]
    assert dados(r)["status"] == 504
    assert [c[1] for c in ctx.log.completed] == [504]


def test_resultado_desconhecido_da_409_com_instrucao_de_ler_antes(ctx):
    ctx.log.forced = mcp_write_log.Conflito("resultado_desconhecido")
    r = call(ctx, "registrar_medida", {**MEDIDA, "idempotency_key": KEY})["result"]
    sc = dados(r)
    assert sc["status"] == 409 and sc["motivo"] == "resultado_desconhecido" and "nutricao_dia" in sc["detail"]
    assert ctx.calls == []


def test_replay_sem_corpo_guardado(ctx):
    ctx.log.forced = mcp_write_log.Replay(200, None)
    r = call(ctx, "registrar_medida", {**MEDIDA, "idempotency_key": KEY})["result"]
    assert r["isError"] is False and "resposta não foi guardada" in r["content"][0]["text"]
    ctx.log.forced = mcp_write_log.Replay(422, None)
    assert call(ctx, "registrar_medida", {**MEDIDA, "idempotency_key": KEY})["result"]["isError"] is True
    assert ctx.calls == []


def test_complete_grava_o_dono_real_da_resposta_ou_o_do_argumento(ctx):
    itens = [{"food_id": 3, "quantity": 150, "unit": "g"}]
    call(ctx, "registrar_refeicao", {"local_date": "2026-12-01", "meal_slot": "lunch", "items": itens, "user_id": 7, "idempotency_key": KEY})
    call(ctx, "registrar_medida", {**MEDIDA, "idempotency_key": "chave-0002"})
    assert [c[3] for c in ctx.log.completed] == [11, None]


def test_items_da_refeicao_limitados_ao_teto_do_motor(ctx):
    from app.domain.nutrition import diary

    assert mcp_server.MAX_MEAL_ITEMS == diary.MEAL_MAX_ITEMS
    tool = next(t for t in rpc(ctx, "tools/list").json()["result"]["tools"] if t["name"] == "registrar_refeicao")
    assert tool["inputSchema"]["properties"]["items"]["maxItems"] == diary.MEAL_MAX_ITEMS
    itens = [{"food_id": 1}] * (diary.MEAL_MAX_ITEMS + 1)
    r = call(ctx, "registrar_refeicao", {"local_date": "2026-12-01", "meal_slot": "lunch", "items": itens, "idempotency_key": KEY})
    assert dados(r["result"])["status"] == 422 and ctx.log.rows == {}


def test_identidade_mcp_nao_passa_pelo_caminho_sem_request():
    with security.mcp_internal_identity(7, "regular", write=True) as marker:
        with pytest.raises(HTTPException) as exc:
            security.resolve_identity_from_credentials(marker)
    assert exc.value.status_code == 403


def _comp_args(**kw):
    return {"local_date": "2026-12-01", "weight_kg": 81, "idempotency_key": KEY, **kw}


def test_composicao_fronteira_da_janela(ctx):
    n = mcp_server._COMPOSITION_LIST_MAX
    linhas = [{"id": i, "local_date": f"2026-12-{(i % 20) + 10:02d}"} for i in range(1, n + 1)]  # mais antigo: 12-10
    ctx.rows["/body-composition"] += linhas
    # dia pedido mais antigo que o mais antigo listado (12-09 < 12-10): pode estar fora da janela -> bloqueia
    sc = dados(call(ctx, "registrar_composicao", _comp_args(local_date="2026-12-09"))["result"])
    assert sc["motivo"] == "nao_verificavel" and writes(ctx) == []
    # dia pedido igual ao mais antigo e ausente do filtro de chaves nao existe aqui: usa 12-10 presente -> ja_existe
    sc = dados(call(ctx, "registrar_composicao", _comp_args(local_date="2026-12-10", idempotency_key="chave-0010"))["result"])
    assert sc["motivo"] == "ja_existe"
    # lista com menos de 500: a janela cobre tudo, o dia ausente grava
    ctx.rows["/body-composition"][:] = linhas[: n - 1]
    r = call(ctx, "registrar_composicao", _comp_args(local_date="2026-12-09", idempotency_key="chave-0011"))["result"]
    assert r["isError"] is False and [c[:2] for c in writes(ctx)] == [("POST", "/body-composition")]


def test_composicao_lista_cheia_com_dia_pedido_mais_novo_que_todos_grava(ctx):
    n = mcp_server._COMPOSITION_LIST_MAX
    ctx.rows["/body-composition"] += [{"id": i, "local_date": "2026-11-01"} for i in range(1, n + 1)]
    r = call(ctx, "registrar_composicao", _comp_args())["result"]
    assert r["isError"] is False and [c[:2] for c in writes(ctx)] == [("POST", "/body-composition")]


def test_corrigir_refeicao_repassa_o_eaten_at_atual(ctx):
    ctx.stub.router.routes[:] = [r for r in ctx.stub.router.routes if getattr(r, "path", "") != "/nutrition/days/{local_date}"]

    @ctx.stub.get("/nutrition/days/{local_date}")
    def dia_com_hora(local_date: str, user_id: int | None = None):
        return {"meals": [{"id": 9, "updated_at": UPDATED, "eaten_at": "12:30"}]}

    assert call(ctx, "corrigir_refeicao", _corrigir(UPDATED))["result"]["isError"] is False
    assert ctx.calls[-1][2]["eaten_at"] == "12:30"


def test_corrigir_composicao_para_dia_que_ja_tem_registro_da_409_sem_put(ctx):
    ctx.rows["/body-composition"] += [COMP_ROW, {"id": 7, "local_date": "2026-11-30", "weight_kg": 79}]
    versao = mcp_write_log.request_hash(ctx.rows["/body-composition"][1])
    args = {"entry_id": 7, "expected_version": versao, "local_date": "2026-12-01", "idempotency_key": KEY}
    sc = dados(call(ctx, "corrigir_composicao", args)["result"])
    assert sc["status"] == 409 and sc["motivo"] == "ja_existe" and sc["atual"]["id"] == 6 and writes(ctx) == []
    # dia livre: o PUT segue
    ok = call(ctx, "corrigir_composicao", {**args, "local_date": "2026-11-29", "idempotency_key": "chave-0020"})["result"]
    assert ok["isError"] is False and writes(ctx)[0][2] == {"local_date": "2026-11-29"}


def test_registrar_composicao_so_com_data_da_422_sem_reserva(ctx):
    for extra in ({}, {"notes": "so nota"}):
        r = call(ctx, "registrar_composicao", {"local_date": "2026-12-01", "idempotency_key": KEY, **extra})["result"]
        assert dados(r)["status"] == 422
    assert ctx.calls == [] and ctx.log.rows == {}


def test_checkin_aceita_e_encaminha_libido(ctx):
    schema = {t["name"]: t for t in rpc(ctx, "tools/list").json()["result"]["tools"]}
    for nome in ("registrar_checkin_diario", "corrigir_checkin_diario"):
        assert "libido" in schema[nome]["inputSchema"]["properties"]
    call(ctx, "registrar_checkin_diario", {"local_date": "2026-12-02", "libido": 4, "idempotency_key": KEY})
    assert [c[2]["libido"] for c in writes(ctx) if c[:2] == ("POST", "/daily-checkins")] == [4]
