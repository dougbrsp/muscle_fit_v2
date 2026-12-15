"""Peso final automático da receita (#438): dono `domain/nutrition/recipe.calculate_recipe`."""

from __future__ import annotations

import pytest

from app.domain.nutrition import recipe as rc
from app.domain.nutrition import labels
from app.domain.nutrition.meal_math import DEFAULT_DENSITY_G_PER_ML, Unit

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


def test_ml_sem_peso_usa_a_soma_convertida_com_aviso_de_densidade():
    r = rc.calculate_recipe([_ing(100), _ing(200, Unit.MILLILITER)], None, allow_auto_weight=True)
    assert r.raw_weight_g == r.final_weight_g == 100 + 200 * DEFAULT_DENSITY_G_PER_ML
    assert r.final_weight_source == "auto" and r.yield_percent == pytest.approx(100)
    assert rc.LIMIT_RAW_WEIGHT_ASSUMES_ML_DENSITY in r.limitations
    assert f"{DEFAULT_DENSITY_G_PER_ML:g} g/ml" in labels.limitation_label(rc.LIMIT_RAW_WEIGHT_ASSUMES_ML_DENSITY)


def test_receita_da_issue_534_soma_498_5_com_ml_e_g():
    ingredientes = [_ing(q, Unit.MILLILITER if q == 40 else Unit.GRAM) for q in (263, 130, 30, 18, 40, 17, 0.5)]
    r = rc.calculate_recipe(ingredientes, None, allow_auto_weight=True)
    assert r.raw_weight_g == r.final_weight_g == pytest.approx(498.5)
    assert rc.LIMIT_RAW_WEIGHT_ASSUMES_ML_DENSITY in r.limitations


def test_base_ml_lancada_em_g_ou_ml_entra_na_soma():
    # a rota já entrega `amount` na base do alimento; o motor só soma convertido
    assert rc.calculate_recipe([_ing(250, Unit.MILLILITER), _ing(50)], 300).raw_weight_g == 300


def test_rendimento_e_trava_valem_com_ml():
    assert rc.calculate_recipe([_ing(100), _ing(100, Unit.MILLILITER)], 100).yield_percent == pytest.approx(50)
    with pytest.raises(rc.RecipeError) as erro:
        rc.calculate_recipe([_ing(100), _ing(100, Unit.MILLILITER)], 10)
    assert erro.value.code == rc.ERR_YIELD_IMPLAUSIBLE


def test_ingrediente_sem_conversao_nao_vira_zero_silencioso():
    with pytest.raises(rc.RecipeError) as erro:
        rc.calculate_recipe([_ing(100), _ing(50, "caixa")], 100)
    assert erro.value.code == f"{rc.ERR_INVALID_INGREDIENT_AMOUNT}:1"


def test_sem_a_flag_peso_ausente_segue_invalido():
    with pytest.raises(rc.RecipeError) as erro:
        rc.calculate_recipe([_ing(100)], None)
    assert erro.value.code == rc.ERR_INVALID_FINAL_WEIGHT


def test_rotulo_do_codigo_legado_de_receita_gravada_antes_do_calculo_com_ml():
    texto = labels.limitation_label(rc.LIMIT_RAW_WEIGHT_EXCLUDES_ML)
    assert rc.LIMIT_RAW_WEIGHT_EXCLUDES_ML == "recipe_raw_weight_excludes_ml" and texto != rc.LIMIT_RAW_WEIGHT_EXCLUDES_ML
    assert texto == "Receita gravada antes do cálculo com líquidos: salve de novo para recalcular o peso cru e o rendimento."
