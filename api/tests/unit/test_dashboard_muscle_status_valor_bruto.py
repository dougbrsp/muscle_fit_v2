"""#355: o status do dashboard de musculos classifica pelo valor BRUTO."""
import pytest

from app import analytics
from app.intelligence.dashboard.coercion import round_half_up
from app.intelligence.volume_service import VolumeService, effective_activation_range
from app import training_types


def _items(monkeypatch, row):
    monkeypatch.setattr(VolumeService, "get_muscle_group_overview", lambda self, days, limit, user_id=None: [dict(row)])
    monkeypatch.setattr(training_types, "resolve_active_training_type_for_user", lambda uid: 1)
    monkeypatch.setattr(
        training_types, "get_training_type_muscle_group_targets", lambda tid: {5: {"min": 16.0, "target": 18.0, "max": 20.0}}
    )
    return analytics._build_muscle_status_items(1, 14, None)["items"]


@pytest.mark.parametrize(
    ("raw", "shown", "weekly_shown", "status"),
    [
        (41.208, 41.21, 20.61, "ABOVE_MAX"),  # 20,604/sem, exibido 20.6
        (31.032, 31.03, 15.52, "BELOW_MIN"),  # 15,516/sem, exibido 15.52
    ],
)
def test_classifica_pelo_bruto_e_exibe_arredondado(monkeypatch, raw, shown, weekly_shown, status):
    (item,) = _items(monkeypatch, {"muscle_group_id": 5, "muscle_group": "X", "stimulus_equivalent_sets": shown, "stimulus_equivalent_sets_raw": raw})
    assert item["status"] == status
    assert item["actual_effective_sets"] == weekly_shown
    assert item["actual_effective_sets_in_window"] == shown


def test_sem_chave_bruta_classifica_pelo_arredondado(monkeypatch):
    (item,) = _items(monkeypatch, {"muscle_group_id": 5, "muscle_group": "X", "stimulus_equivalent_sets": 41.21})
    assert item["status"] == "ABOVE_MAX"
    assert item["actual_effective_sets"] == 20.61


def test_faixa_efetiva_usa_round_half_up(monkeypatch):
    low, high = effective_activation_range(16.0, 20.0)
    assert analytics._effective_range_out(16.0, 20.0) == (round_half_up(low), round_half_up(high))
    monkeypatch.setattr("app.intelligence.volume_service.effective_activation_range", lambda a, b: (72.645, 1.005))
    assert analytics._effective_range_out(1, 2) == (72.65, 1.01)
