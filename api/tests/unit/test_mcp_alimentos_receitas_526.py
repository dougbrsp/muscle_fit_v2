# ruff: noqa: F811
"""MCP #526: ferramentas de alimentos e receitas (secao `alimentos_receitas`): repasse as rotas, versao, RBAC, idempotencia."""

from __future__ import annotations

import pytest
from fastapi import Depends, FastAPI, HTTPException

from app import mcp_server
from app.mcp_tokens import McpTokenRecord
from app.security import Identity, get_current_identity

from tests.unit.test_mcp_write_tools import KEY, RECORDS, call, ctx, dados, tool_names, writes  # noqa: F401

RAW = "mfp_alim-rec"
RAW_SO_NUT = "mfp_so-refeicao"
NOVAS = {
    "criar_alimento", "editar_alimento", "adicionar_porcao_alimento", "previsualizar_receita", "criar_receita",
    "editar_receita", "duplicar_receita",
}
LEITURAS = {"obter_alimento", "obter_receita"}
ALIMENTO = {"name": "Aveia", "energy_kcal": 370, "protein_g": 13}
RECEITA = {"name": "Bolo", "ingredients": [{"food_id": 1, "quantity": 100, "unit": "g"}], "final_weight_g": 90}
UPDATED = "2026-12-01T10:00:00"


@pytest.fixture(autouse=True)
def _records(monkeypatch):
    monkeypatch.setitem(RECORDS, RAW, McpTokenRecord(31, 7, "regular", "write", ("nutricao",), ("alimentos_receitas",)))
    monkeypatch.setitem(RECORDS, RAW_SO_NUT, McpTokenRecord(32, 7, "regular", "write", ("nutricao",), ("nutricao",)))


@pytest.fixture
def stub(ctx, monkeypatch):
    app = FastAPI()
    calls = ctx.calls

    def ident(identity: Identity = Depends(get_current_identity)) -> Identity:
        return identity

    def rota(method, path, resposta):
        @app.api_route(path, methods=[method])
        async def _h(payload: dict | None = None, identity: Identity = Depends(ident), **kw):
            calls.append((method, path, payload))
            return resposta

    app.state.proibido = False

    @app.post("/nutrition/foods")
    async def criar(payload: dict, identity: Identity = Depends(ident)):
        calls.append(("POST", "/nutrition/foods", payload))
        if app.state.proibido:
            raise HTTPException(status_code=403, detail="Sem permissão para editar alimentos.")
        return {"id": 5, **payload}

    @app.get("/nutrition/foods/{food_id}")
    def obter(food_id: int, identity: Identity = Depends(ident)):
        calls.append(("GET", f"/nutrition/foods/{food_id}", None))
        return {"id": food_id, "name": "Aveia", "updated_at": UPDATED}

    @app.put("/nutrition/foods/{food_id}")
    async def editar(food_id: int, payload: dict, identity: Identity = Depends(ident)):
        calls.append(("PUT", f"/nutrition/foods/{food_id}", payload))
        return {"id": food_id}

    @app.post("/nutrition/foods/{food_id}/portions")
    async def porcao(food_id: int, payload: dict, identity: Identity = Depends(ident)):
        calls.append(("POST", f"/nutrition/foods/{food_id}/portions", payload))
        return {"id": 1}

    @app.post("/nutrition/recipes/preview")
    async def previa(payload: dict, identity: Identity = Depends(ident)):
        calls.append(("POST", "/nutrition/recipes/preview", payload))
        return {"calculo": "do motor"}

    @app.post("/nutrition/recipes")
    async def criar_r(payload: dict, identity: Identity = Depends(ident)):
        calls.append(("POST", "/nutrition/recipes", payload))
        return {"id": 8}

    @app.get("/nutrition/recipes/{food_id}")
    def obter_r(food_id: int, identity: Identity = Depends(ident)):
        calls.append(("GET", f"/nutrition/recipes/{food_id}", None))
        return {"id": food_id, "updated_at": UPDATED}

    @app.put("/nutrition/recipes/{food_id}")
    async def editar_r(food_id: int, payload: dict, identity: Identity = Depends(ident)):
        calls.append(("PUT", f"/nutrition/recipes/{food_id}", payload))
        return {"id": food_id}

    @app.post("/nutrition/recipes/{food_id}/duplicate")
    async def duplicar(food_id: int, identity: Identity = Depends(ident)):
        calls.append(("POST", f"/nutrition/recipes/{food_id}/duplicate", None))
        return {"id": 9}

    monkeypatch.setattr(mcp_server, "_target_app", lambda kind: app)
    ctx.app_stub = app
    return ctx


def test_aparecem_so_com_a_secao_e_leituras_pelo_dominio(stub):
    nomes = tool_names(stub, RAW)
    assert NOVAS <= nomes and LEITURAS <= nomes
    so_nut = tool_names(stub, RAW_SO_NUT)
    assert not so_nut & NOVAS and LEITURAS <= so_nut and "registrar_refeicao" in so_nut


def test_descricoes_sem_numero_escrito_a_mao():
    for t in mcp_server.all_tools():
        if t.name in NOVAS | LEITURAS:
            assert not any(ch.isdigit() for ch in t.description), t.name


def test_schema_vem_dos_modelos_das_rotas():
    t = {t.name: t for t in mcp_server.all_tools()}
    props = t["criar_receita"].input_schema()["properties"]["dados"]["properties"]
    assert {"name", "ingredients", "final_weight_g"} <= set(props)
    assert "barcode" in t["criar_alimento"].input_schema()["properties"]["dados"]["properties"]


def test_criar_alimento_repassa_corpo_e_loga(stub):
    r = call(stub, "criar_alimento", {"dados": ALIMENTO, "idempotency_key": KEY}, RAW)["result"]
    assert r["isError"] is False
    assert writes(stub) == [("POST", "/nutrition/foods", ALIMENTO)]
    assert stub.log.completed[0][1] == 200


def test_replay_e_argumentos_diferentes(stub):
    call(stub, "criar_alimento", {"dados": ALIMENTO, "idempotency_key": KEY}, RAW)
    again = call(stub, "criar_alimento", {"dados": ALIMENTO, "idempotency_key": KEY}, RAW)["result"]
    assert again["isError"] is False and len(writes(stub)) == 1
    outro = call(stub, "criar_alimento", {"dados": {**ALIMENTO, "name": "x"}, "idempotency_key": KEY}, RAW)["result"]
    assert dados(outro)["motivo"] == "argumentos_diferentes"


def test_403_do_rbac_da_rota_e_propagado(stub):
    stub.app_stub.state.proibido = True
    r = call(stub, "criar_alimento", {"dados": ALIMENTO, "idempotency_key": KEY}, RAW)["result"]
    assert r["isError"] and dados(r)["status"] == 403 and "permissão" in dados(r)["detail"]


def test_sem_secao_nem_chega_a_rota(stub):
    r = call(stub, "criar_alimento", {"dados": ALIMENTO, "idempotency_key": KEY}, RAW_SO_NUT)["result"]
    assert dados(r)["status"] == 403 and stub.calls == []


@pytest.mark.parametrize("tool,path,args", [
    ("editar_alimento", "/nutrition/foods/5", {"food_id": 5, "dados": ALIMENTO}),
    ("editar_receita", "/nutrition/recipes/8", {"food_id": 8, "dados": RECEITA}),
])
def test_edicao_exige_versao_e_recusa_se_mudou(stub, tool, path, args):
    ok = call(stub, tool, {**args, "expected_version": UPDATED, "idempotency_key": KEY}, RAW)["result"]
    assert ok["isError"] is False and writes(stub)[-1][:2] == ("PUT", path)
    antes = len(writes(stub))
    velho = call(stub, tool, {**args, "expected_version": "2020-01-01T00:00:00", "idempotency_key": "chave-0002"}, RAW)["result"]
    assert dados(velho)["status"] == 409 and dados(velho)["motivo"] == "conflito_versao" and len(writes(stub)) == antes
    sem = call(stub, tool, {**args, "idempotency_key": "chave-0003"}, RAW)["result"]
    assert sem["isError"] and len(writes(stub)) == antes


def test_porcao_previa_criar_e_duplicar(stub):
    assert call(stub, "adicionar_porcao_alimento", {"food_id": 5, "dados": {"label": "colher", "amount": 15}, "idempotency_key": KEY}, RAW)["result"]["isError"] is False
    assert call(stub, "criar_receita", {"dados": RECEITA, "idempotency_key": "chave-0002"}, RAW)["result"]["isError"] is False
    assert call(stub, "duplicar_receita", {"food_id": 8, "idempotency_key": "chave-0003"}, RAW)["result"]["isError"] is False
    assert [c[1] for c in writes(stub)] == [
        "/nutrition/foods/5/portions", "/nutrition/recipes", "/nutrition/recipes/8/duplicate",
    ]
    stub.calls.clear()
    stub.log.completed.clear()
    previa = call(stub, "previsualizar_receita", {"dados": RECEITA}, RAW)["result"]  # previa: sem idempotency_key nem log
    assert previa["isError"] is False and stub.log.completed == []
    assert stub.calls == [("POST", "/nutrition/recipes/preview", RECEITA)]
    assert call(stub, "previsualizar_receita", {"dados": RECEITA}, RAW_SO_NUT)["result"]["isError"]


def test_leituras_repassam_get(stub):
    assert call(stub, "obter_receita", {"food_id": 8}, RAW_SO_NUT)["result"]["isError"] is False
    assert call(stub, "obter_alimento", {"food_id": 5}, RAW_SO_NUT)["result"]["isError"] is False
    assert [c[:2] for c in stub.calls] == [("GET", "/nutrition/recipes/8"), ("GET", "/nutrition/foods/5")]
