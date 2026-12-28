"""#695: o refeed e a pausa guardam "vai treinar nesses dias?". "Sim" usa a previsão de um dia comum com a meta na
manutenção; "não" e não informado seguem a #673. Cenário sintético do teste da #673."""

from __future__ import annotations


import pytest

from app import nutrition_days
from app import nutrition_targets_service as svc
from app.domain.nutrition import labels
from app.domain.nutrition import weekly_balance as wb
from app.domain.nutrition.phases import (
    PhaseInputs, PhaseKind, PhasePattern, PhasePeriod, phase_kind_for, training_expected_for,
)
from tests.unit.test_nutricao_refeed_sem_previsao_673 import (
    MODELO, QUI, SEMANA, SEX, _dia, _entradas, _notas_da_previa, _settings,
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


# (TDEE, meta, hash) do refeed/pausa sem resposta, gerados com o código da develop (85ac78c9), antes da coluna.
ANTES_DA_COLUNA = {
    (PhaseKind.REFEED, True): (2242.4, 2242.4, "9abcc6864aacd642"),
    (PhaseKind.REFEED, False): (2242.4, 2242.4, "8b0f5413ad051b6e"),
    (PhaseKind.DIET_BREAK, True): (2242.4, 2242.4, "16d7aa1ba721ac5a"),
    (PhaseKind.DIET_BREAK, False): (2242.4, 2242.4, "232aab9a4f7b9f09"),
}


@pytest.mark.parametrize("kind, weekly_balance", ANTES_DA_COLUNA)
def test_nao_informado_tem_o_hash_de_antes_da_coluna(kind, weekly_balance):
    comp = _dia(_entradas(fases=_fases(None, kind)), QUI, QUI, _settings(weekly_balance=weekly_balance))
    assert "training_declined" not in comp.context.to_dict()
    assert (round(comp.target.tdee.kcal, 4), round(comp.target.kcal_target.kcal, 4),
            svc.inputs_fingerprint(1, comp)[:16]) == ANTES_DA_COLUNA[kind, weekly_balance]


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
