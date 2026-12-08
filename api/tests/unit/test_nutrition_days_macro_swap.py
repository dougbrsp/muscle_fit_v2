"""GET /nutrition/days/{date} com o transbordo entre macros (#472): o saldo usa a meta ajustada pelo dono
`macro_swap`, `target` continua a meta-base gravada e `target_adjustment` traz base/ajustada/flag. "Hoje" é um dia
a partir de `MACRO_SWAP_EFFECTIVE_FROM`; o `HOJE` das fixtures (17/10) fica antes da vigência e sai sem ajuste."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app import nutrition_days as days_mod
from app.domain.nutrition.macro_swap import (
    CARB_EXCESS_PROTEIN_REDUCTION_G,
    FAT_EXCESS_CARB_REDUCTION_G,
    FAT_EXCESS_PROTEIN_REDUCTION_G,
)
from tests.unit.test_nutrition_days_routes import HOJE as ANTES_DA_VIGENCIA
from tests.unit.test_nutrition_days_routes import INICIO_DO_PLANO, _client, _registrar
from tests.unit.test_nutrition_days_routes import db as _db_base  # noqa: F401 - fixture

pytestmark = pytest.mark.usefixtures("permissoes_por_papel")

HOJE = date(2026, 12, 9)  # depois de MACRO_SWAP_EFFECTIVE_FROM (08/12/2026)


@pytest.fixture
def db(_db_base, monkeypatch):  # noqa: F811
    monkeypatch.setattr(days_mod, "_today_for", lambda conn, user_id: HOJE)
    return _db_base

OLEO = {"energy_kcal": 884.0, "carbohydrates_g": 0.0, "protein_g": 0.0, "total_fat_g": 100.0, "fiber_g": 0.0,
        "sodium_mg": 0.0}
ACUCAR = {**OLEO, "energy_kcal": 400.0, "carbohydrates_g": 100.0, "total_fat_g": 0.0}


def _linha(corpo, campo):
    return next(linha for linha in corpo["balance"]["rows"] if linha["field"] == campo)


def test_excesso_de_gordura_reduz_a_meta_de_carboidratos_no_saldo(db):  # noqa: F811
    cliente = _client()
    oleo = db.add_food("Óleo de soja", **OLEO)
    meta = cliente.get(f"/nutrition/days/{HOJE.isoformat()}").json()["target"]
    gordura = meta["fat_g"] + 10
    refeicao = _registrar(cliente, HOJE, gordura, food_id=oleo)
    corpo = cliente.get(f"/nutrition/days/{HOJE.isoformat()}").json()

    base_carbo = corpo["target"]["carbs_g"]
    assert base_carbo == meta["carbs_g"]  # meta-base gravada intacta
    esperado = max(base_carbo - 10 * FAT_EXCESS_CARB_REDUCTION_G, 0.0)
    ajuste = corpo["target_adjustment"]
    assert ajuste["carbs_g"]["base"] == pytest.approx(base_carbo)
    assert ajuste["carbs_g"]["adjusted"] == pytest.approx(esperado) and ajuste["carbs_g"]["is_adjusted"] is True
    assert ajuste["fat_g"] == {"base": pytest.approx(meta["fat_g"]), "adjusted": pytest.approx(meta["fat_g"]),
                               "is_adjusted": False}
    carbo = _linha(corpo, "carbohydrates_g")
    assert carbo["target"] == pytest.approx(esperado)
    assert carbo["remaining"] == pytest.approx(esperado) and carbo["to_consume"] == pytest.approx(esperado)
    gord = _linha(corpo, "total_fat_g")
    assert gord["target"] == pytest.approx(meta["fat_g"]) and gord["excess"] == pytest.approx(10)
    # proteína e energia não mudam: o carboidrato (sem consumo) tem espaço para todo o excesso de gordura
    assert ajuste["protein_g"]["is_adjusted"] is False
    assert _linha(corpo, "protein_g")["target"] == pytest.approx(meta["protein_g"])
    assert _linha(corpo, "energy_kcal")["target"] == pytest.approx(meta["kcal"])

    # Excluir o lançamento elimina o excesso: a meta de carboidratos volta à base.
    assert cliente.delete(f"/nutrition/meals/{refeicao['id']}").status_code in (200, 204)
    corpo = cliente.get(f"/nutrition/days/{HOJE.isoformat()}").json()
    assert corpo["target_adjustment"]["carbs_g"]["is_adjusted"] is False
    assert _linha(corpo, "carbohydrates_g")["target"] == pytest.approx(base_carbo)


def test_gordura_e_carboidrato_acima_transbordam_somados_para_a_proteina(db):  # noqa: F811
    cliente = _client()
    oleo = db.add_food("Óleo de soja", **OLEO)
    acucar = db.add_food("Açúcar refinado", **ACUCAR)
    meta = cliente.get(f"/nutrition/days/{HOJE.isoformat()}").json()["target"]
    _registrar(cliente, HOJE, meta["fat_g"] + 10, food_id=oleo)
    _registrar(cliente, HOJE, meta["carbs_g"] + 10, food_id=acucar)
    corpo = cliente.get(f"/nutrition/days/{HOJE.isoformat()}").json()

    assert corpo["target"]["protein_g"] == meta["protein_g"]  # meta-base gravada intacta
    esperado = max(meta["protein_g"] - 10 * FAT_EXCESS_PROTEIN_REDUCTION_G - 10 * CARB_EXCESS_PROTEIN_REDUCTION_G, 0.0)
    ajuste = corpo["target_adjustment"]
    assert ajuste["protein_g"]["base"] == pytest.approx(meta["protein_g"])
    assert ajuste["protein_g"]["adjusted"] == pytest.approx(esperado) and ajuste["protein_g"]["is_adjusted"] is True
    assert ajuste["fat_g"]["is_adjusted"] is False and ajuste["carbs_g"]["is_adjusted"] is False
    assert _linha(corpo, "protein_g")["target"] == pytest.approx(esperado)
    assert _linha(corpo, "carbohydrates_g")["target"] == pytest.approx(meta["carbs_g"])


def test_sem_excesso_mostra_a_base_e_sem_refeicao_tambem(db):  # noqa: F811
    cliente = _client()
    corpo = cliente.get(f"/nutrition/days/{HOJE.isoformat()}").json()
    ajuste = corpo["target_adjustment"]
    assert not any(ajuste[campo]["is_adjusted"] for campo in ("fat_g", "carbs_g", "protein_g"))
    assert ajuste["carbs_g"]["adjusted"] == pytest.approx(corpo["target"]["carbs_g"])
    assert ajuste["protein_g"]["adjusted"] == pytest.approx(corpo["target"]["protein_g"])
    _registrar(cliente, HOJE, 100, food_id=db.arroz)
    corpo = cliente.get(f"/nutrition/days/{HOJE.isoformat()}").json()
    assert corpo["target_adjustment"]["carbs_g"]["is_adjusted"] is False
    assert _linha(corpo, "carbohydrates_g")["target"] == pytest.approx(corpo["target"]["carbs_g"])


def test_dia_anterior_a_vigencia_mostra_a_meta_base(db):  # noqa: F811
    cliente = _client()
    oleo = db.add_food("Óleo de soja", **OLEO)
    meta = cliente.get(f"/nutrition/days/{ANTES_DA_VIGENCIA.isoformat()}").json()["target"]
    _registrar(cliente, ANTES_DA_VIGENCIA, meta["fat_g"] + 10, food_id=oleo)
    corpo = cliente.get(f"/nutrition/days/{ANTES_DA_VIGENCIA.isoformat()}").json()
    ajuste = corpo["target_adjustment"]
    for campo in ("fat_g", "carbs_g", "protein_g"):
        assert ajuste[campo]["is_adjusted"] is False and ajuste[campo]["adjusted"] == ajuste[campo]["base"]
    assert _linha(corpo, "carbohydrates_g")["target"] == pytest.approx(meta["carbs_g"])
    assert _linha(corpo, "total_fat_g")["excess"] == pytest.approx(10)  # o excesso existe; só não transborda


def test_sem_meta_o_bloco_e_nulo(db):  # noqa: F811
    antes_do_plano = INICIO_DO_PLANO - timedelta(days=3)
    corpo = _client().get(f"/nutrition/days/{antes_do_plano.isoformat()}").json()
    assert corpo["target"] is None and corpo["target_adjustment"] is None
