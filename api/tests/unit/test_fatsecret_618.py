"""FatSecret (#618, edicao Basic): dominio, transporte e rotas, tudo com respostas simuladas e sem rede."""

from __future__ import annotations

import json
from datetime import date, datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import external_food_sources as ext
from app import nutrition_external_foods as rotas
from app import nutrition_foods as foods_mod
from app.domain.nutrition import external_sources as fontes
from app.security import Identity, get_current_identity
from tests.support.nutrition_foods_fake import FakeFoodsDB

pytestmark = pytest.mark.usefixtures("permissoes_por_papel")

FALSO_ID, FALSO_SEGREDO = "id-falso", "segredo-falso"
ALUNO = 2


def _serving(**kw):
    base = {"serving_id": "10", "serving_description": "1 cup", "metric_serving_amount": "200.000",
            "metric_serving_unit": "g", "is_default": "1", "calories": "100", "carbohydrate": "20", "protein": "4",
            "fat": "1", "saturated_fat": "0.5", "sodium": "50", "cholesterol": "5"}
    base.update(kw)
    return base


def _food(*servings):
    return {"food": {"food_id": "33691", "food_name": "Oatmeal", "food_type": "Generic",
                     "servings": {"serving": list(servings) if len(servings) != 1 else servings[0]}}}


# ---------------------------------------------------------------------------
# Dominio
# ---------------------------------------------------------------------------


def test_conversao_base_100_g_e_campo_ausente_none():
    alimento = fontes.map_fatsecret_food(_food(_serving()), "33691")
    assert alimento.ok and alimento.source.value == "fatsecret" and alimento.source_id == "33691"
    assert alimento.basis.value == "g"
    assert alimento.values["energy_kcal"] == 50.0 and alimento.values["sodium_mg"] == 25.0
    assert alimento.values["fiber_g"] is None and alimento.values["added_sugars_g"] is None  # nunca 0
    assert "1 cup" in alimento.citation and "200 g" in alimento.citation and "Powered by fatsecret" in alimento.citation
    assert alimento.values["serving_size"] == 200.0 and alimento.household_measure == "1 cup"


def test_conversao_ml_e_porcao_padrao_preferida():
    nao_padrao = _serving(serving_id="1", is_default="0", metric_serving_amount="100", calories="10")
    padrao = _serving(serving_id="2", metric_serving_unit="ml", metric_serving_amount="250", calories="125")
    alimento = fontes.map_fatsecret_food(_food(nao_padrao, padrao))
    assert alimento.basis.value == "ml" and alimento.values["energy_kcal"] == 50.0


def test_sem_porcao_metrica_e_recusado():
    alimento = fontes.map_fatsecret_food(_food(_serving(metric_serving_unit="oz")))
    assert not alimento.ok and fontes.ERR_FATSECRET_NO_METRIC_SERVING in alimento.errors


def test_busca_um_item_como_objeto_e_lista():
    um = {"foods": {"total_results": "1", "food": {"food_id": "1", "food_name": "A", "food_description": "Per 1g - Calories: 1kcal"}}}
    assert fontes.fatsecret_search_result(um)["items"][0]["description"].startswith("Per 1g")
    dois = {"foods": {"food": [{"food_id": "1", "food_name": "A"}, {"food_id": "2", "food_name": "B", "brand_name": "X"}]}}
    assert [i["food_id"] for i in fontes.fatsecret_search_result(dois)["items"]] == ["1", "2"]
    assert fontes.fatsecret_search_result({})["items"] == []


@pytest.mark.parametrize("codigo,classe", [
    (105, "renew_token"), (106, "renew_token"), (107, "unavailable"), (108, "quota"), (109, "quota"),
    (110, "unavailable"), (111, "unavailable"), (101, "bad_request"), (102, "not_found"), (201, "not_found"),
    (202, "not_found"), (301, "credentials"), (350, "credentials"), ("x", "bad_request"),
])
def test_classes_de_erro(codigo, classe):
    assert fontes.fatsecret_error_class(codigo).value == classe


def test_teto_diario_abaixo_do_limite_da_basic():
    assert fontes.FATSECRET_DAILY_CALL_LIMIT < 5000
    assert fontes.fatsecret_calls_allowed(fontes.FATSECRET_DAILY_CALL_LIMIT - 1)
    assert not fontes.fatsecret_calls_allowed(fontes.FATSECRET_DAILY_CALL_LIMIT)


# ---------------------------------------------------------------------------
# Transporte
# ---------------------------------------------------------------------------


class Rede:
    """Troca `_request_json`: devolve respostas em fila e guarda as chamadas (sem rede)."""

    def __init__(self):
        self.fila: list = []
        self.chamadas: list[dict] = []
        self.tokens = 0

    def __call__(self, source, operation, method, url, *, headers, body=None, form=None, timeout=None):
        self.chamadas.append({"op": operation, "url": url, "headers": dict(headers), "form": form, "timeout": timeout})
        if operation == "token":
            self.tokens += 1
            return {"access_token": f"tok{self.tokens}", "expires_in": 86400, "token_type": "Bearer"}
        resposta = self.fila.pop(0)
        if isinstance(resposta, Exception):
            raise resposta
        return resposta


@pytest.fixture
def rede(monkeypatch):
    r = Rede()
    relogio = {"t": 1000.0}
    monkeypatch.setattr(ext, "_request_json", r)
    monkeypatch.setattr(ext, "_clock", lambda: relogio["t"])
    monkeypatch.setattr(ext, "_utc_today", lambda: date(2026, 12, 20))
    monkeypatch.setattr(ext, "_fs_token", None)
    monkeypatch.setattr(ext, "_fs_search_cache", {})
    monkeypatch.setattr(ext, "_fs_calls", (None, 0))
    monkeypatch.setattr(ext, "_fs_blocked_until", 0.0)
    monkeypatch.setattr(ext, "_fs_user_searches", {})
    monkeypatch.setattr(ext, "_fs_user_details", {})
    monkeypatch.setenv(ext.FATSECRET_CLIENT_ID_ENV, FALSO_ID)
    monkeypatch.setenv(ext.FATSECRET_CLIENT_SECRET_ENV, FALSO_SEGREDO)
    r.relogio = relogio
    return r


OK = {"foods": {"total_results": "1", "food": {"food_id": "1", "food_name": "Rice"}}}


def test_token_em_cache_e_renovado_apos_expirar(rede):
    rede.fila += [OK, OK]
    ext.fatsecret_search("rice")
    ext.fatsecret_search("beans")  # outro termo: nova chamada, mesmo token
    assert rede.tokens == 1
    token_call = rede.chamadas[0]
    assert token_call["form"] == {"grant_type": "client_credentials", "scope": "basic"}
    assert token_call["headers"]["Authorization"].startswith("Basic ")
    assert rede.chamadas[1]["headers"]["Authorization"] == "Bearer tok1"
    assert rede.chamadas[1]["timeout"] == ext.FATSECRET_HTTP_TIMEOUT_SECONDS
    rede.relogio["t"] += 86400 - fontes.FATSECRET_TOKEN_MARGIN_SECONDS + 1
    rede.fila.append(OK)
    ext.fatsecret_search("oats")
    assert rede.tokens == 2


def test_105_renova_o_token_uma_vez_e_repete(rede):
    rede.fila += [{"error": {"code": 106, "message": "x"}}, OK]
    assert ext.fatsecret_search("rice") == OK
    assert rede.tokens == 2
    assert rede.chamadas[-1]["headers"]["Authorization"] == "Bearer tok2"


def test_105_duas_vezes_vira_indisponivel(rede):
    rede.fila += [{"error": {"code": 105}}, {"error": {"code": 105}}]
    with pytest.raises(ext.ExternalSourceError) as e:
        ext.fatsecret_search("rice")
    assert e.value.kind == ext.KIND_UNAVAILABLE


@pytest.mark.parametrize("codigo,kind", [
    (107, ext.KIND_UNAVAILABLE), (110, ext.KIND_UNAVAILABLE), (111, ext.KIND_UNAVAILABLE), (101, ext.KIND_BAD_GATEWAY),
    (201, ext.KIND_NOT_FOUND), (202, ext.KIND_NOT_FOUND), (301, ext.KIND_NOT_CONFIGURED),
])
def test_erros_mapeados(rede, codigo, kind):
    rede.fila.append({"error": {"code": codigo}})
    with pytest.raises(ext.ExternalSourceError) as e:
        ext.fatsecret_food("1")
    assert e.value.kind == kind


def test_108_bloqueia_novas_chamadas(rede):
    rede.fila.append({"error": {"code": 108}})
    with pytest.raises(ext.ExternalSourceError):
        ext.fatsecret_search("rice")
    antes = len(rede.chamadas)
    with pytest.raises(ext.ExternalSourceError):
        ext.fatsecret_search("beans")
    assert len(rede.chamadas) == antes  # nao chamou a API
    rede.relogio["t"] += fontes.FATSECRET_USAGE_BLOCK_SECONDS + 1
    rede.fila.append(OK)
    assert ext.fatsecret_search("beans") == OK


def test_cache_da_busca_por_termo_normalizado_e_ttl(rede):
    rede.fila += [OK, OK]
    ext.fatsecret_search("  Brown   RICE ")
    ext.fatsecret_search("brown rice")
    assert [c["op"] for c in rede.chamadas].count("search") == 1
    rede.relogio["t"] += fontes.FATSECRET_SEARCH_CACHE_TTL_SECONDS + 1
    ext.fatsecret_search("brown rice")
    assert [c["op"] for c in rede.chamadas].count("search") == 2


def test_despejo_com_cache_cheio(rede, monkeypatch):
    monkeypatch.setattr(fontes, "FATSECRET_SEARCH_CACHE_MAX_ENTRIES", 2)
    rede.fila += [OK, OK, OK]
    ext.fatsecret_search("a")
    rede.relogio["t"] += 1
    ext.fatsecret_search("b")
    rede.relogio["t"] += 1
    ext.fatsecret_search("c")  # despeja o mais antigo ("a") sob o lock
    assert set(ext._fs_search_cache) == {"b", "c"}


def test_detalhe_conta_por_usuario_e_dia_e_trava_no_teto(rede, monkeypatch):
    monkeypatch.setattr(fontes, "FATSECRET_DETAIL_CALLS_PER_USER_DAY", 2)
    assert ext.count_fatsecret_detail(7) and ext.count_fatsecret_detail(7)
    assert not ext.count_fatsecret_detail(7) and ext.count_fatsecret_detail(8)
    monkeypatch.setattr(ext, "_utc_today", lambda: date(2026, 12, 21))
    assert ext.count_fatsecret_detail(7)


def test_falha_serve_o_cache_vencido(rede):
    rede.fila += [OK, {"error": {"code": 107}}]
    ext.fatsecret_search("rice")
    rede.relogio["t"] += fontes.FATSECRET_SEARCH_CACHE_TTL_SECONDS + 1
    assert ext.fatsecret_search("rice") == OK


def test_teto_diario_nao_chama_a_api(rede, monkeypatch):
    monkeypatch.setattr(ext, "_fs_calls", (date(2026, 12, 20), fontes.FATSECRET_DAILY_CALL_LIMIT))
    with pytest.raises(ext.ExternalSourceError) as e:
        ext.fatsecret_search("rice")
    assert e.value.kind == ext.KIND_UNAVAILABLE and rede.chamadas == []
    monkeypatch.setattr(ext, "_utc_today", lambda: date(2026, 12, 21))  # novo dia zera o contador
    rede.fila.append(OK)
    assert ext.fatsecret_search("rice") == OK


def test_sem_credencial_nao_configurado(rede, monkeypatch):
    monkeypatch.delenv(ext.FATSECRET_CLIENT_SECRET_ENV)
    with pytest.raises(ext.ExternalSourceError) as e:
        ext.ensure_fatsecret_configured()
    assert e.value.kind == ext.KIND_NOT_CONFIGURED


def test_nada_sensivel_no_log(rede, monkeypatch, caplog):
    logs: list[dict] = []
    monkeypatch.setattr(ext, "log_event", lambda evento, **campos: logs.append({"e": evento, **campos}))
    rede.fila.append({"error": {"code": 107}})
    with pytest.raises(ext.ExternalSourceError):
        ext.fatsecret_search("rice")
    texto = json.dumps(logs) + caplog.text
    for proibido in (FALSO_ID, FALSO_SEGREDO, "tok1", "Bearer", "Basic"):
        assert proibido not in texto


# ---------------------------------------------------------------------------
# Rotas
# ---------------------------------------------------------------------------


@pytest.fixture
def db(monkeypatch):
    banco = FakeFoodsDB()
    monkeypatch.setattr(foods_mod, "get_conn", banco.conn)
    for modulo in (foods_mod, rotas):
        monkeypatch.setattr(modulo, "require_food_tables", lambda cur: None)
    return banco


def _client(role="regular"):
    app = FastAPI()
    app.include_router(rotas.router)
    app.dependency_overrides[get_current_identity] = lambda: Identity(user_id=ALUNO, role=role, source="session")
    return TestClient(app, raise_server_exceptions=False)


def test_rota_busca_ok(monkeypatch):
    monkeypatch.setattr(ext, "ensure_fatsecret_configured", lambda: None)
    monkeypatch.setattr(ext, "fatsecret_search", lambda termo, uid=None: OK)
    corpo = _client().get("/nutrition/foods/fatsecret/search?q=rice").json()
    assert corpo["unavailable"] is False and corpo["items"][0]["food_id"] == "1"
    assert corpo["attribution"]["text"] == "Powered by fatsecret"


def test_rota_busca_degrada_sem_configurar_e_em_qualquer_falha(monkeypatch):
    for var in (ext.FATSECRET_CLIENT_ID_ENV, ext.FATSECRET_CLIENT_SECRET_ENV):
        monkeypatch.delenv(var, raising=False)
    r = _client().get("/nutrition/foods/fatsecret/search?q=rice")
    assert r.status_code == 200 and r.json()["items"] == [] and r.json()["unavailable"] is True

    monkeypatch.setattr(ext, "ensure_fatsecret_configured", lambda: None)

    def _falha(termo, uid=None):
        raise ext.ExternalSourceError(ext.SOURCE_FATSECRET, ext.KIND_TIMEOUT)

    monkeypatch.setattr(ext, "fatsecret_search", _falha)
    r = _client().get("/nutrition/foods/fatsecret/search?q=rice")
    assert r.status_code == 200 and r.json()["unavailable"] is True


def test_rota_importacao_grava_e_e_idempotente(db, monkeypatch):
    monkeypatch.setattr(ext, "ensure_fatsecret_configured", lambda: None)
    chamadas = []
    monkeypatch.setattr(ext, "fatsecret_food", lambda fid: chamadas.append(fid) or _food(_serving()))
    r = _client().post("/nutrition/foods/fatsecret/33691/import")
    assert r.status_code == 201, r.text
    corpo = r.json()
    assert corpo["source"] == "fatsecret" and corpo["source_id"] == "33691" and corpo["created"] is True
    assert "Powered by fatsecret" in corpo["citation"] and corpo["per_100"]["energy_kcal"] == 50.0
    r2 = _client().post("/nutrition/foods/fatsecret/33691/import")
    assert r2.status_code == 200 and r2.json()["created"] is False and chamadas == ["33691"]


def test_rota_importacao_sem_porcao_metrica_422_e_id_invalido_422(db, monkeypatch):
    monkeypatch.setattr(ext, "ensure_fatsecret_configured", lambda: None)
    monkeypatch.setattr(ext, "fatsecret_food", lambda fid: _food(_serving(metric_serving_unit="oz")))
    r = _client().post("/nutrition/foods/fatsecret/1/import")
    assert r.status_code == 422 and r.json()["detail"]["error"] == "invalid_external_food"
    assert _client().post("/nutrition/foods/fatsecret/abc/import").status_code == 422


def test_teto_de_busca_por_usuario_so_conta_cache_miss(rede, monkeypatch):
    monkeypatch.setattr(fontes, "FATSECRET_SEARCHES_PER_USER_DAY", 2)
    rede.fila += [OK, OK]
    ext.fatsecret_search("rice", 1)
    ext.fatsecret_search("rice", 1)  # cache hit: nao conta
    ext.fatsecret_search("beans", 1)
    n = len(rede.chamadas)
    with pytest.raises(ext.ExternalSourceError):
        ext.fatsecret_search("oats", 1)
    assert len(rede.chamadas) == n  # nao chamou a API
    rede.fila.append(OK)
    assert ext.fatsecret_search("oats", 2) == OK  # outro usuario nao e afetado


def test_rota_busca_teto_por_usuario_vira_unavailable(monkeypatch):
    monkeypatch.setattr(ext, "ensure_fatsecret_configured", lambda: None)

    def _teto(termo, uid=None):
        raise ext.ExternalSourceError("fatsecret", "unavailable")

    monkeypatch.setattr(ext, "fatsecret_search", _teto)
    r = _client().get("/nutrition/foods/fatsecret/search?q=rice")
    assert r.status_code == 200 and r.json()["unavailable"] is True


def test_rota_importacao_teto_por_usuario_429_e_existente_nao_conta(db, monkeypatch):
    monkeypatch.setattr(fontes, "FATSECRET_IMPORTS_PER_USER_DAY", 1)
    monkeypatch.setattr(rotas, "_off_day_start", lambda conn, user_id: datetime(2000, 1, 1))
    monkeypatch.setattr(ext, "ensure_fatsecret_configured", lambda: None)
    chamadas = []
    monkeypatch.setattr(ext, "fatsecret_food", lambda fid: chamadas.append(fid) or _food(_serving()))
    assert _client().post("/nutrition/foods/fatsecret/33691/import").status_code == 201
    r = _client().post("/nutrition/foods/fatsecret/2/import")
    assert r.status_code == 429 and r.json()["detail"]["error"] == "fatsecret_daily_limit"
    assert chamadas == ["33691"]
    assert _client().post("/nutrition/foods/fatsecret/33691/import").status_code == 200  # ja existe: nao conta


def test_rota_importacao_429_no_teto_de_chamadas_de_detalhe(db, monkeypatch):
    monkeypatch.setattr(ext, "ensure_fatsecret_configured", lambda: None)
    monkeypatch.setattr(ext, "count_fatsecret_detail", lambda uid: False)
    chamadas = []
    monkeypatch.setattr(ext, "fatsecret_food", lambda fid: chamadas.append(fid))
    r = _client().post("/nutrition/foods/fatsecret/33691/import")
    assert r.status_code == 429 and chamadas == []
    assert fontes.ERR_FATSECRET_DAILY_LIMIT in r.text
