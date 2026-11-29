"""Helper único do carboidrato pelo restante (`carb_remainder_g`) e paridade dos dois consumidores: `macro_split`
(gordura por fração e em g/kg, com o excedente) e o dia do ciclo com gordura fixa (`_day_with_fat_share`). Os valores
esperados são calculados no teste pela conta de Atwater (4/4/9), sem chamar o helper."""

from __future__ import annotations

from dataclasses import replace

import pytest

from app.domain.nutrition import carb_cycling
from app.domain.nutrition.macros import (
    LIMIT_KCAL_BELOW_PROTEIN_AND_FAT,
    MacroTargets,
    carb_remainder_g,
    macro_split,
)
from app.domain.nutrition.strategy import ProteinBasis, Strategy, StrategyParams


@pytest.mark.parametrize(
    "kcal,proteina,gordura,esperado",
    [
        (2000.0, 150.0, 60.0, (2000 - 600 - 540) / 4),  # positivo: 215
        (1140.0, 150.0, 60.0, 0.0),  # zero exato
        (1000.0, 150.0, 60.0, (1000 - 600 - 540) / 4),  # negativo: -35 (bruto, sem corte)
    ],
)
def test_helper_devolve_o_restante_bruto(kcal, proteina, gordura, esperado):
    assert carb_remainder_g(kcal, proteina, gordura) == pytest.approx(esperado, abs=1e-12)


def _params(**kw) -> StrategyParams:
    return replace(StrategyParams.defaults_for(Strategy.CUTTING), protein_basis=ProteinBasis.BODY_WEIGHT, **kw)


def test_macro_split_com_fracao_de_gordura():
    alvo = macro_split(2200, _params(protein_g_per_kg=2.0, fat_kcal_share=0.25), weight_kg=80)
    gordura = 0.25 * 2200 / 9
    assert alvo.protein_g == pytest.approx(160.0)
    assert alvo.fat_g == pytest.approx(gordura)
    assert alvo.carb_g == pytest.approx((2200 - 160 * 4 - gordura * 9) / 4)
    assert alvo.protein_fat_excess_kcal is None and LIMIT_KCAL_BELOW_PROTEIN_AND_FAT not in alvo.limitations


def test_macro_split_em_g_por_kg_positivo_e_negativo():
    positivo = macro_split(2200, _params(protein_g_per_kg=2.0, fat_g_per_kg=0.8), weight_kg=80)
    assert positivo.carb_g == pytest.approx((2200 - 160 * 4 - 64 * 9) / 4)
    assert positivo.protein_fat_excess_kcal is None

    negativo = macro_split(1100, _params(protein_g_per_kg=2.0, fat_g_per_kg=0.8), weight_kg=80)
    assert negativo.carb_g == 0.0
    assert negativo.protein_fat_excess_kcal == pytest.approx(160 * 4 + 64 * 9 - 1100)  # 116 kcal
    assert LIMIT_KCAL_BELOW_PROTEIN_AND_FAT in negativo.limitations


def test_macro_split_com_fracao_e_falta_de_energia_corta_em_zero_sem_excedente():
    alvo = macro_split(500, _params(protein_g_per_kg=2.0, fat_kcal_share=0.25), weight_kg=80)
    assert alvo.carb_g == 0.0 and alvo.protein_fat_excess_kcal is None
    assert LIMIT_KCAL_BELOW_PROTEIN_AND_FAT in alvo.limitations


def _alvo(carbo: float) -> MacroTargets:
    return MacroTargets(
        kcal=150 * 4 + carbo * 4 + 60 * 9, protein_g=150.0, carb_g=carbo, fat_g=60.0, fiber_g=None,
        protein_basis=ProteinBasis.BODY_WEIGHT, protein_basis_kg=75.0, protein_g_per_kg=2.0,
    )


def test_dia_do_ciclo_com_gordura_fixa_positivo():
    kcal_antes = 150 * 4 + 200 * 4 + 60 * 9  # 1940
    kcal_dia = kcal_antes + 50 * 4
    gordura = (60 * 9 / kcal_antes) * kcal_dia / 9
    dia, cortado = carb_cycling._day_with_fat_share(_alvo(200.0), 50.0)
    assert cortado is False
    assert dia.fat_g == pytest.approx(gordura)
    assert dia.carb_g == pytest.approx((kcal_dia - 150 * 4 - gordura * 9) / 4)


def test_dia_do_ciclo_com_restante_negativo_corta_em_zero_e_avisa():
    kcal_antes = 150 * 4 + 20 * 4 + 60 * 9  # 1220
    kcal_dia = kcal_antes - 100 * 4
    gordura = (60 * 9 / kcal_antes) * kcal_dia / 9
    assert (kcal_dia - 150 * 4 - gordura * 9) / 4 < 0  # premissa: o bruto é negativo
    dia, cortado = carb_cycling._day_with_fat_share(_alvo(20.0), -100.0)
    assert cortado is True and dia.carb_g == 0.0
    assert dia.fat_g == pytest.approx(gordura)
