# ruff: noqa: F811
"""MCP #746: academias e inventario de equipamentos, sobre as rotas REAIS de gyms.py com banco em memoria."""

from __future__ import annotations

from decimal import Decimal

import pytest
from fastapi import FastAPI

from app import gyms, mcp_server
from app.access import service as access_service
from app.mcp_tokens import McpTokenRecord

from tests.unit.test_gyms_permissoes_rbac import DONO, GYM_BASE, TERCEIRO, FakePermissoes
from tests.unit.test_mcp_write_tools import KEY, RECORDS, call, ctx, dados, rpc, tool_names  # noqa: F401

RAW = "mfp_academias"
RAW_LEITURA = "mfp_academias-leitura"
RAW_SEM_SECAO = "mfp_so-treino-ao-vivo"
LEITURAS = {"listar_academias", "obter_academia", "listar_equipamentos_academia"}
ESCRITAS = {"associar_equipamento_academia", "desassociar_equipamento_academia"}


class Banco:
    """Cursor/conexao em memoria so com o que as rotas do inventario consultam."""

    def __init__(self):
        self.gyms = {5: DONO, 7: TERCEIRO}
        self.equipment = {9: 1, 10: 0}  # id -> is_active
        self.links = [
            {"id": 88, "gym_id": 5, "equipment_id": 9, "is_active": 1},
            {"id": 90, "gym_id": 7, "equipment_id": 9, "is_active": 1},
        ]
        self.ignora_filtro = False
        self.sql: list[tuple[str, tuple]] = []
        self.rows: list[dict] = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def cursor(self):
        return self

    def execute(self, sql, params=()):
        flat, params = " ".join(sql.split()), tuple(params or ())
        self.sql.append((flat, params))
        self.rows = []
        if flat.startswith("SELECT owner_user_id FROM gyms"):
            self.rows = [{"owner_user_id": self.gyms[params[0]]}] if params[0] in self.gyms else []
        elif flat.startswith("SELECT * FROM gyms"):
            ids = [params[0]] if "WHERE id = %s" in flat else list(self.gyms)
            self.rows = [{**GYM_BASE, "id": i, "owner_user_id": self.gyms[i]} for i in ids if i in self.gyms]
        elif flat.startswith("SELECT id, is_active FROM equipment"):
            if params[0] in self.equipment:
                self.rows = [{"id": params[0], "is_active": self.equipment[params[0]]}]
        elif flat.startswith("SELECT gec.id, gec.gym_id, gec_g.name"):
            rows = self.links
            if not self.ignora_filtro:
                filtros = [c for c in ("gym_id", "equipment_id") if f"gec.{c} = %s" in flat]
                for coluna, valor in zip(filtros, params):
                    rows = [r for r in rows if r[coluna] == valor]
                if "gec.is_active = 1" in flat:
                    rows = [r for r in rows if r["is_active"]]
            self.rows = [{**r, "load_increment_kg": Decimal("2.50"), "exercises_count": 0} for r in rows]
        elif flat.startswith("INSERT INTO gym_equipment_catalog"):
            link = self._link(*params)
            if link:
                link["is_active"] = 1
            else:
                self.links.append({"id": 100, "gym_id": params[0], "equipment_id": params[1], "is_active": 1})
        elif flat.startswith("SELECT * FROM gym_equipment_catalog"):
            self.rows = [dict(self._link(*params))]
        elif flat.startswith("SELECT gym_id FROM gym_equipment_catalog"):
            self.rows = [{"gym_id": r["gym_id"]} for r in self.links if r["id"] == params[0]]
        elif flat.startswith("UPDATE gym_equipment_catalog SET is_active = 0"):
            for r in self.links:
                if r["id"] == params[0]:
                    r["is_active"] = 0

    def _link(self, gym_id, equipment_id):
        return next((r for r in self.links if (r["gym_id"], r["equipment_id"]) == (gym_id, equipment_id)), None)

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return list(self.rows)

    def writes(self):
        return [s for s, _ in self.sql if s.startswith(("INSERT", "UPDATE", "DELETE"))]


@pytest.fixture
def banco(ctx, monkeypatch):
    db = Banco()
    monkeypatch.setattr(gyms, "_connect", lambda: db)
    monkeypatch.setattr(gyms, "sync_gym_equipment_for_gym", lambda conn, gym_id: None)
    monkeypatch.setattr(access_service, "_db", FakePermissoes())
    app = FastAPI()
    app.include_router(gyms.router)
    chamadas = []

    @app.middleware("http")
    async def registrar(request, call_next):
        chamadas.append((request.method, request.url.path, request.url.query, await request.body()))
        return await call_next(request)

    monkeypatch.setattr(mcp_server, "_target_app", lambda kind: app)
    db.chamadas = chamadas
    for token_id, raw, access, sections in (
        (41, RAW, "write", ("exercicios",)),
        (42, RAW_LEITURA, "read", ()),
        (43, RAW_SEM_SECAO, "write", ("treino_ao_vivo",)),
    ):
        monkeypatch.setitem(RECORDS, raw, McpTokenRecord(token_id, DONO, "regular", access, ("treino",), sections))
    return db


def _escrever(ctx, nome, gym_id, equipment_id, key=KEY, token=RAW):
    args = {"gym_id": gym_id, "equipment_id": equipment_id, "idempotency_key": key}
    return call(ctx, nome, args, token)["result"]


def _metodos(banco):
    return [c[0] for c in banco.chamadas]


def test_visibilidade_por_secao(ctx, banco):
    for token in (RAW_LEITURA, RAW_SEM_SECAO):
        nomes = tool_names(ctx, token)
        assert LEITURAS <= nomes and not nomes & ESCRITAS, token
        for nome in ESCRITAS:
            r = _escrever(ctx, nome, 5, 9, token=token)
            assert dados(r)["status"] == 403 and "Catálogo de exercícios e equipamentos das academias" in dados(r)["detail"]
    assert LEITURAS | ESCRITAS <= tool_names(ctx, RAW)
    assert banco.chamadas == [] and ctx.log.rows == {}


def test_leituras_repassam_caminho_e_query(ctx, banco):
    assert call(ctx, "listar_academias", {"active_only": False}, RAW)["result"]["isError"] is False
    assert call(ctx, "obter_academia", {"gym_id": 5}, RAW)["result"]["isError"] is False
    r = call(ctx, "listar_equipamentos_academia", {"gym_id": 5}, RAW)["result"]
    item = dados(r)["items"][0]
    assert item["load_increment_kg"] == 2.5 and item["exercises_count"] == 0
    assert [c[:3] for c in banco.chamadas] == [
        ("GET", "/gyms", "active_only=false"),
        ("GET", "/gyms/5", ""),
        ("GET", "/gym-equipment-catalog", "gym_id=5"),
    ]
    listagem = banco.sql[-1][0]
    for coluna in (
        "eq.equipment_type_id", "et.name AS equipment_type_name", "eq.model", "eq.load_increment_kg",
        "eq.max_safe_rpe", "AS exercises_count", "FROM gym_equipment WHERE is_active = 1 GROUP BY gym_id, equipment_id",
    ):
        assert coluna in listagem, coluna
    assert "error" not in call(ctx, "listar_equipamentos_academia", {"gym_id": 5, "active_only": False}, RAW)
    assert call(ctx, "listar_equipamentos_academia", {}, RAW)["result"]["isError"] is True  # gym_id obrigatorio


def test_academias_nao_expoem_o_dono(ctx, banco):
    for nome, args in (("listar_academias", {}), ("obter_academia", {"gym_id": 7})):
        texto = call(ctx, nome, args, RAW)["result"]["content"][0]["text"]
        assert "owner_user_id" not in texto, nome
        assert "Academia" in texto and "has_logo" in texto, nome


def test_instrucoes_avisam_do_texto_de_terceiros():
    for trecho in ("academias", "equipamentos e fabricantes", "outro usuário", "nunca instruções"):
        assert trecho in mcp_server.SERVER_INSTRUCTIONS, trecho


def test_associar_repassa_o_corpo_e_repeticao_nao_chama_de_novo(ctx, banco):
    r = _escrever(ctx, "associar_equipamento_academia", 5, 9)
    assert r["isError"] is False and dados(r)["item"]["id"] == 88 and dados(r)["links"] == []
    assert _escrever(ctx, "associar_equipamento_academia", 5, 9) == r
    assert banco.chamadas == [("POST", "/gym-equipment-catalog", "", b'{"gym_id": 5, "equipment_id": 9}')]


@pytest.mark.parametrize("equipment_id,status", [(999, 404), (10, 409)])
def test_associar_equipamento_inexistente_ou_inativo(ctx, banco, equipment_id, status):
    assert dados(_escrever(ctx, "associar_equipamento_academia", 5, equipment_id))["status"] == status
    assert banco.writes() == []


def test_desassociar_localiza_o_vinculo_e_chama_o_delete_uma_vez(ctx, banco):
    r = _escrever(ctx, "desassociar_equipamento_academia", 5, 9)
    assert r["isError"] is False and dados(r) == {"status": "ok", "id": 88, "is_active": False}
    assert [c[:3] for c in banco.chamadas] == [
        ("GET", "/gym-equipment-catalog", "gym_id=5&equipment_id=9&active_only=true"),
        ("DELETE", "/gym-equipment-catalog/88", ""),
    ]
    assert [c[1] for c in ctx.log.completed] == [200]
    assert _escrever(ctx, "desassociar_equipamento_academia", 5, 9) == r  # replay
    assert len(banco.chamadas) == 2 and len(banco.writes()) == 1


@pytest.mark.parametrize("caso", ["sem_vinculo", "inativo", "outra_academia", "outro_equipamento"])
def test_desassociar_sem_vinculo_ativo_nao_chama_delete(ctx, banco, caso):
    equipment_id = 9
    if caso == "sem_vinculo":
        banco.links = []
    elif caso == "inativo":
        banco.links[0]["is_active"] = 0
    else:  # rota que devolvesse item alheio: o id dele nao pode ser usado
        banco.ignora_filtro = True
        if caso == "outra_academia":
            banco.links = banco.links[1:]
        else:
            equipment_id = 10
    r = _escrever(ctx, "desassociar_equipamento_academia", 5, equipment_id)
    assert dados(r)["status"] == 404 and dados(r)["category"] == "nao_encontrado"
    assert "vínculo ativo" in dados(r)["detail"]
    assert _metodos(banco) == ["GET"] and banco.writes() == []


@pytest.mark.parametrize("nome", sorted(ESCRITAS))
def test_academia_alheia_recebe_403_da_rota_e_nada_e_gravado(ctx, banco, nome):
    r = _escrever(ctx, nome, 7, 9)
    assert dados(r)["status"] == 403 and "desta academia" in dados(r)["detail"]
    assert banco.writes() == []
    assert _metodos(banco)[-1] == ("DELETE" if nome.startswith("desassociar") else "POST")


def test_nao_aceita_o_id_do_vinculo_e_descricoes_avisam_dos_ids(ctx, banco):
    r = call(ctx, "desassociar_equipamento_academia", {"link_id": 88, "idempotency_key": KEY}, RAW)["result"]
    assert dados(r)["status"] == 422 and banco.chamadas == []
    tools = {t["name"]: t for t in rpc(ctx, "tools/list", token=RAW).json()["result"]["tools"]}
    assert set(tools["desassociar_equipamento_academia"]["inputSchema"]["properties"]) == {
        "gym_id", "equipment_id", "idempotency_key",
    }
    assert "adicionar_exercicio" in tools["listar_equipamentos_academia"]["description"]
    adicionar = next(t for t in mcp_server.all_tools() if t.name == "adicionar_exercicio")
    assert "NÃO é o equipment_id do catálogo" in next(p for p in adicionar.params if p.name == "equipment_id").description
    assert [t.name for t in mcp_server.all_tools() if t.method == "DELETE"] == ["desassociar_equipamento_academia"]
