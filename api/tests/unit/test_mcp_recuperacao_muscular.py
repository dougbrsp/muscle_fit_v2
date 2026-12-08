"""#473: rota `GET /analytics/muscle-recovery` com os parametros novos e a
ferramenta MCP `recuperacao_muscular`, que so repassa (1:1) e compacta.
O calculo e do motor (`test_muscle_recovery_as_of.py`); aqui, o contrato."""

from __future__ import annotations

import json
import re
from typing import Optional

import pytest
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.testclient import TestClient

from app import dashboard_modules, mcp_compact, mcp_server
from app.domain.recovery_history import RECOVERY_MUSCLE_GROUP_IDS_MAX
from app.intelligence.muscle_recovery_service import MuscleRecoveryService, RecoveryQueryError
from app.mcp_tokens import McpTokenRecord
from app.security import Identity, get_current_identity
from tests.unit.test_mcp_server import RAW, RAW_NUTRICAO, RECORDS, call, dados, rpc

IDENTIDADE = Identity(user_id=7, role="regular", source="test")


# --- rota ----------------------------------------------------------------------


class FakeRecovery:
    chamadas: list[tuple] = []

    def get_recovery_overview(self, days, user_id):
        self.chamadas.append(("overview", days, user_id))
        return [{"muscle_group_id": 3, "recovery_pct": 80.0}]

    def get_global_readiness_adjustment(self, user_id):
        return {"factor": 1.0}

    def get_recovery_snapshot(self, **kw):
        self.chamadas.append(("snapshot", kw))
        if kw["muscle_group_ids"] == [999]:
            raise RecoveryQueryError("muscle_group_ids inexistentes: 999.")
        return {"items": []}


@pytest.fixture
def rota(monkeypatch):
    FakeRecovery.chamadas = []
    monkeypatch.setattr(dashboard_modules, "MuscleRecoveryService", FakeRecovery)
    app = FastAPI()
    app.include_router(dashboard_modules.router)
    app.dependency_overrides[get_current_identity] = lambda: IDENTIDADE
    (route,) = [r for r in dashboard_modules.router.routes if r.path == "/analytics/muscle-recovery"]
    for dep in route.dependant.dependencies:
        if dep.call.__name__.startswith("require_permission"):
            app.dependency_overrides[dep.call] = lambda: IDENTIDADE
    return TestClient(app)


def test_rota_sem_parametros_novos_responde_como_sempre(rota):
    r = rota.get("/analytics/muscle-recovery", params={"days": 10})
    assert r.status_code == 200
    assert r.json() == {"days": 10, "items": [{"muscle_group_id": 3, "recovery_pct": 80.0}], "global_readiness_adjustment": {"factor": 1.0}}
    assert FakeRecovery.chamadas == [("overview", 10, 7)]


def test_rota_sem_days_mantem_14_na_resposta_de_sempre(rota):
    r = rota.get("/analytics/muscle-recovery")
    assert r.status_code == 200 and r.json()["days"] == 14
    assert FakeRecovery.chamadas == [("overview", 14, 7)]


def test_rota_com_parametros_novos_vai_ao_retrato_do_motor(rota):
    r = rota.get(
        "/analytics/muscle-recovery",
        params={"reference_date": "2026-12-05", "muscle_group_ids": "3,7", "formato": "resumo"},
    )
    assert r.status_code == 200
    ((_, kw),) = FakeRecovery.chamadas
    assert kw["user_id"] == 7 and kw["days"] is None and kw["resumo"] is True
    assert str(kw["reference_date"]) == "2026-12-05" and kw["muscle_group_ids"] == [3, 7]


@pytest.mark.parametrize(
    "params",
    [{"muscle_group_ids": "999"}, {"muscle_group_ids": "3;7"}, {"muscle_group_ids": "a"}, {"formato": "x"}, {"reference_date": "ontem"}],
)
def test_rota_recusa_parametro_invalido_com_422(rota, params):
    assert rota.get("/analytics/muscle-recovery", params=params).status_code == 422


# --- ferramenta MCP --------------------------------------------------------------


@pytest.fixture
def mcp(monkeypatch):
    stub = FastAPI()
    recebidos: list[dict] = []

    @stub.get("/analytics/muscle-recovery")
    def recovery(
        identity: Identity = Depends(get_current_identity),
        reference_date: Optional[str] = Query(default=None),
        muscle_group_ids: Optional[str] = Query(default=None),
        formato: str = "completo",
    ):
        recebidos.append({"user": identity.user_id, "reference_date": reference_date, "muscle_group_ids": muscle_group_ids, "formato": formato})
        if reference_date == "2026-11-30":
            raise HTTPException(status_code=422, detail="reference_date anterior a D-7 (2026-12-01).")
        grupos = [
            MuscleRecoveryService.snapshot_group(
                {"muscle_group_id": gid, "muscle_group": f"G{gid}", "session_dose": 1.0, "recovery_pct": 90.0,
                 "readiness_status": "READY", "status": "green", "blocking_signals": []},
                "2026-12-08T10:00:00",
            )
            for gid in (3, 7, 9)
        ]
        return {"days": 14, "reference_at": "2026-12-08T10:00:00", "disponivel": True, "items": grupos}

    monkeypatch.setattr(mcp_server, "resolve_mcp_token", lambda raw: RECORDS.get(raw))
    monkeypatch.setattr(mcp_server, "_target_app", lambda kind: stub)
    app = FastAPI()
    app.include_router(mcp_server.router)
    c = TestClient(app)
    c.recebidos = recebidos
    return c


def test_ferramenta_so_no_escopo_de_treino_e_somente_leitura(mcp):
    (tool,) = [t for t in rpc(mcp, "tools/list").json()["result"]["tools"] if t["name"] == "recuperacao_muscular"]
    assert tool["annotations"]["readOnlyHint"] is True
    assert set(tool["inputSchema"]["properties"]) == {"reference_date", "muscle_group_ids"}

    so_nutricao = {t["name"] for t in rpc(mcp, "tools/list", token=RAW_NUTRICAO).json()["result"]["tools"]}
    assert "recuperacao_muscular" not in so_nutricao
    negado = call(mcp, "recuperacao_muscular", token=RAW_NUTRICAO).json()
    assert "error" in negado or negado["result"]["isError"]
    assert mcp.recebidos == []


def test_ferramenta_repassa_os_filtros_e_sempre_pede_o_resumo_com_a_identidade_do_token(mcp):
    ok = call(mcp, "recuperacao_muscular", {"reference_date": "2026-12-05", "muscle_group_ids": "3,7"}).json()["result"]
    assert ok["isError"] is False
    assert mcp.recebidos == [{"user": 7, "reference_date": "2026-12-05", "muscle_group_ids": "3,7", "formato": "resumo"}]
    assert RECORDS[RAW].user_id == 7


@pytest.mark.parametrize("args", [{"formato": "completo"}, {"user_id": 99}])
def test_agente_nao_escolhe_formato_nem_usuario(mcp, args):
    r = call(mcp, "recuperacao_muscular", args).json()
    assert "error" in r or r["result"]["isError"]
    assert mcp.recebidos == []


def test_422_da_rota_vira_erro_de_ferramenta(mcp):
    r = call(mcp, "recuperacao_muscular", {"reference_date": "2026-11-30"}).json()["result"]
    assert r["isError"] is True and "D-7" in json.dumps(dados(r), ensure_ascii=False)


def test_resposta_compacta_sem_perda(mcp):
    r = call(mcp, "recuperacao_muscular").json()["result"]
    texto = json.loads(r["content"][0]["text"])
    assert "$cols" in json.dumps(texto)  # lista de grupos com as mesmas chaves vira tabela
    corpo = mcp_compact.expand(texto)
    assert [g["muscle_group_id"] for g in corpo["items"]] == [3, 7, 9]
    assert corpo["items"][0]["prontidao"]["valor"] == "READY"


def test_parametros_da_ferramenta_e_o_fixo_existem_na_rota_real():
    from app import main_engines

    op = main_engines.app.openapi()["paths"]["/analytics/muscle-recovery"]["get"]
    reais = {p["name"]: p for p in op["parameters"] if p["in"] == "query"}
    (tool,) = [t for t in mcp_server.all_tools() if t.name == "recuperacao_muscular"]
    assert tool.domain == "treino" and not tool.write and tool.app == "engines"
    for nome, valor in tool.fixed_query:
        assert nome in reais and valor in json.dumps(reais[nome]["schema"])
    assert "user_id" not in reais
    params = {p.name: p for p in tool.params}
    assert set(params) == {"reference_date", "muscle_group_ids"} <= set(reais)
    assert reais["reference_date"]["schema"]["anyOf"][0]["format"] == "date"
    # O teto do Param cabe exatamente o maior filtro que a rota aceita (50 ids de 9 digitos).
    padrao = reais["muscle_group_ids"]["schema"]["anyOf"][0]["pattern"]
    maior = ",".join(["123456789"] * RECOVERY_MUSCLE_GROUP_IDS_MAX)
    assert re.fullmatch(padrao, maior) and len(maior) == params["muscle_group_ids"].max_length
    assert not re.fullmatch(padrao, maior + ",1")


def test_token_de_leitura_de_treino_sem_escrita_ve_a_ferramenta(mcp, monkeypatch):
    monkeypatch.setitem(RECORDS, "mfp_so-treino", McpTokenRecord(5, 7, "regular", "read", ("treino",)))
    nomes = {t["name"] for t in rpc(mcp, "tools/list", token="mfp_so-treino").json()["result"]["tools"]}
    assert "recuperacao_muscular" in nomes


def test_chamada_direta_sem_params_novos_segue_o_caminho_antigo(monkeypatch):
    """Como o teste de paridade: a funcao da rota chamada sem FastAPI; os
    defaults dos params novos sao None (nao `Query`) e o caminho e o de 14 dias."""
    visto = {}

    def overview(self, days, user_id):
        visto["days"] = days
        return []

    def snapshot(self, **kw):
        raise AssertionError("caminho novo nao deve ser usado")

    monkeypatch.setattr(MuscleRecoveryService, "get_recovery_overview", overview)
    monkeypatch.setattr(MuscleRecoveryService, "get_global_readiness_adjustment", lambda self, user_id: None)
    monkeypatch.setattr(MuscleRecoveryService, "get_recovery_snapshot", snapshot)
    body = dashboard_modules.muscle_recovery(identity=IDENTIDADE)
    assert body["days"] == 14 and visto["days"] == 14 and set(body) == {"days", "items", "global_readiness_adjustment"}
