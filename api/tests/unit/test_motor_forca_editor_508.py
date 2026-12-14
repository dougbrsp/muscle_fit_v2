"""#508 entrega 3: estruturas, derivacao dos campos de item e espelho do editor de forca."""

import json
from pathlib import Path

import pytest

from app.domain.strength import ENGINE_LABELS, TRAINING_ENGINES
from app.domain.strength import set_plan as sp
from app.domain.strength import structures as st
from app.models import WorkoutPlanTemplateSlotItemIn

ESPELHO = Path(__file__).resolve().parents[3] / "frontend" / "src" / "lib" / "motor-constants.generated.json"


@pytest.mark.parametrize("code", list(st.STRUCTURES))
def test_estrutura_e_plano_valido_e_canonico(code):
    plan = st.STRUCTURES[code]["sets"]
    assert sp.normalize_set_plan(plan) == plan
    assert all(s["type"] != sp.TYPE_WARMUP for s in plan)


def test_numeros_decididos_pelo_usuario():
    s = st.STRUCTURES
    assert [(x["load_pct"], x["reps_min"], x["rest_seconds"]) for x in s["straight"]["sets"]] == [(80.0, 5, 180)] * 5
    assert s["straight"]["sets"][0]["rpe"] == 8.0
    top, *back = s["top_back_off"]["sets"]
    assert (top["reps_min"], top["rpe"], top["load_pct"], top["load_basis"]) == (3, 8.0, 100.0, "anchor")
    assert len(back) == 3 and all(b["load_pct"] == 85.0 and b["reps_min"] == 5 for b in back)
    assert [(x["load_pct"], x["reps_min"]) for x in s["pyramid"]["sets"]] == [
        (70.0, 8), (75.0, 6), (80.0, 5), (85.0, 3), (90.0, 2)
    ]
    assert {x["rest_seconds"] for x in s["pyramid"]["sets"]} == {150}


def test_derivacao_por_estrutura():
    d = {c: sp.derive_item_fields(v["sets"]) for c, v in st.STRUCTURES.items()}
    assert d["straight"] == {"sets_count": 5, "reps_target": "5", "rpe_target": "8", "rest_seconds": 180}
    assert d["top_back_off"] == {"sets_count": 4, "reps_target": "3-5", "rpe_target": None, "rest_seconds": 180}
    assert d["pyramid"] == {"sets_count": 5, "reps_target": "2-8", "rpe_target": None, "rest_seconds": 150}


def test_derivacao_ignora_aquecimento_e_vazio():
    warm = {"type": "warmup", "load_pct": 50, "load_basis": "e1rm", "reps_min": 10, "reps_max": 10}
    assert sp.derive_item_fields([warm]) is None
    assert sp.derive_item_fields(None) is None
    out = sp.derive_item_fields([warm, *st.STRUCTURES["pyramid"]["sets"]])
    assert out["sets_count"] == 5


def _item(**kw):
    return WorkoutPlanTemplateSlotItemIn(item_order=1, item_kind="exercise", exercise_id=1, **kw)


def test_item_com_set_plan_deriva_campos_no_modelo():
    item = _item(set_plan=st.STRUCTURES["straight"]["sets"], sets_count=9, reps_target="99", rest_seconds=10)
    assert (item.sets_count, item.reps_target, item.rpe_target, item.rest_seconds) == (5, "5", "8", 180)


def test_item_sem_set_plan_inalterado():
    item = _item(sets_count=4, reps_target="8-12", rpe_target="8", rest_seconds=90)
    assert (item.sets_count, item.reps_target, item.rpe_target, item.rest_seconds) == (4, "8-12", "8", 90)
    assert "set_plan" not in item.model_dump()


def test_espelho_tem_a_secao_do_dono():
    sec = json.loads(ESPELHO.read_text(encoding="utf-8"))["strength_editor"]
    assert sec == json.loads(json.dumps(st.export_for_frontend()))
    assert [e["code"] for e in sec["engines"]] == list(TRAINING_ENGINES)
    assert [e["label"] for e in sec["engines"]] == [ENGINE_LABELS[c] for c in TRAINING_ENGINES]
    assert sec["limits"]["max_sets"] == sp.MAX_SETS


def test_series_iguais_usa_tipo_neutro_work():
    assert {x["type"] for x in st.STRUCTURES["straight"]["sets"]} == {sp.TYPE_WORK}
    assert sp.SET_TYPE_LABELS[sp.TYPE_WORK] == "Trabalho"
    assert sp.derive_item_fields(st.STRUCTURES["straight"]["sets"])["sets_count"] == 5


def _s(rest=None, rpe=None):
    s = {"type": "work", "load_pct": 80.0, "load_basis": "e1rm", "reps_min": 5, "reps_max": 5}
    if rest is not None:
        s["rest_seconds"] = rest
    if rpe is not None:
        s["rpe"] = rpe
    return s


def test_derivacao_descanso_primeiro_nao_nulo_e_rpe_parcial():
    d = sp.derive_item_fields([_s(), _s(rest=120, rpe=8.0), _s(rest=90)])
    assert d["rest_seconds"] == 120 and d["rpe_target"] is None  # RPE parcial
    assert sp.derive_item_fields([_s(), _s()])["rest_seconds"] is None
    assert sp.derive_item_fields([_s(rpe=8.0), _s(rpe=9.0)])["rpe_target"] == "8-9"


def test_templates_e_piso_de_kg_no_espelho():
    sec = st.export_for_frontend()
    assert sec["strength_engine"] == "strength_v1" and sec["warmup_type"] == "warmup"
    for t in (sec["warmup_template"], sec["new_set_template"]):
        assert sp.normalize_set_plan([t]) == [t]
    assert sec["new_set_template"] == st.STRUCTURES["straight"]["sets"][0]
    assert sec["warmup_template"]["load_pct"] == 50.0 and "rpe" not in sec["warmup_template"]
    assert set(sec["default_load_pct_by_basis"]) == set(sp.LOAD_BASES)
    assert sec["limits"]["load_kg_min"] == sp.LOAD_KG_MIN
    with pytest.raises(ValueError):
        sp.normalize_set_plan([{**_s(), "load_pct": None, "load_basis": None, "load_kg": sp.LOAD_KG_MIN / 2}])
