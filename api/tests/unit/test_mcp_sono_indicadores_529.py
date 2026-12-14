# ruff: noqa: F811
"""MCP #529: sono (leitura/escrita na secao evolucao), leituras por id e conferencia com as rotas."""

from __future__ import annotations

import pytest

from app import mcp_server, mcp_tokens
from app.mcp_tokens import McpTokenRecord

from tests.unit.test_mcp_write_tools import (  # noqa: F401
    KEY, RAW_R, RAW_W, RAW_W_NUT, RECORDS, SLEEP_ROW, call, ctx, dados, tool_names, writes,
)

NOVAS_ESCRITA = {"registrar_sono", "corrigir_sono"}
NOVAS_LEITURA = {"sono", "obter_sono", "obter_checkin_diario", "obter_composicao", "obter_medida"}
RAW_SO_EVOLUCAO_LEITURA = "mfp_evolucao-sem-escrita"


@pytest.fixture(autouse=True)
def _records(monkeypatch):
    monkeypatch.setitem(RECORDS, RAW_SO_EVOLUCAO_LEITURA, McpTokenRecord(31, 7, "regular", "write", ("evolucao",), ("nutricao",)))


def test_sono_na_secao_evolucao_e_leituras_sem_secao():
    por_nome = {t.name: t for t in mcp_server.all_tools()}
    assert {por_nome[n].section for n in NOVAS_ESCRITA} == {"evolucao"}
    assert all(por_nome[n].write and por_nome[n].domain == "evolucao" for n in NOVAS_ESCRITA)
    assert all(not por_nome[n].write and por_nome[n].section is None for n in NOVAS_LEITURA)
    assert mcp_tokens.MCP_WRITE_SECTION_DOMAIN["evolucao"] == "evolucao"


def test_visibilidade_escrita_so_com_a_secao_evolucao(ctx):
    assert NOVAS_ESCRITA <= tool_names(ctx, RAW_W)
    assert not tool_names(ctx, RAW_R) & NOVAS_ESCRITA
    assert not tool_names(ctx, RAW_W_NUT) & (NOVAS_ESCRITA | NOVAS_LEITURA)  # sem o dominio evolucao
    com_dominio_sem_secao = tool_names(ctx, RAW_SO_EVOLUCAO_LEITURA)
    assert NOVAS_LEITURA <= com_dominio_sem_secao and not com_dominio_sem_secao & NOVAS_ESCRITA
    r = call(ctx, "registrar_sono", {"local_date": "2026-12-01", "duration_hours": 7, "idempotency_key": KEY}, RAW_SO_EVOLUCAO_LEITURA)["result"]
    assert dados(r)["status"] == 403 and ctx.calls == [] and ctx.log.rows == {}


def test_sono_lista_repassa_days_e_limit(ctx):
    ctx.rows["/sleep-metrics"].append(SLEEP_ROW)
    r = call(ctx, "sono", {"days": 30, "limit": 5})["result"]
    assert r["isError"] is False and dados(r)["items"] == [SLEEP_ROW]
    metodo, caminho, query = ctx.calls[-1]
    assert (metodo, caminho) == ("GET", "/sleep-metrics") and query["days"] == 30 and query["limit"] == 5


@pytest.mark.parametrize(
    "nome, base, row",
    [
        ("obter_sono", "/sleep-metrics", SLEEP_ROW),
        ("obter_checkin_diario", "/daily-checkins", {"id": 9, "energy": 3}),
        ("obter_composicao", "/body-composition", {"id": 9, "weight_kg": 80}),
        ("obter_medida", "/body-measurements", {"id": 9, "site": "waist"}),
    ],
)
def test_obter_por_id_le_a_rota_e_404_propaga(ctx, nome, base, row):
    ctx.rows[base].append(row)
    ok = call(ctx, nome, {"entry_id": 9})["result"]
    esperado = {**row, "version": mcp_server._version(row)} if nome == "obter_composicao" else row
    assert ok["isError"] is False and dados(ok) == esperado and ctx.calls[-1][:2] == ("GET", f"{base}/9")
    assert dados(call(ctx, nome, {"entry_id": 10})["result"])["status"] == 404
    assert writes(ctx) == []


def test_registrar_sono_repassa_corpo_e_so_com_data_da_422(ctx):
    r = call(ctx, "registrar_sono", {"local_date": "2026-12-02", "duration_hours": 7.5, "awake_count": 2, "idempotency_key": KEY})["result"]
    assert r["isError"] is False
    assert writes(ctx) == [("POST", "/sleep-metrics", {"local_date": "2026-12-02", "duration_hours": 7.5, "awake_count": 2})]
    vazio = call(ctx, "registrar_sono", {"local_date": "2026-12-03", "notes": "x", "idempotency_key": "chave-0002"})["result"]
    assert dados(vazio)["status"] == 422 and len(writes(ctx)) == 1


def test_registrar_sono_e_idempotente_e_ja_existe_nao_sobrescreve(ctx):
    args = {"local_date": "2026-12-02", "duration_hours": 7, "idempotency_key": KEY}
    call(ctx, "registrar_sono", args)
    call(ctx, "registrar_sono", args)  # replay
    assert len(writes(ctx)) == 1
    ctx.rows["/sleep-metrics"].append({**SLEEP_ROW, "local_date": "2026-12-05"})
    sc = dados(call(ctx, "registrar_sono", {"local_date": "2026-12-05", "duration_hours": 6, "idempotency_key": "chave-0003"})["result"])
    assert sc["motivo"] == "ja_existe" and sc["version"] == SLEEP_ROW["updated_at"] and len(writes(ctx)) == 1
    outra = dados(call(ctx, "registrar_sono", {**args, "duration_hours": 9})["result"])
    assert outra["motivo"] == "argumentos_diferentes"


def test_corrigir_sono_conflito_de_versao_e_mudar_dia_para_dia_ocupado(ctx):
    ctx.rows["/sleep-metrics"].append(SLEEP_ROW)
    ctx.rows["/sleep-metrics"].append({**SLEEP_ROW, "id": 10, "local_date": "2026-12-09"})
    base = {"entry_id": 9, "idempotency_key": KEY}
    sc = dados(call(ctx, "corrigir_sono", {**base, "expected_version": "velha", "duration_hours": 6})["result"])
    assert sc["motivo"] == "conflito_versao" and writes(ctx) == []
    sc = dados(call(ctx, "corrigir_sono", {**base, "idempotency_key": "chave-0004", "expected_version": SLEEP_ROW["updated_at"], "local_date": "2026-12-09"})["result"])
    assert sc["motivo"] == "ja_existe" and sc["atual"]["id"] == 10 and writes(ctx) == []


def test_descricoes_novas_sem_numero_escrito_a_mao():
    for t in mcp_server.all_tools():
        if t.name in NOVAS_ESCRITA | NOVAS_LEITURA:
            assert not any(ch.isdigit() for ch in t.description.replace("409", "")), t.name  # 409 = status HTTP citado


def test_paridade_com_as_rotas_reais():
    from app import main
    from app.request_models import SleepMetricsIn
    from app.sleep_metrics import _ALLOWED_FIELDS

    por_nome = {t.name: t for t in mcp_server.all_tools()}
    spec = main.app.openapi()
    for nome in NOVAS_ESCRITA | NOVAS_LEITURA:
        t = por_nome[nome]
        op = spec["paths"].get(t.path, {}).get(t.method.lower())
        assert op is not None, f"{nome}: {t.method} {t.path}"
    assert set(SleepMetricsIn.model_fields) == _ALLOWED_FIELDS


def test_rbac_403_da_rota_real_propaga_sem_gravar(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app import main, mcp_write_log, sleep_metrics
    from app.access import service as access_service
    from tests.unit.test_catalogos_exercicios_permissoes_rbac import FakePermissoes
    from tests.unit.test_mcp_write_tools import FakeLog

    perms = FakePermissoes()
    perms.por_usuario[9] = FakePermissoes._sint([("corpo.indicadores", "ver")])  # sem "editar"
    log = FakeLog()
    monkeypatch.setattr(access_service, "_db", perms)
    monkeypatch.setattr(mcp_write_log, "reserve", log.reserve)
    monkeypatch.setattr(mcp_write_log, "complete", log.complete)
    monkeypatch.setitem(RECORDS, "mfp_sem-editar-sono", McpTokenRecord(41, 9, "regular", "write", ("evolucao",), ("evolucao",)))
    monkeypatch.setattr(mcp_server, "resolve_mcp_token", lambda raw: RECORDS.get(raw))
    monkeypatch.setattr(mcp_server, "_target_app", lambda kind: main.app)
    mcp = FastAPI()
    mcp.include_router(mcp_server.router)
    c = TestClient(mcp)
    class _Cur:  # a busca do dia (GET, permitido por "ver") le uma lista vazia; o POST nega antes de tocar o banco
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def execute(self, *a, **k): pass
        def fetchall(self): return []

    class _Conn:
        def cursor(self): return _Cur()
        def close(self): pass

    monkeypatch.setattr(sleep_metrics, "_connect", lambda: _Conn())
    r = call(c, "registrar_sono", {"local_date": "2026-12-02", "duration_hours": 7, "idempotency_key": KEY}, "mfp_sem-editar-sono")["result"]
    assert r["isError"] and dados(r)["category"] == "permissao"


SENSIVEIS = {"user_id", "raw_payload", "source"}
CRUA = {"user_id": 7, "raw_payload": '{"x": 1}', "source": "zepp"}


@pytest.mark.parametrize(
    "nome, base, row",
    [
        ("obter_sono", "/sleep-metrics", {**SLEEP_ROW, **CRUA}),
        ("obter_composicao", "/body-composition", {"id": 9, "local_date": "2026-12-01", "weight_kg": 80, **CRUA}),
    ],
)
def test_obter_sono_e_composicao_nao_devolvem_campos_sensiveis(ctx, nome, base, row):
    ctx.rows[base].append(row)
    assert not SENSIVEIS & set(dados(call(ctx, nome, {"entry_id": 9})["result"]))


def test_rotas_por_id_de_checkin_e_medida_selecionam_so_colunas_explicitas():
    from app import body_measurements, daily_checkins

    for cols in (daily_checkins._COLUMNS, body_measurements._COLUMNS):  # a GET por id usa estas colunas (sem SELECT *)
        assert not {"user_id", "raw_payload"} & {c.strip() for c in cols.split(",")}


def test_obter_composicao_devolve_version_igual_a_do_409_e_aceita_no_corrigir(ctx):
    row = {"id": 6, "local_date": "2026-12-01", "weight_kg": 80.1, **CRUA}
    ctx.rows["/body-composition"].append(row)
    d = dados(call(ctx, "obter_composicao", {"entry_id": 6})["result"])
    assert d["version"] == mcp_server._version(row)  # hash da linha crua, como no conflito_versao
    sc = dados(call(ctx, "corrigir_composicao", {"entry_id": 6, "expected_version": "velha", "weight_kg": 79, "idempotency_key": KEY})["result"])
    assert sc["version"] == d["version"] and not SENSIVEIS & set(sc["atual"])
    call(ctx, "corrigir_composicao", {"entry_id": 6, "expected_version": d["version"], "weight_kg": 79, "idempotency_key": "chave-0009"})
    assert len(writes(ctx)) == 1


def test_ja_existe_de_sono_e_composicao_nao_vaza_campos_sensiveis(ctx):
    ctx.rows["/sleep-metrics"].append({**SLEEP_ROW, **CRUA})
    sc = dados(call(ctx, "registrar_sono", {"local_date": "2026-12-01", "duration_hours": 6, "idempotency_key": KEY})["result"])
    assert sc["motivo"] == "ja_existe" and not SENSIVEIS & set(sc["atual"])


def test_corrigir_sono_documenta_que_null_nao_limpa():
    t = {t.name: t for t in mcp_server.all_tools()}["corrigir_sono"]
    assert "null" in t.description and "não limpa" in t.description
    assert t.build({"entry_id": 9, "expected_version": "v", "notes": None, "duration_hours": 6})[2] == {"duration_hours": 6}


# Campos que o MCP nao expoe de proposito: `source` e origem tecnica (o MCP grava o default da rota).
EXCLUIDOS = {"source", "raw_payload"}


@pytest.mark.parametrize(
    "nome, modelo",
    [
        ("registrar_checkin_diario", "daily_checkins.DailyCheckinIn"),
        ("corrigir_checkin_diario", "daily_checkins.DailyCheckinPatch"),
        ("registrar_medida", "body_measurements.BodyMeasurementIn"),
        ("corrigir_medida", "body_measurements.BodyMeasurementPatch"),
        ("registrar_composicao", "models.BodyCompositionIn"),
        ("corrigir_composicao", "request_models.BodyCompositionUpdateIn"),
        ("registrar_sono", "request_models.SleepMetricsIn"),
        ("corrigir_sono", "request_models.SleepMetricsUpdateIn"),
    ],
)
def test_campos_de_corpo_batem_com_o_modelo_da_rota(nome, modelo):
    import importlib

    modulo, classe = modelo.split(".")
    campos = set(getattr(importlib.import_module(f"app.{modulo}"), classe).model_fields)
    corpo = {p.name for p in {t.name: t for t in mcp_server.all_tools()}[nome].params if p.in_body}
    assert corpo == campos - EXCLUIDOS, (nome, sorted(campos - EXCLUIDOS - corpo), sorted(corpo - campos))
