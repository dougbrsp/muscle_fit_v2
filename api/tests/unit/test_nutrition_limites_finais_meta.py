"""L94 (#385 §8): teto único de déficit e teto de superávit do bulking na meta FINAL do dia, pelo motor puro.
Dono do limite diário: `strategy.daily_kcal_limits`; correção final só no carbo: `macros.apply_daily_kcal_limits`."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta

import pytest

from app.domain.nutrition import DayContext, PlanParams, compute_daily_target
from app.domain.nutrition import carb_cycling as cc
from app.domain.nutrition import macros as mc
from app.domain.nutrition import strategy as st
from app.domain.nutrition.anthropometrics import ActivityLevel, Sex, Subject

SEGUNDA = date(2026, 10, 12)
S = st.Strategy
SUJEITO = Subject(sex=Sex.MALE, age_years=30, height_cm=180, weight_kg=80, body_fat_percent=20.0, activity_level=ActivityLevel.MODERATE)
SEMANA = (True, False, True, False, True, False, False)
EPS = 1e-6


def _plano(estrategia: S, ciclo: bool = False, **params) -> PlanParams:
    return PlanParams(strategy_params=replace(st.StrategyParams.defaults_for(estrategia), **params), carb_cycling_enabled=ciclo)


def _dia(i: int = 0, treino_kcal: float = 0.0) -> DayContext:
    return DayContext(day=SEGUNDA + timedelta(days=i), week_training_days=SEMANA, is_training_day=SEMANA[i],
                      training_kcal_reported=treino_kcal if SEMANA[i] else None)


def _semana(plano: PlanParams, treino_kcal: float = 0.0):
    return [compute_daily_target(SUJEITO, plano, _dia(i, treino_kcal)) for i in range(7)]


def test_cutting_que_pede_mais_que_o_teto_fica_no_teto_com_clamp():
    # ritmo padrão 0,007 pede ~20,9% do gasto deste sujeito
    meta = compute_daily_target(SUJEITO, _plano(S.CUTTING), _dia(1))
    assert meta.kcal_target.kcal == pytest.approx(meta.tdee.kcal * (1 - st.CUT_MAX_DEFICIT_SHARE))
    assert st.CLAMP_MAX_DEFICIT_SHARE in meta.kcal_target.clamped_by


def test_ciclo_cutting_reduz_a_amplitude_e_preserva_a_soma_da_semana():
    plano = _plano(S.CUTTING, ciclo=True, balance_share=0.15, weekly_rate_share=None)
    sem_ciclo = compute_daily_target(SUJEITO, _plano(S.CUTTING, balance_share=0.15, weekly_rate_share=None), _dia(1))
    metas = _semana(plano)
    assert cc.LIMIT_CYCLE_AMPLITUDE_REDUCED in {x for m in metas for x in m.limitations}
    assert all(m.macros.kcal >= m.tdee.kcal * (1 - st.CUT_MAX_DEFICIT_SHARE) - EPS for m in metas)
    assert sum(m.macros.kcal for m in metas) == pytest.approx(7 * sem_ciclo.macros.kcal)
    assert len({round(m.macros.kcal) for m in metas}) > 1  # ainda há ciclo (amplitude reduzida, não zerada)


def test_base_no_teto_e_ciclo_achata_a_semana_sem_estourar():
    metas = _semana(_plano(S.CUTTING, ciclo=True, balance_share=st.CUT_MAX_DEFICIT_SHARE, weekly_rate_share=None))
    assert all(m.macros.kcal == pytest.approx(m.tdee.kcal * (1 - st.CUT_MAX_DEFICIT_SHARE)) for m in metas)


def test_base_variavel_pelo_treino_avisa_orcamento_semanal_ajustado():
    # o gasto muda por dia (treino), então a base e o teto do dia não preservam a média: `weekly_budget_adjusted`
    metas = _semana(_plano(S.CUTTING, ciclo=True, balance_share=st.CUT_MAX_DEFICIT_SHARE, weekly_rate_share=None), treino_kcal=500.0)
    assert mc.LIMIT_WEEKLY_BUDGET_ADJUSTED in {x for m in metas for x in m.limitations}
    assert all(m.macros.kcal >= m.tdee.kcal * (1 - st.CUT_MAX_DEFICIT_SHARE) - EPS for m in metas)


def test_gramas_manuais_com_deficit_acima_do_teto_viram_conflito_e_nao_mudam():
    plano = replace(_plano(S.CUTTING), manual_macros=(160.0, 100.0, 50.0))
    meta = compute_daily_target(SUJEITO, plano, _dia(1))
    assert cc.LIMIT_DAILY_LIMIT_CONFLICT in meta.limitations
    assert (meta.macros.protein_g, meta.macros.carb_g, meta.macros.fat_g) == (160.0, 100.0, 50.0)


def test_bulking_dia_alto_acima_do_teto_e_reduzido():
    metas = _semana(_plano(S.BULKING, ciclo=True))
    assert all(m.macros.kcal <= st.daily_kcal_limits(S.BULKING, m.tdee.kcal)[1] + EPS for m in metas)


def _alvo(proteina: float, carbo: float, gordura: float) -> mc.MacroTargets:
    return mc.MacroTargets(kcal=mc.kcal_from_macros(proteina, carbo, gordura), protein_g=proteina, carb_g=carbo, fat_g=gordura,
                           fiber_g=None, protein_basis=None, protein_basis_kg=None, protein_g_per_kg=None)


def test_apply_daily_kcal_limits_acima_do_maximo_reduz_so_o_carbo():
    alvo = _alvo(150.0, 300.0, 70.0)  # 2430 kcal
    out, lim = mc.apply_daily_kcal_limits(alvo, 1800.0, 2000.0)
    assert lim == (mc.LIMIT_DAILY_SURPLUS_CAPPED, mc.LIMIT_WEEKLY_BUDGET_ADJUSTED)
    assert out.carb_g == pytest.approx(300.0 + (2000.0 - 2430.0) / mc.KCAL_PER_G_CARB)
    assert out.kcal == pytest.approx(2000.0) and (out.protein_g, out.fat_g) == (150.0, 70.0)


def test_apply_daily_kcal_limits_abaixo_do_minimo_sobe_so_o_carbo():
    alvo = _alvo(150.0, 300.0, 70.0)
    out, lim = mc.apply_daily_kcal_limits(alvo, 2800.0, 3200.0)
    assert lim == (st.LIMIT_DAILY_DEFICIT_CAPPED, mc.LIMIT_WEEKLY_BUDGET_ADJUSTED)
    assert out.carb_g == pytest.approx(300.0 + (2800.0 - 2430.0) / mc.KCAL_PER_G_CARB)
    assert out.kcal == pytest.approx(2800.0) and (out.protein_g, out.fat_g) == (150.0, 70.0)


def test_apply_daily_kcal_limits_carbo_bruto_negativo_zera_e_avisa_conflito():
    out, lim = mc.apply_daily_kcal_limits(_alvo(300.0, 10.0, 100.0), 800.0, 1000.0)  # 2140 kcal, só o carbo cede
    assert lim == (mc.LIMIT_DAILY_SURPLUS_CAPPED, mc.LIMIT_WEEKLY_BUDGET_ADJUSTED, cc.LIMIT_DAILY_LIMIT_CONFLICT)
    assert out.carb_g == 0.0 and (out.protein_g, out.fat_g) == (300.0, 100.0)


@pytest.mark.parametrize("faixa", [(1800.0, 2000.0), (2800.0, 3200.0)])
def test_apply_daily_kcal_limits_com_gramas_fixas_nao_muda_e_so_avisa_conflito(faixa):
    alvo = _alvo(150.0, 300.0, 70.0)
    out, lim = mc.apply_daily_kcal_limits(alvo, *faixa, fixed_grams=True)
    assert out == alvo and lim == (cc.LIMIT_DAILY_LIMIT_CONFLICT,)


KINDS = (cc.DayKind.NORMAL, cc.DayKind.HIGH, cc.DayKind.LOW, cc.DayKind.NORMAL, cc.DayKind.NORMAL, cc.DayKind.HIGH, cc.DayKind.LOW)


def _com_ciclo(manual: bool, **params):
    sem = _plano(S.CUTTING, balance_share=0.15, weekly_rate_share=None, **params)
    if manual:
        tdee = compute_daily_target(SUJEITO, sem, _dia(1)).tdee.kcal
        sem = replace(sem, manual_macros=(160.0, (0.85 * tdee - 160.0 * 4 - 70.0 * 9) / 4, 70.0))
    return sem, replace(sem, cycle_kinds=KINDS)


@pytest.mark.parametrize("manual", [False, True])
def test_semana_com_cycle_kinds_no_cutting_respeita_o_minimo_e_preserva_a_soma(manual):
    # `balance_share` 0,15 deixa só 5% de folga abaixo do mínimo (0,80 do gasto): o ciclo reduz a amplitude (fator).
    sem_ciclo, plano = _com_ciclo(manual)
    metas = _semana(plano)
    base = compute_daily_target(SUJEITO, sem_ciclo, _dia(1))
    for m in metas:
        assert m.macros.kcal >= st.daily_kcal_limits(S.CUTTING, m.tdee.kcal)[0] - EPS
        assert cc.LIMIT_DAILY_LIMIT_CONFLICT not in m.limitations
    assert sum(m.macros.kcal for m in metas) == pytest.approx(7 * base.macros.kcal)
    assert len({round(m.macros.kcal) for m in metas}) > 1
    if manual:  # gramas manuais: proteína e gordura intactas
        assert all(m.macros.protein_g == 160.0 and m.macros.fat_g == pytest.approx(70.0) for m in metas)


def test_carbo_nunca_fica_negativo():
    for plano in (_plano(S.CUTTING, ciclo=True), _plano(S.BULKING, ciclo=True), replace(_plano(S.CUTTING), manual_macros=(300.0, 0.0, 200.0))):
        assert all(m.macros.carb_g >= 0 for m in _semana(plano, treino_kcal=300.0))


def test_dentro_do_teto_e_sem_ciclo_a_meta_e_a_formula_sem_limitacoes_novas():
    meta = compute_daily_target(SUJEITO, _plano(S.CUTTING, weekly_rate_share=0.006), _dia(1))
    assert meta.kcal_target.kcal > meta.tdee.kcal * (1 - st.CUT_MAX_DEFICIT_SHARE)
    assert meta.macros.kcal == pytest.approx(meta.kcal_target.kcal)
    novas = {st.LIMIT_DAILY_DEFICIT_CAPPED, mc.LIMIT_DAILY_SURPLUS_CAPPED, mc.LIMIT_WEEKLY_BUDGET_ADJUSTED, cc.LIMIT_DAILY_LIMIT_CONFLICT}
    assert not novas & set(meta.limitations)


def test_manutencao_com_ajuste_negativo_alem_do_teto_sobe_ao_teto():
    meta = compute_daily_target(SUJEITO, _plano(S.MAINTENANCE, maintenance_kcal_adjust=-800), _dia(1))
    assert meta.macros.kcal == pytest.approx(meta.tdee.kcal * (1 - st.CUT_MAX_DEFICIT_SHARE), abs=1.0)


def test_balance_share_salvo_acima_do_teto_calcula_com_clamp_e_edicao_nova_acusa():
    params = replace(st.StrategyParams.defaults_for(S.CUTTING), balance_share=0.25, weekly_rate_share=None)
    meta = compute_daily_target(SUJEITO, PlanParams(strategy_params=params), _dia(1))
    assert meta.kcal_target.kcal == pytest.approx(meta.tdee.kcal * (1 - st.CUT_MAX_DEFICIT_SHARE))
    assert st.CLAMP_MAX_DEFICIT_SHARE in meta.kcal_target.clamped_by
    assert f"{st.LIMIT_PARAM_OUT_OF_RANGE}:balance_share" in params.out_of_range()
