"""#730: a prévia da refeição diz quanto ela consome da meta do dia (`weekly_budget.meal_target_share`), com a MESMA
meta que o Diário mostra depois de salvar."""

from __future__ import annotations

import logging
from datetime import date

import pytest

from app import nutrition_days as days_mod
from app import nutrition_meals as meals_mod
from app import nutrition_targets_service as svc
from app.domain.nutrition import meal_math as mm
from app.domain.nutrition import weekly_budget as wb
from tests.support.nutrition_diary_fake import FakeDiaryCursor
from tests.unit.test_nutrition_days_routes import ADMIN, ALUNO, INICIO_DO_PLANO, OUTRO, _client, _registrar
from tests.unit.test_nutrition_days_routes import db as _db_base  # noqa: F401 - fixture

pytestmark = pytest.mark.usefixtures("permissoes_por_papel")

HOJE = date(2026, 12, 9)  # depois de MACRO_SWAP_EFFECTIVE_FROM
CAMPOS = ["energy_kcal", "protein_g", "carbohydrates_g", "total_fat_g"]
OLEO = {"energy_kcal": 884.0, "carbohydrates_g": 0.0, "protein_g": 0.0, "total_fat_g": 100.0, "fiber_g": 0.0,
        "sodium_mg": 0.0}


@pytest.fixture
def db(_db_base, monkeypatch):  # noqa: F811
    monkeypatch.setattr(days_mod, "_today_for", lambda conn, user_id: HOJE)
    return _db_base


def _dia(cliente, **params) -> dict:
    resposta = cliente.get(f"/nutrition/days/{HOJE.isoformat()}", params=params)
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def _previa(cliente, food_id, gramas=200, **extra) -> dict:
    corpo = {"local_date": HOJE.isoformat(), "meal_slot": "dinner",
             "items": [{"food_id": food_id, "quantity": gramas, "unit": "g"}], **extra}
    resposta = cliente.post("/nutrition/meals/preview", json=corpo)
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def _linhas(previa) -> dict:
    return {linha["field"]: linha for linha in previa["target_share"]["rows"]}


def test_sem_outras_refeicoes(db):
    cliente = _client()
    dia = _dia(cliente)
    meta, consumo = dia["target"], dia["balance"]["rows"][0]
    assert consumo["consumed_share"] == 0.0 and consumo["consumed_complete"] is True
    linhas = _linhas(_previa(cliente, db.arroz, 200))
    assert list(linhas) == CAMPOS
    kcal = linhas["energy_kcal"]
    assert kcal["target"] == pytest.approx(meta["kcal"])
    assert kcal["before"] == 0 and kcal["before_complete"] is True and kcal["meal_complete"] is True
    assert kcal["meal"] == kcal["after"] == pytest.approx(2 * 128.26)
    assert kcal["meal_share"] == kcal["after_share"] == pytest.approx(2 * 128.26 / meta["kcal"])
    assert kcal["remaining"] == pytest.approx(meta["kcal"] - 2 * 128.26) and kcal["excess"] == 0


def test_com_outras_refeicoes_e_edicao_que_nao_conta_em_dobro(db):
    cliente = _client()
    _dia(cliente)
    _registrar(cliente, HOJE, 100, food_id=db.arroz)
    editada = _registrar(cliente, HOJE, 300, food_id=db.arroz)
    nova = _linhas(_previa(cliente, db.arroz, 200))["energy_kcal"]
    assert nova["before"] == pytest.approx(4 * 128.26, abs=0.01)
    assert nova["after"] == pytest.approx(6 * 128.26, abs=0.01)
    edicao = _linhas(_previa(cliente, db.arroz, 200, meal_id=editada["id"]))["energy_kcal"]
    assert edicao["before"] == pytest.approx(128.26, abs=0.01)
    assert edicao["after"] == pytest.approx(3 * 128.26, abs=0.01)


def test_passa_da_meta_e_o_ajuste_de_macros_vale(db):
    cliente = _client()
    meta = _dia(cliente)["target"]
    oleo = db.add_food("Óleo de soja", **OLEO)
    linhas = _linhas(_previa(cliente, oleo, meta["fat_g"] + 10))
    gordura = linhas["total_fat_g"]
    assert gordura["excess"] == pytest.approx(10) and gordura["remaining"] == 0 and gordura["after_share"] > 1
    assert linhas["carbohydrates_g"]["target"] < meta["carbs_g"]  # `macro_swap` sobre o dia com esta refeição


def test_paridade_com_o_diario_depois_de_salvar(db):
    cliente = _client()
    meta = _dia(cliente)["target"]
    oleo = db.add_food("Óleo de soja", **OLEO)
    _registrar(cliente, HOJE, 250, food_id=db.arroz)
    gramas = meta["fat_g"] + 5
    previa = _linhas(_previa(cliente, oleo, gramas))
    _registrar(cliente, HOJE, gramas, food_id=oleo)
    balanco = {linha["field"]: linha for linha in _dia(cliente)["balance"]["rows"]}
    for campo in CAMPOS:
        antes, depois = previa[campo], balanco[campo]
        assert antes["target"] is not None and depois["target"] is not None, campo
        assert antes["target"] == pytest.approx(depois["target"], abs=0.05), campo
        assert antes["after"] == pytest.approx(depois["intake"], abs=0.05), campo
        assert antes["remaining"] == pytest.approx(depois["to_consume"], abs=0.05), campo
        assert antes["excess"] == pytest.approx(depois["excess"], abs=0.05), campo
        assert antes["after_share"] == pytest.approx(depois["share"], abs=0.001), campo


def test_nutriente_ausente_conta_como_zero_e_marca_o_minimo(db):
    cliente = _client()
    _dia(cliente)
    sem_proteina = db.add_food("Sem proteína informada", energy_kcal=100.0, carbohydrates_g=10.0, total_fat_g=20.0)
    linha = _linhas(_previa(cliente, sem_proteina, 100))["protein_g"]
    assert linha["meal"] == 0 and linha["meal_complete"] is False and linha["before_complete"] is True
    _registrar(cliente, HOJE, 100, food_id=sem_proteina)
    linha = _linhas(_previa(cliente, db.arroz, 100))["protein_g"]
    assert linha["before"] == 0 and linha["before_complete"] is False and linha["meal_complete"] is True
    assert linha["after"] == pytest.approx(2.52)


def test_meta_zero_ou_campo_sem_meta_nao_da_fracao():
    refeicao = mm.sum_items([mm.item_nutrition(mm.nutrients_from_values(OLEO), mm.resolve_amount(10, "g", "g", None))])
    linhas = {r.field: r for r in wb.meal_target_share(wb.target_macros(2000, None, 200, 0), None, refeicao)}
    gordura = linhas["total_fat_g"]
    assert gordura.meal_share is None and gordura.after_share is None
    assert gordura.excess == pytest.approx(10) and gordura.remaining == 0
    proteina = linhas["protein_g"]
    assert proteina.target is None and proteina.meal_share is None
    assert proteina.remaining is None and proteina.excess is None


def test_sem_meta_gravada(db):
    previa = _previa(_client(), db.arroz, local_date=date(INICIO_DO_PLANO.year, 9, 1).isoformat())
    assert previa["target_share"]["rows"] == []
    [limitacao] = previa["target_share"]["limitations"]
    assert limitacao["code"] == wb.LIMIT_NO_DAY_TARGET and limitacao["label"] != limitacao["code"]
    assert db.targets == {}  # a prévia não materializa


def test_falha_da_leitura_nao_derruba_a_previa(db, monkeypatch, caplog):
    def _falha(*args):
        raise RuntimeError("segredo do banco")

    monkeypatch.setattr(svc, "read_targets", _falha)
    with caplog.at_level(logging.WARNING, logger=meals_mod.logger.name):
        previa = _previa(_client(), db.arroz)
    assert previa["target_share"] is None and previa["totals"]["nutrients"]["energy_kcal"] > 0
    assert "meal_target_share_failed error=RuntimeError" in caplog.text and "segredo" not in caplog.text


def test_admin_para_o_aluno_usa_a_meta_do_aluno(db):
    meta = _dia(_client("admin", ADMIN), user_id=ALUNO)["target"]
    db.targets[(ADMIN, HOJE)] = {**db.targets[(ALUNO, HOJE)], "user_id": ADMIN, "kcal_target": 999}
    linhas = _linhas(_previa(_client("admin", ADMIN), db.arroz, user_id=ALUNO))
    assert linhas["energy_kcal"]["target"] == pytest.approx(meta["kcal"])
    assert _client("regular", OUTRO).post("/nutrition/meals/preview", json={
        "user_id": ALUNO, "local_date": HOJE.isoformat(),
        "items": [{"food_id": db.arroz, "quantity": 1, "unit": "g"}]}).status_code == 403


def test_sao_so_duas_consultas_a_mais_e_no_fim(db, monkeypatch):
    cliente = _client()
    _dia(cliente)
    consultas: list[str] = []
    original = FakeDiaryCursor.execute

    def _espia(self, sql, params=None):
        consultas.append(sql)
        return original(self, sql, params)

    monkeypatch.setattr(FakeDiaryCursor, "execute", _espia)
    _previa(cliente, db.arroz)
    com = list(consultas)
    consultas.clear()
    monkeypatch.setattr(meals_mod, "_target_share", lambda *a: None)
    _previa(cliente, db.arroz)
    assert com == consultas + [svc._TARGETS_SQL, meals_mod.MEALS_OF_RANGE_SQL]


@pytest.mark.parametrize(
    ("meta", "gramas", "fracao", "completo"),
    [
        (2000, None, 0.0, True),  # sem refeição, com meta
        (None, None, None, True),  # sem meta
        (0, None, None, True),  # meta 0
        (2000, {"energy_kcal": 500.0}, 0.25, True),
        (2000, {"protein_g": 10.0}, None, False),  # energia não informada
    ],
)
def test_consumido_do_dia_no_balanco(meta, gramas, fracao, completo):
    totais = None
    if gramas is not None:
        item = mm.item_nutrition(mm.nutrients_from_values(gramas), mm.resolve_amount(100, "g", "g", None))
        totais = mm.sum_items([item])
    alvo = None if meta is None else wb.target_macros(meta, None, None, None)
    linha = wb.day_balance(alvo, totais).to_dict()["rows"][0]
    assert (linha["target"], linha["consumed_share"], linha["consumed_complete"]) == (meta, fracao, completo)
    if totais is None:
        assert linha["share"] is None and linha["remaining"] is None
