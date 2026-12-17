"""Motor de forca (#508, entrega 4): ramo `is_strength` do Modo B (`mode_b.generate_plan_draft...`).
Teto de RPE e de carga, corte por recuperacao, `set_plan`/`series` no item e o `safety_clamps`.
Rodar: cd api && python -m pytest tests/unit/test_mode_b_forca_508.py
"""

from __future__ import annotations

from app import engine_decision_context
from app.domain.strength import ENGINE_STRENGTH_V1
from app.domain.strength.set_plan import BASIS_ANCHOR, BASIS_E1RM, TYPE_BACK_OFF, TYPE_TOP_SET, TYPE_WORK
from app.generation import mode_b
from tests.support import progression_fixtures as fx
from tests.unit.test_mode_b_alternativas import BARRA, DIRETA, _gerar, _item, _prescricao_real

TEMPLATE = {"id": 3, "name": "T", "training_engine": ENGINE_STRENGTH_V1}
PLANO = [
    {"type": TYPE_TOP_SET, "load_pct": 100, "load_basis": BASIS_E1RM, "reps_min": 3, "reps_max": 3, "rpe": 9},
    {"type": TYPE_BACK_OFF, "load_pct": 90, "load_basis": BASIS_ANCHOR, "reps_min": 5, "reps_max": 5, "rpe": 9},
    {"type": TYPE_WORK, "load_pct": 80, "load_basis": BASIS_E1RM, "reps_min": 8, "reps_max": 8, "rpe": 8},
]


def _forca(monkeypatch, *, teto_rpe=8, teto_carga=None, e1rm=100.0, series_permitidas=None):
    monkeypatch.setattr(mode_b, "strength_load_inputs", lambda conn, uid, pairs: ({(DIRETA, BARRA): e1rm}, {BARRA: 2.5}))
    monkeypatch.setattr(engine_decision_context, "read_pair_load_ceiling", lambda *a: teto_carga)
    if series_permitidas is not None:
        monkeypatch.setattr(mode_b, "sets_for_recovery", lambda model, presc, status: series_permitidas)
    prescribe = _prescricao_real(monkeypatch, {(DIRETA, BARRA): fx.safety(max_safe_rpe=teto_rpe, exercise_id=DIRETA, equipment_id=BARRA)})
    item = {**_item(DIRETA, BARRA, 1), "set_plan": PLANO}
    draft, _, _ = _gerar(monkeypatch, [item], template=TEMPLATE, gym_id=9, prescribe=prescribe)
    return draft


def test_item_leva_set_plan_e_series_do_dono(monkeypatch):
    ex = _forca(monkeypatch, teto_rpe=10)["exercises"][0]
    assert [s["type"] for s in ex["set_plan"]] == [TYPE_TOP_SET, TYPE_BACK_OFF, TYPE_WORK]
    assert [s["load_kg"] for s in ex["series"]] == [100.0, 90.0, 80.0]
    assert ex["sets_count"] == 3 and ex["suggested_load_kg"] == 100.0 and ex["advanced_technique"] is None


def test_rpe_do_plano_nao_passa_do_teto_de_seguranca_e_registra_o_corte(monkeypatch):
    draft = _forca(monkeypatch, teto_rpe=8)
    ex = draft["exercises"][0]
    assert [s["rpe"] for s in ex["set_plan"]] == [8, 8, 8] and ex["rpe_target"] == "8"
    assert [s["rpe"] for s in ex["series"]] == [8, 8, 8]
    cortes = [c for c in draft["raw_payload"]["generation_audit"]["safety_clamps"] if c["field"] == "rpe_target"]
    assert len(cortes) == 2 and {c["exercise_id"] for c in cortes} == {DIRETA}
    assert all(c["from"] == 9 and c["to"] == 8 for c in cortes)


def test_carga_prevista_nao_passa_do_teto_de_carga_do_par(monkeypatch):
    ex = _forca(monkeypatch, teto_rpe=10, teto_carga=85)["exercises"][0]
    assert [s["load_kg"] for s in ex["series"]] == [85.0, 85.0, 80.0]
    assert ex["suggested_load_kg"] == 85.0


def test_corte_por_recuperacao_tira_serie_de_trabalho_do_fim(monkeypatch):
    ex = _forca(monkeypatch, teto_rpe=10, series_permitidas=2)["exercises"][0]
    assert [s["type"] for s in ex["set_plan"]] == [TYPE_TOP_SET, TYPE_BACK_OFF]
    assert ex["sets_count"] == 2 and len(ex["series"]) == 2
