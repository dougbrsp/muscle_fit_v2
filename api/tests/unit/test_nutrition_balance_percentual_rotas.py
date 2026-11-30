# ruff: noqa: F811
"""Ajuste calórico percentual (#372) nas rotas do plano: gravação, releitura, prévia (`can_publish`, referência de gasto e
peso), publicação recusada e plano sem o modo idêntico. Banco em memória: `tests/support/nutrition_fake.py` (mesmos fakes
de `test_nutrition_plano_autogerido_rotas.py`)."""

from __future__ import annotations

from datetime import timedelta

import pytest

from app import nutrition_targets_service as svc
from app.domain.nutrition import plan as plan_mod
from app.domain.nutrition import strategy
from app.domain.nutrition.daily_target import compute_daily_target, rest_day_context
from app.domain.nutrition.macros import PROTEIN_FAT_EXCESS_FIELDS
from tests.unit.test_nutrition_plano_autogerido_rotas import (  # noqa: F401  (fixtures `db`/`hoje` e pytestmark)
    ALUNO, MANUAL, SEGUNDA, _cliente, _codigos, _criar, db, hoje, pytestmark,
)

PESO = 90.0


def _corpo(share=0.10, fat=0.8, strategy="cutting", **extra):
    return {
        "strategy": strategy,
        "protein_g_per_kg": 2.0,
        "manual_targets": {"calorie_balance": {"share": share, "fat_g_per_kg": fat}},
        **extra,
    }


@pytest.fixture
def db90(db):
    db.add_weight(ALUNO, SEGUNDA - timedelta(days=1), PESO)
    return db


def _previa(cliente, plano_id):
    return cliente.post(f"/nutrition/plans/{plano_id}/preview")


# --- gravação e releitura ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("share,fat", [(0.10, 0.8), (0.075, 0.85)])
def test_rascunho_grava_e_relê_o_percentual(db90, share, fat):
    cliente = _cliente()
    criado = cliente.post("/nutrition/plans", json=_corpo(share, fat))
    assert criado.status_code == 201, criado.text
    linha = db90.plans[criado.json()["id"]]
    assert linha["manual_targets_json"] == {"calorie_balance": {"share": share, "fat_g_per_kg": fat}}
    assert linha["weekly_rate_share"] is None and linha["surplus_share"] is None and linha["carb_min_g_per_kg"] is None
    relido = cliente.get("/nutrition/plans", params={"user_id": ALUNO}).json()["items"][0]
    assert relido["calorie_balance"] == {"share": share, "fat_g_per_kg": fat}
    assert svc.settings_from_row(linha).calorie_balance == plan_mod.CalorieBalance(share=share, fat_g_per_kg=fat)


def test_plano_sem_o_modo_grava_o_mesmo_json_de_antes(db90):
    cliente = _cliente()
    manual = _criar(cliente, manual_targets=MANUAL).json()
    assert db90.plans[manual["id"]]["manual_targets_json"] == {**MANUAL, "training_mode": "fixed"}
    assert "calorie_balance" not in manual
    sem_nada = _criar(cliente, strategy="cutting").json()
    assert db90.plans[sem_nada["id"]]["manual_targets_json"] is None
    assert "calorie_balance" not in sem_nada


def test_percentual_com_ritmo_e_recusado_na_entrada(db90):
    resposta = _cliente().post("/nutrition/plans", json=_corpo(weekly_rate_share=0.007))
    assert resposta.status_code == 400
    assert "calorie_balance_replaces_field:weekly_rate_share" in _codigos(resposta)


# --- prévia -----------------------------------------------------------------------------------------------------------


def test_previa_mostra_meta_macros_e_referencia_de_gasto_e_peso(db90):
    cliente = _cliente()
    plano = cliente.post("/nutrition/plans", json=_corpo()).json()
    previa = _previa(cliente, plano["id"])
    assert previa.status_code == 200, previa.text
    corpo = previa.json()
    ref = corpo["calorie_balance"]
    assert ref["share"] == 0.10 and ref["fat_g_per_kg"] == 0.8 and ref["protein_g_per_kg"] == 2.0
    assert ref["weight_kg"] == PESO and ref["tdee_kcal"] == corpo["target"]["tdee"]["kcal"]
    macros = corpo["target"]["macros"]
    assert macros["protein_g"] == pytest.approx(180, abs=0.5) and macros["fat_g"] == pytest.approx(72, abs=0.5)
    assert macros["kcal"] == pytest.approx(0.9 * ref["tdee_kcal"], abs=1)
    assert macros["carb_g"] == pytest.approx((macros["kcal"] - 180 * 4 - 72 * 9) / 4, abs=1)
    assert corpo["can_publish"] is True and corpo["blocking"] == []
    # A meta que o diário lê (materializada na publicação) é a mesma da prévia, para as mesmas entradas.
    publicado = cliente.post(f"/nutrition/plans/{plano['id']}/publish", json={"expected_current_id": None})
    assert publicado.status_code == 200, publicado.text
    alvo = next(t for t in publicado.json()["targets"] if str(t.get("local_date")) == corpo["today"])
    assert float(alvo["kcal"]) == pytest.approx(macros["kcal"], abs=1)
    assert float(alvo["carbs_g"]) == pytest.approx(macros["carb_g"], abs=0.5)
    assert float(alvo["tdee_kcal"]) == pytest.approx(ref["tdee_kcal"], abs=1)
    assert float(alvo["protein_g"]) == pytest.approx(macros["protein_g"], abs=0.5)
    assert float(alvo["fat_g"]) == pytest.approx(macros["fat_g"], abs=0.5)


def test_superavit_no_bulking(db90):
    cliente = _cliente()
    plano = cliente.post("/nutrition/plans", json=_corpo(share=0.10, fat=1.0, strategy="bulking")).json()
    corpo = _previa(cliente, plano["id"]).json()
    macros, ref = corpo["target"]["macros"], corpo["calorie_balance"]
    assert macros["kcal"] == pytest.approx(1.1 * ref["tdee_kcal"], abs=1)
    assert macros["fat_g"] == pytest.approx(90, abs=0.5) and corpo["can_publish"] is True


def test_configuracao_inviavel_salva_mas_nao_publica(db90):
    cliente = _cliente()
    criado = cliente.post("/nutrition/plans", json=_corpo(share=0.10, fat=3.0))
    assert criado.status_code == 201, criado.text  # o rascunho salva
    corpo = _previa(cliente, criado.json()["id"]).json()
    bloqueios = {item["code"]: item["label"] for item in corpo["blocking"]}
    assert corpo["can_publish"] is False
    for campo in ("protein_g_per_kg", "fat_g_per_kg"):
        codigo = f"{plan_mod.ERR_BALANCE_PROTEIN_FAT_EXCESS}:{campo}"
        assert codigo in bloqueios and bloqueios[codigo]
    publicar = cliente.post(f"/nutrition/plans/{criado.json()['id']}/publish", json={"expected_current_id": None})
    assert publicar.status_code == 400 and publicar.json()["detail"]["error"] == "invalid_plan"
    assert set(_codigos(publicar)) == {f"{plan_mod.ERR_BALANCE_PROTEIN_FAT_EXCESS}:protein_g_per_kg",
                                       f"{plan_mod.ERR_BALANCE_PROTEIN_FAT_EXCESS}:fat_g_per_kg"}
    assert db90.plans[criado.json()["id"]]["status"] == "draft"


def test_sem_peso_o_rascunho_salva_e_a_previa_informa_o_que_falta(db90):
    db90.composition.clear()
    cliente = _cliente()
    criado = cliente.post("/nutrition/plans", json=_corpo())
    assert criado.status_code == 201, criado.text
    previa = _previa(cliente, criado.json()["id"])
    assert previa.status_code == 422 and previa.json()["detail"]["missing"]
    publicar = cliente.post(f"/nutrition/plans/{criado.json()['id']}/publish", json={"expected_current_id": None})
    assert publicar.status_code in (400, 422) and db90.plans[criado.json()["id"]]["status"] == "draft"


def test_sem_gasto_o_dado_que_falta_e_informado(db90):
    db90.profiles[ALUNO]["activity_level"] = None  # sem nível de atividade não há gasto clássico
    cliente = _cliente()
    criado = cliente.post("/nutrition/plans", json=_corpo())
    assert criado.status_code == 201, criado.text
    previa = _previa(cliente, criado.json()["id"])
    assert previa.status_code == 422
    assert previa.json()["detail"]["missing"]


def test_checagem_do_dono_aponta_o_gasto_que_falta():
    """O 422 do sujeito cobre a rota; a checagem do dono (usada pela prévia e pela publicação) diz o código próprio."""
    from app.domain.nutrition.anthropometrics import Sex, Subject

    settings = plan_mod.build_plan_settings(
        strategy="cutting", protein_g_per_kg=2.0, manual_targets={"calorie_balance": {"share": 0.1, "fat_g_per_kg": 0.8}}
    ).settings
    sujeito = Subject(sex=Sex.MALE, age_years=36, height_cm=180.0, weight_kg=PESO, body_fat_percent=None, activity_level=None)
    meta = compute_daily_target(sujeito, settings.plan_params(), rest_day_context(settings.tdee_mode, SEGUNDA))
    erros, _ = plan_mod.calorie_balance_checks(settings, sujeito, meta)
    assert erros == (plan_mod.ERR_BALANCE_REQUIRES_TDEE,)


# --- viabilidade também no dia de descanso (revisão da #372) -------------------------------------------------------------


def _corpo_gasto_por_dia(share, fat, proteina):
    return _corpo(share, fat, tdee_mode="explicit_training", protein_g_per_kg=proteina)


def _treino_hoje(db90, hoje, kcal=1500):
    hoje["dia"] = SEGUNDA
    db90.add_session(ALUNO, SEGUNDA, kcal)


def test_viavel_hoje_e_inviavel_no_descanso_bloqueia_previa_e_publicacao(db90, hoje):
    _treino_hoje(db90, hoje)
    cliente = _cliente()
    criado = cliente.post("/nutrition/plans", json=_corpo_gasto_por_dia(strategy.CUT_MAX_DEFICIT_SHARE, 1.5, 2.4))  # L94: teto 0,20 (antes 0,25)
    assert criado.status_code == 201, criado.text  # o rascunho salva
    plano_id = criado.json()["id"]
    corpo = _previa(cliente, plano_id).json()
    bloqueios = {item["code"]: item["label"] for item in corpo["blocking"]}
    esperados = {f"{plan_mod.ERR_BALANCE_PROTEIN_FAT_EXCESS_REST_DAY}:{c}" for c in PROTEIN_FAT_EXCESS_FIELDS}
    # só os códigos do descanso: hoje (com treino) a conta fecha
    assert corpo["can_publish"] is False and set(bloqueios) == esperados and all(bloqueios.values())
    publicar = cliente.post(f"/nutrition/plans/{plano_id}/publish", json={"expected_current_id": None})
    assert publicar.status_code == 400 and set(_codigos(publicar)) == esperados
    assert db90.plans[plano_id]["status"] == "draft"


def test_viavel_nos_dois_dias_publica(db90, hoje):
    _treino_hoje(db90, hoje, 600)
    cliente = _cliente()
    plano_id = cliente.post("/nutrition/plans", json=_corpo_gasto_por_dia(0.15, 0.9, 2.0)).json()["id"]
    corpo = _previa(cliente, plano_id).json()
    assert corpo["can_publish"] is True and corpo["blocking"] == []
    publicado = cliente.post(f"/nutrition/plans/{plano_id}/publish", json={"expected_current_id": None})
    assert publicado.status_code == 200, publicado.text
    # a leitura pública do plano publicado devolve o modo
    relido = next(p for p in cliente.get("/nutrition/plans", params={"user_id": ALUNO}).json()["items"] if p["id"] == plano_id)
    assert relido["status"] == "published"
    assert relido["calorie_balance"] == {"share": 0.15, "fat_g_per_kg": 0.9}
