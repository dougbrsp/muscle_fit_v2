"""#508 E6: serie em cluster fora do e1RM, do recorde, da progressao e da referencia de carga;
dentro do volume, da tonelagem, da recuperacao e do tempo (decisao do usuario de 18/12).
Predicado no dono `app/set_types`; marca gravada pela posicao no plano (`strength/live`)."""

from __future__ import annotations

import importlib.util
import inspect
from pathlib import Path

import pytest

from app import analytics, services, set_types
from app import workout_sessions as ws
from app.domain import training_history as th
from app.domain.deload import deload_set_plan
from app.domain.strength import live
from app.exercise_set_update_merge import SERVER_KEPT_SET_FIELDS, merge_sets_for_update
from app.intelligence.dashboard import exposure_service as xs
from app.intelligence.dashboard import session_records as sr
from app.load_conventions import LoadConvention

CLUSTER = {"blocks": 5, "reps_per_block": 2, "intra_rest_seconds": 20}
PRED = "COALESCE(es.is_cluster, 0) = 0"


def _item(type_="work", cluster=None):
    s = {"type": type_, "load_pct": 80, "load_basis": "e1rm", "reps_min": 5, "reps_max": 5}
    if type_ == "warmup":
        s.update(load_pct=50, reps_min=8, reps_max=8)
    if cluster:
        s.update(cluster=dict(cluster), reps_min=10, reps_max=10)
    return s


PLAN = [_item("warmup"), _item(), _item(cluster=CLUSTER), _item(cluster=CLUSTER)]


def _row(n, set_type="working"):
    return {"set_number": n, "set_type": set_type}


# --- predicado do dono -------------------------------------------------------


def test_predicado_sql_e_python():
    assert set_types.sql_counts_for_e1rm("es") == PRED
    with pytest.raises(ValueError):
        set_types.sql_counts_for_e1rm("es; DROP")
    assert set_types.is_cluster_set({"is_cluster": 1}) and set_types.is_cluster_set({"is_cluster": b"1"[0]})
    assert not set_types.is_cluster_set({}) and not set_types.is_cluster_set({"is_cluster": None})
    assert set_types.counts_for_e1rm({"is_cluster": 0}) and not set_types.counts_for_e1rm({"is_cluster": 1})


# --- posicao no plano (strength/live) ----------------------------------------


def test_cluster_pela_posicao_no_plano():
    rows = [_row(1, "warmup"), _row(2), _row(3), _row(4)]
    assert live.cluster_set_numbers(PLAN, rows) == {3, 4}
    # chegada fora de ordem: a posicao sai do set_number
    assert live.cluster_set_numbers(PLAN, list(reversed(rows))) == {3, 4}


def test_cluster_aquecimento_pulado_e_alem_do_plano():
    # aquecimento pulado: a 1a working casa o item 1 (sem cluster)
    assert live.cluster_set_numbers(PLAN, [_row(1), _row(2), _row(3)]) == {2, 3}
    # serie alem do plano nao e cluster
    assert live.cluster_set_numbers(PLAN, [_row(n) for n in range(1, 7)]) == {2, 3}
    # aquecimento nunca e cluster, nem sem plano
    assert live.cluster_set_numbers([_item("warmup", cluster=CLUSTER)], [_row(1, "warmup")]) == set()
    assert live.cluster_set_numbers([], [_row(1)]) == set()


def test_cluster_no_plano_de_deload():
    rows = [_row(1, "warmup")] + [_row(n) for n in range(2, 6)]
    assert len(deload_set_plan(PLAN)) < len(PLAN)
    # deload corta series: so a 1a posicao de cluster sobrevive
    assert live.cluster_set_numbers(PLAN, rows, deload=True) == {3}


# --- gravacao no POST/PUT (_sync_cluster_flags) ------------------------------


class _Cur:
    def __init__(self, rows):
        self.rows, self.updates = rows, []

    def execute(self, sql, params=None):
        if sql.startswith("UPDATE"):
            self.updates.append(params)

    def fetchall(self):
        return self.rows


def test_post_put_grava_so_o_que_muda():
    import json

    rows = [
        {"id": 11, "set_number": 1, "set_type": "warmup", "is_cluster": 0},
        {"id": 12, "set_number": 2, "set_type": "working", "is_cluster": 1},  # errado: vira 0
        {"id": 13, "set_number": 3, "set_type": "working", "is_cluster": 0},  # vira 1
        {"id": 14, "set_number": 4, "set_type": "working", "is_cluster": 1},  # ja certo
    ]
    cur = _Cur(rows)
    ws._sync_cluster_flags(cur, 7, {"set_plan_json": json.dumps(PLAN), "deload_source": None})
    assert sorted(cur.updates) == [(0, 12), (1, 13)]


def test_sem_plano_nao_escreve():
    cur = _Cur([{"id": 1, "set_number": 1, "set_type": "working", "is_cluster": 0}])
    ws._sync_cluster_flags(cur, 7, {"set_plan_json": None})
    assert cur.updates == []


def test_chamado_no_post_e_no_put():
    assert "_sync_cluster_flags(cur, exercise_id, exercise_row)" in inspect.getsource(ws.add_session_set)
    assert "_sync_cluster_flags(cur, exercise_id, exercise_row)" in inspect.getsource(ws.update_session_set)


# --- edicao pos-treino -------------------------------------------------------


def test_edicao_preserva_a_marca_e_serie_nova_nasce_zero():
    assert set_types.IS_CLUSTER_COLUMN in SERVER_KEPT_SET_FIELDS
    stored = [{"set_number": 1, "set_type": "working", "is_cluster": 1, "reps_pending": 0}]
    sent = [
        {"set_number": 1, "set_type": "working", "reps": 10, "weight_kg": 80, "is_cluster": 0},
        {"set_number": 2, "set_type": "working", "reps": 8, "weight_kg": 80, "is_cluster": 1},
    ]
    merged = merge_sets_for_update(sent, stored)
    assert [set_types.is_cluster_set(m) for m in merged] == [True, False]
    assert "1 if is_cluster_set(st) else 0" in inspect.getsource(services._update_exercise_log_tx)


# --- e1RM / carga fora; volume e tonelagem dentro ----------------------------


def test_exposicao_e1rm_e_melhor_carga_ignoram_cluster():
    sets = [
        {"reps": 5, "weight_kg": 100.0, "rpe": 8, "measure": "reps", "is_cluster": 0},
        {"reps": 10, "weight_kg": 120.0, "rpe": 8, "measure": "reps", "is_cluster": 1},
    ]
    agg = xs._summarize_sets(sets, LoadConvention("total"))
    so_normal = xs._summarize_sets(sets[:1], LoadConvention("total"))
    assert agg["best_load_kg"] == so_normal["best_load_kg"] == 100.0
    assert agg["e1rm"] == so_normal["e1rm"]
    # reps (volume) contam o cluster
    assert agg["total_reps"] == 15


def test_progressao_nao_ve_o_cluster_mas_a_sessao_sim():
    base = {"set_number": 1, "set_type": "working", "reps": 5, "weight_kg": 100, "rpe": 8}
    normal = th.SetRecord.from_row(base)
    cluster = th.SetRecord.from_row({**base, "set_number": 2, "reps": 10, "is_cluster": 1})
    assert cluster.is_cluster and not normal.is_cluster
    ex = th.ExerciseExecution(exercise_row_id=1, sequence=1, exercise_id=1, equipment_id=1, sets=(normal, cluster))
    assert th._without_cluster_sets(ex).sets == (normal,)
    so_normal = th.ExerciseExecution(exercise_row_id=1, sequence=1, exercise_id=1, equipment_id=1, sets=(normal,))
    assert th._without_cluster_sets(so_normal) is so_normal
    from datetime import date

    sess = th.SessionRecord(activity_id=1, local_date=date(2026, 12, 18), exercises=(ex,))
    assert sess.exercises[0].sets == (normal, cluster)  # a sessao (volume, tempo) ve o cluster
    assert sess.progression_view_all_goals().exercises[0].sets == (normal,)
    assert "es.is_cluster" in th.SESSIONS_SQL


# --- guarda: leitores de e1RM, recorde e referencia filtram -----------------


@pytest.mark.parametrize(
    "fonte",
    [
        pytest.param(lambda: sr.HISTORY_SQL_TEMPLATE, id="recorde_historico"),
        pytest.param(lambda: sr.SETS_SQL, id="recorde_series"),
        pytest.param(lambda: inspect.getsource(analytics._fetch_group_e1rm_rows), id="e1rm_por_grupo"),
        pytest.param(lambda: inspect.getsource(services.get_last_session_sets), id="referencia_ultima_sessao"),
    ],
)
def test_guarda_sql_de_e1rm_e_recorde_tem_o_predicado(fonte):
    src = fonte()
    assert PRED in src or "sql_counts_for_e1rm" in src


def test_guarda_leitores_python_trazem_a_coluna():
    for nome in (
        "EXPOSURES_SQL_TEMPLATE",
        "EXPOSURES_ALL_GOALS_SQL_TEMPLATE",
        "EXPOSURES_STRENGTH_ITEM_SQL_TEMPLATE",
        "BATCH_EXPOSURES_SQL_TEMPLATE",
        "SESSION_PROGRESSION_SQL_TEMPLATE",
    ):
        assert "es.is_cluster" in getattr(xs, nome), nome
    assert "es.is_cluster" in inspect.getsource(analytics._fetch_exercise_set_rows)
    assert "counts_for_e1rm" in inspect.getsource(xs._summarize_sets)
    assert "counts_for_e1rm" in inspect.getsource(xs.to_summaries)


def test_guarda_volume_e_tonelagem_nao_filtram():
    from app.intelligence import volume_service

    for src in (
        inspect.getsource(analytics._fetch_group_tonnage_rows),
        inspect.getsource(volume_service),
    ):
        assert "is_cluster" not in src and "counts_for_e1rm" not in src


# --- migracao 142 -------------------------------------------------------------


def _m142():
    path = Path(__file__).resolve().parents[2] / "db" / "migrations" / "142_exercise_sets_is_cluster.py"
    spec = importlib.util.spec_from_file_location("m142", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class _DB:
    def __init__(self, col=None, table=True):
        self.col, self.table, self.executed = col, table, []

    def query(self, sql, params=None):
        if "information_schema.TABLES" in sql:
            return [{"TABLE_NAME": "exercise_sets"}] if self.table else []
        return [{"TABLE_NAME": "exercise_sets", "COLUMN_NAME": "is_cluster", **self.col}] if self.col else []

    def execute(self, sql, params=None):
        self.executed.append(sql)


def test_migracao_142_aditiva_idempotente_reversivel():
    m = _m142()
    db = _DB()
    m.up(db)
    assert db.executed == ["ALTER TABLE exercise_sets ADD COLUMN is_cluster TINYINT(1) NOT NULL DEFAULT 0"]
    db = _DB({"COLUMN_TYPE": "tinyint(1)", "IS_NULLABLE": "NO"})
    m.up(db)
    assert db.executed == []
    m.down(db)
    assert db.executed == ["ALTER TABLE exercise_sets DROP COLUMN is_cluster"]


def test_migracao_142_recusa_estado_incompativel_sem_executar():
    m = _m142()
    for db in (_DB({"COLUMN_TYPE": "int", "IS_NULLABLE": "NO"}), _DB({"COLUMN_TYPE": "tinyint(1)", "IS_NULLABLE": "YES"}), _DB(table=False)):
        with pytest.raises(m.IsClusterError):
            m.up(db)
        assert db.executed == []


def test_marca_interna_fora_do_contrato_publico():
    item = {"sets": [{"set_number": 1, "reps": 10, "is_cluster": True}], "_e1rm_reps": None}
    assert "is_cluster" not in xs._public_exposure(item)["sets"][0]
