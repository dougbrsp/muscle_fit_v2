"""#643 E2a: serviço da divergência (`app.nutrition_expenditure_check`), rota e retrato no check-in, sem banco real.
A conta é do motor (`test_nutricao_divergencia_643.py`); aqui só a carga, o alinhamento por dia e o isolamento."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

import pytest

from app import nutrition_checkins as ck_mod
from app import nutrition_expenditure_check as ec_mod
from app import nutrition_targets_service as svc
from app.db import DataApiError
from app.domain.nutrition import expenditure_check as check_mod
from tests.support.nutrition_checkins_fake import FakeCheckinConn, FakeCheckinCursor
from tests.unit.test_nutrition_checkins_routes import (
    ADMIN, ALUNO, HOJE, OUTRO, SEMANA, _client as _client_checkin, _publicar, _semana_completa, db as _db_checkin,
)

pytestmark = pytest.mark.usefixtures("permissoes_por_papel")

ROTA = "/nutrition/expenditure-check"
DIAS = [HOJE - timedelta(days=i) for i in range(28, 0, -1)]
db_checkin = _db_checkin  # fixture do check-in (mesmo banco em memória)


@pytest.fixture
def db(db_checkin, monkeypatch):
    monkeypatch.setattr(ec_mod, "get_conn", db_checkin.conn)
    monkeypatch.setattr(ec_mod, "_today_for", lambda conn, user_id: db_checkin.hoje)
    for nome in ("require_nutrition_tables", "require_diary_tables"):
        monkeypatch.setattr(ec_mod, nome, lambda cur: None)
    return db_checkin


@pytest.fixture
def sqls(monkeypatch):
    lidos: list[str] = []
    original = FakeCheckinCursor.execute

    def _execute(self, sql, params=None):
        lidos.append(sql.lstrip())
        return original(self, sql, params)

    monkeypatch.setattr(FakeCheckinCursor, "execute", _execute)
    return lidos


@pytest.fixture
def dias_do_motor(monkeypatch):
    vistos: list = []
    original = check_mod.check_expenditure

    def _espia(dias, massa_gorda, base):
        vistos.append((list(dias), massa_gorda, base))
        return original(dias, massa_gorda, base)

    monkeypatch.setattr(check_mod, "check_expenditure", _espia)
    return vistos


def _client(role: str = "regular", user_id: int = ALUNO):
    cliente = _client_checkin(role, user_id)
    cliente.app.include_router(ec_mod.router)
    return cliente


def _refeicao(dia, gramas: float = 500.0) -> int:
    """`Mix calórico`: 4 kcal/g."""
    from tests.unit import test_nutrition_checkins_routes as ck_tests

    resposta = ck_tests._client().post("/nutrition/meals", json={
        "local_date": dia.isoformat(), "meal_slot": "dinner",
        "items": [{"food_id": _refeicao.food, "quantity": gramas, "unit": "g"}]})
    assert resposta.status_code == 201, resposta.text
    return resposta.json()


def _peso(dia) -> float:
    """Oscila em torno de 80 kg: sem variação a margem é zero e a janela sai sem dados."""
    return (80.0, 80.2, 79.8)[DIAS.index(dia) % 3]


def _kcal(dia) -> int:
    return (2000, 2100, 1900)[DIAS.index(dia) % 3]


def _historico(db, *, sem=(), **plano):
    """Plano, 28 pesagens quase estáveis e 28 dias com refeição completa (menos `sem`)."""
    _publicar(db, strategy="maintenance", **plano)
    _semana_completa(db, dias_com_refeicao=0)
    _refeicao.food = db.mix
    for linha in db.composition:
        if linha["local_date"] in DIAS:
            linha["weight_kg"] = Decimal(str(_peso(linha["local_date"])))
    for dia in DIAS:
        if dia not in sem:
            _refeicao(dia, _kcal(dia) / 4)


def _quadro(role: str = "regular", user_id: int = ALUNO, query: str = ""):
    resposta = _client(role, user_id).get(ROTA + query)
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def test_rota_no_app_real_exige_autenticacao():
    from fastapi.testclient import TestClient

    from app.main import app

    assert ROTA in app.openapi()["paths"]
    assert TestClient(app, raise_server_exceptions=False).get(ROTA).status_code in (401, 403)


def test_carga_alinhada_por_dia_fechado_e_calculada_com_numeros(db, dias_do_motor):
    sem_refeicao, refeed, outlier = DIAS[-3], DIAS[-5], DIAS[-7]
    _historico(db, sem={sem_refeicao})
    db.phase_periods.append(
        {"id": 1, "user_id": ALUNO, "kind": "refeed", "starts_on": refeed, "ends_on": refeed, "cancelled_at": None}
    )
    _publicar(db, strategy="cutting", inicio=HOJE - timedelta(days=60))  # fase só é lida em plano de cutting/adaptativo
    next(r for r in db.composition if r["local_date"] == outlier)["weight_kg"] = 95
    _refeicao(HOJE)  # hoje não é dia fechado

    corpo = _quadro()

    dias, massa_gorda, base = dias_do_motor[-1]
    por_dia = {d.day: d for d in dias}
    assert [d.day for d in dias] == DIAS
    assert por_dia[DIAS[0]].intake_kcal == _kcal(DIAS[0]) and por_dia[DIAS[0]].weight_kg == _peso(DIAS[0])  # o mais antigo entra
    assert por_dia[sem_refeicao].intake_kcal is None and por_dia[sem_refeicao].weight_kg == _peso(sem_refeicao)
    assert por_dia[refeed].intake_kcal == _kcal(refeed) and por_dia[refeed].weight_kg is None
    assert por_dia[outlier].weight_kg is None
    assert massa_gorda == pytest.approx(16.0) and base.algorithm_version

    cur = db.conn().cursor()
    planos = svc.load_published_plans(cur, ALUNO)
    settings = planos.for_day(HOJE)[1]
    entradas = svc.load_user_inputs(cur, ALUNO, DIAS[0], HOJE, HOJE, [settings], planos)
    assert [d.estimated_kcal for d in dias] == [
        svc.compute_day_raw(entradas, settings, dia, HOJE).target.tdee.kcal for dia in DIAS
    ]

    assert corpo["applicable"] is True and corpo["unavailable_label"] is None and corpo["today"] == HOJE.isoformat()
    for janela in corpo["check"]["windows"]:
        assert janela["status"] != "insufficient_data", janela
        assert janela["divergence_kcal"] is not None and janela["implied_kcal"] == pytest.approx(2000, abs=100)
    assert corpo["check"]["shadow_base"]


def test_neat_sem_passos_o_dia_vai_sem_gasto_estimado(db, dias_do_motor, monkeypatch):
    monkeypatch.setattr(svc, "has_cardio_forecast_dismissals_table", lambda cur: False)  # sem a 147 no fake
    monkeypatch.setattr(svc, "load_steps_by_day", lambda cur, uid, inicio, fim: {})  # nenhum dia com passos registrados
    _historico(db, training_kcal_mode="neat_steps", kcal_per_step=0.04, activity_level="sedentary")
    janelas = _quadro()["check"]["windows"]
    dias = dias_do_motor[-1][0]
    assert len(dias) == 28 and all(d.estimated_kcal is None for d in dias)  # o motor do gasto não estima sem passos
    assert [j["status"] for j in janelas] == ["insufficient_data", "insufficient_data"]


def test_sem_historico_o_motor_devolve_sem_dados(db):
    _publicar(db, strategy="maintenance")
    corpo = _quadro()
    assert corpo["applicable"] is True and corpo["unavailable_label"] is None
    assert [j["status"] for j in corpo["check"]["windows"]] == ["insufficient_data", "insufficient_data"]


@pytest.mark.parametrize("plano", [None, "adaptive_balance"])
def test_sem_plano_ou_adaptativo_nao_se_aplica_e_nao_le_mais_nada(db, sqls, plano):
    if plano:
        _publicar(db, strategy="maintenance", training_kcal_mode=plano)
    cur = db.conn().cursor()
    svc.load_published_plans(cur, ALUNO)  # aquece as sondas de coluna
    sqls.clear()
    lido = ec_mod.load_check(cur, ALUNO, HOJE)
    assert lido == ec_mod.CheckLoad(False) and len(sqls) == 1
    corpo = _quadro()
    assert corpo["applicable"] is False and corpo["check"] is None and corpo["unavailable_label"] is None


def test_a_rota_e_so_leitura(db, sqls):
    _historico(db)
    escritas, metas = list(db.writes), dict(db.targets)
    sqls.clear()
    _quadro()
    assert sqls and all(s.upper().startswith("SELECT") for s in sqls)
    assert db.writes == escritas and db.targets == metas


def test_falha_vira_bloco_indisponivel_e_nao_derruba_o_checkin(db, monkeypatch, caplog):
    _historico(db)

    def _quebra(*args, **kwargs):
        raise RuntimeError("valor sigiloso")

    monkeypatch.setattr(ec_mod, "load_history", _quebra)
    corpo = _quadro()
    assert corpo["applicable"] is True and corpo["check"] is None
    assert corpo["unavailable_label"] == "Não foi possível calcular agora."
    assert "RuntimeError" in caplog.text and "sigiloso" not in caplog.text

    checkin = _client().get("/nutrition/checkin").json()["checkin"]
    assert checkin["expenditure_check"] is None and db.checkin_inserts == 1
    linha = next(iter(db.checkins.values()))
    assert json.loads(linha["inputs_json"])["expenditure_check"] is None


def test_checkin_grava_o_retrato_e_corrigir_refeicao_antiga_nao_o_muda(db):
    _historico(db)
    primeiro = _client().get("/nutrition/checkin").json()["checkin"]["expenditure_check"]
    agora = _quadro()["check"]
    assert primeiro["windows"] == agora["windows"] and primeiro["shadow_base"] == agora["shadow_base"]
    assert primeiro["generated_on"] == HOJE.isoformat() and primeiro["version"] == check_mod.EXPENDITURE_CHECK_VERSION
    assert primeiro["windows"][0]["status"] != "insufficient_data" and primeiro["recorded_label"]

    _refeicao(SEMANA, 1500.0)  # correção de um dia antigo
    assert _quadro()["check"]["windows"] != agora["windows"]
    assert _client().get("/nutrition/checkin").json()["checkin"]["expenditure_check"] == primeiro
    assert _client().get("/nutrition/checkins").json()["items"][0]["expenditure_check"] == primeiro
    assert db.checkin_inserts == 1


def test_checkin_antigo_sem_a_chave_devolve_nulo_no_detalhe_e_no_historico(db):
    _historico(db)
    assert _client().get("/nutrition/checkin").json()["checkin"]["expenditure_check"]
    linha = next(iter(db.checkins.values()))
    entradas = json.loads(linha["inputs_json"])
    del entradas["expenditure_check"]
    linha["inputs_json"] = json.dumps(entradas)
    assert _client().get("/nutrition/checkin").json()["checkin"]["expenditure_check"] is None
    assert _client().get("/nutrition/checkins").json()["items"][0]["expenditure_check"] is None


def test_checkin_de_plano_adaptativo_grava_nulo(db):
    _publicar(db, strategy="maintenance", training_kcal_mode="adaptive_balance")
    _semana_completa(db)
    assert _client().get("/nutrition/checkin").json()["checkin"]["expenditure_check"] is None


def test_permissao_e_usuario_alvo(db):
    _publicar(db, strategy="maintenance")
    assert _client(user_id=OUTRO).get(f"{ROTA}?user_id={ALUNO}").status_code == 403
    assert _quadro("admin", ADMIN, f"?user_id={ALUNO}")["user"]["id"] == ALUNO
    assert _quadro("admin", ADMIN)["applicable"] is False  # o próprio admin não tem plano


def test_degrau_de_patamar_corta_as_janelas_no_dia_do_degrau(db, dias_do_motor):
    _historico(db)
    for linha in db.composition:
        if linha["local_date"] in DIAS[-18:]:
            linha["weight_kg"] += 5  # sustentado: duas pesagens saem como outlier, a terceira abre o patamar
    janelas = _quadro()["check"]["windows"]
    assert [d.day for d in dias_do_motor[-1][0] if d.level_shift] == [DIAS[-16]]
    assert [j["used_days"] for j in janelas] == [min(j["window_days"], 16) for j in janelas]
    assert any(j["used_days"] < j["window_days"] for j in janelas)


@pytest.mark.parametrize("em_dia", [False, True])
def test_automatico_so_tem_estimado_com_o_intervals_em_dia(db, dias_do_motor, em_dia):
    db.intervals_connected, db.intervals_minutes_since_sync = em_dia, 10
    _historico(db, training_kcal_mode="auto_intervals")
    janelas = _quadro()["check"]["windows"]
    assert [d.estimated_kcal is not None for d in dias_do_motor[-1][0]] == [em_dia] * 28
    assert all((j["status"] == "insufficient_data") is not em_dia for j in janelas)


@pytest.mark.parametrize("modo", ["explicit_training", "neat_steps"])
def test_bloco_nao_paga_o_equilibrio_semanal_e_o_gasto_bruto_nao_muda(db, dias_do_motor, monkeypatch, modo):
    modelos: list[int] = []
    monkeypatch.setattr(svc, "load_template_slots", lambda uid: modelos.append(uid))
    monkeypatch.setattr(svc, "has_cardio_forecast_dismissals_table", lambda cur: False)
    monkeypatch.setattr(svc, "load_steps_by_day",
                        lambda cur, uid, inicio, fim: {inicio + timedelta(days=i): 4000 + 100 * (i % 7)
                                                       for i in range((fim - inicio).days + 1)})
    _historico(db, training_kcal_mode=modo, weekly_balance=1, kcal_per_step=0.04, activity_level="sedentary")
    for dia in [DIAS[0] - timedelta(days=10), *DIAS[::4]]:
        db.add_session(ALUNO, dia, 300)

    cur = db.conn().cursor()
    planos = svc.load_published_plans(cur, ALUNO)
    ligado = planos.settings[planos.for_day(HOJE)[0]]
    assert ligado.weekly_balance_active

    def _brutos(settings):
        entradas = svc.load_user_inputs(cur, ALUNO, DIAS[0], HOJE, HOJE, [settings], planos)
        return [svc.compute_day_raw(entradas, settings, dia, HOJE).target.tdee.kcal for dia in DIAS]

    modelos.clear()
    com = _brutos(ligado)
    assert modelos == [ALUNO]  # com o equilíbrio o Modelo é lido (conexão própria)
    modelos.clear()
    assert _brutos(replace(ligado, weekly_balance=False)) == com and len(set(com)) > 1 and modelos == []

    lido = ec_mod.load_check(cur, ALUNO, HOJE)
    assert lido.check is not None and modelos == []
    assert [d.estimated_kcal for d in dias_do_motor[-1][0]] == com
    assert _quadro()["check"] is not None and modelos == []


def test_so_a_rota_solta_a_trava_logo_apos_ler_os_planos(db, sqls, monkeypatch):
    _historico(db)
    monkeypatch.setattr(FakeCheckinConn, "commit", lambda self: sqls.append("COMMIT"), raising=False)
    sqls.clear()
    assert _quadro()["check"]
    travas = [i for i, sql in enumerate(sqls) if "FOR SHARE" in sql]
    commit = sqls.index("COMMIT")
    assert sqls.count("COMMIT") == 1 and commit == travas[0] + 1 and [i for i in travas if i < commit] == travas[:1]
    # `load_history` relê os planos com FOR SHARE depois do commit (na Data API, sem transação: dura só o SELECT)
    assert len(travas) == 2
    assert not any("FOR UPDATE" in sql or "LOCK IN SHARE" in sql for sql in sqls[commit:])
    sqls.clear()
    assert _client().get("/nutrition/checkin").json()["checkin"]["expenditure_check"]
    assert "COMMIT" not in sqls


def test_falha_de_sql_no_bloco_nao_impede_o_insert_do_checkin(db, monkeypatch, caplog):
    _historico(db)
    armado, levantadas = [False], []
    carga, executar = ck_mod.load_check, FakeCheckinCursor.execute

    def _carga(*args, **kwargs):
        armado[0] = True
        try:
            return carga(*args, **kwargs)
        finally:
            armado[0] = False

    def _execute(self, sql, params=None):
        if armado[0]:
            levantadas.append(sql)
            raise DataApiError(f"execute_statement falhou para SQL: {sql!r}")
        return executar(self, sql, params)

    monkeypatch.setattr(ck_mod, "load_check", _carga)
    monkeypatch.setattr(FakeCheckinCursor, "execute", _execute)
    assert _client().get("/nutrition/checkin").json()["checkin"]["expenditure_check"] is None
    assert levantadas and db.checkin_inserts == 1
    assert json.loads(next(iter(db.checkins.values()))["inputs_json"])["expenditure_check"] is None
    assert "DataApiError" in caplog.text and "SELECT" not in caplog.text
