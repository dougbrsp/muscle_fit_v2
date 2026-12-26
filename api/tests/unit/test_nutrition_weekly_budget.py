"""Semana de nutrição (dono `app/domain/nutrition/weekly_budget.py`, D-H/E3):
semana na segunda, orçamento = soma das metas, banco ≤ 10% do alvo diário e
≤ 5% do semanal, aderência com tolerância de 5% nas kcal e proteína ≥ 90%."""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest

from app.domain.nutrition import carb_cycling as cc
from app.domain.nutrition import labels
from app.domain.nutrition import macros as mc
from app.domain.nutrition import meal_math as mm
from app.domain.nutrition import strategy as st
from app.domain.nutrition import weekly_budget as wb

SEGUNDA = date(2026, 10, 12)
ALVO_KCAL = 2000.0
ALVO_PROTEINA = 150.0


def _meta(kcal: float = ALVO_KCAL, proteina: float = ALVO_PROTEINA) -> mc.MacroTargets:
    return mc.MacroTargets(
        kcal=kcal,
        protein_g=proteina,
        carb_g=200.0,
        fat_g=60.0,
        fiber_g=28.0,
        protein_basis=st.ProteinBasis.BODY_WEIGHT,
        protein_basis_kg=75.0,
        protein_g_per_kg=2.0,
    )


def _ingestao(kcal: float, proteina: float = ALVO_PROTEINA) -> mc.Macros:
    return mc.Macros(kcal=kcal, protein_g=proteina, carb_g=200.0, fat_g=60.0)


def test_constantes():
    assert wb.WEEK_STARTS_ON_WEEKDAY == 0
    assert wb.MAX_DAILY_CARRYOVER_SHARE == 0.10 and wb.MAX_WEEKLY_BANK_SHARE == 0.05
    assert wb.ADHERENCE_KCAL_TOLERANCE_SHARE == 0.05 and wb.ADHERENCE_PROTEIN_MIN_SHARE == 0.90
    assert wb.MIN_LOGGED_DAYS_FOR_WEEK == 5


@pytest.mark.parametrize("deslocamento", range(7))
def test_semana_comeca_na_segunda(deslocamento):
    dia = SEGUNDA + timedelta(days=deslocamento)
    assert wb.week_start(dia) == SEGUNDA
    assert wb.week_days(dia) == tuple(SEGUNDA + timedelta(days=i) for i in range(7))


def test_domingo_pertence_a_semana_anterior():
    assert wb.week_start(SEGUNDA - timedelta(days=1)) == SEGUNDA - timedelta(days=7)


def test_orcamento_semanal_e_soma_das_metas():
    orcamento = wb.weekly_budget([_meta()] * 7)
    assert orcamento.kcal == pytest.approx(7 * ALVO_KCAL) and orcamento.protein_g == pytest.approx(7 * ALVO_PROTEINA)
    assert orcamento.days_with_target == 7 and orcamento.limitations == ()
    json.dumps(orcamento.to_dict())


def test_orcamento_ignora_dia_sem_meta_calculavel():
    vazio = mc.macro_split(None, st.StrategyParams.defaults_for(st.Strategy.MAINTENANCE), 75.0)
    orcamento = wb.weekly_budget([_meta(), None, vazio, _meta(2200.0)])
    assert orcamento.days_with_target == 2 and orcamento.kcal == pytest.approx(4200.0)
    nada = wb.weekly_budget([None, vazio])
    assert nada.kcal is None and nada.limitations == (wb.LIMIT_NO_TARGETS,)


def test_orcamento_do_ciclo_de_carbo_e_sete_vezes_o_alvo():
    alvo = mc.macro_split(2600.0, st.StrategyParams.defaults_for(st.Strategy.BULKING), 80.0)
    semana = cc.distribute_week(alvo, cc.day_kinds_for_week((True, False, True, False, True, False, False)), 80.0)
    orcamento = wb.weekly_budget(semana.days)
    assert orcamento.kcal == pytest.approx(7 * alvo.kcal)
    assert orcamento.carb_g == pytest.approx(7 * alvo.carb_g)
    assert orcamento.protein_g == pytest.approx(7 * alvo.protein_g)


ALVOS = [ALVO_KCAL] * 7  # teto diário 200 kcal (10%), teto semanal 700 kcal (5% de 14.000)


@pytest.mark.parametrize(
    ("alvos", "ingestoes", "saldo", "transferencia", "clamps"),
    [
        (ALVOS, [ALVO_KCAL] * 7, 0.0, 0.0, ()),
        (ALVOS, [1900.0] + [ALVO_KCAL] * 6, 100.0, 100.0, ()),
        (ALVOS, [1800.0] + [None] * 6, 200.0, 200.0, ()),  # exatamente no teto diário
        (ALVOS, [1900.0] * 3 + [None] * 4, 300.0, 200.0, (wb.CLAMP_DAILY_CARRYOVER,)),
        (ALVOS, [1850.0] * 7, 1050.0, 200.0, (wb.CLAMP_WEEKLY_BANK, wb.CLAMP_DAILY_CARRYOVER)),
        (ALVOS, [2100.0] * 3 + [None] * 4, -300.0, -200.0, (wb.CLAMP_DAILY_CARRYOVER,)),  # comeu a mais
        # Um dia com meta só: o teto semanal (5% de 2.000 = 100) prende antes do diário (200).
        ([ALVO_KCAL] + [None] * 6, [1700.0] + [None] * 6, 300.0, 100.0, (wb.CLAMP_WEEKLY_BANK,)),
    ],
)
def test_banco_limitado_a_10_por_cento_do_dia_e_5_por_cento_da_semana(alvos, ingestoes, saldo, transferencia, clamps):
    banco = wb.bank_state(alvos, ingestoes)
    validos = [a for a in alvos if a is not None]
    assert banco.max_daily_carryover_kcal == pytest.approx(wb.MAX_DAILY_CARRYOVER_SHARE * sum(validos) / len(validos))
    assert banco.max_weekly_bank_kcal == pytest.approx(wb.MAX_WEEKLY_BANK_SHARE * sum(validos))
    assert banco.balance_kcal == pytest.approx(saldo)
    assert banco.carryover_kcal == pytest.approx(transferencia)
    assert banco.clamped_by == clamps
    assert abs(banco.carryover_kcal) <= banco.max_daily_carryover_kcal + 1e-9
    assert abs(banco.carryover_kcal) <= banco.max_weekly_bank_kcal + 1e-9
    json.dumps(banco.to_dict())


def test_banco_sem_metas_ou_sem_registro():
    sem_meta = wb.bank_state([None] * 7, [1800.0] * 7)
    assert sem_meta.balance_kcal is None and sem_meta.limitations == (wb.LIMIT_NO_TARGETS,)
    sem_registro = wb.bank_state(ALVOS, [None] * 7)
    assert sem_registro.balance_kcal is None and sem_registro.logged_days == 0
    assert sem_registro.limitations == (wb.LIMIT_NO_LOGGED_DAYS,)
    assert sem_registro.max_daily_carryover_kcal == pytest.approx(200.0)


@pytest.mark.parametrize(
    ("kcal_dia", "dentro"),
    [
        (ALVO_KCAL, True),
        (2100.0, True),  # +5% exatos (a razão em float é 1,0500000000000000444)
        (2101.0, False),
        (1900.0, True),  # −5% exatos
        (1899.0, False),
    ],
)
def test_aderencia_kcal_com_tolerancia_de_5_por_cento(kcal_dia, dentro):
    aderencia = wb.weekly_adherence([_meta()] * 7, [_ingestao(kcal_dia)] * 7)
    assert aderencia.kcal_share == pytest.approx(kcal_dia / ALVO_KCAL)
    assert aderencia.kcal_within_tolerance is dentro


@pytest.mark.parametrize(("proteina_dia", "ok"), [(150.0, True), (135.0, True), (134.9, False), (200.0, True)])
def test_aderencia_proteina_minimo_90_por_cento(proteina_dia, ok):
    aderencia = wb.weekly_adherence([_meta()] * 7, [_ingestao(ALVO_KCAL, proteina_dia)] * 7)
    assert aderencia.protein_ok is ok


@pytest.mark.parametrize(("registrados", "valida"), [(7, True), (5, True), (4, False), (1, False)])
def test_semana_valida_com_5_dias_registrados(registrados, valida):
    ingestoes = [_ingestao(ALVO_KCAL)] * registrados + [None] * (7 - registrados)
    aderencia = wb.weekly_adherence([_meta()] * 7, ingestoes)
    assert aderencia.logged_days == registrados and aderencia.valid_week is valida


def test_aderencia_so_nos_dias_com_meta_e_registro():
    metas = [_meta(), _meta(), None, _meta()]
    ingestoes = [_ingestao(2000.0), None, _ingestao(5000.0), _ingestao(2200.0)]
    aderencia = wb.weekly_adherence(metas, ingestoes)
    assert aderencia.logged_days == 2
    assert aderencia.kcal_share == pytest.approx(4200.0 / 4000.0)


def test_aderencia_sem_registro():
    aderencia = wb.weekly_adherence([_meta()] * 7, [None] * 7)
    assert aderencia.kcal_share is None and aderencia.protein_share is None
    assert aderencia.kcal_within_tolerance is None and aderencia.protein_ok is None
    assert aderencia.valid_week is False and aderencia.limitations == (wb.LIMIT_NO_LOGGED_DAYS,)
    json.dumps(aderencia.to_dict())


# ---------------------------------------------------------------------------
# Diário (L4): dia registrado, balanço do dia e relatório da semana
# ---------------------------------------------------------------------------


def _total(kcal=1900.0, proteina=140.0, carbo=200.0, gordura=60.0, incompletos=(), fibra=25.0) -> mm.NutritionTotals:
    return mm.NutritionTotals(
        nutrients=mm.Nutrients(energy_kcal=kcal, protein_g=proteina, carbohydrates_g=carbo, total_fat_g=gordura,
                               fiber_g=fibra, sodium_mg=1500.0),
        incomplete_fields=tuple(incompletos),
        nature=mm.MealNature.DERIVED,
        item_count=3,
    )


def test_meta_materializada_vira_macro_targets():
    meta = wb.target_macros(2000, 150, 200, 60, 28)
    assert meta.computable and meta.kcal == 2000.0 and meta.fiber_g == 28.0
    assert wb.target_macros(None, None, None, None) is None
    assert wb.target_macros(None, 150, None, None).computable is False  # meta não calculável gravada


def test_ingestao_do_dia_so_com_total_completo():
    assert wb.intake_macros(None) is None
    assert wb.intake_macros(_total()) == mc.Macros(kcal=1900.0, protein_g=140.0, carb_g=200.0, fat_g=60.0, fiber_g=25.0)
    assert wb.intake_macros(_total(incompletos=("energy_kcal",))) is None
    # Sódio ou fibra incompletos não tiram o dia da semana.
    assert wb.intake_macros(_total(incompletos=("sodium_mg",))) is not None


def test_balanco_do_dia_por_nutriente():
    balanco = wb.day_balance(_meta(), _total(), tdee_kcal=2500)
    linhas = {linha.field: linha for linha in balanco.rows}
    assert [linha.field for linha in balanco.rows] == ["energy_kcal", "protein_g", "carbohydrates_g", "total_fat_g", "fiber_g"]
    assert linhas["energy_kcal"].remaining == pytest.approx(100.0) and linhas["energy_kcal"].share == pytest.approx(0.95)
    assert linhas["protein_g"].remaining == pytest.approx(10.0) and linhas["fiber_g"].remaining == pytest.approx(3.0)
    assert balanco.energy_balance_kcal == pytest.approx(-600.0) and balanco.tdee_kcal == 2500.0
    assert balanco.limitations == ()
    json.dumps(balanco.to_dict())


def test_balanco_com_ingestao_incompleta_ou_sem_meta_nao_inventa_numero():
    incompleto = wb.day_balance(_meta(), _total(incompletos=("energy_kcal",)), tdee_kcal=2500)
    energia = incompleto.rows[0]
    assert energia.intake == 1900.0 and energia.intake_complete is False
    assert energia.remaining is None and energia.share is None and incompleto.energy_balance_kcal is None
    assert incompleto.rows[1].remaining == pytest.approx(10.0)  # proteína completa ainda calcula
    assert "total_incomplete:energy_kcal" in incompleto.limitations
    sem_meta = wb.day_balance(None, _total(), tdee_kcal=None)
    assert all(linha.target is None and linha.remaining is None for linha in sem_meta.rows)
    assert sem_meta.energy_balance_kcal is None and sem_meta.limitations == (wb.LIMIT_NO_DAY_TARGET,)
    sem_refeicao = wb.day_balance(_meta(), None, tdee_kcal=2500)
    assert sem_refeicao.rows[0].intake is None and sem_refeicao.limitations == (wb.LIMIT_NO_INTAKE,)


def test_relatorio_da_semana_deixa_fora_o_dia_incompleto():
    dias = wb.week_days(SEGUNDA)
    metas = [_meta()] * 7
    totais = [_total(kcal=2000.0, proteina=150.0)] * 5 + [_total(incompletos=("energy_kcal",)), None]
    relatorio = wb.week_report(dias, metas, totais)
    assert relatorio.logged_days == dias[:5] and relatorio.incomplete_days == (dias[5],)
    assert relatorio.budget.kcal == pytest.approx(7 * ALVO_KCAL)
    assert relatorio.adherence.logged_days == 5 and relatorio.adherence.valid_week is True
    assert relatorio.adherence.kcal_share == pytest.approx(1.0)
    assert relatorio.bank.logged_days == 5 and relatorio.bank.balance_kcal == pytest.approx(0.0)
    assert relatorio.limitations == (wb.LIMIT_INCOMPLETE_INTAKE_DAYS,)
    json.dumps(relatorio.to_dict())


def test_relatorio_sem_meta_nem_refeicao():
    dias = wb.week_days(SEGUNDA)
    relatorio = wb.week_report(dias, [None] * 7, [None] * 7)
    assert relatorio.logged_days == () and relatorio.budget.kcal is None
    assert wb.LIMIT_NO_TARGETS in relatorio.limitations and wb.LIMIT_NO_LOGGED_DAYS in relatorio.limitations
    acima = wb.week_report(dias, [_meta()] * 7, [_total(kcal=1000.0)] * 7)
    assert wb.CLAMP_WEEKLY_BANK in acima.limitations and wb.CLAMP_DAILY_CARRYOVER in acima.limitations


# ---------------------------------------------------------------------------
# Mapa de calor do check-in (#669)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "campo, meta, ingestao, faixa, direcao",
    [
        # kcal: 5% e 10%, dos dois lados, no limite exato
        ("energy_kcal", 2000.0, 2100.0, "on_target", None),
        ("energy_kcal", 2000.0, 1900.0, "on_target", None),
        ("energy_kcal", 2000.0, 2101.0, "near", "above"),
        ("energy_kcal", 2000.0, 1899.0, "near", "below"),
        ("energy_kcal", 2000.0, 2200.0, "near", "above"),
        ("energy_kcal", 2000.0, 1800.0, "near", "below"),
        ("energy_kcal", 2000.0, 2201.0, "off", "above"),
        ("energy_kcal", 2000.0, 1799.0, "off", "below"),
        # carboidrato e gordura: 10% e 20%
        ("carbohydrates_g", 210.0, 231.0, "on_target", None),
        ("carbohydrates_g", 210.0, 189.0, "on_target", None),
        ("carbohydrates_g", 210.0, 252.0, "near", "above"),
        ("carbohydrates_g", 210.0, 168.0, "near", "below"),
        ("carbohydrates_g", 210.0, 253.0, "off", "above"),
        ("total_fat_g", 70.0, 77.0, "on_target", None),
        ("total_fat_g", 70.0, 77.5, "near", "above"),
        ("total_fat_g", 70.0, 56.0, "near", "below"),
        ("total_fat_g", 70.0, 55.5, "off", "below"),
        # proteína e fibra: só mínimo, 90% e 80%
        ("protein_g", 150.0, 135.0, "on_target", None),
        ("protein_g", 150.0, 400.0, "on_target", None),
        ("protein_g", 150.0, 134.9, "near", "below"),
        ("protein_g", 150.0, 120.0, "near", "below"),
        ("protein_g", 150.0, 119.9, "off", "below"),
        ("fiber_g", 30.0, 27.0, "on_target", None),
        ("fiber_g", 30.0, 24.0, "near", "below"),
        ("fiber_g", 30.0, 23.9, "off", "below"),
    ],
)
def test_faixa_do_nutriente(campo, meta, ingestao, faixa, direcao):
    assert wb.macro_band(campo, ingestao, meta) == (faixa, direcao)


def _dia_de_calor(meta, total):
    mapa = wb.macro_heatmap([date(2026, 12, 21)], [meta], [total])
    dia = mapa["days"][0]
    return dia["state"], {c["field"]: c for c in dia["cells"]}


def _meta_completa(**extra):
    valores = {"kcal": 2000, "protein_g": 150, "carb_g": 200, "fat_g": 60, "fiber_g": 30, **extra}
    return wb.target_macros(**valores)


def test_estados_do_dia_sem_fracao():
    for meta, total, estado in (
        (None, _total(), "no_target"),
        (_meta_completa(carb_g=None), _total(), "no_target"),
        (_meta_completa(), None, "no_meal"),
        (_meta_completa(), _total(incompletos=("total_fat_g",)), "incomplete"),
    ):
        obtido, celulas = _dia_de_calor(meta, total) if (meta or total) else (estado, {})
        assert obtido == estado
        assert all(c["state"] == estado and c["share"] is None and c["status"] is None for c in celulas.values())


def test_fibra_incompleta_ou_meta_zero_so_na_celula():
    estado, celulas = _dia_de_calor(_meta_completa(), _total(incompletos=("fiber_g",)))
    fibra = celulas["fiber_g"]  # parte dos itens sem fibra: usa a soma conhecida (25 de 30) e marca (#678)
    assert estado == fibra["state"] == "logged" and fibra["intake_complete"] is False
    assert (fibra["intake"], fibra["share"], fibra["percent"]) == (25.0, 25 / 30, 83)
    assert (fibra["status"], fibra["direction"]) == ("near", "below")
    completas = _dia_de_calor(_meta_completa(), _total())[1]
    assert completas["fiber_g"] == {**fibra, "intake_complete": True}  # mesmo número, só a marca muda
    assert all(c["intake_complete"] for c in completas.values())
    assert {k: v for k, v in celulas.items() if k != "fiber_g"} == {k: v for k, v in completas.items() if k != "fiber_g"}
    estado, celulas = _dia_de_calor(_meta_completa(fiber_g=0, carb_g=0), _total())
    assert estado == "logged"
    for campo in ("fiber_g", "carbohydrates_g"):
        assert celulas[campo]["state"] == "no_target" and celulas[campo]["share"] is None
    _, celulas = _dia_de_calor(_meta_completa(fiber_g=None), _total())
    assert celulas["fiber_g"]["state"] == "no_target"


@pytest.mark.parametrize("incompletos", [("fiber_g",), ()])  # informação faltando x campo não pedido
def test_fibra_sem_nenhuma_informacao_vale_zero_e_minimo(incompletos):
    total = _total(fibra=None, incompletos=incompletos)
    fibra = _dia_de_calor(_meta_completa(), total)[1]["fiber_g"]
    assert (fibra["state"], fibra["intake"], fibra["share"], fibra["percent"]) == ("logged", 0.0, 0.0, 0)
    assert (fibra["status"], fibra["direction"], fibra["intake_complete"]) == ("off", "below", False)
    assert wb.day_balance(_meta_completa(), total).rows[-1].share is None  # o balanço não muda


def test_fibra_incompleta_ja_no_alvo():
    fibra = _dia_de_calor(_meta_completa(), _total(fibra=33.0, incompletos=("fiber_g",)))[1]["fiber_g"]
    assert (fibra["status"], fibra["direction"], fibra["percent"], fibra["intake_complete"]) == ("on_target", None, 110, False)


def test_resumo_da_fibra_com_dias_completos_e_incompletos():
    dias = [date(2026, 12, 21) + timedelta(days=i) for i in range(4)]
    totais = [_total(fibra=30.0), _total(fibra=None), _total(fibra=36.0), None]
    resumo = wb.macro_heatmap(dias, [_meta_completa()] * 4, totais)["nutrients"][-1]
    media = resumo["average"]
    assert (media["share"], media["days"], media["intake_complete"]) == (66 / 90, 3, False)
    assert resumo["min"] == {"share": 0.0, "percent": 0, "local_date": "2026-12-22", "intake_complete": False}
    # o maior dia é completo, mas o real do dia incompleto pode passar dele
    assert resumo["max"] == {"share": 1.2, "percent": 120, "local_date": "2026-12-23", "intake_complete": False}
    assert resumo["incomplete_days"] == 1 and resumo["excluded"] == [{"state": "no_meal", "days": 1}]


def test_menor_dia_completo_e_exato_mesmo_com_outro_incompleto():
    dias = [date(2026, 12, 21), date(2026, 12, 22)]
    totais = [_total(fibra=15.0), _total(fibra=27.0, incompletos=("fiber_g",))]
    resumo = wb.macro_heatmap(dias, [_meta_completa()] * 2, totais)["nutrients"][-1]
    assert resumo["min"]["intake_complete"] is True and resumo["max"]["intake_complete"] is False


def test_dia_sem_refeicao_ou_com_macro_incompleto_segue_sem_fibra():
    for total, estado in ((None, "no_meal"), (_total(fibra=None, incompletos=("total_fat_g", "fiber_g")), "incomplete")):
        fibra = _dia_de_calor(_meta_completa(), total)[1]["fiber_g"]
        assert (fibra["state"], fibra["intake"], fibra["share"], fibra["intake_complete"]) == (estado, None, None, None)


def test_texto_dos_dias_com_fibra_incompleta():
    assert labels.macro_incomplete_text(0) is None
    assert labels.macro_incomplete_text(1) == "1 dia com alimento sem fibra informada: o valor é o mínimo"
    assert labels.macro_incomplete_text(7) == "7 dias com alimento sem fibra informada: o valor é o mínimo"


def test_sem_meta_nem_refeicao_nao_ha_mapa():
    dias = [date(2026, 12, 21), date(2026, 12, 22)]
    assert wb.macro_heatmap(dias, [None, None], [None, None]) is None
    assert wb.macro_heatmap(dias, [None, None], [None, _total()]) is not None
    assert wb.macro_heatmap(dias, [_meta_completa(), None], [None, None]) is not None


def test_resumo_tem_o_mesmo_numero_da_aderencia_e_os_extremos():
    dias = [date(2026, 12, 21) + timedelta(days=i) for i in range(4)]
    metas = [_meta_completa(), _meta_completa(kcal=2400), _meta_completa(), _meta_completa()]
    totais = [_total(1900.0, 140.0), _total(2600.0, 120.0), None, _total(1000.0, incompletos=("protein_g",))]
    resumo = {n["field"]: n for n in wb.macro_heatmap(dias, metas, totais)["nutrients"]}
    assert list(resumo) == [campo for campo, _ in wb.BALANCE_FIELDS]
    aderencia = wb.weekly_adherence(metas, [wb.intake_macros(t) for t in totais])
    assert resumo["energy_kcal"]["average"]["share"] == aderencia.kcal_share
    assert resumo["protein_g"]["average"]["share"] == aderencia.protein_share
    assert resumo["energy_kcal"]["average"]["days"] == aderencia.logged_days == 2
    assert resumo["energy_kcal"]["min"] == {
        "share": 0.95, "percent": 95, "local_date": "2026-12-21", "intake_complete": True}
    assert resumo["energy_kcal"]["incomplete_days"] == 0
    assert resumo["energy_kcal"]["max"]["local_date"] == "2026-12-22"
    vazio = wb.macro_heatmap(dias[:1], metas[:1], [None])["nutrients"][0]
    assert vazio["average"] == {
        "share": None, "percent": None, "status": None, "direction": None, "days": 0, "intake_complete": None}
    assert vazio["min"] is None and vazio["max"] is None


def test_todo_nutriente_do_mapa_de_calor_tem_rotulo_curto():
    assert list(labels.MACRO_SHORT_LABELS) == [campo for campo, _ in wb.BALANCE_FIELDS]


def test_banco_e_proteina_nao_mexem_na_faixa_das_kcal_nem_da_fibra(monkeypatch):
    monkeypatch.setattr(wb, "MAX_DAILY_CARRYOVER_SHARE", 0.5)
    monkeypatch.setattr(wb, "ADHERENCE_PROTEIN_MIN_SHARE", 0.5)
    assert wb.macro_band("energy_kcal", 2201.0, 2000.0) == ("off", "above")
    assert wb.macro_band("fiber_g", 26.0, 30.0) == ("near", "below")
    assert "perto até 10%" in labels.macro_rule_text("energy_kcal")
    assert "a partir de 90%" in labels.macro_rule_text("fiber_g")
    # controle: cada limite é lido do seu próprio nome
    assert wb.macro_band("protein_g", 76.0, 150.0) == ("on_target", None)
    monkeypatch.setattr(wb, "MACRO_BAND_KCAL_NEAR_SHARE", 0.2)
    monkeypatch.setattr(wb, "MACRO_BAND_FIBER_ON_TARGET_SHARE", 0.85)
    assert wb.macro_band("energy_kcal", 2201.0, 2000.0) == ("near", "above")
    assert wb.macro_band("fiber_g", 26.0, 30.0) == ("on_target", None)


_TOTAL_DO_CAMPO = {"energy_kcal": "kcal", "protein_g": "proteina", "carbohydrates_g": "carbo", "total_fat_g": "gordura",
                   "fiber_g": "fibra"}


@pytest.mark.parametrize(
    "campo, meta, ingestao, faixa, celula, media",
    [
        ("protein_g", 150, 142.485, "on_target", 95, 95.0),  # 0,94990 no alvo (só mínimo)
        ("energy_kcal", 2000, 1899.8, "near", 94, 94.9),  # 0,94990
        ("energy_kcal", 2000, 2100.8, "near", 106, 105.1),  # 1,0504
        ("protein_g", 150, 134.9, "near", 89, 89.9),
        ("protein_g", 150, 119.9, "off", 79, 79.9),
        ("energy_kcal", 2000, 1900.0, "on_target", 95, 95.0),
        ("energy_kcal", 2000, 2100.0, "on_target", 105, 105.0),
        ("protein_g", 150, 135.0, "on_target", 90, 90.0),
        ("protein_g", 150, 120.0, "near", 80, 80.0),
    ],
)
def test_percentual_pronto_para_exibir(campo, meta, ingestao, faixa, celula, media):
    metas = _meta_completa(kcal=meta) if campo == "energy_kcal" else _meta_completa(protein_g=meta)
    total = _total(**{_TOTAL_DO_CAMPO[campo]: ingestao})
    resumo = {n["field"]: n for n in wb.macro_heatmap([date(2026, 12, 21)], [metas], [total])["nutrients"]}[campo]
    obtida = _dia_de_calor(metas, total)[1][campo]
    assert (obtida["status"], obtida["percent"]) == (faixa, celula)
    assert resumo["average"]["percent"] == media
    assert resumo["min"]["percent"] == resumo["max"]["percent"] == celula


def test_percentual_fora_do_alvo_nunca_cai_na_faixa_no_alvo():
    metas = _meta_completa()
    for campo, chave in _TOTAL_DO_CAMPO.items():
        meta = getattr(metas, dict(wb.BALANCE_FIELDS)[campo])
        no_alvo, _ = wb.band_limits(campo)
        minimo = campo in wb.MINIMUM_ONLY_FIELDS
        baixo = round((no_alvo if minimo else 1 - no_alvo) * 100)
        alto = float("inf") if minimo else round((1 + no_alvo) * 100)
        for passo in range(500, 1501):  # 50,0% a 150,0% da meta
            total = _total(**{chave: meta * passo / 1000})
            resumo = {n["field"]: n for n in wb.macro_heatmap([date(2026, 12, 21)], [metas], [total])["nutrients"]}
            media = resumo[campo]["average"]
            for percent in (media["percent"], resumo[campo]["min"]["percent"]):
                assert (baixo <= percent <= alto) == (media["status"] == "on_target"), (campo, passo, percent)


@pytest.mark.parametrize(
    "totais, campo, esperado",
    [
        # fibra incompleta entra na média (#678)
        ([_total(incompletos=("fiber_g",))] * 7, "fiber_g", []),
        # dia com macro incompleto continua fora, também para a fibra
        ([_total()] * 4 + [_total(incompletos=("total_fat_g",))] * 3, "fiber_g", [("incomplete", 3)]),
        # dias sem refeição
        ([_total()] * 5 + [None] * 2, "energy_kcal", [("no_meal", 2)]),
        # misto
        ([_total(), _total(incompletos=("fiber_g",)), None, None, _total(), _total(), _total()], "fiber_g",
         [("no_meal", 2), ("no_target", 1)]),
        ([_total()] * 7, "protein_g", []),
    ],
)
def test_dias_fora_da_media_por_estado(totais, campo, esperado):
    dias = [date(2026, 12, 21) + timedelta(days=i) for i in range(7)]
    metas = [_meta_completa()] * 7
    if ("no_target", 1) in esperado:
        metas = metas[:6] + [None]
    resumo = {n["field"]: n for n in wb.macro_heatmap(dias, metas, totais)["nutrients"]}[campo]
    assert [(e["state"], e["days"]) for e in resumo["excluded"]] == esperado
    assert resumo["average"]["days"] + sum(e["days"] for e in resumo["excluded"]) == len(dias)


def test_texto_dos_dias_fora_no_singular_e_no_plural():
    assert labels.macro_excluded_text("incomplete", 7) == (
        "7 dias com total incompleto: há alimento com dado faltando no cadastro"
    )
    assert labels.macro_excluded_text("no_meal", 2) == "2 dias sem refeição"
    assert labels.macro_excluded_text("no_target", 1) == "1 dia sem meta"
    mapa = wb.macro_heatmap([date(2026, 12, 21)], [_meta_completa()], [None])
    publico = labels.macro_heatmap_public(mapa)["nutrients"][0]
    assert publico["excluded"] == [{"state": "no_meal", "days": 1, "label": "1 dia sem refeição"}]
