"""Motor de forca, #508 E6: cluster por serie e onda 3/2/1 (dono `domain/strength/`)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app import set_types
from app.domain.strength import generation as g
from app.domain.strength import live
from app.domain.strength import set_plan as sp
from app.domain.strength import structures as st
from app.domain.strength.prescription import (
    anchor_index,
    estimate_set_plan_seconds,
    resolve_set_loads,
)
from app.periodization.time_estimate import (
    REST_WHEN_UNDEFINED_SECONDS,
    reps_execution_seconds,
)
from app.template_versions import canonical_slots

CLUSTER = {"blocks": 5, "reps_per_block": 2, "intra_rest_seconds": 20}


def _s(type_="work", **kw):
    base = {
        "type": type_,
        "load_pct": 80,
        "load_basis": "e1rm",
        "reps_min": 5,
        "reps_max": 5,
    }
    base.update(kw)
    return base


def _inc():
    return g.increment_for_step(None)


# --- validacao e limites -------------------------------------------------------------------


def test_cluster_canonico_deriva_reps_totais_e_ordem_fixa():
    out = sp.normalize_set_plan(
        [_s(cluster={"intra_rest_seconds": 20, "reps_per_block": 2, "blocks": 5})]
    )[0]
    assert out["reps_min"] == out["reps_max"] == 10
    assert list(out) == [
        "type",
        "load_pct",
        "load_basis",
        "reps_min",
        "reps_max",
        "cluster",
    ]
    assert list(out["cluster"]) == list(sp.CLUSTER_FIELDS)


def test_cluster_dispensa_reps_do_cliente():
    raw = {"type": "work", "load_pct": 80, "load_basis": "e1rm", "cluster": CLUSTER}
    assert sp.normalize_set_plan([raw])[0]["reps_max"] == 10


@pytest.mark.parametrize(
    "cluster",
    [
        {
            "blocks": sp.CLUSTER_BLOCKS_MIN - 1,
            "reps_per_block": 2,
            "intra_rest_seconds": 20,
        },
        {
            "blocks": sp.CLUSTER_BLOCKS_MAX + 1,
            "reps_per_block": 1,
            "intra_rest_seconds": 20,
        },
        {
            "blocks": 3,
            "reps_per_block": sp.CLUSTER_REPS_PER_BLOCK_MAX + 1,
            "intra_rest_seconds": 20,
        },
        {
            "blocks": 3,
            "reps_per_block": sp.CLUSTER_REPS_PER_BLOCK_MIN - 1,
            "intra_rest_seconds": 20,
        },
        {
            "blocks": 3,
            "reps_per_block": 2,
            "intra_rest_seconds": sp.CLUSTER_INTRA_REST_SECONDS_MIN - 1,
        },
        {
            "blocks": 3,
            "reps_per_block": 2,
            "intra_rest_seconds": sp.CLUSTER_INTRA_REST_SECONDS_MAX + 1,
        },
        {"blocks": 3, "reps_per_block": 2},
        {"blocks": 3, "reps_per_block": 2, "intra_rest_seconds": 20, "extra": 1},
        {"blocks": 2.5, "reps_per_block": 2, "intra_rest_seconds": 20},
        [3, 2, 20],
    ],
)
def test_cluster_invalido(cluster):
    with pytest.raises(ValueError, match="cluster"):
        sp.normalize_set_plan([_s(cluster=cluster)])


def test_cluster_total_nao_passa_de_reps_max(monkeypatch):
    monkeypatch.setattr(sp, "REPS_MAX", 9)
    with pytest.raises(ValueError, match="no total"):
        sp.normalize_set_plan([_s(cluster=CLUSTER)])


def test_limites_do_cluster_no_espelho():
    ed = st.export_for_frontend()
    assert ed["limits"]["cluster_blocks_max"] == sp.CLUSTER_BLOCKS_MAX
    assert (
        ed["limits"]["cluster_intra_rest_seconds_min"]
        == sp.CLUSTER_INTRA_REST_SECONDS_MIN
    )
    assert (
        sp.normalize_set_plan([_s(cluster=ed["cluster_template"])])[0]["cluster"]
        == st.CLUSTER_TEMPLATE
    )


# --- carga, derivados e tempo ---------------------------------------------------------------


def test_carga_unica_igual_a_serie_continua_de_mesmas_reps():
    com = sp.normalize_set_plan([_s(cluster=CLUSTER, rpe=8)])
    sem = sp.normalize_set_plan([_s(reps_min=10, reps_max=10, rpe=8)])
    kw = {"e1rm_kg": Decimal("150"), "increment": _inc()}
    assert resolve_set_loads(com, **kw) == resolve_set_loads(sem, **kw)
    assert len(resolve_set_loads(com, **kw)) == 1  # uma carga para todos os blocos


def test_derive_item_fields_conta_1_serie_com_reps_totais():
    plan = [
        _s("warmup", load_pct=50),
        _s(cluster=CLUSTER, rpe=8),
        _s(cluster=CLUSTER, rpe=8.5),
    ]
    d = sp.derive_item_fields(plan)
    assert d["sets_count"] == 2
    assert d["reps_target"] == "10"
    assert d["rpe_target"] is not None


def test_tempo_estimado_soma_intra_descanso():
    plan = sp.normalize_set_plan(
        [_s(cluster=CLUSTER, rest_seconds=180), _s(cluster=CLUSTER)]
    )
    exec_ = reps_execution_seconds(10)
    intra = (CLUSTER["blocks"] - 1) * CLUSTER["intra_rest_seconds"]
    assert estimate_set_plan_seconds(plan) == (exec_ + intra + 180) + (
        exec_ + intra + REST_WHEN_UNDEFINED_SECONDS
    )


# --- snapshot e live ------------------------------------------------------------------------


def test_snapshot_preserva_cluster_e_registra_uma_linha():
    item = g.build_strength_item([_s(cluster=CLUSTER, rpe=8), _s()], e1rm_kg=150)
    com, sem = item["series"]
    assert com["cluster"] == CLUSTER and com["reps_prefill"] == 10
    assert com["logged_set_type"] == set_types.WORKING
    assert "cluster" not in sem
    assert item["set_plan"][0]["cluster"] == CLUSTER
    assert item["sets_count"] == 2


def test_live_cluster_e_uma_posicao_e_vai_no_payload():
    plan = sp.normalize_set_plan([_s(cluster=CLUSTER, rpe=8), _s()])
    nxt = live.next_planned_set(plan, [], e1rm_kg=150)
    assert nxt["index"] == 0 and nxt["cluster"] == CLUSTER and nxt["reps_prefill"] == 10
    feita = [{"set_type": set_types.WORKING, "weight_kg": 100, "reps": 10}]
    assert live.plan_position(feita, plan) == 1
    seg = live.next_set_load_from_plan(
        plan, feita, executed_kg=100, step_kg=None, e1rm_kg=150
    )
    assert seg.plan_index == 1 and "cluster" not in seg.to_dict()
    primeira = live.next_load_after_confirmed(plan, [], e1rm_kg=150)
    assert primeira.to_dict()["cluster"] == CLUSTER


def test_live_cluster_com_dor_mantem_payload():
    plan = sp.normalize_set_plan([_s(), _s(cluster=CLUSTER)])
    feita = [{"set_type": set_types.WORKING, "weight_kg": 100, "reps": 5}]
    out = live.next_set_load_from_plan(
        plan,
        feita,
        executed_kg=100,
        step_kg=None,
        set_type=set_types.WORKING,
        reps=5,
        joint_pain=True,
    )
    assert out.to_dict()["cluster"] == CLUSTER


def test_deload_preserva_cluster():
    plan = sp.normalize_set_plan([_s(cluster=CLUSTER, rpe=9)] * 4)
    nxt = live.next_planned_set(plan, [], e1rm_kg=150, deload=True)
    assert nxt["cluster"] == CLUSTER and nxt["reps_max"] == 10


def test_canonico_do_modelo_distingue_cluster():
    def slots(cluster):
        return [
            {
                "sequence": 1,
                "items": [{"item_order": 1, "set_plan": [_s(cluster=cluster)]}],
            }
        ]

    outro = {**CLUSTER, "intra_rest_seconds": 30}
    assert canonical_slots(slots(CLUSTER)) == canonical_slots(slots(dict(CLUSTER)))
    assert canonical_slots(slots(CLUSTER)) != canonical_slots(slots(outro))


# --- onda 3/2/1 -----------------------------------------------------------------------------


def test_onda_321_cargas_reps_e_ancora():
    sets = st.STRUCTURES["wave_321"]["sets"]
    assert [(s["load_pct"], s["reps_min"]) for s in sets] == [
        (85.0, 3),
        (90.0, 2),
        (95.0, 1),
        (87.5, 3),
        (92.5, 2),
        (97.5, 1),
    ]
    assert all(
        s["type"] == sp.TYPE_PYRAMID and s["load_basis"] == sp.BASIS_E1RM for s in sets
    )
    assert len(sets) <= sp.MAX_SETS
    assert sp.normalize_set_plan(sets) == sets
    assert anchor_index(sets) == len(sets) - 1  # a mais pesada (97,5%)


def test_onda_321_corte_por_recuperacao_preserva_ancora():
    sets = st.STRUCTURES["wave_321"]["sets"]
    cortado = g.cut_set_plan_for_recovery(sets, 3)
    assert [s["load_pct"] for s in cortado] == [85.0, 90.0, 97.5]


def test_onda_321_no_espelho():
    codes = [s["code"] for s in st.export_for_frontend()["structures"]]
    assert "wave_321" in codes


# --- replay: plano sem cluster identico -----------------------------------------------------


def test_replay_sem_cluster_identico():
    plan = [
        _s("warmup", load_pct=50),
        _s("top_set", load_pct=100, load_basis="anchor", reps_min=3, reps_max=3, rpe=8),
        _s("back_off", load_pct=85, load_basis="anchor", rest_seconds=180),
    ]
    item = g.build_strength_item(plan, e1rm_kg=150)
    esperado_serie = {
        "type",
        "logged_set_type",
        "reps_min",
        "reps_max",
        "reps_prefill",
        "rpe",
        "rest_seconds",
        "load_kg",
        "load_basis",
        "load_pct",
    }
    assert all(set(s) == esperado_serie for s in item["series"])
    assert all("cluster" not in s for s in item["set_plan"])
    nxt = live.next_planned_set(sp.normalize_set_plan(plan), [], e1rm_kg=150)
    assert "cluster" not in nxt
    payload = live.next_load_after_confirmed(
        sp.normalize_set_plan(plan), [], e1rm_kg=150
    ).to_dict()
    assert "cluster" not in payload
    assert g.ENGINE_VERSION.endswith(".2")
