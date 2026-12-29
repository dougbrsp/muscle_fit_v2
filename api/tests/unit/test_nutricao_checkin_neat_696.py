"""#696: no plano por passos o check-in calcula o ajuste sobre o gasto da semana e só propõe quando o desvio do ritmo
passa da margem de erro do peso. Dados sintéticos."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest

from app import nutrition_checkins as ck_mod
from app.domain.nutrition import labels
from app.domain.nutrition import weekly_checkin as wc
from app.domain.nutrition.daily_target import DayContext, compute_daily_target
from app.domain.nutrition.macros import Macros
from app.domain.nutrition.neat import StepsInput
from app.domain.nutrition.strategy import CUT_WEEKLY_RATE_SHARE_RANGE, Strategy
from app.domain.nutrition.weekly_budget import target_macros
from tests.unit.test_nutrition_checkins_routes import _client, _publicar, _semana_completa, db  # noqa: F401 (fixture)
from tests.unit.test_nutrition_weekly_checkin import SUJEITO, V, _adaptativo, _cenario, _settings

# Ruído de balança determinístico (kg), somado à reta do cenário.
RUIDO = (0.5, -0.4, 0.3, -0.6, 0.2, 0.4, -0.3)


def _ruido(entradas: wc.CheckinInputs, escala: float = 1.0) -> wc.CheckinInputs:
    dias = tuple(
        d if d.weight_kg is None else replace(d, weight_kg=d.weight_kg + escala * RUIDO[i % len(RUIDO)])
        for i, d in enumerate(entradas.days)
    )
    return replace(entradas, days=dias)


def _arredonda(valor: Any) -> Any:
    if isinstance(valor, float):
        return round(valor, 6) + 0.0
    if isinstance(valor, dict):
        return {k: _arredonda(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [_arredonda(v) for v in valor]
    return valor


def _digest(resultado: wc.CheckinResult) -> str:
    texto = json.dumps(_arredonda(resultado.to_dict()), sort_keys=True, default=str)
    return hashlib.sha256(texto.encode()).hexdigest()[:16]


# --- outros modos: idênticos ao de antes da mudança ----------------------------------------------------------------------

GRAMAS = {"protein_g": 190.0, "carb_g": 240.0, "fat_g": 70.0}
CICLO = {"0": "high", "2": "high", "4": "high"}
PERCENTUAL = {"calorie_balance": {"share": 0.10, "fat_g_per_kg": 0.8}}
OUTROS_MODOS = {
    "classico": lambda: _settings(),
    "classico_ciclo": lambda: _settings(cycle_days=CICLO),
    "bioimpedancia": lambda: _settings(),
    "equilibrio": lambda: _settings(tdee_mode="explicit_training", weekly_balance=True),
    "automatico": lambda: _settings(tdee_mode="auto_intervals"),
    "percentual": lambda: _settings(protein_g_per_kg=2.0, manual_targets=PERCENTUAL),
    "gramas": lambda: _settings(manual_targets=GRAMAS, manual_training_mode="fixed"),
    "manutencao": lambda: _settings("maintenance"),
    "bulking": lambda: _settings("bulking"),
}


MASSA_MAGRA_CAINDO = {i: 36.0 - 0.03 * i for i in range(wc.BODY_WINDOW_DAYS)}
CENARIO_EXTRA = {"bioimpedancia": {"musculo": MASSA_MAGRA_CAINDO}}


def _retrato_outros_modos() -> dict[str, str]:
    saida = {}
    for nome, montar in OUTROS_MODOS.items():
        for mudanca in (-1.1, -0.1, 0.6):
            for escala in (0.0, 1.0):
                extra = CENARIO_EXTRA.get(nome, {})
                entradas = _ruido(_cenario(montar(), mudanca_kg_semana=mudanca, **extra), escala)
                saida[f"{nome}|{mudanca}|{escala}"] = _digest(wc.evaluate_week(entradas))
    for mudanca in (-1.1, -0.1):
        entradas = _cenario(_adaptativo(), mudanca_kg_semana=mudanca)
        saida[f"adaptativo|{mudanca}"] = _digest(wc.evaluate_week(entradas))
    return saida


# gerado com o código da `origin/develop` anterior à #696 (sha256 do `to_dict` completo, floats a 6 casas)
DOURADO = {
    "classico|-1.1|0.0": "807ef1bea7379126",
    "classico|-1.1|1.0": "446ed86d65b6c489",
    "classico|-0.1|0.0": "ef03e72a142df5e8",
    "classico|-0.1|1.0": "e1d20c897d7fda03",
    "classico|0.6|0.0": "afc6e471a30bb5d0",
    "classico|0.6|1.0": "2ffdb39c295515a7",
    "classico_ciclo|-1.1|0.0": "dbc5b948345386fa",
    "classico_ciclo|-1.1|1.0": "1521cfdcf395d581",
    "classico_ciclo|-0.1|0.0": "ed7e02259c4cae65",
    "classico_ciclo|-0.1|1.0": "6bab60438d7d4f94",
    "classico_ciclo|0.6|0.0": "85f7d6b88202c0c8",
    "classico_ciclo|0.6|1.0": "4bae2579476a50f2",
    "bioimpedancia|-1.1|0.0": "33035e58cd94789c",
    "bioimpedancia|-1.1|1.0": "d14fcbd6f2903d68",
    "bioimpedancia|-0.1|0.0": "bedbc0c0ed3e662c",
    "bioimpedancia|-0.1|1.0": "0156eb2be3637051",
    "bioimpedancia|0.6|0.0": "a306b1563ad2051a",
    "bioimpedancia|0.6|1.0": "f40df14d84ce9d20",
    "equilibrio|-1.1|0.0": "807ef1bea7379126",
    "equilibrio|-1.1|1.0": "446ed86d65b6c489",
    "equilibrio|-0.1|0.0": "ef03e72a142df5e8",
    "equilibrio|-0.1|1.0": "e1d20c897d7fda03",
    "equilibrio|0.6|0.0": "afc6e471a30bb5d0",
    "equilibrio|0.6|1.0": "2ffdb39c295515a7",
    "automatico|-1.1|0.0": "0c940ad0237839ad",
    "automatico|-1.1|1.0": "4166aed47b29e749",
    "automatico|-0.1|0.0": "23338959c7289dea",
    "automatico|-0.1|1.0": "91785ca513076a3c",
    "automatico|0.6|0.0": "13b11403c6d1c154",
    "automatico|0.6|1.0": "33cf90903805b36c",
    "percentual|-1.1|0.0": "c5d37ab4e89e2b0e",
    "percentual|-1.1|1.0": "f5732d5a9d46e80a",
    "percentual|-0.1|0.0": "2cc79cb86d15ef19",
    "percentual|-0.1|1.0": "2f2d838436a7d89d",
    "percentual|0.6|0.0": "3e8fcc2259fe8eeb",
    "percentual|0.6|1.0": "194667fd6a365001",
    "gramas|-1.1|0.0": "3a8d59402d210849",
    "gramas|-1.1|1.0": "83e389f5d03790db",
    "gramas|-0.1|0.0": "65554e596cd23421",
    "gramas|-0.1|1.0": "0dbb799170e31e1f",
    "gramas|0.6|0.0": "aa03c1db1499054a",
    "gramas|0.6|1.0": "67b27cbe89d972c7",
    "manutencao|-1.1|0.0": "6359fb6e9e5a959f",
    "manutencao|-1.1|1.0": "0b9db8ee8f021d10",
    "manutencao|-0.1|0.0": "a7fdc0be04025e45",
    "manutencao|-0.1|1.0": "5c92f019837a3b51",
    "manutencao|0.6|0.0": "d2847e660c96c797",
    "manutencao|0.6|1.0": "4db978886abe81d5",
    "bulking|-1.1|0.0": "8c644878b2769f29",
    "bulking|-1.1|1.0": "c958c7fb81efde8e",
    "bulking|-0.1|0.0": "d68b6f481054956c",
    "bulking|-0.1|1.0": "0ce947910d3a54d8",
    "bulking|0.6|0.0": "3f2c107f33bb15c3",
    "bulking|0.6|1.0": "f96b8a9ef3e08e58",
    "adaptativo|-1.1": "14dae0c1052f0ec0",
    "adaptativo|-0.1": "8c03083c9b6a8517",
}


def test_outros_modos_dao_o_mesmo_resultado_de_antes():
    assert _retrato_outros_modos() == DOURADO


# --- plano por passos ----------------------------------------------------------------------------------------------------

PASSOS = 8000.0
SEMANA_MISTA = (2900.0, 2500.0, 2900.0, 2500.0, 2900.0, 2200.0, 2100.0)  # os dois últimos batem no piso de TMB
SEMANA_NO_PISO = (3000.0, 3000.0, 3000.0, 2100.0, 2100.0, 2100.0, 2100.0)
RITMO = 0.0055
RITMO_ALIVIO = 0.007  # de 0,55% até o mínimo da faixa (0,5%) o alívio deste sujeito fica abaixo de 50 kcal/dia


def _neat(strategy: str = "cutting", **extra: Any):
    if strategy == "cutting":
        extra.setdefault("weekly_rate_share", RITMO)
        extra.setdefault("manual_targets", {"fat_g_per_kg": 0.8})
        extra.setdefault("protein_g_per_kg", 2.0)
        extra.setdefault("cycle_days", CICLO)
    return _settings(strategy, tdee_mode="neat_steps", kcal_per_step=0.04, weekly_balance=True, **extra)


def _meta(settings, dia, gasto):
    contexto = DayContext(day=dia, steps=StepsInput(PASSOS, "avg7", None), tdee_override_kcal=gasto)
    return compute_daily_target(SUJEITO, settings.plan_params(), contexto).macros


def _entradas(settings, *, mudanca: float, gastos=SEMANA_MISTA, ruido: float = 0.15, **cenario) -> wc.CheckinInputs:
    """A semana avaliada com um gasto gravado por dia e a ingestão igual à meta dele (vezes `fator_ingestao`)."""
    fator = cenario.pop("fator_ingestao", 1.0)
    base = _cenario(settings, mudanca_kg_semana=mudanca, passos=PASSOS, **cenario)
    semana = []
    for dia, gasto in zip(base.week_days, gastos):
        m = _meta(settings, dia.local_date, gasto)
        semana.append(replace(
            dia, tdee_kcal=gasto, target=target_macros(m.kcal, m.protein_g, m.carb_g, m.fat_g),
            intake=Macros(kcal=m.kcal * fator, protein_g=m.protein_g, carb_g=m.carb_g, fat_g=m.fat_g),
        ))
    return _ruido(replace(base, days=base.days[:-7] + tuple(semana)), ruido)


def _media(settings, entradas, gastos, campo="kcal"):
    return sum(getattr(_meta(settings, d.local_date, g), campo) for d, g in zip(entradas.week_days, gastos)) / 7


@pytest.mark.parametrize("ritmo, mudanca, veredito, sinal", [(RITMO, -0.1, V.SLOW, -1), (RITMO_ALIVIO, -1.2, V.FAST, 1)])
def test_propoe_sobre_o_gasto_da_semana_nos_dois_sentidos(ritmo, mudanca, veredito, sinal):
    s = _neat(weekly_rate_share=ritmo)
    entradas = _entradas(s, mudanca=mudanca)
    r = wc.evaluate_week(entradas)
    assert r.verdict == veredito and r.reasons == () and r.proposal is not None
    p = r.proposal
    assert p.scope == wc.SCOPE_WEEK_AVERAGE and p.delta_kcal * sinal >= wc.MIN_KCAL_STEP
    assert (p.changes[wc.CHANGE_WEEKLY_RATE_SHARE] - ritmo) * sinal < 0
    novo = wc.apply_changes(s, p.changes).settings
    assert p.before.kcal == pytest.approx(_media(s, entradas, SEMANA_MISTA))
    assert p.after.kcal == pytest.approx(_media(novo, entradas, SEMANA_MISTA))
    assert p.delta_kcal == pytest.approx(p.after.kcal - p.before.kcal)
    assert p.before.fat_g == pytest.approx(0.8 * 80.0) == p.after.fat_g
    assert novo.weekly_balance is True  # o aceite não desliga o equilíbrio semanal


def test_ritmo_no_minimo_da_faixa_e_pedido_de_menos_corte_fica_no_limite():
    s = _neat(weekly_rate_share=CUT_WEEKLY_RATE_SHARE_RANGE[0])
    r = wc.evaluate_week(_entradas(s, mudanca=-1.2))
    assert r.verdict == V.FAST and r.proposal is None and r.reasons == (wc.REASON_AT_STRATEGY_LIMIT,)


def test_alivio_que_a_faixa_nao_deixa_chegar_ao_minimo_fica_no_limite():
    r = wc.evaluate_week(_entradas(_neat(), mudanca=-1.2))  # 0,55% -> 0,5% rende menos que `MIN_KCAL_STEP`
    assert r.proposal is None and r.reasons == (wc.REASON_AT_STRATEGY_LIMIT,)


def test_semana_com_dias_no_piso_informa_o_efeito_medio_menor_que_o_pedido():
    r = wc.evaluate_week(_entradas(_neat(), mudanca=0.6))  # os dois últimos dias já estão no piso
    pedido = wc.MAX_KCAL_STEP_SHARE * r.summary.mean_tdee_kcal  # o passo máximo: a diferença é grande
    assert r.proposal is not None
    assert -pedido + 10 < r.proposal.delta_kcal <= -wc.MIN_KCAL_STEP


def test_efeito_medio_abaixo_do_minimo_por_causa_dos_pisos_diz_que_e_pequeno():
    r = wc.evaluate_week(_entradas(_neat(), mudanca=0.6, gastos=SEMANA_NO_PISO))  # só 3 dos 7 dias saem do lugar
    assert r.verdict == V.SLOW and r.proposal is None and r.reasons == (wc.REASON_ADJUSTMENT_BELOW_MIN,)


@pytest.mark.parametrize(
    "cenario",
    [{"ruido": 3.0}, {"ruido": 0.0, "pesagens_cada": 4}, {"ruido": 3.0, "fator_ingestao": 1.3}],
    ids=["ruidoso", "poucas_pesagens", "ruidoso_sem_aderencia"],
)
def test_desvio_dentro_da_margem_e_inconclusivo_so_com_o_motivo_da_margem(cenario):
    r = wc.evaluate_week(_entradas(_neat(), mudanca=-1.2, **cenario))
    assert r.verdict == V.INCONCLUSIVE and r.proposal is None and r.missing == ()
    assert r.reasons == (wc.REASON_WITHIN_WEIGHT_MARGIN,)


def test_margem_nao_muda_o_que_ja_esta_no_ritmo():
    s = _neat()
    esperado = wc.evaluate_week(_entradas(s, mudanca=0.0, ruido=0.0)).summary.expected_weekly_change_kg
    r = wc.evaluate_week(_entradas(s, mudanca=esperado, ruido=0.0, pesagens_cada=4))
    assert r.verdict == V.ON_TRACK and r.reasons == ()


def test_bioimpedancia_alivia_mesmo_com_o_ritmo_dentro_da_margem():
    s = _neat(weekly_rate_share=0.008)  # o alívio da bioimpedância é meio passo: precisa de mais folga na faixa
    r = wc.evaluate_week(_entradas(s, mudanca=-1.2, ruido=3.0, musculo=MASSA_MAGRA_CAINDO))
    assert r.verdict == V.INCONCLUSIVE and r.reasons == (wc.REASON_LEAN_LOSS,)  # com proposta, sem "metas mantidas"
    assert r.proposal is not None and r.proposal.delta_kcal > 0
    assert r.proposal.changes[wc.CHANGE_WEEKLY_RATE_SHARE] < 0.008


def test_bioimpedancia_com_peso_lento_dentro_da_margem_segue_segurando():
    r = wc.evaluate_week(_entradas(_neat(), mudanca=0.3, ruido=3.0, musculo=MASSA_MAGRA_CAINDO))
    assert r.verdict == V.INCONCLUSIVE and r.proposal is None
    assert r.reasons == (wc.REASON_WITHIN_WEIGHT_MARGIN, wc.REASON_LEAN_LOSS, wc.REASON_BIA_HOLD)


@pytest.mark.parametrize(
    "fator, motivo",
    [(1.3, wc.REASON_ADHERENCE_OFF), (1.0, wc.REASON_AT_STRATEGY_LIMIT)],
    ids=["aderencia_fora", "no_limite"],
)
def test_alivio_sem_proposta_dentro_da_margem_leva_o_motivo_da_margem_primeiro(fator, motivo):
    r = wc.evaluate_week(_entradas(_neat(), mudanca=-1.2, ruido=3.0, musculo=MASSA_MAGRA_CAINDO, fator_ingestao=fator))
    assert r.verdict == V.INCONCLUSIVE and r.proposal is None
    assert r.reasons == (wc.REASON_WITHIN_WEIGHT_MARGIN, wc.REASON_LEAN_LOSS, motivo)


@pytest.mark.parametrize(
    "mudanca, ruido, veredito, motivos",
    [
        (-0.1, 0.0, V.SLOW, (wc.REASON_STRATEGY_CHANGED_IN_WEEK,)),
        (-1.2, 3.0, V.INCONCLUSIVE, (wc.REASON_WITHIN_WEIGHT_MARGIN, wc.REASON_STRATEGY_CHANGED_IN_WEEK)),
    ],
    ids=["fora_da_margem", "dentro_da_margem"],
)
def test_semana_com_troca_de_estrategia_tambem_passa_pela_margem(mudanca, ruido, veredito, motivos):
    entradas = _entradas(_neat(), mudanca=mudanca, ruido=ruido)
    dias = entradas.days[:-7] + (replace(entradas.days[-7], strategy=Strategy.MAINTENANCE),) + entradas.days[-6:]
    r = wc.evaluate_week(replace(entradas, days=dias))
    assert r.verdict == veredito and r.reasons == motivos and r.proposal is None


def test_gasto_gravado_dos_dias_de_refeed_entra_na_media():
    s = _neat(refeed_weekdays=[5, 6])
    gastos = (2900.0,) * 5 + (3600.0, 3600.0)
    entradas = _entradas(s, mudanca=-0.1, gastos=gastos)
    proposta = wc.evaluate_week(entradas).proposal
    assert wc._week_spend(s, entradas) == gastos
    assert proposta.before.kcal == pytest.approx(_media(s, entradas, gastos))
    assert proposta.before.kcal > _media(s, entradas, (2900.0,) * 7) + 100


@pytest.mark.parametrize(
    "strategy, mudanca, campo, veredito, sinal",
    [
        ("maintenance", -0.8, wc.CHANGE_MAINTENANCE_KCAL_ADJUST, V.BELOW_BAND, 1),
        ("maintenance", 0.8, wc.CHANGE_MAINTENANCE_KCAL_ADJUST, V.ABOVE_BAND, -1),
        ("bulking", -0.1, wc.CHANGE_SURPLUS_SHARE, V.SLOW, 1),
    ],
)
def test_manutencao_e_bulking_usam_o_gasto_da_semana(strategy, mudanca, campo, veredito, sinal):
    r = wc.evaluate_week(_entradas(_neat(strategy), mudanca=mudanca))
    assert r.verdict == veredito and r.proposal is not None and campo in r.proposal.changes
    assert r.proposal.scope == wc.SCOPE_WEEK_AVERAGE and r.proposal.delta_kcal * sinal > 0


def test_percentual_no_neat_converte_no_gasto_da_semana():
    s = _neat(manual_targets=PERCENTUAL, cycle_days=None, weekly_rate_share=None)
    entradas = _entradas(s, mudanca=0.6)  # diferença grande: passo máximo
    r = wc.evaluate_week(entradas)
    assert r.proposal is not None and r.proposal.delta_kcal < 0
    passo = wc.MAX_KCAL_STEP_SHARE * r.summary.mean_tdee_kcal
    bmr_kcal = wc.bmr_mod.bmr(entradas.subject, s.bmr_formula, entradas.ffm_age_days).kcal
    sem_treino = wc._base_tdee(s, entradas, bmr_kcal).kcal
    assert abs(passo / sem_treino - passo / (sum(SEMANA_MISTA) / 7)) > 0.001  # a base antiga daria outra fração
    assert r.proposal.changes[wc.CHANGE_BALANCE_SHARE] == pytest.approx(0.10 + passo / (sum(SEMANA_MISTA) / 7), abs=1e-4)


def test_dia_sem_gasto_usa_a_media_dos_demais_e_sem_nenhum_vale_o_dia_sem_treino():
    entradas = _entradas(_neat(), mudanca=-0.1)
    sem = lambda n: replace(entradas, days=entradas.days[:-n] + tuple(replace(d, tdee_kcal=None) for d in entradas.days[-n:]))
    um = wc.evaluate_week(sem(1))
    assert um.proposal is not None and um.proposal.scope == wc.SCOPE_WEEK_AVERAGE
    assert wc._week_spend(entradas.settings, sem(1))[-1] == pytest.approx(sum(SEMANA_MISTA[:6]) / 6)
    assert wc._week_spend(entradas.settings, sem(7)) == ()


def test_sem_passos_continua_sem_gasto_inventado():
    r = wc.evaluate_week(replace(_entradas(_neat(), mudanca=-0.1), steps=None))
    assert r.proposal is None and r.reasons == ("neat_steps_missing",)


def test_gramas_manuais_no_neat_passam_pela_margem_e_seguem_pelo_dia_sem_treino():
    s = _neat(manual_targets=GRAMAS, manual_training_mode="fixed", protein_g_per_kg=None, cycle_days=None)
    assert wc._week_spend(s, _cenario(s, passos=PASSOS)) == ()
    r = wc.evaluate_week(_entradas(s, mudanca=-1.2, ruido=3.0))
    assert r.verdict == V.INCONCLUSIVE and r.reasons == (wc.REASON_WITHIN_WEIGHT_MARGIN,)


# --- ordem do motivo, aceite e tamanho do efeito ---------------------------------------------------------------------------


def test_motivo_da_margem_vem_antes_do_da_bioimpedancia_curta():
    musculo = {i: 36.0 for i in range(wc.BODY_WINDOW_DAYS - 7, wc.BODY_WINDOW_DAYS)}
    r = wc.evaluate_week(_entradas(_neat(), mudanca=-1.2, ruido=3.0, musculo=musculo))
    assert r.reasons == (wc.REASON_WITHIN_WEIGHT_MARGIN, wc.REASON_BIA_SHORT_TREND)


@pytest.mark.parametrize("ligado", [True, False])
def test_aceite_preserva_o_equilibrio_semanal(ligado):
    s = replace(_neat(), weekly_balance=ligado, weekly_balance_floor_kcal=1900, weekly_balance_cap_kcal=3200)
    proposta = wc.evaluate_week(_entradas(s, mudanca=-0.1)).proposal
    novo = wc.apply_changes(s, proposta.changes).settings
    assert novo.weekly_balance is ligado
    # desligado, o plano não grava piso nem teto
    assert (novo.weekly_balance_floor_kcal, novo.weekly_balance_cap_kcal) == ((1900, 3200) if ligado else (None, None))


SEMANA_SEM_PISO = (2900.0,) * 7


@pytest.mark.parametrize("gastos", [SEMANA_SEM_PISO, SEMANA_MISTA, SEMANA_NO_PISO], ids=["gasto_alto", "mista", "gasto_baixo"])
@pytest.mark.parametrize("ritmo", [0.005, 0.0055, 0.007, 0.008, 0.01])
@pytest.mark.parametrize("percentual", [False, True], ids=["ritmo", "percentual"])
def test_efeito_tem_o_sinal_do_pedido_e_nao_passa_dele(gastos, ritmo, percentual):
    s = _neat(weekly_rate_share=ritmo)
    if percentual:
        s = _neat(manual_targets={"calorie_balance": {"share": ritmo * 20, "fat_g_per_kg": 0.8}}, cycle_days=None,
                  weekly_rate_share=None)
    entradas = _entradas(s, mudanca=0.0, gastos=gastos)
    massa_gorda = wc.resolved_fat_mass_kg(entradas.subject)
    meio_passo = 0.5 * 10 ** -wc.RATE_DECIMALS
    folga = (
        meio_passo * sum(gastos) / 7 if percentual
        else wc.daily_kcal_for_weekly_rate(meio_passo * entradas.subject.weight_kg, massa_gorda)
    )
    propostas = 0
    for pedido in (-300.0, -200.0, -100.0, -60.0, 60.0, 100.0, 200.0, 300.0):
        proposta, _ = wc._propose(entradas, pedido)
        if proposta is None:
            continue
        propostas += 1
        sinal = 1 if pedido > 0 else -1
        assert wc.MIN_KCAL_STEP <= proposta.delta_kcal * sinal <= abs(pedido) + folga, pedido
    # gasto baixo a 0,55%: os pisos deixam todo efeito abaixo do mínimo
    assert propostas or (gastos is SEMANA_NO_PISO and ritmo == 0.0055 and not percentual)


# --- serviço ------------------------------------------------------------------------------------------------------------


@pytest.mark.usefixtures("permissoes_por_papel")
def test_rota_grava_a_proposta_da_media_da_semana_com_o_rotulo(db, monkeypatch):  # noqa: F811
    _publicar(db)
    _semana_completa(db)
    monkeypatch.setattr(ck_mod, "_build_inputs", lambda *a, **kw: _entradas(_neat(), mudanca=-0.1))
    corpo = _client().get("/nutrition/checkin")
    assert corpo.status_code == 200, corpo.text
    proposta = corpo.json()["checkin"]["proposal"]
    assert proposta["scope"] == wc.SCOPE_WEEK_AVERAGE and proposta["scope_label"] == "Média da semana"


@pytest.mark.usefixtures("permissoes_por_papel")
@pytest.mark.parametrize("modo", ["explicit_training", "neat_steps"])
def test_aceite_pela_rota_publica_o_plano_com_o_equilibrio_semanal(db, monkeypatch, modo):  # noqa: F811
    # O gasto variável lê o Modelo (conexão própria) e a tabelas de passos e de dispensa, que o fake não cobre: sem nenhum deles.
    monkeypatch.setattr(
        "app.nutrition_targets_service.load_steps_by_day",
        lambda cur, uid, de, ate: {de + timedelta(days=i): int(PASSOS) for i in range((ate - de).days + 1)},
    )
    monkeypatch.setattr("app.nutrition_targets_service.has_cardio_forecast_dismissals_table", lambda cur: False)
    monkeypatch.setattr("app.template_assignments.resolve_active_template_id", lambda user_id: None)
    equilibrio = {"weekly_balance": 1, "weekly_balance_floor_kcal": 1900, "weekly_balance_cap_kcal": 3200}
    plano = _publicar(db, activity_level="moderate", **equilibrio)
    _semana_completa(db)
    if modo == "neat_steps":  # o fake não tem passos: metas semeadas antes da troca de modo e a semana vem sintética
        db.plans[plano].update(training_kcal_mode=modo, kcal_per_step=0.04)
        monkeypatch.setattr(ck_mod, "_build_inputs", lambda cur, aluno, plano, s, *a: _entradas(s, mudanca=-0.1, gastos=SEMANA_SEM_PISO))
    ck = _client().get("/nutrition/checkin").json()["checkin"]
    assert ck["proposal"] is not None, ck
    resposta = _client().post(f"/nutrition/checkins/{ck['id']}/accept")
    assert resposta.status_code == 200, resposta.text
    novo = db.plans[resposta.json()["plan"]["id"]]
    assert {campo: novo.get(campo) for campo in equilibrio} == equilibrio


def test_texto_do_motivo_da_margem_cita_a_janela():
    texto = labels.limitation_items([wc.REASON_WITHIN_WEIGHT_MARGIN])[0]["label"]
    assert str(wc.WEIGHT_WINDOW_DAYS) in texto and "margem de erro" in texto
