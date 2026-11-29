"""#356 fase A: validacao pura das alternativas da posicao (sem banco)."""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from app.models import WorkoutPlanTemplateIn
from app.workout_plan_templates import _validate_template_payload


def item(**extra):
    return {
        "item_order": 1, "item_kind": "equipment", "muscle_group_id": 1,
        "equipment_id": 5, "mapping_id": 100, "sets_count": 3, **extra,
    }


def modelo(items, volume_mode="equipment_series"):
    return WorkoutPlanTemplateIn(
        name="M", volume_mode=volume_mode, slots=[{"sequence": 1, "name": "S1", "items": items}]
    )


def recusa(model, trecho):
    with pytest.raises(HTTPException) as exc:
        _validate_template_payload(model)
    assert exc.value.status_code == 422
    assert trecho in exc.value.detail
    assert "S1" in exc.value.detail


@pytest.mark.parametrize("n", [0, 1, 2])
def test_aceita_zero_uma_e_duas_alternativas(n):
    alts = [{"mapping_id": 200 + i, "equipment_id": 6} for i in range(n)]
    _validate_template_payload(modelo([item(alternatives=alts)]))


def test_payload_sem_alternatives_continua_valido():
    _validate_template_payload(modelo([item()]))


def test_recusa_em_modelo_percent_budget():
    m = modelo(
        [{"item_order": 1, "item_kind": "muscle_group", "muscle_group_id": 1,
          "alternatives": [{"mapping_id": 2, "equipment_id": 3}]}],
        "percent_budget",
    )
    recusa(m, "alternativas só são permitidas")


def test_recusa_em_cardio():
    m = modelo(
        [{"item_order": 1, "item_kind": "cardio", "cardio_duration_minutes": 20,
          "alternatives": [{"mapping_id": 2, "equipment_id": 3}]}]
    )
    recusa(m, "alternativas só são permitidas")


def test_recusa_em_item_o_motor_escolhe():
    recusa(
        modelo([item(mapping_id=None, equipment_id=None, alternatives=[{"mapping_id": 2, "equipment_id": 3}])]),
        "motor escolhe",
    )


def test_recusa_par_repetido_entre_alternativas():
    alt = {"mapping_id": 200, "equipment_id": 6}
    recusa(modelo([item(alternatives=[alt, dict(alt)])]), "distintos")


def test_recusa_par_igual_a_opcao_1():
    recusa(modelo([item(alternatives=[{"mapping_id": 100, "equipment_id": 5}])]), "distintos")


def test_mesmo_exercicio_em_outro_equipamento_e_distinto():
    _validate_template_payload(modelo([item(alternatives=[{"mapping_id": 100, "equipment_id": 6}])]))


def test_limite_do_modelo_de_entrada_e_o_do_dono():
    from app.generation.alternative_rotation import MAX_OPTIONS
    from app.models import WorkoutPlanTemplateSlotItemIn

    metadata = WorkoutPlanTemplateSlotItemIn.model_fields["alternatives"].metadata
    assert [m.max_length for m in metadata if hasattr(m, "max_length")] == [MAX_OPTIONS - 1]


def test_modelo_recusa_alternativas_alem_do_limite_do_dono():
    from pydantic import ValidationError

    from app.generation.alternative_rotation import MAX_OPTIONS

    alts = [{"mapping_id": 200 + i, "equipment_id": 6} for i in range(MAX_OPTIONS)]
    with pytest.raises(ValidationError):
        modelo([item(alternatives=alts)])
