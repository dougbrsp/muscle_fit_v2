"""#606: no modo NEAT a meta de HOJE inclui o extra de cardio com passos previsto pelo padrão das 4 semanas (ADR 0084).
Dono da regra: `domain/nutrition/neat.py`; o motor do dia (`daily_target`) reconcilia com o real."""

from __future__ import annotations

import importlib.util
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import nutrition_days as days_mod
from app import nutrition_targets_service as svc
from app.domain.nutrition import daily_target as dt
from app.domain.nutrition import energy_expenditure as ee
from app.domain.nutrition import labels, neat
from app.domain.nutrition import plan as plan_mod
from app.domain.nutrition.anthropometrics import ActivityLevel, Sex, Subject
from app.domain.nutrition.subject import Reading, SubjectSeries
from app.nutrition_energy_service import WeightReading
from app.security import Identity, get_current_identity

HOJE = date(2026, 12, 20)  # domingo
DOMINGOS = neat.cardio_forecast_history_dates(HOJE)
KPS = 0.0275
EXTRA_269 = 450.0 - 60 * neat.DEFAULT_WALK_STEPS_PER_MIN * KPS  # 268,5: caminhada de 60 min sem cadência, 450 kcal ativas


def _caminhada(dia: date, kcal: float = 450.0, activity_id: str = "1") -> ee.ExtraActivity:
    return ee.ExtraActivity(kind="cardio", calories_kcal=kcal, label="Morning Walk", duration_seconds=3600,
                            start=datetime.combine(dia, datetime.min.time()) + timedelta(hours=7),
                            activity_id=f"{dia.isoformat()}-{activity_id}", sport_type="Walk")


def _settings(mode: str = "neat_steps", **extra):
    estrategia = extra.pop("strategy", "cutting")
    kw = {"kcal_per_step": KPS, **extra} if mode == "neat_steps" else {}
    v = plan_mod.build_plan_settings(strategy=estrategia, tdee_mode=mode, activity_level="moderate", **kw)
    assert v.ok, v.errors
    return v.settings


def _entradas(extras_por_dia: dict, *, loaded: bool = True, dismissed=frozenset()):
    series = SubjectSeries(
        sex="male", birth_date=date(1990, 1, 1), height_cm=180.0, activity_level="moderate",
        weight=(WeightReading(90.0, date(2026, 11, 1), None, None),),
        bioimpedance_body_fat=(Reading(15.0, date(2026, 11, 1)),),
    )
    passos = {HOJE - timedelta(days=i): 8000 for i in range(40)}
    return svc.UserInputs(series=series, extra_activities={d: list(v) for d, v in extras_por_dia.items()}, steps=passos,
                          cardio_history_loaded=loaded, cardio_forecast_dismissed=frozenset(dismissed))


def _hoje(entradas, settings=None, dia=HOJE, today=HOJE):
    return svc.compute_day_raw(entradas, settings or _settings(), dia, today)


def _regular():
    return {d: [_caminhada(d)] for d in DOMINGOS}


# --- regra pura (dono `neat`) ---------------------------------------------------------------------------------------

def test_padrao_regular_preve_a_mediana_e_sem_padrao_nao_preve():
    assert neat.cardio_forecast_kcal([EXTRA_269] * 4) == pytest.approx(EXTRA_269)
    assert neat.cardio_forecast_kcal([EXTRA_269, EXTRA_269, 0, 0]) is None  # 2 de 4
    assert neat.cardio_forecast_kcal([EXTRA_269, EXTRA_269, 50.0, 0]) is None  # 50 não passa do limiar
    assert neat.cardio_forecast_kcal([]) is None


def test_previsao_e_a_mediana_e_nunca_passa_dela():
    extras = [60.0, 100.0, 300.0, 1000.0]
    previsto = neat.cardio_forecast_kcal(extras)
    assert previsto == 200.0 and previsto <= sorted(extras)[1] + (sorted(extras)[2] - sorted(extras)[1]) / 2
    assert neat.cardio_forecast_kcal([0.0, 80.0, 90.0, 1000.0]) == 85.0  # dia sem cardio puxa a mediana para baixo


def test_so_hoje_e_sem_dispensa():
    assert neat.cardio_forecast_applies(HOJE, HOJE, False)
    assert not neat.cardio_forecast_applies(HOJE - timedelta(days=1), HOJE, False)
    assert not neat.cardio_forecast_applies(HOJE + timedelta(days=1), HOJE, False)
    assert not neat.cardio_forecast_applies(HOJE, HOJE, True)
    assert neat.reconciled_cardio_forecast(200.0, ()) == 200.0


# --- serviço + motor -------------------------------------------------------------------------------------------------

def test_quatro_domingos_de_269_preveem_269_e_entram_na_composicao():
    base = _hoje(_entradas({}))
    comp = _hoje(_entradas(_regular()))
    assert comp.context.cardio_forecast_kcal == pytest.approx(EXTRA_269)
    assert comp.target.tdee.neat.cardio_forecast_kcal == pytest.approx(EXTRA_269)
    assert comp.target.tdee.kcal == pytest.approx(base.target.tdee.kcal + EXTRA_269)
    quebra = ee.tdee_breakdown(comp.target.tdee, comp.target.extra_activity.kcal, comp.target.tdee_basis,
                               comp.target.extra_activity.to_dict()["items"])
    partes = {p.code: p.kcal for p in quebra.parts}
    assert partes[ee.BREAKDOWN_CARDIO_FORECAST] == 269  # meio para cima (`_round_step`), não o round() bancário
    assert ee.BREAKDOWN_STRENGTH not in partes  # a previsão não vira "treino de força"
    assert sum(partes.values()) == quebra.total_kcal
    assert labels.TDEE_BREAKDOWN_PART_LABELS[ee.BREAKDOWN_CARDIO_FORECAST] == "Extra de cardio previsto (estimado)"
    gravado = ee.tdee_result_from_stored(comp.target.tdee.to_dict())
    assert gravado.neat.cardio_forecast_kcal == pytest.approx(EXTRA_269)


def test_dois_de_quatro_nao_preve():
    extras = {d: [_caminhada(d)] for d in DOMINGOS[:2]}
    comp = _hoje(_entradas(extras))
    assert comp.context.cardio_forecast_kcal is None and comp.target.tdee.neat.cardio_forecast_kcal is None


def test_historico_usa_o_coeficiente_vigente():
    # o extra de cada domingo é refeito com o kcal/passo do plano de hoje (decisão 3)
    comp = _hoje(_entradas(_regular()))
    assert comp.context.cardio_forecast_kcal == pytest.approx(neat.step_extra_kcal(450.0, 6600.0, KPS))


def test_sessao_importada_hoje_substitui_a_previsao_sem_somar():
    real = {**_regular(), HOJE: [_caminhada(HOJE, kcal=350.0)]}
    sem_historico = _hoje(_entradas({HOJE: [_caminhada(HOJE, kcal=350.0)]}))
    comp = _hoje(_entradas(real))
    assert comp.target.tdee.neat.cardio_forecast_kcal is None
    assert comp.target.tdee.kcal == pytest.approx(sem_historico.target.tdee.kcal)


def test_dia_passado_fica_sem_previsao():
    ontem = HOJE - timedelta(days=7)
    extras = {d: [_caminhada(d)] for d in neat.cardio_forecast_history_dates(ontem)}
    comp = _hoje(_entradas(extras), dia=ontem)
    assert comp.context.cardio_forecast_kcal is None


def test_dispensa_tira_a_previsao_do_dia_e_nao_muda_o_historico():
    comp = _hoje(_entradas(_regular(), dismissed={HOJE}))
    assert comp.context.cardio_forecast_kcal is None and comp.target.tdee.neat.cardio_forecast_kcal is None
    # domingo seguinte: o dia dispensado entra no histórico com o extra REAL de sempre
    seguinte = HOJE + timedelta(days=7)
    extras = {**_regular(), HOJE: [_caminhada(HOJE)]}
    com = svc.compute_day_raw(_entradas(extras, dismissed={HOJE}), _settings(), seguinte, seguinte)
    sem = svc.compute_day_raw(_entradas(extras), _settings(), seguinte, seguinte)
    assert com.context.cardio_forecast_kcal == sem.context.cardio_forecast_kcal == pytest.approx(EXTRA_269)


def test_sem_historico_carregado_nao_preve():
    assert _hoje(_entradas(_regular(), loaded=False)).context.cardio_forecast_kcal is None


def test_gasto_previsto_do_598_nao_soma_a_previsao():
    sujeito = Subject(Sex.MALE, 35, 180.0, 90.0, body_fat_percent=15.0, activity_level=ActivityLevel.MODERATE)
    params = _settings().plan_params(None)
    ctx = dt.DayContext(day=HOJE, steps=neat.StepsInput(8000.0, "day"), cardio_forecast_kcal=EXTRA_269, tdee_override_kcal=3000.0)
    meta = dt.compute_daily_target(sujeito, params, ctx)
    assert meta.tdee.kcal == 3000.0 and meta.tdee.neat.cardio_forecast_kcal is None


@pytest.mark.parametrize("modo", ["explicit_training", "included_in_factor", "auto_intervals", "adaptive_balance"])
def test_modos_fora_do_neat_ficam_identicos_no_hash(modo):
    settings = _settings(modo)
    com = _hoje(_entradas(_regular()), settings)
    sem = _hoje(_entradas(_regular(), loaded=False), settings)
    assert "cardio_forecast_kcal" not in com.context.to_dict()
    assert svc.inputs_fingerprint(1, com) == svc.inputs_fingerprint(1, sem)
    assert com.target.tdee.kcal == sem.target.tdee.kcal


def test_neat_sem_previsao_mantem_o_hash_e_com_previsao_entra_no_payload():
    sem = _hoje(_entradas({}))
    assert "cardio_forecast_kcal" not in sem.context.to_dict()
    assert "cardio_forecast_kcal" not in sem.target.tdee.neat.to_dict()
    com = _hoje(_entradas(_regular()))
    assert com.context.to_dict()["cardio_forecast_kcal"] == pytest.approx(EXTRA_269)


# --- migração 147 ----------------------------------------------------------------------------------------------------

def _migracao():
    caminho = Path(svc.__file__).parents[1] / "db" / "migrations" / "147_nutrition_cardio_forecast_dismissals.py"
    spec = importlib.util.spec_from_file_location("m147", caminho)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _Db:
    dry_run = False

    def __init__(self, com_tabela: bool):
        self.com_tabela, self.sql = com_tabela, []

    def query(self, sql, params=None):
        m = _migracao_mod
        if "information_schema.TABLES" in sql:
            return [{"TABLE_NAME": "users", "ENGINE": "InnoDB"}] + (
                [{"TABLE_NAME": m.TABLE, "ENGINE": "InnoDB"}] if self.com_tabela else [])
        if "information_schema.COLUMNS" in sql:
            linhas = [{"TABLE_NAME": "users", "COLUMN_NAME": "id", "COLUMN_TYPE": "bigint", "IS_NULLABLE": "NO", "COLUMN_KEY": "PRI"}]
            if self.com_tabela:
                linhas += [{"TABLE_NAME": m.TABLE, "COLUMN_NAME": c, "COLUMN_TYPE": t, "IS_NULLABLE": n, "COLUMN_KEY": ""}
                           for c, (t, n) in m.EXPECTED_COLUMNS.items()]
            return linhas
        if self.com_tabela:
            return [{"INDEX_NAME": m.UQ_USER_DAY, "SEQ_IN_INDEX": i + 1, "COLUMN_NAME": c, "NON_UNIQUE": 0}
                    for i, c in enumerate(m.EXPECTED_INDEX_COLUMNS)]
        return []

    def execute(self, sql, params=None):
        self.sql.append(sql)


_migracao_mod = _migracao()


def test_migracao_147_idempotente_com_down():
    m = _migracao_mod
    vazio = _Db(False)
    m.up(vazio)
    assert vazio.sql == [m.CREATE_SQL] and "UNIQUE KEY" in m.CREATE_SQL and "exercise_catalog" not in m.CREATE_SQL
    assert ";" not in m.CREATE_SQL
    pronto = _Db(True)
    m.up(pronto)
    assert pronto.sql == []
    m.down(pronto)
    assert pronto.sql == [m.DROP_TABLE_SQL]
    sem = _Db(False)
    m.down(sem)
    assert sem.sql == []


# --- rotas de dispensa -----------------------------------------------------------------------------------------------

ALUNO, OUTRO = 2, 4
URL = f"/nutrition/days/{HOJE.isoformat()}/cardio-forecast-dismissal"


class _Cur:
    def __init__(self, log):
        self.log = log

    def execute(self, sql, params=None):
        self.log.append((sql, params))

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _Conn:
    def __init__(self, log):
        self.log = log

    def cursor(self):
        return _Cur(self.log)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.fixture
def rotas(monkeypatch):
    log: list = []
    monkeypatch.setattr(days_mod, "_connect", lambda: _Conn(log))
    monkeypatch.setattr(days_mod, "_require_tables", lambda cur: None)
    monkeypatch.setattr(days_mod, "has_cardio_forecast_dismissals_table", lambda cur: True)
    monkeypatch.setattr(days_mod, "fetch_target_user", lambda cur, uid: {"id": uid})
    monkeypatch.setattr(days_mod, "_today_for", lambda conn, uid: HOJE)
    monkeypatch.setattr(days_mod, "build_day", lambda conn, uid, dia: {"local_date": dia.isoformat(), "user": uid})
    return log


def _cliente(role="regular", user_id=ALUNO):
    app = FastAPI()
    app.include_router(days_mod.router)
    app.dependency_overrides[get_current_identity] = lambda: Identity(user_id=user_id, role=role, source="session")
    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.usefixtures("permissoes_por_papel")
def test_put_e_delete_gravam_e_apagam_a_dispensa(rotas):
    r = _cliente().put(URL)
    assert r.status_code == 200 and r.json()["local_date"] == HOJE.isoformat()
    assert rotas[-1][0].startswith("INSERT INTO nutrition_cardio_forecast_dismissals") and rotas[-1][1] == (ALUNO, HOJE)
    r = _cliente().delete(URL)
    assert r.status_code == 200
    assert rotas[-1][0].startswith("DELETE FROM nutrition_cardio_forecast_dismissals") and rotas[-1][1] == (ALUNO, HOJE)


@pytest.mark.usefixtures("permissoes_por_papel")
def test_dia_que_nao_e_hoje_e_data_invalida(rotas):
    r = _cliente().put(f"/nutrition/days/{(HOJE - timedelta(days=1)).isoformat()}/cardio-forecast-dismissal")
    assert r.status_code == 422 and r.json()["detail"]["error"] == days_mod.ERR_CARDIO_FORECAST_DISMISSAL_NOT_TODAY
    assert _cliente().put("/nutrition/days/2026-13-40/cardio-forecast-dismissal").status_code == 422
    assert not rotas


@pytest.mark.usefixtures("permissoes_por_papel")
def test_aluno_nao_mexe_no_dia_de_outro(rotas):
    r = _cliente().put(f"{URL}?user_id={OUTRO}")
    assert r.status_code in (403, 404) and not rotas


@pytest.mark.usefixtures("permissoes_por_papel")
def test_sem_a_147_responde_503(rotas, monkeypatch):
    monkeypatch.setattr(days_mod, "has_cardio_forecast_dismissals_table", lambda cur: False)
    r = _cliente().put(URL)
    assert r.status_code == 503 and r.json()["detail"]["migration"] == days_mod.CARDIO_FORECAST_DISMISSALS_MIGRATION


# --- helpers do dono (itens do guardião) -----------------------------------------------------------------------------

def _linhas(*extras):
    return ee.extra_activity_kcal(tuple(extras), credit_step_activities=True).lines


def test_extra_do_dia_do_historico_e_real_substitui_pelo_dono():
    linhas = _linhas(_caminhada(HOJE))
    assert neat.cardio_forecast_day_extra(linhas, KPS) == pytest.approx(EXTRA_269)
    assert neat.cardio_forecast_day_extra((), KPS) == 0.0
    assert neat.reconciled_cardio_forecast(200.0, linhas) is None  # sessão real que gera passos: substitui
    from dataclasses import replace as _r
    excluida = tuple(_r(linha, excluded_reason="user_excluded") for linha in linhas)
    assert neat.cardio_forecast_day_extra(excluida, KPS) == 0.0
    assert neat.reconciled_cardio_forecast(200.0, excluida) == 200.0


@pytest.mark.parametrize("dia,previsao,dispensa,esperado", [
    (HOJE, 269.0, False, False),  # previsão aplicada: oferece dispensar
    (HOJE, None, True, True),  # dispensa gravada (o gasto já sem previsão): oferece desfazer
    (HOJE, None, False, None),  # sem padrão regular ou com a sessão real importada: nada a dispensar
    (HOJE, 269.0, None, None),  # sem a 147
    (HOJE - timedelta(days=1), 269.0, True, None),  # fora de hoje
])
def test_estado_da_dispensa_so_quando_ha_o_que_dispensar(dia, previsao, dispensa, esperado):
    assert neat.cardio_forecast_dismissal_state(dia, HOJE, previsao, dispensa) is esperado


# --- equilíbrio semanal (#598) com a previsão ------------------------------------------------------------------------

QUARTA = date(2026, 12, 16)


def _semana(dia):
    seg = dia - timedelta(days=dia.weekday())
    return [seg + timedelta(days=i) for i in range(7)]


def test_equilibrio_hoje_sobe_o_gasto_futuros_sem_previsao_e_a_semana_fecha():
    from dataclasses import replace as _r
    sexta = QUARTA + timedelta(days=2)
    historico = {d: [_caminhada(d)] for d in (*neat.cardio_forecast_history_dates(QUARTA), *neat.cardio_forecast_history_dates(sexta))}
    settings = _settings(weekly_balance=True, strategy="maintenance")
    com_e = _r(_entradas(historico), balance_loaded=True)
    sem_e = _r(_entradas({}), balance_loaded=True)
    com = [svc.compute_day(com_e, settings, d, QUARTA) for d in _semana(QUARTA)]
    sem = [svc.compute_day(sem_e, settings, d, QUARTA) for d in _semana(QUARTA)]
    gastos_com = [d["tdee_kcal"] for d in com[0].weekly_balance["days"]]
    gastos_sem = [d["tdee_kcal"] for d in sem[0].weekly_balance["days"]]
    assert gastos_com[2] > gastos_sem[2]  # hoje (quarta) com a previsão
    assert svc.compute_day_raw(com_e, settings, sexta, QUARTA).context.cardio_forecast_kcal is None  # sexta regular, futura
    assert gastos_com[3:] == gastos_sem[3:] and gastos_com[:2] == gastos_sem[:2]  # futuros e passados sem ela
    kcal = [d["kcal"] for d in com[0].weekly_balance["days"]]
    assert abs(sum(kcal) - com[0].weekly_balance["weekly_target_kcal"]) < 2
    assert com[0].weekly_balance["weekly_target_kcal"] > sem[0].weekly_balance["weekly_target_kcal"]


def test_previsao_de_ontem_expira_na_virada_e_o_equilibrio_redistribui():
    """Ontem (quarta) teve previsão na meta congelada e o cardio não aconteceu: o alvo semanal de hoje (quinta) já sai sem
    ela (a quarta é recalculada sem previsão) e o que a quarta recebeu a mais sai dos dias em aberto (quinta a domingo)."""
    from dataclasses import replace as _r
    ontem, hoje = QUARTA, QUARTA + timedelta(days=1)
    historico = {d: [_caminhada(d)] for d in neat.cardio_forecast_history_dates(ontem)}
    settings = _settings(weekly_balance=True, strategy="maintenance")
    congelada_com = svc.compute_day_raw(_entradas(historico), settings, ontem, ontem)  # a quarta, quando era hoje
    congelada_sem = svc.compute_day_raw(_entradas({}), settings, ontem, ontem)
    assert congelada_com.context.cardio_forecast_kcal == pytest.approx(EXTRA_269)
    s_com, s_sem = congelada_com.target.kcal_target.kcal, congelada_sem.target.kcal_target.kcal
    base = _r(_entradas(historico), balance_loaded=True)
    assert svc.compute_day_raw(base, settings, ontem, hoje).context.cardio_forecast_kcal is None  # expirou na virada
    passados = {d: svc.compute_day_raw(base, settings, d, hoje).target.kcal_target.kcal for d in _semana(hoje)[:2]}
    com = svc.compute_day(_r(base, stored_kcal={**passados, ontem: s_com}), settings, hoje, hoje).weekly_balance
    sem = svc.compute_day(_r(base, stored_kcal={**passados, ontem: s_sem}), settings, hoje, hoje).weekly_balance
    assert com["weekly_target_kcal"] == sem["weekly_target_kcal"]  # a semana já não conta a previsão expirada
    assert com["days"][2]["fixed"] and com["days"][2]["kcal"] == pytest.approx(s_com, abs=0.5)  # meta congelada intacta
    abertos_com = sum(d["kcal"] for d in com["days"][3:])
    abertos_sem = sum(d["kcal"] for d in sem["days"][3:])
    assert abertos_sem - abertos_com == pytest.approx(s_com - s_sem, abs=1)  # a sobra de ontem sai dos dias em aberto
    assert sum(d["kcal"] for d in com["days"]) == pytest.approx(com["weekly_target_kcal"], abs=2)


# --- carregador ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("com_tabela", [True, False])
def test_load_user_inputs_carrega_historico_e_dispensas(monkeypatch, com_tabela):
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    monkeypatch.setattr(svc, "load_corrections", lambda cur, uid: [])
    monkeypatch.setattr(svc, "load_steps_by_day", lambda *a: {})
    monkeypatch.setattr(svc, "has_cardio_forecast_dismissals_table", lambda cur: com_tabela)
    log: list = []
    cur = MagicMock()
    cur.execute.side_effect = lambda sql, params=None: log.append((sql, params))
    cur.fetchone.return_value = {}
    cur.fetchall.side_effect = lambda: [{"local_date": HOJE}] if log[-1][0] == svc.CARDIO_FORECAST_DISMISSALS_SQL else []
    neat_plano = SimpleNamespace(is_neat=True, weekly_balance_active=False, is_adaptive=False, strategy=None,
                                 is_auto_intervals=False, sums_extra_activities=True)
    entradas = svc.load_user_inputs(cur, 1, HOJE, HOJE, HOJE, [neat_plano])
    assert entradas.cardio_history_loaded is True
    assert entradas.cardio_forecast_dismissed == (frozenset({HOJE}) if com_tabela else frozenset())
    assert any(sql == svc.CARDIO_FORECAST_DISMISSALS_SQL for sql, _ in log) is com_tabela
    extras = [p for sql, p in log if sql == svc.EXTRA_ACTIVITIES_SQL]
    assert extras and HOJE - timedelta(weeks=neat.CARDIO_FORECAST_HISTORY_WEEKS) in extras[0]  # 4 semanas da previsão
    fora = SimpleNamespace(**{**vars(neat_plano), "is_neat": False})
    log.clear()
    assert svc.load_user_inputs(cur, 1, HOJE, HOJE, HOJE, [fora]).cardio_history_loaded is False
    assert not any(sql == svc.CARDIO_FORECAST_DISMISSALS_SQL for sql, _ in log)
