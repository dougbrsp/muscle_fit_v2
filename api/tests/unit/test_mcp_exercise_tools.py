"""Servidor MCP, #453 parte 1: leituras do catálogo, prévia (dry_run fixado) e cadastro/duplicação de exercícios."""

from __future__ import annotations

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app import mcp_server, mcp_write_log
from app.exercise_catalog_admin import ExerciseDuplicateIn
from app.exercise_import import FREE_TEXT_FIELDS, ExerciseImportIn
from app.mcp_tokens import McpTokenRecord
from app.security import Identity, get_current_identity
from tests.unit.test_mcp_write_tools import FakeLog, call, dados, tool_names

RAW_W = "mfp_escrita-treino"
RAW_R = "mfp_leitura-treino"
RAW_NUT = "mfp_escrita-nutricao"
RECORDS = {
    RAW_W: McpTokenRecord(1, 7, "admin", "write", ("treino",), ("treino_ao_vivo", "exercicios")),
    RAW_R: McpTokenRecord(2, 7, "admin", "read", ("treino",)),
    RAW_NUT: McpTokenRecord(3, 7, "admin", "write", ("nutricao",), ("nutricao",)),
}
LEITURAS = {
    "buscar_exercicios_catalogo", "obter_exercicio_catalogo", "listar_grupos_musculares", "listar_equipamentos",
    "listar_tipos_equipamento", "listar_provedores_mapeamento", "sugestoes_campos_biomecanicos",
}
PREVIAS = {"previsualizar_cadastro_exercicio", "previsualizar_duplicacao_exercicio"}
ESCRITAS = {"cadastrar_exercicio", "duplicar_exercicio"}
DADOS = {"exercise": {"name": "Leg Press 40°", "trajectory": "linear"}, "aliases": ["leg 40"]}
KEY = "chave-0453"
CATALOGO = [
    {"id": i, "name": f"E{i}", "trajectory": t, "body_position": None, "description": "x" * 50}
    for i, t in enumerate(["linear", "arco", "linear", "linear", "arco", "circular"], start=1)
]


def _stub(calls: list) -> FastAPI:
    app = FastAPI()

    def ident(identity: Identity = Depends(get_current_identity)) -> Identity:
        return identity

    @app.post("/exercises/import")
    async def importar(payload: dict, dry_run: bool = False, identity: Identity = Depends(ident)):
        calls.append(("POST", "/exercises/import", dry_run, payload))
        if payload.get("exercise", {}).get("name") == "invalido":
            from fastapi.responses import JSONResponse

            return JSONResponse({"detail": "corrija", "pendencias": [{"campo": "x", "motivo": "y"}]}, status_code=422)
        return {"status": "previa"} if dry_run else {"status": "created", "id": 99}

    @app.post("/exercises/{exercise_id}/duplicate")
    async def duplicar(exercise_id: int, payload: dict, dry_run: bool = False, identity: Identity = Depends(ident)):
        calls.append(("POST", f"/exercises/{exercise_id}/duplicate", dry_run, payload))
        return {"status": "previa"} if dry_run else {"status": "created", "id": 100}

    @app.get("/exercises")
    def listar(active_only: bool = True, limit: int = 200, offset: int = 0, identity: Identity = Depends(ident)):
        calls.append(("GET", "/exercises", active_only, {"limit": limit, "offset": offset}))
        return {"limit": limit, "offset": offset, "total": len(CATALOGO), "items": CATALOGO[offset : offset + limit]}

    return app


@pytest.fixture
def ctx(monkeypatch):
    calls: list = []
    log = FakeLog()
    stub = _stub(calls)
    monkeypatch.setattr(mcp_server, "resolve_mcp_token", lambda raw: RECORDS.get(raw))
    monkeypatch.setattr(mcp_server, "_target_app", lambda kind: stub)
    monkeypatch.setattr(mcp_write_log, "reserve", log.reserve)
    monkeypatch.setattr(mcp_write_log, "complete", log.complete)
    app = FastAPI()
    app.include_router(mcp_server.router)
    c = TestClient(app)
    c.calls, c.log = calls, log
    return c


def _tool(name):
    return next(t for t in mcp_server.all_tools() if t.name == name)


def _sem_descricao(schema: dict) -> dict:
    return {k: v for k, v in schema.items() if k != "description"}


@pytest.mark.parametrize(
    "nome,modelo",
    [
        ("previsualizar_cadastro_exercicio", ExerciseImportIn),
        ("cadastrar_exercicio", ExerciseImportIn),
        ("previsualizar_duplicacao_exercicio", ExerciseDuplicateIn),
        ("duplicar_exercicio", ExerciseDuplicateIn),
    ],
)
def test_schema_do_mcp_e_o_model_json_schema_da_rota(nome, modelo):
    raiz = _tool(nome).input_schema()
    recebido = dict(raiz["properties"]["dados"])
    if "$defs" in raiz:
        recebido["$defs"] = raiz["$defs"]
    assert _sem_descricao(recebido) == _sem_descricao(modelo.model_json_schema())
    assert "$defs" not in raiz["properties"]["dados"]  # $ref '#/$defs/...' resolve na raiz


def test_cadastro_envia_o_json_como_corpo_inteiro_e_sem_dry_run(ctx):
    r = call(ctx, "cadastrar_exercicio", {"dados": DADOS, "idempotency_key": KEY}, RAW_W)["result"]
    assert not r["isError"] and dados(r)["id"] == 99
    assert ctx.calls == [("POST", "/exercises/import", False, DADOS)]


def test_previa_fixa_dry_run_no_servidor_sem_reserva_nem_chave(ctx):
    r = call(ctx, "previsualizar_cadastro_exercicio", {"dados": DADOS}, RAW_W)["result"]
    assert not r["isError"] and dados(r)["status"] == "previa"
    r = call(ctx, "previsualizar_duplicacao_exercicio", {"exercise_id": 5, "dados": {"name": "V"}}, RAW_W)["result"]
    assert not r["isError"]
    assert ctx.calls == [
        ("POST", "/exercises/import", True, DADOS),
        ("POST", "/exercises/5/duplicate", True, {"name": "V"}),
    ]
    assert ctx.log.rows == {} and ctx.log.completed == []


def test_cliente_nao_sobrescreve_dry_run(ctx):
    for nome in ("previsualizar_cadastro_exercicio", "cadastrar_exercicio"):
        args = {"dados": DADOS, "dry_run": False, "idempotency_key": KEY}
        r = call(ctx, nome, args if nome == "cadastrar_exercicio" else {"dados": DADOS, "dry_run": False}, RAW_W)
        assert r["result"]["isError"] and dados(r["result"])["category"] == "validacao", nome
    assert ctx.calls == [] and ctx.log.rows == {}


def test_dados_precisa_ser_objeto(ctx):
    r = call(ctx, "previsualizar_cadastro_exercicio", {"dados": [DADOS]}, RAW_W)["result"]
    assert r["isError"] and dados(r)["category"] == "validacao" and ctx.calls == []


def test_token_read_nao_ve_previa_nem_escrita_e_e_recusado(ctx):
    nomes = tool_names(ctx, RAW_R)
    assert LEITURAS <= nomes and not (PREVIAS | ESCRITAS) & nomes
    r = call(ctx, "previsualizar_cadastro_exercicio", {"dados": DADOS}, RAW_R)["result"]
    assert r["isError"] and dados(r)["status"] == 403 and ctx.calls == []
    assert LEITURAS | PREVIAS | ESCRITAS <= tool_names(ctx, RAW_W)


def test_ferramentas_do_catalogo_ficam_no_dominio_treino(ctx):
    assert not (LEITURAS | PREVIAS | ESCRITAS) & tool_names(ctx, RAW_NUT)
    for nome in LEITURAS | PREVIAS | ESCRITAS:
        assert _tool(nome).domain == "treino" and _tool(nome).app == "core", nome


def test_anotacoes_e_descricoes():
    for nome in PREVIAS:
        d = _tool(nome).descriptor()
        assert d["annotations"]["readOnlyHint"] is True and d["annotations"]["destructiveHint"] is False
        assert "idempotency_key" not in d["inputSchema"]["properties"]
    for nome, previa in (("cadastrar_exercicio", "previsualizar_cadastro_exercicio"),
                         ("duplicar_exercicio", "previsualizar_duplicacao_exercicio")):
        d = _tool(nome).descriptor()
        assert d["annotations"]["destructiveHint"] is True and "idempotency_key" in d["inputSchema"]["required"]
        assert previa in d["description"] and "aprovação explícita" in d["description"]
    assert f"até {mcp_server.SUGGESTION_MAX_VALUES} valores" in _tool("sugestoes_campos_biomecanicos").description


def test_pendencias_vao_para_structured_content(ctx):
    args = {"dados": {"exercise": {"name": "invalido"}}, "idempotency_key": KEY}
    r = call(ctx, "cadastrar_exercicio", args, RAW_W)["result"]
    assert r["isError"] and dados(r)["status"] == 422
    assert dados(r)["pendencias"] == [{"campo": "x", "motivo": "y"}]
    assert '"campo": "x"' in r["content"][0]["text"]


def test_mesma_chave_repete_o_resultado_sem_chamar_a_rota(ctx):
    args = {"exercise_id": 5, "dados": {"name": "V"}, "idempotency_key": KEY}
    primeira = call(ctx, "duplicar_exercicio", args, RAW_W)["result"]
    segunda = call(ctx, "duplicar_exercicio", args, RAW_W)["result"]
    assert primeira == segunda and dados(segunda)["id"] == 100
    assert len(ctx.calls) == 1
    outra = call(ctx, "duplicar_exercicio", {**args, "dados": {"name": "W"}}, RAW_W)["result"]
    assert dados(outra)["motivo"] == "argumentos_diferentes" and len(ctx.calls) == 1


def test_busca_traz_next_offset_a_partir_do_total(ctx):
    r = call(ctx, "buscar_exercicios_catalogo", {"limit": 4, "offset": 0}, RAW_R)["result"]
    assert dados(r)["next_offset"] == 4
    r = call(ctx, "buscar_exercicios_catalogo", {"limit": 4, "offset": 4}, RAW_R)["result"]
    assert dados(r)["next_offset"] is None


def test_sugestoes_paginam_e_devolvem_os_mais_usados_ate_o_teto(ctx, monkeypatch):
    monkeypatch.setattr(mcp_server, "_SUGGESTION_PAGE_SIZE", 4)
    monkeypatch.setattr(mcp_server, "SUGGESTION_MAX_VALUES", 2)
    r = call(ctx, "sugestoes_campos_biomecanicos", {}, RAW_R)["result"]
    assert not r["isError"]
    out = dados(r)
    assert set(out) == set(FREE_TEXT_FIELDS)
    assert out["trajectory"] == ["linear", "arco"] and out["body_position"] == []
    assert [(c[2], c[3]) for c in ctx.calls] == [(False, {"limit": 4, "offset": 0}), (False, {"limit": 4, "offset": 4})]
    assert "truncado" not in out


def test_sugestoes_param_no_teto_de_paginas_e_marcam_truncado(ctx, monkeypatch):
    monkeypatch.setattr(mcp_server, "_SUGGESTION_PAGE_SIZE", 4)
    monkeypatch.setattr(mcp_server, "SUGGESTION_MAX_PAGES", 1)
    r = call(ctx, "sugestoes_campos_biomecanicos", {}, RAW_R)["result"]
    assert not r["isError"]
    out = dados(r)
    assert out["truncado"] is True and set(out) == set(FREE_TEXT_FIELDS) | {"truncado"}
    assert [c[3] for c in ctx.calls] == [{"limit": 4, "offset": 0}]


def test_rotas_das_previas_e_escritas_existem_no_app_real_com_dry_run():
    from app import main

    paths = main.app.openapi()["paths"]
    for nome in PREVIAS | ESCRITAS:
        tool = _tool(nome)
        op = paths[tool.path]["post"]
        assert "dry_run" in {p["name"] for p in op.get("parameters", []) if p["in"] == "query"}, nome
        assert {p.name for p in tool.params if p.in_path} == {
            p["name"] for p in op.get("parameters", []) if p["in"] == "path"
        }, nome


# --- Etapa 3: manutencao (rotas existentes, sem alteracao) ---
# (ferramenta, argumentos, metodo, caminho concreto, template OpenAPI, corpo esperado)
MANUTENCAO = [
    ("editar_exercicio", {"exercise_id": 5, "name": "Leg Press 45°", "is_unilateral": True, "laboral_default_sets": 3},
     "PUT", "/exercises/5", "/exercises/{exercise_id}", {"name": "Leg Press 45°", "is_unilateral": True,
                                                         "laboral_default_sets": 3}),
    ("adicionar_alias", {"exercise_id": 5, "alias": "leg 45"},
     "POST", "/exercises/5/aliases", "/exercises/{exercise_id}/aliases", {"alias": "leg 45"}),
    ("adicionar_mapeamento_externo", {"exercise_id": 5, "provider": "amazfit", "external_name": "Leg Press"},
     "POST", "/exercises/5/external-mappings", "/exercises/{exercise_id}/external-mappings",
     {"provider": "amazfit", "external_name": "Leg Press"}),
    ("editar_mapeamento_externo", {"mapping_row_id": 8, "external_id": "lp-1", "notes": ""},
     "PUT", "/exercises/external-mappings/8", "/exercises/external-mappings/{mapping_row_id}",
     {"external_id": "lp-1", "notes": ""}),
    ("vincular_equipamento", {"exercise_id": 5, "equipment_id": 3, "notes": "banco 30°"},
     "POST", "/equipment-exercises", "/equipment-exercises", {"exercise_id": 5, "equipment_id": 3, "notes": "banco 30°"}),
    ("ajustar_vinculo_equipamento", {"link_id": 4, "load_convention": ""},
     "PUT", "/equipment-exercises/4", "/equipment-exercises/{link_id}", {"load_convention": ""}),  # vazio limpa
    ("ajustar_contribuicao",
     {"mapping_id": 5, "muscle_group_id": 2, "role": "PRIMARY", "stimulus_weight": 1.0, "fatigue_weight": 0.8},
     "PUT", "/muscle-contributions/5/2", "/muscle-contributions/{mapping_id}/{muscle_group_id}",
     {"role": "PRIMARY", "stimulus_weight": 1.0, "fatigue_weight": 0.8}),
]
MANUTENCOES = {m[0] for m in MANUTENCAO}


@pytest.fixture
def ctx_manut(monkeypatch):
    calls: list = []
    stub = FastAPI()

    @stub.api_route("/{caminho:path}", methods=["POST", "PUT"])
    async def qualquer(caminho: str, payload: dict, identity: Identity = Depends(get_current_identity)):
        calls.append((f"/{caminho}", payload))
        return {"status": "ok", "item": {"id": 1}}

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


@pytest.mark.parametrize("nome,args,metodo,caminho,_template,corpo", MANUTENCAO)
def test_manutencao_despacha_metodo_caminho_e_corpo(ctx_manut, nome, args, metodo, caminho, _template, corpo):
    assert _tool(nome).method == metodo
    r = call(ctx_manut, nome, {**args, "idempotency_key": KEY}, RAW_W)["result"]
    assert not r["isError"], r
    assert ctx_manut.calls == [(caminho, corpo)]


def test_manutencao_so_com_token_write_e_no_dominio_treino(ctx_manut):
    assert not MANUTENCOES & tool_names(ctx_manut, RAW_R)
    assert not MANUTENCOES & tool_names(ctx_manut, RAW_NUT)
    assert MANUTENCOES <= tool_names(ctx_manut, RAW_W)
    nome, args = MANUTENCAO[0][:2]
    r = call(ctx_manut, nome, {**args, "idempotency_key": KEY}, RAW_R)["result"]
    assert r["isError"] and dados(r)["status"] == 403 and ctx_manut.calls == []
    for n in MANUTENCOES:
        t = _tool(n)
        assert t.write and t.domain == "treino" and t.app == "core", n
        d = t.descriptor()
        assert "idempotency_key" in d["inputSchema"]["required"] and d["annotations"]["destructiveHint"] is True
        assert "obter_exercicio_catalogo" in d["description"] and "aprovação explícita" in d["description"]


def test_manutencao_exige_chave_e_repete_o_resultado(ctx_manut):
    nome, args = MANUTENCAO[1][:2]
    sem = call(ctx_manut, nome, args, RAW_W)["result"]
    assert sem["isError"] and ctx_manut.calls == []
    primeira = call(ctx_manut, nome, {**args, "idempotency_key": KEY}, RAW_W)["result"]
    segunda = call(ctx_manut, nome, {**args, "idempotency_key": KEY}, RAW_W)["result"]
    assert primeira == segunda and len(ctx_manut.calls) == 1


@pytest.mark.parametrize("nome", ["editar_exercicio", "editar_mapeamento_externo", "adicionar_mapeamento_externo"])
def test_manutencao_nao_inativa_nem_aceita_campo_fora_da_lista(ctx_manut, nome):
    args = next(m[1] for m in MANUTENCAO if m[0] == nome)
    r = call(ctx_manut, nome, {**args, "is_active": False, "idempotency_key": KEY}, RAW_W)["result"]
    assert r["isError"] and dados(r)["category"] == "validacao" and ctx_manut.calls == []


def test_papel_da_contribuicao_vem_do_dono():
    from app.exercise_mapping_catalog import _MUSCLE_CONTRIBUTION_ROLES

    role = _tool("ajustar_contribuicao").input_schema()["properties"]["role"]
    assert set(role["enum"]) == _MUSCLE_CONTRIBUTION_ROLES


def test_manutencao_confere_com_o_openapi_do_app_real():
    from app import main

    paths = main.app.openapi()["paths"]
    for nome, _args, metodo, _caminho, template, _corpo in MANUTENCAO:
        tool = _tool(nome)
        assert tool.path == template, nome
        op = paths[template][metodo.lower()]
        assert {p.name for p in tool.params if p.in_path} == {
            p["name"] for p in op.get("parameters", []) if p["in"] == "path"
        }, nome
        assert "requestBody" in op and not any(p["in"] == "query" for p in op.get("parameters", [])), nome
