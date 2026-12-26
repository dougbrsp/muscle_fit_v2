"""Check-in semanal (N7; dono `domain/nutrition/weekly_checkin.py`, mapa §83).

Cenários construídos com o MESMO motor de metas (`compute_daily_target`): a semana tem metas e gasto reais do plano,
a ingestão é a meta vezes um fator, e o peso segue uma reta de `mudanca_kg_semana` por semana."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, timedelta
from typing import Any, Optional

import pytest

from app.domain.nutrition import weekly_checkin as wc
from app.domain.nutrition.anthropometrics import ActivityLevel, Sex, Subject
from app.domain.nutrition.daily_target import DayContext, compute_daily_target
from app.domain.nutrition.macros import Macros
from app.domain.nutrition.neat import StepsInput
from app.domain.nutrition.plan import build_plan_settings, check_cycle_floors
from app.domain.nutrition.strategy import (
    BULK_SURPLUS_SHARE_RANGE,
    CUT_MAX_DEFICIT_SHARE,
    CUT_WEEKLY_RATE_SHARE_DEFAULT,
    CUT_WEEKLY_RATE_SHARE_RANGE,
    MAINT_KCAL_ADJUST_RANGE,
    Strategy,
)
from app.domain.nutrition.weekly_budget import MIN_LOGGED_DAYS_FOR_WEEK, target_macros

V = wc.CheckinVerdict
SEGUNDA = date(2026, 10, 19)  # início da semana avaliada (segunda); domingo = 25
HOJE = date(2026, 10, 26)  # dia do check-in (segunda seguinte)
SUJEITO = Subject(
    sex=Sex.MALE, age_years=30, height_cm=180.0, weight_kg=80.0, body_fat_percent=20.0, activity_level=ActivityLevel.MODERATE
)


# L94: o teto único de déficit é 0,20 do gasto; o ritmo padrão 0,007 pede 20,89% para este sujeito (base já no teto,
# `checkin_at_strategy_limit`). Os cenários de cutting partem de 0,006 (abaixo do teto) para o check-in poder propor.
RITMO_BASE = 0.006


def _settings(strategy: str = "cutting", **extra: Any):
    if strategy == "cutting" and "manual_targets" not in extra:
        extra.setdefault("weekly_rate_share", RITMO_BASE)
    validacao = build_plan_settings(strategy=strategy, activity_level="moderate", **extra)
    assert validacao.ok, validacao.errors
    return validacao.settings


def _cenario(
    settings=None,
    *,
    mudanca_kg_semana: Optional[float] = 0.0,
    fator_ingestao: float = 1.0,
    dias_completos: int = 7,
    pesagens_cada: int = 1,
    gordura: Optional[dict[int, float]] = None,
    musculo: Optional[dict[int, float]] = None,
    peso_final: float = 80.0,
    dias_plano_antigo: Optional[int] = None,
    passos: Optional[float] = None,
) -> wc.CheckinInputs:
    """28 dias terminando no domingo `SEGUNDA + 6` (índice 27). `mudanca_kg_semana` None = sem nenhuma pesagem;
    o peso termina em `peso_final` e anda `mudanca_kg_semana` por semana."""
    settings = settings or _settings()
    entrada_passos = None if passos is None else StepsInput(passos, "avg7", None)
    inicio = SEGUNDA + timedelta(days=6) - timedelta(days=wc.BODY_WINDOW_DAYS - 1)
    dias = []
    for i in range(wc.BODY_WINDOW_DAYS):
        dia = inicio + timedelta(days=i)
        meta = compute_daily_target(SUJEITO, settings.plan_params(), DayContext(day=dia, steps=entrada_passos))
        alvo = target_macros(meta.macros.kcal, meta.macros.protein_g, meta.macros.carb_g, meta.macros.fat_g)
        na_semana = i >= wc.BODY_WINDOW_DAYS - 7
        completo = (i - (wc.BODY_WINDOW_DAYS - 7)) < dias_completos if na_semana else True
        ingestao = (
            Macros(
                kcal=meta.macros.kcal * fator_ingestao,
                protein_g=meta.macros.protein_g,
                carb_g=meta.macros.carb_g,
                fat_g=meta.macros.fat_g,
            )
            if completo
            else None
        )
        pesa = mudanca_kg_semana is not None and (wc.BODY_WINDOW_DAYS - 1 - i) % pesagens_cada == 0
        peso = peso_final + (mudanca_kg_semana or 0.0) / 7.0 * (i - (wc.BODY_WINDOW_DAYS - 1)) if pesa else None
        dias.append(
            wc.CheckinDay(
                local_date=dia,
                target=alvo,
                intake=ingestao,
                tdee_kcal=meta.tdee.kcal,
                weight_kg=peso,
                body_fat_percent=(gordura or {}).get(i),
                muscle_mass_kg=(musculo or {}).get(i),
            )
        )
    if dias_plano_antigo is not None:  # os primeiros N dias da semana sob o plano 1; o vigente é o 2
        ajustados = []
        for i, dia in enumerate(dias):
            posicao = i - (wc.BODY_WINDOW_DAYS - 7)
            ajustados.append(replace(dia, plan_id=1 if posicao < dias_plano_antigo else 2))
        return wc.CheckinInputs(settings=settings, subject=SUJEITO, days=tuple(ajustados), reference_day=HOJE, plan_id=2)
    return wc.CheckinInputs(settings=settings, subject=SUJEITO, days=tuple(dias), reference_day=HOJE, steps=entrada_passos)


def _esperado(settings) -> float:
    """Variação semanal de peso que o plano espera (kg), lida do próprio motor."""
    return wc.evaluate_week(_cenario(settings, mudanca_kg_semana=0.0)).summary.expected_weekly_change_kg


# --- cutting -------------------------------------------------------------------------------------------------------------


def test_cutting_no_ritmo_nao_propoe_nada():
    # Meta de 0,7%/semana de 80 kg = 0,56 kg/semana, com MG 16 kg (densidade ~6.400 kcal/kg): o motor espera ~-0,5 kg.
    esperado = _esperado(_settings())
    assert esperado == pytest.approx(-0.5, abs=0.12)
    r = wc.evaluate_week(_cenario(mudanca_kg_semana=esperado))
    assert r.verdict == V.ON_TRACK and r.proposal is None and r.status == wc.CheckinStatus.INFORMATIVE


def test_cutting_lento_reduz_kcal_com_passo_limitado():
    r = wc.evaluate_week(_cenario(mudanca_kg_semana=-0.1))
    assert r.verdict == V.SLOW and r.proposal is not None and r.status == wc.CheckinStatus.PROPOSED
    delta = r.proposal.delta_kcal
    assert delta < 0
    assert abs(delta) <= wc.MAX_KCAL_STEP_SHARE * r.summary.mean_tdee_kcal + 15  # passo máximo (+ arredondamento do ritmo)
    assert r.proposal.changes[wc.CHANGE_WEEKLY_RATE_SHARE] > RITMO_BASE
    assert r.proposal.after.protein_g == pytest.approx(r.proposal.before.protein_g, abs=1.0)


def test_cutting_com_a_base_no_teto_de_deficit_e_semana_lenta_nao_propoe_mais_corte():
    # L94: o ritmo padrão 0,007 pede 20,89% do gasto deste sujeito; o teto único (0,20) segura a base e não há mais o que cortar.
    s = _settings(weekly_rate_share=CUT_WEEKLY_RATE_SHARE_DEFAULT)
    r = wc.evaluate_week(_cenario(s, mudanca_kg_semana=-0.1))
    assert r.summary.mean_target_kcal == pytest.approx((1 - CUT_MAX_DEFICIT_SHARE) * r.summary.mean_tdee_kcal, rel=1e-3)
    assert r.verdict == V.SLOW and r.proposal is None
    assert wc.REASON_AT_STRATEGY_LIMIT in r.reasons


def test_cutting_rapido_reduz_o_deficit():
    r = wc.evaluate_week(_cenario(mudanca_kg_semana=-1.1))
    assert r.verdict == V.FAST and r.proposal is not None and r.proposal.delta_kcal > 0
    assert r.proposal.changes[wc.CHANGE_WEEKLY_RATE_SHARE] < RITMO_BASE


def test_cutting_no_maximo_da_faixa_de_ritmo_nao_corta_mais():
    s = _settings(weekly_rate_share=CUT_WEEKLY_RATE_SHARE_RANGE[1])
    r = wc.evaluate_week(_cenario(s, mudanca_kg_semana=0.1))
    assert r.verdict == V.SLOW and r.proposal is None
    assert {wc.REASON_AT_STRATEGY_LIMIT, wc.REASON_ADJUSTMENT_BELOW_MIN} & set(r.reasons)


def test_cutting_nunca_propoe_abaixo_do_teto_de_deficit_nem_do_piso_de_energia():
    s = _settings(weekly_rate_share=0.009)
    for mudanca in (0.2, -0.05, 0.0):
        r = wc.evaluate_week(_cenario(s, mudanca_kg_semana=mudanca))
        if r.proposal is not None:
            assert r.proposal.after.kcal >= 0.75 * r.summary.mean_tdee_kcal - 60  # teto de 25% de déficit (com folga do treino)
            assert r.proposal.after.kcal >= 800.0


# --- bulking e manutenção ------------------------------------------------------------------------------------------------


def test_bulking_lento_aumenta_o_superavit_dentro_da_faixa():
    s = _settings("bulking")
    r = wc.evaluate_week(_cenario(s, mudanca_kg_semana=0.0))
    assert r.verdict == V.SLOW and r.proposal is not None and r.proposal.delta_kcal > 0
    novo = r.proposal.changes[wc.CHANGE_SURPLUS_SHARE]
    assert BULK_SURPLUS_SHARE_RANGE[0] < novo <= BULK_SURPLUS_SHARE_RANGE[1]


def test_bulking_rapido_reduz_o_superavit_e_no_piso_nao_reduz_mais():
    s = _settings("bulking", surplus_share=0.15)
    r = wc.evaluate_week(_cenario(s, mudanca_kg_semana=0.9))
    assert r.verdict == V.FAST and r.proposal is not None and r.proposal.delta_kcal < 0
    assert r.proposal.changes[wc.CHANGE_SURPLUS_SHARE] >= BULK_SURPLUS_SHARE_RANGE[0]
    no_piso = _settings("bulking", surplus_share=BULK_SURPLUS_SHARE_RANGE[0])
    assert wc.evaluate_week(_cenario(no_piso, mudanca_kg_semana=0.9)).proposal is None


def test_bulking_no_ritmo_nao_propoe_e_sem_dados_e_inconclusivo():
    s = _settings("bulking")
    esperado = _esperado(s)
    assert esperado > 0
    r = wc.evaluate_week(_cenario(s, mudanca_kg_semana=esperado))
    assert r.verdict == V.ON_TRACK and r.proposal is None and r.status == wc.CheckinStatus.INFORMATIVE
    sem_peso = wc.evaluate_week(_cenario(s, mudanca_kg_semana=None))
    assert sem_peso.verdict == V.INCONCLUSIVE and wc.MISSING_FEW_WEIGHINGS in sem_peso.missing and sem_peso.proposal is None
    poucos = wc.evaluate_week(_cenario(s, mudanca_kg_semana=0.1, dias_completos=wc.MIN_COMPLETE_DAYS - 1))
    assert poucos.verdict == V.INCONCLUSIVE and wc.MISSING_FEW_COMPLETE_DAYS in poucos.missing


def test_manutencao_dentro_da_banda_mantem_e_fora_dela_propoe_o_ajuste():
    s = _settings("maintenance")
    dentro = wc.evaluate_week(_cenario(s, mudanca_kg_semana=0.05))
    assert dentro.verdict == V.ON_TRACK and dentro.proposal is None
    acima = wc.evaluate_week(_cenario(s, mudanca_kg_semana=0.6))
    abaixo = wc.evaluate_week(_cenario(s, mudanca_kg_semana=-0.6))
    assert acima.verdict == V.ABOVE_BAND and abaixo.verdict == V.BELOW_BAND
    assert acima.proposal is not None and abaixo.proposal is not None
    assert acima.proposal.delta_kcal < 0 < abaixo.proposal.delta_kcal  # subindo: come menos; caindo: come mais
    lo, hi = MAINT_KCAL_ADJUST_RANGE
    ajuste_acima = acima.proposal.changes[wc.CHANGE_MAINTENANCE_KCAL_ADJUST]
    assert lo <= ajuste_acima < 0 and abs(acima.proposal.delta_kcal) <= wc.MAX_KCAL_STEP_SHARE * acima.summary.mean_tdee_kcal + 1
    assert 0 < abaixo.proposal.changes[wc.CHANGE_MAINTENANCE_KCAL_ADJUST] <= hi
    assert 0 < acima.summary.maintenance_band_kg < 0.3  # 5% do gasto em kg/semana
    aplicado = wc.apply_changes(s, acima.proposal.changes)
    assert aplicado.ok and aplicado.settings.maintenance_kcal_adjust == ajuste_acima


def test_manutencao_respeita_o_teto_do_ajuste_e_a_baixa_aderencia():
    no_teto = _settings("maintenance", maintenance_kcal_adjust=MAINT_KCAL_ADJUST_RANGE[0])
    assert wc.evaluate_week(_cenario(no_teto, mudanca_kg_semana=0.6)).proposal is None  # já no piso: não desce mais
    comeu_a_mais = wc.evaluate_week(_cenario(_settings("maintenance"), mudanca_kg_semana=0.6, fator_ingestao=1.3))
    assert comeu_a_mais.verdict == V.ABOVE_BAND and comeu_a_mais.proposal is None and wc.REASON_ADHERENCE_OFF in comeu_a_mais.reasons


def test_maintenance_kcal_adjust_zero_deixa_o_plano_antigo_igual_bit_a_bit():
    antigo = _settings("maintenance")
    assert antigo.maintenance_kcal_adjust == 0
    assert "maintenance_kcal_adjust" not in antigo.fingerprint_dict()  # hash das entradas do plano antigo não muda
    assert "maintenance_kcal_adjust" not in antigo.strategy_params().to_dict()
    meta = compute_daily_target(SUJEITO, antigo.plan_params(), DayContext(day=SEGUNDA))
    assert meta.kcal_target.kcal == meta.tdee.kcal and meta.kcal_target.delta_kcal == 0.0
    com_ajuste = _settings("maintenance", maintenance_kcal_adjust=-200)
    assert com_ajuste.fingerprint_dict()["maintenance_kcal_adjust"] == -200
    meta2 = compute_daily_target(SUJEITO, com_ajuste.plan_params(), DayContext(day=SEGUNDA))
    assert meta2.kcal_target.kcal == pytest.approx(meta2.tdee.kcal - 200)
    # Fora da manutenção o campo não se aplica; faixa e inteiro validados pelo dono.
    assert build_plan_settings(strategy="cutting", maintenance_kcal_adjust=100).errors == ("param_not_applicable:maintenance_kcal_adjust",)
    assert build_plan_settings(strategy="maintenance", maintenance_kcal_adjust=900).errors == ("param_out_of_range:maintenance_kcal_adjust",)
    assert build_plan_settings(strategy="maintenance", maintenance_kcal_adjust=1.5).errors == ("param_out_of_range:maintenance_kcal_adjust",)


# --- plano mudou na semana (dupla correção) e massa magra de uma fonte só ------------------------------------------------


def test_plano_mudou_no_meio_da_semana_todos_os_dias_julgam():  # #541
    r = wc.evaluate_week(_cenario(mudanca_kg_semana=-0.1, dias_plano_antigo=3))  # 3 dias no antigo + 4 no vigente
    assert wc.MISSING_PLAN_CHANGED_IN_WEEK not in r.missing and r.missing == ()
    assert r.summary.days_with_target == 7 and r.summary.complete_days == 7
    assert r.verdict == V.SLOW and r.proposal is not None
    assert r.reasons == wc.evaluate_week(_cenario(mudanca_kg_semana=-0.1)).reasons


def test_plano_mudou_com_poucos_dias_completos_segue_inconclusivo():  # #541
    r = wc.evaluate_week(_cenario(mudanca_kg_semana=-0.1, dias_plano_antigo=3, dias_completos=3))
    assert r.verdict == V.INCONCLUSIVE and wc.MISSING_FEW_COMPLETE_DAYS in r.missing and r.proposal is None
    assert wc.MISSING_PLAN_CHANGED_IN_WEEK not in r.missing


def test_plano_unico_na_semana_identico_ao_anterior():  # #541: o mesmo resultado com ou sem plan_id nos dias
    base = _cenario(mudanca_kg_semana=-0.1)
    com_id = replace(base, days=tuple(replace(d, plan_id=2, strategy=base.settings.strategy) for d in base.days), plan_id=2)
    assert wc.evaluate_week(com_id) == wc.evaluate_week(base)


def test_troca_de_estrategia_na_semana_da_veredito_sem_proposta():  # #541
    base = _cenario(mudanca_kg_semana=-0.1)
    dias = tuple(
        replace(d, plan_id=1 if i < 3 else 2, strategy=Strategy.MAINTENANCE if i < 3 else Strategy.CUTTING)
        for i, d in enumerate(base.days[-7:])
    )
    entradas = replace(base, days=base.days[:-7] + dias, plan_id=2)
    r = wc.evaluate_week(entradas)
    assert r.verdict != V.INCONCLUSIVE and r.missing == () and r.proposal is None
    assert wc.REASON_STRATEGY_CHANGED_IN_WEEK in r.reasons


def test_massa_magra_usa_uma_grandeza_so_por_janela():
    from app.domain.nutrition.weekly_checkin import CheckinDay, _lean_series

    inicio = date(2026, 10, 1)
    dias = [CheckinDay(local_date=inicio + timedelta(days=i), weight_kg=80.0, body_fat_percent=20.0) for i in range(6)]
    derivada = [d.weight_kg * 0.8 for d in dias]
    assert _lean_series(dias) == pytest.approx(derivada)  # sem nenhuma massa muscular: peso x (1 - %G)
    mistas = [replace(dias[0], muscle_mass_kg=36.0), *dias[1:]]
    assert _lean_series(mistas) == [36.0, None, None, None, None, None]  # com UMA leitura de músculo, só músculo
    # A tendência da série mista não inventa queda misturando 36 kg de músculo com 64 kg de peso magro derivado.
    assert wc.body_trend(_lean_series(mistas)).valid_for_bia is False


def test_correcao_pela_bioimpedancia_so_dispensa_a_aderencia_quando_a_causa_e_a_ingestao():
    musculo = {7: 36.0, 14: 35.6, 21: 35.2, 27: 34.9}
    esperado = _esperado(_settings())
    # Cutting perdendo massa magra e comendo ABAIXO da meta (mais de 5%): aliviar o déficit vale mesmo sem aderência.
    abaixo = wc.evaluate_week(_cenario(mudanca_kg_semana=esperado * 1.6, musculo=musculo, fator_ingestao=0.8))
    assert wc.REASON_LEAN_LOSS in abaixo.reasons and abaixo.proposal is not None and abaixo.proposal.delta_kcal > 0
    # Comendo ACIMA da meta e perdendo massa magra: a ingestão não é a causa, segue travado pela aderência.
    acima = wc.evaluate_week(_cenario(mudanca_kg_semana=esperado * 1.6, musculo=musculo, fator_ingestao=1.2))
    assert wc.REASON_LEAN_LOSS in acima.reasons and acima.proposal is None and wc.REASON_ADHERENCE_OFF in acima.reasons


def test_gramas_manuais_no_modo_fixo_usam_o_gasto_medio_da_semana():
    s = _settings(manual_targets={"protein_g": 190.0, "carb_g": 240.0, "fat_g": 70.0}, manual_training_mode="fixed")
    r = wc.evaluate_week(_cenario(s, mudanca_kg_semana=0.1))
    assert r.proposal is not None
    assert r.proposal.changes[wc.CHANGE_MANUAL_TARGETS]["protein_g"] == 190.0  # a proteína não é arredondada nem mexida


def test_ciclo_mostra_a_media_dos_7_dias_e_nao_so_o_dia_de_referencia():
    ciclo = {"0": "high", "1": "low", "2": "normal", "3": "high", "4": "low", "5": "normal", "6": "normal"}
    r = wc.evaluate_week(_cenario(_settings(cycle_days=ciclo), mudanca_kg_semana=-0.05))
    assert r.proposal is not None and r.proposal.scope == wc.SCOPE_CYCLE_AVERAGE
    sem_ciclo = wc.evaluate_week(_cenario(_settings(), mudanca_kg_semana=-0.05))
    assert sem_ciclo.proposal.scope == wc.SCOPE_REST_DAY


# --- D9: dados insuficientes e baixa aderência ---------------------------------------------------------------------------


def test_poucos_dias_completos_ou_sem_pesagem_e_inconclusivo_e_diz_o_que_faltou():
    poucos = wc.evaluate_week(_cenario(mudanca_kg_semana=-0.1, dias_completos=wc.MIN_COMPLETE_DAYS - 1))
    assert poucos.verdict == V.INCONCLUSIVE and wc.MISSING_FEW_COMPLETE_DAYS in poucos.missing and poucos.proposal is None
    sem_peso = wc.evaluate_week(_cenario(mudanca_kg_semana=None))
    assert sem_peso.verdict == V.INCONCLUSIVE and wc.MISSING_FEW_WEIGHINGS in sem_peso.missing
    esparsa = wc.evaluate_week(_cenario(mudanca_kg_semana=-0.1, pesagens_cada=14))  # 2 pesagens em 28 dias
    assert esparsa.verdict == V.INCONCLUSIVE


def test_o_minimo_de_dias_e_o_da_semana_valida_do_weekly_budget():
    assert wc.MIN_COMPLETE_DAYS == MIN_LOGGED_DAYS_FOR_WEEK
    assert wc.evaluate_week(_cenario(mudanca_kg_semana=-0.1, dias_completos=wc.MIN_COMPLETE_DAYS)).verdict != V.INCONCLUSIVE


def test_baixa_aderencia_nao_vira_corte_de_calorias():
    # Comeu 20% acima da meta e emagreceu devagar: o motor não corta (SLOW, sem proposta, motivo de aderência).
    r = wc.evaluate_week(_cenario(mudanca_kg_semana=-0.1, fator_ingestao=1.2))
    assert r.verdict == V.SLOW and r.proposal is None
    assert wc.REASON_ADHERENCE_OFF in r.reasons
    assert r.summary.kcal_within_tolerance is False


# --- D10: bioimpedância ---------------------------------------------------------------------------------------------------


def test_bioimpedancia_de_uma_semana_e_ignorada():
    musculo = {21: 36.0, 27: 35.0}  # 2 leituras em 6 dias: não é tendência
    r = wc.evaluate_week(_cenario(mudanca_kg_semana=-0.5, musculo=musculo))
    assert wc.REASON_LEAN_LOSS not in r.reasons and wc.REASON_BIA_SHORT_TREND in r.reasons


def test_perda_de_massa_magra_em_2_semanas_reduz_o_deficit_mesmo_no_ritmo():
    esperado = _esperado(_settings())
    musculo = {7: 36.0, 14: 35.6, 21: 35.2, 27: 34.9}  # ~-0,4 kg/semana de 36 kg (acima de 0,25%/semana)
    r = wc.evaluate_week(_cenario(mudanca_kg_semana=esperado, musculo=musculo))
    assert wc.REASON_LEAN_LOSS in r.reasons and r.proposal is not None
    assert r.proposal.delta_kcal > 0
    assert r.proposal.changes[wc.CHANGE_WEEKLY_RATE_SHARE] < RITMO_BASE


def test_perda_de_massa_magra_com_perda_lenta_so_segura_nao_corta():
    musculo = {7: 36.0, 14: 35.6, 21: 35.2, 27: 34.9}
    r = wc.evaluate_week(_cenario(mudanca_kg_semana=-0.1, musculo=musculo))
    assert r.verdict == V.SLOW and r.proposal is None and wc.REASON_BIA_HOLD in r.reasons


def test_bulking_ganho_de_gordura_em_2_semanas_reduz_o_superavit():
    s = _settings("bulking", surplus_share=0.15)
    esperado = _esperado(s)
    # O peso sobe no ritmo esperado; a bioimpedância (abaixo do %G de parada do bulking) mostra o ganho vindo da gordura.
    gordura = {7: 9.0, 14: 10.0, 21: 11.0, 27: 11.8}
    r = wc.evaluate_week(_cenario(s, mudanca_kg_semana=esperado, gordura=gordura))
    assert wc.REASON_FAT_GAIN in r.reasons and r.proposal is not None and r.proposal.delta_kcal < 0


# --- alvo atingido ---------------------------------------------------------------------------------------------------------


def test_alvo_de_peso_atingido_tem_veredito_proprio_sem_ajuste():
    s = _settings(goal_weight_kg=80.5)
    r = wc.evaluate_week(_cenario(s, mudanca_kg_semana=-0.4))
    assert r.verdict == V.GOAL_REACHED and r.proposal is None and wc.REASON_GOAL_WEIGHT_REACHED in r.reasons


def test_alvo_de_gordura_exige_duas_leituras_recentes():
    s = _settings(goal_body_fat_percent=12.0)
    uma = wc.evaluate_week(_cenario(s, mudanca_kg_semana=-0.4, gordura={26: 11.5}))
    assert uma.verdict != V.GOAL_REACHED
    duas = wc.evaluate_week(_cenario(s, mudanca_kg_semana=-0.4, gordura={20: 11.8, 26: 11.5}))
    assert duas.verdict == V.GOAL_REACHED and wc.REASON_GOAL_BODY_FAT_REACHED in duas.reasons


# --- gramas manuais, ciclo e prioridade ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("modo", ["fixed", "add_training"])
def test_gramas_manuais_mudam_so_carbo_e_gordura_nos_dois_modos(modo):
    s = _settings(manual_targets={"protein_g": 190.0, "carb_g": 240.0, "fat_g": 70.0}, manual_training_mode=modo)
    r = wc.evaluate_week(_cenario(s, mudanca_kg_semana=0.1))  # subiu, esperado perder: lento
    assert r.proposal is not None, r.reasons
    novas = r.proposal.changes[wc.CHANGE_MANUAL_TARGETS]
    assert novas["protein_g"] == 190.0 and novas["carb_g"] < 240.0 and novas["fat_g"] < 70.0
    assert 4 * novas["protein_g"] + 4 * novas["carb_g"] + 9 * novas["fat_g"] < 4 * 190 + 4 * 240 + 9 * 70
    aplicado = wc.apply_changes(s, r.proposal.changes)
    assert aplicado.ok and aplicado.settings.manual_macros.training_mode.value == modo  # o modo do treino é preservado


def test_gramas_manuais_no_piso_de_energia_nao_cortam():
    s = _settings(manual_targets={"protein_g": 150.0, "carb_g": 100.0, "fat_g": 40.0})  # 1.360 kcal: abaixo do teto de déficit
    r = wc.evaluate_week(_cenario(s, mudanca_kg_semana=0.2))
    assert r.proposal is None


def test_ciclo_de_dias_e_prioridade_sao_preservados_na_proposta():
    ciclo = {"0": "high", "1": "low", "2": "normal", "3": "high", "4": "low", "5": "normal", "6": "normal"}
    s = _settings(macro_priority="high_carb", cycle_days=ciclo)
    r = wc.evaluate_week(_cenario(s, mudanca_kg_semana=-0.05))
    assert r.proposal is not None
    novo = wc.apply_changes(s, r.proposal.changes).settings
    assert novo.cycle_days == s.cycle_days and novo.macro_priority == s.macro_priority
    assert check_cycle_floors(novo, SUJEITO)[0] == ()


def test_plano_publicado_fora_da_faixa_de_hoje_ainda_recebe_proposta():
    # A faixa pode mudar depois da publicação (o orquestrador só avisa): o que já estava fora não bloqueia o ajuste.
    base = _settings()
    fora = build_plan_settings(strategy="cutting", activity_level="moderate", protein_g_per_kg=1.5, weekly_rate_share=RITMO_BASE)
    assert fora.errors and wc.apply_changes(base, {wc.CHANGE_WEEKLY_RATE_SHARE: 0.008}).ok
    antigo = fora.settings
    assert wc.apply_changes(antigo, {wc.CHANGE_WEEKLY_RATE_SHARE: 0.008}).ok
    assert not wc.apply_changes(antigo, {wc.CHANGE_WEEKLY_RATE_SHARE: 0.5}).ok  # o que a mudança introduz bloqueia
    r = wc.evaluate_week(_cenario(antigo, mudanca_kg_semana=-0.1))
    assert r.proposal is not None


def test_passo_maximo_semanal_limita_o_ajuste_mesmo_com_diferenca_enorme():
    r = wc.evaluate_week(_cenario(mudanca_kg_semana=+1.5))  # engordando em vez de emagrecer
    assert r.verdict == V.SLOW and r.proposal is not None
    assert abs(r.proposal.delta_kcal) <= wc.MAX_KCAL_STEP_SHARE * r.summary.mean_tdee_kcal + 15


def test_plano_com_gasto_embutido_no_fator_tambem_ajusta():
    s = _settings(tdee_mode="included_in_factor")
    r = wc.evaluate_week(_cenario(s, mudanca_kg_semana=0.1))
    assert r.proposal is not None


# --- calendário e validade (D7, D8) ---------------------------------------------------------------------------------------------


def test_dia_do_checkin_e_semana_fechada():
    assert wc.due_day(date(2026, 10, 28), 0) == date(2026, 10, 26)  # quarta -> segunda
    assert wc.due_day(date(2026, 10, 26), 0) == date(2026, 10, 26)
    assert wc.due_day(date(2026, 10, 26), 4) == date(2026, 10, 23)  # sexta anterior
    assert wc.closed_week_start(date(2026, 10, 26)) == date(2026, 10, 19)
    assert wc.closed_week_start(date(2026, 10, 30)) == date(2026, 10, 19)  # sexta: a semana anterior à dela
    janela = wc.window_dates(date(2026, 10, 19))
    assert len(janela) == wc.BODY_WINDOW_DAYS and janela[-1] == date(2026, 10, 25) and janela[-7] == date(2026, 10, 19)


def test_reuso_da_linha_mais_recente_ao_trocar_o_dia():
    semana = date(2026, 10, 26)
    assert wc.should_reuse_latest(semana, semana)  # a mesma semana
    assert wc.should_reuse_latest(date(2026, 11, 2), semana)  # mais nova: nunca volta
    assert not wc.should_reuse_latest(date(2026, 10, 19), semana)  # mais antiga: gera a semana nova
    assert not wc.should_reuse_latest(None, semana)


def test_expires_at_e_o_fim_do_ultimo_dia_de_validade():
    from datetime import datetime

    assert wc.proposal_expires_at(date(2026, 11, 2)) == datetime(2026, 11, 5, 23, 59, 59)


def test_proposta_expira_em_3_dias():
    criada = date(2026, 10, 26)
    assert wc.PROPOSAL_VALIDITY_DAYS == 3
    assert not wc.is_proposal_expired(criada, date(2026, 10, 29))
    assert wc.is_proposal_expired(criada, date(2026, 10, 30))


@pytest.mark.parametrize("valor,ok", [(0, True), (6, True), (7, False), (-1, False), (True, False), ("1", False)])
def test_dia_da_semana_do_checkin(valor, ok):
    assert wc.checkin_weekday_is_valid(valor) is ok


def test_resultado_serializa_em_json():
    r = wc.evaluate_week(_cenario(mudanca_kg_semana=-0.1))
    texto = json.dumps(r.to_dict())
    assert '"verdict": "slow"' in texto


# --- #372: plano com ajuste calórico percentual ---------------------------------------------------------------------


def test_plano_percentual_preserva_o_modo_e_propoe_a_fracao_nao_o_ritmo():
    """L93d: a revisão segue o modo escolhido no plano: no percentual a proposta muda `balance_share` (não o ritmo)."""
    balanco = {"calorie_balance": {"share": 0.10, "fat_g_per_kg": 0.8}}
    settings = _settings(protein_g_per_kg=2.0, manual_targets=balanco)
    assert wc._builder_args(settings)["manual_targets"] == balanco  # a remontagem não perde o modo
    assert wc.apply_changes(settings, {}).settings == settings
    lento = wc.evaluate_week(_cenario(settings, mudanca_kg_semana=0.0, peso_final=80.0))
    assert lento.verdict == V.SLOW and wc.REASON_CALORIE_BALANCE_NO_PROPOSAL not in lento.reasons
    assert lento.proposal is not None and set(lento.proposal.changes) == {wc.CHANGE_BALANCE_SHARE}
    nova = lento.proposal.changes[wc.CHANGE_BALANCE_SHARE]
    assert 0.10 < nova <= 0.25 and lento.proposal.delta_kcal < 0
    # passo = delta / gasto, limitado ao passo máximo semanal
    assert (nova - 0.10) * lento.summary.mean_tdee_kcal <= wc.MAX_KCAL_STEP_SHARE * lento.summary.mean_tdee_kcal + 1
    aplicado = wc.apply_changes(settings, lento.proposal.changes)
    assert aplicado.ok and aplicado.settings.calorie_balance.share == nova
    assert aplicado.settings.calorie_balance.fat_g_per_kg == 0.8 and aplicado.settings.weekly_rate_share == settings.weekly_rate_share


def test_manutencao_nunca_propoe_alem_do_teto_unico_de_deficit():
    # gasto 2000, semana pedindo -500: o piso é 0,8 × gasto (-400), não o -500 pedido.
    s = _settings("maintenance")
    r, motivos = wc._parametric_changes(_cenario(s), -500.0, 2000.0, None, None)
    assert motivos == () and r is not None
    assert r.changes[wc.CHANGE_MAINTENANCE_KCAL_ADJUST] == round(-CUT_MAX_DEFICIT_SHARE * 2000.0)  # -400


def _percentual_25():
    # o validador de edição nova recusa 0,25: o valor salvo antes do teto entra por `replace`
    s = _settings(protein_g_per_kg=2.0, manual_targets={"calorie_balance": {"share": 0.20, "fat_g_per_kg": 0.8}})
    return replace(s, calorie_balance=replace(s.calorie_balance, share=0.25))


def test_percentual_salvo_acima_do_teto_mais_deficit_fica_no_limite():
    r = wc.evaluate_week(_cenario(_percentual_25(), mudanca_kg_semana=0.0))
    assert r.verdict == V.SLOW and r.proposal is None and wc.REASON_AT_STRATEGY_LIMIT in r.reasons


def test_percentual_salvo_acima_do_teto_menos_deficit_parte_do_teto():
    r = wc.evaluate_week(_cenario(_percentual_25(), mudanca_kg_semana=-1.5))
    assert r.verdict == V.FAST and r.proposal is not None
    assert r.proposal.changes[wc.CHANGE_BALANCE_SHARE] < CUT_MAX_DEFICIT_SHARE  # parte de 0,20, não de 0,25
    assert r.proposal.delta_kcal > 0


def test_bulking_percentual_rapido_reduz_a_fracao():
    settings = _settings("bulking", manual_targets={"calorie_balance": {"share": 0.15, "fat_g_per_kg": 1.0}})
    r = wc.evaluate_week(_cenario(settings, mudanca_kg_semana=1.5))
    assert r.verdict == V.FAST and r.proposal is not None
    assert r.proposal.changes[wc.CHANGE_BALANCE_SHARE] < 0.15 and r.proposal.delta_kcal < 0


# --- #385 L93d: revisão do plano adaptativo --------------------------------------------------------------------------


def _adaptativo(strategy: str = "cutting", **extra: Any):
    return _settings(strategy, tdee_mode="adaptive_balance", **extra)


def _estimativa(gasto: float):
    """Gasto do estimador (estado já calibrado) para um dia sem treino."""
    from app.domain.nutrition import adaptive_energy as ae

    inicial = ae.bootstrap_only_estimate(SEGUNDA + timedelta(days=6), 1800.0)
    return replace(inicial, estimated_kcal=gasto, base_kcal=gasto, bootstrap=False, confidence=0.9)


def _semana_adaptativa(settings, ritmo_kg: float, *, qualidade: float = 0.9, fase: bool = False, evento: bool = False,
                       anterior: Optional[wc.PreviousCheckin] = None, gasto: Optional[float] = None,
                       **cenario: Any) -> wc.CheckinInputs:
    """Dados da semana completos (peso estável no diário); o ritmo REAL vem do estimador (`ritmo_kg`)."""
    base = _cenario(settings, **{"mudanca_kg_semana": 0.0, **cenario})
    estimativa = None if gasto is None else _estimativa(gasto)
    return replace(base, adaptive=wc.AdaptiveWeek(ritmo_kg, qualidade, fase, evento, estimativa), previous=anterior)


def _semanas(settings, ritmos: list[float], **kw: Any) -> list[wc.CheckinResult]:
    """Semanas seguidas: cada uma lê o check-in gravado da anterior (veredito e motivos), como o serviço."""
    resultados: list[wc.CheckinResult] = []
    for ritmo in ritmos:
        anterior = None if not resultados else wc.PreviousCheckin(resultados[-1].verdict.value, resultados[-1].reasons)
        resultados.append(wc.evaluate_week(_semana_adaptativa(settings, ritmo, anterior=anterior, **kw)))
    return resultados


def test_adaptativo_dentro_da_faixa_nao_propoe():
    # cutting por ritmo 0,7 %/semana de 80 kg = -0,56 kg/semana (± 25 %)
    r = wc.evaluate_week(_semana_adaptativa(_adaptativo(), -0.56))
    assert r.verdict == V.ON_TRACK and r.proposal is None and r.reasons == ()
    assert r.summary.weight_weekly_change_kg == -0.56 and r.summary.expected_weekly_change_kg < 0


def test_adaptativo_fora_da_faixa_uma_semana_so_informa_e_duas_propoem_um_passo():
    # bulking com ganho parado (no cutting por ritmo o cenário sintético já come no piso da TMB: ver o teste abaixo)
    primeira, segunda = _semanas(_adaptativo("bulking"), [0.0, 0.0])
    assert primeira.verdict == V.SLOW and primeira.proposal is None
    assert primeira.reasons == (wc.REASON_ADAPTIVE_AWAITING_CONFIRMATION,)
    assert segunda.verdict == V.SLOW and segunda.proposal is not None and segunda.status == wc.CheckinStatus.PROPOSED
    assert wc.MIN_KCAL_STEP <= abs(segunda.proposal.delta_kcal) <= wc.MAX_KCAL_STEP_SHARE * segunda.summary.mean_tdee_kcal + 15
    assert abs(segunda.proposal.delta_kcal) < 300  # abaixo do limiar de evento de meta do estimador
    assert segunda.proposal.delta_kcal > 0
    assert segunda.proposal.changes[wc.CHANGE_SURPLUS_SHARE] > 0.10  # o parâmetro da política, nunca kcal direto


def test_adaptativo_cutting_lento_usa_o_gasto_do_estimador_e_propoe_ritmo_maior():
    """Gasto gravado = o do estimador (2.800 kcal), não a estimativa inicial (TMB × fator, já no piso da TMB)."""
    settings = _adaptativo()
    resultados = []
    for _ in range(3):
        base = _semana_adaptativa(settings, -0.1, anterior=None if not resultados else wc.PreviousCheckin(
            resultados[-1].verdict.value, resultados[-1].reasons))
        resultados.append(wc.evaluate_week(replace(base, days=tuple(replace(d, tdee_kcal=2800.0) for d in base.days))))
    assert [r.proposal is not None for r in resultados] == [False, True, False]
    assert resultados[1].proposal.changes[wc.CHANGE_WEEKLY_RATE_SHARE] > RITMO_BASE


def test_adaptativo_direcao_oposta_nao_confirma():
    _, segunda = _semanas(_adaptativo(), [-0.1, -1.2])
    assert segunda.verdict == V.FAST and segunda.proposal is None
    assert segunda.reasons == (wc.REASON_ADAPTIVE_AWAITING_CONFIRMATION,)


def test_adaptativo_desvio_persistente_tem_uma_proposta_por_vez():
    resultados = _semanas(_adaptativo("bulking"), [0.0, 0.0, 0.0, 0.0])  # ganho parado por 4 semanas
    assert [r.proposal is not None for r in resultados] == [False, True, False, True]


def test_adaptativo_qualidade_baixa_fase_ou_evento_so_informam():
    confirmada = wc.PreviousCheckin(V.SLOW.value, (wc.REASON_ADAPTIVE_AWAITING_CONFIRMATION,))
    casos = {
        wc.REASON_ADAPTIVE_LOW_QUALITY: {"qualidade": wc.ADAPTIVE_REVIEW_MIN_QUALITY - 0.01},
        wc.REASON_ADAPTIVE_PHASE_WEEK: {"fase": True},
        wc.REASON_ADAPTIVE_PLAN_EVENT_WEEK: {"evento": True},
    }
    for motivo, kw in casos.items():
        r = wc.evaluate_week(_semana_adaptativa(_adaptativo(), -0.1, anterior=confirmada, **kw))
        assert r.verdict == V.SLOW and r.proposal is None and r.reasons == (motivo,), motivo


def test_adaptativo_percentual_usa_a_faixa_de_acompanhamento_e_muda_a_fracao():
    settings = _adaptativo(manual_targets={"calorie_balance": {"share": 0.12, "fat_g_per_kg": 0.8}})
    # faixa 0,25–0,5 %/semana de 80 kg = 0,2–0,4 kg: -0,3 está dentro; -0,05 é lento
    assert wc.evaluate_week(_semana_adaptativa(settings, -0.3)).verdict == V.ON_TRACK
    _, segunda = _semanas(settings, [-0.05, -0.05])
    assert segunda.proposal is not None and set(segunda.proposal.changes) == {wc.CHANGE_BALANCE_SHARE}
    assert segunda.proposal.changes[wc.CHANGE_BALANCE_SHARE] > 0.12


def test_adaptativo_bulking_e_manutencao_pelas_faixas_existentes():
    assert wc.evaluate_week(_semana_adaptativa(_adaptativo("bulking"), 0.36)).verdict == V.ON_TRACK
    _, bulk = _semanas(_adaptativo("bulking"), [0.0, 0.0])
    assert bulk.verdict == V.SLOW and bulk.proposal is not None and bulk.proposal.delta_kcal > 0
    assert wc.evaluate_week(_semana_adaptativa(_adaptativo("maintenance"), 0.0)).verdict == V.ON_TRACK
    _, manut = _semanas(_adaptativo("maintenance"), [-0.8, -0.8])
    assert manut.verdict == V.BELOW_BAND and manut.proposal is not None
    assert manut.proposal.changes[wc.CHANGE_MAINTENANCE_KCAL_ADJUST] > 0


def test_adaptativo_sem_inclinacao_e_inconclusivo_e_sem_estado_segue_informativo():
    r = wc.evaluate_week(_semana_adaptativa(_adaptativo(), None))  # type: ignore[arg-type]
    assert r.verdict == V.INCONCLUSIVE and r.missing == (wc.MISSING_ADAPTIVE_RATE,)
    sem_estado = wc.evaluate_week(_cenario(_adaptativo(), mudanca_kg_semana=-0.1))
    assert sem_estado.proposal is None and wc.REASON_ADAPTIVE_INFORMATIVE in sem_estado.reasons


def test_adaptive_week_so_olha_os_dias_da_semana():
    from types import SimpleNamespace as NS

    fim = SEGUNDA + timedelta(days=6)
    janela = (NS(day=SEGUNDA - timedelta(days=3), phase_kind="diet_break", phase_excluded=True), NS(day=fim, phase_kind=None, phase_excluded=False))
    estado = NS(day=fim, base_kcal=None, weight=NS(slope_kg_per_day=-0.02), confidence=0.7, window=janela, plan_events=((SEGUNDA - timedelta(days=1), "target_change"),))
    semana = wc.adaptive_week(estado, SEGUNDA)  # type: ignore[arg-type]
    assert semana.weekly_rate_kg == pytest.approx(-0.14) and semana.quality == 0.7
    assert semana.phase_in_week is False and semana.plan_event_in_week is False
    dentro = NS(**{**vars(estado), "window": (NS(day=SEGUNDA, phase_kind=None, phase_excluded=True),), "plan_events": ((fim, "strategy_change"),)})
    semana = wc.adaptive_week(dentro, SEGUNDA)  # type: ignore[arg-type]
    assert semana.phase_in_week is True and semana.plan_event_in_week is True
    assert wc.adaptive_week(None, SEGUNDA) is None


def test_adaptive_week_semana_normal_nao_e_de_fase():
    """Dias comuns têm `phase_kind` None (ou a estratégia), sem washout: a semana não fica travada como "de fase"."""
    from types import SimpleNamespace as NS

    from app.domain.nutrition.phases import PhaseKind

    def estado(kinds):
        janela = tuple(NS(day=SEGUNDA + timedelta(days=i), phase_kind=k, phase_excluded=False) for i, k in enumerate(kinds))
        return NS(day=SEGUNDA + timedelta(days=6), base_kcal=None, weight=NS(slope_kg_per_day=-0.01), confidence=0.8,
                  window=janela, plan_events=())

    assert wc.adaptive_week(estado([None] * 7), SEGUNDA).phase_in_week is False  # type: ignore[arg-type]
    assert wc.adaptive_week(estado([PhaseKind.CUTTING] * 7), SEGUNDA).phase_in_week is False  # type: ignore[arg-type]
    assert wc.adaptive_week(estado([None] * 6 + [PhaseKind.REFEED]), SEGUNDA).phase_in_week is True  # type: ignore[arg-type]
    confirmada = wc.PreviousCheckin(V.SLOW.value, (wc.REASON_ADAPTIVE_AWAITING_CONFIRMATION,))
    semana = wc.adaptive_week(estado([None] * 7), SEGUNDA)  # type: ignore[arg-type]
    base = _cenario(_adaptativo("bulking"), mudanca_kg_semana=0.0)
    r = wc.evaluate_week(replace(base, adaptive=replace(semana, weekly_rate_kg=0.0), previous=confirmada))
    assert r.proposal is not None and wc.REASON_ADAPTIVE_PHASE_WEEK not in r.reasons


def test_adaptativo_proposta_mostra_metas_com_o_gasto_do_estimador():
    """Antes = meta atual do dia sem treino com o gasto do estimador; depois = a mesma meta com o parâmetro novo; o
    `delta_kcal` (gravado em `adjustment_kcal`) é a diferença das duas, longe do piso da TMB da estimativa inicial."""
    settings = _adaptativo()
    confirmada = wc.PreviousCheckin(V.SLOW.value, (wc.REASON_ADAPTIVE_AWAITING_CONFIRMATION,))
    entrada = _semana_adaptativa(settings, -0.1, anterior=confirmada, gasto=2800.0)
    r = wc.evaluate_week(entrada)
    assert r.verdict == V.SLOW and r.proposal is not None

    def meta(s, estimativa):
        contexto = DayContext(day=HOJE, energy_estimate=None if estimativa is None else replace(estimativa, day=HOJE))
        return compute_daily_target(SUJEITO, s.plan_params(), contexto).macros.kcal

    novo = wc.apply_changes(settings, r.proposal.changes).settings
    assert r.proposal.before.kcal == pytest.approx(meta(settings, _estimativa(2800.0)))
    assert r.proposal.after.kcal == pytest.approx(meta(novo, _estimativa(2800.0)))
    assert r.proposal.delta_kcal == pytest.approx(r.proposal.after.kcal - r.proposal.before.kcal)
    assert r.proposal.delta_kcal <= -wc.MIN_KCAL_STEP + 1
    assert r.proposal.before.kcal > meta(settings, None) + 300  # não é a meta da estimativa inicial (TMB × fator)


def test_adaptive_week_leva_o_gasto_do_estado_ate_as_metas_da_proposta():
    """O caminho do serviço: o estado do domingo vira a estimativa do dia sem treino (base, sem ajuste de atividade)."""
    from types import SimpleNamespace as NS

    estado = NS(
        day=SEGUNDA + timedelta(days=6), base_kcal=2800.0, adaptive_kcal=2800.0, confidence=0.9, activity_adjustment_kcal=150.0,
        to_public_dict=lambda: {"data_quality_flags": []}, weight=NS(slope_kg_per_day=-0.1 / 7), window=(), plan_events=(),
    )
    semana = wc.adaptive_week(estado, SEGUNDA)  # type: ignore[arg-type]
    assert semana.energy_estimate is not None and semana.energy_estimate.estimated_kcal == 2800.0
    confirmada = wc.PreviousCheckin(V.SLOW.value, (wc.REASON_ADAPTIVE_AWAITING_CONFIRMATION,))
    r = wc.evaluate_week(replace(_cenario(_adaptativo(), mudanca_kg_semana=0.0), adaptive=semana, previous=confirmada))
    manual = wc.evaluate_week(_semana_adaptativa(_adaptativo(), -0.1, anterior=confirmada, gasto=2800.0))
    assert r.proposal is not None and r.proposal == manual.proposal


MUSCULO_EM_QUEDA = {7: 36.0, 14: 35.6, 21: 35.2, 27: 34.9}  # ~-0,4 kg/semana (acima de 0,25 %/semana), 3 semanas
GORDURA_EM_ALTA = {7: 9.0, 14: 10.0, 21: 11.0, 27: 11.8}


def test_adaptativo_cutting_perdendo_massa_magra_nunca_aumenta_o_deficit():
    confirmada = wc.PreviousCheckin(V.SLOW.value, (wc.REASON_ADAPTIVE_AWAITING_CONFIRMATION,))
    kw = {"musculo": MUSCULO_EM_QUEDA, "gasto": 2800.0}
    lento = wc.evaluate_week(_semana_adaptativa(_adaptativo(), -0.1, anterior=confirmada, **kw))
    assert lento.verdict == V.SLOW and lento.proposal is None
    assert lento.reasons == (wc.REASON_LEAN_LOSS, wc.REASON_BIA_HOLD)
    for ritmo in (-0.56, -1.2):  # no ritmo ou rápido: alivia já, sem esperar a 2ª semana (a BIA já tem 2+ semanas)
        r = wc.evaluate_week(_semana_adaptativa(_adaptativo(), ritmo, **kw))
        assert wc.REASON_LEAN_LOSS in r.reasons and r.proposal is not None, ritmo
        assert r.proposal.delta_kcal > 0 and r.proposal.changes[wc.CHANGE_WEEKLY_RATE_SHARE] < RITMO_BASE


def test_adaptativo_bulking_ganhando_gordura_nunca_aumenta_o_superavit():
    confirmada = wc.PreviousCheckin(V.SLOW.value, (wc.REASON_ADAPTIVE_AWAITING_CONFIRMATION,))
    kw = {"gordura": GORDURA_EM_ALTA, "gasto": 2800.0, "mudanca_kg_semana": 0.3}  # o diário mostra o peso subindo
    lento = wc.evaluate_week(_semana_adaptativa(_adaptativo("bulking"), 0.0, anterior=confirmada, **kw))
    assert lento.verdict == V.SLOW and lento.proposal is None
    assert lento.reasons == (wc.REASON_FAT_GAIN, wc.REASON_BIA_HOLD)
    no_ritmo = wc.evaluate_week(_semana_adaptativa(_adaptativo("bulking", surplus_share=0.15), 0.36, **kw))
    assert no_ritmo.verdict == V.ON_TRACK and wc.REASON_FAT_GAIN in no_ritmo.reasons
    assert no_ritmo.proposal is not None and no_ritmo.proposal.delta_kcal < 0
    assert no_ritmo.proposal.changes[wc.CHANGE_SURPLUS_SHARE] < 0.15


def test_motivos_novos_tem_rotulo():
    from app.domain.nutrition import labels as lb

    for codigo in (wc.REASON_ADAPTIVE_LOW_QUALITY, wc.REASON_ADAPTIVE_PHASE_WEEK, wc.REASON_ADAPTIVE_PLAN_EVENT_WEEK,
                   wc.REASON_ADAPTIVE_AWAITING_CONFIRMATION, wc.MISSING_ADAPTIVE_RATE):
        assert lb.limitation_label(codigo) != codigo


def test_motivo_do_modo_percentual_tem_rotulo_proprio():
    from app.domain.nutrition import labels as lb

    rotulo = lb.limitation_label(wc.REASON_CALORIE_BALANCE_NO_PROPOSAL)
    assert rotulo != wc.REASON_CALORIE_BALANCE_NO_PROPOSAL and rotulo != lb.limitation_label(wc.REASON_PROPOSAL_INVALID)


def test_remontagem_das_gramas_manuais_continua_igual():
    settings = _settings(manual_targets={"protein_g": 160, "carb_g": 250, "fat_g": 70})
    assert wc._builder_args(settings)["manual_targets"] == {"protein_g": 160.0, "carb_g": 250.0, "fat_g": 70.0}


def test_checkin_preserva_o_padrao_de_fases():
    s = build_plan_settings(strategy="cutting", break_protocol="matador", refeed_weekdays=[5, 6]).settings
    aplicado = wc.apply_changes(s, {})
    assert aplicado.ok and aplicado.settings.break_protocol.value == "matador" and aplicado.settings.refeed_weekdays == (5, 6)


def test_builder_args_preserva_kcal_per_step():
    settings = build_plan_settings(strategy="cutting", tdee_mode="neat_steps", activity_level="moderate", kcal_per_step=0.0312).settings
    assert wc._builder_args(settings)["kcal_per_step"] == 0.0312
    assert wc._builder_args(_settings())["kcal_per_step"] is None


# --- NEAT (#591) ---------------------------------------------------------------------------------------------------------


def test_checkin_neat_com_passos_calcula_o_gasto_e_propoe():
    cfg = _settings("maintenance", tdee_mode="neat_steps", kcal_per_step=0.04)
    resultado = wc.evaluate_week(_cenario(cfg, mudanca_kg_semana=-0.8, passos=8000.0))
    assert resultado.summary.mean_tdee_kcal and resultado.summary.mean_tdee_kcal > 1500
    assert "neat_steps_missing" not in resultado.reasons
    assert resultado.proposal is not None


def test_checkin_neat_sem_passos_devolve_a_limitacao_sem_inventar_gasto():
    cfg = _settings("maintenance", tdee_mode="neat_steps", kcal_per_step=0.04)
    entrada = replace(_cenario(cfg, mudanca_kg_semana=-0.8, passos=8000.0), steps=None)
    _, bloqueios = wc._propose(entrada, -100.0, None)
    assert bloqueios == ("neat_steps_missing",)


@pytest.mark.parametrize(
    "vencimento, inicio, fim",
    [
        (date(2026, 12, 28), date(2026, 12, 21), date(2026, 12, 27)),  # segunda: a semana seg-dom
        (date(2026, 12, 24), date(2026, 12, 17), date(2026, 12, 23)),  # quinta: termina na véspera
        (date(2027, 1, 3), date(2026, 12, 27), date(2027, 1, 2)),  # virada de ano
    ],
)
def test_janela_do_mapa_de_calor_termina_na_vespera_do_check_in(vencimento, inicio, fim):
    dias = wc.trailing_week_dates(vencimento)
    assert (dias[0], dias[-1], len(dias)) == (inicio, fim, 7)
