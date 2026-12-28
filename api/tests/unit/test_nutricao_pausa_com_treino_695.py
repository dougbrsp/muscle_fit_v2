"""#695: o refeed e a pausa guardam "vai treinar nesses dias?". "Sim" usa a previsão de um dia comum com a meta na
manutenção; "não" e o refeed sem resposta seguem a #673; a pausa de dieta sem resposta vale como "sim". Cenário sintético do
teste da #673."""

from __future__ import annotations


from datetime import timedelta

import pytest

from app import nutrition_days
from app import nutrition_targets_service as svc
from app.domain.nutrition import labels
from app.domain.nutrition import weekly_balance as wb
from app.domain.nutrition.phases import (
    BreakProtocol, PhaseInputs, PhaseKind, PhasePattern, PhasePeriod, effective_training_expected, phase_kind_for,
    training_expected_for,
)
from app.domain.nutrition.plan import PublishedPlanRef
from tests.unit.test_nutricao_refeed_sem_previsao_673 import (
    MODELO, MODOS, QUI, SEG, SEMANA, SEX, _dia, _entradas, _notas_da_previa, _settings,
)


def _fases(resposta, kind=PhaseKind.REFEED):
    return PhaseInputs(periods=(PhasePeriod(kind, QUI, SEX, resposta),))


def _assinatura(comp):
    return comp.target.tdee.kcal, comp.target.kcal_target.kcal, comp.context.to_dict()


def test_resposta_e_a_do_periodo_que_decide_a_fase_e_o_padrao_do_plano_nao_informa():
    primeiro = PhasePeriod(PhaseKind.REFEED, QUI, QUI, False)
    fases = PhaseInputs(periods=(primeiro, PhasePeriod(PhaseKind.DIET_BREAK, QUI, SEX, True)))
    assert (phase_kind_for(QUI, fases), training_expected_for(QUI, fases)) == (PhaseKind.REFEED, False)
    assert training_expected_for(SEX, fases) is True
    assert training_expected_for(SEMANA[0], fases) is None and training_expected_for(QUI, None) is None
    so_padrao = PhaseInputs(patterns={1: PhasePattern(strategy=_settings().strategy, refeed_weekdays=(3,))})
    assert training_expected_for(QUI, so_padrao) is None


@pytest.mark.parametrize("hoje", [QUI, SEMANA[1]])  # no próprio dia e antes dele
@pytest.mark.parametrize("kind", [PhaseKind.REFEED, PhaseKind.DIET_BREAK])
def test_sim_usa_a_previsao_do_dia_comum_com_a_meta_na_manutencao(hoje, kind):
    comum = _dia(_entradas(fases=None), QUI, hoje)
    sim = _dia(_entradas(fases=_fases(True, kind)), QUI, hoje)
    assert sim.forecast == comum.forecast and sim.forecast.source == wb.FORECAST_HISTORY
    assert sim.context.tdee_override_kcal == comum.context.tdee_override_kcal
    assert sim.context.cardio_forecast_kcal == comum.context.cardio_forecast_kcal
    assert sim.target.tdee.kcal == pytest.approx(comum.target.tdee.kcal)
    assert sim.target.kcal_target.kcal == pytest.approx(sim.target.tdee.kcal)  # manutenção
    dias = {d["local_date"]: d for d in sim.weekly_balance["days"]}
    assert dias[QUI.isoformat()]["phase_fixed"] is True  # fora da redistribuição
    cortes = [d["kcal"] for d in dias.values() if not d["phase_fixed"] and not d["fixed"]]
    assert dias[QUI.isoformat()]["kcal"] >= max(cortes)


def test_hoje_com_sim_tem_cardio_previsto():
    assert _dia(_entradas(fases=_fases(True)), QUI, QUI).context.cardio_forecast_kcal > 0
    assert _dia(_entradas(fases=_fases(None)), QUI, QUI).context.cardio_forecast_kcal is None


def test_sim_em_dia_que_o_modelo_nao_treina_com_ficha_usa_a_ficha():
    """O "sim" nunca dá menos que o não informado."""
    kw = dict(model_weekdays=MODELO - {QUI.weekday()}, sheet_minutes={QUI: 50.0}, historico=False)
    sim = _dia(_entradas(fases=_fases(True), **kw), QUI, SEMANA[1])
    nulo = _dia(_entradas(fases=_fases(None), **kw), QUI, SEMANA[1])
    assert sim.forecast.source == wb.FORECAST_SHEET and sim.target.tdee.kcal >= nulo.target.tdee.kcal


@pytest.mark.parametrize("weekly_balance", [True, False])
def test_nao_tem_a_conta_do_nao_informado_e_diz_que_o_usuario_informou(weekly_balance):
    settings = _settings(weekly_balance=weekly_balance)
    nulo = _dia(_entradas(fases=_fases(None)), QUI, QUI, settings)
    nao = _dia(_entradas(fases=_fases(False)), QUI, QUI, settings)
    assert _assinatura(nao) == _assinatura(nulo) and nao.forecast.source == nulo.forecast.source
    assert "você informou que não vai treinar neste refeed" in _notas_da_previa(nao, QUI)[labels.FORECAST_OFF_NOTE_CODE]
    assert "refeed programado" in _notas_da_previa(nulo, QUI)[labels.FORECAST_OFF_NOTE_CODE]
    # o motivo entra no hash só no "não": trocar a resposta regrava o marcador guardado
    assert svc.inputs_fingerprint(1, nao) != svc.inputs_fingerprint(1, nulo)
    gravado = svc._upsert_params(1, 1, nao, svc.inputs_fingerprint(1, nao))[svc.UPSERT_COLUMNS.index("inputs_json")]
    registro = svc.StoredEnergy(gravado["tdee"], None, gravado["forecast"])
    meta = {"tdee_basis": "neat_steps", "extra_activity": None}
    detalhe = nutrition_days.energy_detail(None, 1, QUI, QUI, meta, entradas=None, gravado_lido=registro)
    assert "você informou" in detalhe["breakdown"]["notes"][0]["label"]


def _pausa_do_protocolo(periods=()):
    """MATADOR com o plano publicado 2 semanas antes: a semana do cenário é a pausa do protocolo."""
    return PhaseInputs(
        (PublishedPlanRef(1, SEG - timedelta(weeks=2)),),
        {1: PhasePattern(_settings().strategy, BreakProtocol.MATADOR)}, periods,
    )


@pytest.mark.parametrize("modo", MODOS)
@pytest.mark.parametrize("weekly_balance", [True, False])
@pytest.mark.parametrize("protocolo", [False, True])
def test_pausa_sem_resposta_vale_como_sim(modo, weekly_balance, protocolo):
    settings = _settings(modo, weekly_balance=weekly_balance)
    periodo = lambda resposta: (PhasePeriod(PhaseKind.DIET_BREAK, SEMANA[0], SEMANA[6], resposta),)
    nulo = _pausa_do_protocolo() if protocolo else PhaseInputs(periods=periodo(None))
    sim = _pausa_do_protocolo(periodo(True)) if protocolo else PhaseInputs(periods=periodo(True))
    assert phase_kind_for(QUI, nulo) == PhaseKind.DIET_BREAK and effective_training_expected(QUI, nulo) is True
    for dia in SEMANA:  # hoje = quinta: passados, hoje e a vir
        a, b = (_dia(_entradas(fases=f), dia, QUI, settings) for f in (nulo, sim))
        assert _assinatura(a) == _assinatura(b) and a.forecast == b.forecast
        assert svc.inputs_fingerprint(1, a) == svc.inputs_fingerprint(1, b)
        assert labels.FORECAST_OFF_NOTE_CODE not in _notas_da_previa(a, QUI)


def test_refeed_sem_resposta_continua_sem_suposicao_e_o_nao_vence_na_pausa():
    refeed = PhaseInputs(patterns={}, periods=(PhasePeriod(PhaseKind.REFEED, QUI, SEX),))
    assert effective_training_expected(QUI, refeed) is None
    assert effective_training_expected(QUI, _fases(False, PhaseKind.DIET_BREAK)) is False
    assert effective_training_expected(SEG, refeed) is None and effective_training_expected(QUI, None) is None


# (TDEE, meta, hash) sem resposta por (tipo, equilíbrio ligado), gerados com o código da develop (85ac78c9).
SEM_RESPOSTA = {
    # refeed: idêntico a antes da coluna
    (PhaseKind.REFEED, True): (2242.4, 2242.4, "9abcc6864aacd642"),
    (PhaseKind.REFEED, False): (2242.4, 2242.4, "8b0f5413ad051b6e"),
    # pausa: vale como "sim" (são os valores do "sim" na develop, não os do nulo de antes)
    (PhaseKind.DIET_BREAK, True): (2627.3833, 2627.3833, "d5ec712fa371bc1a"),
    (PhaseKind.DIET_BREAK, False): (2380.9, 2380.9, "5fa95519c4263793"),
}


@pytest.mark.parametrize("kind, weekly_balance", SEM_RESPOSTA)
def test_sem_resposta_o_refeed_fica_como_antes_e_a_pausa_como_sim(kind, weekly_balance):
    comp = _dia(_entradas(fases=_fases(None, kind)), QUI, QUI, _settings(weekly_balance=weekly_balance))
    assert "training_declined" not in comp.context.to_dict()
    assert (round(comp.target.tdee.kcal, 4), round(comp.target.kcal_target.kcal, 4),
            svc.inputs_fingerprint(1, comp)[:16]) == SEM_RESPOSTA[kind, weekly_balance]


def test_rotulo_da_fase_recusada_existe_para_os_dois_tipos_de_periodo():
    for kind in (PhaseKind.REFEED, PhaseKind.DIET_BREAK):
        assert wb.phase_off_reason(kind.value, False) in labels.FORECAST_OFF_PHASE_REASONS
        assert wb.phase_off_reason(kind.value, None) == kind.value


@pytest.mark.parametrize("adaptativo, segue_a_673", [(False, True), (True, False)])
def test_sim_com_ficha_fora_do_modelo_so_volta_a_673_onde_a_ficha_soma(adaptativo, segue_a_673):
    assert wb.maintenance_rule_applies(True, False, 40.0, adaptativo) is segue_a_673
    assert wb.maintenance_rule_applies(True, True, 40.0, adaptativo) is False
    assert wb.maintenance_rule_applies(None, True, 0.0, adaptativo) is True


def test_adaptativo_com_sim_e_ficha_fica_com_a_previsao_do_dia_comum():
    """No adaptativo a ficha não soma: ela não pode levar o "sim" de volta à conta da #673."""
    kw = dict(model_weekdays=MODELO - {QUI.weekday()}, sheet_minutes={QUI: 50.0}, historico=False)
    settings = _settings("adaptive_balance")
    sim = _dia(_entradas(fases=_fases(True), **kw), QUI, SEMANA[1], settings)
    comum = _dia(_entradas(fases=None, **kw), QUI, SEMANA[1], settings)
    assert sim.forecast == comum.forecast and sim.forecast.source == wb.FORECAST_HISTORY


def test_pausa_sem_resposta_em_dia_que_o_modelo_nao_treina_com_ficha_usa_a_ficha():
    kw = dict(model_weekdays=MODELO - {QUI.weekday()}, sheet_minutes={QUI: 50.0}, historico=False)
    nulo = _dia(_entradas(fases=_fases(None, PhaseKind.DIET_BREAK), **kw), QUI, SEMANA[1])
    sim = _dia(_entradas(fases=_fases(True, PhaseKind.DIET_BREAK), **kw), QUI, SEMANA[1])
    assert nulo.forecast.source == wb.FORECAST_SHEET and nulo.forecast.planned_minutes == 50.0
    assert _assinatura(nulo) == _assinatura(sim)


def _livres_depois_de(comp):
    return [d["kcal"] for d in comp.weekly_balance["days"] if not d["fixed"] and not d["phase_fixed"]]


@pytest.mark.parametrize("kind", [PhaseKind.REFEED, PhaseKind.DIET_BREAK])
@pytest.mark.parametrize("diferenca", [500.0, -500.0])  # previsto maior e menor que o real
def test_fase_passada_nao_muda_a_meta_dos_dias_livres(kind, diferenca):
    sabado, settings = SEMANA[5], _settings("explicit_training")  # gasto maior: os livres ficam longe do piso
    confirmado = _dia(_entradas(fases=_fases(None, kind)), sabado, sabado, settings)
    real = confirmado.weekly_balance["days"][3]["kcal"]
    gravadas = {QUI: real + diferenca, SEX: real + diferenca}
    comp = _dia(_entradas(fases=_fases(None, kind), stored_kcal=gravadas), sabado, sabado, settings)
    bloco = comp.weekly_balance
    assert [d["kcal"] for d in bloco["days"][3:5]] == [round(real + diferenca)] * 2
    assert _livres_depois_de(comp) == _livres_depois_de(confirmado)
    assert abs(sum(d["kcal"] for d in bloco["days"]) - bloco["weekly_target_kcal"]) <= 4  # cada dia arredondado
    alvo = bloco["prescribed_weekly_deficit_kcal"] - bloco["phase_discount_kcal"] - bloco["cycle_delta_kcal"]
    assert abs(bloco["target_weekly_deficit_kcal"] - alvo) <= 2


def test_pausa_sem_resposta_e_sem_treino_nao_corta_os_dias_seguintes():
    """De ponta a ponta: a meta do dia supõe o treino; o dia passa sem ele."""
    pausa = PhaseInputs(periods=(PhasePeriod(PhaseKind.DIET_BREAK, QUI, QUI),))
    no_dia = _dia(_entradas(fases=pausa), QUI, QUI)
    gravada = no_dia.target.kcal_target.kcal
    depois = _dia(_entradas(fases=pausa, stored_kcal={QUI: gravada}), SEX, SEX)
    nao_gravada = _dia(_entradas(fases=pausa), SEX, SEX)  # o dia passado com o gasto real
    assert gravada > nao_gravada.weekly_balance["days"][3]["kcal"] + 200  # o treino previsto não aconteceu
    assert depois.weekly_balance["days"][3]["kcal"] == round(gravada)
    assert _livres_depois_de(depois) == _livres_depois_de(nao_gravada)
    assert _livres_depois_de(depois) == _livres_depois_de(no_dia)  # sem corte extra sobre o que se via na quinta
