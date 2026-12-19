"""Estruturas prontas do `set_plan` do editor do motor de forca (#508, entrega 3).

Dono dos numeros das estruturas (3 da decisao do usuario, 2026-12-14; onda 3/2/1 da
#508 E6, 2026-12-18); a tela so copia o plano para a tabela do item. Aquecimento fica fora. Cada estrutura e um
`set_plan` valido para `normalize_set_plan`.

Top set por RPE: a forma canonica exige carga em toda serie, entao a top set e a
PROPRIA ancora (100% da ancora, `TOP_SET_ANCHOR_PCT`) com RPE-alvo; o back-off e
85% dessa ancora. Serie "igual" usa o tipo neutro `work`.

Onda 3/2/1 (#508 E6): duas ondas de 3/2/1 reps em % do e1RM crescente, a 2a cerca de
2,5 p.p. mais pesada. Series do tipo `pyramid`: a ancora (`anchor_index`) e a de maior
carga (a ultima, 97,5%) sem ampliar a regra da ancora; o corte por recuperacao preserva-a.
"""

from __future__ import annotations

from typing import Any

from . import ENGINE_LABELS, ENGINE_STRENGTH_V1, TRAINING_ENGINES
from . import set_plan as sp

TOP_SET_ANCHOR_PCT = 100.0

STRAIGHT_SETS, STRAIGHT_PCT, STRAIGHT_REPS, STRAIGHT_RPE, STRAIGHT_REST = 5, 80.0, 5, 8.0, 180
TOP_REPS, TOP_RPE, TOP_REST = 3, 8.0, 180
BACK_OFF_SETS, BACK_OFF_PCT, BACK_OFF_REPS, BACK_OFF_REST = 3, 85.0, 5, 180
PYRAMID_STEPS = ((70.0, 8), (75.0, 6), (80.0, 5), (85.0, 3), (90.0, 2))  # (% do e1RM, reps)
PYRAMID_REST = 150
WAVE_321_REPS = (3, 2, 1)
WAVE_321_FIRST_PCTS = (85.0, 90.0, 95.0)  # % do e1RM da 1a onda
WAVE_321_STEP_PCT = 2.5  # 2a onda: +2,5 p.p. em cada degrau
WAVE_321_WAVES = 2
WAVE_321_REST = 180

CLUSTER_TEMPLATE = {"blocks": 5, "reps_per_block": 1, "intra_rest_seconds": 20}  # cluster novo no editor (E6)

WARMUP_PCT, WARMUP_REPS, WARMUP_REST = 50.0, 8, 60  # decisao do Tech Lead (revisavel): 50% do e1RM x 8, sem RPE


def _s(kind: str, pct: float, basis: str, reps: int, rest: int, rpe: float | None = None) -> dict[str, Any]:
    s: dict[str, Any] = {"type": kind, "load_pct": pct, "load_basis": basis, "reps_min": reps, "reps_max": reps}
    if rpe is not None:
        s["rpe"] = rpe
    s["rest_seconds"] = rest
    return s


STRUCTURES: dict[str, dict[str, Any]] = {
    "straight": {
        "label": "Séries iguais",
        "sets": [_s(sp.TYPE_WORK, STRAIGHT_PCT, sp.BASIS_E1RM, STRAIGHT_REPS, STRAIGHT_REST, STRAIGHT_RPE)]
        * STRAIGHT_SETS,
    },
    "top_back_off": {
        "label": "Top + back-off",
        "sets": [_s(sp.TYPE_TOP_SET, TOP_SET_ANCHOR_PCT, sp.BASIS_ANCHOR, TOP_REPS, TOP_REST, TOP_RPE)]
        + [_s(sp.TYPE_BACK_OFF, BACK_OFF_PCT, sp.BASIS_ANCHOR, BACK_OFF_REPS, BACK_OFF_REST)] * BACK_OFF_SETS,
    },
    "pyramid": {
        "label": "Pirâmide",
        "sets": [_s(sp.TYPE_PYRAMID, pct, sp.BASIS_E1RM, reps, PYRAMID_REST) for pct, reps in PYRAMID_STEPS],
    },
    "wave_321": {
        "label": "Onda 3/2/1",
        "sets": [
            _s(sp.TYPE_PYRAMID, pct + wave * WAVE_321_STEP_PCT, sp.BASIS_E1RM, reps, WAVE_321_REST)
            for wave in range(WAVE_321_WAVES)
            for pct, reps in zip(WAVE_321_FIRST_PCTS, WAVE_321_REPS)
        ],
    },
}

WARMUP_TEMPLATE = _s(sp.TYPE_WARMUP, WARMUP_PCT, sp.BASIS_E1RM, WARMUP_REPS, WARMUP_REST)
NEW_SET_TEMPLATE = dict(STRUCTURES["straight"]["sets"][0])  # serie nova = uma de "Series iguais"
DEFAULT_LOAD_PCT_BY_BASIS = {sp.BASIS_E1RM: STRAIGHT_PCT, sp.BASIS_ANCHOR: TOP_SET_ANCHOR_PCT}  # kg -> % na troca de modo


def export_for_frontend() -> dict[str, Any]:
    """Secao `strength_editor` do espelho: motores, vocabulario, limites e estruturas."""
    return {
        "strength_engine": ENGINE_STRENGTH_V1,
        "warmup_type": sp.TYPE_WARMUP,
        "warmup_template": dict(WARMUP_TEMPLATE),
        "new_set_template": dict(NEW_SET_TEMPLATE),
        "default_load_pct_by_basis": dict(DEFAULT_LOAD_PCT_BY_BASIS),
        "cluster_template": dict(CLUSTER_TEMPLATE),
        "engines": [{"code": c, "label": ENGINE_LABELS[c]} for c in TRAINING_ENGINES],
        "set_types": [{"code": c, "label": sp.SET_TYPE_LABELS[c]} for c in sp.SET_TYPES],
        "load_bases": [{"code": c, "label": sp.LOAD_BASIS_LABELS[c]} for c in sp.LOAD_BASES],
        "limits": {
            "max_sets": sp.MAX_SETS,
            "load_pct_min": sp.LOAD_PCT_MIN,
            "load_pct_max": sp.LOAD_PCT_MAX,
            "load_kg_min": sp.LOAD_KG_MIN,
            "load_kg_max": sp.LOAD_KG_MAX,
            "reps_min": sp.REPS_MIN,
            "reps_max": sp.REPS_MAX,
            "rest_seconds_min": sp.REST_SECONDS_MIN,
            "rest_seconds_max": sp.REST_SECONDS_FIELD_MAX,
            "tempo_max_len": sp.TEMPO_MAX_LEN,
            "note_max_len": sp.NOTE_MAX_LEN,
            "cluster_blocks_min": sp.CLUSTER_BLOCKS_MIN,
            "cluster_blocks_max": sp.CLUSTER_BLOCKS_MAX,
            "cluster_reps_per_block_min": sp.CLUSTER_REPS_PER_BLOCK_MIN,
            "cluster_reps_per_block_max": sp.CLUSTER_REPS_PER_BLOCK_MAX,
            "cluster_intra_rest_seconds_min": sp.CLUSTER_INTRA_REST_SECONDS_MIN,
            "cluster_intra_rest_seconds_max": sp.CLUSTER_INTRA_REST_SECONDS_MAX,
        },
        "structures": [
            {"code": code, "label": s["label"], "sets": [dict(x) for x in s["sets"]]} for code, s in STRUCTURES.items()
        ],
    }
