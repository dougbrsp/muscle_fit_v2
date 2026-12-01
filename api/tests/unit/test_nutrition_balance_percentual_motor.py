"""Modo percentual (#372) no motor: kcal = gasto do dia × (1 ∓ fração), proteína e gordura em g/kg, carboidrato com o resto.

Donos: `strategy.kcal_target`/`weekly_rate_share_for` (meta e ritmo), `macros.macro_split` (gramas) e
`daily_target.compute_daily_target` (a mesma função da prévia e do diário). Mapa `docs/motores/FONTES_DA_VERDADE.md` §3.7."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from app.domain.nutrition import DayContext, PlanParams, compute_daily_target
from app.domain.nutrition import carb_cycling as cc
from app.domain.nutrition import daily_target as dt
from app.domain.nutrition import macros as mc
from app.domain.nutrition import strategy as st
from app.domain.nutrition.anthropometrics import ActivityLevel, Sex, Subject
from app.domain.nutrition.energy_density import weekly_kg_for_daily_kcal
from app.domain.nutrition.manual_targets import KCAL_BLOCK_MIN
from app.domain.nutrition.phases import PhaseKind

S = st.Strategy
SEGUNDA = date(2026, 10, 12)
# Homem 80 kg, 180 cm, 30 anos, moderado -> Mifflin 1.780; gasto de descanso 1.780 × 1,4.
SUJEITO = Subject(sex=Sex.MALE, age_years=30, height_cm=180, weight_kg=80, activity_level=ActivityLevel.MODERATE)
TDEE_DESCANSO = 1780.0 * 1.4


def _params(estrategia: S = S.CUTTING, balance: float | None = 0.10, proteina: float = 2.0, gordura: float | None = 0.8):
    return replace(
        st.StrategyParams.defaults_for(estrategia), balance_share=balance, protein_g_per_kg=proteina, fat_g_per_kg=gordura
    )


def _carbo(kcal: float, proteina_g: float, gordura_g: float) -> float:
    return (kcal - mc.KCAL_PER_G_PROTEIN * proteina_g - mc.KCAL_PER_G_FAT * gordura_g) / mc.KCAL_PER_G_CARB


def test_exemplo_de_aceite_da_issue():
    params = _params()
    alvo = st.kcal_target(params, 2600, bmr_kcal=1800, weight_kg=90)
    assert alvo.kcal == pytest.approx(2340.0, rel=1e-12)
    assert alvo.delta_kcal == pytest.approx(-260.0, rel=1e-12)
    assert alvo.clamped_by == () and alvo.limitations == ()
    # Prioridade não participa no modo g/kg.
    metas = mc.macro_split_for_priority(alvo.kcal, params, st.MacroPriority.HIGH_FAT, 90)
    assert (metas.protein_g, metas.fat_g) == (pytest.approx(180.0), pytest.approx(72.0))
    assert metas.carb_g == pytest.approx(243.0)
    assert metas.limitations == () and metas.protein_fat_excess_kcal is None
    assert [round(v) for v in (metas.kcal, metas.protein_g, metas.fat_g, metas.carb_g)] == [2340, 180, 72, 243]


def test_superavit_no_bulking():
    params = _params(S.BULKING, balance=0.15, gordura=1.0)
    alvo = st.kcal_target(params, 3000, bmr_kcal=1800, weight_kg=80)
    assert alvo.kcal == pytest.approx(3000 * 1.15) and alvo.delta_kcal == pytest.approx(450.0)
    assert alvo.clamped_by == () and alvo.rate_applied is None
    metas = mc.macro_split(alvo.kcal, params, 80)
    assert metas.carb_g == pytest.approx(_carbo(3450, 160, 80))
    # Carbo mínimo do bulking não participa: nem aviso de carbo abaixo do piso.
    baixo = mc.macro_split(1500, replace(params, carb_min_g_per_kg=5.0), 80)
    assert mc.LIMIT_CARB_BELOW_MIN not in baixo.limitations


@pytest.mark.parametrize(("proteina", "gordura"), [(2.0, 0.8), (1.75, 1.75), (2.25, 2.25)])
def test_g_por_kg_decimais(proteina, gordura):
    params = _params(proteina=proteina, gordura=gordura)
    metas = mc.macro_split(2600, params, 72.5)
    assert metas.protein_g == pytest.approx(72.5 * proteina)
    assert metas.fat_g == pytest.approx(72.5 * gordura)
    assert metas.carb_g == pytest.approx(_carbo(2600, 72.5 * proteina, 72.5 * gordura))
    assert mc.kcal_from_macros(metas.protein_g, metas.carb_g, metas.fat_g) == pytest.approx(2600)


def test_proteina_e_gordura_acima_da_meta():
    # L94: antes balance 0.25 sobre gasto 2000; o teto único é 0,20, então o gasto sobe para 1875 e a meta segue 1500.
    params = _params(balance=st.CUT_MAX_DEFICIT_SHARE, proteina=2.7, gordura=1.0)
    alvo = st.kcal_target(params, 1875, bmr_kcal=1400, weight_kg=100)
    assert alvo.kcal == pytest.approx(1500.0)
    metas = mc.macro_split(alvo.kcal, params, 100)
    assert metas.carb_g == 0.0
    assert mc.LIMIT_KCAL_BELOW_PROTEIN_AND_FAT in metas.limitations
    assert metas.protein_fat_excess_kcal == pytest.approx(270 * 4 + 100 * 9 - 1500)
    assert metas.to_dict()["protein_fat_excess_kcal"] == pytest.approx(480.0)
    assert mc.PROTEIN_FAT_EXCESS_FIELDS == ("protein_g_per_kg", "fat_g_per_kg")
    # Modo antigo com a mesma falta: sem o campo novo no dicionário.
    antigo = mc.macro_split(300, st.StrategyParams.defaults_for(S.CUTTING), 100)
    assert antigo.protein_fat_excess_kcal is None and "protein_fat_excess_kcal" not in antigo.to_dict()


def test_piso_de_tmb_vence():
    alvo = st.kcal_target(_params(balance=st.CUT_MAX_DEFICIT_SHARE), 2000, bmr_kcal=1700, weight_kg=80)
    assert alvo.kcal == pytest.approx(1700 * st.CUT_MIN_INTAKE_BMR_MULTIPLE)
    assert alvo.clamped_by == (st.CLAMP_MIN_INTAKE_BMR_MULTIPLE,)


def test_piso_de_kcal_minima_vence():
    # L94: gasto 1000 -> 900 (0,80 x 1000 = 800 já não fica abaixo do piso de 800).
    alvo = st.kcal_target(_params(balance=st.CUT_MAX_DEFICIT_SHARE), 900, bmr_kcal=None, weight_kg=80)
    assert alvo.kcal == pytest.approx(min(KCAL_BLOCK_MIN, 900))
    assert alvo.clamped_by == (st.CLAMP_MIN_KCAL_BLOCK,)
    assert st.LIMIT_MISSING_BMR_FOR_FLOOR in alvo.limitations


def test_percentual_no_teto():
    no_teto = st.kcal_target(_params(balance=st.CUT_MAX_DEFICIT_SHARE), 2600, bmr_kcal=1500)
    assert no_teto.kcal == pytest.approx(2600 * (1 - st.CUT_MAX_DEFICIT_SHARE)) and no_teto.clamped_by == ()
    acima = st.kcal_target(_params(balance=0.30), 2600, bmr_kcal=1500)
    assert acima.kcal == pytest.approx(2600 * (1 - st.CUT_MAX_DEFICIT_SHARE))
    assert acima.clamped_by == (st.CLAMP_MAX_DEFICIT_SHARE,)
    assert f"{st.LIMIT_PARAM_OUT_OF_RANGE}:balance_share" in _params(balance=0.30).out_of_range()
    # L94: antes 0.25 era aceito; o teto único do déficit é 0,20 (edição nova recusa acima dele).
    assert _params(balance=st.CUT_MAX_DEFICIT_SHARE).out_of_range() == ()
    assert f"{st.LIMIT_PARAM_OUT_OF_RANGE}:balance_share" in _params(balance=0.25).out_of_range()
    bulk = st.kcal_target(_params(S.BULKING, balance=0.30, gordura=1.0), 2600, bmr_kcal=1500)
    assert bulk.kcal == pytest.approx(2600 * (1 + st.BALANCE_SURPLUS_MAX_SHARE))
    assert bulk.clamped_by == (st.CLAMP_MAX_SURPLUS_SHARE,)
    assert st.BALANCE_SURPLUS_MAX_SHARE == st.BULK_SURPLUS_SHARE_RANGE[1]


def test_estrategia_de_manutencao_trata_percentual_como_zero():
    params = _params(S.MAINTENANCE)
    alvo = st.kcal_target(params, 2600, bmr_kcal=1500)
    assert alvo.kcal == pytest.approx(2600.0)
    assert st.LIMIT_BALANCE_SHARE_IGNORED_MAINTENANCE in alvo.limitations
    assert st.weekly_rate_share_for(params, 2600, 80, 16) is None


@pytest.mark.parametrize("fase", [PhaseKind.DIET_BREAK, PhaseKind.REFEED])
def test_fase_de_manutencao_percentual_zero_e_g_por_kg_mantidos(fase):
    meta = compute_daily_target(SUJEITO, PlanParams(strategy_params=_params()), DayContext(day=SEGUNDA, phase_kind=fase))
    assert meta.kcal_target.kcal == pytest.approx(TDEE_DESCANSO)
    assert meta.macros.protein_g == pytest.approx(160.0) and meta.macros.fat_g == pytest.approx(64.0)
    assert st.LIMIT_BALANCE_SHARE_IGNORED_MAINTENANCE not in meta.limitations
    assert dt.LIMIT_BALANCE_SHARE_IGNORED_PHASE in meta.limitations


def test_limitacao_de_fase_so_com_modo_ligado_e_dia_de_fase():
    ligado = PlanParams(strategy_params=_params())
    desligado = PlanParams(strategy_params=_params(balance=None))
    normal = compute_daily_target(SUJEITO, ligado, DayContext(day=SEGUNDA))
    sem_modo = compute_daily_target(SUJEITO, desligado, DayContext(day=SEGUNDA, phase_kind=PhaseKind.DIET_BREAK))
    assert dt.LIMIT_BALANCE_SHARE_IGNORED_PHASE not in normal.limitations
    assert dt.LIMIT_BALANCE_SHARE_IGNORED_PHASE not in sem_modo.limitations


@pytest.mark.parametrize("politica", [cc.CarbCyclePolicy.VARY_KCAL, cc.CarbCyclePolicy.FAT_COMPENSATION])
def test_ciclo_com_modo_ligado_mantem_p_e_g(politica):
    tipos = (cc.DayKind.HIGH, cc.DayKind.LOW, cc.DayKind.HIGH, cc.DayKind.LOW, cc.DayKind.NORMAL, cc.DayKind.LOW, cc.DayKind.LOW)
    plano = PlanParams(strategy_params=_params(), cycle_kinds=tipos, carb_cycle_policy=politica)
    sem_ciclo = compute_daily_target(SUJEITO, PlanParams(strategy_params=_params()), DayContext(day=SEGUNDA))
    meta = compute_daily_target(SUJEITO, plano, DayContext(day=SEGUNDA))  # segunda = dia alto
    assert meta.macros.protein_g == pytest.approx(160.0) and meta.macros.fat_g == pytest.approx(64.0)
    assert meta.macros.carb_g > sem_ciclo.macros.carb_g
    assert meta.carb_cycle_policy == cc.CarbCyclePolicy.VARY_KCAL
    ignorada = dt.LIMIT_FAT_COMPENSATION_IGNORED_FAT_G_PER_KG in meta.limitations
    assert ignorada == (politica == cc.CarbCyclePolicy.FAT_COMPENSATION)
    assert cc.LIMIT_FAT_COMPENSATION_IGNORED_MANUAL not in meta.limitations


def test_ritmo_semanal_derivado_do_percentual():
    corte = _params()
    assert st.weekly_rate_share_for(corte, 2600, 90, 18) == pytest.approx(weekly_kg_for_daily_kcal(260.0, 18) / 90)
    assert st.weekly_rate_share_for(corte, 2600, 90, 18) != st.CUT_WEEKLY_RATE_SHARE_DEFAULT
    ganho = _params(S.BULKING, balance=0.10, gordura=1.0)
    assert st.weekly_rate_share_for(ganho, 3000, 80, 12) == pytest.approx(weekly_kg_for_daily_kcal(300.0, 12) / 80)
    assert st.weekly_rate_share_for(corte, 2600, 90, None) is None  # sem massa gorda: não estima
    alvo = st.kcal_target(corte, 2600, bmr_kcal=1500, weight_kg=90, fat_mass_kg=18)
    assert alvo.rate_applied == pytest.approx(weekly_kg_for_daily_kcal(260.0, 18) / 90)


@pytest.mark.parametrize("estrategia", list(S))
def test_modo_desligado_identico(estrategia):
    padrao = st.StrategyParams.defaults_for(estrategia)
    desligado = replace(padrao, balance_share=None, fat_g_per_kg=None)
    assert "balance_share" not in padrao.to_dict() and "fat_g_per_kg" not in padrao.to_dict()
    assert st.kcal_target(desligado, 2600, 1700, 80, 16) == st.kcal_target(padrao, 2600, 1700, 80, 16)
    assert mc.macro_split(2400, desligado, 80) == mc.macro_split(2400, padrao, 80)
    a = compute_daily_target(SUJEITO, PlanParams(strategy_params=padrao), DayContext(day=SEGUNDA))
    b = compute_daily_target(SUJEITO, PlanParams(strategy_params=desligado), DayContext(day=SEGUNDA))
    assert a.to_dict() == b.to_dict() and PlanParams(strategy_params=padrao).to_dict() == PlanParams(strategy_params=desligado).to_dict()


def test_modo_ligado_entra_no_dicionario_do_plano():
    dados = PlanParams(strategy_params=_params()).to_dict()["strategy_params"]
    assert dados["balance_share"] == 0.10 and dados["fat_g_per_kg"] == 0.8


def test_mesma_entrada_mesmo_resultado():
    plano = PlanParams(strategy_params=_params())
    primeira = compute_daily_target(SUJEITO, plano, DayContext(day=SEGUNDA))
    segunda = compute_daily_target(SUJEITO, plano, DayContext(day=SEGUNDA))
    assert primeira.to_dict() == segunda.to_dict()
    assert primeira.kcal_target.kcal == pytest.approx(TDEE_DESCANSO * 0.9)
    assert primeira.macros.carb_g == pytest.approx(_carbo(TDEE_DESCANSO * 0.9, 160.0, 64.0))
