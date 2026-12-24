"""Sombra do gasto adaptativo (`app/nutrition_energy_service.py`) e o bloco `adaptive_energy` de `GET /nutrition/dashboard`.

Só leitura: nada é gravado, nenhuma meta muda. Cobre o serviço (horizonte, dia confirmado, força sem dupla contagem,
TMB gravada, SQL sem `raw_json`, escopo por usuário, isolamento de falha, contagem de SELECTs), a rota (bloco presente,
indisponível sem dados, falha isolada, usuário comum × admin vendo outro), os rótulos e a prévia do plano (`tdee_breakdown`,
`extra_activity`, `tdee_basis`). Banco em memória: `tests/support/nutrition_fake.py` (projeta só as colunas da SQL)."""

from __future__ import annotations

import json
import logging
from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import nutrition_adjustments as adj
from app import nutrition_dashboard as dash_mod
from app import nutrition_days as days_mod
from app import nutrition_energy_service as svc_energy
from app import nutrition_meals as meals_mod
from app import nutrition_plans as plans_mod
from app import nutrition_phase_periods as phase_mod
from app import nutrition_targets_service as svc
from app.domain.nutrition import activity_energy as ae
from app.load_conventions import _CURRENT_SCHEMA_SQL
from app.domain.nutrition import adaptive_energy as adaptive
from app.domain.nutrition import labels as nutrition_labels
from app.domain.nutrition import phases as ph
from app.domain.nutrition.subject import Reading, SubjectSeries
from app.security import Identity, get_current_identity
from tests.support.nutrition_dashboard_fake import FakeDashboardDB

pytestmark = pytest.mark.usefixtures("permissoes_por_papel")

HOJE = date(2026, 11, 5)  # quinta-feira
ALUNO, OUTRO, ADMIN = 2, 4, 1
FUSO = "America/Sao_Paulo"
# 09:00 UTC = 06:00 em São Paulo: depois de 05:00 do dia 05, confirma o dia 04; o dia 05 (hoje) segue aberto.
SYNC_UTC = datetime(2026, 11, 5, 9, 0)
INICIO_FORCA = datetime(2026, 11, 4, 18, 0)
MACROS = {"energy_kcal": 2400.0, "protein_g": 150.0, "carbohydrates_g": 280.0, "total_fat_g": 80.0, "fiber_g": 30.0}


def _refeicao(db, user_id: int, dia: date, **valores) -> None:
    linha = {c: Decimal(str(MACROS.get(c, 0))) for c in meals_mod.NUTRIENTS}
    linha.update({c: Decimal(str(v)) for c, v in valores.items()})
    ident = db._novo_id()
    linha.update(id=ident, user_id=user_id, local_date=dia, totals_incomplete_json="[]", totals_nature="derived",
                 item_count=1)
    db.meals[ident] = linha


def _historico(db, user_id: int = ALUNO, dias: int = 30) -> None:
    """`dias` dias fechados com refeição completa e pesagem diária com %G (peso levemente em queda)."""
    for i in range(1, dias + 1):
        dia = HOJE - timedelta(days=i)
        _refeicao(db, user_id, dia)
        db.add_body(user_id, dia, weight=80.0 - (dias - i) * 0.02, body_fat=20.0)


@pytest.fixture
def db(monkeypatch):
    banco = FakeDashboardDB()
    for modulo in (dash_mod, meals_mod, days_mod):
        monkeypatch.setattr(modulo, "get_conn", banco.conn)
    for modulo in (meals_mod, dash_mod, days_mod):
        monkeypatch.setattr(modulo, "require_diary_tables", lambda cur: None)
    for modulo in (dash_mod, days_mod):
        monkeypatch.setattr(modulo, "require_nutrition_tables", lambda cur: None)
    monkeypatch.setattr(dash_mod, "_today_for", lambda conn, user_id: HOJE)
    monkeypatch.setattr(dash_mod, "_timezone_for", lambda conn, user_id: FUSO)
    monkeypatch.setattr(days_mod, "_today_for", lambda conn, user_id: HOJE)
    monkeypatch.setattr(plans_mod, "get_conn", banco.conn)
    monkeypatch.setattr(plans_mod, "_today_for", lambda conn, user_id: HOJE)
    monkeypatch.setattr(plans_mod, "require_nutrition_tables", lambda cur: None)
    monkeypatch.setattr(svc, "has_body_measurements_table", lambda cur: True)
    return banco


def _client(role: str = "regular", user_id: int = ALUNO) -> TestClient:
    app = FastAPI()
    for modulo in (dash_mod, meals_mod, days_mod, plans_mod):
        app.include_router(modulo.router)
    app.dependency_overrides[get_current_identity] = lambda: Identity(user_id=user_id, role=role, source="session")
    return TestClient(app, raise_server_exceptions=False)


def _series(db, user_id: int = ALUNO) -> SubjectSeries:
    entradas = svc.load_user_inputs(db.conn().cursor(), user_id, HOJE, HOJE, HOJE)
    return entradas.series


def _bloco(db, user_id: int = ALUNO) -> dict:
    return svc_energy.shadow_block(db.conn().cursor(), user_id, HOJE, _series(db, user_id), FUSO)


# ---------------------------------------------------------------------------
# Serviço
# ---------------------------------------------------------------------------


def test_o_sql_de_refeicoes_e_o_mesmo_do_dashboard_e_o_de_atividades_nao_traz_raw_json_nem_vinculo():
    assert svc_energy.MEAL_TOTALS_SQL == dash_mod.MEAL_TOTALS_SQL
    assert "raw_json" not in svc_energy.SHADOW_ACTIVITIES_SQL
    assert "activity_intervals_link" not in svc_energy.SHADOW_ACTIVITIES_SQL
    assert "user_id = %s" in svc_energy.SHADOW_ACTIVITIES_SQL and "user_id = %s" in svc_energy.INTERVALS_SYNC_SQL
    assert "user_id = %s" in svc_energy.TARGET_BMR_SQL and "inputs_json" not in svc_energy.TARGET_BMR_SQL


def test_horizonte_e_o_do_motor_terminando_hoje():
    dias = svc_energy.horizon_days(HOJE)
    assert len(dias) == adaptive.REPLAY_HISTORY_DAYS and dias[-1] == HOJE and dias[0] == HOJE - timedelta(days=89)


def test_sem_nenhum_dado_a_sombra_fica_indisponivel_com_motivo_e_rotulo(db):
    bloco = _bloco(db)
    assert bloco["available"] is False and bloco["applied"] is False and bloco["state"] is None
    assert bloco["unavailable_reason"] == nutrition_labels.ADAPTIVE_UNAVAILABLE_NO_DATA
    assert bloco["unavailable_reason_label"] and bloco["days"] == []


def test_bloco_com_historico_e_atividades_normaliza_confirma_e_nao_conta_a_forca_duas_vezes(db):
    _historico(db)
    # Treino do app (`activities`) vinculado a UMA atividade do Intervals: só a do Intervals pode contar.
    db.add_activity(ALUNO, HOJE - timedelta(days=1), kcal=428.0, intervals_kcal=428.0)
    db.add_intervals_row(ALUNO, HOJE - timedelta(days=1), "WeightTraining", 428.0, start=INICIO_FORCA, name="Musculação",
                         elapsed=3600, synced_at=SYNC_UTC)
    db.add_intervals_row(ALUNO, HOJE - timedelta(days=20), "Run", 300.0, start=datetime(2026, 10, 16, 7, 0),
                         name="Corrida", synced_at=SYNC_UTC)
    db.writes.clear()
    bloco = _bloco(db)
    assert db.writes == []  # só leitura
    assert bloco["available"] is True and bloco["applied"] is False
    assert bloco["algorithm_version"] == adaptive.ALGORITHM_VERSION and bloco["unavailable_reason"] is None
    estado = bloco["state"]
    assert estado["date"] == HOJE.isoformat() and estado["confidence_level"] in {"low", "medium", "high"}
    assert "weight_slope_kg_per_week" in estado and estado["valid_days"] >= 14
    dias = bloco["days"]
    assert [d["day"] for d in dias] == [(HOJE - timedelta(days=i)).isoformat() for i in range(7)]  # mais recente primeiro
    hoje, ontem = dias[0], dias[1]
    assert hoje["confirmed"] is False and hoje["active_kcal"] is None  # dia aberto: pendente, nunca zero
    assert ontem["confirmed"] is True and ontem["counted_activities"] == 1
    atividade = ontem["activities"][0]
    # ADR 0016: sem plano adaptativo (sombra) a kcal informada entra ativa, sem a marca de precisão reduzida.
    assert atividade["kind"] == "strength" and atividade["calorie_mode"] == "active"
    assert atividade["flags"] == [] and ontem["reduced_precision"] is False
    assert atividade["reported_kcal"] == 428.0 and atividade["active_kcal"] == 428.0  # ADR 0016: ativa, sem desconto
    assert ontem["active_kcal"] == atividade["active_kcal"]
    assert dias[2]["confirmed"] is True and dias[2]["active_kcal"] == 0.0  # descanso confirmado
    json.dumps(bloco)  # serializável


def test_usa_so_as_linhas_do_aluno_alvo(db):
    _historico(db)
    db.add_intervals_row(OUTRO, HOJE - timedelta(days=1), "WeightTraining", 999.0, start=INICIO_FORCA, synced_at=SYNC_UTC)
    bloco = _bloco(db)
    ontem = bloco["days"][1]
    assert ontem["confirmed"] is False and ontem["activities"] == []  # sem sync nem atividade do ALUNO
    outro = _bloco(db, OUTRO)
    assert outro["days"][1]["counted_activities"] == 1 if outro["available"] else True


def _sem_registro_do_sync(consultas: list[str]) -> list[str]:
    """Tira as consultas da 107 e da 108 (tabelas, schema, execuções do sync, fechamentos e correções): o núcleo não muda."""
    return [c for c in consultas if c != svc_energy.SYNC_RUNS_SQL and "information_schema" not in c
            and c != _CURRENT_SCHEMA_SQL and c not in (adj.CLOSURES_WITH_SOURCE_SQL, adj.CORRECTIONS_SQL)
            and c not in _PLANOS_SQL and c != phase_mod.ACTIVE_SQL]


_PLANOS_SQL = (svc._PUBLISHED_PLANS_SQL, svc._PUBLISHED_PLANS_WITHOUT_POLICY_SQL, svc._PUBLISHED_PLANS_WITHOUT_ENERGY_SQL)


def test_sem_atividade_importada_o_dia_nao_e_confirmado_e_so_ha_quatro_selects(db):
    _historico(db)
    consultas: list[str] = []
    cursor = db.conn().cursor()
    original = cursor.execute
    cursor.execute = lambda sql, params=None: (consultas.append(sql), original(sql, params))[1]  # type: ignore[method-assign]
    bloco = svc_energy.shadow_block(cursor, ALUNO, HOJE, _series(db), FUSO)
    # refeições, TMB gravada, prova de sincronização e sessões do app (#364; antes 3, sem atividades); fora a leitura das
    # execuções do sync
    assert len(_sem_registro_do_sync(consultas)) == 4
    assert consultas.count(svc_energy.APP_SESSIONS_SQL) == 1
    assert sum(1 for c in consultas if c == svc_energy.SYNC_RUNS_SQL) == 1
    # Lote G (108): 1 SELECT de fechamentos e 1 de correções por carga do histórico
    assert [consultas.count(adj.CLOSURES_WITH_SOURCE_SQL), consultas.count(adj.CORRECTIONS_SQL)] == [1, 1]
    assert sum(consultas.count(s) for s in _PLANOS_SQL) == 1  # eventos do v4: planos publicados, 1 SELECT
    assert consultas.count(phase_mod.ACTIVE_SQL) == 1  # L93c2: períodos com data, 1 SELECT (a fase reusa os planos)
    assert all(not d["confirmed"] for d in bloco["days"])
    assert svc_energy.SHADOW_ACTIVITIES_SQL not in consultas


def test_com_atividades_sao_cinco_selects(db):
    _historico(db)
    db.add_intervals_row(ALUNO, HOJE - timedelta(days=1), "Run", 200.0, start=INICIO_FORCA, synced_at=SYNC_UTC)
    consultas: list[str] = []
    cursor = db.conn().cursor()
    original = cursor.execute
    cursor.execute = lambda sql, params=None: (consultas.append(sql), original(sql, params))[1]  # type: ignore[method-assign]
    svc_energy.shadow_block(cursor, ALUNO, HOJE, _series(db), FUSO)
    assert len(_sem_registro_do_sync(consultas)) == 5  # antes da #364: 4


def test_tmb_gravada_na_meta_do_dia_tem_prioridade_sobre_a_do_sujeito():
    series = SubjectSeries(sex="male", birth_date=date(1990, 1, 1), height_cm=180,
                           weight=(Reading(80.0, HOJE - timedelta(days=60)),))
    gravada = svc_energy.ShadowRows(target_bmr={HOJE: 2500.0})
    estado, _ = svc_energy.compute_shadow(gravada, series, HOJE, FUSO)
    assert estado is not None and estado.bmr_kcal == 2500.0
    sem_gravada, _ = svc_energy.compute_shadow(svc_energy.ShadowRows(), series, HOJE, FUSO)
    assert sem_gravada is not None and sem_gravada.bmr_kcal not in (None, 2500.0)  # a do sujeito do dia (Mifflin)


def test_raw_activity_usa_decorrido_com_reserva_no_movimento_e_classifica_pelo_dono():
    linha = {"id": 7, "external_id": "i7", "activity_date": date(2026, 11, 3), "start_time": datetime(2026, 11, 3, 23, 30),
             "name": "Treino", "sport_type": "WeightTraining", "moving_time_seconds": 1500, "elapsed_time_seconds": 3600,
             "calories_kcal": Decimal("428.00")}
    bruta = svc_energy.raw_activity_of(linha)
    assert bruta.duration_seconds == 3600 and bruta.kind == "strength" and bruta.calories_kcal == 428.0
    assert bruta.start == datetime(2026, 11, 3, 23, 30) and bruta.calorie_mode == "active" and bruta.external_id == "i7"
    sem_decorrido = svc_energy.raw_activity_of({**linha, "elapsed_time_seconds": None})
    assert sem_decorrido.duration_seconds == 1500
    sem_hora = svc_energy.raw_activity_of({**linha, "start_time": None})
    assert sem_hora.start == datetime(2026, 11, 3, 0, 0)
    assert svc_energy.raw_activity_of({**linha, "activity_date": None}) is None


def test_falha_na_sombra_vira_indisponivel_e_o_log_so_traz_o_tipo_do_erro(db, monkeypatch, caplog):
    def quebra(*args, **kwargs):
        raise RuntimeError("senha=segredo valor=123")

    monkeypatch.setattr(svc_energy, "load_shadow_rows", quebra)
    with caplog.at_level(logging.WARNING):
        bloco = _bloco(db)
    assert bloco["available"] is False and bloco["unavailable_reason"] == nutrition_labels.ADAPTIVE_UNAVAILABLE_ERROR
    assert bloco["state"] is None and bloco["days"] == []
    assert "RuntimeError" in caplog.text and "segredo" not in caplog.text
    assert "at=test_nutrition_energy_service.py:" in caplog.text  # o ponto do erro, sem a mensagem


# ---------------------------------------------------------------------------
# Rótulos (todo código do dono tem texto pt-BR)
# ---------------------------------------------------------------------------


def test_todo_codigo_do_dono_tem_rotulo():
    from app.domain.nutrition import weight_trend

    razoes = {v for k, v in vars(adaptive).items() if k.startswith("REASON_") and isinstance(v, str)}
    marcas = {v for k, v in vars(adaptive).items() if k.startswith("FLAG_") and isinstance(v, str)} | {
        v for k, v in vars(weight_trend).items() if k.startswith("FLAG_") and isinstance(v, str)
    }
    assert razoes == set(nutrition_labels.SUSPENSION_REASON_LABELS)
    janelas = {v for k, v in vars(adaptive).items() if k.startswith("WINDOW_REASON_") and isinstance(v, str)}
    assert janelas == set(nutrition_labels.WINDOW_SELECTION_REASON_LABELS)
    qualidade = {v for k, v in vars(adaptive).items() if k.startswith("QUALITY_") and isinstance(v, str)}
    assert qualidade == set(nutrition_labels.QUALITY_COMPONENT_LABELS)
    assert marcas == set(nutrition_labels.DATA_QUALITY_FLAG_LABELS)
    assert set(nutrition_labels.CONFIDENCE_LEVEL_LABELS) == set(adaptive.ConfidenceLevel)
    assert set(nutrition_labels.CALORIE_MODE_LABELS) == set(ae.CalorieMode)
    assert set(nutrition_labels.ACTIVITY_FLAG_LABELS) == set(ae.ActivityFlag)
    todos = [*nutrition_labels.SUSPENSION_REASON_LABELS.values(), *nutrition_labels.DATA_QUALITY_FLAG_LABELS.values(),
             *nutrition_labels.ACTIVITY_FLAG_LABELS.values(), *nutrition_labels.CALORIE_MODE_LABELS.values(),
             *nutrition_labels.CONFIDENCE_LEVEL_LABELS.values(), *nutrition_labels.ADAPTIVE_UNAVAILABLE_LABELS.values()]
    assert all(texto.strip() for texto in todos)


def test_export_para_o_frontend_traz_os_rotulos_por_grupo_e_codigo():
    from app.domain import nutrition

    rotulos = nutrition.export_for_frontend()["adaptive_energy_labels"]
    assert set(rotulos) == {"confidence_level", "calorie_mode", "activity_flag", "data_quality_flag",
                            "suspension_reason", "unavailable_reason", "day_sync_status", "day_confirmation_source",
                            "completeness_source", "activity_correction_action", "activity_correction_energy_kind",
                            "report_adaptive_basis", "activity_kcal_classification", "activity_source",
                            "adjustment_state", "provisional_origin", "provisional_kcal_nature", "adjustment_usage",
                            "provisional_text", "quality_component", "window_selection_reason", "plan_event_kind"}
    assert rotulos["confidence_level"]["high"] == "Alta"
    assert set(rotulos["activity_kcal_classification"]) == {ae.KCAL_CLASSIFICATION_AUTO, ae.KCAL_CLASSIFICATION_MANUAL}
    assert set(rotulos["activity_source"]) == {ae.FINGERPRINT_SOURCE_DEFAULT}
    assert set(rotulos["activity_flag"]) == {f.value for f in ae.ActivityFlag}
    assert set(rotulos["calorie_mode"]) == {m.value for m in ae.CalorieMode}
    assert set(rotulos["unavailable_reason"]) == {svc_energy.UNAVAILABLE_NO_DATA, svc_energy.UNAVAILABLE_ERROR}
    assert all(texto.strip() for grupo in rotulos.values() for texto in grupo.values())


# ---------------------------------------------------------------------------
# Rota
# ---------------------------------------------------------------------------


def test_dashboard_traz_o_bloco_adaptive_energy_e_mantem_o_adaptive_tdee(db):
    _historico(db)
    db.add_intervals_row(ALUNO, HOJE - timedelta(days=1), "WeightTraining", 428.0, start=INICIO_FORCA, synced_at=SYNC_UTC)
    resposta = _client().get("/nutrition/dashboard")
    assert resposta.status_code == 200, resposta.text
    corpo = resposta.json()
    assert corpo["adaptive_tdee"]["applied"] is False  # o bloco antigo continua como estava
    bloco = corpo["adaptive_energy"]
    assert set(bloco) == {"available", "applied", "adjustment_usage", "adjustment_usage_label", "algorithm_version",
                          "unavailable_reason", "unavailable_reason_label", "state", "days"}
    assert bloco["adjustment_usage"] == nutrition_labels.ADJUSTMENT_USAGE_PREVIEW  # plano legado: simulação
    assert bloco["available"] is True and bloco["applied"] is False and len(bloco["days"]) == 7
    assert {"adaptive_tdee", "confidence", "confidence_level", "suspension_reasons", "data_quality_flags",
            "weight_slope_kg_per_week", "trend_weight_kg"} <= set(bloco["state"])
    # aproximação do tamanho do bloco para o "Impacto em produção"
    assert len(resposta.content) < 200_000 and len(json.dumps(bloco)) < 20_000


def test_dashboard_sem_dados_responde_200_com_sombra_indisponivel(db):
    resposta = _client().get("/nutrition/dashboard")
    assert resposta.status_code == 200
    bloco = resposta.json()["adaptive_energy"]
    assert bloco["available"] is False and bloco["unavailable_reason"] == "no_data" and bloco["state"] is None


def test_falha_na_sombra_nao_derruba_o_dashboard(db, monkeypatch):
    _historico(db)

    def quebra(*args, **kwargs):
        raise RuntimeError("banco indisponivel")

    monkeypatch.setattr(svc_energy, "load_shadow_rows", quebra)
    resposta = _client().get("/nutrition/dashboard")
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["adaptive_energy"]["available"] is False and corpo["adaptive_energy"]["unavailable_reason"] == "error"
    assert corpo["adaptive_tdee"]["applied"] is False and len(corpo["days"]) > 0


def test_usuario_comum_e_admin_vendo_outro_cada_um_com_os_proprios_dados(db):
    _historico(db, ALUNO)
    _historico(db, OUTRO, dias=5)
    db.add_intervals_row(ALUNO, HOJE - timedelta(days=1), "Run", 200.0, start=INICIO_FORCA, synced_at=SYNC_UTC)
    proprio = _client(user_id=ALUNO).get("/nutrition/dashboard").json()["adaptive_energy"]
    assert proprio["available"] and proprio["days"][1]["counted_activities"] == 1
    admin = _client(role="admin", user_id=ADMIN).get(f"/nutrition/dashboard?user_id={ALUNO}")
    assert admin.status_code == 200 and admin.json()["user"]["id"] == ALUNO
    assert admin.json()["adaptive_energy"]["days"][1]["counted_activities"] == 1
    do_outro = _client(user_id=OUTRO).get("/nutrition/dashboard").json()["adaptive_energy"]
    assert do_outro["days"] == [] or do_outro["days"][1]["counted_activities"] == 0  # nada do ALUNO vaza
    assert _client(user_id=OUTRO).get(f"/nutrition/dashboard?user_id={ALUNO}").status_code == 403


# ---------------------------------------------------------------------------
# Prévia do plano: composição do gasto (valores que o cálculo já tem)
# ---------------------------------------------------------------------------


def test_previa_traz_tdee_breakdown_extra_activity_e_tdee_basis_no_modo_automatico(db):
    db.add_weight(ALUNO, HOJE - timedelta(days=3), 80)
    admin = _client("admin", ADMIN)
    rascunho = admin.post("/nutrition/plans", json={"user_id": ALUNO, "strategy": "maintenance",
                                                    "tdee_mode": "auto_intervals", "activity_level": "light"}).json()
    corpo = admin.post(f"/nutrition/plans/{rascunho['id']}/preview")
    assert corpo.status_code == 200, corpo.text
    alvo = corpo.json()["target"]
    assert alvo["tdee_basis"] in {"auto_synced", "auto_fallback"}
    assert set(alvo["extra_activity"]) == {"kcal", "kcal_nature", "items", "gross_kcal", "resting_discount_kcal"}
    # #587: a resposta pública traz a base pronta; o `to_dict` (o que vai para `inputs_json`) segue sem ela.
    assert alvo["tdee"]["base_kcal"] == pytest.approx(alvo["tdee"]["bmr_kcal"] * alvo["tdee"]["activity_factor"])
    quebra = alvo["tdee_breakdown"]
    assert quebra["parts"][0]["code"] == "base"
    assert sum(parte["kcal"] for parte in quebra["parts"]) == quebra["total_kcal"]


# ---------------------------------------------------------------------------
# Atividade provisória do dia (#364): o serviço só entrega as parcelas; a conta é do dono
# ---------------------------------------------------------------------------

SYNC_ANTES_DE_ONTEM_CONFIRMAR = datetime(2026, 11, 5, 3, 0)  # 00:00 locais do dia 05: o dia 04 ainda não fechou (+5 h)


def _media_de_atividade(db, sync: datetime = SYNC_UTC, kcal: float = 200.0) -> None:
    """29 dias de corrida confirmados (média ~200 kcal), para o ajuste ter contra o que comparar."""
    for i in range(1, 30):
        dia = HOJE - timedelta(days=i)
        db.add_intervals_row(ALUNO, dia, "Run", kcal, start=datetime.combine(dia, datetime.min.time()) + timedelta(hours=7),
                             name="Corrida", synced_at=sync)


def _vinculando_a_sessao(cursor, intervals_activity_id=7):
    """O fake não projeta o vínculo: a linha das sessões vem como o banco a devolveria (com a atividade vinculada)."""
    original = cursor.execute

    def execute(sql, params=None):
        if sql == svc_energy.APP_SESSIONS_SQL:
            original(sql, params)
            linhas = cursor.fetchall()
            return cursor._result([{**l, "intervals_activity_id": intervals_activity_id} for l in linhas])
        return original(sql, params)

    cursor.execute = execute  # type: ignore[method-assign]
    return cursor


def _estimativa(db, dia: date = HOJE, vinculada: bool = False):
    cursor = db.conn().cursor()
    if vinculada:
        _vinculando_a_sessao(cursor)
    historico = svc_energy.load_history(cursor, ALUNO, HOJE, _series(db), "active", FUSO)
    return historico, historico.estimate_for_day(dia, HOJE)


def test_hoje_com_atividade_importada_acima_da_media_a_meta_responde_e_o_estado_e_provisorio(db):
    _historico(db)
    _media_de_atividade(db)
    historico, sem_atividade = _estimativa(db)
    # sem atividade hoje: nenhuma redução (ajuste 0), estado `no_data`, igual ao cálculo de antes da #364
    assert sem_atividade.adjustment_kcal == 0.0
    assert sem_atividade.snapshot["activity_adjustment_state"] == adaptive.ADJUSTMENT_STATE_NO_DATA
    anterior = adaptive.estimate_for_day(historico.states, HOJE, HOJE)
    assert anterior.estimated_kcal == sem_atividade.estimated_kcal and "activity_adjustment_state" not in anterior.snapshot
    db.add_intervals_row(ALUNO, HOJE, "Run", 700.0, start=datetime(2026, 11, 5, 7, 0), name="Corrida", synced_at=SYNC_UTC)
    _, com_atividade = _estimativa(db)
    assert com_atividade.snapshot["activity_adjustment_state"] == adaptive.ADJUSTMENT_STATE_PROVISIONAL
    assert com_atividade.adjustment_kcal > 0 and com_atividade.estimated_kcal > sem_atividade.estimated_kcal
    assert com_atividade.base_kcal == sem_atividade.base_kcal
    assert com_atividade.snapshot["provisional_imported_calories"] == 700.0
    assert com_atividade.snapshot["provisional_app_only_calories"] == 0.0


def test_treino_so_do_app_entra_no_provisorio_e_com_vinculo_conta_uma_vez(db):
    _historico(db)
    _media_de_atividade(db)
    db.add_activity(ALUNO, HOJE, kcal=600.0, seconds=3600)  # concluída, sem vínculo ao Intervals
    _, so_app = _estimativa(db)
    assert so_app.snapshot["activity_adjustment_state"] == adaptive.ADJUSTMENT_STATE_PROVISIONAL
    assert so_app.snapshot["provisional_app_only_calories"] == 600.0 and so_app.snapshot["provisional_imported_calories"] == 0.0
    _, vinculada = _estimativa(db, vinculada=True)  # o mesmo treino, vinculado: vale a importada (nenhuma aqui)
    assert vinculada.snapshot["activity_adjustment_state"] == adaptive.ADJUSTMENT_STATE_NO_DATA and vinculada.adjustment_kcal == 0.0
    db.add_intervals_row(ALUNO, HOJE, "WeightTraining", 700.0, start=datetime(2026, 11, 5, 18, 0), synced_at=SYNC_UTC)
    _, uma_vez = _estimativa(db, vinculada=True)
    assert uma_vez.snapshot["provisional_activity_calories"] == 700.0  # importada, sem somar a sessão vinculada


def test_dia_anterior_nao_confirmado_mantem_o_provisorio_e_o_confirmado_usa_o_confirmado(db):
    ontem = HOJE - timedelta(days=1)
    _historico(db)
    _media_de_atividade(db, sync=SYNC_ANTES_DE_ONTEM_CONFIRMAR)
    db.add_activity(ALUNO, ontem, kcal=600.0, seconds=3600)
    _, aberto = _estimativa(db, ontem)
    assert aberto.snapshot["activity_adjustment_state"] == adaptive.ADJUSTMENT_STATE_PROVISIONAL
    assert aberto.snapshot["provisional_app_only_calories"] == 600.0
    db.intervals_rows.clear()
    _media_de_atividade(db)  # sincronização depois das 05:00 locais: o dia anterior fecha
    _, fechado = _estimativa(db, ontem)
    assert fechado.snapshot["activity_adjustment_state"] == adaptive.ADJUSTMENT_STATE_CONFIRMED
    assert fechado.snapshot["provisional_activity_calories"] is None  # vale só o confirmado (o treino só do app não conta)


def test_provisorio_so_cobre_hoje_e_o_dia_anterior_e_a_consulta_e_uma_so(db):
    _historico(db)
    _media_de_atividade(db)
    consultas: list = []
    cursor = db.conn().cursor()
    original = cursor.execute
    cursor.execute = lambda sql, params=None: (consultas.append((sql, params)), original(sql, params))[1]  # type: ignore[method-assign]
    historico = svc_energy.load_history(cursor, ALUNO, HOJE, _series(db), "active", FUSO)
    assert set(historico.provisional) == {HOJE, HOJE - timedelta(days=1)}
    (parametros,) = [p for s, p in consultas if s == svc_energy.APP_SESSIONS_SQL]
    assert parametros == (ALUNO, HOJE - timedelta(days=1), HOJE)


def test_sql_de_sessoes_e_o_mesmo_da_meta_e_o_vinculo_fica_fora_do_hash_dos_modos_legados():
    from app.domain.nutrition.energy_expenditure import SessionKcal

    assert svc_energy.APP_SESSIONS_SQL == svc._SESSIONS_SQL and "done" in svc_energy.APP_SESSIONS_SQL
    assert SessionKcal(calories_kcal=400, duration_min=60, intervals_linked=True).to_dict() == \
        SessionKcal(calories_kcal=400, duration_min=60).to_dict()
    linhas = [{"local_date": HOJE, "calories_kcal": Decimal("400"), "duration_seconds": 3600, "started_at": None,
               "intervals_activity_id": 9}]
    (sessao,) = svc_energy.app_sessions_of(linhas)[HOJE]
    assert sessao.intervals_linked is True and sessao.duration_min == 60.0 and sessao.calories_kcal == 400.0


def test_bloco_da_evolucao_traz_o_retrato_da_estimativa_de_hoje_e_o_uso(db):
    _historico(db)
    _media_de_atividade(db)
    db.add_intervals_row(ALUNO, HOJE, "Run", 700.0, start=datetime(2026, 11, 5, 7, 0), synced_at=SYNC_UTC)
    cursor = db.conn().cursor()
    historico = svc_energy.load_history(cursor, ALUNO, HOJE, _series(db), "active", FUSO)
    bloco = svc_energy.shadow_block(cursor, ALUNO, HOJE, _series(db), FUSO, applied=True, history=historico)
    estimativa = historico.estimate_for_day(HOJE, HOJE)
    assert bloco["state"] == estimativa.snapshot_dict()  # o MESMO retrato da meta
    assert bloco["state"]["activity_adjustment_state"] == adaptive.ADJUSTMENT_STATE_PROVISIONAL
    assert bloco["adjustment_usage"] == nutrition_labels.ADJUSTMENT_USAGE_LIVE
    assert bloco["adjustment_usage_label"] == nutrition_labels.ADJUSTMENT_USAGE_LABELS[nutrition_labels.ADJUSTMENT_USAGE_LIVE]
    assert {"adaptive_tdee", "confidence", "weight_slope_kg_per_week", "trend_weight_kg"} <= set(bloco["state"])


def test_dias_do_bloco_marcam_provisional_eligible_pela_regra_do_dono():
    hoje = date(2026, 11, 29)
    pendentes = [ae.DayActivity(day=hoje - timedelta(days=n), confirmed=False, active_kcal=None) for n in (3, 2, 1, 0)]
    confirmado = ae.DayActivity(day=hoje - timedelta(days=5), confirmed=True, active_kcal=0.0)
    dias = (confirmado, *pendentes)
    bloco = svc_energy.block_of(None, dias, today=hoje)
    elegivel = {d["day"]: d["provisional_eligible"] for d in bloco["days"]}
    assert elegivel == {
        (hoje - timedelta(days=5)).isoformat(): False, (hoje - timedelta(days=3)).isoformat(): False,
        (hoje - timedelta(days=2)).isoformat(): False, (hoje - timedelta(days=1)).isoformat(): True,
        hoje.isoformat(): True,
    }
    sem_hoje = svc_energy.block_of(None, dias)["days"]
    assert not any(d["provisional_eligible"] for d in sem_hoje)
    # aditivo: nenhum campo existente mudou
    assert all({k: v for k, v in d.items() if k != "provisional_eligible"} == item.to_dict()
               for d, item in zip(bloco["days"], reversed(dias)))


# ---------------------------------------------------------------------------
# Eventos do plano (v4, #385 L93): o serviço só entrega estratégia e meta por dia; a regra é do dono
# ---------------------------------------------------------------------------

_TROCA = HOJE - timedelta(days=21)
_TDEE_REAL = 2540.0  # 2000 kcal + 0,066 kg/dia x 7700 kcal/kg, aproximado


def _rows_e_serie_com_troca(*, com_plano: bool, estrategia_depois: str = "maintenance"):
    """60 dias: corte (2000 kcal, peso caindo) até a véspera da troca; depois manutenção (2540 kcal, peso estável com um
    degrau de água de +1 kg no dia da troca)."""
    from app.domain.nutrition.plan import PublishedPlanRef

    refeicoes, pesos, metas = [], [], {}
    for i in range(1, 61):
        dia = HOJE - timedelta(days=i)
        depois = dia >= _TROCA
        kcal = _TDEE_REAL if depois else 2000.0
        linha = {c: Decimal("0") for c in meals_mod.NUTRIENTS}
        linha.update(energy_kcal=Decimal(str(kcal)), protein_g=Decimal("150"), carbohydrates_g=Decimal("250"),
                     total_fat_g=Decimal("70"), fiber_g=Decimal("30"))
        linha.update(local_date=dia, totals_incomplete_json="[]", totals_nature="derived", item_count=1)
        refeicoes.append(linha)
        dias_ate_troca = (min(dia, _TROCA - timedelta(days=1)) - (HOJE - timedelta(days=60))).days
        peso = 85.0 - 0.066 * dias_ate_troca + (1.0 if depois else 0.0)
        pesos.append(Reading(peso, dia))
        metas[dia] = kcal
    serie = SubjectSeries(sex="male", birth_date=date(1990, 1, 1), height_cm=180, weight=tuple(pesos),
                          bioimpedance_body_fat=tuple(Reading(20.0, r.local_date) for r in pesos))
    planos: dict = {}
    if com_plano:
        planos = dict(
            target_kcal=metas,
            plans=(PublishedPlanRef(plan_id=1, effective_from=HOJE - timedelta(days=200), published_at=None),
                   PublishedPlanRef(plan_id=2, effective_from=_TROCA, published_at=None)),
            plan_strategies={1: "cutting", 2: estrategia_depois},
        )
    return svc_energy.ShadowRows(meals=tuple(refeicoes), **planos), serie


def test_troca_de_estrategia_registra_o_evento_e_o_observado_nao_cai_bruscamente():
    rows, serie = _rows_e_serie_com_troca(com_plano=True)
    com = svc_energy.compute_history(rows, serie, HOJE, FUSO).state_today
    sem_rows, _ = _rows_e_serie_com_troca(com_plano=False)
    sem = svc_energy.compute_history(sem_rows, serie, HOJE, FUSO).state_today
    assert (_TROCA, adaptive.EVENT_KIND_STRATEGY) in com.plan_events
    assert sem.plan_events == ()
    assert com.observed_kcal is not None and sem.observed_kcal is not None
    # Sem o evento o degrau de água vira ganho de peso e derruba o observado; com ele, fica perto do gasto real.
    assert abs(com.observed_kcal - _TDEE_REAL) < abs(sem.observed_kcal - _TDEE_REAL)


def test_plano_constante_e_igual_a_sem_plano():
    from app.domain.nutrition.plan import PublishedPlanRef

    rows, serie = _rows_e_serie_com_troca(com_plano=False)
    constante = svc_energy.ShadowRows(
        meals=rows.meals, plans=(PublishedPlanRef(plan_id=1, effective_from=HOJE - timedelta(days=200), published_at=None),),
        plan_strategies={1: "cutting"}, target_kcal={d: 2000.0 for d in svc_energy.horizon_days(HOJE)},
    )
    com = svc_energy.compute_history(constante, serie, HOJE, FUSO).state_today
    sem = svc_energy.compute_history(rows, serie, HOJE, FUSO).state_today
    assert com.plan_events == () and com.to_dict() == sem.to_dict()


def test_meta_que_deriva_no_mesmo_plano_nao_e_evento():
    # No adaptativo a meta gravada segue a própria estimativa: deriva de 500 kcal sem troca de plano não é evento.
    from app.domain.nutrition.plan import PublishedPlanRef

    rows, serie = _rows_e_serie_com_troca(com_plano=False)
    meio = HOJE - timedelta(days=30)
    um_plano = svc_energy.ShadowRows(
        meals=rows.meals, plans=(PublishedPlanRef(plan_id=1, effective_from=HOJE - timedelta(days=200), published_at=None),),
        plan_strategies={1: "cutting"},
        target_kcal={d: 2000.0 if d < meio else 2500.0 for d in svc_energy.horizon_days(HOJE)},
    )
    assert svc_energy.compute_history(um_plano, serie, HOJE, FUSO).state_today.plan_events == ()
    dois_planos = replace(um_plano, plans=um_plano.plans + (PublishedPlanRef(plan_id=2, effective_from=meio, published_at=None),),
                          plan_strategies={1: "cutting", 2: "cutting"})
    assert svc_energy.compute_history(dois_planos, serie, HOJE, FUSO).state_today.plan_events == (
        (meio, adaptive.EVENT_KIND_TARGET),
    )


class _CursorComMetas:
    """Repassa ao cursor do fake, mas responde o `TARGET_BMR_SQL` com linhas próprias (o fake não projeta `kcal_target`)."""

    def __init__(self, cur, linhas):
        self._cur, self._linhas, self._meta = cur, linhas, False

    def execute(self, sql, params=None):
        self._meta = sql == svc_energy.TARGET_BMR_SQL
        return None if self._meta else self._cur.execute(sql, params)

    def fetchall(self):
        return self._linhas if self._meta else self._cur.fetchall()

    def __getattr__(self, nome):
        return getattr(self._cur, nome)


def test_load_shadow_rows_mapeia_kcal_target_do_sql(db):
    ontem = HOJE - timedelta(days=1)
    linhas = [
        {"local_date": ontem, "bmr_kcal": 1700.0, "kcal_target": Decimal("2100")},
        {"local_date": HOJE, "bmr_kcal": 1710.0, "kcal_target": None},
    ]
    rows = svc_energy.load_shadow_rows(_CursorComMetas(db.conn().cursor(), linhas), ALUNO, HOJE - timedelta(days=89), HOJE)
    assert rows.target_kcal == {ontem: 2100.0}
    assert rows.target_bmr == {ontem: 1700.0, HOJE: 1710.0}


def test_load_shadow_rows_entrega_meta_e_estrategia_de_cada_plano(db):
    plano = db.add_plan(ALUNO, status="published", strategy="cutting", effective_from=HOJE - timedelta(days=30))
    rows = svc_energy.load_shadow_rows(db.conn().cursor(), ALUNO, HOJE - timedelta(days=89), HOJE)
    assert [r.plan_id for r in rows.plans] == [plano] and rows.plan_strategies == {plano: "cutting"}
    assert rows.target_kcal == {}  # o fake não projeta `kcal_target`: sem meta, sem evento de meta


def test_erro_de_dado_dos_planos_propaga(monkeypatch):
    # Só a falta de colunas opcionais degrada (detectada no `load_published_plans`); erro de dado não é engolido.
    from app import nutrition_targets_service as targets

    def _carrega(cur, uid):
        raise ValueError("estrategia invalida")

    monkeypatch.setattr(targets, "load_published_plans", _carrega)
    with pytest.raises(ValueError):
        svc_energy._load_plan_strategies(object(), ALUNO)


# --- #385 L93c2: a meta e o estimador veem a MESMA fase do dia -----------------------------------------------------------

def _plano_adaptativo_cutting(db, **extra) -> int:
    return db.add_plan(ALUNO, status="published", strategy="cutting", effective_from=HOJE - timedelta(days=60),
                       training_kcal_mode="adaptive_balance", **extra)


def _fases_da_meta_e_do_estimador(db):
    cur = db.conn().cursor()
    planos = svc.load_published_plans(cur, ALUNO)
    _, settings = planos.for_day(HOJE)
    assert settings.is_adaptive
    inicio = svc_energy.horizon_days(HOJE)[0]
    entradas = svc.load_user_inputs(cur, ALUNO, inicio, HOJE, HOJE, [settings])
    historico = entradas.energy[svc_energy.energy_key(settings)]
    estimador = {w.day: w.phase_kind for e in historico.states for w in e.window}
    meta = {dia: svc.compute_day(entradas, settings, dia, HOJE).context.phase_kind for dia in estimador}
    return entradas, meta, estimador, historico


def test_meta_e_estimador_veem_a_mesma_fase_de_cada_dia(db):
    _historico(db)
    _plano_adaptativo_cutting(db, refeed_weekdays="5")  # sábado
    periodo = (HOJE - timedelta(days=10), HOJE - timedelta(days=9))
    db.phase_periods.append({"id": 1, "user_id": ALUNO, "kind": "diet_break", "starts_on": periodo[0], "ends_on": periodo[1],
                             "created_at": None, "cancelled_at": None})
    entradas, meta, estimador, _ = _fases_da_meta_e_do_estimador(db)
    assert meta == estimador
    assert meta[periodo[0]] == ph.PhaseKind.DIET_BREAK
    sabado = next(d for d in meta if d.weekday() == 5 and d >= HOJE - timedelta(days=30))
    assert meta[sabado] == ph.PhaseKind.REFEED
    assert meta[HOJE - timedelta(days=61)] is None  # antes do plano: sem fase
    # o caminho do diário (`load_history` sem as entradas) monta a MESMA fase da mesma leitura
    direto = svc_energy.load_history(db.conn().cursor(), ALUNO, HOJE, entradas.series)
    assert {w.day: w.phase_kind for e in direto.states for w in e.window} == estimador


def test_sem_padrao_nem_periodo_metas_e_estados_iguais_a_sem_fase(db):
    _historico(db)
    _plano_adaptativo_cutting(db)
    entradas, meta, _, historico = _fases_da_meta_e_do_estimador(db)
    assert entradas.phase_inputs is not None and set(meta.values()) == {None}
    sem_fase = replace(entradas, phase_inputs=None)
    _, settings = svc.load_published_plans(db.conn().cursor(), ALUNO).for_day(HOJE)
    for dia in meta:
        com, sem = svc.compute_day(entradas, settings, dia, HOJE), svc.compute_day(sem_fase, settings, dia, HOJE)
        assert com.target.to_dict() == sem.target.to_dict()
        assert svc.inputs_fingerprint(1, com) == svc.inputs_fingerprint(1, sem)
    linhas = svc_energy.load_shadow_rows(db.conn().cursor(), ALUNO, svc_energy.horizon_days(HOJE)[0], HOJE)
    sem_estados = svc_energy.compute_history(linhas, entradas.series, HOJE, FUSO, historico.calorie_mode, historico.bmr_formula)
    assert sem_estados.states == historico.states


def test_plano_legado_nao_paga_as_consultas_da_fase(db):
    _historico(db)
    db.add_plan(ALUNO, status="published", strategy="maintenance", effective_from=HOJE - timedelta(days=60))
    cur = db.conn().cursor()
    _, settings = svc.load_published_plans(cur, ALUNO).for_day(HOJE)
    assert svc.load_user_inputs(cur, ALUNO, HOJE, HOJE, HOJE, [settings]).phase_inputs is None


def test_refeed_de_periodo_com_data_trava_a_revisao_adaptativa_pelo_servico_do_checkin(db):
    """Convivência L93c2 x L93d: o check-in lê o estado do estimador por `load_history` (sem passar a fase), que monta a
    fase dos períodos com data; um dia de refeed na semana trava a revisão adaptativa."""
    from app import nutrition_checkins as chk

    _historico(db)
    _plano_adaptativo_cutting(db)  # sem padrão: a fase vem só do período
    cur = db.conn().cursor()
    _, settings = svc.load_published_plans(cur, ALUNO).for_day(HOJE)
    inicio = HOJE - timedelta(days=HOJE.weekday() + 7)  # segunda da semana passada
    antes = chk._adaptive_week(cur, ALUNO, settings, inicio, HOJE)
    assert antes is not None and antes.phase_in_week is False
    dia = inicio + timedelta(days=2)
    db.phase_periods.append({"id": 1, "user_id": ALUNO, "kind": "refeed", "starts_on": dia, "ends_on": dia,
                             "created_at": None, "cancelled_at": None})
    depois = chk._adaptive_week(db.conn().cursor(), ALUNO, settings, inicio, HOJE)
    assert depois is not None and depois.phase_in_week is True


def test_pesagem_com_contexto_chega_ao_motor_e_nula_fica_sem_contexto():
    """#547 v5.2: `measured_at` (hora local) e `weigh_context` viram (minuto do dia, contexto); colunas NULL = (None, None)."""
    from app.domain.nutrition.subject import Reading, SubjectSeries

    dia = date(2026, 12, 10)
    serie = SubjectSeries(weight=(
        svc_energy.WeightReading(88.4, dia, datetime(2026, 12, 10, 19, 30), "post_workout"),
        svc_energy.WeightReading(87.9, dia, None, None),
        Reading(88.0, dia + timedelta(days=1)),
    ))
    por_dia = svc_energy._weights_by_day(serie, [dia, dia + timedelta(days=1)])
    assert por_dia[dia] == ((88.4, 87.9), ((19 * 60 + 30, "post_workout"), (None, None)))
    assert por_dia[dia + timedelta(days=1)] == ((88.0,), ((None, None),))
