"""`include_raw` do preview de ativacao: `total_equivalent_raw` (soma SEM
arredondar) por grupo, opt-in. Padrao e rota publica: saida inalterada."""

from __future__ import annotations

import pytest

from app import workout_plan_templates as wpt
from app.intelligence.volume_service import VolumeService
from app.models import WorkoutPlanTemplateSlotIn

NAMES = {1: "Peitoral", 2: "Tríceps"}
CHAVES = {"muscle_group", "primary_equivalent", "secondary_equivalent", "stabilizer_equivalent", "total_equivalent"}


def slot(items, sequence=1):
    return {"sequence": sequence, "name": "S", "slot_type": "normal", "items": items}


def eq_item():
    return {"item_order": 1, "item_kind": "equipment", "muscle_group_id": 1, "equipment_id": 5, "mapping_id": 100, "sets_count": 4}


@pytest.fixture(autouse=True)
def isolate_db(monkeypatch):
    monkeypatch.setattr(wpt, "_load_muscle_group_names", lambda ids: {i: NAMES[i] for i in ids if i in NAMES})
    monkeypatch.setattr(wpt, "_load_preview_contributions", lambda ids: {})

    def fake(self, exercises):
        return [
            {
                "muscle_group": "Peitoral",
                "primary_equivalent": 1.0,
                "secondary_equivalent": 0.0,
                "stabilizer_equivalent": 0.0,
                "total_equivalent": 1.0,
                "total_equivalent_raw": 1.004,
            }
        ]

    monkeypatch.setattr(VolumeService, "get_muscle_activation_for_exercises", fake)


def model(items):
    return WorkoutPlanTemplateSlotIn(**slot(items))


def test_padrao_nao_traz_o_campo_bruto():
    [row] = wpt._compute_slot_activation_equipment_series(model([eq_item()]))
    assert set(row) == CHAVES


def test_equipment_series_traz_bruto_diferente_do_arredondado():
    [row] = wpt._compute_slot_activation_equipment_series(model([eq_item()]), include_raw=True)
    assert row["total_equivalent"] == 1.0
    assert row["total_equivalent_raw"] == 1.004


def test_item_livre_soma_bruto_sem_arredondar_duas_vezes(monkeypatch):
    monkeypatch.setattr("app.intelligence.technique_volume.free_exercise_primary_sets", lambda item, catalog: 0.004)
    monkeypatch.setattr(wpt, "is_free_exercise_item", lambda item: item.item_kind == "free")
    livre = {"item_order": 2, "item_kind": "free", "muscle_group_id": 1, "sets_count": 3}
    [row] = wpt._compute_slot_activation_equipment_series(model([eq_item(), livre]), None, NAMES, include_raw=True)
    assert row["total_equivalent"] == 1.0  # round(round(1.0)+0.004, 2)
    assert row["total_equivalent_raw"] == pytest.approx(1.008)


def test_percent_budget_bruto_dos_itens_muscle_group_e_exercise():
    mg = {"item_order": 2, "item_kind": "muscle_group", "muscle_group_id": 1, "sets_count": 2}
    ex = {"item_order": 1, "item_kind": "exercise", "mapping_id": 100, "sets_count": 4}
    sl = model([ex, mg])
    [com] = wpt._compute_slot_activation(sl, NAMES, include_raw=True)
    [sem] = wpt._compute_slot_activation(sl, NAMES)
    assert set(sem) == CHAVES
    assert com["total_equivalent_raw"] == pytest.approx(3.004)
    assert {k: v for k, v in com.items() if k != "total_equivalent_raw"} == sem


def test_percent_budget_sem_bruto_na_linha_usa_o_total(monkeypatch):
    monkeypatch.setattr(
        VolumeService,
        "get_muscle_activation_for_exercises",
        lambda self, ex: [{"muscle_group": "Peitoral", "primary_equivalent": 3.0, "secondary_equivalent": 0.5, "stabilizer_equivalent": 0.0}],
    )
    ex = {"item_order": 1, "item_kind": "exercise", "mapping_id": 100, "sets_count": 3}
    [row] = wpt._compute_slot_activation(model([ex]), NAMES, include_raw=True)
    assert row["total_equivalent_raw"] == 3.5


@pytest.mark.parametrize("mode", ["percent_budget", "equipment_series"])
def test_preview_include_raw_so_pela_funcao_interna(mode):
    item = eq_item() if mode == "equipment_series" else {"item_order": 1, "item_kind": "exercise", "mapping_id": 100, "sets_count": 4}
    payload = wpt.WorkoutPlanTemplatePreviewIn(slots=[slot([item])], volume_mode=mode)
    publico = wpt.preview_activation(payload)
    interno = wpt.build_activation_preview(payload, include_raw=True)
    assert all(set(g) == CHAVES for d in publico["days"] for g in d["groups"])
    grupos = [g for d in interno["days"] for g in d["groups"]]
    assert grupos and all(g["total_equivalent_raw"] == 1.004 for g in grupos)
    assert wpt.build_activation_preview(payload) == publico
