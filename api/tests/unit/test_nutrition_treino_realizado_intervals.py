"""ADR 0059: atividade importada do Intervals que CONTA no dia é treino REALIZADO (card e ajuste de energia).

Dono do fato: `adaptive_energy.has_realized_training`/`planned_training_applies`. O tipo de dia do ciclo
(`is_training_day`) segue só pelas sessões do app."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from types import SimpleNamespace

from app import nutrition_days as days_mod
from app import nutrition_planned_training as planned
from app import nutrition_targets_service as svc
from app.domain.nutrition import activity_energy as act
from app.domain.nutrition import adaptive_energy as ae
from app.domain.nutrition import daily_target as dt
from app.domain.nutrition.plan import build_plan_settings
from app.nutrition_energy_service import EnergyHistory

HOJE = date(2026, 12, 6)
PREVISTO = dt.PlannedTraining(minutes=64.0, source="button")
INICIO = datetime(2026, 12, 6, 7, 0)


def _ativ(id_="a1", kcal=548.0, minutos=64.0, correcao=None, start=INICIO, external_id=None):
    bruta = act.RawActivity(
        id=id_, start=start, duration_seconds=minutos * 60, kind="run", name="Morning Virtual Run",
        calories_kcal=kcal, calorie_mode="active", external_id=external_id, correction=correcao,
    )
    return act.normalize_activity(bruta)


def _dia(*atividades, day=HOJE):
    atividades = act.deduplicate(atividades)
    return act.DayActivity(day=day, confirmed=False, active_kcal=None, activities=tuple(atividades))


def _adaptativo():
    return build_plan_settings(strategy="maintenance", tdee_mode="adaptive_balance").settings


def _entradas(settings, dias=()):
    historico = EnergyHistory(days=tuple(dias))
    return svc.UserInputs(
        planned_training=PREVISTO, energy={svc.energy_key(settings): historico}, intervals_loaded=True,
    )


def test_fato_unico_sessao_ou_importada_que_conta():
    assert ae.has_realized_training(False, 0) is False
    assert ae.has_realized_training(True, 0) is True
    assert ae.has_realized_training(False, 1) is True
    assert ae.planned_training_applies(HOJE, HOJE, False, 1) is False
    assert ae.planned_training_applies(HOJE, HOJE, False, 0) is True
    assert ae.planned_training_applies(HOJE, HOJE, True, 0) is False


def test_adaptativo_com_importada_hoje_o_previsto_some_e_o_dia_de_treino_nao_muda():
    settings = _adaptativo()
    comp = svc.compute_day(_entradas(settings, [_dia(_ativ())]), settings, HOJE, HOJE)
    assert comp.context.planned_training is None
    assert comp.target.planned_training_applied is False
    assert comp.context.is_training_day is False  # o ciclo de macros segue só pelas sessões do app
    assert comp.context.training_known is True and comp.context.week_training_days is None


def test_adaptativo_dia_sem_nada_mantem_o_previsto():
    settings = _adaptativo()
    for dias in ([], [_dia()]):
        comp = svc.compute_day(_entradas(settings, dias), settings, HOJE, HOJE)
        assert comp.context.planned_training == PREVISTO


def test_adaptativo_excluida_ou_duplicata_ou_sem_kcal_nao_conta():
    settings = _adaptativo()
    excluida = _ativ(correcao=act.ActivityCorrection(activity_id="a1", action="exclude"))
    sem_kcal = _ativ("a3", kcal=None)
    dup1, dup2 = _ativ("d1", external_id="X"), _ativ("d2", external_id="X", start=INICIO + timedelta(hours=3))
    assert _dia(dup1, dup2).counted and len(_dia(dup1, dup2).counted) == 1  # a duplicata certa sai; sobra 1
    for dia in (_dia(excluida), _dia(sem_kcal)):
        assert EnergyHistory(days=(dia,)).counted_imported_on(HOJE) == 0
        comp = svc.compute_day(_entradas(settings, [dia]), settings, HOJE, HOJE)
        assert comp.context.planned_training == PREVISTO
    assert EnergyHistory(days=(_dia(dup1, dup2),)).counted_imported_on(HOJE) == 1


def test_atividade_de_outro_dia_nao_apaga_o_previsto_de_hoje():
    settings = _adaptativo()
    ontem = HOJE - timedelta(days=1)
    dia = _dia(_ativ(start=datetime(2026, 12, 5, 7, 0)), day=ontem)
    assert svc.compute_day(_entradas(settings, [dia]), settings, HOJE, HOJE).context.planned_training == PREVISTO


def test_sessao_do_app_continua_apagando_e_vira_dia_de_treino():
    ctx = dt.day_context_for(
        HOJE, HOJE, [dt.SessionFacts(calories_kcal=300.0, duration_seconds=2700)], planned_training=PREVISTO
    )
    assert ctx.is_training_day is True and ctx.planned_training is None


def test_payload_realizadas_traz_so_as_que_contam_com_a_kcal_do_motor():
    boa = _ativ()
    excluida = _ativ("a2", correcao=act.ActivityCorrection(activity_id="a2", action="exclude"), start=INICIO + timedelta(hours=5))
    lista = _dia(boa, excluida).realized_public()
    assert [i["id"] for i in lista] == ["a1"]
    assert lista[0]["kcal"] == 548.0 and lista[0]["duration_minutes"] == 64.0 and lista[0]["name"] == "Morning Virtual Run"
    assert lista[0]["start"] == INICIO.isoformat()


class _Cur:
    def execute(self, *a, **k):
        pass

    def fetchall(self):
        return []


def _treino(realizadas, monkeypatch):
    monkeypatch.setattr(planned, "has_table", lambda cur: True)
    monkeypatch.setattr(planned, "read_active", lambda *a, **k: {"slot": "A", "minutes": 64.0, "source": "button"})
    entradas = SimpleNamespace(sessions={}, series=None)
    return days_mod._training(_Cur(), 2, HOJE, HOJE, None, None, entradas, None, None, realizadas)


def test_training_expoe_realizadas_e_esconde_o_previsto(monkeypatch):
    realizadas = _dia(_ativ()).realized_public()
    treino = _treino(realizadas, monkeypatch)
    assert treino["realized_imported_activities"] == realizadas
    assert treino["planned_training"] is None and treino["is_training_day"] is False


def test_training_sem_realizadas_mantem_o_previsto(monkeypatch):
    treino = _treino(None, monkeypatch)
    assert treino["realized_imported_activities"] == []
    assert treino["planned_training"] is not None


# --- Rework: contagem única, paridade meta x diário, chave interna, modos -------------------------------------------


def _extra(id_="e1", kcal=548.0, correcao=None, start=INICIO):
    return svc.ExtraActivity(
        kind="run", calories_kcal=kcal, label="Morning Virtual Run", duration_seconds=3840.0, start=start,
        external_id=None, activity_id=id_, correction=correcao,
    )


def _explicito(extras, em_dia=True, tdee_mode="explicit_training"):
    settings = build_plan_settings(strategy="maintenance", tdee_mode=tdee_mode).settings
    entradas = svc.UserInputs(
        planned_training=PREVISTO, extra_activities={HOJE: list(extras)}, intervals_in_sync=em_dia,
        intervals_loaded=True, extras_loaded=True,
    )
    return settings, entradas


def test_day_context_for_nao_reconta_extras_so_usa_a_contagem_do_dono():
    # `extras` sozinhas não decidem; só `imported_activities_today` (fato do dono entregue pelo serviço).
    assert dt.day_context_for(HOJE, HOJE, [], [_extra()], planned_training=PREVISTO).planned_training == PREVISTO
    ctx = dt.day_context_for(HOJE, HOJE, [], [], planned_training=PREVISTO, imported_activities_today=1)
    assert ctx.planned_training is None and ctx.is_training_day is False


def test_explicito_e_automatico_importada_apaga_o_previsto_com_ou_sem_sincronia():
    for modo, em_dia in (("explicit_training", True), ("auto_intervals", True), ("auto_intervals", False)):
        settings, entradas = _explicito([_extra()], em_dia, modo)
        comp = svc.compute_day(entradas, settings, HOJE, HOJE)
        assert comp.context.planned_training is None, (modo, em_dia)
        assert comp.context.is_training_day is False


def test_explicito_excluida_pelo_usuario_mantem_o_previsto():
    excluida = _extra(correcao=act.ActivityCorrection(activity_id="e1", action="exclude"))
    sem_kcal = _extra("e2", kcal=None)
    for extra in (excluida, sem_kcal):
        settings, entradas = _explicito([extra])
        assert svc.compute_day(entradas, settings, HOJE, HOJE).context.planned_training == PREVISTO
    assert svc.imported_counted_from_extras([]) == 0


def test_embutido_nunca_tem_previsto_nem_extras():
    # Modo embutido: `load_user_inputs` não carrega extras nem retrato (gate `sums_extra_activities or is_adaptive`).
    settings = build_plan_settings(strategy="maintenance", tdee_mode="included_in_factor").settings
    assert not settings.sums_extra_activities and not settings.is_adaptive


def _paridade(settings, entradas, monkeypatch, realizadas):
    comp = svc.compute_day(entradas, settings, HOJE, HOJE)
    treino = _treino(realizadas, monkeypatch)
    meta_soma_previsto = comp.context.planned_training is not None
    card_mostra_previsto = treino["planned_training"] is not None
    assert meta_soma_previsto == card_mostra_previsto


def test_paridade_meta_e_card_adaptativo(monkeypatch):
    settings = _adaptativo()
    for dias in ([], [_dia(_ativ())]):
        entradas = _entradas(settings, dias)
        realizadas = dias[0].realized_public() if dias else []
        _paridade(settings, entradas, monkeypatch, realizadas)


def test_paridade_meta_e_card_explicito_e_automatico(monkeypatch):
    for modo, em_dia in (("explicit_training", True), ("auto_intervals", True), ("auto_intervals", False)):
        for extras in ([], [_extra()]):
            settings, entradas = _explicito(extras, em_dia, modo)
            realizadas = _dia(_ativ()).realized_public() if extras else []
            _paridade(settings, entradas, monkeypatch, realizadas)


class _Conn:
    def cursor(self):
        return self

    def __enter__(self):
        return _Cur()

    def __exit__(self, *a):
        return False


def test_build_day_move_a_chave_interna_para_training_e_nao_vaza(monkeypatch):
    realizadas = _dia(_ativ()).realized_public()
    meta = {"kcal_target": 2500.0, "planned_training_kcal": None, "tdee_basis": None, "extra_activity": None}
    m = monkeypatch.setattr
    m(days_mod, "fetch_target_user", lambda cur, aluno: {"id": aluno})
    m(days_mod, "_today_for", lambda conn, aluno: HOJE)
    m(days_mod, "ensure_diary_targets", lambda *a, **k: SimpleNamespace(rows={HOJE: meta}, actions={HOJE: SimpleNamespace(value="kept")}))
    m(days_mod, "read_meal_rows", lambda *a, **k: [])
    m(days_mod, "meals_public", lambda *a, **k: [])
    m(days_mod, "_read_day_log", lambda *a, **k: None)
    m(days_mod, "load_user_inputs", lambda *a, **k: SimpleNamespace(sessions={}, series=None))
    m(days_mod, "read_stored_energy", lambda *a, **k: svc.StoredEnergy())
    m(days_mod, "energy_detail", lambda *a, **k: {days_mod.REALIZED_KEY: realizadas, "activities": None})
    m(days_mod.adjustments, "read_closure", lambda *a, **k: None)
    m(days_mod, "_late_activity", lambda *a, **k: None)
    m(planned, "has_table", lambda cur: True)
    m(planned, "read_active", lambda *a, **k: {"slot": "A", "minutes": 64.0, "source": "button"})
    corpo = days_mod.build_day(_Conn(), 2, HOJE)
    assert days_mod.REALIZED_KEY not in corpo["energy_detail"]
    assert corpo["training"]["realized_imported_activities"] == realizadas
    assert corpo["training"]["planned_training"] is None


def test_build_day_dispensa_do_cardio_previsto_le_o_neat_do_registro_gravado(monkeypatch):
    """#622: `read_stored_energy` devolve `StoredEnergy`; o estado da dispensa (#606) sai do `tdee.neat` gravado."""
    meta = {"kcal_target": 2500.0, "planned_training_kcal": None, "tdee_basis": "neat_steps", "extra_activity": None}
    m = monkeypatch.setattr
    m(days_mod, "fetch_target_user", lambda cur, aluno: {"id": aluno})
    m(days_mod, "_today_for", lambda conn, aluno: HOJE)
    m(days_mod, "ensure_diary_targets", lambda *a, **k: SimpleNamespace(rows={HOJE: meta}, actions={HOJE: SimpleNamespace(value="kept")}))
    m(days_mod, "read_meal_rows", lambda *a, **k: [])
    m(days_mod, "meals_public", lambda *a, **k: [])
    m(days_mod, "_read_day_log", lambda *a, **k: None)
    m(days_mod, "load_user_inputs", lambda *a, **k: SimpleNamespace(sessions={}, series=None))
    gravado = svc.StoredEnergy(tdee={"mode": "neat_steps", "neat": {"cardio_forecast_kcal": 120}})
    m(days_mod, "read_stored_energy", lambda *a, **k: gravado)
    m(days_mod, "energy_detail", lambda *a, **k: {days_mod.REALIZED_KEY: None, "activities": None})
    m(days_mod, "_cardio_forecast_dismissed", lambda *a, **k: False)
    m(days_mod.adjustments, "read_closure", lambda *a, **k: None)
    m(days_mod, "_late_activity", lambda *a, **k: None)
    m(planned, "has_table", lambda cur: True)
    m(planned, "read_active", lambda *a, **k: None)
    corpo = days_mod.build_day(_Conn(), 2, HOJE)
    assert corpo["cardio_forecast_dismissed"] is False
