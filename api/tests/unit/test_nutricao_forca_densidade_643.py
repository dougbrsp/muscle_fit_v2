"""#643: força do modo NEAT pela densidade da sessão. Dono: `domain/nutrition/strength_energy`."""

from __future__ import annotations

import dataclasses
from datetime import date, datetime, timedelta

import pytest

from app.domain.movement_patterns import MOVEMENT_PATTERN_CODES
from app.domain.nutrition import daily_target as dt
from app.domain.nutrition import energy_expenditure as ee
from app.domain.nutrition import labels, neat
from app.domain.nutrition import strength_energy as se
from app.domain.nutrition.activity_energy import MAX_PLAUSIBLE_ACTIVITY_KCAL, ActivityCorrection
from app.domain.nutrition import plan as plan_mod
from app.domain.nutrition.anthropometrics import ActivityLevel, Sex, Subject

SUJEITO = Subject(Sex.MALE, 35, 180.0, 90.0, body_fat_percent=15.0, activity_level=ActivityLevel.MODERATE)
DIA = date(2026, 12, 16)
INICIO = datetime(2026, 12, 16, 12, 0)
PASSOS = neat.StepsInput(8000.0, neat.STEPS_SOURCE_DAY)
PESO = SUJEITO.weight_kg


def _series(n: int, reps: int = 10, movement: str = "Flexão de cotovelo") -> tuple[se.StrengthSet, ...]:
    return tuple(se.StrengthSet(reps=reps, movement=movement) for _ in range(n))


def _fatos(**kw) -> dt.SessionFacts:
    base = {"calories_kcal": 600.0, "duration_seconds": 60 * 60, "start": INICIO, "sets": _series(24)}
    return dt.SessionFacts(**{**base, **kw})


def _settings(mode: str = "neat_steps"):
    validacao = plan_mod.build_plan_settings(strategy="cutting", tdee_mode=mode, activity_level="moderate")
    assert validacao.ok, validacao.errors
    return validacao.settings


def _ctx(sessions=(), extras=(), planned=None, mode: str = "neat_steps", **kw) -> dt.DayContext:
    return dt.day_context_for(
        DIA, DIA, sessions, extras, planned_training=planned, steps=PASSOS if mode == "neat_steps" else None, **kw
    )


def _meta(contexto, mode: str = "neat_steps"):
    return dt.compute_daily_target(SUJEITO, _settings(mode).plan_params(), contexto)


def _parcela(meta, codigo: str = "training"):
    return next(p for p in meta.tdee.neat.activity_parcels if p["code"] == codigo)


def _liquido(met: float, minutos: float, bmr: float) -> float:
    return ee.training_kcal_met(PESO, minutos, met) - bmr / 1440 * minutos


def test_sessao_de_referencia_da_o_met_de_multiplos_exercicios():
    reps = sum(se.REFERENCE_REPS_RANGE) / 2
    execucao = reps * se._exec_seconds_per_rep()
    densidade = execucao / (execucao + se.REFERENCE_PAUSE_SECONDS)
    assert se.met_for_density(densidade) == pytest.approx(ee.MET_STRENGTH_MULTIPLE_EXERCISES)


def test_densidade_maior_da_met_maior_com_limites():
    assert se.met_for_density(0.2) < se.met_for_density(0.4)
    assert se.met_for_density(0.0) == se.PAUSE_MET
    assert se.met_for_density(50.0) == ee.MET_STRENGTH_VIGOROUS


def test_sem_series_vale_o_met_de_referencia():
    modelo = se.session_model(ee.SessionKcal(duration_min=60.0))
    assert (modelo.met, modelo.density, modelo.execution_seconds) == (ee.MET_STRENGTH_MULTIPLE_EXERCISES, None, None)


def test_agachamento_dobradica_e_avanco_pesam_mais():
    assert se.HEAVY_MOVEMENT_CODES <= set(MOVEMENT_PATTERN_CODES)
    leve = se.execution_seconds(_series(4))
    for movimento in ("Agachar", "Dobradiça de quadril", "Avanço / unilateral"):
        assert se.execution_seconds(_series(4, movement=movimento)) == pytest.approx(leve * se.HEAVY_MOVEMENT_WEIGHT)


def test_tempo_da_serie_por_tempo_e_por_lado():
    por_rep = se._exec_seconds_per_rep()
    assert se.execution_seconds([se.StrengthSet(measure="duration", duration_seconds=45)]) == 45
    # `reps` gravado é o pior lado (`set_sides`): o executado é a soma dos dois, sem dobrar.
    assert se.execution_seconds([se.StrengthSet(reps=8, reps_left=10, reps_right=8)]) == 18 * por_rep
    assert se.execution_seconds([se.StrengthSet(reps=8, reps_left=8)]) == 8 * por_rep
    # máximo de reps: a duração é a janela, o tempo é o das reps feitas
    assert se.execution_seconds([se.StrengthSet(measure="max_reps", reps=15, duration_seconds=60)]) == 15 * por_rep


def test_neat_troca_a_kcal_do_relogio_pelo_modelo_com_um_desconto_so():
    meta = _meta(_ctx([_fatos()]))
    modelo = se.session_model(dt.session_kcal_of(_fatos()))
    assert meta.training_kcal.kcal == pytest.approx(_liquido(modelo.met, 60.0, meta.bmr.kcal))
    assert meta.training_kcal.kcal_nature == ee.TrainingKcalNature.MET
    parcela = _parcela(meta)
    assert parcela["gross_kcal"] - parcela["resting_discount_kcal"] == pytest.approx(parcela["kcal"])
    assert parcela["resting_discount_kcal"] == pytest.approx(meta.bmr.kcal / 1440 * 60)
    assert (parcela["model_version"], parcela["watch_kcal"], parcela["duration_source"], parcela["minutes"]) == (
        se.STRENGTH_MODEL_VERSION, 600.0, "app", 60.0
    )
    assert parcela["met"] == pytest.approx(modelo.met) and parcela["density"] == pytest.approx(modelo.density)


def test_duracao_do_relogio_vence_a_do_app_inflada():
    meta = _meta(_ctx([_fatos(duration_seconds=10 * 3600, watch_duration_seconds=90 * 60)]))
    parcela = _parcela(meta)
    assert (parcela["minutes"], parcela["duration_source"]) == (90.0, "watch")
    assert parcela["resting_discount_kcal"] == pytest.approx(meta.bmr.kcal / 1440 * 90)


def test_kcal_digitada_a_mao_vence_o_modelo():
    meta = _meta(_ctx([_fatos(manual_kcal=True)]))
    assert meta.training_kcal.kcal == 600.0
    assert meta.training_kcal.kcal_nature == ee.TrainingKcalNature.REPORTED
    assert "met" not in _parcela(meta)


def test_sem_duracao_vale_o_relogio():
    meta = _meta(_ctx([_fatos(duration_seconds=None)]))
    assert meta.training_kcal.kcal == 600.0 and "met" not in _parcela(meta)


def test_manual_com_modelo_marca_o_dia_como_parcial():
    meta = _meta(_ctx([_fatos(manual_kcal=True), _fatos(start=INICIO + timedelta(hours=5))]))
    assert meta.training_kcal.kcal_nature == ee.TrainingKcalNature.MET
    assert ee.LIMIT_TRAINING_PARTIALLY_ESTIMATED in meta.training_kcal.limitations
    assert _parcela(meta)["watch_kcal"] == 600.0


FORCA = ee.ExtraActivity(kind="strength", calories_kcal=500.0, label="Weight Training", duration_seconds=3600,
                         start=INICIO, activity_id="31")


def test_forca_sem_vinculo_usa_o_met_de_referencia():
    meta = _meta(_ctx(extras=[FORCA]))
    esperado = _liquido(ee.DEFAULT_STRENGTH_MET, 60.0, meta.bmr.kcal)
    assert meta.extra_activity.kcal == pytest.approx(esperado)
    assert meta.extra_activity.kcal_nature == ee.TrainingKcalNature.MET
    item = meta.extra_activity.to_dict()["items"][0]
    assert item["strength_model"]["watch_kcal"] == 500.0
    assert item["strength_model"]["label"] == (
        "Estimado pelo MET de referência: MET 3,5, 60 min. O relógio informou 500 kcal (referência)."
    )
    # sem duração vale a informada; sem kcal continua sem somar; fora do NEAT nada muda
    assert _meta(_ctx(extras=[dataclasses.replace(FORCA, duration_seconds=None)])).extra_activity.kcal == 500.0
    assert _meta(_ctx(extras=[dataclasses.replace(FORCA, calories_kcal=None)])).extra_activity.kcal == 0.0
    assert _meta(_ctx(extras=[FORCA], mode="explicit_training"), "explicit_training").extra_activity.kcal == 500.0


@pytest.mark.parametrize(
    "mudanca, sessoes, motivo",
    [
        ({"correction": ActivityCorrection("31", "exclude")}, (), ee.EXCLUDED_BY_USER),
        ({"calories_kcal": MAX_PLAUSIBLE_ACTIVITY_KCAL + 1}, (), ee.EXCLUDED_ABOVE_CEILING),
        ({}, (_fatos(),), ee.EXCLUDED_DUPLICATE),  # mesmo início e duração da sessão do app
    ],
)
def test_forca_sem_vinculo_fora_da_soma_nao_e_modelada(mudanca, sessoes, motivo):
    extra = _meta(_ctx(sessoes, extras=[dataclasses.replace(FORCA, **mudanca)])).extra_activity
    item = extra.to_dict()["items"][0]
    assert (extra.kcal, extra.kcal_nature, item["excluded_reason"]) == (0.0, None, motivo)
    assert "strength_model" not in item


def test_forca_sem_vinculo_corrigida_mantem_o_selo_e_o_modo_do_modelo():
    correcao = ActivityCorrection("31", "reclassify", "active")
    meta = _meta(_ctx(extras=[dataclasses.replace(FORCA, correction=correcao)]))
    item = meta.extra_activity.to_dict()["items"][0]
    assert item["correction"] == correcao.to_dict()
    assert item["calorie_mode"] == ee.MET_KCAL_CALORIE_MODE  # bruta: a correção "ativa" não dispensa o desconto
    assert meta.extra_activity.kcal == pytest.approx(_liquido(ee.DEFAULT_STRENGTH_MET, 60.0, meta.bmr.kcal))


def test_dia_com_sessao_informada_sem_duracao_e_outra_modelada():
    informada = _fatos(calories_kcal=200.0, duration_seconds=None)
    meta = _meta(_ctx([informada, _fatos(start=INICIO + timedelta(hours=5))]))
    modelo = se.session_model(dt.session_kcal_of(_fatos()))
    assert meta.training_kcal.kcal == pytest.approx(200.0 + _liquido(modelo.met, 60.0, meta.bmr.kcal))
    assert meta.training_kcal.kcal_nature == ee.TrainingKcalNature.MET
    assert ee.LIMIT_TRAINING_PARTIALLY_ESTIMATED in meta.training_kcal.limitations
    parcela = _parcela(meta)  # o bloco resume só a sessão modelada
    assert {chave: parcela[chave] for chave in se.model_block(0.0, 0.0, "")} == se.model_block(
        pytest.approx(modelo.met), 60.0, "app", pytest.approx(modelo.density), 600.0
    )


def test_treino_previsto_com_e_sem_historico():
    sem = _meta(_ctx(planned=dt.PlannedTraining(60.0, "button")))
    assert sem.training_kcal.kcal == pytest.approx(_liquido(ee.DEFAULT_STRENGTH_MET, 60.0, sem.bmr.kcal))
    historico = [dt.session_kcal_of(_fatos(sets=_series(n))) for n in (10, 30, 40)]
    densidade = se.recent_density({DIA - timedelta(days=n + 1): [s] for n, s in enumerate(historico)}, DIA)
    assert densidade == pytest.approx(se.session_model(historico[1]).density)
    assert se.recent_density({DIA - timedelta(days=1): [ee.SessionKcal(duration_min=60.0)]}, DIA) is None
    contexto = _ctx(planned=dt.PlannedTraining(60.0, "button", densidade))
    com = _meta(contexto)
    assert com.training_kcal.kcal == pytest.approx(_liquido(se.met_for_density(densidade), 60.0, com.bmr.kcal))
    assert _parcela(com)["duration_source"] == "planned"
    assert contexto.to_dict()["strength_model"]["planned_density"] == densidade


def test_janela_da_densidade_recente_e_do_dono():
    sessao = dt.session_kcal_of(_fatos())
    inicio = se.recent_density_start(DIA)
    assert inicio == DIA - timedelta(days=se.RECENT_DENSITY_WINDOW_DAYS)
    assert se.recent_density({inicio: [sessao]}, DIA) == pytest.approx(se.session_model(sessao).density)
    assert se.recent_density({DIA: [sessao], inicio - timedelta(days=1): [sessao]}, DIA) is None


def _retrato(contexto, mode):
    return (_meta(contexto, mode).to_dict(), contexto.to_dict())


@pytest.mark.parametrize("mode", ["explicit_training", "included_in_factor", "auto_intervals", "adaptive_balance"])
def test_outros_modos_identicos_com_e_sem_os_fatos_novos(mode):
    # sessão sem kcal ao lado da informada: é o dia em que as sessões entram no hash
    antigas = [_fatos(sets=()), _fatos(sets=(), calories_kcal=None, start=INICIO + timedelta(hours=5))]
    novas = [dataclasses.replace(s, sets=_series(20), watch_duration_seconds=1800, manual_kcal=True) for s in antigas]
    corrigida = dataclasses.replace(
        FORCA, activity_id="32", start=INICIO + timedelta(hours=9),
        correction=ActivityCorrection("32", "reclassify", "active"),
    )
    kw = {"mode": mode, "extras": [FORCA, corrigida], "intervals_in_sync": True if mode == "auto_intervals" else None}
    antes = _retrato(_ctx(antigas, planned=dt.PlannedTraining(45.0, "button"), **kw), mode)
    depois = _retrato(_ctx(novas, planned=dt.PlannedTraining(45.0, "button", 0.4), **kw), mode)
    assert antes == depois
    previsto = _retrato(_ctx(planned=dt.PlannedTraining(45.0, "button", 0.4), **kw), mode)
    assert previsto == _retrato(_ctx(planned=dt.PlannedTraining(45.0, "button"), **kw), mode)


def test_hash_do_neat_muda_com_a_versao_e_com_o_que_muda_o_resultado(monkeypatch):
    def bloco(**kw):
        return _ctx([_fatos(**kw)]).to_dict()

    base = bloco()
    assert base["strength_model"]["version"] == se.STRENGTH_MODEL_VERSION
    for mudanca in ({"sets": _series(30)}, {"watch_duration_seconds": 1800}, {"manual_kcal": True}):
        assert bloco(**mudanca) != base
    assert _ctx([]).to_dict()["strength_model"] == {"version": se.STRENGTH_MODEL_VERSION, "sessions": []}
    monkeypatch.setattr(se, "STRENGTH_MODEL_VERSION", se.STRENGTH_MODEL_VERSION + "x")
    assert bloco() != base


def test_comparacao_com_o_modelo_e_sem_ele():
    sessoes = [dt.session_kcal_of(_fatos(watch_duration_seconds=90 * 60))]
    sem = ee.compare_sessions_kcal(sessoes, PESO, bmr_kcal=1900.0).to_dict()
    assert "strength_model" not in sem and sem["used"]["kcal"] == 600.0
    com = ee.compare_sessions_kcal(sessoes, PESO, bmr_kcal=1900.0, strength_model=se.session_model).to_dict()
    modelo = se.session_model(sessoes[0])
    assert com["reported"]["kcal"] == 600.0
    assert com["estimated"]["kcal"] == pytest.approx(ee.training_kcal_met(PESO, 90.0, modelo.met))
    assert com["used"]["kcal_nature"] == "met" and [s["is_used"] for s in com["sides"]] == [False, True]
    bloco = com["strength_model"]
    assert (bloco["minutes"], bloco["density"]) == (90.0, pytest.approx(modelo.density))
    assert bloco["label"] == (
        f"Estimado pela densidade do treino: MET {modelo.met:.1f}".replace(".", ",")
        + ", 90 min. O relógio informou 600 kcal (referência)."
    )


def test_rotulo_do_dia_parcial_so_no_dia_parcial():
    sessoes = [dt.session_kcal_of(_fatos(manual_kcal=True)), dt.session_kcal_of(_fatos())]
    parcial = ee.compare_sessions_kcal(sessoes, PESO, strength_model=se.session_model).to_dict()
    assert parcial["partial"] and parcial["partial_label"] == labels.TRAINING_PARTIAL_DAY_LABEL
    inteiro = ee.compare_sessions_kcal(sessoes[1:], PESO, strength_model=se.session_model).to_dict()
    assert not inteiro["partial"] and "partial_label" not in inteiro


def test_quebra_e_rotulos_prontos():
    meta = _meta(_ctx([_fatos()], extras=[dataclasses.replace(FORCA, start=INICIO + timedelta(hours=6))]))
    quebra = ee.tdee_breakdown_from_stored(
        meta.tdee.to_dict(), meta.extra_activity.kcal, ee.TdeeBasis.NEAT_STEPS, meta.extra_activity.to_dict()["items"]
    )
    partes = {p["code"]: p for p in labels.tdee_breakdown_public(quebra)["parts"]}
    assert partes["training"]["label"] == labels.STRENGTH_MODEL_PART_LABEL
    assert partes["training"]["estimated"] and "pela densidade" in partes["training"]["detail_label"]
    assert partes["activity_0"]["label"] == "Weight Training" and "MET de referência" in partes["activity_0"]["detail_label"]
    assert "pela densidade" in labels.neat_label(meta.tdee.neat)


def test_meta_antiga_sem_os_campos_e_lida_e_a_versao_decide_a_atividade_tardia():
    meta = _meta(_ctx(extras=[FORCA]))
    gravado = meta.tdee.to_dict()
    assert ee.stored_strength_model_version(gravado) == se.STRENGTH_MODEL_VERSION  # dia sem parcela de treino
    antigo = {**gravado, "neat": {k: v for k, v in gravado["neat"].items() if k != "strength_model_version"}}
    assert ee.stored_strength_model_version(antigo) is None
    lido = ee.tdee_result_from_stored(antigo)
    assert lido.neat.strength_model_version is None and lido.to_dict() == antigo

    def tardia(guardado, versao):
        return dt.late_activity_kcal(
            DIA, DIA + timedelta(days=5), guardado, [FORCA], meta.bmr.kcal, weight_kg=PESO, strength_model_version=versao
        )

    assert tardia(meta.extra_activity.kcal, se.STRENGTH_MODEL_VERSION) is None  # mesma régua: nada tardio
    assert tardia(0.0, None) == pytest.approx(500.0)  # dia gravado sem o modelo: a kcal informada


def test_duas_sessoes_modeladas_no_dia_somam_no_resumo():
    com_series = ee.SessionKcal(calories_kcal=600.0, watch_duration_min=60.0, sets=_series(24))
    sem_nada = ee.SessionKcal(duration_min=30.0)  # sem séries e sem relógio
    primeira, segunda = se.session_model(com_series), se.session_model(sem_nada)
    resumo = ee.resolve_sessions_kcal([com_series, sem_nada], PESO, strength_model=se.session_model).strength_model
    assert resumo["met"] == pytest.approx((primeira.met * 60 + segunda.met * 30) / 90)
    assert (resumo["minutes"], resumo["duration_source"]) == (90.0, se.DURATION_SOURCE_MIXED)
    assert resumo["density"] == pytest.approx(primeira.density)  # só a sessão com séries
    assert resumo["watch_kcal"] == 600.0
