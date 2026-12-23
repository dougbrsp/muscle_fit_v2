"""#643 (E1), serviço: o plano NEAT entrega séries, relógio e kcal manual ao motor; os outros modos não leem nada a mais.
A regra é do motor (`domain/nutrition/strength_energy`); aqui só o que o serviço lê, alinha e repassa."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest

from app import nutrition_targets_service as svc
from app.domain.nutrition import energy_expenditure as ee
from app.domain.nutrition import strength_energy as se
from app.domain.nutrition import weekly_balance as wb
from tests.support.nutrition_diary_fake import FakeDiaryCursor
from tests.unit import test_nutrition_days_routes as base

pytestmark = pytest.mark.usefixtures("permissoes_por_papel")

db = base.db  # fixture do arquivo de rotas do dia (FakeDiaryDB + plano publicado)
ALUNO, HOJE, _client = base.ALUNO, base.HOJE, base._client


@pytest.fixture
def sqls(monkeypatch):
    executadas: list[str] = []
    original = FakeDiaryCursor.execute

    def _execute(self, sql, params=None):
        executadas.append(sql)
        return original(self, sql, params)

    monkeypatch.setattr(FakeDiaryCursor, "execute", _execute)
    return executadas


@pytest.fixture
def neat(db, monkeypatch):
    db.plans[db.plano].update(training_kcal_mode="neat_steps", kcal_per_step=Decimal("0.04"), activity_level="moderate")
    monkeypatch.setattr(svc, "load_steps_by_day", lambda cur, uid, ini, fim: {d: 8000 for d in (HOJE, fim)})
    monkeypatch.setattr(svc, "has_cardio_forecast_dismissals_table", lambda cur: False)  # sem a 147: nenhuma dispensa
    monkeypatch.setattr(base.days_mod, "has_cardio_forecast_dismissals_table", lambda cur: False)
    return db


def _sessao(db, dia: date, kcal: float = 600, series: int = 20, relogio_s: int | None = 90 * 60, **extra) -> int:
    activity_id = db.add_activity(ALUNO, dia, kcal, 3 * 3600, **extra)  # app esquecido aberto: 3 h
    db.add_sets(activity_id, series)
    db.watch[activity_id] = (relogio_s, None)
    return activity_id


def _carga(db, date_from: date = HOJE, date_to: date = HOJE):
    with db.conn().cursor() as cur:
        planos = svc.load_published_plans(cur, ALUNO)
        settings = planos.for_day(HOJE)[1]
        return svc.load_user_inputs(cur, ALUNO, date_from, date_to, HOJE, [settings], planos), settings


def _forca_gravada(db, dia: date) -> dict:
    parcelas = db.targets[(ALUNO, dia)]["inputs_json"]["tdee"]["neat"]["activity_parcels"]
    return next(p for p in parcelas if p["code"] == ee.BREAKDOWN_STRENGTH)


def _dia(dia: date = HOJE) -> dict:
    resposta = _client().get(f"/nutrition/days/{dia.isoformat()}")
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def test_neat_entrega_os_fatos_e_a_meta_usa_o_modelo(neat):
    _sessao(neat, HOJE)
    neat.add_sets(neat.activities[0]["id"], 3, pending=True)  # reps a confirmar: fora, como em todo motor
    entradas, settings = _carga(neat)
    (fatos,) = entradas.sessions[HOJE]
    assert len(fatos.sets) == 20 and fatos.watch_duration_seconds == 90 * 60 and fatos.manual_kcal is False
    meta = svc.compute_day(entradas, settings, HOJE, HOJE).target
    (parcela,) = [p for p in meta.tdee.neat.activity_parcels if p["code"] == ee.BREAKDOWN_STRENGTH]
    assert parcela["duration_source"] == se.DURATION_SOURCE_WATCH and parcela["minutes"] == 90  # o relógio vence o app
    assert parcela["watch_kcal"] == 600
    assert parcela["met"] == pytest.approx(se.met_for_density(20 * 10 * 3 / (90 * 60)))
    assert meta.training_kcal.kcal == pytest.approx(parcela["kcal"])


def test_sem_neat_nenhum_select_novo(db, sqls):
    _sessao(db, HOJE)
    entradas, _ = _carga(db)
    assert sqls.count(svc._SESSIONS_SQL) == 1
    assert svc.NEAT_SESSIONS_SQL not in sqls and svc.NEAT_SETS_SQL not in sqls
    assert entradas.strength_loaded is False and entradas.sessions[HOJE][0].sets == ()
    sqls.clear()
    assert "strength_model" not in _dia()["training"]["comparison"]
    assert svc.NEAT_SESSIONS_SQL not in sqls and svc.NEAT_SETS_SQL not in sqls and svc._STORED_WEIGHT_SQL not in sqls


def test_neat_troca_a_consulta_de_sessoes_e_le_as_series_uma_vez(neat, sqls):
    _sessao(neat, HOJE)
    _carga(neat)
    assert (sqls.count(svc.NEAT_SESSIONS_SQL), sqls.count(svc.NEAT_SETS_SQL), sqls.count(svc._SESSIONS_SQL)) == (1, 1, 0)


def test_neat_sem_sessao_nao_le_series(neat, sqls):
    _carga(neat)
    assert svc.NEAT_SESSIONS_SQL in sqls and svc.NEAT_SETS_SQL not in sqls


def test_kcal_manual_vence_o_modelo(neat):
    _sessao(neat, HOJE, kcal=512, source="manual")
    entradas, settings = _carga(neat)
    assert entradas.sessions[HOJE][0].manual_kcal is True
    meta = svc.compute_day(entradas, settings, HOJE, HOJE).target
    assert meta.training_kcal.kcal_nature == ee.TrainingKcalNature.REPORTED
    assert "met" not in meta.tdee.neat.activity_parcels[0]


def test_previsto_de_hoje_usa_a_densidade_recente(neat):
    for dias in (2, 9):
        _sessao(neat, HOJE - timedelta(days=dias))
    _sessao(neat, HOJE - timedelta(days=se.RECENT_DENSITY_WINDOW_DAYS + 1), series=60)  # fora da janela
    neat.planned_training[(ALUNO, HOJE)] = {"slot": "A", "template_id": 1, "minutes": 60.0, "source": "button",
                                            "cancelled_at": None, "created_at": neat.now}
    entradas, settings = _carga(neat)
    esperada = 20 * 10 * 3 / (90 * 60)
    assert entradas.strength_density == pytest.approx(esperada)
    assert entradas.planned_training.density == pytest.approx(esperada)
    meta = svc.compute_day(entradas, settings, HOJE, HOJE).target
    assert meta.tdee.neat.activity_parcels[0]["met"] == pytest.approx(se.met_for_density(esperada))


def test_previsto_pelo_modelo_na_semana_a_vir_usa_a_densidade_recente(neat):
    neat.plans[neat.plano]["weekly_balance"] = 1
    _sessao(neat, HOJE - timedelta(days=26))  # anterior à janela da distribuição da semana que vem
    proxima = HOJE + timedelta(days=7)
    entradas, settings = _carga(neat, proxima, proxima)
    assert settings.weekly_balance_active and entradas.planned_training is None
    assert entradas.strength_density == pytest.approx(20 * 10 * 3 / (90 * 60))
    entradas = replace(entradas, model_weekdays=frozenset({proxima.weekday()}), model_minutes={proxima.weekday(): 60.0})
    comp = svc._forecast_comp(entradas, settings, svc.compute_day_raw(entradas, settings, proxima, HOJE), HOJE)
    assert comp.forecast.source == wb.FORECAST_PLANNED
    assert comp.context.planned_training.density == entradas.strength_density


def test_historico_recalculado_na_mesma_regua(neat):
    passado = HOJE - timedelta(days=7)
    _sessao(neat, passado)
    entradas, settings = _carga(neat)  # hoje na janela: as 4 semanas do histórico vêm junto, com os fatos
    comp = svc.compute_day_raw(entradas, settings, passado, HOJE)
    assert comp.target.training_kcal.kcal_nature == ee.TrainingKcalNature.MET
    assert comp.target.tdee.neat.activity_parcels[0]["duration_source"] == se.DURATION_SOURCE_WATCH


def test_entradas_sem_os_fatos_sao_recarregadas_antes_de_gravar(neat):
    _sessao(neat, HOJE)
    with neat.conn().cursor() as cur:
        sem_plano = svc.load_user_inputs(cur, ALUNO, HOJE, HOJE, HOJE)
    svc.ensure_daily_targets(neat.conn(), ALUNO, svc.diary_window([HOJE], HOJE), today=HOJE, inputs=sem_plano)
    assert _forca_gravada(neat, HOJE)["duration_source"] == se.DURATION_SOURCE_WATCH


def test_diario_de_dia_novo_compara_pela_regra_da_meta(neat):
    _sessao(neat, HOJE)
    corpo = _dia()
    comparacao = corpo["training"]["comparison"]
    assert comparacao["used"]["kcal"] == pytest.approx(_forca_gravada(neat, HOJE)["kcal"])
    assert comparacao["reported"]["kcal"] == 600
    bloco = comparacao["strength_model"]
    assert bloco["model_version"] == se.STRENGTH_MODEL_VERSION and bloco["label"].startswith("Estimado pela densidade")
    (parte,) = [p for p in corpo["energy_detail"]["breakdown"]["parts"] if p["code"] == ee.BREAKDOWN_STRENGTH]
    assert parte["estimated"] is True and parte["detail_label"] == bloco["label"]


def _gravar_dia_congelado(db, dia: date) -> dict:
    _dia(dia)  # meta retroativa, já pela regra nova
    return db.targets[(ALUNO, dia)]["inputs_json"]


def test_diario_de_dia_gravado_na_regra_antiga_nao_muda(neat):
    passado = HOJE - timedelta(days=5)
    _sessao(neat, passado)
    del _gravar_dia_congelado(neat, passado)["tdee"]["neat"]["strength_model_version"]
    comparacao = _dia(passado)["training"]["comparison"]
    assert "strength_model" not in comparacao and comparacao["used"]["kcal"] == 600


def _forca_sem_vinculo(db, dia: date, kcal: float) -> None:
    db.add_intervals_activity(ALUNO, dia, "WeightTraining", kcal, elapsed=3600, start=datetime.combine(dia, datetime.min.time()))


def test_atividade_tardia_em_dia_antigo_sem_aviso_falso(neat):
    passado = HOJE - timedelta(days=5)
    _forca_sem_vinculo(neat, passado, 100)  # relógio 100 kcal; o modelo novo daria bem mais
    gravada = _gravar_dia_congelado(neat, passado)
    antiga = ee.extra_activity_kcal(
        [ee.ExtraActivity(kind="strength", calories_kcal=100.0, duration_seconds=3600)], gravada["bmr"]["kcal"]).kcal
    assert gravada["extra_activity"]["kcal"] > antiga + 100
    gravada["extra_activity"]["kcal"] = antiga
    del gravada["tdee"]["neat"]["strength_model_version"]
    assert "late_activity" not in _dia(passado)["training"]


def test_atividade_tardia_em_dia_novo_usa_o_peso_gravado(neat):
    passado = HOJE - timedelta(days=5)
    _forca_sem_vinculo(neat, passado, 900)  # sem o peso gravado o recálculo cairia nos 900 do relógio
    _gravar_dia_congelado(neat, passado)
    neat.add_weight(ALUNO, passado, 120)  # dado novo do passado não muda o peso com que a meta foi calculada
    assert "late_activity" not in _dia(passado)["training"]
    _forca_sem_vinculo(neat, passado, 100)
    neat.intervals_extras[-1]["start_time"] = datetime.combine(passado, datetime.min.time()) + timedelta(hours=8)
    assert _dia(passado)["training"]["late_activity"]["kcal"] > 0

VINCULO = 77  # id da atividade do Intervals vinculada à sessão


def _reclassificar(db) -> None:
    db.corrections[(ALUNO, str(VINCULO))] = {"action": "reclassify", "energy_kind": "gross"}


def test_reclassify_em_sessao_modelada_nao_troca_o_modelo(neat):
    _sessao(neat, HOJE, intervals_activity_id=VINCULO)
    entradas, settings = _carga(neat)
    sem = svc.compute_day(entradas, settings, HOJE, HOJE).target.training_kcal
    _reclassificar(neat)
    entradas, settings = _carga(neat)
    assert entradas.sessions[HOJE][0].correction is not None
    assert svc.compute_day(entradas, settings, HOJE, HOJE).target.training_kcal.kcal == sem.kcal


def test_reclassify_vale_na_kcal_manual_da_sessao_vinculada(neat):
    """Comportamento atual: a kcal digitada à mão pula o modelo, e `reclassify` na atividade vinculada muda o modo dela
    (bruta: o repouso da janela é descontado)."""
    _sessao(neat, HOJE, kcal=600, source="manual", intervals_activity_id=VINCULO)
    entradas, settings = _carga(neat)
    assert svc.compute_day(entradas, settings, HOJE, HOJE).target.training_kcal.kcal == 600
    _reclassificar(neat)
    entradas, settings = _carga(neat)
    assert entradas.sessions[HOJE][0].correction is not None
    meta = svc.compute_day(entradas, settings, HOJE, HOJE).target
    assert meta.training_kcal.kcal_nature == ee.TrainingKcalNature.REPORTED
    assert meta.training_kcal.kcal < 600


def test_diario_de_hoje_aplica_a_correcao_feita_depois_da_meta(neat):
    _sessao(neat, HOJE, kcal=600, source="manual", intervals_activity_id=VINCULO)
    assert _dia()["training"]["comparison"]["used"]["kcal"] == 600
    _reclassificar(neat)
    comparacao = _dia()["training"]["comparison"]
    assert comparacao["used"]["kcal"] == pytest.approx(_forca_gravada(neat, HOJE)["kcal"])
    assert comparacao["used"]["kcal"] < 600


def test_diario_de_dia_congelado_ignora_correcao_posterior_como_a_meta(neat):
    passado = HOJE - timedelta(days=5)
    _sessao(neat, passado, kcal=600, source="manual", intervals_activity_id=VINCULO)
    _gravar_dia_congelado(neat, passado)
    _reclassificar(neat)
    assert _dia(passado)["training"]["comparison"]["used"]["kcal"] == _forca_gravada(neat, passado)["kcal"] == 600


def test_diario_de_dia_congelado_nao_ve_correcao_anterior_limite_conhecido(neat):
    """A meta nasceu com a correção e congelou; o diário do dia congelado não lê correções (ver `nutrition_days`)."""
    passado = HOJE - timedelta(days=5)
    _sessao(neat, passado, kcal=600, source="manual", intervals_activity_id=VINCULO)
    _reclassificar(neat)
    _gravar_dia_congelado(neat, passado)
    assert _forca_gravada(neat, passado)["kcal"] < 600
    assert _dia(passado)["training"]["comparison"]["used"]["kcal"] == 600


def test_dia_com_sessao_manual_e_modelada(neat):
    _sessao(neat, HOJE, kcal=300, source="manual")
    _sessao(neat, HOJE, kcal=600)
    comparacao = _dia()["training"]["comparison"]
    assert comparacao["partial"] is True and comparacao["partial_label"]
    assert comparacao["used"]["kcal_nature"] == ee.TrainingKcalNature.MET.value
    parcela = _forca_gravada(neat, HOJE)
    assert comparacao["used"]["kcal"] == pytest.approx(parcela["kcal"])
    assert comparacao["reported"]["kcal"] == 900
    assert parcela["watch_kcal"] == 600  # só a sessão modelada deixa a kcal do relógio de referência
    assert comparacao["used"]["kcal"] > 300
