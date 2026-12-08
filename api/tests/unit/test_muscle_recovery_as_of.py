"""Retrato de recuperacao numa data passada (#473): hoje ate D-7, sem nenhuma
serie posterior ao instante (fim do dia local), com o TSB vigente na data, e
ausencia de dado nunca vira zero. Dublês em memoria; nada toca o banco."""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

import pytest

from app.db import DataApiError
from app.intelligence import recovery_read_model
from app.intelligence.muscle_recovery_service import (
    RECOVERY_HISTORY_MAX_DAYS_BACK,
    MuscleRecoveryService,
    RecoveryQueryError,
)
from app.intelligence.volume_service import VolumeService

AGORA = datetime(2026, 12, 8, 10, 0, 0)  # parede do usuario
HOJE = AGORA.date()
PEITO = 3


def _row(set_id: int, activity_id: int, trained_at: datetime, *, pain: int | None = None) -> dict:
    return {
        "set_id": set_id,
        "exercise_id": 1,
        "activity_id": activity_id,
        "set_number": 1,
        "reps": 8,
        "weight_kg": 80.0,
        "rpe": 8,
        "set_type": "working",
        "local_date": trained_at.date().isoformat(),
        "trained_at": trained_at.isoformat(),
        "mapping_id": None,
        "original_name": "Supino reto",
        "primary_group": "Peitoral",
        "secondary_group": None,
        "primary_group_id": PEITO,
        "secondary_group_id": None,
        "secondary_participation": None,
        "muscle_pain": pain,
        "joint_pain": 0,
        "activity_workout_plan_id": None,
        "raw_payload_workout_plan_id": None,
    }


SESSAO_D3 = [_row(1, 500, datetime(2026, 12, 5, 18, 0, 0)), _row(2, 500, datetime(2026, 12, 5, 18, 5, 0))]
SESSAO_D1 = [_row(3, 600, datetime(2026, 12, 7, 9, 0, 0), pain=8)]


def _service(
    rows: list[dict],
    wellness: list[dict] | None = None,
    *,
    agregado: bool = True,
    monkeypatch=None,
    sem_filtro: bool = False,
):
    """MuscleRecoveryService com o relogio fixo em AGORA e as leituras em
    memoria, respeitando a janela pedida (como o SQL: `local_date >= hoje-N`).
    `sem_filtro` devolve tudo: so o corte do motor (`_cut_at`) limita a janela."""

    def janela(dias: int | None) -> list[dict]:
        if dias is None or sem_filtro:
            return list(rows)
        inicio = HOJE - timedelta(days=int(dias))
        return [r for r in rows if date.fromisoformat(r["local_date"]) >= inicio]

    volume = VolumeService()
    volume._user_now = lambda user_id, now_local=None: now_local or AGORA
    volume._user_today = lambda user_id: HOJE
    volume._user_timezone_name = lambda user_id: "America/Sao_Paulo"
    volume._fetch_window_sets = lambda days, user_id=None: janela(days)
    volume._fetch_full_history_sets = lambda user_id=None, history_days=None: janela(history_days)
    volume.muscle_group_names_by_id = lambda: {PEITO: "Peitoral", 7: "Costas"}

    def _no_db(*_a, **_k):
        raise AssertionError("teste unitario nao pode tocar o banco")

    volume.fetch_one = volume.fetch_all = _no_db

    if monkeypatch is not None:
        if agregado:

            def datasets(service, days, user_id, history_days=None):
                return {
                    "window_sets": janela(days),
                    "history_items": service._history_items_from_sets(janela(history_days)),
                    "contributions_by_mapping": {},
                    "muscle_group_names_by_id": {PEITO: "Peitoral", 7: "Costas"},
                }
        else:

            def datasets(*_a, **_k):
                raise RuntimeError("leitura agregada fora")  # cai na leitura antiga

        monkeypatch.setattr(recovery_read_model, "fetch_overview_datasets", datasets)

    service = MuscleRecoveryService()
    service.volume_service = volume
    linhas_wellness = wellness or []

    def fetch_one(sql, params=()):
        assert "intervals_wellness" in sql and "<=" in sql, sql
        corte = params[1]
        validas = [w for w in linhas_wellness if w["wellness_date"] <= corte]
        return max(validas, key=lambda w: w["wellness_date"]) if validas else None

    service.fetch_one = fetch_one
    service.get_latest_intervals_wellness = lambda user_id=None: (
        max(linhas_wellness, key=lambda w: w["wellness_date"]) if linhas_wellness else None
    )
    return service


def _snapshot(service, ref: date | None, **kw):
    return service.get_recovery_snapshot(user_id=1, days=14, reference_date=ref, **kw)


# --- data de referencia -------------------------------------------------------


def test_instante_hoje_e_o_agora_e_dia_passado_e_o_fim_do_dia():
    assert MuscleRecoveryService.reference_instant(None, AGORA) is None
    assert MuscleRecoveryService.reference_instant(HOJE, AGORA) is None
    assert MuscleRecoveryService.reference_instant(HOJE - timedelta(days=2), AGORA) == datetime(2026, 12, 6, 23, 59, 59)


def test_d7_aceito_d8_e_futuro_recusados():
    d7 = HOJE - timedelta(days=RECOVERY_HISTORY_MAX_DAYS_BACK)
    assert MuscleRecoveryService.reference_instant(d7, AGORA).date() == d7
    with pytest.raises(RecoveryQueryError):
        MuscleRecoveryService.reference_instant(d7 - timedelta(days=1), AGORA)
    with pytest.raises(RecoveryQueryError):
        MuscleRecoveryService.reference_instant(HOJE + timedelta(days=1), AGORA)


# --- corte do historico ------------------------------------------------------


@pytest.mark.parametrize("agregado", [True, False], ids=["leitura_agregada", "leitura_antiga"])
def test_serie_posterior_nao_altera_o_retrato_do_dia_passado(monkeypatch, agregado):
    ref = HOJE - timedelta(days=3)
    sem_posterior = _snapshot(_service(SESSAO_D3, agregado=agregado, monkeypatch=monkeypatch), ref)
    com_posterior = _snapshot(_service(SESSAO_D3 + SESSAO_D1, agregado=agregado, monkeypatch=monkeypatch), ref)

    assert sem_posterior["disponivel"] is True and com_posterior["disponivel"] is True
    assert com_posterior == sem_posterior
    (item,) = com_posterior["items"]
    assert item["hours_since_trained"] == pytest.approx(5.92, abs=0.01)  # ultima serie 18:05 -> 23:59:59 de D-3
    assert com_posterior["reference_at"] == "2026-12-05T23:59:59"

    # Hoje (sem corte) a sessao de D-1, com dor, e a que vale; em D-3 a dor nao existe ainda.
    (hoje,) = _snapshot(_service(SESSAO_D3 + SESSAO_D1, agregado=agregado, monkeypatch=monkeypatch), None)["items"]
    assert "MUSCLE_PAIN" in {s["code"] for s in hoje["blocking_signals"]}
    assert "MUSCLE_PAIN" not in {s["code"] for s in item["blocking_signals"]}


@pytest.mark.parametrize("agregado", [True, False], ids=["leitura_agregada", "leitura_antiga"])
def test_janela_days_conta_da_data_pedida(monkeypatch, agregado):
    # days=14 em D-3: a janela comeca em D-17 (HOJE-17 entra, HOJE-18 fica de fora).
    # As leituras devolvem tudo: quem corta e o motor, nao o dublê.
    ref = HOJE - timedelta(days=3)
    dentro = [_row(10, 700, datetime.combine(HOJE - timedelta(days=17), datetime.min.time()))]
    fora = [_row(11, 701, datetime.combine(HOJE - timedelta(days=18), datetime(1, 1, 1, 23, 59, 59).time()))]

    (item,) = _snapshot(_service(dentro, agregado=agregado, monkeypatch=monkeypatch, sem_filtro=True), ref)["items"]
    assert item["muscle_group_id"] == PEITO
    vazio = _snapshot(_service(fora, agregado=agregado, monkeypatch=monkeypatch, sem_filtro=True), ref)
    assert vazio["disponivel"] is True and vazio["items"] == []


def test_overview_sem_as_of_usa_o_cache_e_com_as_of_nao_grava(monkeypatch):
    volume = _service(SESSAO_D3, monkeypatch=monkeypatch).volume_service
    assert volume.as_of_widen_days(1, None) == 0

    primeiro = volume.get_muscle_group_overview(days=14, user_id=1)
    assert (14, 1, None) in volume._overview_cache and volume._dose_context_cache
    sentinela = [{"muscle_group_id": -1}]
    volume._overview_cache[(14, 1, None)] = sentinela
    assert volume.get_muscle_group_overview(days=14, user_id=1) == sentinela  # le o cache
    assert primeiro and primeiro != sentinela

    volume._overview_cache.clear()
    volume._dose_context_cache.clear()
    volume._overview_cache[(14, 1, None)] = sentinela
    passado = volume.get_muscle_group_overview(days=14, user_id=1, as_of=datetime(2026, 12, 5, 23, 59, 59))
    assert passado != sentinela and passado
    assert list(volume._overview_cache) == [(14, 1, None)] and not volume._dose_context_cache


def test_fuso_perto_da_meia_noite_usa_a_data_local_e_nao_a_utc(monkeypatch):
    from app.intelligence.dashboard import time_windows

    real = time_windows.user_now
    # 01:30 UTC de 09/12 = 22:30 de 08/12 em Sao Paulo (UTC-3).
    monkeypatch.setattr(time_windows, "user_now", lambda tz, now_utc=None: real(tz, datetime(2026, 12, 9, 1, 30)))
    service = _service(SESSAO_D3, monkeypatch=monkeypatch)
    del service.volume_service._user_now, service.volume_service._user_today  # relogio real, so o fuso fixo

    corpo = _snapshot(service, date(2026, 12, 8))
    assert corpo["reference_date"] == "2026-12-08" and corpo["reference_at"] == "2026-12-08T22:30:00"
    with pytest.raises(RecoveryQueryError, match="futuro"):
        _snapshot(service, date(2026, 12, 9))  # a data UTC ainda e o futuro do usuario


def test_dia_sem_dados_sai_sinalizado_e_nunca_zero(monkeypatch):
    ref = HOJE - timedelta(days=RECOVERY_HISTORY_MAX_DAYS_BACK)  # antes da primeira sessao
    service = _service(SESSAO_D3, monkeypatch=monkeypatch)

    todos = _snapshot(service, ref, resumo=True)
    assert todos["disponivel"] is True and todos["items"] == [] and todos["motivo"] == "sem_treinos_na_janela"

    (grupo,) = _snapshot(_service(SESSAO_D3, monkeypatch=monkeypatch), ref, muscle_group_ids=[PEITO], resumo=True)[
        "items"
    ]
    assert grupo["motivo"] == "sem_treino_na_janela"
    for bloco in (grupo["recuperacao"], grupo["prontidao"]):
        assert bloco["dados_suficientes"] is False and bloco["valor"] is None
        assert bloco["referencia_em"] == "2026-12-01T23:59:59"


def test_insumo_ilegivel_no_dia_passado_da_indisponivel_e_nao_o_estado_atual(monkeypatch, caplog):
    service = _service(SESSAO_D3, monkeypatch=monkeypatch)

    def quebra(*_a, **_k):
        raise DataApiError("execute_statement falhou para SQL: 'SELECT ...' -- segredo")

    service.fetch_one = quebra
    with caplog.at_level(logging.WARNING, logger="fitness.intelligence"):
        corpo = _snapshot(service, HOJE - timedelta(days=1), resumo=True)
    assert corpo["disponivel"] is False and corpo["items"] is None
    assert corpo["motivo"] == "insumo_indisponivel_na_data"
    assert "DataApiError" in caplog.text and "segredo" not in caplog.text and "Traceback" not in caplog.text


def test_erro_de_programacao_no_dia_passado_propaga(monkeypatch):
    service = _service(SESSAO_D3, monkeypatch=monkeypatch)

    def bug(*_a, **_k):
        raise TypeError("bug")

    service.fetch_one = bug
    with pytest.raises(TypeError, match="bug"):
        _snapshot(service, HOJE - timedelta(days=1), resumo=True)


# --- TSB global cortado na data ---------------------------------------------


def test_tsb_usa_o_wellness_vigente_na_data_e_mede_a_idade_contra_ela(monkeypatch):
    wellness = [
        {"wellness_date": date(2026, 12, 4), "form_tsb": -30.0},
        {"wellness_date": date(2026, 12, 7), "form_tsb": 10.0},  # posterior a D-3: nao pode entrar
    ]
    service = _service(SESSAO_D3, wellness, monkeypatch=monkeypatch)
    corpo = _snapshot(service, HOJE - timedelta(days=3))
    assert corpo["global_readiness_adjustment"]["form_tsb"] == -30.0
    assert corpo["global_readiness_adjustment"]["stale"] is False

    # A idade conta da data pedida: 04/12 tem 1 dia em D-3, mas 4 dias hoje (> WELLNESS_MAX_AGE_DAYS=3).
    so_0412 = _service(SESSAO_D3, wellness[:1], monkeypatch=monkeypatch)
    assert so_0412._tsb_state(1, date(2026, 12, 5))[2] is False
    assert so_0412._tsb_state(1, HOJE)[2] is True
    assert service._tsb_state(1, date(2026, 12, 5))[0] == -30.0


def test_sem_wellness_na_data_nao_ha_ajuste(monkeypatch):
    wellness = [{"wellness_date": date(2026, 12, 7), "form_tsb": 10.0}]
    corpo = _snapshot(_service(SESSAO_D3, wellness, monkeypatch=monkeypatch), HOJE - timedelta(days=3))
    assert corpo["global_readiness_adjustment"] is None


# --- filtro e formato resumido ----------------------------------------------


def test_filtro_por_grupo_e_id_inexistente(monkeypatch):
    service = _service(SESSAO_D3, monkeypatch=monkeypatch)
    assert [i["muscle_group_id"] for i in _snapshot(service, None, muscle_group_ids=[PEITO])["items"]] == [PEITO]

    (costas,) = _snapshot(service, None, muscle_group_ids=[7], resumo=True)["items"]
    assert costas["muscle_group"] == "Costas" and costas["recuperacao"]["dados_suficientes"] is False

    with pytest.raises(RecoveryQueryError, match="999"):
        _snapshot(service, None, muscle_group_ids=[PEITO, 999])


def test_resumo_separa_recuperacao_e_prontidao_com_os_valores_do_motor(monkeypatch):
    service = _service(SESSAO_D3, monkeypatch=monkeypatch)
    (completo,) = _snapshot(service, None)["items"]
    corpo = _snapshot(service, None, resumo=True)
    (grupo,) = corpo["items"]

    assert grupo["recuperacao"]["valor"] == completo["recovery_pct"]
    assert grupo["recuperacao"]["escala"] == "0-100 %"
    assert grupo["recuperacao"]["horas_restantes"] == completo["remaining_hours"]
    assert grupo["prontidao"]["valor"] == completo["readiness_status"]
    assert grupo["prontidao"]["classificacao"] == completo["status"]
    assert grupo["prontidao"]["rpe_maximo"] == completo["max_rpe"]
    assert grupo["recuperacao"]["dados_suficientes"] is grupo["prontidao"]["dados_suficientes"] is True
    assert grupo["recuperacao"]["referencia_em"] == corpo["reference_at"] == "2026-12-08T10:00:00"


def test_retrato_sem_days_usa_a_janela_unica_do_motor(monkeypatch):
    from app.intelligence.muscle_recovery_service import RECOVERY_LOOKBACK_DAYS

    service = _service(SESSAO_D3, monkeypatch=monkeypatch)
    vistos = []
    original = service.get_recovery_overview
    monkeypatch.setattr(service, "get_recovery_overview", lambda **kw: vistos.append(kw["days"]) or original(**kw))
    assert service.get_recovery_snapshot(user_id=1)["days"] == RECOVERY_LOOKBACK_DAYS
    assert vistos == [RECOVERY_LOOKBACK_DAYS]


def test_grupo_sem_sessao_no_modelo_vira_nulo_e_nao_cem():
    item = {"muscle_group_id": 7, "muscle_group": "Costas", "session_dose": 0.0, "recovery_pct": 100.0,
            "readiness_status": "READY", "status": "green"}
    grupo = MuscleRecoveryService.snapshot_group(item, "2026-12-08T10:00:00")
    assert grupo["recuperacao"]["valor"] is None and grupo["prontidao"]["valor"] is None
    assert grupo["motivo"] == "sem_sessao_do_grupo"
