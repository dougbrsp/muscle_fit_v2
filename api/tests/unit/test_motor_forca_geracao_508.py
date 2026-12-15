"""Motor de forca, entrega 4 (#508): geracao da ficha (dono `domain/strength/generation.py`)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app import set_types
from app.domain.strength import ENGINE_STRENGTH_V1
from app.domain.strength import generation as g
from app.models import WorkoutPlanExerciseIn


def _s(type_, **kw):
    base = {"type": type_, "reps_min": 5, "reps_max": 5}
    base.update(kw)
    return base


def _topo_e_backoffs():
    return [
        _s("warmup", load_pct=50, load_basis="anchor"),
        _s("top_set", load_pct=90, load_basis="e1rm", rpe=8),
        _s("back_off", load_pct=80, load_basis="anchor"),
        _s("back_off", load_pct=80, load_basis="anchor"),
    ]


@pytest.mark.parametrize(
    "tipo,esperado",
    [("top_set", set_types.WORKING), ("work", set_types.WORKING), ("pyramid", set_types.WORKING),
     ("back_off", set_types.BACKOFF), ("warmup", set_types.WARMUP)],
)
def test_logged_set_type(tipo, esperado):
    assert g.logged_set_type(tipo) == esperado


def test_logged_set_type_desconhecido():
    with pytest.raises(ValueError):
        g.logged_set_type("drop")


def test_engine_version_usa_a_constante_do_motor():
    assert g.ENGINE_VERSION.startswith(ENGINE_STRENGTH_V1)


def test_corte_tira_do_fim_e_nunca_aquecimento_nem_ancora():
    plan = _topo_e_backoffs()
    cut = g.cut_set_plan_for_recovery(plan, 2)
    assert [s["type"] for s in cut] == ["warmup", "top_set", "back_off"]
    cut1 = g.cut_set_plan_for_recovery(plan, 1)
    assert [s["type"] for s in cut1] == ["warmup", "top_set"]
    assert [s["type"] for s in g.cut_set_plan_for_recovery(plan, 0)] == ["warmup", "top_set"]  # minimo 1


def test_corte_sem_efeito_com_none_ou_permitido_maior():
    plan = _topo_e_backoffs()
    assert g.cut_set_plan_for_recovery(plan, None) == plan
    assert g.cut_set_plan_for_recovery(plan, 9) == plan


def test_corte_preserva_a_ancora_da_piramide_no_meio():
    plan = [_s("pyramid", load_kg=60), _s("pyramid", load_kg=100), _s("pyramid", load_kg=80)]
    cut = g.cut_set_plan_for_recovery(plan, 2)
    assert [s["load_kg"] for s in cut] == [60, 100]
    assert [s["load_kg"] for s in g.cut_set_plan_for_recovery(plan, 1)] == [100]


def test_item_com_e1rm_resolve_ancora_e_backoff_sobre_a_ancora():
    item = g.build_strength_item(_topo_e_backoffs(), e1rm_kg=Decimal("100"), step_kg=2.5)
    assert item["sets_count"] == 3  # sem o aquecimento
    assert item["load_target_kg"] == 90.0
    loads = [s["load_kg"] for s in item["series"]]
    assert loads == [45.0, 90.0, 72.5, 72.5]  # 50%/80% da ancora, no passo de 2,5
    top = item["series"][1]
    assert top["logged_set_type"] == set_types.WORKING and top["rpe"] == 8
    assert top["load_basis"] == "e1rm" and top["load_pct"] == 90.0
    assert item["series"][0]["logged_set_type"] == set_types.WARMUP
    assert item["series"][2]["logged_set_type"] == set_types.BACKOFF
    assert set(top) == {"type", "logged_set_type", "reps_min", "reps_max", "reps_prefill", "rpe", "rest_seconds",
                        "load_kg", "load_basis", "load_pct"}


def test_item_sem_e1rm_deixa_cargas_vazias_mas_respeita_kg_absoluto():
    item = g.build_strength_item(_topo_e_backoffs())
    assert item["load_target_kg"] is None
    assert [s["load_kg"] for s in item["series"]] == [None] * 4
    fixo = g.build_strength_item([_s("top_set", load_kg=100), _s("back_off", load_pct=80, load_basis="anchor")])
    assert [s["load_kg"] for s in fixo["series"]] == [100.0, 80.0]


def test_item_corta_por_recuperacao_e_recalcula_sets_count():
    item = g.build_strength_item(_topo_e_backoffs(), allowed_work_sets=2, e1rm_kg=100)
    assert item["sets_count"] == 2 and len(item["set_plan"]) == 3
    assert len(item["series"]) == 3


def test_item_series_iguais_sem_ancora_usa_a_primeira_de_trabalho():
    item = g.build_strength_item([_s("work", load_pct=70, load_basis="e1rm")] * 3, e1rm_kg=100)
    assert item["load_target_kg"] == 70.0 and item["sets_count"] == 3


def test_item_so_com_aquecimento_ou_sem_plano_e_none():
    assert g.build_strength_item(None) is None
    assert g.build_strength_item([_s("warmup", load_kg=20)]) is None


def test_ficha_aceita_set_plan_canonico_e_recusa_invalido():
    ok = WorkoutPlanExerciseIn(sequence=1, exercise_name="Supino", set_plan=[{"type": "top_set", "load_kg": 100, "reps_min": 3, "reps_max": 5}])
    assert ok.set_plan[0]["type"] == "top_set"
    with pytest.raises(ValueError):
        WorkoutPlanExerciseIn(sequence=1, exercise_name="Supino", set_plan=[{"type": "x"}])
    assert "set_plan" not in WorkoutPlanExerciseIn(sequence=1, exercise_name="Supino").model_dump(exclude_unset=True)


# ---------------------------------------------------------------------------
# Ficha: gravacao e preservacao do set_plan_json
# ---------------------------------------------------------------------------


class _Cur:
    def __init__(self, existing=()):
        self.existing = [dict(r) for r in existing]
        self.calls = []
        self.lastrowid = 900

    def execute(self, sql, params=()):
        self.calls.append((" ".join(sql.split()), tuple(params)))

    def fetchall(self):
        return list(self.existing)


def _escrita(cur):
    (sql, params), = [c for c in cur.calls if c[0].startswith(("INSERT INTO workout_plan_exercises", "UPDATE workout_plan_exercises"))]
    return sql, params


@pytest.fixture
def _sem_resolucao(monkeypatch):
    from app import services

    monkeypatch.setattr(services, "resolve_mapping_id", lambda name, amazfit, explicit, cur=None: explicit)
    monkeypatch.setattr(services, "is_pair_coherent", lambda cur, m, g: True)


def test_insert_grava_set_plan_json_e_placeholders_batem(_sem_resolucao):
    from app import services

    plano = [{"type": "top_set", "load_kg": 100.0, "reps_min": 3, "reps_max": 5}]
    cur = _Cur()
    services._replace_plan_exercises(cur, 1, [{"sequence": 1, "exercise_name": "Supino", "mapping_id": 5, "set_plan": plano}])
    sql, params = _escrita(cur)
    assert "set_plan_json" in sql and sql.count("%s") == len(params)
    assert '"top_set"' in params[-1]


def test_update_sem_set_plan_preserva_o_gravado_e_null_limpa(_sem_resolucao):
    from app import services

    existente = {"id": 7, "sequence": 1, "exercise_name": "Supino", "mapping_id": 5, "set_plan_json": '[{"type": "work"}]',
                 **{c: None for c in services.ADVANCED_EXERCISE_FIELDS}}
    cur = _Cur([existente])
    services._replace_plan_exercises(cur, 1, [{"sequence": 1, "exercise_name": "Supino", "mapping_id": 5}])
    sql, params = _escrita(cur)
    assert sql.count("%s") == len(params) and params[-2] == '[{"type": "work"}]'
    cur2 = _Cur([existente])
    services._replace_plan_exercises(cur2, 1, [{"sequence": 1, "exercise_name": "Supino", "mapping_id": 5, "set_plan": None}])
    assert _escrita(cur2)[1][-2] is None


def test_update_com_outro_mapping_id_nao_herda_o_set_plan(_sem_resolucao):
    from app import services

    existente = {"id": 7, "sequence": 1, "exercise_name": "Supino", "mapping_id": 5, "set_plan_json": '[{"type": "work"}]',
                 **{c: None for c in services.ADVANCED_EXERCISE_FIELDS}}
    cur = _Cur([existente])
    services._replace_plan_exercises(cur, 1, [{"sequence": 1, "exercise_name": "Supino", "mapping_id": 6}])
    assert _escrita(cur)[1][-2] is None
