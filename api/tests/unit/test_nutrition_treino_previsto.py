"""Treino previsto de hoje (#385 L95a): motor puro (`adaptive_energy`, `daily_target`) e rotas do diario
(`nutrition_days` + `nutrition_planned_training`), sem banco real (fakes em memoria; `_resolve_slot` sempre stubado)."""

# ruff: noqa: F811  (fixture `db` importada do teste das rotas)
from __future__ import annotations

from datetime import date, timedelta

import pytest

from app import nutrition_planned_training as planned
from app.domain.nutrition import adaptive_energy as ae
from app.domain.nutrition import daily_target as dt
from app.domain.nutrition import energy_expenditure as ee
from app.domain.nutrition import labels
from app.domain.nutrition import strategy as st
from app.domain.nutrition.anthropometrics import ActivityLevel, Sex, Subject
from app.domain.nutrition.dashboard import DayState
from app.workout_sessions import SessionStartIn
from tests.unit.test_workout_session_timezone import IDENTITY, harness  # noqa: F401 - `harness` e fixture
from tests.unit.test_nutrition_days_routes import ALUNO, HOJE, OUTRO, _client, db  # noqa: F401 - `db` e fixture

pytestmark = pytest.mark.usefixtures("permissoes_por_papel")

TMB = 1780.0
SUJEITO = Subject(sex=Sex.MALE, age_years=30, height_cm=180, weight_kg=80, activity_level=ActivityLevel.MODERATE)
PREVISTO = dt.PlannedTraining(minutes=45.0, source="button")
D0 = date(2026, 8, 1)


def _codigos_meta(meta) -> list[str]:
    return [getattr(item, "code", item) for item in meta.limitations]


def _explicito(**extra):
    return dt.PlanParams(strategy_params=st.StrategyParams.defaults_for(st.Strategy.MAINTENANCE),
                         tdee_mode=ee.TdeeMode.EXPLICIT_TRAINING, **extra)


# --- 1. planned_training_applies --------------------------------------------------------------------------------


def test_applies_so_hoje_e_sem_sessao_do_app():
    assert ae.planned_training_applies(HOJE, HOJE, False) is True
    assert ae.planned_training_applies(HOJE, HOJE, True) is False
    assert ae.planned_training_applies(HOJE - timedelta(days=1), HOJE, False) is False
    assert ae.planned_training_applies(HOJE + timedelta(days=1), HOJE, False) is False


# --- 2. formula (treino explicito) ------------------------------------------------------------------------------


def test_formula_com_previsto_soma_o_kcal_do_retrato_e_avisa():
    base = dt.compute_daily_target(SUJEITO, _explicito(), dt.DayContext(day=HOJE))
    meta = dt.compute_daily_target(SUJEITO, _explicito(), dt.DayContext(day=HOJE, planned_training=PREVISTO))
    esperado = ee.resolve_training_kcal(
        weight_kg=80, duration_min=45.0, met=ee.met_for_session(None), bmr_kcal=TMB
    ).kcal
    assert esperado > 0 and meta.tdee.kcal - base.tdee.kcal == pytest.approx(esperado, abs=1)
    assert dt.LIMIT_TRAINING_PLANNED in _codigos_meta(meta) and dt.LIMIT_TRAINING_PLANNED not in _codigos_meta(base)
    assert labels.limitation_label(dt.LIMIT_TRAINING_PLANNED) == (
        "Treino previsto: o gasto do dia já conta o treino marcado ou programado; o realizado o substitui."
    )


def test_sessao_do_app_concluida_apaga_o_previsto():
    sessao = dt.DayContext(day=HOJE, is_training_day=True, training_kcal_reported=300.0, training_duration_min=45.0)
    sem = dt.compute_daily_target(SUJEITO, _explicito(), sessao)
    com = dt.compute_daily_target(SUJEITO, _explicito(), dt.DayContext(**{**sessao.__dict__, "planned_training": PREVISTO}))
    assert com.tdee.kcal == sem.tdee.kcal and dt.LIMIT_TRAINING_PLANNED not in _codigos_meta(com)


def test_atividade_importada_que_conta_apaga_o_previsto_sem_virar_dia_de_treino():
    importada = (ee.ExtraActivity(kind="run", calories_kcal=300.0, label="Corrida"),)
    ctx = dt.day_context_for(
        HOJE, HOJE, extra_activities=importada, planned_training=PREVISTO, imported_activities_today=1  # contagem do dono
    )
    assert ctx.is_training_day is False and ctx.planned_training is None  # ADR 0059
    assert dt.LIMIT_TRAINING_PLANNED not in _codigos_meta(dt.compute_daily_target(SUJEITO, _explicito(), ctx))


# --- 3. adaptativo ----------------------------------------------------------------------------------------------


def _estados(n: int = 40, *, treino: set[int], alto: float = 900.0, baixo: float = 300.0):
    entradas = [
        ae.DayInput(
            day=D0 + timedelta(days=i), day_state=DayState.LOGGED, intake_kcal=2400.0, bmr_kcal=2020.0,
            weights_kg=(80.0,), fat_mass_kg=20.0, active_kcal=alto if i in treino else baixo, activity_confirmed=True,
        )
        for i in range(n)
    ]
    return ae.replay(entradas)


def _dias(estados, indices) -> set[date]:
    return {D0 + timedelta(days=i) for i in indices}


def test_adaptativo_ajuste_e_a_diferenca_das_medias_vezes_o_coeficiente():
    estados = _estados(treino=set(range(0, 40, 2)))
    estado = estados[-1]
    dias = _dias(estados, range(0, 40, 2))
    ajuste, limitado = ae.planned_training_adjustment(estado, dias)
    janela = [w for w in estado.window[-ae.WINDOW_DAYS:] if w.active_kcal is not None]
    treino = [w.active_kcal for w in janela if w.day in dias]
    bruto = (sum(treino) / len(treino) - sum(w.active_kcal for w in janela) / len(janela)) * ae.ACTIVITY_ADJUSTMENT_COEFFICIENT
    assert len(treino) >= ae.PLANNED_TRAINING_MIN_CONFIRMED_DAYS
    assert ajuste == pytest.approx(min(bruto, ae.ACTIVITY_ADJUSTMENT_MAX_KCAL))
    assert limitado is (bruto > ae.ACTIVITY_ADJUSTMENT_MAX_KCAL)
    hoje = estado.day
    est = ae.estimate_for_day(estados, hoje, hoje, {}, planned_training_days=dias)
    assert est.adjustment_state == ae.ADJUSTMENT_STATE_PLANNED and est.planned_adjustment_kcal == pytest.approx(ajuste, abs=1)
    assert est.planned_history_short is False


def test_adaptativo_limita_no_teto():
    estados = _estados(treino=set(range(0, 40, 2)), alto=5000.0, baixo=0.0)
    ajuste, limitado = ae.planned_training_adjustment(estados[-1], _dias(estados, range(0, 40, 2)))
    assert ajuste == ae.ACTIVITY_ADJUSTMENT_MAX_KCAL and limitado is True


def test_adaptativo_sem_historico_suficiente_nao_sobe_e_avisa():
    poucos = ae.PLANNED_TRAINING_MIN_CONFIRMED_DAYS - 1
    estados = _estados(treino=set(range(poucos)))
    estado = estados[-1]
    assert ae.planned_training_adjustment(estado, _dias(estados, range(poucos))) == (None, False)
    est = ae.estimate_for_day(estados, estado.day, estado.day, {}, planned_training_days=_dias(estados, range(poucos)))
    assert est.planned_history_short is True and est.planned_adjustment_kcal is None
    assert est.adjustment_kcal == 0.0
    meta = dt.compute_daily_target(
        SUJEITO, dt.PlanParams(strategy_params=st.StrategyParams.defaults_for(st.Strategy.MAINTENANCE),
                               tdee_mode=ee.TdeeMode.ADAPTIVE_BALANCE),
        dt.DayContext(day=estado.day, energy_estimate=est, planned_training=PREVISTO),
    )
    codigos = _codigos_meta(meta)
    assert dt.LIMIT_TRAINING_PLANNED in codigos and dt.LIMIT_TRAINING_PLANNED_HISTORY_SHORT in codigos


def test_adaptativo_vale_o_maior_entre_previsto_e_provisorio_sem_somar():
    estados = _estados(treino=set(range(0, 40, 2)))
    estado = estados[-1]
    hoje, dias = estado.day, _dias(estados, range(0, 40, 2))
    previsto, _ = ae.planned_training_adjustment(estado, dias)
    # provisorio maior que o previsto: o previsto perde e NAO e histórico curto
    grande = ae.ProvisionalActivity(imported_kcal=100000.0)
    est = ae.estimate_for_day(estados, hoje, hoje, {hoje: grande}, planned_training_days=dias)
    assert est.adjustment_kcal == pytest.approx(ae.ACTIVITY_ADJUSTMENT_MAX_KCAL) and est.adjustment_kcal != pytest.approx(previsto + ae.ACTIVITY_ADJUSTMENT_MAX_KCAL)
    assert est.planned_adjustment_kcal is None and est.planned_history_short is False
    # sem provisorio: o previsto vale
    est2 = ae.estimate_for_day(estados, hoje, hoje, {}, planned_training_days=dias)
    assert est2.adjustment_kcal == pytest.approx(previsto, abs=1)


# --- 4. dia que nao e hoje --------------------------------------------------------------------------------------


def test_ontem_com_retrato_volta_a_meta_de_descanso():
    ontem = HOJE - timedelta(days=1)
    ctx = dt.day_context_for(ontem, HOJE, planned_training=PREVISTO)
    assert ctx.planned_training is None
    assert dt.day_context_for(HOJE, HOJE, planned_training=PREVISTO).planned_training == PREVISTO
    base = dt.compute_daily_target(SUJEITO, _explicito(), dt.DayContext(day=ontem))
    assert dt.compute_daily_target(SUJEITO, _explicito(), ctx).tdee.kcal == base.tdee.kcal


# --- 5. sem retrato: identico ao caso sem a feature -----------------------------------------------------------------


def test_sem_retrato_to_dict_e_hash_identicos():
    antes = dt.DayContext(day=HOJE)
    assert dt.DayContext(day=HOJE, planned_training=None).to_dict() == antes.to_dict()
    assert "planned_training" not in antes.to_dict()
    assert dt.day_context_for(HOJE, HOJE).to_dict() == dt.day_context_for(HOJE, HOJE, planned_training=None).to_dict()
    assert dt.DayContext(day=HOJE, planned_training=PREVISTO).to_dict()["planned_training"] == PREVISTO.to_dict()
    a = dt.compute_daily_target(SUJEITO, _explicito(), antes)
    b = dt.compute_daily_target(SUJEITO, _explicito(), dt.DayContext(day=HOJE, planned_training=None))
    assert a.to_dict() == b.to_dict()
    assert dt.ENGINE_VERSION == "nutrition-v9"  # sem bump nesta entrega


# --- 6. rotas ---------------------------------------------------------------------------------------------------


@pytest.fixture
def com_modelo(db, monkeypatch):
    monkeypatch.setattr(planned, "_resolve_slot", lambda *a, **k: (7, {"name": "Treino A", "items": []}))
    monkeypatch.setattr("app.periodization.time_estimate.estimate_slot_time", lambda items: {"total_seconds": 2700})
    return db


URL = f"/nutrition/days/{HOJE.isoformat()}/planned-training"


def _hash(db) -> str:
    return db.targets[(ALUNO, HOJE)]["inputs_hash"]


def test_post_marca_e_o_dia_devolve_o_previsto_idempotente_e_delete_restaura(com_modelo):
    db, cliente = com_modelo, _client()
    original = cliente.get(f"/nutrition/days/{HOJE.isoformat()}").json()
    assert original["training"]["planned_training"] is None and original["training"]["planned_training_offer"]["available"]
    hash0, kcal0 = _hash(db), original["target"]["kcal"]
    r = cliente.post(URL)
    assert r.status_code == 200, r.text
    previsto = r.json()["training"]["planned_training"]
    assert previsto["source"] == planned.SOURCE_BUTTON and previsto["minutes"] == pytest.approx(45.0)
    assert r.json()["training"]["planned_training_offer"] is None
    r2 = cliente.post(URL)
    assert r2.status_code == 200 and r2.json()["training"]["planned_training"] == previsto
    assert len([k for k in db.planned_training if k == (ALUNO, HOJE)]) == 1
    r3 = cliente.delete(URL)
    assert r3.status_code == 200 and r3.json()["training"]["planned_training"] is None
    assert r3.json()["target"]["kcal"] == kcal0 and _hash(db) == hash0
    assert cliente.delete(URL).status_code == 200  # idempotente


def _paridade_com_a_meta(com_modelo):
    """A kcal do previsto na tela = a que a meta somou (`training.planned_training.kcal` == delta do TDEE)."""
    cliente = _client()
    base = cliente.get(f"/nutrition/days/{HOJE.isoformat()}").json()["target"]
    corpo = cliente.post(URL).json()
    marcado, kcal_tela = corpo["target"], corpo["training"]["planned_training"]["kcal"]
    assert dt.LIMIT_TRAINING_PLANNED in [item["code"] for item in marcado["limitations"]]
    assert kcal_tela is not None and kcal_tela > 0
    assert marcado["tdee_kcal"] - base["tdee_kcal"] == pytest.approx(kcal_tela, abs=1)
    # o dia relido (so o GET, sem o POST) mostra a mesma kcal
    relido = cliente.get(f"/nutrition/days/{HOJE.isoformat()}").json()
    assert relido["training"]["planned_training"]["kcal"] == pytest.approx(kcal_tela, abs=1e-6)
    return kcal_tela


def test_post_com_previsto_muda_a_meta_ou_avisa(com_modelo):
    _paridade_com_a_meta(com_modelo)


def test_com_tmb_da_balanca_a_kcal_da_tela_e_a_que_a_meta_soma(com_modelo):
    com_modelo.add_weight(ALUNO, date(2026, 10, 1), 80, bmr_kcal=1700)
    kcal_tela = _paridade_com_a_meta(com_modelo)
    bruto = ee.resolve_training_kcal(weight_kg=80, duration_min=45.0, met=ee.met_for_session(None), bmr_kcal=None).kcal
    assert kcal_tela < bruto  # liquida do repouso pelo dono


def test_retrato_gravado_sem_kcal_e_oferta_sem_kcal(com_modelo):
    cliente = _client()
    oferta = cliente.get(f"/nutrition/days/{HOJE.isoformat()}").json()["training"]["planned_training_offer"]
    assert oferta["available"] and "kcal" not in oferta
    cliente.post(URL)
    assert com_modelo.planned_training[(ALUNO, HOJE)].get("kcal") is None


def test_slot_sem_nome_nem_sequencia_usa_o_rotulo_neutro(db, monkeypatch):
    monkeypatch.setattr(planned, "_resolve_slot", lambda *a, **k: (7, {"items": []}))
    monkeypatch.setattr("app.periodization.time_estimate.estimate_slot_time", lambda items: {"total_seconds": 2700})
    assert _client().post(URL).status_code == 200
    assert db.planned_training[(ALUNO, HOJE)]["slot"] == labels.PLANNED_TRAINING_SLOT_FALLBACK_LABEL


def test_meta_explicita_expoe_a_kcal_so_com_previsto():
    com = dt.compute_daily_target(SUJEITO, _explicito(), dt.DayContext(day=HOJE, planned_training=PREVISTO))
    base = dt.compute_daily_target(SUJEITO, _explicito(), dt.DayContext(day=HOJE))
    assert com.to_dict()["planned_training_kcal"] == pytest.approx(com.tdee.kcal - base.tdee.kcal, abs=1)
    assert "planned_training_kcal" not in base.to_dict()


def test_meta_adaptativa_kcal_do_previsto_e_o_ajuste_ou_none_com_historico_curto():
    adaptativo = dt.PlanParams(strategy_params=st.StrategyParams.defaults_for(st.Strategy.MAINTENANCE),
                               tdee_mode=ee.TdeeMode.ADAPTIVE_BALANCE)
    estados = _estados(treino=set(range(0, 40, 2)))
    hoje = estados[-1].day
    dias = _dias(estados, range(0, 40, 2))
    est = ae.estimate_for_day(estados, hoje, hoje, {}, planned_training_days=dias)
    sem_est = ae.estimate_for_day(estados, hoje, hoje, {})
    meta = dt.compute_daily_target(SUJEITO, adaptativo, dt.DayContext(day=hoje, energy_estimate=est, planned_training=PREVISTO))
    sem = dt.compute_daily_target(SUJEITO, adaptativo, dt.DayContext(day=hoje, energy_estimate=sem_est))
    assert meta.to_dict()["planned_training_kcal"] > 0
    assert meta.tdee.kcal - sem.tdee.kcal == pytest.approx(meta.to_dict()["planned_training_kcal"], abs=1)
    assert dt.LIMIT_TRAINING_PLANNED in _codigos_meta(meta)
    curtos = _estados(treino=set(range(ae.PLANNED_TRAINING_MIN_CONFIRMED_DAYS - 1)))
    dia = curtos[-1].day
    est2 = ae.estimate_for_day(curtos, dia, dia, {}, planned_training_days=_dias(curtos, range(ae.PLANNED_TRAINING_MIN_CONFIRMED_DAYS - 1)))
    d = dt.compute_daily_target(SUJEITO, adaptativo, dt.DayContext(day=dia, energy_estimate=est2, planned_training=PREVISTO)).to_dict()
    assert "planned_training_kcal" in d and d["planned_training_kcal"] is None


def test_meta_adaptativa_previsto_vs_provisorio_incremento_real():
    adaptativo = dt.PlanParams(strategy_params=st.StrategyParams.defaults_for(st.Strategy.MAINTENANCE),
                               tdee_mode=ee.TdeeMode.ADAPTIVE_BALANCE)
    estados = _estados(treino=set(range(0, 40, 2)))
    estado = estados[-1]
    hoje, dias = estado.day, _dias(estados, range(0, 40, 2))
    previsto, _ = ae.planned_training_adjustment(estado, dias)

    def _meta(prov, com_previsto):
        est = ae.estimate_for_day(estados, hoje, hoje, {hoje: prov} if prov else {},
                                  planned_training_days=dias if com_previsto else None)
        return dt.compute_daily_target(SUJEITO, adaptativo, dt.DayContext(
            day=hoje, energy_estimate=est, planned_training=PREVISTO if com_previsto else None))

    # provisorio positivo menor que o previsto: o previsto vence e o incremento e a diferenca
    prov = ae.ProvisionalActivity(
        imported_kcal=estado.activity_average_kcal + (previsto / 2) / ae.ACTIVITY_ADJUSTMENT_COEFFICIENT)
    sem, com = _meta(prov, False), _meta(prov, True)
    prov_ajuste = sem.tdee.adaptive.adjustment_kcal if sem.tdee.adaptive else None
    incremento = com.to_dict()["planned_training_kcal"]
    assert 0 < prov_ajuste < previsto
    assert incremento == pytest.approx(previsto - prov_ajuste, abs=1)
    assert com.tdee.kcal - sem.tdee.kcal == pytest.approx(incremento, abs=1)
    assert dt.LIMIT_TRAINING_PLANNED in _codigos_meta(com)
    # provisorio maior: vence, o previsto nao soma nada e nao avisa
    grande = ae.ProvisionalActivity(imported_kcal=100000.0)
    venc = _meta(grande, True)
    assert venc.to_dict().get("planned_training_kcal") is None
    assert dt.LIMIT_TRAINING_PLANNED not in _codigos_meta(venc)


def test_sem_a_129_o_dia_de_hoje_responde_igual_ao_baseline_sem_previsto(com_modelo):
    cliente = _client()
    base = cliente.get(f"/nutrition/days/{HOJE.isoformat()}").json()
    hash0 = _hash(com_modelo)
    com_modelo.planned_training_table = False
    planned.reset_table_cache()
    r = cliente.get(f"/nutrition/days/{HOJE.isoformat()}")
    assert r.status_code == 200
    treino = r.json()["training"]
    assert treino.get("planned_training") is None and treino.get("planned_training_offer") is None
    assert r.json()["target"]["kcal"] == base["target"]["kcal"] and _hash(com_modelo) == hash0


def test_slot_com_200_caracteres_grava_120(db, monkeypatch):
    monkeypatch.setattr(planned, "_resolve_slot", lambda *a, **k: (7, {"name": "X" * 200, "items": []}))
    monkeypatch.setattr("app.periodization.time_estimate.estimate_slot_time", lambda items: {"total_seconds": 2700})
    assert _client().post(URL).status_code == 200
    assert len(db.planned_training[(ALUNO, HOJE)]["slot"]) == planned.SLOT_MAX_LEN == 120


def test_post_outra_data_422_nao_e_hoje(com_modelo):
    r = _client().post(f"/nutrition/days/{(HOJE - timedelta(days=1)).isoformat()}/planned-training")
    assert r.status_code == 422 and dt.ERR_PLANNED_TRAINING_NOT_TODAY in r.text and not com_modelo.planned_training


def test_post_sem_modelo_422(db):  # `_resolve_slot` do fixture `db` devolve (None, None)
    r = _client().post(URL)
    assert r.status_code == 422 and dt.ERR_PLANNED_TRAINING_NO_TEMPLATE in r.text and not db.planned_training


def test_post_sem_a_tabela_503(com_modelo):
    com_modelo.planned_training_table = False
    planned.reset_table_cache()
    assert _client().post(URL).status_code == 503 and not com_modelo.planned_training


def test_aluno_sem_acesso_403(com_modelo):
    intruso = _client(user_id=OUTRO)
    assert intruso.post(f"{URL}?user_id={ALUNO}").status_code == 403
    assert intruso.delete(f"{URL}?user_id={ALUNO}").status_code == 403
    assert not com_modelo.planned_training


# --- 7. record_on_session_start -----------------------------------------------------------------------------------


def test_session_start_grava_com_origem_session_start(com_modelo, monkeypatch):
    import app.db as appdb
    import app.intelligence.dashboard.time_windows as tw

    monkeypatch.setattr(appdb, "transaction", com_modelo.transaction if hasattr(com_modelo, "transaction") else com_modelo.conn)
    monkeypatch.setattr(tw, "user_today_for", lambda conn, user_id: HOJE)
    planned.reset_table_cache()
    planned.record_on_session_start(ALUNO, HOJE)
    assert com_modelo.planned_training[(ALUNO, HOJE)]["source"] == planned.SOURCE_SESSION_START


def test_session_start_depois_de_desfazer_reativa_o_previsto(com_modelo, monkeypatch):
    import app.db as appdb
    import app.intelligence.dashboard.time_windows as tw

    cliente = _client()
    assert cliente.post(URL).status_code == 200 and cliente.delete(URL).status_code == 200
    assert com_modelo.planned_training[(ALUNO, HOJE)]["cancelled_at"] is not None
    monkeypatch.setattr(appdb, "transaction", com_modelo.transaction if hasattr(com_modelo, "transaction") else com_modelo.conn)
    monkeypatch.setattr(tw, "user_today_for", lambda conn, user_id: HOJE)
    planned.record_on_session_start(ALUNO, HOJE)
    linha = com_modelo.planned_training[(ALUNO, HOJE)]
    assert linha["cancelled_at"] is None and linha["source"] == planned.SOURCE_SESSION_START


def test_start_session_nao_cai_quando_a_nutricao_falha(harness, monkeypatch):
    import app.db as appdb
    from app import workout_sessions

    def _quebra(*a, **k):
        raise RuntimeError("banco fora")

    harness()
    monkeypatch.setattr(appdb, "transaction", _quebra)  # o que a nutricao abre ao registrar o previsto
    out = workout_sessions.start_session(SessionStartIn(), identity=IDENTITY)
    assert out["status"] == "ok"


def test_estado_planned_sobrevive_ao_round_trip_gravado():
    estados = _estados(treino=set(range(0, 40, 2)))
    hoje = estados[-1].day
    est = ae.estimate_for_day(estados, hoje, hoje, {}, planned_training_days=_dias(estados, range(0, 40, 2)))
    assert est.adjustment_state == ae.ADJUSTMENT_STATE_PLANNED
    gravado = ee.adaptive_tdee_result(est, TMB).to_dict()
    relido = ee.tdee_result_from_stored(gravado)
    assert relido is not None and relido.adaptive.adjustment_state == "planned"
    assert labels.ADJUSTMENT_STATE_LABELS["planned"]


def test_session_start_nunca_propaga_excecao(monkeypatch):
    import app.db as appdb

    def _quebra(*a, **k):
        raise RuntimeError("banco fora")

    monkeypatch.setattr(appdb, "transaction", _quebra)
    planned.record_on_session_start(ALUNO, HOJE)  # nao levanta
