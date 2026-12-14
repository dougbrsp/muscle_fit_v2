"""Servidor MCP somente leitura (#417): protocolo, autenticação, domínios e despacho interno."""

from __future__ import annotations

import json
import logging
from typing import Optional

import pytest
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.testclient import TestClient

from app import mcp_compact, mcp_server, security
from app.mcp_tokens import McpTokenRecord
from app.security import AuthBackendUnavailable, Identity, get_current_identity

def dados(result: dict) -> dict:
    """Dados do resultado: erro nos dois canais; sucesso só no texto (#431), na forma compacta sem perda."""
    if result["isError"]:
        assert json.loads(json.dumps(result["structuredContent"])) == result["structuredContent"]
        return result["structuredContent"]
    assert "structuredContent" not in result
    return mcp_compact.expand(json.loads(result["content"][0]["text"]))


RAW = "mfp_token-de-teste"
RAW_NUTRICAO = "mfp_so-nutricao"
MODERN = {"MCP-Protocol-Version": "2026-07-28"}

RECORDS = {
    RAW: McpTokenRecord(1, 7, "regular", "read", ("treino", "nutricao", "evolucao")),
    RAW_NUTRICAO: McpTokenRecord(2, 7, "regular", "read", ("nutricao",)),
}


def _stub_app() -> FastAPI:
    app = FastAPI()

    @app.get("/nutrition/today")
    def today(user_id: Optional[int] = Query(default=None), identity: Identity = Depends(get_current_identity)):
        if user_id is not None and user_id != identity.user_id:
            raise HTTPException(status_code=403, detail={"error": "forbidden", "message": "Sem permissão."})
        return {"user": identity.user_id, "source": identity.source, "role": identity.role}

    @app.get("/nutrition/days/{local_date}")
    def day(local_date: str, identity: Identity = Depends(get_current_identity)):
        raise HTTPException(status_code=404, detail="Dia não encontrado.")

    @app.get("/workout-plans")
    def plans(limit: int = 20, identity: Identity = Depends(get_current_identity)):
        return {"items": [{"limit": limit}]}

    @app.get("/body-composition")
    def comp(limit: int = Query(default=5, le=10), identity: Identity = Depends(get_current_identity)):
        return [limit]

    return app


@pytest.fixture
def client(monkeypatch):
    def fake_resolve(raw):
        if raw == "mfp_banco-fora":
            raise AuthBackendUnavailable()
        return RECORDS.get(raw)

    stub = _stub_app()
    monkeypatch.setattr(mcp_server, "resolve_mcp_token", fake_resolve)
    monkeypatch.setattr(mcp_server, "_target_app", lambda kind: stub)
    app = FastAPI()
    app.include_router(mcp_server.router)
    c = TestClient(app)
    c.stub = stub
    return c


def rpc(client, method, params=None, *, token=RAW, headers=None, id_=1):
    h = {"Authorization": f"Bearer {token}"} if token else {}
    h.update(headers or {})
    body = {"jsonrpc": "2.0", "id": id_, "method": method}
    if params is not None:
        body["params"] = params
    return client.post("/mcp", json=body, headers=h)


def call(client, name, arguments=None, token=RAW):
    meta = {"io.modelcontextprotocol/protocolVersion": "2026-07-28"}
    headers = {**MODERN, "Mcp-Method": "tools/call", "Mcp-Name": name}
    return rpc(client, "tools/call", {"name": name, "arguments": arguments or {}, "_meta": meta}, token=token, headers=headers)


def test_initialize_negocia_versao_sem_sessao(client):
    r = rpc(client, "initialize", {"protocolVersion": "2025-06-18"})
    assert r.status_code == 200 and "mcp-session-id" not in r.headers
    assert r.json()["result"]["protocolVersion"] == "2025-06-18"
    assert r.json()["result"]["capabilities"] == {"tools": {"listChanged": False}}
    desconhecida = rpc(client, "initialize", {"protocolVersion": "1999-01-01"}).json()["result"]
    assert desconhecida["protocolVersion"] == mcp_server.LEGACY_LATEST_VERSION


def test_notificacao_responde_202_sem_corpo(client):
    r = client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "method": "notifications/initialized"},
        headers={"Authorization": f"Bearer {RAW}"},
    )
    assert r.status_code == 202 and r.content == b""


def test_discover_e_ping(client):
    meta = {"io.modelcontextprotocol/protocolVersion": "2026-07-28"}
    r = rpc(client, "server/discover", {"_meta": meta}, headers={**MODERN, "Mcp-Method": "server/discover"})
    assert r.json()["result"]["supportedVersions"][0] == "2026-07-28"
    assert rpc(client, "ping").json()["result"] == {}  # era legada: sem resultType
    assert rpc(client, "ping", headers={**MODERN, "Mcp-Method": "ping"}).json()["result"] == {"resultType": "complete"}


def test_versao_desconhecida_e_cabecalhos_da_era_nova(client):
    r = rpc(client, "tools/list", headers={"MCP-Protocol-Version": "1999-01-01"})
    assert r.status_code == 400 and r.json()["error"]["code"] == -32022
    assert "2026-07-28" in r.json()["error"]["data"]["supported"]
    sem_metodo = rpc(client, "tools/list", headers=MODERN)
    assert sem_metodo.status_code == 400 and sem_metodo.json()["error"]["code"] == -32020
    divergente = rpc(
        client,
        "tools/list",
        {"_meta": {"io.modelcontextprotocol/protocolVersion": "2025-11-25"}},
        headers={**MODERN, "Mcp-Method": "tools/list"},
    )
    assert divergente.status_code == 400 and divergente.json()["error"]["code"] == -32020


def test_metodo_desconhecido(client):
    legado = rpc(client, "resources/list", headers={"MCP-Protocol-Version": "2025-06-18"})
    assert legado.status_code == 200 and legado.json()["error"]["code"] == -32601
    moderno = rpc(client, "resources/list", headers={**MODERN, "Mcp-Method": "resources/list"})
    assert moderno.status_code == 404 and moderno.json()["error"]["code"] == -32601


def test_tools_list_filtrado_por_dominio(client):
    todos = {t["name"] for t in rpc(client, "tools/list").json()["result"]["tools"]}
    assert {"listar_planos_treino", "nutricao_hoje", "painel_corporal"} <= todos
    so_nutricao = rpc(client, "tools/list", token=RAW_NUTRICAO).json()["result"]["tools"]
    assert {t["name"] for t in so_nutricao} == {
        "nutricao_hoje", "nutricao_dia", "plano_alimentar", "buscar_alimentos", "obter_alimento", "obter_receita",
    }
    assert all(t["annotations"]["readOnlyHint"] for t in so_nutricao)


def test_tools_call_ok_repassa_json_da_rota_com_identidade_do_dono(client):
    r = call(client, "nutricao_hoje").json()["result"]
    assert r["isError"] is False
    assert dados(r) == {"user": 7, "source": "mcp_token", "role": "regular"}
    assert r["content"][0]["text"] == '{"user":7,"source":"mcp_token","role":"regular"}'  # texto canônico, sem espaços
    assert dados(call(client, "listar_planos_treino", {"limit": "3"}).json()["result"]) == {
        "items": [{"limit": 3}]
    }


def test_tools_call_erro_de_rota_vira_is_error(client):
    nf = call(client, "nutricao_dia", {"local_date": "2026-11-30"}).json()["result"]
    assert nf["isError"] and dados(nf) == {
        "status": 404,
        "category": "nao_encontrado",
        "detail": "Dia não encontrado.",
    }
    validacao = call(client, "composicao_corporal", {"limit": 99}).json()["result"]
    assert validacao["isError"] and dados(validacao)["category"] == "validacao"


def test_argumentos_invalidos_nao_chegam_a_rota(client):
    for nome, args in [
        ("nutricao_dia", {"local_date": "2026-13-45"}),
        ("nutricao_dia", {}),
        ("nutricao_dia", {"local_date": "../../auth/me"}),
        ("obter_plano_treino", {"plan_id": "1/../2"}),
        ("listar_planos_treino", {"path": "/auth/me"}),
        ("composicao_corporal", {"user_id": 3}),  # rota só do próprio: não finge atuar sobre aluno
    ]:
        r = call(client, nome, args).json()["result"]
        assert r["isError"] and dados(r)["category"] == "validacao", (nome, args)


def test_ferramenta_fora_do_dominio_ou_inexistente_negada(client):
    r = call(client, "listar_planos_treino", token=RAW_NUTRICAO)
    assert r.json()["error"]["code"] == -32602
    assert call(client, "admin_tudo").json()["error"]["code"] == -32602


def test_user_id_de_terceiro_negado_pelo_rbac_da_rota(client):
    proprio = call(client, "nutricao_hoje", {"user_id": 7}).json()["result"]
    assert proprio["isError"] is False
    r = call(client, "nutricao_hoje", {"user_id": 99}).json()["result"]
    assert r["isError"] and dados(r)["category"] == "permissao"


def test_sem_token_ou_revogado_da_401_com_www_authenticate(client):
    for token in (None, "mfp_revogado", "outro-prefixo"):
        r = rpc(client, "tools/list", token=token)
        assert r.status_code == 401
        challenge = r.headers["www-authenticate"]
        # RFC 6750 3.1: sem token, o desafio nao traz codigo de erro; com token invalido, traz.
        prefixo = 'Bearer error="invalid_token", ' if token else 'Bearer resource_metadata='
        assert challenge.startswith(prefixo) and 'scope="mcp:read"' in challenge
        assert ("error=" in challenge) is bool(token)
        assert 'resource_metadata="http://testserver/.well-known/oauth-protected-resource/mcp"' in challenge


def test_401_em_lambda_sem_base_publica_omite_resource_metadata(client, monkeypatch):
    monkeypatch.delenv("MCP_PUBLIC_BASE_URL", raising=False)
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "musclefit-api-core")
    r = rpc(client, "tools/list", token=None, headers={"X-Forwarded-Host": "evil.com"})
    assert r.status_code == 401 and r.headers["www-authenticate"] == 'Bearer scope="mcp:read"'
    r = rpc(client, "tools/list", token="mfp_revogado", headers={"X-Forwarded-Host": "evil.com"})
    assert r.status_code == 401 and r.headers["www-authenticate"] == 'Bearer error="invalid_token", scope="mcp:read"'


def test_401_usa_a_base_publica_configurada(client, monkeypatch):
    monkeypatch.setenv("MCP_PUBLIC_BASE_URL", "https://api.exemplo.com/")
    r = rpc(client, "tools/list", token=None)
    assert 'resource_metadata="https://api.exemplo.com/.well-known/oauth-protected-resource/mcp"' in r.headers["www-authenticate"]


def test_token_oauth_mfa_autentica_igual_ao_pessoal(client, monkeypatch):
    oauth = {"mfa_valido": McpTokenRecord(9, 7, "regular", "read", ("nutricao",))}
    vistos = []

    def fake_oauth(raw):
        vistos.append(raw)
        return oauth.get(raw)

    monkeypatch.setattr(mcp_server, "resolve_oauth_access_token", fake_oauth)
    ok = call(client, "nutricao_hoje", token="mfa_valido").json()["result"]
    assert not ok["isError"] and dados(ok)["user"] == 7
    # dominio fora do token OAuth: a ferramenta nem aparece, como no token pessoal
    nomes = [t["name"] for t in rpc(client, "tools/list", token="mfa_valido").json()["result"]["tools"]]
    todas = rpc(client, "tools/list").json()["result"]["tools"]
    assert "nutricao_hoje" in nomes and len(nomes) < len(todas)
    assert rpc(client, "tools/list", token="mfa_invalido").status_code == 401
    assert vistos and all(v.startswith("mfa_") for v in vistos)  # mfp_ nunca vai ao resolver OAuth
    assert call(client, "nutricao_hoje").json()["result"]["isError"] is False  # mfp_ inalterado


def test_token_oauth_na_rest_da_401(client, monkeypatch):
    monkeypatch.setattr(security, "_device_identity", lambda raw: None)
    monkeypatch.setattr(security, "_session_identity", lambda raw: None)
    stub = TestClient(client.stub)
    for raw in ("mfa_qualquer", "mfr_qualquer"):
        assert stub.get("/workout-plans", headers={"X-API-Token": raw}).status_code == 401


def test_falha_de_banco_na_autenticacao_e_503(client):
    assert rpc(client, "tools/list", token="mfp_banco-fora").status_code == 503


def test_origin_so_se_permitida(client, monkeypatch):
    h = {"Authorization": f"Bearer {RAW}"}
    body = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    assert client.post("/mcp", json=body, headers={**h, "Origin": "https://evil.example"}).status_code == 403
    monkeypatch.setenv("MCP_ALLOWED_ORIGINS", "https://cliente.example")
    assert client.post("/mcp", json=body, headers={**h, "Origin": "https://cliente.example"}).status_code == 200
    assert client.post("/mcp", json=body, headers=h).status_code == 200


def test_get_delete_e_corpo_invalido(client):
    assert client.get("/mcp").status_code == 405
    assert client.delete("/mcp").status_code == 405
    h = {"Authorization": f"Bearer {RAW}"}
    assert client.post("/mcp", content=b"{", headers=h).status_code == 400
    assert client.post("/mcp", json=[{"jsonrpc": "2.0", "id": 1, "method": "ping"}], headers=h).status_code == 400


def test_token_mfp_na_rest_da_401_e_marcador_sem_contexto_tambem(client):
    stub = TestClient(client.stub)
    assert stub.get("/workout-plans", headers={"X-API-Token": RAW}).status_code == 401
    assert stub.get("/workout-plans", cookies={security.SESSION_COOKIE_NAME: RAW}).status_code == 401
    # Mesmo conhecendo o marcador, fora do despacho (contextvar vazio) não autentica.
    assert stub.get("/workout-plans", headers={"X-API-Token": security._MCP_INTERNAL_MARKER}).status_code == 401


def test_log_tem_ids_e_nunca_token_nem_conteudo(client, caplog):
    with caplog.at_level(logging.INFO, logger="musclefit.events"):
        call(client, "nutricao_hoje")
    linha = next(r.getMessage() for r in caplog.records if mcp_server.MCP_EVENT_TOOL_CALL in r.getMessage())
    evento = json.loads(linha)
    assert evento["token_id"] == 1 and evento["user_id"] == 7 and evento["tool"] == "nutricao_hoje"
    assert evento["status"] == 200 and "duration_ms" in evento
    assert "target_user_id" not in evento  # log_event omite None: sem argumento = o proprio dono
    assert RAW not in linha and "source" not in evento
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="musclefit.events"):
        call(client, "nutricao_hoje", {"user_id": 7})
    linha = next(r.getMessage() for r in caplog.records if mcp_server.MCP_EVENT_TOOL_CALL in r.getMessage())
    assert json.loads(linha)["target_user_id"] == 7


def test_toda_ferramenta_de_leitura_aponta_para_rota_get_real_com_os_mesmos_parametros():
    from app import main, main_engines

    apps = {"core": main.app, "engines": main_engines.app}
    # FastAPI novo agrupa routers em _IncludedRouter (sem path_regex): o OpenAPI do app real e a fonte.
    paths = {nome: a.openapi()["paths"] for nome, a in apps.items()}
    for tool in mcp_server.all_tools():
        if tool.write or tool.preview:
            continue  # escrita: conferida em test_mcp_write_tools.py; prévia: test_mcp_exercise_tools.py
        op = paths[tool.app].get(tool.path, {}).get("get")
        assert op is not None, f"{tool.name}: GET {tool.path} não existe em {tool.app}"
        reais = {p["name"] for p in op.get("parameters", []) if p["in"] == "query"}
        for p in tool.params:
            if p.in_path:
                assert "{" + p.name + "}" in tool.path, f"{tool.name}: {p.name} fora do template"
            else:
                assert p.name in reais, f"{tool.name}: parâmetro {p.name} inexistente em GET {tool.path}"


def test_inteiros_enormes_ou_fora_da_faixa_viram_erro_de_argumento(client):
    for valor in ("9" * 5000, "9" * 19, 2**63, -1, "-1"):
        r = call(client, "listar_planos_treino", {"limit": valor}).json()["result"]
        assert r["isError"] and dados(r)["category"] == "validacao", valor
    assert call(client, "historico_sessoes_treino", {"days": "9" * 5000}).json()["result"]["isError"]
    assert call(client, "medidas_corporais", {"offset": "9" * 5000}).json()["result"]["isError"]


def test_rota_que_levanta_excecao_vira_erro_500_generico(client, monkeypatch):
    async def quebrado(scope, receive, send):
        raise RuntimeError("segredo interno")

    monkeypatch.setattr(mcp_server, "_target_app", lambda kind: quebrado)
    r = call(client, "nutricao_hoje").json()["result"]
    assert r["isError"] and dados(r)["status"] == 500
    assert "segredo" not in json.dumps(r)


def test_rota_lenta_vira_504(client, monkeypatch):
    import asyncio

    async def lenta(scope, receive, send):
        await asyncio.sleep(5)

    monkeypatch.setattr(mcp_server, "DISPATCH_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(mcp_server, "_target_app", lambda kind: lenta)
    r = call(client, "nutricao_hoje").json()["result"]
    assert r["isError"] and dados(r)["status"] == 504


def test_compactacao_lenta_estoura_o_prazo_e_vira_504(client, monkeypatch):
    import time

    # rota rapida; o estouro acontece so na compactacao da leitura
    monkeypatch.setattr(mcp_server, "DISPATCH_TIMEOUT_SECONDS", 0.15)
    monkeypatch.setattr(mcp_compact, "compact", lambda payload: (time.sleep(0.3), payload)[1])
    r = call(client, "nutricao_hoje").json()["result"]
    assert r["isError"] and dados(r)["status"] == 504


def test_import_preguicoso_lento_entra_no_mesmo_prazo_e_vira_504(client, monkeypatch):
    import time

    def import_lento(kind):
        time.sleep(0.5)
        return client.stub

    monkeypatch.setattr(mcp_server, "DISPATCH_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(mcp_server, "_target_app", import_lento)
    r = call(client, "nutricao_hoje").json()["result"]
    assert r["isError"] and dados(r)["status"] == 504


def test_redirecionamento_3xx_vira_erro_de_ferramenta(client, monkeypatch):
    from fastapi.responses import RedirectResponse

    stub = FastAPI()
    stub.get("/nutrition/today")(lambda: RedirectResponse("/x", status_code=307))
    monkeypatch.setattr(mcp_server, "_target_app", lambda kind: stub)
    r = call(client, "nutricao_hoje").json()["result"]
    assert r["isError"] and dados(r)["status"] == 307
    detail = dados(r)["detail"]
    assert detail and "null" not in detail and "null" not in r["content"][0]["text"]
    assert "307" in detail


def test_corpo_da_rota_e_interrompido_ao_passar_do_teto_durante_o_envio(client, monkeypatch):
    chunks_enviados = []

    async def grande(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        for _ in range(50):
            chunks_enviados.append(1)
            await send({"type": "http.response.body", "body": b"x" * 100, "more_body": True})

    monkeypatch.setattr(mcp_server, "MAX_RPC_RESPONSE_BYTES", 250)
    monkeypatch.setattr(mcp_server, "_target_app", lambda kind: grande)
    r = call(client, "nutricao_hoje").json()["result"]
    assert dados(r)["status"] == 413 and "reduza" in dados(r)["detail"]
    assert len(chunks_enviados) == 3  # parou no terceiro bloco, sem acumular o resto


def test_corpo_da_requisicao_acima_do_teto_vira_413(client, monkeypatch):
    monkeypatch.setattr(mcp_server, "MAX_RPC_REQUEST_BYTES", 100)
    h = {"Authorization": f"Bearer {RAW}"}
    grande = {"jsonrpc": "2.0", "id": 1, "method": "ping", "params": {"x": "y" * 500}}
    assert client.post("/mcp", json=grande, headers=h).status_code == 413
    # Sem Content-Length (corpo em blocos): o limite vale sobre o corpo lido.
    assert client.post("/mcp", content=iter([b"a" * 60, b"b" * 60]), headers=h).status_code == 413
    assert rpc(client, "ping").status_code == 200


def test_resposta_acima_do_teto_vira_erro_pedindo_para_reduzir(client, monkeypatch):
    monkeypatch.setattr(mcp_server, "MAX_RPC_RESPONSE_BYTES", 10)
    r = call(client, "nutricao_hoje").json()["result"]
    assert r["isError"] and dados(r)["status"] == 413
    assert "reduza" in dados(r)["detail"]


def test_envelope_final_acima_do_teto_mesmo_com_corpo_da_rota_abaixo(client, monkeypatch):
    stub = FastAPI()
    stub.get("/nutrition/today")(lambda: {"texto": '"' * 1000})  # rota ~2 KB (< 3000); no envelope cada " vira \" (~4 KB)
    monkeypatch.setattr(mcp_server, "_target_app", lambda kind: stub)
    monkeypatch.setattr(mcp_server, "MAX_RPC_RESPONSE_BYTES", 3000)
    resp = call(client, "nutricao_hoje")
    r = resp.json()["result"]
    assert r["isError"] and dados(r)["status"] == 413 and "reduza" in dados(r)["detail"]  # 413 vem do envelope
    assert len(resp.content) < 3000


def test_acima_do_teto_nao_compacta(monkeypatch):
    import asyncio
    import time

    chamadas = []

    def boom(_):
        chamadas.append(1)
        raise AssertionError("compactou resposta que ja estoura o teto")

    monkeypatch.setattr(mcp_compact, "compact", boom)
    monkeypatch.setattr(mcp_server, "MAX_RPC_RESPONSE_BYTES", 10)
    r = asyncio.run(mcp_server._read_result(200, {"texto": "x" * 100}, time.monotonic() + 5))
    assert not chamadas
    final = json.loads(mcp_server._rpc_result(1, r).body)["result"]  # o 413 de tamanho sai do envelope
    assert final["isError"] and final["structuredContent"]["status"] == 413
    # multibyte: len(str) = 8 <= teto, mas bytes UTF-8 = 14 > teto
    asyncio.run(mcp_server._read_result(200, "é" * 6, time.monotonic() + 5))
    assert not chamadas


def test_compactacao_acima_do_prazo_devolve_504(monkeypatch):
    import asyncio
    import time

    monkeypatch.setattr(mcp_compact, "compact", lambda p: time.sleep(0.3) or p)
    r = asyncio.run(mcp_server._read_result(200, {"a": 1}, time.monotonic() + 0.05))
    assert r["isError"] and r["structuredContent"]["status"] == 504


def test_compactacao_que_falha_cai_no_json_puro(monkeypatch, caplog):
    import asyncio
    import time

    def boom(_):
        raise ValueError("falhou")

    monkeypatch.setattr(mcp_compact, "compact", boom)
    payload = {"a": 1}
    with caplog.at_level(logging.WARNING):
        r = asyncio.run(mcp_server._read_result(200, payload, time.monotonic() + 5))
    assert r["content"][0]["text"] == mcp_server._dumps(payload)
    assert "mcp_compact falhou" in caplog.text


def test_resposta_que_estourava_so_pela_copia_duplicada_agora_cabe(client, monkeypatch):
    # Antes (#431) o envelope levava o JSON 2x (text + structuredContent): ~4 KB para ~2 KB de dado.
    stub = FastAPI()
    stub.get("/nutrition/today")(lambda: {"texto": "ã" * 1000})
    monkeypatch.setattr(mcp_server, "_target_app", lambda kind: stub)
    monkeypatch.setattr(mcp_server, "MAX_RPC_RESPONSE_BYTES", 3000)
    resp = call(client, "nutricao_hoje")
    r = resp.json()["result"]
    assert r["isError"] is False and dados(r) == {"texto": "ã" * 1000}
    assert len(resp.content) <= 3000

def test_metodo_desconhecido_era_moderna_so_por_meta(client):
    meta = {"io.modelcontextprotocol/protocolVersion": "2026-07-28"}
    r = rpc(client, "resources/list", {"_meta": meta}, headers={"Mcp-Method": "resources/list"})
    assert r.json()["error"]["code"] == -32601
    assert r.status_code == 404


def test_app_principal_registra_mcp_e_mcp_tokens():
    from app import main

    # /mcp tem include_in_schema=False e o FastAPI aninha routers (_IncludedRouter): prova pelo comportamento.
    assert TestClient(main.app).post("/mcp", json={}).status_code == 401  # 404 = rota nao registrada
    assert "/mcp-tokens" in main.app.openapi()["paths"]


def test_resposta_nao_json_da_rota(client, monkeypatch):
    from fastapi.responses import PlainTextResponse

    stub = FastAPI()
    stub.get("/nutrition/today")(lambda: PlainTextResponse("<html>"))
    monkeypatch.setattr(mcp_server, "_target_app", lambda kind: stub)
    r = call(client, "nutricao_hoje").json()["result"]
    assert dados(r)["detail"] == "Resposta da rota não é JSON."


def test_despacho_ponta_a_ponta_contra_o_app_real_usa_contextvar_e_rbac_reais(monkeypatch):
    from app import body_composition, main
    from app.access import service as access_service
    from tests.unit.test_catalogos_exercicios_permissoes_rbac import FakePermissoes, _Conn

    class Conn(_Conn):
        def cursor(self):
            cur = super().cursor()
            cur.fetchall = lambda: [{"id": 1, "weight_kg": 80}]
            return cur

    perms = FakePermissoes()
    monkeypatch.setattr(access_service, "_db", perms)
    monkeypatch.setattr(body_composition, "_connect", lambda: Conn([]))
    monkeypatch.setattr(mcp_server, "resolve_mcp_token", lambda raw: RECORDS.get(raw))
    monkeypatch.setattr(mcp_server, "_target_app", lambda kind: main.app)
    mcp = FastAPI()
    mcp.include_router(mcp_server.router)
    c = TestClient(mcp)

    ok = call(c, "composicao_corporal", {"limit": 5}).json()["result"]
    assert ok["isError"] is False and dados(ok) == {"items": [{"id": 1, "weight_kg": 80}]}
    assert 7 in {q[0] for q in perms.consultas}  # RBAC real consultou as permissões do dono do token

    # Sem permissão (usuário sem grupo): o RBAC real da rota nega.
    monkeypatch.setitem(RECORDS, "mfp_sem-grupo", McpTokenRecord(3, 9, "regular", "read", ("evolucao",)))
    negado = call(c, "composicao_corporal", token="mfp_sem-grupo").json()["result"]
    assert negado["isError"] and dados(negado)["category"] == "permissao"
