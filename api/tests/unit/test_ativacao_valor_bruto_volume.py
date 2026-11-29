"""#355/#362: a Meta de Ativacao classifica o valor BRUTO; o arredondado e so de exibicao."""
from __future__ import annotations

from app.intelligence import volume_service as vs
from app.intelligence.volume_service import (
    VolumeService,
    assess_activation_rows,
    classify_weekly_volume_status,
    effective_activation_range,
)

TARGET = {"min": 16.0, "target": 18.0, "max": 20.0}  # faixa efetiva 15.52 - 20.6


def _breakdown(monkeypatch, row):
    from app import training_types

    monkeypatch.setattr(training_types, "resolve_active_training_type_for_user", lambda u: 7)
    monkeypatch.setattr(training_types, "get_training_type_muscle_group_targets", lambda t: {3: TARGET})
    service = VolumeService()
    service.get_muscle_group_overview = lambda days, limit, user_id=None: [dict(row)]
    (item,) = service.get_volume_breakdown(days=7, user_id=1)["items"]
    return item


def _row(**kw):
    return {"muscle_group": "Peitoral", "muscle_group_id": 3, "sets_count": 10, **kw}


def test_breakdown_classifica_pelo_bruto_acima(monkeypatch):
    item = _breakdown(monkeypatch, _row(stimulus_equivalent_sets=20.6, stimulus_equivalent_sets_raw=20.604))
    assert item["stimulus_equivalent_sets"] == 20.6
    assert item["volume_status"] == "excesso"
    assert item["effective_min_weekly_sets"] == 15.52 and item["effective_max_weekly_sets"] == 20.6


def test_breakdown_classifica_pelo_bruto_abaixo(monkeypatch):
    item = _breakdown(monkeypatch, _row(stimulus_equivalent_sets=15.52, stimulus_equivalent_sets_raw=15.516))
    assert item["stimulus_equivalent_sets"] == 15.52
    assert item["volume_status"] == "subtreino"


def test_breakdown_fallback_sem_chave_bruta(monkeypatch):
    assert _breakdown(monkeypatch, _row(stimulus_equivalent_sets=20.6))["volume_status"] == "ideal"
    assert _breakdown(monkeypatch, _row(stimulus_equivalent_sets=15.52))["volume_status"] == "ideal"
    assert _breakdown(monkeypatch, _row(stimulus_equivalent_sets=21.0))["volume_status"] == "excesso"


def test_ativacao_por_atividade_usa_bruto_e_fallback():
    lo, hi = effective_activation_range(vs.DASHBOARD_FALLBACK_MIN_SETS, vs.DASHBOARD_FALLBACK_MAX_SETS)
    below = {"muscle_group": "X", "total_equivalent": round(lo, 2), "total_equivalent_raw": lo - 0.004}
    old = {"muscle_group": "X", "total_equivalent": round(lo, 2)}
    out = assess_activation_rows([below, old], [])
    # o bruto abaixo do limite classifica diferente do arredondado (mesmo valor exibido)
    assert out[0]["assessment"]["status"] == classify_weekly_volume_status(
        lo - 0.004, vs.DASHBOARD_FALLBACK_MIN_SETS, vs.DASHBOARD_FALLBACK_TARGET_SETS, vs.DASHBOARD_FALLBACK_MAX_SETS
    )
    assert out[0]["assessment"]["status"] != out[1]["assessment"]["status"]
    assert out[1]["total_equivalent"] == out[0]["total_equivalent"]


def test_overview_cache_nao_e_contaminado():
    service = VolumeService()
    cached = [{"muscle_group_id": 3, "stimulus_equivalent_sets": 10.0, "stimulus_equivalent_sets_raw": 10.001}]
    service._overview_cache[(7, 1, None)] = cached
    a = service.get_muscle_group_overview(days=7, user_id=1)
    a[0]["weekly_equivalent_sets"] = 99
    a[0]["stimulus_equivalent_sets_raw"] = 0
    b = service.get_muscle_group_overview(days=7, user_id=1)
    assert b == cached and "weekly_equivalent_sets" not in b[0]
