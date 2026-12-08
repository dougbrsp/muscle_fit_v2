"""Dono do transbordo entre macros do dia (#472): `domain/nutrition/macro_swap.py`."""

from __future__ import annotations

from datetime import date

import pytest

from app.domain.nutrition.macro_swap import (
    CARB_EXCESS_FAT_REDUCTION_G,
    CARB_EXCESS_PROTEIN_REDUCTION_G,
    FAT_EXCESS_CARB_REDUCTION_G,
    FAT_EXCESS_PROTEIN_REDUCTION_G,
    PROTEIN_EXCESS_CARB_REDUCTION_G,
    PROTEIN_EXCESS_FAT_REDUCTION_G,
    EXCESS_PROCESSING_ORDER,
    MACRO_SWAP_EFFECTIVE_FROM,
    OVERFLOW_ORDER,
    adjust_day_targets,
    adjust_targets,
    transfers,
)
from app.domain.nutrition.macros import MacroTargets
from app.domain.nutrition.meal_math import CARB_FIELD, FAT_FIELD, PROTEIN_FIELD, NutritionTotals, Nutrients

BASES = {"fat_g": 60.0, "carbs_g": 200.0, "protein_g": 150.0}
VIGENTE = date(2026, 12, 8)


def _ajuste(fat, carbs, protein, bases=BASES):
    return adjust_targets(bases, {"fat_g": fat, "carbs_g": carbs, "protein_g": protein})


def _ajustadas(troca):
    return troca.fat_g.adjusted, troca.carbs_g.adjusted, troca.protein_g.adjusted


def _meta(fat=60.0, carbs=200.0, protein=150.0) -> MacroTargets:
    return MacroTargets(kcal=2000.0, protein_g=protein, carb_g=carbs, fat_g=fat, fiber_g=30.0,
                        protein_basis=None, protein_basis_kg=None, protein_g_per_kg=None)


def _totais(fat=None, carbs=None, protein=100.0, incompletos=()) -> NutritionTotals:
    return NutritionTotals(nutrients=Nutrients(**{FAT_FIELD: fat, CARB_FIELD: carbs, PROTEIN_FIELD: protein}),
                           incomplete_fields=tuple(incompletos), nature=None, item_count=1)


def test_equivalencias_da_issue():
    assert FAT_EXCESS_CARB_REDUCTION_G == FAT_EXCESS_PROTEIN_REDUCTION_G == 2.25
    assert CARB_EXCESS_FAT_REDUCTION_G == PROTEIN_EXCESS_FAT_REDUCTION_G == 0.44
    assert CARB_EXCESS_PROTEIN_REDUCTION_G == PROTEIN_EXCESS_CARB_REDUCTION_G == 1.0


def test_ordens_e_vigencia_do_dono():
    assert EXCESS_PROCESSING_ORDER == ("fat_g", "carbs_g", "protein_g")
    assert {origem: tuple(d for d, _ in destinos) for origem, destinos in OVERFLOW_ORDER.items()} == {
        "fat_g": ("carbs_g", "protein_g"), "carbs_g": ("fat_g", "protein_g"), "protein_g": ("carbs_g", "fat_g")}
    assert MACRO_SWAP_EFFECTIVE_FROM == date(2026, 12, 8)


# --- exemplo do usuário (08/12): carbo 200 com consumo 190 (espaço 10), gordura 10 g acima ---

def test_exemplo_do_usuario_divide_o_excesso_de_gordura():
    troca = _ajuste(70, 190, 100)
    # 22,5 g pedidos ao carbo; ele leva só 10. Sobra 12,5 g de carbo = 12,5/2,25 g de gordura = 12,5 g de proteína.
    assert _ajustadas(troca) == pytest.approx((60, 190, 137.5))
    assert transfers(BASES, {"fat_g": 70, "carbs_g": 190, "protein_g": 100}) == [
        ("fat_g", "carbs_g", pytest.approx(10)), ("fat_g", "protein_g", pytest.approx(12.5))]


# --- os 9 ramos (base: gordura 60, carbo 200, proteína 150) ---

def test_gordura_acima_carbo_com_espaco_absorve_tudo():
    troca = _ajuste(70, 150, 100)
    assert _ajustadas(troca) == pytest.approx((60, 177.5, 150))
    assert troca.carbs_g.is_adjusted and not troca.fat_g.is_adjusted and not troca.protein_g.is_adjusted


def test_gordura_acima_divide_entre_carbo_e_proteina():
    # espaço do carbo 5 (de 22,5 pedidos); sobra 10 − 5/2,25 g de gordura × 2,25 = 17,5 g da proteína.
    assert _ajustadas(_ajuste(70, 195, 100)) == pytest.approx((60, 195, 132.5))


def test_gordura_acima_carbo_na_meta_proteina_abaixo_reduz_proteina():
    troca = _ajuste(70, 200, 100)
    assert _ajustadas(troca) == pytest.approx((60, 200, 127.5))
    assert troca.protein_g.is_adjusted and not troca.carbs_g.is_adjusted


def test_gordura_acima_sem_destino_abaixo_nada_muda():
    troca = _ajuste(70, 200, 150)
    assert _ajustadas(troca) == (60, 200, 150)
    assert not any(t.is_adjusted for t in (troca.fat_g, troca.carbs_g, troca.protein_g))


def test_carbo_acima_gordura_com_espaco_absorve_tudo_sem_arredondar():
    troca = _ajuste(50, 210, 100)
    assert troca.fat_g.adjusted == pytest.approx(55.6, abs=1e-9) and troca.fat_g.is_adjusted
    assert (troca.carbs_g.adjusted, troca.protein_g.adjusted) == (200, 150)


def test_carbo_acima_divide_entre_gordura_e_proteina():
    # espaço da gordura 2 (de 4,4 pedidos); sobra 10 − 2/0,44 g de carbo × 1 sai da proteína.
    assert _ajustadas(_ajuste(58, 210, 100)) == pytest.approx((58, 200, 150 - (10 - 2 / 0.44)))


def test_carbo_acima_gordura_na_meta_proteina_abaixo_reduz_proteina():
    assert _ajustadas(_ajuste(60, 210, 100)) == pytest.approx((60, 200, 140))


def test_carbo_acima_sem_destino_abaixo_nada_muda():
    assert _ajustadas(_ajuste(60, 210, 150)) == (60, 200, 150)


def test_proteina_acima_carbo_com_espaco_absorve_tudo():
    assert _ajustadas(_ajuste(50, 150, 170)) == pytest.approx((60, 180, 150))


def test_proteina_acima_divide_entre_carbo_e_gordura():
    # espaço do carbo 10 (de 20 pedidos); sobra 10 g de proteína × 0,44 = 4,4 g da gordura.
    assert _ajustadas(_ajuste(50, 190, 170)) == pytest.approx((55.6, 190, 150))


def test_proteina_acima_carbo_na_meta_gordura_abaixo_reduz_gordura():
    assert _ajustadas(_ajuste(50, 200, 170)) == pytest.approx((51.2, 200, 150))


def test_proteina_acima_sem_destino_abaixo_nada_muda():
    assert _ajustadas(_ajuste(60, 200, 170)) == (60, 200, 150)


# --- combinações e bordas ---

def test_sobra_assumida_quando_nenhum_destino_comporta():
    # gordura +10: carbo leva 5, proteína leva 2; o resto fica assumido e as metas param no consumo.
    troca = _ajuste(70, 195, 148)
    assert _ajustadas(troca) == pytest.approx((60, 195, 148))
    assert sum(g for _, _, g in transfers(BASES, {"fat_g": 70, "carbs_g": 195, "protein_g": 148})) == pytest.approx(7)


def test_excessos_simultaneos_somam_na_mesma_meta():
    # gordura +10 e carbo +10, proteína com espaço 50: perde 2,25×10 + 1×10.
    assert _ajustadas(_ajuste(70, 210, 100)) == pytest.approx((60, 200, 150 - 22.5 - 10))


def test_gordura_processada_antes_da_proteina_no_espaco_do_carbo():
    # espaço do carbo 30: a gordura (+10) leva 22,5 primeiro; a proteína (+10) só acha 7,5 e o resto fica assumido.
    intakes = {"fat_g": 70, "carbs_g": 170, "protein_g": 160}
    assert transfers(BASES, intakes) == [
        ("fat_g", "carbs_g", pytest.approx(22.5)), ("protein_g", "carbs_g", pytest.approx(7.5))]
    assert _ajustadas(adjust_targets(BASES, intakes)) == pytest.approx((60, 170, 150))


def test_espaco_e_medido_contra_a_base():
    # Carboidrato 190: espaço 10 contra a base (200); absorve 10 dos 22,5 pedidos e o resto (5,56 g de gordura)
    # vai à proteína abaixo da meta (100): 12,5. Contra a meta ajustada (190) o espaço seria 0 e a proteína levaria 22,5.
    assert _ajustadas(_ajuste(70, 190, 100)) == pytest.approx((60, 190, 137.5))


def test_tolerancia_de_ponto_flutuante_sem_sobra_residual():
    # 10,1 * 2,25 contra espaço 22,725: sobra de ~1e-15 não reduz a proteína nem acende is_adjusted.
    troca = _ajuste(70.1, 200 - 22.725, 100)
    assert troca.protein_g.adjusted == 150 and not troca.protein_g.is_adjusted
    assert troca.carbs_g.is_adjusted
    # Gordura gera 0,03 * 2,25 de espaço no carbo; sem o EPS do dono, a sobra de ~1e-15
    # viraria uma transferência fat_g -> protein_g e acenderia is_adjusted na proteína.
    consumo = {"fat_g": 60 + (200 - 199.97) / 2.25, "carbs_g": 199.97, "protein_g": 100}
    assert [d for _, d, _ in transfers(BASES, consumo)] == ["carbs_g"]
    assert not adjust_targets(BASES, consumo).protein_g.is_adjusted


def test_consumo_infimamente_abaixo_da_base_nao_cria_espaco():
    troca = _ajuste(70, 200 - 1e-12, 100)
    assert not troca.carbs_g.is_adjusted
    assert troca.protein_g.adjusted == pytest.approx(127.5)


def test_piso_zero():
    # carbo zerado: espaço 200 de 315 pedidos; a meta para em 0 e a sobra fica assumida (proteína na meta).
    troca = _ajuste(200, 0, 150)
    assert troca.carbs_g.adjusted == 0.0 and troca.carbs_g.is_adjusted
    assert troca.protein_g.adjusted == 150 and not troca.protein_g.is_adjusted


def test_ingestao_incompleta_nao_gera_excesso_nem_recebe_reducao():
    # gordura acima, carbo sem ingestão completa: não recebe; vai para a proteína (abaixo).
    assert _ajustadas(_ajuste(70, None, 100)) == pytest.approx((60, 200, 127.5))
    # gordura sem ingestão completa: não gera excesso.
    assert _ajustadas(_ajuste(None, 150, 100)) == (60, 200, 150)


def test_sem_meta_base_nao_participa():
    troca = adjust_targets({"fat_g": None, "carbs_g": None, "protein_g": None},
                           {"fat_g": 90, "carbs_g": 300, "protein_g": 200})
    assert troca.to_dict() == {campo: {"base": None, "adjusted": None, "is_adjusted": False}
                               for campo in ("fat_g", "carbs_g", "protein_g")}
    # Sem a base de carboidrato, o excesso de gordura pula para a proteína.
    sem_carbo = {**BASES, "carbs_g": None}
    assert _ajustadas(_ajuste(70, 10, 100, bases=sem_carbo)) == pytest.approx((60, None, 127.5))


def test_dia_sem_meta_devolve_nada():
    assert adjust_day_targets(None, _totais(70, 100), VIGENTE) == (None, None)


def test_dia_ajusta_a_meta_usada_no_saldo():
    meta, troca = adjust_day_targets(_meta(), _totais(70, 200, 100), VIGENTE)
    assert (meta.fat_g, meta.carb_g) == (60, 200) and meta.protein_g == pytest.approx(127.5)
    assert (meta.kcal, meta.fiber_g) == (2000.0, 30.0)
    assert troca.protein_g.base == 150 and troca.protein_g.is_adjusted


def test_vigencia_dia_anterior_sem_ajuste_e_dia_da_vigencia_com_ajuste():
    meta, troca = adjust_day_targets(_meta(), _totais(70, 150, 100), date(2026, 12, 7))
    assert (meta.fat_g, meta.carb_g, meta.protein_g) == (60, 200, 150)
    assert all(not t.is_adjusted and t.adjusted == t.base for t in (troca.fat_g, troca.carbs_g, troca.protein_g))
    meta, troca = adjust_day_targets(_meta(), _totais(70, 150, 100), date(2026, 12, 8))
    assert meta.carb_g == pytest.approx(177.5) and troca.carbs_g.is_adjusted


def test_dia_com_ingestao_incompleta_nao_ajusta():
    meta, troca = adjust_day_targets(_meta(), _totais(70, 150, incompletos=(FAT_FIELD,)), VIGENTE)
    assert meta.carb_g == 200 and not troca.carbs_g.is_adjusted


def test_dia_sem_refeicao_nao_ajusta():
    meta, troca = adjust_day_targets(_meta(), None, VIGENTE)
    assert (meta.fat_g, meta.carb_g, meta.protein_g) == (60, 200, 150) and not troca.protein_g.is_adjusted
