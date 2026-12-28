"""#673: dia de fase de manutenção (refeed/pausa de dieta), hoje ou a vir, não usa previsão pelo histórico (#598),
treino previsto pelo dia da semana do Modelo nem cardio previsto (#606); enquanto o treino está por vir soma a sessão da FICHA do dia. Fixture SINTÉTICA
com a estrutura do caso real (semana de 21 a 27/12/2026, refeed em 24 e 25). Donos: `weekly_balance`, `neat`, `labels`.
#695: a pausa de dieta só cai nesta regra com "não vou treinar"; sem resposta ela supõe o treino."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta

import pytest

from app import nutrition_days, nutrition_plans
from app import nutrition_planned_training as planned
from app import nutrition_targets_service as svc
from app.domain.nutrition import daily_target as dt
from app.domain.nutrition import energy_expenditure as ee
from app.domain.nutrition import labels, neat
from app.domain.nutrition import plan as plan_mod
from app.domain.nutrition import weekly_balance as wb
from app.domain.nutrition.daily_target import SessionFacts
from app.domain.nutrition.phases import PhaseInputs, PhaseKind, PhasePeriod
from app.domain.nutrition.subject import Reading, SubjectSeries
from app.nutrition_energy_service import WeightReading
from app.periodization.time_estimate import estimate_slot_time

SEG = date(2026, 12, 21)
SEMANA = [SEG + timedelta(days=i) for i in range(7)]
QUI, SEX = SEMANA[3], SEMANA[4]  # 24 e 25/12
REFEED = PhaseInputs(periods=(PhasePeriod(PhaseKind.REFEED, QUI, SEX),))
MODELO = frozenset({0, 2, 3, 4})  # seg, qua, qui, sex


def _settings(mode: str = "neat_steps", *, strategy: str = "cutting", weekly_balance: bool = True, **extra):
    kw = dict(extra)
    if mode == "neat_steps":
        kw.setdefault("kcal_per_step", 0.0275)
    if strategy == "cutting":
        kw.setdefault("weekly_rate_share", 0.005)
    v = plan_mod.build_plan_settings(
        strategy=strategy, tdee_mode=mode, activity_level="moderate", weekly_balance=weekly_balance, **kw
    )
    assert v.ok, v.errors
    return v.settings


def _sessao(dia: date, kcal: float = 500.0) -> SessionFacts:
    return SessionFacts(calories_kcal=kcal, duration_seconds=3600, start=datetime.combine(dia, datetime.min.time()))


def _caminhada(dia: date) -> ee.ExtraActivity:
    return ee.ExtraActivity(kind="cardio", calories_kcal=320.0, label="Walk", duration_seconds=3600,
                            start=datetime.combine(dia, datetime.min.time()) + timedelta(hours=7),
                            activity_id=f"w-{dia.isoformat()}", sport_type="Walk")


def _entradas(*, fases=REFEED, historico: bool = True, **kw) -> svc.UserInputs:
    """Seg e qua treinadas na semana; 3 quintas e 3 sextas anteriores com treino e caminhada (padrão regular do #606)."""
    series = SubjectSeries(
        sex="male", birth_date=date(1990, 1, 1), height_cm=180.0, activity_level="moderate",
        weight=(WeightReading(90.0, date(2026, 11, 1), None, None),),
        bioimpedance_body_fat=(Reading(15.0, date(2026, 11, 1)),),
    )
    sessoes = {SEMANA[0]: [_sessao(SEMANA[0])], SEMANA[2]: [_sessao(SEMANA[2])]}
    extras = {}
    if historico:
        for dia in (QUI, SEX):
            for k in (1, 2, 3):
                anterior = dia - timedelta(weeks=k + (1 if dia == QUI else 0))
                sessoes[anterior] = [_sessao(anterior)]
                extras[anterior] = [_caminhada(anterior)]
    base = dict(
        series=series, sessions=sessoes, extra_activities=extras, steps={SEX - timedelta(days=i): 8000 for i in range(60)},
        intervals_in_sync=True, balance_loaded=True, cardio_history_loaded=True, phase_inputs=fases,
        model_weekdays=MODELO, model_minutes={d: 60.0 for d in MODELO},
    )
    base.update(kw)
    return svc.UserInputs(**base)


def _dia(entradas, dia, hoje, settings=None):
    return svc.compute_day(entradas, settings or _settings(), dia, hoje)


def _sem_previsao(comp):
    """Gasto do NEAT só com TMB e passos."""
    ctx, meta = comp.context, comp.target
    assert ctx.tdee_override_kcal is None and ctx.cardio_forecast_kcal is None and ctx.planned_training is None
    assert meta.tdee.kcal == pytest.approx(meta.bmr.kcal + meta.tdee.neat.neat_kcal)


def _notas_da_previa(comp, hoje):
    return {n["code"]: n["label"] for n in nutrition_plans._target_detail(comp, hoje)["tdee_breakdown"]["notes"]}


# --- linha de base: sem fase, plano de manutenção, sem equilíbrio e sem cardio previsto, dia passado ---------------------
# (tdee, kcal da estratégia, hash das entradas) dos 7 dias, gerados com o código ANTES do #673 (origin/develop b1f03620).

MODOS = ("explicit_training", "auto_intervals", "neat_steps", "adaptive_balance")


def _cenario(modo: str, nome: str):
    if nome == "sem_fase":
        return _entradas(fases=None), _settings(modo), SEX
    if nome == "manutencao":
        return _entradas(), _settings(modo, strategy="maintenance"), SEX
    if nome == "sem_equilibrio":
        return _entradas(historico=False), _settings(modo, weekly_balance=False), SEX
    return _entradas(), _settings(modo), SEX + timedelta(days=7)  # passado


LINHA_DE_BASE: dict[str, list[tuple[float, float, str]]] = {
    "explicit_training|sem_fase": [(3331.36, 2939.6744, "23dfec50de449bbd"), (2831.36, 2439.6744, "3198dc9f629eed56"), (3331.36, 2939.6744, "ebce192a29c3a388"), (2831.36, 2439.6744, "4868f8c82099ded4"), (3651.36, 2987.0, "ffde423ecad9146b"), (2831.36, 2576.0, "6ec2b8c34edf8c1a"), (2831.36, 2576.0, "de9853ec2ff471d7")],
    "explicit_training|manutencao": [(3331.36, 3331.36, "d4e27396b3782e23"), (2831.36, 2831.36, "d9bbe3fa9bb7c5f2"), (3331.36, 3331.36, "b70611ef95961452"), (2831.36, 2831.36, "93ea863a7bb5fc8a"), (3651.36, 3378.0, "090fe05601ca1983"), (2831.36, 2968.0, "44df912e74f10c5b"), (2831.36, 2968.0, "386dd816d9550843")],
    "explicit_training|sem_equilibrio": [(3331.36, 2939.6744, "b8ee8416b2ca498b"), (2831.36, 2439.6744, "dd275edf5f1e291e"), (3331.36, 2939.6744, "dbb5aa7252974ccf"), (2831.36, 2831.36, "af73318aed048d17"), (2831.36, 2831.36, "4c75961d16fec966"), (2831.36, 2439.6744, "214a229a5b8d95d5"), (2831.36, 2439.6744, "bce882a592c60c0c")],
    "explicit_training|passado": [(3331.36, 2939.6744, "23dfec50de449bbd"), (2831.36, 2439.6744, "3198dc9f629eed56"), (3331.36, 2939.6744, "ebce192a29c3a388"), (2831.36, 2831.36, "ea111986a3d0888d"), (2831.36, 2831.36, "2f792e39aad3ee81"), (2831.36, 2439.6744, "04d7865350d2469d"), (2831.36, 2439.6744, "064fb9fa0c8a7d61")],
    "auto_intervals|sem_fase": [(3331.36, 2939.6744, "f17462d1b0070ac5"), (2831.36, 2439.6744, "dc8bc6d7555e245f"), (3331.36, 2939.6744, "8e4974cdf619c7d8"), (2831.36, 2439.6744, "3237fa04f1d938de"), (3651.36, 2987.0, "d1c14c009bd703af"), (2831.36, 2576.0, "c620bcf5bdb3912f"), (2831.36, 2576.0, "f563667bb4049da5")],
    "auto_intervals|manutencao": [(3331.36, 3331.36, "49d80adda3a96948"), (2831.36, 2831.36, "8e9ee2c52ae82eaf"), (3331.36, 3331.36, "ede3e8a958da898a"), (2831.36, 2831.36, "099d49f4a63e3442"), (3651.36, 3378.0, "803d568d02fa9a46"), (2831.36, 2968.0, "6e38a2d60c4e142e"), (2831.36, 2968.0, "e4bd9535bd30b49a")],
    "auto_intervals|sem_equilibrio": [(3331.36, 2939.6744, "36e0f58bf21af334"), (2831.36, 2439.6744, "03c8623cbd425276"), (3331.36, 2939.6744, "2053e6ab5030cb82"), (2831.36, 2831.36, "790f134a4156c4fd"), (2831.36, 2831.36, "74bc9f8318cec933"), (2831.36, 2439.6744, "1c7928d3974aa7e2"), (2831.36, 2439.6744, "c8f4346a7244daa0")],
    "auto_intervals|passado": [(3331.36, 2939.6744, "f17462d1b0070ac5"), (2831.36, 2439.6744, "dc8bc6d7555e245f"), (3331.36, 2939.6744, "8e4974cdf619c7d8"), (2831.36, 2831.36, "9250c53ca9a228b3"), (2831.36, 2831.36, "c4fa7a045971bae5"), (2831.36, 2439.6744, "6696c64e3c6d6f80"), (2831.36, 2439.6744, "15da08db9f08cde0")],
    "neat_steps|sem_fase": [(2488.8833, 2097.1977, "bbf783fe87266a66"), (2242.4, 2022.4, "ceb0868d154c1851"), (2488.8833, 2097.1977, "9a76b3c6c61bd5f2"), (2242.4, 2022.4, "e51c0e37be753479"), (2627.3833, 2222.0, "2979b688be827341"), (2242.4, 2029.0, "f5ac95a293771100"), (2242.4, 2029.0, "1ad99d423821d76e")],
    "neat_steps|manutencao": [(2488.8833, 2488.8833, "ded9bf5458e4604d"), (2242.4, 2242.4, "c3d8f5e3e49fc3fc"), (2488.8833, 2488.8833, "f4854b91bd92e8e5"), (2242.4, 2242.4, "8247bdc4e1e6104f"), (2627.3833, 2498.0, "4f58b4c908c5adba"), (2242.4, 2307.0, "d2c8c83449819e88"), (2242.4, 2307.0, "3c69f296b7676e9d")],
    "neat_steps|sem_equilibrio": [(2488.8833, 2097.1977, "3f094a7629cedd1a"), (2242.4, 2022.4, "a7b18c2ec357eae8"), (2488.8833, 2097.1977, "7ddd4f90049b2357"), (2242.4, 2242.4, "586c147476223d82"), (2242.4, 2242.4, "75b9679185fc2817"), (2242.4, 2022.4, "33995da8da81a5ef"), (2242.4, 2022.4, "c96ee71531fc4db9")],
    "neat_steps|passado": [(2488.8833, 2097.1977, "bbf783fe87266a66"), (2242.4, 2022.4, "ceb0868d154c1851"), (2488.8833, 2097.1977, "9a76b3c6c61bd5f2"), (2242.4, 2242.4, "e9003f6ff2f0cd4e"), (2242.4, 2242.4, "b55a20306360e913"), (2242.4, 2022.4, "83bf52d647772f25"), (2242.4, 2022.4, "b7fc977b8607eff0")],
    "adaptive_balance|sem_fase": [(2426.9, 2035.2144, "624f78c1b6ede27e"), (2426.9, 2035.2144, "35de820b06fe76d7"), (2426.9, 2035.2144, "e271939ba257281b"), (2426.9, 2035.2144, "86975478a952ac99"), (2426.9, 2036.0, "ea5d46834526fecc"), (2426.9, 2035.0, "d6913ce6fa8e44a4"), (2426.9, 2035.0, "7fc1ae0f8e39c087")],
    "adaptive_balance|manutencao": [(2426.9, 2426.9, "c1174cabb78255c1"), (2426.9, 2426.9, "dbe33f32bdc2df70"), (2426.9, 2426.9, "60b77f7410b3fde2"), (2426.9, 2426.9, "03c446c8b85f9be9"), (2426.9, 2427.0, "1ac74998ba88bbf8"), (2426.9, 2427.0, "0ce02b4684060dd6"), (2426.9, 2427.0, "cfa03d2a2762ce8c")],
    "adaptive_balance|sem_equilibrio": [(2426.9, 2035.2144, "323bdd26df66601f"), (2426.9, 2035.2144, "ab3d0d2ccdfb71b8"), (2426.9, 2035.2144, "dbbaa9c4f07db9c0"), (2426.9, 2426.9, "c5f4e032d642fb50"), (2426.9, 2426.9, "02ffc287af03497c"), (2426.9, 2035.2144, "8d7aaeeff70fe74b"), (2426.9, 2035.2144, "d2f821d08013b04d")],
    "adaptive_balance|passado": [(2426.9, 2035.2144, "624f78c1b6ede27e"), (2426.9, 2035.2144, "35de820b06fe76d7"), (2426.9, 2035.2144, "e271939ba257281b"), (2426.9, 2426.9, "f4bae0f9f99ed357"), (2426.9, 2426.9, "2df2a907c27da585"), (2426.9, 2035.2144, "5df661d6ee8f58db"), (2426.9, 2035.2144, "b5706f0e0bc5e2a7")],
}


@pytest.mark.parametrize("chave", sorted(LINHA_DE_BASE))
def test_fora_da_regra_kcal_contexto_e_hash_identicos_a_linha_de_base(chave):
    entradas, settings, hoje = _cenario(*chave.split("|"))
    # fichas presentes em todos os dias não podem mudar nada fora da regra
    entradas = replace(entradas, sheet_minutes={d: 90.0 for d in SEMANA})
    obtido = []
    for dia in SEMANA:
        comp = svc.compute_day(entradas, settings, dia, hoje)
        assert comp.forecast is None or comp.forecast.phase_off is None
        obtido.append((round(comp.target.tdee.kcal, 4), round(comp.target.kcal_target.kcal, 4),
                       svc.inputs_fingerprint(1, comp)[:16]))
    assert obtido == LINHA_DE_BASE[chave]


# --- 25/12: refeed sem ficha ----------------------------------------------------------------------------------------


def test_refeed_sem_ficha_conta_tmb_e_passos_e_avisa():
    comp = _dia(_entradas(), SEX, SEX)
    _sem_previsao(comp)
    assert comp.target.kcal_target.kcal == pytest.approx(comp.target.tdee.kcal)  # manutenção
    assert (comp.forecast.source, comp.forecast.phase_off) == (wb.FORECAST_BASE, "refeed")
    assert _notas_da_previa(comp, SEX)[labels.FORECAST_OFF_NOTE_CODE] == (
        "Previsão pelo histórico: desligada (refeed programado). O gasto conta a TMB, os passos e o treino só com ficha "
        'para o dia, marcado em "Vou treinar hoje" ou depois de registrado.'
    )
    assert comp.target.tdee.kcal < LINHA_DE_BASE["neat_steps|sem_fase"][4][0]  # sem a média das sextas


def test_marcador_gravado_volta_como_nota_no_detalhe_do_dia():
    comp = _dia(_entradas(), SEX, SEX)
    gravado = svc._upsert_params(1, 1, comp, svc.inputs_fingerprint(1, comp))[svc.UPSERT_COLUMNS.index("inputs_json")]
    assert gravado["forecast"] == {"source": "base", "phase_off": "refeed"}
    assert "tdee_override_kcal" not in gravado["day_context"]
    meta = {"tdee_basis": "neat_steps", "extra_activity": None}
    registro = svc.StoredEnergy(gravado["tdee"], None, gravado["forecast"])
    detalhe = nutrition_days.energy_detail(None, 1, SEX, SEX, meta, entradas=None, gravado_lido=registro)
    assert "forecast" not in detalhe  # não é o selo "Previsto pelo histórico"
    assert [n["code"] for n in detalhe["breakdown"]["notes"]] == [labels.FORECAST_OFF_NOTE_CODE]


# --- 24/12: refeed com ficha ----------------------------------------------------------------------------------------


def test_refeed_com_ficha_soma_os_minutos_do_slot_e_nao_a_media():
    comp = _dia(_entradas(sheet_minutes={QUI: 75.0}), QUI, QUI)
    assert comp.forecast.source == wb.FORECAST_SHEET and comp.forecast.planned_minutes == 75.0
    assert comp.context.tdee_override_kcal is None and comp.context.cardio_forecast_kcal is None
    assert comp.context.planned_training == dt.PlannedTraining(75.0, wb.FORECAST_PLANNED_TRAINING_SOURCE, None)
    treino = comp.target.planned_training_kcal
    assert treino > 0 and comp.target.tdee.kcal == pytest.approx(
        comp.target.bmr.kcal + comp.target.tdee.neat.neat_kcal + treino
    )
    assert comp.target.kcal_target.kcal == pytest.approx(comp.target.tdee.kcal)
    assert comp.context.is_training_day is False


def test_retrato_de_hoje_tem_precedencia_sobre_a_ficha():
    retrato = dt.PlannedTraining(40.0, dt.PLANNED_TRAINING_SOURCES[0])
    comp = _dia(_entradas(sheet_minutes={QUI: 75.0}, planned_training=retrato), QUI, QUI)
    assert comp.context.planned_training == retrato  # nunca somam
    assert comp.context.tdee_override_kcal is None and comp.context.cardio_forecast_kcal is None


@pytest.mark.parametrize("dias_modelo", [None, frozenset({0})])
def test_ficha_vale_mesmo_sem_o_modelo_treinar_no_dia(dias_modelo):
    comp = _dia(_entradas(model_weekdays=dias_modelo, sheet_minutes={SEX: 45.0}), SEX, SEX)
    assert comp.context.planned_training.minutes == 45.0


def test_sem_nada_que_teria_entrado_nao_ha_nota():
    comp = _dia(_entradas(historico=False, model_weekdays=frozenset({0})), SEX, SEX)
    _sem_previsao(comp)
    assert comp.forecast is None
    assert labels.FORECAST_OFF_NOTE_CODE not in _notas_da_previa(comp, SEX)


# --- pausa de dieta, refeed a vir, dia realizado --------------------------------------------------------------------


def test_pausa_de_dieta_sem_treino_vale_hoje_e_nos_dias_a_vir():
    """#695: sem resposta a pausa supõe treino; a regra da #673 fica para quem respondeu "não"."""
    pausa = PhaseInputs(periods=(PhasePeriod(PhaseKind.DIET_BREAK, SEMANA[2], SEMANA[6], False),))
    entradas = _entradas(fases=pausa, sessions={})
    for dia in SEMANA[2:]:
        comp = _dia(entradas, dia, SEMANA[2])
        assert comp.context.tdee_override_kcal is None and comp.context.planned_training is None
        assert comp.context.cardio_forecast_kcal is None
    assert "você informou que não vai treinar nesta pausa de dieta" in _notas_da_previa(_dia(entradas, SEMANA[2], SEMANA[2]), SEMANA[2])[
        labels.FORECAST_OFF_NOTE_CODE]


def test_refeed_a_vir_na_semana_e_ficha_futura():
    entradas = _entradas(sheet_minutes={QUI: 75.0})
    quinta, sexta = _dia(entradas, QUI, SEG), _dia(entradas, SEX, SEG)
    assert quinta.context.planned_training.minutes == 75.0
    _sem_previsao(sexta)
    assert sexta.forecast.phase_off == "refeed"


def test_modelo_sem_ficha_nao_usa_o_treino_previsto_pelos_minutos():
    comp = _dia(_entradas(historico=False), SEX, SEG)
    _sem_previsao(comp)
    assert comp.forecast.phase_off == "refeed"  # o previsto pelos minutos do Modelo teria entrado


def _forca(dia: date, kcal=300.0) -> ee.ExtraActivity:
    return ee.ExtraActivity(kind="strength", calories_kcal=kcal, label="Weights", duration_seconds=3600,
                            start=datetime.combine(dia, datetime.min.time()) + timedelta(hours=9),
                            activity_id=f"s-{dia.isoformat()}", sport_type="WeightTraining")


def _no_dia(entradas, dia, *, sessao=None, importada=None):
    if sessao is not None:
        entradas = replace(entradas, sessions={**entradas.sessions, dia: [sessao]})
    if importada is not None:
        entradas = replace(entradas, extra_activities={**entradas.extra_activities, dia: [importada]})
    return entradas


@pytest.mark.parametrize("retrato", [None, dt.PlannedTraining(40.0, dt.PLANNED_TRAINING_SOURCES[0])])
def test_caminhada_importada_nao_apaga_a_ficha(retrato):
    """O retrato cai pela caminhada (ADR 0059) e a ficha passa a valer (nunca somam)."""
    entradas = _no_dia(_entradas(sheet_minutes={QUI: 75.0}, planned_training=retrato), QUI, importada=_caminhada(QUI))
    comp = _dia(entradas, QUI, QUI)
    meta = comp.target
    assert comp.context.tdee_override_kcal is None and comp.context.cardio_forecast_kcal is None
    assert comp.context.planned_training.minutes == 75.0
    assert meta.extra_activity.kcal > 0 and meta.planned_training_kcal > 0
    assert meta.tdee.kcal == pytest.approx(
        meta.bmr.kcal + meta.tdee.neat.neat_kcal + meta.extra_activity.kcal + meta.planned_training_kcal
    )
    assert labels.FORECAST_OFF_NOTE_CODE in _notas_da_previa(comp, QUI)


@pytest.mark.parametrize("feito", [{"sessao": _sessao(QUI, 400.0)}, {"importada": _forca(QUI)}])
def test_forca_feita_gasto_real_sem_ficha_e_sem_cardio_previsto(feito):
    entradas = _no_dia(_entradas(sheet_minutes={QUI: 75.0}, historico=False), QUI, **feito)
    comp = _dia(entradas, QUI, QUI)
    meta = comp.target
    assert comp.context.tdee_override_kcal is None and comp.context.planned_training is None
    assert comp.context.cardio_forecast_kcal is None and not meta.planned_training_kcal
    assert meta.tdee.kcal > meta.bmr.kcal + meta.tdee.neat.neat_kcal
    assert labels.FORECAST_OFF_NOTE_CODE not in _notas_da_previa(comp, QUI)


def test_forca_importada_sem_kcal_nao_conta_e_a_ficha_fica():
    entradas = _no_dia(_entradas(sheet_minutes={QUI: 75.0}), QUI, importada=_forca(QUI, kcal=None))
    assert _dia(entradas, QUI, QUI).context.planned_training.minutes == 75.0


def test_caminhada_e_depois_a_sessao_contam_o_gasto_real():
    entradas = _no_dia(_entradas(sheet_minutes={QUI: 75.0}), QUI, sessao=_sessao(QUI, 400.0), importada=_caminhada(QUI))
    comp = _dia(entradas, QUI, QUI)
    meta = comp.target
    assert comp.context.tdee_override_kcal is None and comp.context.planned_training is None
    assert comp.context.cardio_forecast_kcal is None and not meta.planned_training_kcal
    assert meta.tdee.kcal == pytest.approx(
        meta.bmr.kcal + meta.tdee.neat.neat_kcal + meta.extra_activity.kcal + meta.training_kcal.kcal
    )
    assert labels.FORECAST_OFF_NOTE_CODE not in _notas_da_previa(comp, QUI)


@pytest.mark.parametrize("weekly_balance", [True, False])
def test_depois_do_treino_o_cardio_previsto_nao_volta(weekly_balance):
    settings = _settings(weekly_balance=weekly_balance)
    sessao = _sessao(SEX, 400.0)
    antes = svc.compute_day(_no_dia(_entradas(fases=None), SEX, sessao=sessao), settings, SEX, SEX)
    comp = svc.compute_day(_no_dia(_entradas(), SEX, sessao=sessao), settings, SEX, SEX)
    assert antes.context.cardio_forecast_kcal > 0  # fora da fase ele vale mesmo depois do treino
    assert comp.context.cardio_forecast_kcal is None
    assert comp.target.tdee.kcal == pytest.approx(antes.target.tdee.kcal - antes.target.tdee.neat.cardio_forecast_kcal)
    assert labels.FORECAST_OFF_NOTE_CODE in _notas_da_previa(comp, SEX)  # o cardio previsto teria entrado


@pytest.mark.parametrize("feito", [
    {"importada": _caminhada(QUI)}, {"importada": _forca(QUI)}, {"sessao": _sessao(QUI, 400.0)},
])
def test_semana_coerente_com_o_refeed_em_andamento(feito):
    entradas = _no_dia(_entradas(sheet_minutes={QUI: 75.0}), QUI, **feito)
    comps = [_dia(entradas, d, QUI) for d in SEMANA]
    bloco = comps[0].weekly_balance
    quinta = comps[3]
    assert bloco["days"][3]["phase_fixed"]
    assert quinta.target.kcal_target.kcal == pytest.approx(quinta.target.tdee.kcal)  # manutenção do gasto do dia
    gastos = sum(c.target.tdee.kcal for c in comps)
    finais = sum(c.target.macros.kcal for c in comps)
    assert abs(bloco["target_weekly_deficit_kcal"] - (gastos - finais)) <= 1
    alvo = bloco["prescribed_weekly_deficit_kcal"] - bloco["phase_discount_kcal"]
    assert abs(bloco["target_weekly_deficit_kcal"] - alvo) <= 7


def test_dia_sem_equilibrio_desliga_so_o_cardio_previsto_e_avisa():
    settings = _settings(weekly_balance=False)
    antes = svc.compute_day(_entradas(fases=None), settings, SEX, SEX)
    comp = svc.compute_day(_entradas(sheet_minutes={SEX: 75.0}), settings, SEX, SEX)
    assert antes.context.cardio_forecast_kcal > 0
    _sem_previsao(comp)  # sem o equilíbrio a ficha não entra
    assert comp.forecast.phase_off == "refeed"
    nota = _notas_da_previa(comp, SEX)[labels.FORECAST_OFF_NOTE_CODE]
    assert "ficha" not in nota and "Vou treinar hoje" in nota


# --- modos ----------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("modo", ["explicit_training", "auto_intervals"])
def test_explicito_e_automatico(modo):
    sem = _dia(_entradas(), SEX, SEX, _settings(modo))
    com = _dia(_entradas(sheet_minutes={SEX: 75.0}), SEX, SEX, _settings(modo))
    assert sem.context.tdee_override_kcal is None and sem.context.planned_training is None
    assert com.target.tdee.kcal == pytest.approx(sem.target.tdee.kcal + com.target.planned_training_kcal)
    nota = _notas_da_previa(sem, SEX)[labels.FORECAST_OFF_NOTE_CODE]
    assert "passos" not in nota and "ficha" in nota


def test_adaptativo_nao_soma_a_ficha_nem_acende_aviso_de_previsto():
    comp = _dia(_entradas(sheet_minutes={SEX: 75.0}), SEX, SEX, _settings("adaptive_balance"))
    assert comp.context.tdee_override_kcal is None and comp.context.planned_training is None
    assert not {dt.LIMIT_TRAINING_PLANNED, dt.LIMIT_TRAINING_PLANNED_HISTORY_SHORT} & set(comp.target.limitations)
    nota = _notas_da_previa(comp, SEX)[labels.FORECAST_OFF_NOTE_CODE]
    assert "ficha" not in nota and "passos" not in nota


def test_automatico_sem_sincronizacao_texto_proprio_e_ficha_nao_soma():
    """O treino já está no fator; o que sai é a média do histórico, que aqui difere porque o peso mudou."""
    series = _entradas().series
    peso = (WeightReading(92.0, date(2026, 11, 1), None, None), WeightReading(90.0, date(2026, 12, 20), None, None))
    entradas = _entradas(intervals_in_sync=False, series=replace(series, weight=peso))
    settings = _settings("auto_intervals")
    antes = _dia(replace(entradas, phase_inputs=None), SEX, SEX, settings)
    sem = _dia(entradas, SEX, SEX, settings)
    com = _dia(replace(entradas, sheet_minutes={SEX: 75.0}), SEX, SEX, settings)
    assert antes.target.tdee.kcal - sem.target.tdee.kcal > 1
    assert com.target.tdee.kcal == pytest.approx(sem.target.tdee.kcal)
    assert dt.LIMIT_TRAINING_PLANNED not in com.target.limitations
    for comp in (sem, com):
        assert _notas_da_previa(comp, SEX)[labels.FORECAST_OFF_NOTE_CODE] == (
            "Previsão pelo histórico: desligada (refeed programado). O gasto conta o fator de atividade, que já inclui o "
            "treino; a ficha do dia não soma."
        )


@pytest.mark.parametrize("modo", ["explicit_training", "auto_intervals"])
@pytest.mark.parametrize("importada", [_caminhada(QUI), _forca(QUI)], ids=["caminhada", "forca"])
def test_ficha_e_atividade_importada_nao_contam_a_sessao_duas_vezes(modo, importada):
    settings = _settings(modo)

    def dia(**kw):
        ficha = {QUI: 75.0} if kw.get("ficha") else {}
        entradas = _no_dia(_entradas(sheet_minutes=ficha), QUI, importada=importada if kw.get("feito") else None)
        return _dia(entradas, QUI, QUI, settings).target

    nada, so_ficha, so_feito, ambos = dia(), dia(ficha=True), dia(feito=True), dia(ficha=True, feito=True)
    previsto = so_ficha.tdee.kcal - nada.tdee.kcal
    extra = so_feito.tdee.kcal - nada.tdee.kcal
    assert previsto > 0 and extra > 0 and extra == pytest.approx(ambos.extra_activity.kcal)
    if importada.kind == "cardio":  # soma o próprio gasto e a ficha continua
        assert ambos.tdee.kcal == pytest.approx(nada.tdee.kcal + extra + previsto)
    else:  # a força feita substitui a ficha
        assert not ambos.planned_training_kcal and ambos.tdee.kcal == pytest.approx(so_feito.tdee.kcal)


# --- semana: dias de corte e déficit --------------------------------------------------------------------------------


@pytest.mark.parametrize("hoje, antes", [
    # kcal da semana ANTES do #673 (mesmas entradas): os índices 0, 1, 2, 5 e 6 são dias de corte
    (QUI, [2097, 2022, 2097, 2627, 2627, 2023, 2022]),
    (SEX, [2097, 2022, 2097, 2242, 2627, 2023, 2022]),
])
def test_dias_de_corte_iguais_e_deficit_coerente(hoje, antes):
    entradas = _entradas(sheet_minutes={QUI: 75.0})
    comps = [_dia(entradas, d, hoje) for d in SEMANA]
    bloco = comps[0].weekly_balance
    kcal = [d["kcal"] for d in bloco["days"]]
    # folga de 1 kcal: dia de corte colado no piso (TMB) oscila no arredondamento de `distribute`
    assert [kcal[i] for i in (0, 1, 2, 5, 6)] == pytest.approx([antes[i] for i in (0, 1, 2, 5, 6)], abs=1)
    assert kcal[4] < antes[4] and bloco["days"][4]["phase_fixed"]
    gastos = sum(c.target.tdee.kcal for c in comps)
    finais = sum(c.target.macros.kcal for c in comps)
    assert abs(bloco["target_weekly_deficit_kcal"] - (gastos - finais)) <= 1
    alvo = bloco["prescribed_weekly_deficit_kcal"] - bloco["phase_discount_kcal"]
    assert abs(bloco["target_weekly_deficit_kcal"] - alvo) <= 7
    assert abs(sum(kcal) - bloco["weekly_target_kcal"]) <= 7
    # com ou sem ficha no refeed, os dias de corte são exatamente os mesmos (#623: o dia de fase fica fora da redistribuição)
    sem_ficha = _dia(_entradas(), SEMANA[0], hoje).weekly_balance
    assert [sem_ficha["days"][i]["kcal"] for i in (0, 1, 2, 5, 6)] == [kcal[i] for i in (0, 1, 2, 5, 6)]


# --- leitura da ficha -----------------------------------------------------------------------------------------------


MODELO_ATIVO = {"slots": [
    {"sequence": 1, "weekday": 1, "slot_type": "normal", "items": []},
    {"sequence": 2, "weekday": 5, "slot_type": "normal", "items": []},
    {"sequence": 3, "weekday": 6, "slot_type": "normal", "items": []},
]}


def _modelo():
    modelo = planned.ModelSlots(MODELO_ATIVO, 7)
    modelo.sheet_slots = [(1, True, 75.0), (2, True, 45.0), (3, True, 0.0)]
    return modelo


class _Cursor:
    def __init__(self, linhas=(), erro=None):
        self.linhas, self.erro, self.chamadas = list(linhas), erro, []

    def execute(self, sql, params=None):
        self.chamadas.append((sql, params))
        if self.erro:
            raise self.erro

    def fetchall(self):
        return self.linhas

    def fetchone(self):
        return None


def test_slots_da_ficha_saem_do_slot_certo_e_o_descanso_com_cardio_nao_conta():
    def item(series):
        return {"sets_count": series, "reps_target": "10", "rest_seconds": 90}

    slots = [
        {"sequence": 10, "weekday": 1, "slot_type": "normal", "items": [item(3)]},
        {"sequence": 20, "weekday": 2, "slot_type": "descanso",
         "items": [{"item_kind": "cardio", "cardio_duration_minutes": 50}]},
        {"sequence": 30, "weekday": 5, "slot_type": "normal", "items": [item(8)]},
    ]
    minutos = [estimate_slot_time(s["items"])["total_seconds"] / 60 for s in slots]
    assert minutos[1] == 50 and 0 < minutos[0] < minutos[2]
    modelo = planned.ModelSlots({"slots": slots}, 7)
    assert modelo.sheet_slots == [(10, True, minutos[0]), (20, False, 50.0), (30, True, minutos[2])]
    fichas = [_ficha(QUI, 20, id=1), _ficha(SEX, 30, id=2)]
    assert wb.sheet_minutes_by_date(fichas, 7, modelo.sheet_slots) == {SEX: minutos[2]}


def _ficha(dia, sequencia=1, template_id=7, id=1):
    return {"id": id, "plan_date": dia.isoformat(), "template_id": template_id, "template_slot_sequence": sequencia}


def test_descanso_criado_depois_nao_esconde_o_treino_e_o_maior_id_vence():
    slots = [(1, True, 75.0), (2, True, 45.0), (3, False, 50.0), (4, True, 0.0)]
    # fora da ordem de id: quem decide é o id, não a posição; descanso e slot sem minutos são os mais novos
    fichas = [_ficha(QUI, 2, id=12), _ficha(QUI, 3, id=30), _ficha(QUI, 1, id=11), _ficha(QUI, 4, id=31)]
    assert wb.sheet_minutes_by_date(fichas, 7, slots) == {QUI: 45.0}
    assert wb.sheet_minutes_by_date([{**fichas[0], "plan_date": QUI}], 7, slots) == {QUI: 45.0}  # PyMySQL devolve date


def test_ficha_filtra_usuario_e_nao_executada_e_ignora_as_que_nao_contam():
    cur = _Cursor([
        _ficha(QUI), _ficha(SEX, 2), _ficha(SEX, 1, template_id=8, id=2), _ficha(SEX, 9, id=3),  # outro Modelo, sem slot
        _ficha(SEMANA[5], 3), _ficha(SEMANA[6], None), _ficha(SEMANA[6], 1, template_id=None),
    ])
    assert planned.load_sheet_minutes(cur, 42, QUI, SEMANA[6], _modelo()) == {QUI: 75.0, SEX: 45.0}
    (sql, params), = cur.chamadas
    assert "user_id = %s" in sql and "status = %s" in sql and "plan_date BETWEEN %s AND %s" in sql
    assert params == (42, "planned", QUI, SEMANA[6])


def test_falha_na_leitura_da_ficha_nao_derruba_a_meta(caplog):
    with caplog.at_level("WARNING"):
        assert planned.load_sheet_minutes(_Cursor(erro=RuntimeError("boom")), 42, QUI, SEX, _modelo()) == {}
    assert "nutrition.day_sheets_failed" in caplog.text


@pytest.mark.parametrize("caso, esperado", [
    ("refeed", [(1, "planned", QUI, SEX)]),
    ("sem_equilibrio", []),
    ("sem_fase", []),
    ("manutencao", []),
    ("refeed_passado", []),
    ("sem_modelo", []),
])
def test_servico_so_consulta_a_ficha_com_equilibrio_e_dia_de_fase_a_frente(monkeypatch, caso, esperado):
    monkeypatch.setattr(svc, "load_template_slots", lambda uid: None if caso == "sem_modelo" else _modelo())
    monkeypatch.setattr(svc, "load_phase_inputs", lambda cur, uid, published=None: None if caso == "sem_fase" else REFEED)
    settings = _settings(
        "explicit_training", weekly_balance=caso != "sem_equilibrio",
        strategy="maintenance" if caso == "manutencao" else "cutting",
    )
    hoje = SEMANA[5] if caso == "refeed_passado" else SEG
    cur = _Cursor()
    svc.load_user_inputs(cur, 1, hoje, hoje, hoje, [settings])
    assert [params for sql, params in cur.chamadas if "workout_plans" in sql and "plan_date" in sql] == esperado


def test_regra_pura_nos_donos():
    assert wb.forecast_pending(SEX, QUI, True, True) and wb.forecast_pending(QUI, QUI, False, False)
    assert not wb.forecast_pending(QUI, QUI, True, False) and not wb.forecast_pending(QUI, QUI, False, True)
    assert not wb.forecast_pending(QUI, SEX, False, False)
    assert neat.cardio_forecast_applies(QUI, QUI, False) and not neat.cardio_forecast_applies(QUI, QUI, False, True)
    historico = wb.Forecast(wb.FORECAST_HISTORY, tdee_kcal=3000.0)
    previsto = wb.Forecast(wb.FORECAST_PLANNED, planned_minutes=60.0)

    def previsao(replaced, *, cardio_off=False, pendente=True, retrato=False, ficha=75.0, adaptativo=False):
        return wb.maintenance_forecast(replaced, cardio_off, pendente, retrato, ficha, adaptativo, "refeed")

    assert previsao(historico) == wb.Forecast(wb.FORECAST_SHEET, planned_minutes=75.0, phase_off="refeed")
    assert previsao(previsto).phase_off is None  # a ficha cobre o previsto
    assert previsao(previsto, adaptativo=True) == wb.Forecast(wb.FORECAST_BASE, phase_off="refeed")
    assert previsao(wb.Forecast(wb.FORECAST_BASE), ficha=0.0).marker() is None
    assert previsao(historico, pendente=False) == wb.Forecast(wb.FORECAST_BASE)  # feito ou passado: sem ficha nem aviso
    assert previsao(None, retrato=True) == wb.Forecast(wb.FORECAST_BASE)  # o retrato tem precedência
    cardio = wb.cardio_off_forecast("refeed", False)
    assert (cardio.source, cardio.phase_off) == (wb.FORECAST_CARDIO_OFF, "refeed")
    assert previsao(None, cardio_off=True, ficha=0.0).phase_off == "refeed"
