# ruff: noqa: F811
"""MCP: escrita por secao (#526): constantes, visibilidade/execucao por secao, token legado e migracao 139."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from app import mcp_server, mcp_tokens
from app.mcp_tokens import MCP_WRITE_SECTION_DOMAIN, MCP_WRITE_SECTIONS, McpTokenRecord

from tests.unit.test_mcp_write_tools import RECORDS, KEY, MEDIDA, call, ctx, dados, rpc, tool_names, writes  # noqa: F401

ALL_DOMAINS = ("treino", "nutricao", "evolucao")
RAW_SO_MEDIDA = "mfp_so-evolucao"
RAW_LEGADO = "mfp_legado"
RAW_SEM_SECAO = "mfp_write-sem-secao"


@pytest.fixture(autouse=True)
def _records(monkeypatch):
    recs = {
        RAW_SO_MEDIDA: McpTokenRecord(21, 7, "regular", "write", ALL_DOMAINS, ("evolucao",)),
        # token antigo depois do backfill da 139: as secoes que ja escrevia, sem alimentos_receitas
        RAW_LEGADO: McpTokenRecord(22, 7, "regular", "write", ALL_DOMAINS, ("treino_ao_vivo", "exercicios", "nutricao", "evolucao")),
        RAW_SEM_SECAO: McpTokenRecord(23, 7, "regular", "write", ALL_DOMAINS, ()),
    }
    for raw, rec in recs.items():
        monkeypatch.setitem(RECORDS, raw, rec)


def test_constantes_cada_secao_tem_rotulo_e_dominio_valido():
    assert set(mcp_tokens.MCP_WRITE_SECTION_LABELS) == set(MCP_WRITE_SECTIONS) == set(MCP_WRITE_SECTION_DOMAIN)
    assert set(MCP_WRITE_SECTION_DOMAIN.values()) <= set(mcp_tokens.MCP_DOMAINS)
    assert all(mcp_tokens.MCP_WRITE_SECTION_LABELS.values())


def test_toda_tool_de_escrita_ou_previa_tem_secao_coerente_com_o_dominio():
    escrita = [t for t in mcp_server.all_tools() if t.write or t.preview]
    assert escrita
    for t in escrita:
        assert t.section in MCP_WRITE_SECTION_DOMAIN, f"{t.name} sem secao"
        assert MCP_WRITE_SECTION_DOMAIN[t.section] == t.domain, t.name
    assert all(t.section is None for t in mcp_server.all_tools() if not (t.write or t.preview))
    # nome mapeado que nao existe mais vira erro aqui, nao silencio
    assert set(mcp_server._SECTION_OF_TOOL) <= {t.name for t in mcp_server.all_tools()}


def test_so_a_secao_marcada_aparece_e_executa(ctx):
    nomes = tool_names(ctx, RAW_SO_MEDIDA)
    assert {"registrar_medida", "corrigir_checkin_diario"} <= nomes
    assert not nomes & {"registrar_refeicao", "iniciar_treino", "cadastrar_exercicio", "criar_receita"}
    assert "buscar_alimentos" in nomes  # leitura segue pelo dominio
    r = call(ctx, "registrar_refeicao", {"idempotency_key": KEY}, RAW_SO_MEDIDA)["result"]
    assert dados(r)["status"] == 403 and "Refeições" in dados(r)["detail"]
    assert ctx.calls == [] and ctx.log.rows == {}
    ok = call(ctx, "registrar_medida", {**MEDIDA, "idempotency_key": KEY}, RAW_SO_MEDIDA)["result"]
    assert ok["isError"] is False and len(writes(ctx)) == 1


def test_token_antigo_mantem_secoes_antigas_e_nao_ganha_alimentos_receitas(ctx):
    nomes = tool_names(ctx, RAW_LEGADO)
    assert {"registrar_refeicao", "registrar_medida", "iniciar_treino", "cadastrar_exercicio"} <= nomes
    assert not nomes & {"criar_alimento", "editar_alimento", "criar_receita", "previsualizar_receita", "duplicar_receita"}
    r = call(ctx, "criar_receita", {"dados": {}, "idempotency_key": KEY}, RAW_LEGADO)["result"]
    assert dados(r)["status"] == 403 and ctx.calls == []


def test_token_write_sem_secoes_e_so_leitura(ctx):
    assert not [n for n in tool_names(ctx, RAW_SEM_SECAO) if mcp_server._SECTION_OF_TOOL.get(n)]


# --------------------------------------------------------------------------- migracao 139


def _m139():
    path = Path(__file__).resolve().parents[2] / "db" / "migrations" / "139_mcp_secoes_escrita.py"
    spec = importlib.util.spec_from_file_location("m139", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _MigDB:
    def __init__(self, m, colunas=(), tabelas=None, override=None):
        self.tabelas = tabelas if tabelas is not None else {t for t, *_ in m.COLUMNS}
        self.colunas = {
            (t, c): {"TABLE_NAME": t, "COLUMN_NAME": c, "COLUMN_TYPE": "varchar(255)", "IS_NULLABLE": "NO"}
            for t, c, *_ in m.COLUMNS if (t, c) in set(colunas)
        }
        for k, v in (override or {}).items():
            self.colunas[k].update(v)
        self.executed: list[str] = []

    def query(self, sql, params=None):
        if "information_schema.TABLES" in sql:
            return [{"TABLE_NAME": t} for t in self.tabelas]
        return list(self.colunas.values())

    def execute(self, sql, params=None):
        self.executed.append(sql)


def test_m139_cria_colunas_e_faz_backfill_so_de_quem_escrevia():
    m = _m139()
    db = _MigDB(m)
    stmts = [s for s, _ in m.plan(db)]
    assert len(stmts) == 4
    assert stmts[0].startswith("ALTER TABLE mcp_tokens ADD COLUMN write_sections VARCHAR(255) NOT NULL DEFAULT ''")
    assert "UPDATE mcp_tokens SET write_sections" in stmts[1] and stmts[1].endswith("WHERE access = 'write' AND write_sections = ''")
    assert "UPDATE mcp_oauth_requests SET granted_write_sections" in stmts[3]
    assert "FIND_IN_SET('treino', domains), 'treino_ao_vivo,exercicios'" in stmts[1]
    assert "FIND_IN_SET('treino', granted_domains)" in stmts[3]
    assert "alimentos_receitas" not in " ".join(stmts) and "REFERENCES" not in " ".join(stmts)
    m.up(db)
    assert db.executed == stmts


def test_m139_backfill_so_usa_secoes_vigentes_nos_dominios_certos():
    m = _m139()
    for dominio, csv in m.LEGACY_SECTIONS_BY_DOMAIN:
        for secao in csv.split(","):
            assert MCP_WRITE_SECTION_DOMAIN[secao] == dominio


def test_m139_reexecucao_so_roda_os_updates_condicionados():
    m = _m139()
    db = _MigDB(m, colunas=[(t, c) for t, c, *_ in m.COLUMNS])
    stmts = [s for s, _ in m.plan(db)]
    assert len(stmts) == 2 and all(s.startswith("UPDATE") and "_sections = ''" in s for s in stmts)
    m.up(db)
    assert db.executed == stmts


def test_m139_coluna_criada_com_backfill_pendente_refaz_so_o_update():
    m = _m139()
    primeira = [(t, c) for t, c, *_ in m.COLUMNS][:1]  # 1a tabela ja tem a coluna (ALTER commitou, UPDATE falhou)
    stmts = [s for s, _ in m.plan(_MigDB(m, colunas=primeira))]
    assert [s.split()[0] for s in stmts] == ["UPDATE", "ALTER", "UPDATE"]


def test_m139_tipo_divergente_ou_tabela_ausente_levanta_sem_executar():
    m = _m139()
    todas = [(t, c) for t, c, *_ in m.COLUMNS]
    db = _MigDB(m, colunas=todas, override={todas[0]: {"COLUMN_TYPE": "text"}})
    with pytest.raises(m.McpSecoesEscritaError):
        m.up(db)
    assert db.executed == []
    with pytest.raises(m.McpSecoesEscritaError):
        m.plan(_MigDB(m, tabelas=set()))


def test_m139_dry_run_com_tabela_ausente_planeja_sem_levantar():
    m = _m139()
    db = _MigDB(m, tabelas=set())
    db.dry_run = True
    assert len(m.plan(db)) == 4


def test_m139_down_so_dropa_o_que_existe():
    m = _m139()
    todas = [(t, c) for t, c, *_ in m.COLUMNS]
    db = _MigDB(m, colunas=todas[:1])
    m.down(db)
    assert db.executed == [f"ALTER TABLE {todas[0][0]} DROP COLUMN {todas[0][1]}"]
    vazio = _MigDB(m)
    m.down(vazio)
    assert vazio.executed == []


# --------------------------------------------------------------------------- fechamento da rodada 1


def test_tool_de_escrita_ou_previa_sem_secao_nunca_fica_visivel():
    from dataclasses import replace

    rec = McpTokenRecord(1, 1, "user", "write", ("treino", "nutricao", "evolucao"), tuple(MCP_WRITE_SECTIONS))
    escrita = next(t for t in mcp_server.all_tools() if t.write)
    previa = next(t for t in mcp_server.all_tools() if t.preview)
    assert mcp_server._visible(escrita, rec) and mcp_server._visible(previa, rec)
    assert not mcp_server._visible(replace(escrita, section=None), rec)
    assert not mcp_server._visible(replace(previa, section=None), rec)


def test_access_no_corpo_responde_422_com_orientacao():
    from pydantic import ValidationError

    from app.mcp_oauth import DecisaoIn
    from app.mcp_tokens import McpTokenIn

    for modelo, base in ((McpTokenIn, {"name": "x", "domains": ["treino"]}), (DecisaoIn, {"approve": True})):
        with pytest.raises(ValidationError, match="write_sections"):
            modelo(**base, access="write")
        modelo(**base)
