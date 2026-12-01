"""Atividade tardia (#385 L95b): a meta congelada não reabre; o dia só explica o que não entrou nela."""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

import pytest

from app.domain.nutrition import adaptive_energy as ae
from app.domain.nutrition import daily_target as dt
from app.domain.nutrition import energy_expenditure as ee
from app.domain.nutrition import labels
from tests.unit import test_nutrition_days_routes as base

pytestmark = pytest.mark.usefixtures("permissoes_por_papel")

db = base.db  # fixture do arquivo de rotas do dia (FakeDiaryDB + plano publicado)
ALUNO, _client = base.ALUNO, base._client
HOJE_P = base.HOJE
CONGELADO = HOJE_P - timedelta(days=dt.TARGET_FREEZE_LAG_DAYS)
ABERTO = HOJE_P - timedelta(days=dt.TARGET_FREEZE_LAG_DAYS - 1)
MIN = dt.LATE_ACTIVITY_MIN_KCAL


def _ativ(kcal: float):
    return [ee.ExtraActivity(kind="run", calories_kcal=kcal)]  # sem duração: entra como veio, sem desconto de repouso


# --- explícito -------------------------------------------------------------------------------------------------------


def test_explicito_acima_do_limiar_devolve_a_diferenca():
    assert dt.late_activity_kcal(CONGELADO, HOJE_P, 100.0, _ativ(300.0), 1600.0) == pytest.approx(200.0)
    assert dt.late_activity_kcal(CONGELADO, HOJE_P, None, _ativ(300.0), 1600.0) == pytest.approx(300.0)


def test_explicito_abaixo_do_limiar_e_ruido():
    assert dt.late_activity_kcal(CONGELADO, HOJE_P, 300.0, _ativ(300.0 + MIN - 1), 1600.0) is None
    assert dt.late_activity_kcal(CONGELADO, HOJE_P, 300.0, _ativ(300.0 + MIN), 1600.0) == pytest.approx(MIN)


def test_explicito_dia_nao_congelado_e_none():
    assert dt.late_activity_kcal(ABERTO, HOJE_P, 0.0, _ativ(500.0), 1600.0) is None


def test_explicito_diferenca_negativa_e_none():
    assert dt.late_activity_kcal(CONGELADO, HOJE_P, 500.0, _ativ(100.0), 1600.0) is None
    assert dt.late_activity_kcal(CONGELADO, HOJE_P, 500.0, [], 1600.0) is None


def test_explicito_mesma_base_sem_falso_positivo_com_desconto_de_repouso():
    bmr = 1600.0
    atividades = [ee.ExtraActivity(kind="run", calories_kcal=400.0, duration_seconds=3600)]
    gravado = ee.extra_activity_kcal(atividades, bmr).kcal
    assert dt.late_activity_kcal(CONGELADO, HOJE_P, gravado, atividades, bmr) is None


# --- adaptativo ------------------------------------------------------------------------------------------------------


def _est(ajuste: float):
    return SimpleNamespace(adjustment_kcal=ajuste)


def test_adaptativo_acima_e_abaixo_do_limiar():
    assert dt.late_adaptive_activity_kcal(CONGELADO, HOJE_P, {"activity_adjustment": 50.0}, _est(50.0 + MIN)) == pytest.approx(MIN)
    assert dt.late_adaptive_activity_kcal(CONGELADO, HOJE_P, {"activity_adjustment": 50.0}, _est(50.0 + MIN - 1)) is None
    assert dt.late_adaptive_activity_kcal(CONGELADO, HOJE_P, {"activity_adjustment": 50.0}, _est(10.0)) is None


def test_adaptativo_sem_retrato_ou_estimativa_e_none():
    assert dt.late_adaptive_activity_kcal(CONGELADO, HOJE_P, None, _est(300.0)) is None
    assert dt.late_adaptive_activity_kcal(CONGELADO, HOJE_P, {}, _est(300.0)) is None
    assert dt.late_adaptive_activity_kcal(CONGELADO, HOJE_P, {"activity_adjustment": 0.0}, None) is None


def test_adaptativo_dia_nao_congelado_e_none():
    assert dt.late_adaptive_activity_kcal(ABERTO, HOJE_P, {"activity_adjustment": 0.0}, _est(300.0)) is None


def test_adaptativo_alem_do_horizonte_e_none():
    limite = ae.REPLAY_HISTORY_DAYS - ae.WINDOW_DAYS
    no_limite = HOJE_P - timedelta(days=limite)
    fora = HOJE_P - timedelta(days=limite + 1)
    stored = {"activity_adjustment": 0.0}
    assert dt.late_adaptive_activity_kcal(no_limite, HOJE_P, stored, _est(300.0)) == pytest.approx(300.0)
    assert dt.late_adaptive_activity_kcal(fora, HOJE_P, stored, _est(300.0)) is None


# --- rótulo ----------------------------------------------------------------------------------------------------------


def test_rotulo_formatado():
    assert labels.late_activity_public(None) is None
    assert labels.late_activity_public(212.4) == {
        "kcal": 212.4, "label": "Atividade que não entrou na meta deste dia: +212 kcal",
    }


# --- rota do dia -----------------------------------------------------------------------------------------------------


def _meta_gravada(db_, dia):
    _client().get(f"/nutrition/days/{dia.isoformat()}")  # materializa e grava a meta do dia congelado
    return dict(db_.targets[(ALUNO, dia)])  # linha gravada inteira (inclui kcal_target e inputs_hash)


def test_rota_dia_congelado_explica_sem_reabrir_a_meta(db):
    dia = CONGELADO
    antes = _meta_gravada(db, dia)
    assert "late_activity" not in _client().get(f"/nutrition/days/{dia.isoformat()}").json()["training"]
    db.add_intervals_activity(ALUNO, dia, "VirtualRun", 300)  # chega depois da meta gravada
    corpo = _client().get(f"/nutrition/days/{dia.isoformat()}").json()
    tardia = corpo["training"]["late_activity"]
    assert tardia["kcal"] == pytest.approx(300.0)
    assert tardia["label"] == "Atividade que não entrou na meta deste dia: +300 kcal"
    assert db.targets[(ALUNO, dia)] == antes
    assert antes["kcal_target"] and "inputs_hash" in antes


def test_rota_dia_nao_congelado_sem_a_chave(db):
    db.add_intervals_activity(ALUNO, ABERTO, "VirtualRun", 300)
    treino = _client().get(f"/nutrition/days/{ABERTO.isoformat()}").json()["training"]
    assert "late_activity" not in treino


def test_rota_plano_embutido_sem_a_chave(db):
    db.plans[db.plano]["training_kcal_mode"] = "included_in_factor"
    antes = _meta_gravada(db, CONGELADO)
    db.add_intervals_activity(ALUNO, CONGELADO, "VirtualRun", 300)
    corpo = _client().get(f"/nutrition/days/{CONGELADO.isoformat()}").json()
    assert "late_activity" not in corpo["training"]
    assert db.targets[(ALUNO, CONGELADO)] == antes
