"""Gasto energético (dono `app/domain/nutrition/energy_expenditure.py`): MET do
Compendium, prioridade de natureza da kcal do treino (sem Keytel, D-K) e TDEE.
A proveniência (manual × Intervals) é de `domain/calories_source.py` (L0)."""

from __future__ import annotations

import json

import pytest

from app.domain.data_nature import DataNature, DataQuality
from app.domain.nutrition import energy_expenditure as ee
from app.domain.nutrition.anthropometrics import ActivityLevel

K = ee.SessionKind


@pytest.mark.parametrize(
    ("peso", "minutos", "met", "esperado"),
    [
        (80, 60, None, 294.0),  # 3,5 × 3,5 × 80 / 200 × 60
        (80, 60, 6.0, 504.0),
        (80, 60, 5.8, pytest.approx(487.2)),
        (70, 45, 5.0, pytest.approx(5.0 * 3.5 * 70 / 200 * 45)),
        (None, 60, None, None),
        (80, 0, None, None),
        (80, None, None, None),
        (80, 60, 0, None),
    ],
)
def test_training_kcal_met(peso, minutos, met, esperado):
    assert ee.training_kcal_met(peso, minutos, met) == esperado


def test_mets_do_compendium_2024():
    assert ee.MET_STRENGTH_VIGOROUS == 6.0
    assert ee.MET_STRENGTH_SQUAT_DEADLIFT == 5.0
    assert ee.MET_STRENGTH_MULTIPLE_EXERCISES == 3.5 == ee.DEFAULT_STRENGTH_MET
    assert ee.MET_STRENGTH_CIRCUIT == 5.8


@pytest.mark.parametrize(
    ("kind", "esperado"),
    [(None, 3.5), (K.CIRCUIT, 5.8), ("squat_deadlift", 5.0), ("vigorous", 6.0), ("xyz", 3.5), (K.MULTIPLE_EXERCISES, 3.5)],
)
def test_met_for_session(kind, esperado):
    assert ee.met_for_session(kind) == esperado


def test_prioridade_informada_antes_do_met_e_sem_keytel():
    assert ee.TRAINING_KCAL_NATURE_PRIORITY == (ee.TrainingKcalNature.REPORTED, ee.TrainingKcalNature.MET)
    assert [s.value for s in ee.TrainingKcalNature] == ["reported", "met"]
    assert not [nome for nome in dir(ee) if "KEYTEL" in nome.upper()], "D-K: Keytel não entra neste motor"


def test_natureza_nao_e_proveniencia():
    """O pacote não cria vocabulário de proveniência (manual × Intervals): isso é
    de `domain/calories_source.py` (L0). Aqui só a natureza observada × estimada."""
    nomes = [nome.lower() for nome in dir(ee)]
    # Exceção documentada (2026-11-05): o modo automático e o frescor da sincronização do Intervals são do motor
    # (`effective_tdee_basis`, `intervals_in_sync`); não são proveniência da kcal do treino.
    permitidos = {"intervals_in_sync", "intervals_sync_max_age_minutes",
                  # #587: origem do FATOR (informado × escala), não da kcal do treino.
                  "activity_factor_source_informed", "activity_factor_source_level"}
    assert not [nome for nome in nomes if ("source" in nome or "intervals" in nome or "manual" in nome) and nome not in permitidos]
    assert ee.NATURE_BY_TRAINING_KCAL_NATURE == {
        ee.TrainingKcalNature.REPORTED: DataNature.OBSERVED,
        ee.TrainingKcalNature.MET: DataNature.ESTIMATED,
    }
    assert set(ee.QUALITY_BY_TRAINING_KCAL_NATURE) == set(ee.TrainingKcalNature)


def test_resolve_training_kcal_informada_vence():
    resultado = ee.resolve_training_kcal(reported_kcal=350, weight_kg=80, duration_min=60)
    assert resultado.kcal == 350.0
    assert resultado.kcal_nature == ee.TrainingKcalNature.REPORTED
    assert resultado.nature == DataNature.OBSERVED and resultado.quality == DataQuality.HIGH
    assert resultado.limitations == ()


def test_resolve_training_kcal_cai_para_met_quando_nao_informada():
    resultado = ee.resolve_training_kcal(reported_kcal=None, weight_kg=80, duration_min=60)
    assert resultado.kcal == 294.0
    assert resultado.kcal_nature == ee.TrainingKcalNature.MET
    assert resultado.nature == DataNature.ESTIMATED and resultado.quality == DataQuality.LOW


def test_resolve_training_kcal_zero_ou_negativa_nao_conta_como_informada():
    assert ee.resolve_training_kcal(reported_kcal=0, weight_kg=80, duration_min=60).kcal_nature == ee.TrainingKcalNature.MET
    assert ee.resolve_training_kcal(reported_kcal=-5, weight_kg=80, duration_min=60).kcal_nature == ee.TrainingKcalNature.MET


def test_resolve_training_kcal_sem_dado_devolve_none_com_limitacao():
    resultado = ee.resolve_training_kcal()
    assert resultado is ee.NO_TRAINING_KCAL
    assert resultado.kcal is None and resultado.kcal_nature is None
    assert resultado.limitations == (ee.LIMIT_NO_TRAINING_KCAL,)
    json.dumps(resultado.to_dict())


def test_tdee_explicito_soma_treino_com_fator_de_nao_exercicio():
    resultado = ee.tdee(1755, ActivityLevel.MODERATE, ee.TdeeMode.EXPLICIT_TRAINING, training_kcal=294)
    assert resultado.kcal == pytest.approx(1755 * 1.4 + 294)
    assert resultado.activity_factor == 1.4 and resultado.training_kcal == 294.0
    sem_treino = ee.tdee(1755, ActivityLevel.MODERATE)
    assert sem_treino.kcal == pytest.approx(1755 * 1.4) and sem_treino.training_kcal is None
    assert ee.DEFAULT_TDEE_MODE == ee.TdeeMode.EXPLICIT_TRAINING


def test_tdee_embutido_usa_fator_classico_e_ignora_treino():
    resultado = ee.tdee(1755, ActivityLevel.MODERATE, ee.TdeeMode.INCLUDED_IN_FACTOR, training_kcal=294)
    assert resultado.kcal == pytest.approx(1755 * 1.55)
    assert resultado.activity_factor == 1.55 and resultado.training_kcal is None


def test_tdee_none_sem_tmb_ou_sem_nivel():
    sem_tmb = ee.tdee(None, ActivityLevel.MODERATE)
    assert sem_tmb.kcal is None and sem_tmb.limitations == (ee.LIMIT_MISSING_BMR,)
    sem_nivel = ee.tdee(1755, None)
    assert sem_nivel.kcal is None and sem_nivel.limitations == (ee.LIMIT_MISSING_ACTIVITY_LEVEL,)
    ambos = ee.tdee(None, None)
    assert set(ambos.limitations) == {ee.LIMIT_MISSING_BMR, ee.LIMIT_MISSING_ACTIVITY_LEVEL}
    json.dumps(ambos.to_dict())


# --- Diário (L4): linha "informado × estimado" ---------------------------------


def test_comparacao_informada_e_estimada_lado_a_lado():
    # 80 kg × 60 min × MET padrão 3,5 -> 294 kcal (plano §14).
    comparacao = ee.compare_training_kcal(reported_kcal=410, weight_kg=80, duration_min=60)
    assert comparacao.reported.kcal == 410 and comparacao.reported.kcal_nature == ee.TrainingKcalNature.REPORTED
    assert comparacao.reported.nature == DataNature.OBSERVED and comparacao.reported.quality == DataQuality.HIGH
    assert comparacao.estimated.kcal == pytest.approx(294.0)
    assert comparacao.estimated.kcal_nature == ee.TrainingKcalNature.MET and comparacao.estimated.nature == DataNature.ESTIMATED
    assert comparacao.used == comparacao.reported  # a informada vence (prioridade do dono)
    lados = comparacao.to_dict()["sides"]
    assert [lado["kcal_nature"] for lado in lados] == [n.value for n in ee.TRAINING_KCAL_NATURE_PRIORITY]
    assert [lado["is_used"] for lado in lados] == [True, False]
    assert lados[1]["value"]["kcal"] == pytest.approx(294.0)
    json.dumps(comparacao.to_dict())


def test_comparacao_sem_kcal_informada_usa_a_estimativa_e_sem_nada_fica_vazia():
    so_met = ee.compare_training_kcal(reported_kcal=None, weight_kg=80, duration_min=60)
    assert so_met.reported == ee.NO_TRAINING_KCAL and so_met.used == so_met.estimated
    assert [lado["is_used"] for lado in so_met.to_dict()["sides"]] == [False, True]
    sem_peso = ee.compare_training_kcal(reported_kcal=300, weight_kg=None, duration_min=60)
    assert sem_peso.estimated == ee.NO_TRAINING_KCAL and sem_peso.used.kcal == 300
    nada = ee.compare_training_kcal()
    assert nada.reported == nada.estimated == nada.used == ee.NO_TRAINING_KCAL


# --- soma por sessão (2026-11-05) -----------------------------------------------------------------------


def _s(kcal=None, minutos=None):
    return ee.SessionKcal(calories_kcal=kcal, duration_min=minutos)


def test_todas_informadas_somam_como_antes_e_sao_reported():
    resultado = ee.resolve_sessions_kcal([_s(300, 30), _s(150.5)], weight_kg=80)
    assert resultado.kcal == pytest.approx(450.5) and resultado.kcal_nature == ee.TrainingKcalNature.REPORTED
    assert resultado.limitations == ()


def test_nenhuma_informada_e_met_das_duracoes_como_antes():
    resultado = ee.resolve_sessions_kcal([_s(None, 30), _s(None, 30)], weight_kg=80)
    assert resultado.kcal == pytest.approx(ee.training_kcal_met(80, 60)) and resultado.kcal_nature == ee.TrainingKcalNature.MET
    assert resultado.limitations == ()


def test_dia_misto_soma_a_informada_mais_a_met_so_da_sessao_sem_kcal_e_fica_parcialmente_estimado():
    resultado = ee.resolve_sessions_kcal([_s(848, 6474 / 60), _s(None, 345 / 60)], weight_kg=80)
    assert resultado.kcal == pytest.approx(848 + ee.training_kcal_met(80, 345 / 60))
    assert resultado.kcal_nature == ee.TrainingKcalNature.MET and resultado.nature == DataNature.ESTIMATED
    assert resultado.limitations == (ee.LIMIT_TRAINING_PARTIALLY_ESTIMATED,)


def test_sessao_sem_kcal_nem_duracao_nao_soma_e_sem_nada_utilizavel_e_indisponivel():
    assert ee.resolve_sessions_kcal([_s(300), _s()], weight_kg=80).kcal == pytest.approx(300)
    assert ee.resolve_sessions_kcal([_s(), _s()], weight_kg=80) is ee.NO_TRAINING_KCAL
    assert ee.resolve_sessions_kcal([_s(None, 30)], weight_kg=None) is ee.NO_TRAINING_KCAL  # sem peso, sem MET
    assert ee.resolve_sessions_kcal([]) is ee.NO_TRAINING_KCAL


def test_comparacao_por_sessao_marca_o_dia_misto_e_nenhum_lado_e_o_usado():
    comparacao = ee.compare_sessions_kcal([_s(300, 30), _s(None, 30)], weight_kg=80)
    assert comparacao.partial is True
    assert comparacao.reported.kcal == pytest.approx(300) and comparacao.estimated.kcal == pytest.approx(ee.training_kcal_met(80, 60))
    assert comparacao.used.kcal == pytest.approx(300 + ee.training_kcal_met(80, 30))
    corpo = comparacao.to_dict()
    assert corpo["partial"] is True and not any(lado["is_used"] for lado in corpo["sides"])
    todas = ee.compare_sessions_kcal([_s(300, 30)], weight_kg=80).to_dict()
    assert todas["partial"] is False and [lado["is_used"] for lado in todas["sides"]] == [True, False]


# --- #364: parcela provisória do treino só do app, composição e rótulos ------------------------------------------------
from datetime import datetime, timedelta  # noqa: E402
from types import SimpleNamespace  # noqa: E402

from app.domain.nutrition import activity_energy as ae_mod  # noqa: E402
from app.domain.nutrition import adaptive_energy as adp  # noqa: E402
from app.domain.nutrition import labels as lb  # noqa: E402

_T0 = datetime(2026, 11, 28, 18, 0)


def _imp(i="a", start=_T0, minutos=60, kcal=400.0):
    cru = ae_mod.RawActivity(
        id=i, start=start, duration_seconds=minutos * 60, kind="strength", calories_kcal=kcal,
        calorie_mode=ae_mod.CalorieMode.ACTIVE,
    )
    return ae_mod.normalize_activity(cru)


def _sess(kcal=None, minutos=60, start=_T0, linked=False):
    return ee.SessionKcal(calories_kcal=kcal, duration_min=minutos, start=start, intervals_linked=linked)


def test_app_only_informada_entra_e_sem_kcal_entra_estimada():
    r = ee.app_only_provisional([_sess(kcal=300.0)], weight_kg=80, bmr_kcal=None)
    assert r.kcal == 300.0 and r.sessions == 1 and r.estimated_sessions == 0
    r = ee.app_only_provisional([_sess(kcal=None, start=None)], weight_kg=80)
    assert r.kcal == ee.training_kcal_met(80, 60) and r.sessions == 1 and r.estimated_sessions == 1


def test_app_only_vinculada_dia_vazio_e_exclude_ficam_de_fora():
    assert ee.app_only_provisional([_sess(kcal=300.0, linked=True)]).kcal == 0.0
    assert ee.app_only_provisional([]).kcal == 0.0
    excluida = ae_mod.normalize_activity(
        ae_mod.RawActivity(
            id="a", start=_T0, duration_seconds=3600, kind="strength", calories_kcal=400.0,
            calorie_mode=ae_mod.CalorieMode.ACTIVE, correction=ae_mod.ActivityCorrection("a", "exclude"),
        )
    )
    # vinculada + importada excluída: 0 (a confirmação também será 0)
    assert ee.app_only_provisional([_sess(kcal=300.0, linked=True)], [excluida]).kcal == 0.0
    # sem vínculo: a importada excluída não casa; a sessão do app conta
    assert ee.app_only_provisional([_sess(kcal=300.0)], [excluida]).kcal == 300.0


def test_app_only_duplicata_da_importada_conta_uma_vez_em_qualquer_ordem():
    for inicio_imp in (_T0 - timedelta(minutes=5), _T0 + timedelta(minutes=5)):
        r = ee.app_only_provisional([_sess(kcal=300.0)], [_imp(start=inicio_imp)])
        assert r.kcal == 0.0 and r.sessions == 0
    longe = ee.app_only_provisional([_sess(kcal=300.0)], [_imp(start=_T0 + timedelta(hours=5))])
    assert longe.kcal == 300.0


def _estimativa(state=None, open_=True, pending=False, adj=50.0):
    return SimpleNamespace(
        estimated_kcal=2500.0 + adj, base_kcal=2500.0, adjustment_kcal=adj, confidence=0.8, confidence_level="high",
        bootstrap=False, activity_pending=pending, day_open=open_, adjustment_state=state, provisional_activity_kcal=700.0 if state else None,
    )


def _notas(est):
    return ee._adaptive_breakdown(ee.adaptive_tdee_result(est, 1800.0).adaptive, est.estimated_kcal).notes


def test_notas_por_estado_do_ajuste():
    assert _notas(_estimativa(adp.ADJUSTMENT_STATE_PROVISIONAL)) == (ee.BREAKDOWN_NOTE_ADAPTIVE_ADJUSTMENT_PROVISIONAL,)
    assert _notas(_estimativa(adp.ADJUSTMENT_STATE_NO_DATA, adj=0.0)) == (ee.BREAKDOWN_NOTE_ADAPTIVE_ADJUSTMENT_NO_DATA,)
    assert _notas(_estimativa(adp.ADJUSTMENT_STATE_CONFIRMED, open_=False)) == ()
    assert ee.BREAKDOWN_NOTE_ADAPTIVE_DAY_OPEN not in _notas(_estimativa(adp.ADJUSTMENT_STATE_PROVISIONAL))


def test_retrato_antigo_sem_estado_e_lido_como_antes_e_estado_gravado_volta():
    antigo = ee.adaptive_tdee_result(_estimativa(None, adj=0.0), 1800.0).to_dict()
    assert "adjustment_state" not in antigo["adaptive"]
    lido = ee.tdee_result_from_stored(antigo)
    assert lido.adaptive.adjustment_state is None
    assert ee._adaptive_breakdown(lido.adaptive, 2500.0).notes == (ee.BREAKDOWN_NOTE_ADAPTIVE_DAY_OPEN,)
    novo = ee.adaptive_tdee_result(_estimativa(adp.ADJUSTMENT_STATE_PROVISIONAL), 1800.0).to_dict()
    reli = ee.tdee_result_from_stored(novo).adaptive
    assert reli.adjustment_state == adp.ADJUSTMENT_STATE_PROVISIONAL and reli.provisional_activity_kcal == 700.0
    novo["adaptive"]["adjustment_state"] = ["x"]  # corrompido: vira None
    assert ee.tdee_result_from_stored(novo).adaptive.adjustment_state is None


def test_todo_estado_e_nota_tem_rotulo_e_texto_corrigido():
    for estado in (adp.ADJUSTMENT_STATE_PROVISIONAL, adp.ADJUSTMENT_STATE_CONFIRMED, adp.ADJUSTMENT_STATE_NO_DATA):
        assert lb.ADJUSTMENT_STATE_LABELS[estado]
    for nota in (ee.BREAKDOWN_NOTE_ADAPTIVE_ADJUSTMENT_PROVISIONAL, ee.BREAKDOWN_NOTE_ADAPTIVE_ADJUSTMENT_NO_DATA):
        assert lb.TDEE_BREAKDOWN_NOTE_LABELS[nota]
    for texto in (lb.TDEE_BREAKDOWN_NOTE_LABELS[ee.BREAKDOWN_NOTE_ADAPTIVE_DAY_OPEN], lb.DATA_QUALITY_FLAG_LABELS[adp.FLAG_DAY_IN_PROGRESS]):
        assert "só entra quando o dia fechar" not in texto


def test_app_only_sem_kcal_e_sem_peso_fica_pulada_e_com_peso_entra():
    sem = ee.app_only_provisional([_sess(kcal=None)], weight_kg=None)
    assert (sem.sessions, sem.skipped_sessions, sem.kcal) == (0, 1, 0.0)
    com = ee.app_only_provisional([_sess(kcal=None)], weight_kg=80)
    assert (com.sessions, com.skipped_sessions) == (1, 0)
    assert ee.app_only_provisional([_sess(kcal=None, linked=True)]).skipped_sessions == 0
