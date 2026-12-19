"""Rotas do plano nutricional (`app/nutrition_plans.py`, L2b) sem banco real:
acesso (admin/PT × aluno), validação com o código do motor (400), rascunho
editável só enquanto rascunho (409), preview sem gravar (422 lista os dados
faltantes), publicação com concorrência otimista (`expected_current_id` +
`FOR UPDATE`, 409 `publish_conflict`) que materializa a janela do motor,
recálculo na janela do motor e o plano em vigor hoje do próprio usuário. 503
com as tabelas ausentes. O router é conferido também no `app.main.app` real.

Banco em memória: `tests/support/nutrition_fake.py`."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import nutrition_plans as plans_mod
from app import nutrition_targets_service as svc
from app.domain.nutrition import strategy as st
from app.domain.nutrition.anthropometrics import Sex
from app.domain.nutrition.phases import CUT_STOP_BODY_FAT_PERCENT
from app.nutrition_schema import tables_missing_error
from app.security import Identity, get_current_identity
from tests.support.nutrition_fake import FakeCursor, FakeNutritionDB

pytestmark = pytest.mark.usefixtures("permissoes_por_papel")

HOJE = date(2026, 10, 17)  # sábado: a semana atual vai de 12/10 a 18/10
ALUNO = 2


@pytest.fixture
def db(monkeypatch):
    banco = FakeNutritionDB()
    banco.add_weight(ALUNO, HOJE - timedelta(days=3), 80)
    monkeypatch.setattr(plans_mod, "get_conn", banco.conn)
    monkeypatch.setattr(plans_mod, "_today_for", lambda conn, user_id: HOJE)
    monkeypatch.setattr(plans_mod, "require_nutrition_tables", lambda cur: None)
    monkeypatch.setattr(svc, "has_body_measurements_table", lambda cur: True)
    return banco


def _client(role: str = "admin", user_id: int = 1) -> TestClient:
    app = FastAPI()
    app.include_router(plans_mod.router)
    app.dependency_overrides[get_current_identity] = lambda: Identity(user_id=user_id, role=role, source="session")
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def admin(db):
    return _client("admin")


def _novo_rascunho(cliente, **corpo) -> dict:
    resposta = cliente.post("/nutrition/plans", json={"user_id": ALUNO, "strategy": "maintenance", **corpo})
    assert resposta.status_code == 201, resposta.text
    return resposta.json()


def _publicar(cliente, plano_id: int, esperado):
    return cliente.post(f"/nutrition/plans/{plano_id}/publish", json={"expected_current_id": esperado})


# ---------------------------------------------------------------------------
# Router no app real (o try/except do main.py engoliria erro de import)
# ---------------------------------------------------------------------------


def test_o_router_esta_no_app_real_da_api_core():
    from app.main import app

    caminhos = app.openapi()["paths"]
    for caminho in ("/nutrition/me/plan", "/nutrition/plans", "/nutrition/plans/{plan_id}/publish",
                    "/nutrition/targets/recompute"):
        assert caminho in caminhos, caminho
    resposta = TestClient(app, raise_server_exceptions=False).get("/nutrition/me/plan")
    assert resposta.status_code in (401, 403)  # existe e exige identidade (não 404)


# ---------------------------------------------------------------------------
# Acesso
# ---------------------------------------------------------------------------


TERCEIRO = 9  # usuário comum que NÃO é dono do plano do ALUNO


@pytest.mark.parametrize(
    ("metodo", "caminho", "corpo"),
    [
        ("get", f"/nutrition/plans?user_id={ALUNO}", None),
        ("post", "/nutrition/plans", {"user_id": ALUNO, "strategy": "maintenance"}),
        ("post", "/nutrition/targets/recompute", {"user_id": ALUNO, "date_from": HOJE.isoformat()}),
        ("get", f"/nutrition/cycle-days/from-template?user_id={ALUNO}", None),
    ],
)
def test_usuario_comum_nao_alcanca_o_plano_de_outro_por_user_id(db, metodo, caminho, corpo):
    """D2: usuário comum opera só o próprio plano; `user_id` alheio é 403."""
    cliente = _client("regular", user_id=TERCEIRO)
    kwargs = {"json": corpo} if corpo is not None else {}
    assert getattr(cliente, metodo)(caminho, **kwargs).status_code == 403
    assert db.plans == {}


@pytest.mark.parametrize(
    ("metodo", "caminho", "corpo"),
    [
        ("put", "/nutrition/plans/{id}", {"strategy": "cutting"}),
        ("delete", "/nutrition/plans/{id}", None),
        ("post", "/nutrition/plans/{id}/preview", None),
        ("post", "/nutrition/plans/{id}/publish", {"expected_current_id": None}),
    ],
)
def test_usuario_comum_nao_alcanca_o_plano_de_outro_por_id(db, metodo, caminho, corpo):
    """Por id de plano o alheio é 404, igual ao inexistente: o id não revela que existe."""
    plano_id = db.add_plan(ALUNO)
    antes = dict(db.plans[plano_id])
    cliente = _client("regular", user_id=TERCEIRO)
    kwargs = {"json": corpo} if corpo is not None else {}
    resposta = getattr(cliente, metodo)(caminho.format(id=plano_id), **kwargs)
    assert resposta.status_code == 404
    assert resposta.json()["detail"]["error"] == "plan_not_found"
    assert db.plans[plano_id] == antes and db.targets == {}


def test_usuario_comum_cria_edita_e_publica_o_proprio_plano(db):
    """D2: o próprio usuário passa por criar, editar, ver o preview e publicar."""
    cliente = _client("regular", user_id=ALUNO)
    criado = cliente.post("/nutrition/plans", json={"strategy": "maintenance"})  # sem user_id = o próprio
    assert criado.status_code == 201, criado.text
    plano = criado.json()
    assert plano["user_id"] == ALUNO and plano["created_by"] == ALUNO
    assert cliente.put(f"/nutrition/plans/{plano['id']}", json={"strategy": "maintenance", "protein_g_per_kg": 1.8}).status_code == 200
    assert cliente.get("/nutrition/plans").json()["user"]["id"] == ALUNO
    assert cliente.post(f"/nutrition/plans/{plano['id']}/preview").status_code == 200
    publicado = _publicar(cliente, plano["id"], None)
    assert publicado.status_code == 200, publicado.text
    assert publicado.json()["plan"]["state"] == "current"
    assert cliente.post("/nutrition/targets/recompute", json={"date_from": HOJE.isoformat()}).status_code == 200


def test_usuario_comum_pode_apagar_o_proprio_rascunho(db):
    cliente = _client("regular", user_id=ALUNO)
    plano = cliente.post("/nutrition/plans", json={"strategy": "maintenance"}).json()
    assert cliente.delete(f"/nutrition/plans/{plano['id']}").status_code == 200
    assert db.plans == {}


@pytest.mark.parametrize("papel", ["admin", "personal_trainer"])
def test_admin_e_personal_continuam_operando_o_plano_do_aluno(db, papel):
    cliente = _client(papel, user_id=1)
    plano = _novo_rascunho(cliente)
    assert plano["user_id"] == ALUNO and plano["created_by"] == 1
    assert cliente.put(f"/nutrition/plans/{plano['id']}", json={"strategy": "maintenance", "protein_g_per_kg": 1.8}).status_code == 200
    assert cliente.post(f"/nutrition/plans/{plano['id']}/preview").status_code == 200
    assert _publicar(cliente, plano["id"], None).status_code == 200
    assert cliente.get(f"/nutrition/plans?user_id={ALUNO}").status_code == 200


def test_personal_trainer_gerencia_qualquer_aluno_sem_vinculo(db):
    cliente = _client("personal_trainer", user_id=1)
    assert _novo_rascunho(cliente)["user_id"] == ALUNO


# ---------------------------------------------------------------------------
# Rascunho
# ---------------------------------------------------------------------------


def test_cria_rascunho_com_os_defaults_do_motor(admin, db):
    plano = _novo_rascunho(admin, strategy="cutting")
    base = st.StrategyParams.defaults_for(st.Strategy.CUTTING)
    assert plano["state"] == "draft" and plano["status"] == "draft"
    assert plano["protein_g_per_kg"] == base.protein_g_per_kg
    assert plano["weekly_rate_share"] == base.weekly_rate_share
    assert plano["protein_basis"] == "body_weight"
    assert plano["effective_from"] is None
    assert db.targets == {}


@pytest.mark.parametrize(
    ("corpo", "codigo"),
    [
        ({"protein_g_per_kg": st.MAINT_PROTEIN_G_PER_KG_RANGE[1] + 1}, "param_out_of_range:protein_g_per_kg"),
        ({"weekly_rate_share": st.CUT_WEEKLY_RATE_SHARE_DEFAULT}, "param_not_applicable:weekly_rate_share"),
        ({"cycle_days": {str(i): "high" for i in range(7)}}, "carb_cycle_all_days_same_extreme"),
        ({"macro_priority": "keto"}, "invalid_code:macro_priority"),
        ({"manual_targets": {"protein_g": 10, "carb_g": 10, "fat_g": 1}}, "manual_blocked_below:kcal"),
        ({"strategy": "keto"}, "invalid_code:strategy"),
    ],
)
def test_validacao_responde_400_com_o_codigo_do_motor(admin, db, corpo, codigo):
    resposta = admin.post("/nutrition/plans", json={"user_id": ALUNO, "strategy": "maintenance", **corpo})
    assert resposta.status_code == 400
    detalhe = resposta.json()["detail"]
    assert detalhe["error"] == "invalid_plan"
    assert codigo in [item["code"] for item in detalhe["errors"]]
    assert all(item["label"] for item in detalhe["errors"])
    assert db.plans == {}


def test_campo_desconhecido_e_aluno_inexistente(admin, db):
    assert admin.post("/nutrition/plans", json={"user_id": ALUNO, "strategy": "maintenance", "x": 1}).status_code == 422
    assert admin.post("/nutrition/plans", json={"user_id": 999, "strategy": "maintenance"}).status_code == 404


def test_lista_os_planos_do_aluno(admin, db):
    _novo_rascunho(admin)
    resposta = admin.get(f"/nutrition/plans?user_id={ALUNO}")
    assert resposta.status_code == 200
    assert resposta.json()["user"]["username"] == "aluno"
    assert [p["state"] for p in resposta.json()["items"]] == ["draft"]


def test_edita_e_apaga_so_rascunho(admin, db):
    rascunho = _novo_rascunho(admin)
    editado = admin.put(f"/nutrition/plans/{rascunho['id']}", json={"strategy": "bulking", "advanced": True})
    assert editado.status_code == 200 and editado.json()["surplus_share"] == st.BULK_SURPLUS_SHARE_DEFAULT_ADVANCED
    publicado = db.add_plan(ALUNO, status="published", effective_from=HOJE)
    assert admin.put(f"/nutrition/plans/{publicado}", json={"strategy": "bulking"}).json()["detail"]["error"] == "plan_not_draft"
    assert admin.delete(f"/nutrition/plans/{publicado}").status_code == 409
    assert admin.delete(f"/nutrition/plans/{rascunho['id']}").status_code == 200
    assert rascunho["id"] not in db.plans
    assert admin.delete("/nutrition/plans/12345").status_code == 404


# ---------------------------------------------------------------------------
# Preview
# ---------------------------------------------------------------------------


def test_preview_calcula_a_semana_sem_gravar(admin, db):
    rascunho = _novo_rascunho(admin)
    db.writes.clear()
    resposta = admin.post(f"/nutrition/plans/{rascunho['id']}/preview")
    assert resposta.status_code == 200, resposta.text
    corpo = resposta.json()
    assert db.writes == [] and db.targets == {}
    assert corpo["today"] == HOJE.isoformat()
    assert [d["local_date"] for d in corpo["week"]] == [(date(2026, 10, 12) + timedelta(days=i)).isoformat() for i in range(7)]
    assert corpo["subject"]["sex"] == "male" and corpo["subject"]["weight_kg"] == 80.0
    assert corpo["target"]["kcal"] > 0 and corpo["target"]["bmr"]["formula"] == "mifflin_st_jeor"
    assert corpo["target"]["local_date"] == HOJE.isoformat()
    domingo = corpo["week"][-1]
    assert domingo["training_known"] is False
    assert "training_unknown_future_day" in [i["code"] for i in domingo["limitations"]]
    # Antes da primeira pesagem (12/10 e 13/10) a meta não é calculável: None, nunca 0.
    assert corpo["week"][0]["kcal"] is None
    assert corpo["week"][0]["macro_kcal_shares"] is None
    # Fração das kcal de cada macro pelo motor (aditivo), no dia da semana e no alvo de hoje.
    hoje = next(d for d in corpo["week"] if d["local_date"] == HOJE.isoformat())
    for dia in (hoje, corpo["target"]):
        assert sum(dia["macro_kcal_shares"].values()) == pytest.approx(1.0)
        assert dia["macro_kcal_shares"]["fat"] == pytest.approx(dia["fat_g"] * 9 / dia["kcal"])


def test_preview_sem_dados_responde_422_com_o_que_falta(admin, db):
    rascunho = admin.post("/nutrition/plans", json={"user_id": 3, "strategy": "maintenance"}).json()
    resposta = admin.post(f"/nutrition/plans/{rascunho['id']}/preview")
    assert resposta.status_code == 422
    detalhe = resposta.json()["detail"]
    assert detalhe["error"] == "nutrition_subject_incomplete"
    codigos = [item["code"] for item in detalhe["missing"]]
    assert codigos[:4] == ["missing_sex", "missing_or_invalid_height", "missing_weight", "missing_age"]
    assert "missing_activity_level" in codigos
    assert "missing_bmr" not in codigos  # derivada, não é dado a preencher


# ---------------------------------------------------------------------------
# Publicação
# ---------------------------------------------------------------------------


def test_publica_substitui_a_vigente_e_materializa_de_hoje_em_diante(admin, db):
    antigo = db.add_plan(ALUNO, status="published", effective_from=HOJE - timedelta(days=20),
                         published_at=datetime(2026, 9, 27, 9))
    ontem = HOJE - timedelta(days=1)
    db.targets[(ALUNO, ontem)] = {"user_id": ALUNO, "local_date": ontem, "plan_id": antigo, "marcador": "intacto"}
    rascunho = _novo_rascunho(admin, strategy="bulking")
    resposta = _publicar(admin, rascunho["id"], antigo)
    assert resposta.status_code == 200, resposta.text
    corpo = resposta.json()
    assert corpo["plan"]["state"] == "current" and corpo["plan"]["effective_from"] == HOJE.isoformat()
    assert db.plans[antigo]["superseded_at"] == db.now
    assert ("current", ALUNO) in db.locks  # a vigente foi lida com FOR UPDATE
    assert [m["local_date"] for m in corpo["targets"]] == [HOJE.isoformat(), (HOJE + timedelta(days=1)).isoformat()]
    assert all(m["plan_id"] == rascunho["id"] for m in corpo["targets"])
    domingo = (HOJE + timedelta(days=1)).isoformat()
    assert corpo["window"] == {"date_from": HOJE.isoformat(), "date_to": domingo, "create_until": domingo}
    assert db.targets[(ALUNO, ontem)]["marcador"] == "intacto"  # passado intacto


def test_publicacao_atualiza_todas_as_metas_futuras_ja_materializadas(admin, db):
    antigo = db.add_plan(ALUNO, status="published", effective_from=HOJE - timedelta(days=3))
    longe = HOJE + timedelta(days=25)
    recalculo = admin.post("/nutrition/targets/recompute", json={
        "user_id": ALUNO, "date_from": HOJE.isoformat(), "date_to": longe.isoformat()})
    assert recalculo.status_code == 200, recalculo.text
    rascunho = _novo_rascunho(admin, strategy="bulking")
    corpo = _publicar(admin, rascunho["id"], antigo).json()
    assert corpo["window"]["date_to"] == longe.isoformat()
    # Nenhuma meta futura não congelada fica com o plano antigo.
    futuras = [linha for (uid, dia), linha in db.targets.items() if uid == ALUNO and dia >= HOJE]
    assert len(futuras) == 26 and {linha["plan_id"] for linha in futuras} == {rascunho["id"]}


def test_publicar_de_novo_e_409(admin, db):
    rascunho = _novo_rascunho(admin)
    assert _publicar(admin, rascunho["id"], None).status_code == 200
    resposta = _publicar(admin, rascunho["id"], rascunho["id"])
    assert resposta.status_code == 409 and resposta.json()["detail"]["error"] == "plan_not_draft"


def test_concorrencia_otimista_vigente_diferente_da_vista_e_409(admin, db):
    antigo = db.add_plan(ALUNO, status="published", effective_from=HOJE - timedelta(days=5))
    rascunho = _novo_rascunho(admin)
    # A tela viu "sem vigente" (ou outra), mas há a vigente `antigo`.
    for visto in (None, antigo + 100):
        resposta = _publicar(admin, rascunho["id"], visto)
        assert resposta.status_code == 409
        assert resposta.json()["detail"]["error"] == "publish_conflict"
        assert resposta.json()["detail"]["current_id"] == antigo
    assert db.plans[antigo]["superseded_at"] is None and db.plans[rascunho["id"]]["status"] == "draft"
    assert db.targets == {}
    # Com a vigente certa, publica.
    assert _publicar(admin, rascunho["id"], antigo).status_code == 200
    # O campo é obrigatório (pode ser null): sem ele, 422.
    assert admin.post(f"/nutrition/plans/{rascunho['id']}/publish", json={}).status_code == 422


def test_corrida_no_unique_tambem_e_409_e_nada_fica_gravado(admin, db, monkeypatch):
    antigo = db.add_plan(ALUNO, status="published", effective_from=HOJE - timedelta(days=5))
    rascunho = _novo_rascunho(admin)
    original = FakeCursor.execute

    def execute_com_concorrente(self, sql, params=None):
        original(self, sql, params)
        if sql == plans_mod._SUPERSEDE_SQL:
            # Defesa em profundidade: se algo furar a trava, o UNIQUE da 078 ainda barra.
            self.db.add_plan(ALUNO, status="published", effective_from=HOJE)

    monkeypatch.setattr(FakeCursor, "execute", execute_com_concorrente)
    resposta = _publicar(admin, rascunho["id"], antigo)
    assert resposta.status_code == 409 and resposta.json()["detail"]["error"] == "publish_conflict"
    assert db.plans[antigo]["superseded_at"] is None  # rollback
    assert db.plans[rascunho["id"]]["status"] == "draft"
    assert db.targets == {}


def test_publicar_sem_dados_do_aluno_e_422_sem_gravar(admin, db):
    rascunho = admin.post("/nutrition/plans", json={"user_id": 3, "strategy": "maintenance"}).json()
    resposta = admin.post(f"/nutrition/plans/{rascunho['id']}/publish", json={"expected_current_id": None})
    assert resposta.status_code == 422
    assert db.plans[rascunho["id"]]["status"] == "draft" and db.targets == {}


# ---------------------------------------------------------------------------
# Recálculo e plano do próprio usuário
# ---------------------------------------------------------------------------


def test_recalculo_na_janela_do_motor(admin, db):
    anteontem = {"user_id": ALUNO, "date_from": (HOJE - timedelta(days=2)).isoformat()}
    resposta = admin.post("/nutrition/targets/recompute", json=anteontem)
    assert resposta.status_code == 400 and resposta.json()["detail"]["error"] == "date_from_frozen"
    assert resposta.json()["detail"]["message"]
    sem_plano = admin.post("/nutrition/targets/recompute", json={"user_id": ALUNO, "date_from": HOJE.isoformat()})
    assert sem_plano.status_code == 404 and sem_plano.json()["detail"]["error"] == "no_published_plan"
    db.add_plan(ALUNO, status="published", effective_from=HOJE - timedelta(days=3))
    longo = admin.post("/nutrition/targets/recompute", json={
        "user_id": ALUNO, "date_from": HOJE.isoformat(), "date_to": (HOJE + timedelta(days=90)).isoformat()})
    assert longo.status_code == 400 and longo.json()["detail"]["error"] == "range_too_long"
    invertido = admin.post("/nutrition/targets/recompute", json={
        "user_id": ALUNO, "date_from": HOJE.isoformat(), "date_to": (HOJE - timedelta(days=1)).isoformat()})
    assert invertido.json()["detail"]["error"] == "date_to_before_date_from"
    # Ontem ainda não congelou: recalculável (o mesmo critério do GET /me/plan).
    ok = admin.post("/nutrition/targets/recompute", json={
        "user_id": ALUNO, "date_from": (HOJE - timedelta(days=1)).isoformat()})
    assert ok.status_code == 200, ok.text
    assert [m["local_date"] for m in ok.json()["targets"]] == [
        (HOJE + timedelta(days=d)).isoformat() for d in (-1, 0, 1)
    ]


def test_meu_plano_so_leitura_com_a_semana(db):
    cliente = _client("regular", user_id=ALUNO)
    nao_tem = cliente.get("/nutrition/me/plan")
    assert nao_tem.status_code == 404 and nao_tem.json()["detail"]["error"] == "no_published_plan"
    db.add_plan(ALUNO, status="published", effective_from=HOJE - timedelta(days=3))
    resposta = cliente.get("/nutrition/me/plan")
    assert resposta.status_code == 200, resposta.text
    corpo = resposta.json()
    assert corpo["plan"]["state"] == "current" and corpo["subject"]["weight_kg"] == 80.0
    assert len(corpo["week"]) == 7 and corpo["today_target"]["local_date"] == HOJE.isoformat()
    assert corpo["missing"] == []
    assert corpo["goal"]["goal_body_fat_is_default"] is False  # manutenção não tem %G de parada
    # Segunda a quinta já congeladas e sem meta: continuam sem (nunca se escreve o passado).
    assert [dia["target"] is None for dia in corpo["week"]] == [True] * 4 + [False] * 3
    db.writes.clear()
    assert cliente.get("/nutrition/me/plan").json() == corpo
    assert db.writes == []  # o segundo GET não regrava nada


def test_meu_plano_e_o_em_vigor_hoje_pelo_motor(db):
    """Um plano publicado com início no futuro não é o de hoje; o substituído
    que vale hoje é (vigência por data do motor, não `superseded_at` no SQL)."""
    cliente = _client("regular", user_id=ALUNO)
    vale_hoje = db.add_plan(ALUNO, status="published", effective_from=HOJE - timedelta(days=3),
                            superseded_at=datetime(2026, 10, 17, 9))
    db.add_plan(ALUNO, status="published", effective_from=HOJE + timedelta(days=2))
    corpo = cliente.get("/nutrition/me/plan").json()
    assert corpo["plan"]["id"] == vale_hoje


def test_cutting_mostra_o_percentual_de_parada_padrao_do_motor(db):
    db.add_weight(ALUNO, HOJE - timedelta(days=1), 80, body_fat_percent=Decimal("18.0"),
                  fat_free_mass_kg=Decimal("65.6"))
    db.add_plan(ALUNO, status="published", strategy="cutting", effective_from=HOJE - timedelta(days=3),
                weekly_rate_share=Decimal("0.0070"), protein_g_per_kg=Decimal("2.60"))
    corpo = _client("regular", user_id=ALUNO).get("/nutrition/me/plan").json()
    assert corpo["goal"]["goal_body_fat_percent"] == CUT_STOP_BODY_FAT_PERCENT[Sex.MALE]
    assert corpo["goal"]["goal_body_fat_is_default"] is True


def test_tabelas_ausentes_respondem_503(admin, db, monkeypatch):
    def sem_tabelas(cur):
        raise tables_missing_error()

    monkeypatch.setattr(plans_mod, "require_nutrition_tables", sem_tabelas)
    resposta = admin.get(f"/nutrition/plans?user_id={ALUNO}")
    assert resposta.status_code == 503 and resposta.json()["detail"]["migration"] == "078/079"
    assert _client("regular", user_id=ALUNO).get("/nutrition/me/plan").status_code == 503


def test_plano_automatico_sem_nivel_no_perfil_nao_salva_nem_publica(admin, db):
    db.profiles[ALUNO]["activity_level"] = None
    resposta = admin.post("/nutrition/plans", json={"user_id": ALUNO, "strategy": "maintenance", "tdee_mode": "auto_intervals"})
    assert resposta.status_code == 400, resposta.text
    corpo = resposta.json()["detail"]
    assert corpo["error"] == "invalid_plan"
    assert [e["code"] for e in corpo["errors"]] == ["auto_intervals_requires_profile_activity_level"]
    assert all(e["label"] and "perfil" in e["label"] for e in corpo["errors"])


def test_plano_automatico_com_nivel_no_perfil_salva_com_a_rotina(admin, db):
    resposta = admin.post("/nutrition/plans", json={"user_id": ALUNO, "strategy": "maintenance", "tdee_mode": "auto_intervals", "activity_level": "light"})
    assert resposta.status_code == 201, resposta.text
    assert resposta.json()["tdee_mode"] == "auto_intervals" and resposta.json()["activity_level"] == "light"


# ---------------------------------------------------------------------------
# #385 L93c2: padrão de fases do plano (protocolo de diet break + dias de refeed)
# ---------------------------------------------------------------------------

PADRAO = {"strategy": "cutting", "break_protocol": "matador", "refeed_weekdays": [6, 5]}


def _com_gordura(db):
    """O cutting publica só com massa gorda estimada (o motor converte a variação do peso em energia)."""
    db.add_weight(ALUNO, HOJE - timedelta(days=1), 80, body_fat_percent=Decimal("18.0"), fat_free_mass_kg=Decimal("65.6"))


def test_padrao_de_fases_round_trip_criar_editar_publicar(admin, db):
    _com_gordura(db)
    plano = _novo_rascunho(admin, **PADRAO)
    assert plano["break_protocol"] == "matador" and plano["refeed_weekdays"] == [5, 6]
    linha = db.plans[plano["id"]]
    assert linha["diet_break_pattern"] == "matador" and linha["refeed_weekdays"] == "5,6"
    # Edição com os campos OMITIDOS herda o gravado; explícito troca; null volta ao padrão.
    editado = admin.put(f"/nutrition/plans/{plano['id']}", json={"strategy": "cutting"})
    assert editado.status_code == 200, editado.text
    assert editado.json()["break_protocol"] == "matador" and editado.json()["refeed_weekdays"] == [5, 6]
    editado = admin.put(f"/nutrition/plans/{plano['id']}", json={"strategy": "cutting", "refeed_weekdays": [0]})
    assert editado.json()["refeed_weekdays"] == [0] and editado.json()["break_protocol"] == "matador"
    assert db.plans[plano["id"]]["refeed_weekdays"] == "0"
    publicado = _publicar(admin, plano["id"], None)
    assert publicado.status_code == 200, publicado.text
    settings = svc.load_published_plans(db.conn().cursor(), ALUNO).settings[plano["id"]]
    assert settings.break_protocol.value == "matador" and settings.refeed_weekdays == (0,)
    assert settings.phase_pattern().refeed_weekdays == (0,)
    editado = admin.put(f"/nutrition/plans/{_novo_rascunho(admin, **PADRAO)['id']}", json={"strategy": "cutting", "break_protocol": None, "refeed_weekdays": None})
    assert editado.json()["break_protocol"] == "none" and editado.json()["refeed_weekdays"] == []


def test_padrao_herdado_ao_trocar_para_bulking_e_descartado_sem_400(admin, db):
    plano = _novo_rascunho(admin, **PADRAO)
    editado = admin.put(f"/nutrition/plans/{plano['id']}", json={"strategy": "bulking"})
    assert editado.status_code == 200, editado.text
    assert editado.json()["break_protocol"] == "none" and editado.json()["refeed_weekdays"] == []
    assert db.plans[plano["id"]]["diet_break_pattern"] is None and db.plans[plano["id"]]["refeed_weekdays"] is None


@pytest.mark.parametrize(
    ("dias", "codigo"),
    [([7], "refeed_weekday_invalid"), (["x"], "refeed_weekday_invalid"), ([True], "refeed_weekday_invalid"),
     ([5, 5], "refeed_weekday_repeated"), ([1, 2, 3], "refeed_weekdays_too_many")],
)
def test_dias_de_refeed_invalidos_400_com_rotulo(admin, db, dias, codigo):
    resposta = admin.post("/nutrition/plans", json={"user_id": ALUNO, "strategy": "cutting", "refeed_weekdays": dias})
    assert resposta.status_code == 400, resposta.text
    itens = resposta.json()["detail"]["errors"]
    assert [i["code"] for i in itens] == [f"{codigo}:refeed_weekdays"] and itens[0]["label"] != itens[0]["code"]


def test_protocolo_desconhecido_400(admin, db):
    resposta = admin.post("/nutrition/plans", json={"user_id": ALUNO, "strategy": "cutting", "break_protocol": "xyz"})
    assert resposta.status_code == 400 and resposta.json()["detail"]["errors"][0]["code"] == "invalid_code:break_protocol"


def test_sem_a_coluna_128_le_e_grava_sem_refeed(admin, db):
    _com_gordura(db)
    from app.nutrition_schema import reset_nutrition_tables_cache

    plano = _novo_rascunho(admin, **PADRAO)
    db.plans[plano["id"]].pop("refeed_weekdays")
    db.plan_refeed_column = False
    reset_nutrition_tables_cache()  # cache só do positivo é global
    lista = admin.get(f"/nutrition/plans?user_id={ALUNO}")
    assert lista.status_code == 200, lista.text
    lido = next(i for i in lista.json()["items"] if i["id"] == plano["id"])
    assert lido["break_protocol"] == "matador" and lido["refeed_weekdays"] == []  # protocolo é da 078: continua
    novo = _novo_rascunho(admin, **PADRAO)
    assert "refeed_weekdays" not in db.plans[novo["id"]] or db.plans[novo["id"]]["refeed_weekdays"] is None
    assert db.plans[novo["id"]]["diet_break_pattern"] == "matador"
    assert admin.put(f"/nutrition/plans/{plano['id']}", json={"strategy": "cutting"}).status_code == 200
    assert _publicar(admin, plano["id"], None).status_code == 200
    assert svc.load_published_plans(db.conn().cursor(), ALUNO).settings[plano["id"]].break_protocol.value == "matador"


# ---------------------------------------------------------------------------
# #385 L93c2: a fase do dia nos chamadores (prévia, publicação e materialização veem o MESMO PhaseInputs)
# ---------------------------------------------------------------------------

SABADO = 5  # HOJE (17/10/2026) é sábado: `date.weekday()`


def _fases_por_dia(resposta_publicacao) -> dict[str, object]:
    return {alvo["local_date"]: alvo["phase_kind"] for alvo in resposta_publicacao.json()["targets"]}


def test_padrao_do_rascunho_vale_na_previa_e_na_publicacao_no_mesmo_dia_do_vigente(admin, db):
    """Vigente de cutting SEM padrão publicado hoje mais cedo; o rascunho com refeed no sábado (hoje) vence a partir de
    hoje na prévia, na prévia gravada e nas metas materializadas (a mesma fase do dono)."""
    from app.domain.nutrition.phases import PhaseKind

    _com_gordura(db)
    vigente = db.add_plan(ALUNO, status="published", strategy="cutting", effective_from=HOJE,
                          published_at=db.now - timedelta(hours=1))
    rascunho = _novo_rascunho(admin, strategy="cutting", refeed_weekdays=[SABADO])
    previa = admin.post(f"/nutrition/plans/{rascunho['id']}/preview")
    assert previa.status_code == 200, previa.text
    assert previa.json()["target"]["phase_kind"] == PhaseKind.REFEED.value
    publicado = _publicar(admin, rascunho["id"], vigente)
    assert publicado.status_code == 200, publicado.text
    fases = _fases_por_dia(publicado)
    assert fases[HOJE.isoformat()] == PhaseKind.REFEED.value
    assert db.targets[(ALUNO, HOJE)]["phase_kind"] == PhaseKind.REFEED.value
    assert all(fase is None for dia, fase in fases.items() if dia != HOJE.isoformat())
    # Refeed vai à manutenção: a meta de hoje fica acima da dos dias comuns de cutting.
    kcal = {dia: float(linha["kcal_target"]) for (aluno, dia), linha in db.targets.items() if aluno == ALUNO}
    assert len(kcal) > 1 and all(kcal[HOJE] > v for dia, v in kcal.items() if dia != HOJE)


def test_vigente_com_diet_break_e_periodo_de_refeed_materializa_a_fase_do_dono(admin, db):
    """Cutting publicado com padrão de diet break e um período de refeed: cada meta materializada traz a fase do dono
    (`phases.phase_kind_for` sobre `load_phase_inputs`), com diet break e refeed presentes na semana."""
    from app.domain.nutrition import phases
    from app.domain.nutrition.daily_target import week_window
    from app.domain.nutrition.strategy import Strategy

    _com_gordura(db)
    janela = week_window(HOJE)
    padrao = phases.PhasePattern(Strategy.CUTTING, phases.BreakProtocol("matador"), ())
    # Âncora do dono que põe HOJE num diet break do protocolo (o cenário, não a regra).
    ancora = next(
        HOJE - timedelta(weeks=n) for n in range(1, 30)
        if phases.phase_kind_for_day(HOJE, padrao, HOJE - timedelta(weeks=n), ()) == phases.PhaseKind.DIET_BREAK
        and phases.phase_kind_for_day(HOJE - timedelta(days=1), padrao, HOJE - timedelta(weeks=n), ()) is None
    )
    db.add_plan(ALUNO, status="published", strategy="cutting", effective_from=ancora,
                published_at=db.now - timedelta(days=200), diet_break_pattern="matador")
    db.phase_periods.append({"id": 1, "user_id": ALUNO, "kind": "refeed", "starts_on": HOJE - timedelta(days=1),
                             "ends_on": HOJE - timedelta(days=1), "created_at": db.now, "cancelled_at": None})
    linhas = svc.ensure_daily_targets(db.conn(), ALUNO, janela, today=HOJE)
    entradas = svc.load_phase_inputs(db.conn().cursor(), ALUNO)
    fases = {date.fromisoformat(str(linha["local_date"])): linha["phase_kind"] for linha in linhas}
    # Só os dias não congelados são materializados (ontem em diante); cada um traz a fase do dono.
    esperado = {
        dia: (None if (f := phases.phase_kind_for(dia, entradas)) is None else f.value) for dia in janela.days() if dia in fases
    }
    assert fases == esperado
    assert fases[HOJE - timedelta(days=1)] == "refeed" and fases[HOJE] == "diet_break"


def _espiao_do_balanco(monkeypatch) -> list:
    """Fase do dia de cada meta que `calorie_balance_checks` recebe (as checagens julgam o plano SEM a fase)."""
    vistos: list = []
    real = plans_mod.calorie_balance_checks

    def espiao(settings, sujeito, target, **kw):
        vistos.append(target.phase_kind)
        return real(settings, sujeito, target, **kw)

    monkeypatch.setattr(plans_mod, "calorie_balance_checks", espiao)
    return vistos


def test_previa_do_formulario_nao_salvo_usa_o_padrao_digitado_e_checa_sem_fase(admin, db, monkeypatch):
    """`POST /plan-preview`: o padrão digitado vale a partir de hoje (rascunho com id sentinela), e a checagem do balanço
    julga o dia comum, não o refeed."""
    from app.domain.nutrition.phases import PhaseKind

    _com_gordura(db)
    db.add_plan(ALUNO, status="published", strategy="cutting", effective_from=HOJE, published_at=db.now - timedelta(hours=1))
    vistos = _espiao_do_balanco(monkeypatch)
    previa = admin.post("/nutrition/plan-preview", json={"user_id": ALUNO, "strategy": "cutting", "refeed_weekdays": [SABADO]})
    assert previa.status_code == 200, previa.text
    assert previa.json()["target"]["phase_kind"] == PhaseKind.REFEED.value
    assert vistos == [None]
    sem_padrao = admin.post("/nutrition/plan-preview", json={"user_id": ALUNO, "strategy": "cutting"})
    assert sem_padrao.json()["target"]["phase_kind"] is None
    assert plans_mod.UNSAVED_DRAFT_PLAN_ID < 1  # nunca colide com id real (AUTO_INCREMENT)


def test_publicacao_e_plan_checks_julgam_o_plano_sem_a_fase_do_dia(admin, db, monkeypatch):
    from dataclasses import replace

    from fastapi import HTTPException

    from app.domain.nutrition.carb_cycling import DayKind
    from app.domain.nutrition.phases import PhaseKind

    _com_gordura(db)
    vigente = db.add_plan(ALUNO, status="published", strategy="cutting", effective_from=HOJE,
                          published_at=db.now - timedelta(hours=1))
    rascunho = _novo_rascunho(admin, strategy="cutting", refeed_weekdays=[SABADO])
    # `_plan_checks` com ciclo (não sai cedo): a meta que ele julga vem de entradas SEM a fase.
    vistos_dia: list = []
    real_compute = plans_mod.compute_day

    def espiao_dia(entradas, *a, **k):
        vistos_dia.append(entradas.phase_inputs)
        return real_compute(entradas, *a, **k)

    monkeypatch.setattr(plans_mod, "compute_day", espiao_dia)
    tipos = list(DayKind)
    ciclo = replace(svc.settings_from_row(db.plans[rascunho["id"]]), cycle_kinds=tuple(tipos[i % len(tipos)] for i in range(7)))
    try:
        plans_mod._plan_checks(db.conn(), ALUNO, ciclo, HOJE)
    except HTTPException:
        pass  # bloqueio do piso do ciclo não importa aqui: só a fase da meta julgada
    assert vistos_dia == [None]
    monkeypatch.setattr(plans_mod, "compute_day", real_compute)
    vistos = _espiao_do_balanco(monkeypatch)
    publicado = _publicar(admin, rascunho["id"], vigente)
    assert publicado.status_code == 200, publicado.text
    assert _fases_por_dia(publicado)[HOJE.isoformat()] == PhaseKind.REFEED.value  # a meta materializada tem a fase
    assert vistos and set(vistos) == {None}  # publicação e prévia gravada checam o dia comum


def test_sem_padrao_nem_periodos_nenhuma_fase_e_mesmo_hash(admin, db):
    """Não regressão: cutting sem padrão nem períodos publica sem fase, e o hash da meta não muda com a L93c2."""
    _com_gordura(db)
    rascunho = _novo_rascunho(admin, strategy="cutting")
    publicado = _publicar(admin, rascunho["id"], None)
    assert publicado.status_code == 200, publicado.text
    assert all(fase is None for fase in _fases_por_dia(publicado).values())
    antes = {k: v["inputs_hash"] for k, v in db.targets.items() if "inputs_hash" in v}
    from app.domain.nutrition.daily_target import week_window

    svc.ensure_daily_targets(db.conn(), ALUNO, week_window(HOJE), today=HOJE)
    assert {k: v["inputs_hash"] for k, v in db.targets.items() if "inputs_hash" in v} == antes


# ---------------------------------------------------------------------------
# #598: equilíbrio semanal nas rotas
# ---------------------------------------------------------------------------


def test_equilibrio_rascunho_novo_sem_a_chave_nasce_ligado_e_edicao_herda(admin):
    plano = _novo_rascunho(admin)
    assert plano["weekly_balance"] is True and plano["weekly_balance_active"] is True
    admin.put(f"/nutrition/plans/{plano['id']}", json={"strategy": "maintenance", "weekly_balance": False})
    editado = admin.put(f"/nutrition/plans/{plano['id']}", json={"strategy": "maintenance", "protein_g_per_kg": 1.9})
    assert editado.status_code == 200 and editado.json()["weekly_balance"] is False


def test_equilibrio_null_no_piso_e_no_teto_limpa_e_omitido_herda(admin):
    plano = _novo_rascunho(admin, weekly_balance_floor_kcal=1500, weekly_balance_cap_kcal=3000)
    assert (plano["weekly_balance_floor_kcal"], plano["weekly_balance_cap_kcal"]) == (1500, 3000)
    herdou = admin.put(f"/nutrition/plans/{plano['id']}", json={"strategy": "maintenance"}).json()
    assert (herdou["weekly_balance_floor_kcal"], herdou["weekly_balance_cap_kcal"]) == (1500, 3000)
    limpo = admin.put(f"/nutrition/plans/{plano['id']}", json={"strategy": "maintenance", "weekly_balance_floor_kcal": None, "weekly_balance_cap_kcal": None}).json()
    assert limpo["weekly_balance_floor_kcal"] is None and limpo["weekly_balance_cap_kcal"] is None


def test_equilibrio_modo_fator_incluido_guarda_a_chave_mas_nao_fica_ativo(admin):
    plano = _novo_rascunho(admin, tdee_mode="included_in_factor", weekly_balance=True)
    assert plano["weekly_balance"] is True and plano["weekly_balance_active"] is False


def test_equilibrio_piso_fora_da_faixa_so_vale_com_a_chave_ligada(admin):
    ok = admin.post("/nutrition/plans", json={"user_id": ALUNO, "strategy": "maintenance", "weekly_balance": False, "weekly_balance_floor_kcal": 100})
    assert ok.status_code == 201, ok.text
    ruim = admin.post("/nutrition/plans", json={"user_id": ALUNO, "strategy": "maintenance", "weekly_balance": True, "weekly_balance_floor_kcal": 100})
    assert ruim.status_code in (400, 422)
