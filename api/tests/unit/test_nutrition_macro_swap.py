"""Dono da troca gordura × carboidratos do dia (#472): `domain/nutrition/macro_swap.py`."""

from __future__ import annotations

import pytest

from app.domain.nutrition.macro_swap import (
    CARB_EXCESS_FAT_REDUCTION_G,
    FAT_EXCESS_CARB_REDUCTION_G,
    adjust_day_targets,
    adjust_targets,
)
from app.domain.nutrition.macros import MacroTargets
from app.domain.nutrition.meal_math import CARB_FIELD, FAT_FIELD, NutritionTotals, Nutrients


def _meta(fat=60.0, carbs=200.0) -> MacroTargets:
    return MacroTargets(kcal=2000.0, protein_g=150.0, carb_g=carbs, fat_g=fat, fiber_g=30.0,
                        protein_basis=None, protein_basis_kg=None, protein_g_per_kg=None)


def _totais(fat=None, carbs=None, incompletos=()) -> NutritionTotals:
    return NutritionTotals(nutrients=Nutrients(**{FAT_FIELD: fat, CARB_FIELD: carbs, "protein_g": 300.0}),
                           incomplete_fields=tuple(incompletos), nature=None, item_count=1)


def test_constantes_da_issue():
    assert FAT_EXCESS_CARB_REDUCTION_G == 2.25 and CARB_EXCESS_FAT_REDUCTION_G == 0.44


def test_excesso_de_gordura_reduz_carboidratos():
    troca = adjust_targets(60, 200, 70, 150)
    assert troca.carbs_g.adjusted == pytest.approx(177.5) and troca.carbs_g.is_adjusted
    assert troca.fat_g.adjusted == 60 and not troca.fat_g.is_adjusted


def test_excesso_de_carboidratos_reduz_gordura_sem_arredondar():
    troca = adjust_targets(60, 200, 50, 210)
    assert troca.fat_g.adjusted == pytest.approx(55.6, abs=1e-9) and troca.fat_g.is_adjusted
    assert troca.carbs_g.adjusted == 200 and not troca.carbs_g.is_adjusted


def test_sem_cascata_mede_contra_a_base():
    # 190 g de carboidrato está acima da meta AJUSTADA (177,5), mas não da base (200): gordura não cai.
    troca = adjust_targets(60, 200, 70, 190)
    assert troca.carbs_g.adjusted == pytest.approx(177.5)
    assert troca.fat_g.adjusted == 60 and not troca.fat_g.is_adjusted


def test_excesso_simultaneo_independente():
    troca = adjust_targets(60, 200, 70, 210)
    assert troca.carbs_g.adjusted == pytest.approx(177.5)
    assert troca.fat_g.adjusted == pytest.approx(55.6)


def test_piso_zero():
    troca = adjust_targets(60, 200, 200, 400)
    assert troca.carbs_g.adjusted == 0.0 and troca.carbs_g.is_adjusted
    assert troca.fat_g.adjusted == 0.0 and troca.fat_g.is_adjusted


def test_ingestao_ausente_nao_ajusta():
    troca = adjust_targets(60, 200, None, None)
    assert (troca.fat_g.adjusted, troca.carbs_g.adjusted) == (60, 200)
    assert not troca.fat_g.is_adjusted and not troca.carbs_g.is_adjusted


def test_sem_meta_base_nao_ajusta():
    troca = adjust_targets(None, None, 90, 300)
    assert troca.fat_g.to_dict() == {"base": None, "adjusted": None, "is_adjusted": False}
    assert troca.carbs_g.to_dict() == {"base": None, "adjusted": None, "is_adjusted": False}
    # Sem a base de gordura não há excesso de gordura: carboidratos ficam na base.
    assert adjust_targets(None, 200, 90, 100).carbs_g.adjusted == 200


def test_dia_sem_meta_devolve_nada():
    assert adjust_day_targets(None, _totais(70, 100)) == (None, None)


def test_dia_ajusta_so_gordura_e_carboidratos_da_meta():
    meta, troca = adjust_day_targets(_meta(), _totais(70, 150))
    assert meta.carb_g == pytest.approx(177.5) and meta.fat_g == 60
    assert (meta.kcal, meta.protein_g, meta.fiber_g) == (2000.0, 150.0, 30.0)
    assert troca.carbs_g.base == 200 and troca.carbs_g.is_adjusted


def test_dia_com_ingestao_incompleta_nao_ajusta():
    meta, troca = adjust_day_targets(_meta(), _totais(70, 150, incompletos=(FAT_FIELD,)))
    assert meta.carb_g == 200 and not troca.carbs_g.is_adjusted


def test_dia_sem_refeicao_nao_ajusta():
    meta, troca = adjust_day_targets(_meta(), None)
    assert (meta.fat_g, meta.carb_g) == (60, 200) and not troca.fat_g.is_adjusted
