"""#698: cardio que ocupa a maior parte não é treino de força (slot do Modelo, retrato do previsto e média do dia da
semana), só nos modos que somam as atividades importadas; e todo cardio importado que conta substitui o cardio previsto.
Cenário sintético."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta

import pytest

from app import nutrition_planned_training as planned
from app import nutrition_targets_service as svc
from app.domain.nutrition import energy_expenditure as ee
from app.domain.nutrition import neat
from app.domain.nutrition import weekly_balance as wb
from app.domain.nutrition.phases import PhaseInputs, PhaseKind, PhasePeriod
from app.periodization.time_estimate import estimate_slot_time
from tests.unit.test_nutricao_refeed_sem_previsao_673 import _Cursor, _dia, _entradas, _sessao, _settings

SEGUNDA = date(2027, 3, 1)
TERCA, QUINTA, SABADO = (SEGUNDA + timedelta(days=i) for i in (1, 3, 5))


def _forca(series):
    return {"sets_count": series, "reps_target": "10", "rest_seconds": 90}


def _cardio(minutos):
    return {"item_kind": "cardio", "cardio_duration_minutes": minutos}


def _slot(seq, weekday, *items):
    return {"sequence": seq, "weekday": weekday, "slot_type": "normal", "items": list(items)}


# terça: 15 de cardio e força maior; quinta: 50 de cardio e pouca força; sábado: 80 e pouca força
MODELO = {"slots": [
    _slot(1, 2, _cardio(15), _forca(24)),
    _slot(2, 4, _cardio(50), _forca(2)),
    _slot(3, 6, _cardio(80), _forca(2)),
]}


def _minutos(slot, *, cardio=True):
    tempo = estimate_slot_time(slot["items"])
    return (tempo["total_seconds"] - (0 if cardio else tempo["breakdown"]["cardio"])) / 60


def _modelo(monkeypatch):
    """(dias e minutos de sempre, a variante sem os slots de cardio predominante), como o `load_user_inputs` monta."""
    monkeypatch.setattr(svc, "load_template_slots", lambda uid: planned.ModelSlots(MODELO, 7))
    dias, minutos, falhou, modelo = svc._model_weekdays(1)
    assert falhou is False and modelo.has_cardio_slot
    forca = wb.ForecastModel(*svc._weekdays_minutes(modelo.forecast_slots), {})
    return dias, minutos, forca


def test_slot_de_cardio_predominante_nao_preve_forca_e_o_de_forca_fica_inteiro():
    modelo = planned.ModelSlots(MODELO, 7)
    ter, qui, sab = (_minutos(s) for s in MODELO["slots"])
    assert list(modelo) == [(2, True, ter), (4, True, qui), (6, True, sab)]  # proposta do ciclo e rota: intocadas
    assert modelo.forecast_slots == [(2, True, ter), (4, False, qui), (6, False, sab)]
    assert modelo.sheet_slots == [(1, True, ter), (2, True, qui), (3, True, sab)]
    assert modelo.strength_sheet_slots == [(1, True, ter), (2, False, qui), (3, False, sab)]
    assert modelo.has_cardio_slot is True
    so_forca = planned.ModelSlots({"slots": [_slot(1, 2, _cardio(15), _forca(24))]}, 7)
    assert so_forca.forecast_slots == list(so_forca) and so_forca.has_cardio_slot is False


def test_empate_fica_forca():
    assert wb.strength_slot(True, 100.0, 50.0) == (True, 100.0)
    assert wb.strength_slot(True, 100.0, 51.0) == (False, 49.0)


def test_carga_leva_as_duas_variantes_do_modelo_e_das_fichas(monkeypatch):
    monkeypatch.setattr(svc, "load_template_slots", lambda uid: planned.ModelSlots(MODELO, 7))
    fases = PhaseInputs(periods=(PhasePeriod(PhaseKind.REFEED, QUINTA, QUINTA),))
    monkeypatch.setattr(svc, "load_phase_inputs", lambda cur, uid, published=None: fases)
    ficha = {"id": 1, "plan_date": QUINTA.isoformat(), "template_id": 7, "template_slot_sequence": 2}
    entradas = svc.load_user_inputs(_Cursor([ficha]), 1, SEGUNDA, SABADO, SEGUNDA, [_settings("explicit_training")])
    assert entradas.model_weekdays == frozenset({1, 3, 5}) and entradas.strength_model.weekdays == frozenset({1})
    minutos = entradas.strength_model.minutes
    assert minutos[1] > 0 and minutos[3] == 0 and minutos[5] == 0  # os dias de cardio não têm minutos de força
    assert entradas.sheet_minutes == {QUINTA: _minutos(MODELO["slots"][1])} and entradas.strength_model.sheet_minutes == {}


@pytest.mark.parametrize("slot, esperado", [(0, "tudo"), (1, "forca"), (2, "forca")])
def test_retrato_do_previsto_leva_so_a_forca_no_slot_de_cardio(monkeypatch, slot, esperado):
    alvo = MODELO["slots"][slot]
    monkeypatch.setattr(planned, "_resolve_slot", lambda uid: (7, alvo))
    previsto = planned.resolve_suggestion(None, 1, SEGUNDA)
    assert previsto["minutes"] == pytest.approx(_minutos(alvo, cardio=esperado == "tudo"))


def test_slot_so_de_cardio_nao_tem_retrato(monkeypatch):
    monkeypatch.setattr(planned, "_resolve_slot", lambda uid: (7, _slot(1, 6, _cardio(45))))
    with pytest.raises(planned.PlannedTrainingUnavailable):
        planned.resolve_suggestion(None, 1, SEGUNDA)


def _importada(kind, kcal=500.0, sport="Ride", motivo=None, extra=None):
    """`extra` = a sessão gera passos: `kcal` é a sessão inteira e só o extra soma (`net_kcal`)."""
    item = ee.ExtraActivity(kind=kind, calories_kcal=kcal, label=sport, sport_type=sport)
    passos = None if extra is None else neat.StepSession(5000.0, False, kcal, kcal - extra, extra)
    soma = 0.0 if motivo else kcal if extra is None else extra
    return ee.ExtraLine(item, net_kcal=soma, excluded_reason=motivo, step_session=passos)


@pytest.mark.parametrize("forca, linha, conta_como_forca", [
    (25.0, _importada("cardio", 410), False),
    (290.0, _importada("cardio", 140), True),
    (300.0, _importada("cardio", 520, "Walk", extra=180), False),  # a sessão inteira, não só o extra dos passos
])
def test_dia_de_cardio_realizado_pela_maior_parte(forca, linha, conta_como_forca):
    assert wb.strength_day(True, forca, [linha], True) is conta_como_forca
    assert wb.strength_day(True, forca, [linha], False) is True  # dia da semana de força: como antes


def test_dia_realizado_sem_sessao_forca_importada_e_excluida():
    assert wb.strength_day(False, None, [_importada("cardio")], True) is False
    assert wb.strength_day(True, None, [_importada("cardio")], True) is True  # sem kcal de força: segue como antes
    assert wb.strength_day(True, 100.0, [_importada("cardio", motivo="excluded_by_user")], True) is True
    assert wb.strength_day(True, 100.0, [_importada("cardio", 300), _importada("strength", 250)], True) is True
    esteira = _importada("strength", 450, "Treino de força + esteira", extra=50)
    assert wb.strength_day(True, 100.0, [_importada("cardio", 400), esteira], True) is True  # força importada inteira


@pytest.mark.parametrize("forca_app, linhas, conta_como_forca", [
    (250.0, [_importada("cardio", 100, "Walk") for _ in range(3)], True),  # a soma (300) passa, a maior (100) não
    (40.0, [_importada("cardio", 120, "Walk")], False),  # uma caminhada maior que poucos minutos de força
    (40.0, [_importada("cardio", 900)], False),  # pedalada longa
    (200.0, [_importada("strength", 150), _importada("cardio", 300)], True),  # app + importada = 350
    (300.0, [_importada("cardio", 300)], True),  # empate
])
def test_dia_realizado_se_define_pela_maior_atividade(forca_app, linhas, conta_como_forca):
    assert wb.strength_day(True, forca_app, linhas, True) is conta_como_forca


@pytest.mark.parametrize("linha, sobra", [
    (_importada("cardio", sport="Ride"), None),  # sem passos, substitui
    (_importada("cardio", sport="Walk"), None),
    (_importada("strength", sport="WeightTraining"), 300.0),
    (_importada("strength", sport="Treino de força + esteira"), 300.0),  # força vence
    (_importada("other", sport="Yoga"), 300.0),
    (_importada("cardio", motivo="excluded_by_user"), 300.0),
])
def test_cardio_importado_que_conta_substitui_o_previsto(linha, sobra):
    assert neat.reconciled_cardio_forecast(300.0, [linha]) == sobra


def test_previsao_de_cardio_so_aprende_do_que_e_cardio():
    linhas = [_importada("cardio", 400, "Walk", extra=200),
              _importada("strength", 500, "Treino de força + esteira", extra=300)]
    assert neat.cardio_forecast_day_extra(linhas, 0.0) == pytest.approx(400.0)


@pytest.mark.parametrize("previsto, linhas, marca", [
    (300.0, [_importada("cardio")], True),
    (300.0, [_importada("cardio", sport="Walk")], False),  # com passos já substituía
    (300.0, [_importada("cardio", motivo="excluded_by_user")], False),
    (None, [_importada("cardio")], False),
    (300.0, [], False),
])
def test_marcador_do_hash_so_quando_o_cardio_sem_passos_substitui(previsto, linhas, marca):
    assert neat.cardio_forecast_replaced_without_steps(previsto, linhas) is marca


def _atividade(dia, kcal, sport, ident):
    return ee.ExtraActivity(kind="cardio", calories_kcal=kcal, label=sport, duration_seconds=3000, sport_type=sport,
                            start=datetime.combine(dia, datetime.min.time()) + timedelta(hours=18),
                            activity_id=f"{ident}-{dia.isoformat()}")


def _anteriores(dia):
    return [dia - timedelta(weeks=k) for k in (1, 2, 3, 4)]


def _historico(dia, **kw):
    """Quatro semanas do dia da semana de `dia`: a mais recente foi de força; nas outras, pedalada e pouca força."""
    forte, *demais = _anteriores(dia)
    base = dict(
        sessions={forte: [_sessao(forte, 340.0)], **{d: [_sessao(d, 40.0)] for d in demais}},
        extra_activities={d: [_atividade(d, 460.0, "Ride", "r")] for d in demais},
        steps={dia - timedelta(days=i): 6000 for i in range(-10, 60)}, model_minutes={}, fases=None,
    )
    base.update(kw)
    return _entradas(**base)


def test_previsao_do_dia_de_cardio_compara_dias_do_mesmo_tipo(monkeypatch):
    dias, _, forca = _modelo(monkeypatch)
    settings = _settings("explicit_training")
    entradas = _historico(QUINTA, model_weekdays=dias, strength_model=forca)
    comp = _dia(entradas, QUINTA, SEGUNDA, settings)
    cardio = [svc.compute_day_raw(entradas, settings, d, SEGUNDA).target.tdee.kcal for d in _anteriores(QUINTA)[1:]]
    assert comp.context.tdee_override_kcal == pytest.approx(sum(cardio) / 3)
    assert (comp.forecast.source, comp.forecast.sample_size, comp.forecast.day_kind) == (
        wb.FORECAST_HISTORY, 3, wb.FORECAST_DAY_REST
    )


def test_dia_da_semana_de_forca_segue_com_a_pedalada_longa_na_media(monkeypatch):
    dias, _, forca = _modelo(monkeypatch)
    settings = _settings("explicit_training")
    com = _dia(_historico(TERCA, model_weekdays=dias, strength_model=forca), TERCA, SEGUNDA, settings)
    sem = _dia(_historico(TERCA, model_weekdays=dias), TERCA, SEGUNDA, settings)
    assert (com.forecast.sample_size, com.forecast.day_kind) == (4, wb.FORECAST_DAY_TRAINING)
    assert com.forecast == sem.forecast and svc.inputs_fingerprint(1, com) == svc.inputs_fingerprint(1, sem)


@pytest.mark.parametrize("modo, em_dia", [("adaptive_balance", True), ("auto_intervals", False)])
def test_modo_que_nao_soma_atividades_fica_identico_em_kcal_e_hash(monkeypatch, modo, em_dia):
    """Com o dia de cardio previsto pelo histórico, comum e na fase (a ficha é de um slot de cardio)."""
    dias, minutos, forca = _modelo(monkeypatch)
    settings = _settings(modo)
    for fases in (None, PhaseInputs(periods=(PhasePeriod(PhaseKind.REFEED, QUINTA, QUINTA),))):
        kw = dict(model_weekdays=dias, model_minutes=minutos, sheet_minutes={QUINTA: 55.0}, fases=fases,
                  intervals_in_sync=em_dia)
        com = _historico(QUINTA, strength_model=forca, **kw)
        sem = _historico(QUINTA, **kw)  # o caminho de antes do #698: sem variante do Modelo
        for dia in (SEGUNDA + timedelta(days=i) for i in range(7)):
            a, b = _dia(com, dia, SEGUNDA, settings), _dia(sem, dia, SEGUNDA, settings)
            assert (a.target.tdee.kcal, a.target.kcal_target.kcal, a.forecast) == (
                b.target.tdee.kcal, b.target.kcal_target.kcal, b.forecast
            )
            assert svc.inputs_fingerprint(1, a) == svc.inputs_fingerprint(1, b)


# --- pelo serviço: no dia de cardio do Modelo não há força nem cardio previsto por cima do realizado -------------------


def _entradas_do_dia(monkeypatch, dia, pedalada, *, sessao=False, **kw):
    """Caminhadas nas quatro semanas anteriores (padrão regular do cardio previsto) e a pedalada do dia, se houver."""
    dias, minutos, forca = _modelo(monkeypatch)
    extras = {d: [_atividade(d, 380.0, "Walk", "w")] for d in _anteriores(dia)}
    if pedalada:
        extras[dia] = [_atividade(dia, pedalada, "Ride", "r")]
    base = dict(
        extra_activities=extras, sessions={dia: [_sessao(dia, 45.0)]} if sessao else {},
        steps={dia - timedelta(days=i): 6000 for i in range(-2, 60)}, model_weekdays=dias, model_minutes=minutos,
        strength_model=forca, fases=None,
    )
    base.update(kw)
    return _entradas(**base)


@pytest.mark.parametrize("dia, pedalada, sessao", [
    (QUINTA, 175.0, False), (SABADO, 390.0, False),
    (QUINTA + timedelta(weeks=1), 260.0, False), (SABADO + timedelta(weeks=1), 610.0, True),
])
def test_dia_de_cardio_tem_o_mesmo_gasto_no_proprio_dia_e_no_seguinte(monkeypatch, dia, pedalada, sessao):
    entradas = _entradas_do_dia(monkeypatch, dia, pedalada, sessao=sessao)
    mesmo = _dia(entradas, dia, dia)
    assert mesmo.context.cardio_forecast_kcal > 0  # havia previsão; a pedalada (sem passos) a substitui
    assert mesmo.context.planned_training is None and mesmo.context.tdee_override_kcal is None
    seguinte = _dia(entradas, dia, dia + timedelta(days=1))
    assert mesmo.target.tdee.kcal == pytest.approx(seguinte.target.tdee.kcal)
    sem = _dia(_entradas_do_dia(monkeypatch, dia, None, sessao=sessao), dia, dia)
    assert sem.target.tdee.kcal == pytest.approx(
        mesmo.target.tdee.kcal - mesmo.target.extra_activity.kcal + sem.context.cardio_forecast_kcal
    )


@pytest.mark.parametrize("pedalada, marcada", [(390.0, True), (None, False)])
def test_hash_de_hoje_muda_quando_a_pedalada_sem_passos_substitui(monkeypatch, pedalada, marcada):
    comp = _dia(_entradas_do_dia(monkeypatch, SABADO, pedalada), SABADO, SABADO)
    com = svc.inputs_fingerprint(1, comp)
    monkeypatch.setattr(svc.neat_mod, "cardio_forecast_replaced_without_steps", lambda *a: False)
    assert (com != svc.inputs_fingerprint(1, comp)) is marcada


@pytest.mark.parametrize("pedalada, desligado", [(None, "refeed"), (390.0, None)])
def test_no_dia_de_fase_a_pedalada_importada_tambem_substitui_o_previsto(monkeypatch, pedalada, desligado):
    """Ramo `cardio_off` (#673): com o cardio já importado não há previsão que a fase tenha desligado."""
    fases = PhaseInputs(periods=(PhasePeriod(PhaseKind.REFEED, SABADO, SABADO),))
    entradas = _entradas_do_dia(monkeypatch, SABADO, pedalada, fases=fases)
    comp = _dia(entradas, SABADO, SABADO, _settings(weekly_balance=False))
    assert (None if comp.forecast is None else comp.forecast.phase_off) == desligado


@pytest.mark.parametrize("modo", ["explicit_training", "neat_steps"])
def test_modelo_so_de_cardio_mantem_a_semana_prevista_e_nenhum_dia_soma_forca(monkeypatch, modo):
    so_cardio = {"slots": [_slot(1, 4, _cardio(50), _forca(2)), _slot(2, 6, _cardio(80))]}
    monkeypatch.setattr(svc, "load_template_slots", lambda uid: planned.ModelSlots(so_cardio, 7))
    dias, minutos, falhou, modelo = svc._model_weekdays(1)
    forca = wb.ForecastModel(*svc._weekdays_minutes(modelo.forecast_slots), {})
    assert not falhou and forca.weekdays == frozenset() and not any(forca.minutes.values())
    entradas = _entradas(
        sessions={}, extra_activities={}, steps={QUINTA - timedelta(days=i): 6000 for i in range(-10, 60)},
        model_weekdays=dias, model_minutes=minutos, strength_model=forca, fases=None,
    )
    semana = [_dia(entradas, SEGUNDA + timedelta(days=i), SEGUNDA, _settings(modo)) for i in range(7)]
    assert len(semana[0].weekly_balance["days"]) == 7
    assert semana[0].forecast is None  # hoje, fora do Modelo: nada a prever
    for comp in semana[1:]:  # os dias a vir seguem previstos pela média dos dias de descanso, sem minutos do Modelo
        assert (comp.forecast.source, comp.forecast.day_kind, comp.forecast.planned_minutes) == (
            wb.FORECAST_HISTORY, wb.FORECAST_DAY_REST, None
        )
    for comp in semana:
        assert comp.context.planned_training is None and comp.target.training_kcal.kcal is None
        assert comp.target.tdee.kcal == pytest.approx(semana[0].target.tdee.kcal)
    # sem a variante, o slot de quinta contaria como dia de força
    sem = _dia(replace(entradas, strength_model=None), QUINTA, SEGUNDA, _settings(modo))
    assert sem.forecast != semana[3].forecast


def test_slot_de_cardio_e_dia_de_fase_leem_as_fichas_uma_vez(monkeypatch):
    monkeypatch.setattr(svc, "load_template_slots", lambda uid: planned.ModelSlots(MODELO, 7))
    fases = PhaseInputs(periods=(PhasePeriod(PhaseKind.REFEED, TERCA, QUINTA),))
    monkeypatch.setattr(svc, "load_phase_inputs", lambda cur, uid, published=None: fases)
    fichas = [{"id": i, "plan_date": d.isoformat(), "template_id": 7, "template_slot_sequence": i}
              for i, d in ((1, TERCA), (2, QUINTA))]
    cur = _Cursor(fichas)
    entradas = svc.load_user_inputs(cur, 1, SEGUNDA, SABADO, SEGUNDA, [_settings("explicit_training")])
    assert [sql for sql, _ in cur.chamadas].count(planned.SHEETS_SQL) == 1
    assert set(entradas.sheet_minutes) == {TERCA, QUINTA} and set(entradas.strength_model.sheet_minutes) == {TERCA}
