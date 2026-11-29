"""#355: tolerancia da faixa da Meta de Ativacao (min x 0,97; max x 1,03)."""

from __future__ import annotations

import pytest

from app.intelligence.volume_service import (
    DASHBOARD_FALLBACK_MAX_SETS,
    DASHBOARD_FALLBACK_MIN_SETS,
    DASHBOARD_FALLBACK_TARGET_SETS,
    assess_activation_against_target,
    classify_weekly_volume_status,
    effective_activation_range,
)
from app.periodization.activation_projection import (
    ActivationProjectionInputs,
    activation_target_warnings,
    project_activation,
)


def _status(actual: float, lo: float = 16, target: float = 18, hi: float = 20) -> str:
    return classify_weekly_volume_status(actual, lo, target, hi)


def test_faixa_efetiva_sem_arredondar_e_none_passa():
    assert effective_activation_range(16, 20) == (15.52, 20.6)  # limites exatos sem ruido de float
    assert effective_activation_range(None, 20) == (None, 20.6)
    assert effective_activation_range(16, None) == (15.52, None)


@pytest.mark.parametrize(
    "actual,expected",
    [
        (15.9, "BETWEEN_MIN_TARGET"),
        (15.52, "BETWEEN_MIN_TARGET"),  # limite exato pertence a faixa
        (15.51, "BELOW_MIN"),
        (20.6, "BETWEEN_TARGET_MAX"),  # limite exato pertence a faixa
        (20.61, "ABOVE_MAX"),
    ],
)
def test_faixa_16_20(actual, expected):
    assert _status(actual) == expected


@pytest.mark.parametrize("target", [20, 19.8])
def test_alvo_colado_no_maximo_borda_vence_tolerancia_do_alvo(target):
    assert _status(20.6, 16, target, 20) != "ABOVE_MAX"
    assert _status(20.7, 16, target, 20) == "ABOVE_MAX"


def test_alvo_igual_ao_minimo_borda_vence_tolerancia_do_alvo():
    assert _status(15.52, 16, 16, 20) != "BELOW_MIN"
    assert _status(15.51, 16, 16, 20) == "BELOW_MIN"


def test_sem_maximo_configurado_teto_derivado_nao_vira_above_max():
    # Sem maximo, o teto vira o alvo: 4% acima do alvo segue ON_TARGET (comportamento anterior).
    target = {"sets_count": 20, "min_weekly_sets": 16, "target_source": "training_type"}
    out = assess_activation_against_target(20.8, target)
    assert out["status"] == "ON_TARGET"
    assert out["max_sets"] is None and out["effective_max_sets"] is None  # sem limite com margem a exibir
    assert assess_activation_against_target(21.01, target)["status"] == "ABOVE_MAX"  # acima de alvo + 5%, como antes
    # Maximo configurado abaixo do alvo e ignorado do mesmo modo (max_sets e effective_max_sets saem None juntos).
    menor = assess_activation_against_target(20.8, {**target, "max_weekly_sets": 18})
    assert menor["status"] == "ON_TARGET"
    assert menor["max_sets"] is None and menor["effective_max_sets"] is None
    # Com maximo = alvo configurado, a borda vence.
    com_max = {**target, "max_weekly_sets": 20}
    assert assess_activation_against_target(20.7, com_max)["status"] == "ABOVE_MAX"
    assert assess_activation_against_target(20.5, com_max)["effective_max_sets"] == 20.6


def test_max_is_limit_false_com_maximo_igual_ao_alvo():
    # Entre max x 1,03 (20,6) e alvo x 1,05 (21): o padrao True e ABOVE_MAX; False segue ON_TARGET.
    assert classify_weekly_volume_status(20.8, 16, 20, 20) == "ABOVE_MAX"
    assert classify_weekly_volume_status(20.8, 16, 20, 20, max_is_limit=False) == "ON_TARGET"


def test_arredondamento_visual_nao_muda_status():
    # 15,516 aparece como 15,52 (dentro) mas e < 15,52 e portanto abaixo; 15,524 idem ao contrario.
    assert _status(15.516) == "BELOW_MIN"
    assert _status(15.524) == "BETWEEN_MIN_TARGET"
    assert _status(20.604) == "ABOVE_MAX"
    assert _status(20.596) == "BETWEEN_TARGET_MAX"


def test_outra_faixa_8_12():
    assert _status(7.76, 8, 10, 12) == "BETWEEN_MIN_TARGET"
    assert _status(7.759, 8, 10, 12) == "BELOW_MIN"
    assert _status(12.36, 8, 10, 12) == "BETWEEN_TARGET_MAX"
    assert _status(12.361, 8, 10, 12) == "ABOVE_MAX"


def test_fallback_generico():
    args = (DASHBOARD_FALLBACK_MIN_SETS, DASHBOARD_FALLBACK_TARGET_SETS, DASHBOARD_FALLBACK_MAX_SETS)  # 6/9/27
    assert classify_weekly_volume_status(5.82, *args) == "BETWEEN_MIN_TARGET"
    assert classify_weekly_volume_status(5.81, *args) == "BELOW_MIN"
    assert classify_weekly_volume_status(27.81, *args) == "BETWEEN_TARGET_MAX"
    assert classify_weekly_volume_status(27.82, *args) == "ABOVE_MAX"


def test_assessment_sem_meta_usa_fallback():
    out = assess_activation_against_target(5.0, None)
    assert out["target_sets"] is None and out["max_sets"] is None and out["effective_max_sets"] is None
    assert "effective_min_sets" not in out


def test_assessment_tipo_de_treino_traz_faixa_efetiva():
    target = {"sets_count": 18, "min_weekly_sets": 16, "max_weekly_sets": 20, "target_source": "training_type"}
    out = assess_activation_against_target(20.6, target)
    assert out["status"] == "BETWEEN_TARGET_MAX" and out["status_domain"] == "weeklyVolume"
    assert (out["min_sets"], out["effective_min_sets"]) == (16, 15.52)
    assert (out["max_sets"], out["effective_max_sets"]) == (20, 20.6)
    assert assess_activation_against_target(20.61, target)["status"] == "ABOVE_MAX"
    assert assess_activation_against_target(15.51, target)["status"] == "BELOW_MIN"


def test_assessment_slot_sem_minimo_e_teto_do_slot():
    target = {"sets_count": 10, "max_weekly_sets": 12, "target_source": "template_slot"}
    inside = assess_activation_against_target(12.36, target)
    assert inside["status"] != "ABOVE_MAX" and inside["status_domain"] == "plannedVolume"
    assert inside["effective_max_sets"] == 12.36 and "min_sets" not in inside
    over = assess_activation_against_target(12.361, target)
    assert over["status"] == "ABOVE_MAX" and over["status_domain"] == "weeklyVolume"
    sem_teto = assess_activation_against_target(30, {"sets_count": 10, "target_source": "template_slot"})
    assert sem_teto["effective_max_sets"] is None and sem_teto["status_domain"] == "plannedVolume"


def test_projecao_warnings_trazem_faixa_efetiva():
    def run(total):
        inputs = ActivationProjectionInputs(
            preview_days=({"groups": [{"muscle_group": "Peito", "total_equivalent": total}]},),
            window_days=7,
            targets={1: {"min": 16, "max": 20}},
            muscle_group_names={1: "Peito"},
        )
        return activation_target_warnings(project_activation(inputs))

    assert run(15.52) == [] and run(20.6) == []
    low = run(15.4)[0]
    assert (low["code"], low["min"], low["effective_min"]) == ("ACTIVATION_BELOW_MIN", 16.0, 15.52)
    high = run(20.7)[0]
    assert (high["code"], high["max"], high["effective_max"]) == ("ACTIVATION_ABOVE_MAX", 20.0, 20.6)


def _projecao(total, lo=16, hi=20):
    inputs = ActivationProjectionInputs(
        preview_days=({"groups": [{"muscle_group": "Peito", "total_equivalent": total}]},),
        window_days=7,
        targets={1: {"min": lo, "max": hi}},
        muscle_group_names={1: "Peito"},
    )
    return project_activation(inputs)[0]


@pytest.mark.parametrize("total,status,mostrado", [(15.516, "BELOW_MIN", 15.52), (20.604, "ABOVE_MAX", 20.6)])
def test_projecao_classifica_valor_bruto_e_payload_arredondado(total, status, mostrado):
    row = _projecao(total)
    assert row.status == status
    assert row.projected == mostrado  # o arredondado sai no payload; nao decide o status


def test_ciclo_classifica_planejado_bruto_e_payload_arredondado(monkeypatch):
    from types import SimpleNamespace

    from app import analytics
    from tests.unit.test_dashboard_ciclo_um_slot_por_dia import _patch_cycle_endpoint, _slots

    def run(valor):
        _patch_cycle_endpoint(monkeypatch, _slots(3), targets={10: {"min": 16, "target": 18, "max": 20}})
        monkeypatch.setattr(
            "app.intelligence.methodology_volume.weekly_normalization", lambda slots, plan: {10: valor}
        )
        corpo = analytics.dashboard_cycle(identity=SimpleNamespace(user_id=1))
        return next(c for c in corpo["coverage"] if c["muscle_group_id"] == 10)

    baixo = run(15.516)
    assert baixo["planned_weekly_sets"] == 15.52 and baixo["status"] == "BELOW_MIN"
    alto = run(20.604)
    assert alto["planned_weekly_sets"] == 20.6 and alto["status"] == "ABOVE_MAX"


def test_ruido_de_ponto_flutuante_no_realizado_nao_vira_above_max():
    ruidoso = 0.0
    for _ in range(206):  # soma ingenua: 20.600000000000023 em float (sum() compensa e esconde)
        ruidoso += 0.1
    assert ruidoso > 20.6
    assert _status(ruidoso) != "ABOVE_MAX"
    assert _status(20.604) == "ABOVE_MAX" and _status(15.516) == "BELOW_MIN"
    # teto do slot (sem tipo de treino): mesma tolerancia
    slot = {"sets_count": 10, "max_weekly_sets": 20, "target_source": "template_slot"}
    assert assess_activation_against_target(ruidoso, slot)["status"] != "ABOVE_MAX"
    assert assess_activation_against_target(20.604, slot)["status"] == "ABOVE_MAX"


def test_projecao_faixa_efetiva_calculada_sobre_brutos():
    inputs = ActivationProjectionInputs(
        preview_days=({"groups": [{"muscle_group": "Peito", "total_equivalent": 18}]},),
        window_days=7,
        targets={1: {"min": 16.015, "max": 20}},
        muscle_group_names={1: "Peito"},
    )
    row = project_activation(inputs)[0]
    assert (row.effective_minimum, row.effective_maximum) == (15.53, 20.6)  # bruto 15,53455; sobre o arredondado (16,02) daria 15,54


def test_faixa_efetiva_da_avaliacao_exibida_com_round_half_up(monkeypatch):
    # Empates reais: round(72.645, 2) == 72.64 e round(1.005, 2) == 1.0 (round_half_up: 72.65 e 1.01).
    from app.intelligence import volume_service

    monkeypatch.setattr(volume_service, "effective_activation_range", lambda lo, hi: (72.645, 1.005))
    a = assess_activation_against_target(
        18, {"sets_count": 18, "min_weekly_sets": 16, "max_weekly_sets": 20, "target_source": "training_type"}
    )
    assert (a["effective_min_sets"], a["effective_max_sets"]) == (72.65, 1.01)
