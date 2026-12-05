"""Peso final automático da receita (#438): dono `domain/nutrition/recipe.calculate_recipe`."""

from __future__ import annotations

import pytest

from app.domain.nutrition import recipe as rc
from app.domain.nutrition.meal_math import Unit

ARROZ = {"energy_kcal": 350, "carbohydrates_g": 78, "protein_g": 7, "total_fat_g": 1}


def _ing(amount, basis=Unit.GRAM):
    return rc.RecipeIngredient("x", amount, basis, ARROZ)


def test_sem_peso_usa_o_cru_e_marca_auto():
    r = rc.calculate_recipe([_ing(300), _ing(100)], None, allow_auto_weight=True)
    assert r.final_weight_g == r.raw_weight_g == 400
    assert r.final_weight_source == rc.FINAL_WEIGHT_SOURCE_AUTO == "auto"
    assert r.yield_percent == pytest.approx(100)
    assert r.to_dict()["final_weight_source"] == "auto"


def test_peso_informado_vale_e_totais_nao_mudam():
    auto = rc.calculate_recipe([_ing(400)], None, allow_auto_weight=True)
    inf = rc.calculate_recipe([_ing(400)], 300, allow_auto_weight=True)
    assert inf.final_weight_source == rc.FINAL_WEIGHT_SOURCE_INFORMED == "informed"
    assert inf.totals == auto.totals
    assert inf.per_100_g["energy_kcal"] == pytest.approx(auto.totals["energy_kcal"] / 3)


def test_ml_sem_peso_pede_o_peso_final():
    with pytest.raises(rc.RecipeError) as erro:
        rc.calculate_recipe([_ing(100), _ing(200, Unit.MILLILITER)], None, allow_auto_weight=True)
    assert erro.value.code == rc.ERR_FINAL_WEIGHT_REQUIRED_ML and erro.value.message


def test_sem_a_flag_peso_ausente_segue_invalido():
    with pytest.raises(rc.RecipeError) as erro:
        rc.calculate_recipe([_ing(100)], None)
    assert erro.value.code == rc.ERR_INVALID_FINAL_WEIGHT
