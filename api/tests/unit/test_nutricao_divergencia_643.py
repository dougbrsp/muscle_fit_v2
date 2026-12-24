"""#643 E2a: divergência entre o gasto estimado e o indicado pela balança. Dono: `domain/nutrition/expenditure_check`."""

from __future__ import annotations

import json
import math
from dataclasses import replace
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from app.domain.nutrition import expenditure_check as ec
from app.domain.nutrition import labels
from app.domain.nutrition import strength_energy as se
from app.domain.nutrition.adaptive_energy import DayStatus, WindowDay
from app.domain.nutrition.adaptive_tdee import observed_tdee
from app.domain.nutrition.energy_density import tissue_energy_density
from app.domain.nutrition.energy_expenditure import TdeeMode
from app.domain.nutrition.weight_trend import TrendPoint, _slope_standard_error

INICIO = date(2026, 1, 1)
GORDURA_KG = 16.0


def _dias(n: int = 28, estimado: float | None = 2500.0, pesagens: range | tuple[int, ...] | None = None) -> list[ec.CheckDay]:
    """Números fictícios: consumo 2.300/2.500 alternado e peso 80 ± 0,2 kg."""
    pesados = range(n) if pesagens is None else pesagens
    return [
        ec.CheckDay(
            INICIO + timedelta(days=i), estimado, 2300.0 if i % 2 else 2500.0,
            (79.8 if i % 3 else 80.2) if i in pesados else None,
        )
        for i in range(n)
    ]


def _referencia_ar1(xs: list[float], s2: float, r: float) -> float:
    """Sanduíche (X'X)⁻¹ X' Σ X (X'X)⁻¹ com Σ AR(1) montada por extenso; elemento da inclinação."""
    n, sx, sxx = len(xs), sum(xs), sum(x * x for x in xs)
    det = n * sxx - sx * sx
    linha = [(n * x - sx) / det for x in xs]  # linha da inclinação de (X'X)⁻¹ X'
    sigma = [[s2 * r ** abs(a - b) for b in xs] for a in xs]
    return math.sqrt(sum(linha[i] * sigma[i][j] * linha[j] for i in range(n) for j in range(n)))


@pytest.mark.parametrize("xs", [[0.0, 1.0, 2.0, 5.0, 9.0], [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 13.0]])
def test_erro_padrao_ar1_confere_com_a_matriz_de_covariancia(xs):
    residuos = [0.3 if i % 2 else -0.3 for i in range(len(xs))]
    s2 = sum(e * e for e in residuos) / (len(xs) - 2)
    for r in (0.0, 0.5, 0.9):
        assert ec.ar1_slope_standard_error(xs, residuos, r) == pytest.approx(_referencia_ar1(xs, s2, r))
    # r = 0 é o OLS simples do dono da tendência (resíduos da reta ajustada); r > 0 alarga.
    media_x, media_y = sum(xs) / len(xs), sum(residuos) / len(residuos)
    b = sum((x - media_x) * e for x, e in zip(xs, residuos)) / sum((x - media_x) ** 2 for x in xs)
    ajustados = [e - media_y - b * (x - media_x) for x, e in zip(xs, residuos)]
    assert ec.ar1_slope_standard_error(xs, ajustados, 0.0) == pytest.approx(_slope_standard_error(list(zip(xs, residuos)), b))
    assert ec.ar1_slope_standard_error(xs, ajustados, 0.5) > ec.ar1_slope_standard_error(xs, ajustados, 0.0)


def test_autocorrelacao_fica_entre_o_piso_e_o_teto():
    xs = [float(i) for i in range(40)]
    assert ec.residual_autocorrelation(xs, [1.0, -1.0] * 20) == ec.RESIDUAL_AUTOCORRELATION_FLOOR
    assert ec.residual_autocorrelation(xs, [1.0] * 20 + [-1.0] * 20) == ec.MAX_RESIDUAL_AUTOCORRELATION
    semanais = [0.0, 7.0, 14.0, 21.0]  # sem par de dias seguidos
    assert ec.residual_autocorrelation(semanais, [1.0, 1.0, -1.0, -1.0]) == ec.RESIDUAL_AUTOCORRELATION_FLOOR


def test_margem_soma_inclinacao_e_ingestao_em_quadratura():
    dias = _dias(14, pesagens=(0, 1, 2, 6, 9, 13))  # datas irregulares
    pesos, consumos = [d.weight_kg for d in dias], [d.intake_kcal for d in dias]
    inclinacao = observed_tdee(consumos, pesos, GORDURA_KG).weight_trend.slope_kg_per_day
    pontos = [(float(i), kg) for i, kg in enumerate(pesos) if kg is not None]
    mx, my = sum(x for x, _ in pontos) / len(pontos), sum(y for _, y in pontos) / len(pontos)
    xs, res = [x for x, _ in pontos], [y - my - inclinacao * (x - mx) for x, y in pontos]
    s2 = sum(e * e for e in res) / (len(xs) - 2)
    ep_b = _referencia_ar1(xs, s2, ec.residual_autocorrelation(xs, res))
    media = sum(consumos) / len(consumos)
    ep_i = math.sqrt(sum((v - media) ** 2 for v in consumos) / (len(consumos) - 1) / len(consumos))
    esperada = ec.CHECK_MARGIN_Z * math.sqrt((ep_b * tissue_energy_density(GORDURA_KG)) ** 2 + ep_i**2)
    assert ec.check_expenditure(dias, GORDURA_KG).windows[0].margin_kcal == round(esperada)


@pytest.mark.parametrize(
    ("estimado", "status"),
    [(2400.0, ec.CheckStatus.WITHIN_MARGIN), (3400.0, ec.CheckStatus.ESTIMATE_ABOVE), (1400.0, ec.CheckStatus.ESTIMATE_BELOW)],
)
def test_status_e_numeros_por_janela(estimado, status):
    janelas = ec.check_expenditure(_dias(estimado=estimado), GORDURA_KG).windows
    assert [j.window_days for j in janelas] == list(ec.CHECK_WINDOWS_DAYS)
    assert [j.used_days for j in janelas] == list(ec.CHECK_WINDOWS_DAYS)  # sem corte
    assert [j.imprecise for j in janelas] == [True, False]
    for j in janelas:
        assert j.status == status
        assert j.estimated_kcal == estimado and abs(j.divergence_kcal - (estimado - j.implied_kcal)) <= 1
        assert (abs(j.divergence_kcal) <= j.margin_kcal) is (status == ec.CheckStatus.WITHIN_MARGIN)


@pytest.mark.parametrize(
    ("dias", "gordura", "motivo"),
    [
        (_dias(14, pesagens=(0, 4, 8, 13)), GORDURA_KG, "too_few_weight_readings"),
        (_dias(14, estimado=None), GORDURA_KG, ec.LIMIT_TOO_FEW_ESTIMATED_DAYS),
        (_dias(14), None, "missing_fat_mass"),
        (_dias(13), GORDURA_KG, ec.LIMIT_WINDOW_NOT_FILLED),
    ],
)
def test_sem_dados_nao_ha_numero_e_ha_motivo(dias, gordura, motivo):
    janela = ec.check_expenditure(dias, gordura).windows[0]
    assert janela.status == ec.CheckStatus.INSUFFICIENT_DATA and motivo in janela.limitations
    assert (janela.estimated_kcal, janela.implied_kcal, janela.divergence_kcal, janela.margin_kcal) == (None,) * 4
    publica = ec.check_expenditure(dias, gordura).to_dict()["windows"][0]
    assert publica["sentence"].startswith("Sem dados para calibrar nos últimos 14 dias.")
    assert labels.limitation_label(motivo) in publica["sentence"] and publica["imprecise_label"] is None


def test_janela_de_28_com_menos_dias_nao_vira_janela_curta():
    curta, longa = ec.check_expenditure(_dias(20), GORDURA_KG).windows
    assert curta.status != ec.CheckStatus.INSUFFICIENT_DATA
    assert longa.limitations == (ec.LIMIT_WINDOW_NOT_FILLED,) and longa.used_days == 0
    frase = ec.check_expenditure(_dias(20), GORDURA_KG).to_dict()["windows"][1]["sentence"]
    assert frase.startswith("Sem dados para calibrar nos últimos 28 dias. Ainda não há dias")


def test_dias_com_buraco_sao_erro_do_chamador():
    dias = _dias(15)
    with pytest.raises(ValueError):
        ec.check_expenditure(dias[:3] + dias[4:], GORDURA_KG)


def test_textos_e_snapshot_gravado():
    sombra = ec.ShadowBase(2450.4, "medium", date(2026, 1, 20), "adaptive-v5.2")
    check = ec.check_expenditure(_dias(), GORDURA_KG, sombra)
    publico = check.to_dict()
    longa = publico["windows"][1]
    assert longa["sentence"].startswith("Nos últimos 28 dias, o app estimou 2.500 kcal/dia, e a balança indica 2.")
    assert longa["sentence"].endswith("A diferença está dentro da margem de erro.")
    assert longa["status_label"] == "Dentro da margem de erro" and longa["imprecise_label"] is None
    assert publico["windows"][0]["imprecise_label"]
    assert publico["shadow_base"]["sentence"] == (
        "Estimador adaptativo, só como referência: 2.450 kcal/dia (confiança média, atualizado em 20/01/2026). "
        "Este quadro não altera a sua meta."
    )

    gravado = json.loads(json.dumps(ec.snapshot(check, date(2026, 1, 29), TdeeMode.NEAT_STEPS)))
    assert gravado["version"] == ec.EXPENDITURE_CHECK_VERSION
    assert gravado["strength_model_version"] == se.STRENGTH_MODEL_VERSION
    assert "sentence" not in gravado["windows"][0] and "sentence" not in gravado["shadow_base"]
    lido = ec.snapshot_public(gravado)
    assert (lido["windows"], lido["shadow_base"]) == (publico["windows"], publico["shadow_base"])
    assert lido["recorded_label"] == "Valores registrados em 29/01/2026; o cálculo de hoje pode ser diferente."
    assert ec.snapshot(check, date(2026, 1, 29), TdeeMode.EXPLICIT_TRAINING)["strength_model_version"] is None


def test_snapshot_incompleto_vira_sem_dados():
    vazio = ec.snapshot_public({})
    assert vazio["windows"] == [] and vazio["version"] is None and vazio["recorded_label"]
    assert vazio["shadow_base"]["sentence"] == "O estimador adaptativo ainda não tem um valor para comparar."
    janela = ec.snapshot_public({"windows": [{"status": "within_margin", "estimated_kcal": 2500}]})["windows"][0]
    assert (janela["status"], janela["estimated_kcal"]) == ("insufficient_data", None)
    assert janela["sentence"] == "Sem dados para calibrar no período."


def test_quadro_se_aplica_so_com_plano_nao_adaptativo():
    assert not ec.applies(None) and not ec.applies(TdeeMode.ADAPTIVE_BALANCE)
    assert ec.applies(TdeeMode.NEAT_STEPS) and ec.applies(SimpleNamespace(tdee_mode=TdeeMode.AUTO_INTERVALS))
    assert not ec.applies(SimpleNamespace(tdee_mode=TdeeMode.ADAPTIVE_BALANCE))


def test_dias_fechados_terminam_ontem():
    dias = ec.closed_days(date(2026, 2, 1))
    assert len(dias) == max(ec.CHECK_WINDOWS_DAYS) and dias[-1] == date(2026, 1, 31)
    assert all(b - a == timedelta(days=1) for a, b in zip(dias, dias[1:]))


def _lido(dia: date, status=DayStatus.COMPLETE, **peso) -> WindowDay:
    fase = peso.pop("fase", False)
    ponto = TrendPoint(dia, peso.pop("kg", 80.0), 80.0, **peso)
    return WindowDay(dia, status, 2400.0, None, None, ponto, phase_excluded=fase)


def test_selecao_do_que_vale_em_cada_dia():
    dias = [INICIO + timedelta(days=i) for i in range(5)]
    lidos = {
        dias[0]: _lido(dias[0], level_shift=True),
        dias[1]: _lido(dias[1], status=DayStatus.PARTIAL, outlier=True),
        dias[2]: _lido(dias[2], fase=True, level_shift=True),
        dias[3]: _lido(dias[3], kg=None),
    }  # dias[4] sem leitura
    montados = ec.check_days(dias, lidos, {d: 2500.0 for d in dias}, TdeeMode.NEAT_STEPS, False)
    assert [d.day for d in montados] == dias
    assert [d.intake_kcal for d in montados] == [2400.0, None, 2400.0, 2400.0, None]
    assert [d.weight_kg for d in montados] == [80.0, None, None, None, None]
    assert [d.level_shift for d in montados] == [True, False, False, False, False]
    assert [d.estimated_kcal for d in montados] == [2500.0] * 5


@pytest.mark.parametrize(
    ("modo", "em_dia", "esperado"),
    [
        (TdeeMode.AUTO_INTERVALS, False, None),
        (TdeeMode.AUTO_INTERVALS, True, 2500.0),
        (TdeeMode.EXPLICIT_TRAINING, False, 2500.0),
    ],
)
def test_automatico_fora_de_sincronia_nao_tem_estimado(modo, em_dia, esperado):
    assert ec.check_days([INICIO], {}, {INICIO: 2500.0}, modo, em_dia)[0].estimated_kcal == esperado


def _com_degrau(indice: int) -> list[ec.CheckDay]:
    """28 dias; a partir de `indice` a balança passa a marcar 4 kg a mais e o gasto estimado muda."""
    return [
        replace(d, weight_kg=d.weight_kg + 4.0, estimated_kcal=2600.0, level_shift=i == indice) if i >= indice else d
        for i, d in enumerate(_dias())
    ]


def _implicito(dias: list[ec.CheckDay]) -> int:
    return round(observed_tdee([d.intake_kcal for d in dias], [d.weight_kg for d in dias], GORDURA_KG).kcal)


def test_degrau_no_meio_da_janela_parte_a_serie():
    dias = _com_degrau(14)  # meio da janela de 28; primeiro dia da de 14
    curta, longa = ec.check_expenditure(dias, GORDURA_KG).windows
    assert curta.implied_kcal == longa.implied_kcal == _implicito(dias[14:])
    assert longa.estimated_kcal == 2600 and longa.margin_kcal == curta.margin_kcal
    sem_marca = ec.check_expenditure([replace(d, level_shift=False) for d in dias], GORDURA_KG).windows[1]
    assert sem_marca.implied_kcal != longa.implied_kcal  # sem o corte o salto vira ganho gradual
    assert (longa.used_days, longa.imprecise, sem_marca.used_days) == (14, True, 28)


def test_corte_com_trecho_suficiente_diz_o_trecho_usado():
    check = ec.check_expenditure(_com_degrau(8), GORDURA_KG)
    longa = check.to_dict()["windows"][1]
    assert (longa["window_days"], longa["used_days"], longa["imprecise"]) == (28, 20, True)
    assert longa["sentence"].startswith("Nos últimos 20 dias, desde a mudança de patamar do peso, o app estimou 2.600 ")
    assert longa["imprecise_label"]
    gravado = json.loads(json.dumps(ec.snapshot(check, date(2026, 1, 29), TdeeMode.NEAT_STEPS)))
    assert gravado["windows"][1]["used_days"] == 20
    assert ec.snapshot_public(gravado)["windows"] == check.to_dict()["windows"]
    del gravado["windows"][1]["used_days"]  # retrato sem o campo
    antiga = ec.snapshot_public(gravado)["windows"][1]
    assert antiga["sentence"].startswith("Nos últimos 28 dias, o app estimou 2.600 ")


def test_sem_estimado_no_trecho_cortado_diz_o_trecho_e_o_motivo():
    dias = [replace(d, estimated_kcal=None) for d in _com_degrau(8)]
    frase = ec.check_expenditure(dias, GORDURA_KG).to_dict()["windows"][1]["sentence"]
    assert frase.startswith("Sem dados para calibrar nos últimos 20 dias, desde a mudança de patamar do peso. ")
    assert labels.limitation_label(ec.LIMIT_TOO_FEW_ESTIMATED_DAYS) in frase


def test_degrau_fora_da_janela_nao_muda_nada():
    dias = _com_degrau(5)
    curta, longa = ec.check_expenditure(dias, GORDURA_KG).windows
    assert curta.implied_kcal == _implicito(dias[-14:])
    assert longa.implied_kcal == _implicito(dias[5:])


def test_degrau_perto_do_fim_deixa_a_janela_sem_dados():
    for janela in ec.check_expenditure(_com_degrau(20), GORDURA_KG).windows:
        assert janela.status == ec.CheckStatus.INSUFFICIENT_DATA
        assert "window_too_short" in janela.limitations and janela.used_days == 8
    for publica in ec.check_expenditure(_com_degrau(20), GORDURA_KG).to_dict()["windows"]:
        assert publica["sentence"] == (
            f"Sem dados para calibrar nos últimos {publica['window_days']} dias. O peso mudou de patamar há poucos "
            "dias, e o trecho desde a mudança ainda é curto para comparar."
        )


def _titulos(dias: list[ec.CheckDay]) -> list[str]:
    return [j["title"] for j in ec.check_expenditure(dias, GORDURA_KG).to_dict()["windows"]]


def test_titulo_acompanha_o_trecho_da_frase():
    assert _titulos(_dias()) == ["Últimos 14 dias", "Últimos 28 dias"]  # sem corte
    assert _titulos(_com_degrau(8))[1] == "Últimos 20 dias"  # corte com cálculo
    assert _titulos([replace(d, estimated_kcal=None) for d in _com_degrau(8)])[1] == "Últimos 20 dias"  # sem estimado
    assert _titulos(_com_degrau(20)) == ["Últimos 14 dias", "Últimos 28 dias"]  # trecho curto sem dados

    check = ec.check_expenditure(_com_degrau(8), GORDURA_KG)
    gravado = json.loads(json.dumps(ec.snapshot(check, date(2026, 1, 29), TdeeMode.NEAT_STEPS)))
    assert "title" not in gravado["windows"][1]
    assert ec.snapshot_public(gravado)["windows"][1]["title"] == "Últimos 20 dias"
    del gravado["windows"][1]["used_days"]
    assert ec.snapshot_public(gravado)["windows"][1]["title"] == "Últimos 28 dias"

    assert ec.snapshot_public({"windows": [{}]})["windows"][0]["title"] == "Período"
    um_dia = ec.snapshot_public({"windows": [{"window_days": 14, "used_days": 1}]})["windows"][0]
    assert um_dia["title"] == "Último dia"
    assert um_dia["sentence"] == "Sem dados para calibrar no último dia, desde a mudança de patamar do peso."


@pytest.mark.parametrize("kg_por_dia", [0.0, -0.05])
def test_margem_zero_e_sem_dados(kg_por_dia):
    dias = [ec.CheckDay(INICIO + timedelta(days=i), 2900.0, 2400.0, 80.0 + kg_por_dia * i) for i in range(28)]
    for janela in ec.check_expenditure(dias, GORDURA_KG).windows:
        assert janela.status == ec.CheckStatus.INSUFFICIENT_DATA and janela.limitations == (ec.LIMIT_NO_VARIATION,)
    frase = ec.check_expenditure(dias, GORDURA_KG).to_dict()["windows"][1]["sentence"]
    assert frase == "Sem dados para calibrar nos últimos 28 dias. Pouca variação nos dados para calcular a margem de erro."
