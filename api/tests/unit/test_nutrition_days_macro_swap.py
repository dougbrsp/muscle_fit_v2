"""GET /nutrition/days/{date} com a troca gordura × carboidratos (#472): o saldo usa a meta ajustada pelo dono
`macro_swap`, `target` continua a meta-base gravada e `target_adjustment` traz base/ajustada/flag."""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.domain.nutrition.macro_swap import FAT_EXCESS_CARB_REDUCTION_G
from tests.unit.test_nutrition_days_routes import HOJE, INICIO_DO_PLANO, _client, _registrar, db  # noqa: F401 - fixture

pytestmark = pytest.mark.usefixtures("permissoes_por_papel")

OLEO = {"energy_kcal": 884.0, "carbohydrates_g": 0.0, "protein_g": 0.0, "total_fat_g": 100.0, "fiber_g": 0.0,
        "sodium_mg": 0.0}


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
    # proteína e energia não mudam
    assert _linha(corpo, "protein_g")["target"] == pytest.approx(meta["protein_g"])
    assert _linha(corpo, "energy_kcal")["target"] == pytest.approx(meta["kcal"])

    # Excluir o lançamento elimina o excesso: a meta de carboidratos volta à base.
    assert cliente.delete(f"/nutrition/meals/{refeicao['id']}").status_code in (200, 204)
    corpo = cliente.get(f"/nutrition/days/{HOJE.isoformat()}").json()
    assert corpo["target_adjustment"]["carbs_g"]["is_adjusted"] is False
    assert _linha(corpo, "carbohydrates_g")["target"] == pytest.approx(base_carbo)


def test_sem_excesso_mostra_a_base_e_sem_refeicao_tambem(db):  # noqa: F811
    cliente = _client()
    corpo = cliente.get(f"/nutrition/days/{HOJE.isoformat()}").json()
    ajuste = corpo["target_adjustment"]
    assert ajuste["fat_g"]["is_adjusted"] is False and ajuste["carbs_g"]["is_adjusted"] is False
    assert ajuste["carbs_g"]["adjusted"] == pytest.approx(corpo["target"]["carbs_g"])
    _registrar(cliente, HOJE, 100, food_id=db.arroz)
    corpo = cliente.get(f"/nutrition/days/{HOJE.isoformat()}").json()
    assert corpo["target_adjustment"]["carbs_g"]["is_adjusted"] is False
    assert _linha(corpo, "carbohydrates_g")["target"] == pytest.approx(corpo["target"]["carbs_g"])


def test_sem_meta_o_bloco_e_nulo(db):  # noqa: F811
    antes_do_plano = INICIO_DO_PLANO - timedelta(days=3)
    corpo = _client().get(f"/nutrition/days/{antes_do_plano.isoformat()}").json()
    assert corpo["target"] is None and corpo["target_adjustment"] is None
