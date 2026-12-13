"""#508 golden: a saida de HIPERTROFIA gravada na base ANTES do motor de forca.

Prova que o armazenamento do Modelo (`template_versions`, `workout_plan_templates`,
`models`) e a guarda de `plan_generation_core` nao mudam nada para hipertrofia.
NAO regravar: se falhar, o codigo novo mudou a hipertrofia.
"""

from __future__ import annotations

import json

import pytest

from app import template_versions as tv
from app.models import WorkoutPlanTemplateIn
from tests.unit.test_mode_b_alternativas import ALTS, BARRA, DIRETA, SUPINO, _gerar

ESPERADO_PAYLOAD = r'''{
 "description": null,
 "generation_log_id": null,
 "grid_cols": 2,
 "grid_rows": 1,
 "is_active": true,
 "name": "Golden hipertrofia",
 "slots": [
  {
   "items": [
    {
     "advanced_technique": "fst7",
     "advanced_technique_applications": 7,
     "advanced_technique_duration_seconds": 30,
     "alternatives": [],
     "cardio_cooldown_minutes": null,
     "cardio_duration_minutes": null,
     "cardio_mode": null,
     "cardio_target_zone": null,
     "cardio_warmup_minutes": null,
     "duration_seconds_target": null,
     "equipment_id": 2,
     "feeler_set_reps": null,
     "feeler_set_rest_seconds": null,
     "feeler_set_sets_count": null,
     "hiit_high_seconds": null,
     "hiit_high_zone": null,
     "hiit_low_seconds": null,
     "hiit_low_zone": null,
     "hiit_rounds": null,
     "item_kind": "equipment",
     "item_order": 1,
     "mapping_id": 20,
     "measure": null,
     "muscle_group_id": 5,
     "peak_contraction_seconds": null,
     "prioritize": false,
     "priority_max_pct": null,
     "priority_min_pct": null,
     "reps_target": "6-10",
     "rest_seconds": 120,
     "rpe_target": "8",
     "rpe_targets_by_set": null,
     "sets_count": 4,
     "time_window_seconds": null,
     "training_goal": null,
     "warmup_reps": null,
     "warmup_rest_seconds": null,
     "warmup_sets_count": null
    },
    {
     "advanced_technique": null,
     "advanced_technique_applications": null,
     "advanced_technique_duration_seconds": null,
     "alternatives": [
      {
       "equipment_id": 1,
       "mapping_id": 11
      },
      {
       "equipment_id": 3,
       "mapping_id": 12
      }
     ],
     "cardio_cooldown_minutes": null,
     "cardio_duration_minutes": null,
     "cardio_mode": null,
     "cardio_target_zone": null,
     "cardio_warmup_minutes": null,
     "duration_seconds_target": null,
     "equipment_id": 2,
     "feeler_set_reps": 8,
     "feeler_set_rest_seconds": 60,
     "feeler_set_sets_count": 1,
     "hiit_high_seconds": null,
     "hiit_high_zone": null,
     "hiit_low_seconds": null,
     "hiit_low_zone": null,
     "hiit_rounds": null,
     "item_kind": "equipment",
     "item_order": 2,
     "mapping_id": 10,
     "measure": null,
     "muscle_group_id": 5,
     "peak_contraction_seconds": null,
     "prioritize": false,
     "priority_max_pct": null,
     "priority_min_pct": null,
     "reps_target": "8-12",
     "rest_seconds": null,
     "rpe_target": "8",
     "rpe_targets_by_set": null,
     "sets_count": 3,
     "time_window_seconds": null,
     "training_goal": null,
     "warmup_reps": 12,
     "warmup_rest_seconds": 45,
     "warmup_sets_count": 2
    }
   ],
   "name": "A",
   "priority_max_pct": null,
   "priority_min_pct": null,
   "sequence": 1,
   "slot_type": "normal",
   "weekday": null
  },
  {
   "items": [
    {
     "advanced_technique": null,
     "advanced_technique_applications": null,
     "advanced_technique_duration_seconds": null,
     "alternatives": [],
     "cardio_cooldown_minutes": null,
     "cardio_duration_minutes": null,
     "cardio_mode": null,
     "cardio_target_zone": null,
     "cardio_warmup_minutes": null,
     "duration_seconds_target": null,
     "equipment_id": 2,
     "feeler_set_reps": null,
     "feeler_set_rest_seconds": null,
     "feeler_set_sets_count": null,
     "hiit_high_seconds": null,
     "hiit_high_zone": null,
     "hiit_low_seconds": null,
     "hiit_low_zone": null,
     "hiit_rounds": null,
     "item_kind": "equipment",
     "item_order": 1,
     "mapping_id": 10,
     "measure": null,
     "muscle_group_id": 5,
     "peak_contraction_seconds": null,
     "prioritize": false,
     "priority_max_pct": null,
     "priority_min_pct": null,
     "reps_target": "8-12",
     "rest_seconds": null,
     "rpe_target": "8",
     "rpe_targets_by_set": null,
     "sets_count": 3,
     "time_window_seconds": null,
     "training_goal": null,
     "warmup_reps": null,
     "warmup_rest_seconds": null,
     "warmup_sets_count": null
    }
   ],
   "name": "B",
   "priority_max_pct": null,
   "priority_min_pct": null,
   "sequence": 2,
   "slot_type": "normal",
   "weekday": null
  }
 ],
 "template_type": null,
 "training_goal": null,
 "training_type_id": null,
 "volume_counting_mode": null,
 "volume_mode": "equipment_series"
}'''
ESPERADO_CANONICO = r'''{
 "header": [
  null,
  "equipment_series",
  "full_body",
  1,
  2,
  "primary_only"
 ],
 "item": [
  [
   1,
   "equipment",
   5,
   20,
   2,
   4,
   null,
   "6-10",
   "8",
   false,
   null,
   null,
   null,
   "fst7",
   7,
   30,
   null,
   null,
   null,
   null,
   null,
   null,
   120,
   "reps",
   null,
   null
  ],
  [
   2,
   "equipment",
   5,
   10,
   2,
   3,
   null,
   "8-12",
   "8",
   false,
   null,
   null,
   null,
   null,
   null,
   null,
   2,
   12,
   45,
   1,
   8,
   60,
   null,
   "reps",
   null,
   null,
   [
    "alternatives",
    [
     [
      11,
      1
     ],
     [
      12,
      3
     ]
    ]
   ]
  ],
  [
   1,
   "equipment",
   5,
   10,
   2,
   3,
   null,
   "8-12",
   "8",
   false,
   null,
   null,
   null,
   null,
   null,
   null,
   null,
   null,
   null,
   null,
   null,
   null,
   null,
   "reps",
   null,
   null
  ]
 ],
 "slots": [
  [
   1,
   "A",
   null,
   "normal",
   null,
   null,
   [
    [
     1,
     "equipment",
     5,
     20,
     2,
     4,
     null,
     "6-10",
     "8",
     false,
     null,
     null,
     null,
     "fst7",
     7,
     30,
     null,
     null,
     null,
     null,
     null,
     null,
     120,
     "reps",
     null,
     null
    ],
    [
     2,
     "equipment",
     5,
     10,
     2,
     3,
     null,
     "8-12",
     "8",
     false,
     null,
     null,
     null,
     null,
     null,
     null,
     2,
     12,
     45,
     1,
     8,
     60,
     null,
     "reps",
     null,
     null,
     [
      "alternatives",
      [
       [
        11,
        1
       ],
       [
        12,
        3
       ]
      ]
     ]
    ]
   ]
  ],
  [
   2,
   "B",
   null,
   "normal",
   null,
   null,
   [
    [
     1,
     "equipment",
     5,
     10,
     2,
     3,
     null,
     "8-12",
     "8",
     false,
     null,
     null,
     null,
     null,
     null,
     null,
     null,
     null,
     null,
     null,
     null,
     null,
     null,
     "reps",
     null,
     null
    ]
   ]
  ]
 ]
}'''
ESPERADO_RASCUNHO_SHA256 = "2ae65e579a261ef827ff37751c4a2a69efb8c00f60b66165def4a7f07609dceb"
ESPERADO_RASCUNHO = r'''{
 "adjusted_due_to_catalog_mismatch": [],
 "cardio_minutes": null,
 "cardio_prescriptions": [],
 "excluded_due_to_duplicate": [],
 "excluded_due_to_no_equipment": [],
 "excluded_due_to_recovery": [],
 "exercises": [
  {
   "advanced_technique": "fst7",
   "advanced_technique_applications": 7,
   "advanced_technique_duration_seconds": 30,
   "amazfit_name": null,
   "duration_seconds_target": null,
   "equipment_id": 2,
   "equipment_name": "eq 2",
   "exercise_name": "Supino",
   "feeler_set_reps": null,
   "feeler_set_rest_seconds": null,
   "feeler_set_sets_count": null,
   "load_target": null,
   "mapping_id": 20,
   "measure": "reps",
   "muscle_group_id": 5,
   "muscle_primary": null,
   "muscle_secondary": null,
   "notes": "",
   "peak_contraction_seconds": null,
   "preferred_equipment_id": 1002,
   "progression": null,
   "progression_note": null,
   "recovery_status": "READY",
   "reps_target": "6-10",
   "requires_user_choice": false,
   "rest_seconds": 120,
   "rpe_target": "8",
   "sequence": 1,
   "sets_count": 4,
   "substitution_options": [],
   "suggested_load_kg": null,
   "suggested_reps": null,
   "time_window_seconds": null,
   "training_goal": "hypertrophy",
   "warmup": false,
   "warmup_reps": null,
   "warmup_rest_seconds": null,
   "warmup_sets_count": null
  },
  {
   "advanced_technique": null,
   "advanced_technique_applications": null,
   "advanced_technique_duration_seconds": null,
   "amazfit_name": null,
   "duration_seconds_target": null,
   "equipment_id": 1,
   "equipment_name": "eq 1",
   "exercise_name": "Rosca Scott",
   "feeler_set_reps": 8,
   "feeler_set_rest_seconds": 60,
   "feeler_set_sets_count": 1,
   "load_target": null,
   "mapping_id": 11,
   "measure": "reps",
   "muscle_group_id": 5,
   "muscle_primary": null,
   "muscle_secondary": null,
   "notes": "",
   "peak_contraction_seconds": null,
   "preferred_equipment_id": 1001,
   "progression": null,
   "progression_note": null,
   "recovery_status": "READY",
   "reps_target": "8-12",
   "requires_user_choice": false,
   "rest_seconds": 75,
   "rpe_target": "8",
   "sequence": 2,
   "sets_count": 3,
   "substitution_options": [],
   "suggested_load_kg": null,
   "suggested_reps": null,
   "time_window_seconds": null,
   "training_goal": "hypertrophy",
   "warmup": false,
   "warmup_reps": 12,
   "warmup_rest_seconds": 45,
   "warmup_sets_count": 2
  }
 ],
 "generation_summary": "Ficha gerada pelo motor determinístico do modo 'equipment_series' a partir do modelo 'T', slot 'A'. Grupo, exercício, equipamento, séries, descanso, técnica, aquecimento, ajuste e pico vêm do modelo (séries com a dose reduzida da recuperação aplicada aos grupos em REDUCED_DOSE); repetições e carga vêm da progressão v2; o RPE do modelo é intenção e passa pelo teto de segurança. Sem IA.",
 "goal": null,
 "gym_id": null,
 "gym_name": null,
 "insufficient_target_volume_groups": [],
 "is_rest_day": false,
 "name": "T — A",
 "plan_date": "2026-11-04",
 "plan_type": "full_body",
 "raw_payload": {
  "engine_version": "mode-b-deterministic-v1",
  "generation_audit": {
   "alternative_rotations": [
    {
     "chosen": {
      "equipment_id": 1,
      "mapping_id": 11
     },
     "chosen_option": 2,
     "kind": "ALTERNATIVE_ROTATION",
     "options_count": 3,
     "predicted": {
      "equipment_id": 1,
      "mapping_id": 11
     },
     "predicted_option": 2,
     "reason": "WEEKLY_ROTATION",
     "rotation_week": 2,
     "sequence": 2
    }
   ],
   "engine_version": "mode-b-deterministic-v1",
   "fallbacks": [],
   "llm_used": false,
   "reduced_dose": null,
   "rotation": {
    "cycle": 2,
    "source": "auto",
    "week": 2
   },
   "safety_clamps": [],
   "slot_sequence": 1,
   "substitutions": [],
   "template_id": 3,
   "volume_mode": "equipment_series"
  },
  "repair_log": [],
  "slot_id": 7,
  "slot_sequence": 1,
  "template_id": 3,
  "used_ai": false,
  "volume_planning": {
   "entries": [],
   "warnings": [
    "Academia não informada: a validação de equipamento contra o catálogo não foi realizada; os itens do modelo foram usados exatamente como configurados."
   ]
  }
 },
 "reduced_dose_groups": [],
 "template_id": 3,
 "template_slot_id": 7,
 "template_slot_sequence": 1,
 "template_slot_targets": [
  {
   "effective_max_sets": null,
   "muscle_group_id": 5,
   "muscle_group_name": null,
   "sets_count": 0.0
  }
 ],
 "template_version_id": null
}'''


def _payload() -> dict:
    return {
        "name": "Golden hipertrofia",
        "volume_mode": "equipment_series",
        "grid_rows": 1,
        "grid_cols": 2,
        "slots": [
            {
                "sequence": 1,
                "name": "A",
                "items": [
                    {
                        "item_order": 1, "item_kind": "equipment", "muscle_group_id": 5,
                        "mapping_id": SUPINO, "equipment_id": BARRA, "sets_count": 4,
                        "reps_target": "6-10", "rpe_target": "8", "rest_seconds": 120,
                        "advanced_technique": "fst7", "advanced_technique_applications": 7,
                        "advanced_technique_duration_seconds": 30,
                    },
                    {
                        "item_order": 2, "item_kind": "equipment", "muscle_group_id": 5,
                        "mapping_id": DIRETA, "equipment_id": BARRA, "sets_count": 3,
                        "reps_target": "8-12", "rpe_target": "8",
                        "warmup_sets_count": 2, "warmup_reps": 12, "warmup_rest_seconds": 45,
                        "feeler_set_sets_count": 1, "feeler_set_reps": 8, "feeler_set_rest_seconds": 60,
                        "alternatives": ALTS,
                    },
                ],
            },
            {
                "sequence": 2,
                "name": "B",
                "items": [
                    {
                        "item_order": 1, "item_kind": "equipment", "muscle_group_id": 5,
                        "mapping_id": DIRETA, "equipment_id": BARRA, "sets_count": 3,
                        "reps_target": "8-12", "rpe_target": "8",
                    }
                ],
            },
        ],
    }


def _dump(obj) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str, indent=1)


def _canonico(dump: dict) -> dict:
    return {
        "header": tv.canonical_header(dump),
        "slots": tv.canonical_slots(dump["slots"]),
        "item": [tv._canonical_item(i) for s in dump["slots"] for i in s["items"]],
    }


def _rascunho(monkeypatch) -> str:
    dump = WorkoutPlanTemplateIn(**_payload()).model_dump()
    slot = dump["slots"][0]
    draft, _, _ = _gerar(
        monkeypatch, slot["items"], ciclo=2,
        template={"id": 3, "name": "T", "slots": dump["slots"]},
    )
    return _dump(draft)


def test_golden_payload_do_modelo():
    assert _dump(WorkoutPlanTemplateIn(**_payload()).model_dump()) == ESPERADO_PAYLOAD


def test_golden_forma_canonica():
    dump = WorkoutPlanTemplateIn(**_payload()).model_dump()
    assert _dump(_canonico(dump)) == ESPERADO_CANONICO


def test_golden_rascunho_modo_b(monkeypatch):
    import hashlib

    saida = _rascunho(monkeypatch)
    assert hashlib.sha256(saida.encode()).hexdigest() == ESPERADO_RASCUNHO_SHA256
    assert saida == ESPERADO_RASCUNHO
