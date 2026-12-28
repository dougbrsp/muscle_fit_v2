"""#623: dia de fase fixo em manutenção no equilíbrio semanal e decomposição do déficit. Fixture SINTÉTICA, com a estrutura do
caso real: 5 dias de corte e 2 de refeed, ciclo de carboidratos com 5 dias altos e 2 normais e gastos diferentes por dia."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta

import pytest

from app import nutrition_targets_service as svc
from app.domain.nutrition import energy_density
from app.domain.nutrition import plan as plan_mod
from app.domain.nutrition import weekly_balance as wb
from app.domain.nutrition import weekly_checkin as wc
from app.domain.nutrition.body_composition import resolved_fat_mass_kg
from app.domain.nutrition.daily_target import SessionFacts
from app.domain.nutrition.phases import PhaseInputs, PhaseKind, PhasePeriod
from app.domain.nutrition.subject import Reading, SubjectSeries
from app.nutrition_energy_service import WeightReading

SEG = date(2026, 3, 2)
SEMANA = [SEG + timedelta(days=i) for i in range(7)]
GASTOS = [2900.0, 2500.0, 3000.0, 2450.0, 2950.0, 2600.0, 2550.0]  # sintético
D = 400.0  # déficit diário prescrito (sintético)
REFEED = (5, 6)  # sábado e domingo
CICLO = {str(i): ("normal" if i in REFEED else "high") for i in range(7)}  # 5 altos, 2 normais


def _entradas_dominio(com_fase: bool) -> list[wb.DayInput]:
    return [
        wb.DayInput(
            d, g, g if i in REFEED else g - D, phase_fixed=com_fase and i in REFEED,
            unphased_kcal=g - D if com_fase and i in REFEED else None,
        )
        for i, (d, g) in enumerate(zip(SEMANA, GASTOS))
    ]


def test_antes_o_refeed_dilui_e_depois_fica_em_manutencao():
    antes = wb.distribute(_entradas_dominio(com_fase=False))
    depois = wb.distribute(_entradas_dominio(com_fase=True))
    # Antes: o refeed some (déficit no dia de manutenção).
    assert all(antes.days[i].kcal < GASTOS[i] - 100 for i in REFEED)
    # Depois: refeed com déficit 0 e marcado; o alvo da semana (a média) não muda.
    assert all(depois.days[i].kcal == GASTOS[i] and depois.days[i].phase_fixed for i in REFEED)
    assert abs(sum(d.kcal for d in depois.days) - sum(d.kcal for d in antes.days)) < 1
    assert depois.prescribed_weekly_deficit_kcal == 7 * D and depois.phase_discount_kcal == 2 * D
    entregue = sum(GASTOS) - sum(d.kcal for d in depois.days)
    assert abs(entregue - (7 * D - 2 * D)) <= 0.05 * (5 * D)
    corte = [GASTOS[i] - depois.days[i].kcal for i in range(7) if i not in REFEED]
    assert abs(sum(corte) / len(corte) - D) < 1  # os dias de corte cumprem o prescrito proporcional
    bloco = depois.to_dict()
    assert bloco["days"][5]["phase_fixed"] is True and bloco["phase_discount_kcal"] == round(2 * D)


def test_dia_de_fase_respeita_o_teto():
    dias = [replace(d, max_kcal=2550.0) if d.phase_fixed else d for d in _entradas_dominio(com_fase=True)]
    dist = wb.distribute(dias)
    assert dist.days[5].kcal == 2550.0 and dist.days[5].cap_applied


def _settings(**kw):
    v = plan_mod.build_plan_settings(
        strategy="cutting", tdee_mode="explicit_training", activity_level="moderate", weekly_balance=True,
        weekly_rate_share=0.005, **kw,
    )
    assert v.ok, v.errors
    return v.settings


def _entradas(com_refeed: bool):
    series = SubjectSeries(
        sex="male", birth_date=date(1990, 1, 1), height_cm=178.0, activity_level="moderate",
        weight=(WeightReading(85.0, date(2026, 2, 20), None, None),),
        bioimpedance_body_fat=(Reading(18.0, date(2026, 2, 20)),),
    )
    kcal_treino = {0: 600.0, 2: 700.0, 4: 650.0}  # gastos diferentes por dia
    sessoes = {SEMANA[i]: [SessionFacts(calories_kcal=k, duration_seconds=3600, start=datetime.combine(SEMANA[i], datetime.min.time()))]
               for i, k in kcal_treino.items()}
    fases = PhaseInputs(periods=(PhasePeriod(PhaseKind.REFEED, SEMANA[REFEED[0]], SEMANA[REFEED[-1]]),)) if com_refeed else None
    return svc.UserInputs(series=series, sessions=sessoes, balance_loaded=True, phase_inputs=fases)


def _semana(com_refeed: bool, **kw):
    entradas, settings = _entradas(com_refeed), _settings(**kw)
    return [svc.compute_day(entradas, settings, d, SEMANA[0]) for d in SEMANA], entradas, settings


def test_servico_refeed_fixo_em_manutencao_e_soma_no_prescrito_menos_desconto():
    comps, _, _ = _semana(True, cycle_days=CICLO)
    bloco = comps[0].weekly_balance
    for i in REFEED:
        kt = comps[i].target.kcal_target
        assert kt.delta_kcal == 0 and kt.kcal == comps[i].target.tdee.kcal and bloco["days"][i]["phase_fixed"]
    alvo = bloco["prescribed_weekly_deficit_kcal"] - bloco["phase_discount_kcal"]
    assert bloco["phase_discount_kcal"] > 0
    assert abs(bloco["target_weekly_deficit_kcal"] - alvo) <= 0.05 * alvo
    finais = sum(c.target.macros.kcal for c in comps)
    gastos = sum(c.target.tdee.kcal for c in comps)
    assert abs(bloco["target_weekly_deficit_kcal"] - (gastos - finais)) <= 1
    distribuido = sum(d["kcal"] for d in bloco["days"])
    assert abs(bloco["cycle_delta_kcal"] - (finais - distribuido)) <= 7
    assert bloco["configured_rate"] == 0.005 and bloco["energy_density_kcal_per_kg"] > 0
    assert 0 < bloco["effective_weekly_rate"] < 0.005  # o refeed reduz a taxa efetiva


def test_servico_semana_sem_refeed_soma_igual_ao_prescrito():
    comps, _, _ = _semana(False)
    bloco = comps[0].weekly_balance
    assert bloco["phase_discount_kcal"] == 0 and bloco["cycle_delta_kcal"] <= 7
    assert abs(bloco["target_weekly_deficit_kcal"] - bloco["prescribed_weekly_deficit_kcal"]) <= 7
    assert not any(d["phase_fixed"] for d in bloco["days"])


def test_rate_applied_segue_o_delta_redistribuido():
    comps, entradas, _ = _semana(True)
    sujeito = comps[0].subject.subject
    for i, c in enumerate(comps):
        kt = c.target.kcal_target
        if i in REFEED:
            assert kt.rate_applied is None
            continue
        esperado = energy_density.weekly_rate_share_for_daily_kcal(-kt.delta_kcal, sujeito.weight_kg, resolved_fat_mass_kg(sujeito))
        assert abs(kt.rate_applied - esperado) < 1e-9
    # os dias de corte têm deltas diferentes (distribuição pelo gasto), logo ritmos diferentes
    assert len({round(comps[i].target.kcal_target.rate_applied, 6) for i in range(5)}) > 1


def test_checkin_expoe_os_tres_deficits():
    from tests.unit.test_nutrition_weekly_checkin import _cenario
    from tests.unit.test_nutrition_weekly_checkin import _settings as settings_checkin

    resumo = wc.evaluate_week(_cenario(settings_checkin(), fator_ingestao=0.95)).summary.to_dict()
    assert resumo["prescribed_weekly_deficit_kcal"] > 0
    assert resumo["executed_weekly_deficit_kcal"] > resumo["target_weekly_deficit_kcal"] > 0  # comeu 5% abaixo da meta
    assert resumo["weekly_deficit_limitations"] == []
    poucos = wc.evaluate_week(_cenario(settings_checkin(), dias_completos=1)).summary.to_dict()
    assert poucos["executed_weekly_deficit_kcal"] is None
    assert wb.LIMIT_WEEKLY_DEFICIT_FEW_COMPLETE_DAYS in poucos["weekly_deficit_limitations"]


def test_week_deficits_sem_ritmo_marca_limitacao():
    r = wb.week_deficits(None, 80.0, 15.0, [(2500.0, 2500.0)] * 7, [(2500.0, 2400.0)] * 5, 5)
    assert r.prescribed_weekly_deficit_kcal is None and r.target_weekly_deficit_kcal == 0
    assert r.executed_weekly_deficit_kcal == 700 and r.limitations == (wb.LIMIT_WEEKLY_DEFICIT_NO_PRESCRIBED,)


def test_sem_ritmo_configurado_prescrito_e_desconto_ficam_nulos():
    dist = wb.distribute(_entradas_dominio(com_fase=True))
    assert dist.prescribed_weekly_deficit_kcal is not None
    bloco = wb.with_deficit_breakdown(dist, [d.kcal for d in dist.days], 80.0, 15.0, None).to_dict()
    assert bloco["prescribed_weekly_deficit_kcal"] is None and bloco["phase_discount_kcal"] is None
    assert bloco["configured_rate"] is None and bloco["target_weekly_deficit_kcal"] is not None


def test_rate_applied_negativo_e_superavit():
    assert energy_density.weekly_rate_share_for_daily_kcal(-300.0, 80.0, 15.0) < 0  # dia acima do gasto
    assert energy_density.weekly_rate_share_for_daily_kcal(300.0, 80.0, 15.0) > 0


def test_servico_semana_sem_fase_com_ciclo_fica_no_prescrito():
    comps, _, _ = _semana(False, cycle_days=CICLO)
    bloco = comps[0].weekly_balance
    prescrito = bloco["prescribed_weekly_deficit_kcal"]
    assert bloco["phase_discount_kcal"] == 0
    assert abs(bloco["target_weekly_deficit_kcal"] - prescrito) <= 0.05 * prescrito


# --- #695: o dia de fase soma na semana o valor em que ficou fixo -----------------------------------------------------

FASE = (0, 1)


def _semana_com_fase(gravado=None, **limite) -> wb.WeekDistribution:
    """Seg e ter em fase. `gravado` = a meta guardada dos dois (dia passado); None = dia a vir."""
    dias = [
        wb.DayInput(d, g, g if i in FASE else g - D, phase_fixed=i in FASE, unphased_kcal=g - D if i in FASE else None,
                    fixed_kcal=gravado if i in FASE else None, **(limite if i in FASE else {}))
        for i, (d, g) in enumerate(zip(SEMANA, GASTOS))
    ]
    dist = wb.distribute(dias)
    return wb.with_deficit_breakdown(dist, [d.kcal for d in dist.days], 85.0, 15.0, 0.005)


def _livres(dist):
    return [d.kcal for d in dist.days if not d.phase_fixed]


def _coerente(dist):
    assert abs(sum(d.kcal for d in dist.days) - dist.weekly_target_kcal) < 1
    esperado = dist.prescribed_weekly_deficit_kcal - dist.phase_discount_kcal - dist.cycle_delta_kcal
    assert dist.target_weekly_deficit_kcal == pytest.approx(esperado, abs=1)


@pytest.mark.parametrize("gravado", [3400.0, 2100.0])  # previsto maior e menor que o real
def test_fase_passada_nao_passa_aos_livres_a_diferenca_do_previsto(gravado):
    confirmado, dist = _semana_com_fase(), _semana_com_fase(gravado)
    assert _livres(dist) == _livres(confirmado) and [dist.days[i].kcal for i in FASE] == [gravado, gravado]
    _coerente(dist)


@pytest.mark.parametrize("limite, valor", [({"max_kcal": 2400.0}, 2400.0), ({"min_kcal": 3100.0}, 3100.0)])
def test_fase_cortada_por_piso_ou_teto_soma_o_valor_cortado(limite, valor):
    cortado, gravado = _semana_com_fase(**limite), _semana_com_fase(valor, **limite)
    assert [cortado.days[i].kcal for i in FASE] == [valor, valor]
    assert _livres(cortado) == _livres(_semana_com_fase()) == _livres(gravado)
    _coerente(cortado)
    _coerente(gravado)
