"""Motor de forca (#508, entrega 4): proxima serie ao vivo (`strength/live.py`) e a ligacao
em `workout_sessions._evaluate_set`. Rodar: cd api && python -m pytest tests/unit/test_motor_forca_sessao_508.py
"""

from __future__ import annotations

from decimal import Decimal

from app import workout_sessions
from app.domain import effective_intensity
from app.domain import progression_engine as pe
from app.domain.strength import live
from app.domain.strength.generation import build_strength_item
from app.domain.strength.set_plan import (
    BASIS_ANCHOR,
    BASIS_E1RM,
    TYPE_BACK_OFF,
    TYPE_PYRAMID,
    TYPE_TOP_SET,
    TYPE_WORK,
)
from app.engine_decision_context import PairEngineContext
from tests.unit.test_next_set_load_facts_sessao import INTENSIDADE
from app.domain.next_set_load import REASON_PAIN
from app.set_types import BACKOFF, WORKING

TOP_BACKOFF = [
    {"type": TYPE_TOP_SET, "load_pct": 100, "load_basis": BASIS_E1RM, "reps_min": 3, "reps_max": 3, "rpe": 8},
    {"type": TYPE_BACK_OFF, "load_pct": 85, "load_basis": BASIS_ANCHOR, "reps_min": 5, "reps_max": 5, "rpe": 8},
    {"type": TYPE_BACK_OFF, "load_pct": 85, "load_basis": BASIS_ANCHOR, "reps_min": 5, "reps_max": 5},
]


def _rec(*weights, kinds=None):
    kinds = kinds or [WORKING] + [BACKOFF] * (len(weights) - 1)
    return [{"weight_kg": w, "set_type": k} for w, k in zip(weights, kinds)]


def test_top_executada_acima_do_previsto_recalcula_o_backoff():
    nxt = live.next_planned_set(TOP_BACKOFF, _rec(110), e1rm_kg=100, step_kg=2.5)
    assert nxt["index"] == 1 and nxt["type"] == TYPE_BACK_OFF and nxt["logged_set_type"] == BACKOFF
    assert nxt["anchor_executed_kg"] == 110.0 and nxt["load_kg"] == 92.5  # 93,5 -> passo 2,5
    assert nxt["rpe"] == 8


def test_top_executada_abaixo_do_previsto():
    assert live.next_planned_set(TOP_BACKOFF, _rec(90), e1rm_kg=100, step_kg=2.5)["load_kg"] == 77.5  # 76,5


def test_segunda_backoff_continua_sobre_a_ancora_executada():
    nxt = live.next_planned_set(TOP_BACKOFF, _rec(110, 92.5), e1rm_kg=100, step_kg=2.5)
    assert nxt["index"] == 2 and nxt["load_kg"] == 92.5 and nxt["rpe"] is None


def test_sem_ancora_executada_vale_a_carga_prevista_congelada():
    nxt = live.next_planned_set(TOP_BACKOFF, [], frozen_loads=[100, 85, 85], e1rm_kg=100, step_kg=2.5)
    assert nxt["index"] == 0 and nxt["load_kg"] == 100.0 and nxt["anchor_executed_kg"] is None


def test_aquecimento_registrado_conta_como_serie_do_plano():
    plan = [{"type": "warmup", "load_pct": 50, "load_basis": BASIS_E1RM, "reps_min": 8, "reps_max": 8}, *TOP_BACKOFF]
    nxt = live.next_planned_set(plan, _rec(50, kinds=["warmup"]), e1rm_kg=100, step_kg=2.5)
    assert nxt["index"] == 1 and nxt["type"] == TYPE_TOP_SET and nxt["load_kg"] == 100.0
    # serie de outro tipo (ex.: laboral) nao avanca o plano
    assert live.next_planned_set(plan, _rec(20, kinds=["laboral"]), e1rm_kg=100)["index"] == 0


def test_piramide_ancora_e_a_de_maior_carga():
    plan = [
        {"type": TYPE_PYRAMID, "load_pct": p, "load_basis": BASIS_E1RM, "reps_min": r, "reps_max": r}
        for p, r in ((70, 8), (80, 5), (90, 2))
    ]
    nxt = live.next_planned_set(plan, _rec(70, 80, kinds=[WORKING] * 2), e1rm_kg=100, step_kg=2.5)
    assert nxt["index"] == 2 and nxt["load_kg"] == 90.0 and nxt["anchor_executed_kg"] is None


def test_series_iguais():
    plan = [{"type": TYPE_WORK, "load_pct": 80, "load_basis": BASIS_E1RM, "reps_min": 5, "reps_max": 5}] * 3
    nxt = live.next_planned_set(plan, _rec(80, kinds=[WORKING]), e1rm_kg=100, step_kg=2.5)
    assert nxt["index"] == 1 and nxt["load_kg"] == 80.0


def test_plano_concluido_nao_tem_proxima():
    assert live.next_planned_set(TOP_BACKOFF, _rec(100, 85, 85), e1rm_kg=100) is None
    assert live.next_set_load_from_plan(TOP_BACKOFF, _rec(100, 85, 85), executed_kg=85, step_kg=2.5) is None
    assert live.next_planned_set([], []) is None


def test_sem_e1rm_e_sem_congelado_a_carga_e_none():
    assert live.next_planned_set(TOP_BACKOFF, [], step_kg=2.5)["load_kg"] is None
    # ancora executada ja basta para o back-off, mesmo sem e1RM
    assert live.next_planned_set(TOP_BACKOFF, _rec(100), step_kg=2.5)["load_kg"] == 85.0


def test_next_set_load_formato_do_modo_treino():
    n = live.next_set_load_from_plan(TOP_BACKOFF, _rec(110), executed_kg=110, step_kg=2.5, e1rm_kg=100)
    d = n.to_dict()
    assert d["direction"] == pe.DECREASE_LOAD and d["load_kg"] == 92.5 and d["executed_kg"] == 110.0
    assert d["step_kg"] == 2.5 and d["planned_rpe"] == 8 and "Back-off" in d["reason_label"]


def test_concorda_com_o_item_gerado():
    item = build_strength_item(TOP_BACKOFF, e1rm_kg=100, step_kg=2.5)
    frozen = [s["load_kg"] for s in item["series"]]
    assert live.next_planned_set(TOP_BACKOFF, _rec(frozen[0]), e1rm_kg=100, step_kg=2.5)["load_kg"] == frozen[1]


def test_read_plan_tolera_json_e_lixo():
    import json

    plan, frozen = live.read_plan(json.dumps(TOP_BACKOFF), json.dumps({"series": [{"load_kg": 100}]}))
    assert len(plan) == 3 and frozen == [100, None, None]
    assert live.read_plan("{lixo", None) == ([], []) and live.read_plan(None) == ([], [])


# ---------------------------------------------------------------------------
# Ligacao em workout_sessions._evaluate_set
# ---------------------------------------------------------------------------


class _Ctx:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _Cursor(_Ctx):
    def __init__(self, rows):
        self.rows, self.sql = rows, []

    def execute(self, sql, params=None):
        self.sql.append(sql)

    def fetchone(self):
        return {"n": 0}

    def fetchall(self):
        return self.rows


def _avaliar(monkeypatch, linha, rows, *, set_number=1, weight=Decimal(110), teto=None, e1rm=None):
    chamadas = []
    monkeypatch.setattr(workout_sessions, "_strength_current_e1rm", lambda c, u, pairs, *a: e1rm or {})
    monkeypatch.setattr(workout_sessions, "next_set_load_for", lambda *a, **k: chamadas.append(1) or "regra-antiga")
    monkeypatch.setattr(workout_sessions, "load_pair_step_context", lambda c, m, g: PairEngineContext(step_kg=2.5))
    monkeypatch.setattr(workout_sessions, "read_pair_load_ceiling", lambda *a: teto)
    monkeypatch.setattr(workout_sessions, "load_published_ruleset", lambda c: workout_sessions.DEFAULT_RULESET)
    _, nxt = workout_sessions._evaluate_set(
        object(), _Cursor(rows), 1, linha, INTENSIDADE,
        user_id=1, session_id=1, set_type=WORKING, set_number=set_number, reps=3, weight_kg=weight, rpe=Decimal(8),
        joint_pain=None, muscle_pain=None,
    )
    return nxt, chamadas


def test_exercicio_com_set_plan_usa_o_dono(monkeypatch):
    import json

    linha = {"mapping_id": 1, "set_plan_json": json.dumps(TOP_BACKOFF), "prescription_json": None}
    nxt, chamadas = _avaliar(monkeypatch, linha, [])
    # top executada a 110 kg, sem e1RM: o back-off e 85% de 110 = 93,5 -> passo 2,5 = 92,5
    assert chamadas == [] and nxt.load_kg == 92.5 and nxt.direction == pe.DECREASE_LOAD
    assert nxt.executed_kg == 110.0 and nxt.step_kg == 2.5


def test_exercicio_sem_set_plan_segue_o_caminho_atual(monkeypatch):
    nxt, chamadas = _avaliar(monkeypatch, {"mapping_id": 1, "prescription_json": None}, [])
    assert chamadas == [1] and nxt == "regra-antiga"


def test_rpe_planejado_da_serie_vem_do_plano(monkeypatch):
    import json

    linha = {"set_plan_json": json.dumps(TOP_BACKOFF)}
    rows = [{"set_number": 1, "weight_kg": 100, "set_type": WORKING}]
    assert workout_sessions._strength_planned_rpe(_Cursor(rows), 1, linha, 1, INTENSIDADE) == 8
    assert workout_sessions._strength_planned_rpe(_Cursor(rows), 1, linha, 2, INTENSIDADE) == 8
    assert workout_sessions._strength_planned_rpe(_Cursor(rows), 1, {"set_plan_json": None}, 2, INTENSIDADE) is None


# Tetos, dor, edicao e filtro de tipos (rodada 1)
# ---------------------------------------------------------------------------


def test_rpe_planejado_cortado_pelo_teto_efetivo(monkeypatch):
    import json
    from dataclasses import replace

    plano = [{**TOP_BACKOFF[0], "rpe": 10}, TOP_BACKOFF[1]]
    linha = {"set_plan_json": json.dumps(plano)}
    assert workout_sessions._strength_planned_rpe(_Cursor([]), 1, linha, 1, INTENSIDADE) == INTENSIDADE.ceiling
    assert workout_sessions._strength_planned_rpe(_Cursor([]), 1, linha, 1, replace(INTENSIDADE, ceiling=10)) == 10


def test_teto_de_rpe_no_next_set_load_do_plano():
    nxt = live.next_set_load_from_plan(
        [{**TOP_BACKOFF[0], "rpe": 10}], [], executed_kg=100, step_kg=2.5, e1rm_kg=100, rpe_ceiling=8
    )
    assert nxt.planned_rpe == 8


def test_teto_de_carga_do_par_corta_a_proxima(monkeypatch):
    import json

    linha = {"mapping_id": 1, "set_plan_json": json.dumps(TOP_BACKOFF), "prescription_json": None}
    nxt, _ = _avaliar(monkeypatch, linha, [], teto=Decimal(90))
    assert nxt.load_kg == 90.0  # back-off previsto 92,5 cortado em 90
    assert live.next_planned_set(TOP_BACKOFF, _rec(110), max_load_kg=Decimal(90))["load_kg"] == 90.0


def test_dor_na_serie_de_trabalho_vale_o_menor_entre_dor_e_plano():
    # top a 110 com dor: dor = 107,5; back-off planejada = 92,5 -> vale a do plano
    nxt = live.next_set_load_from_plan(
        TOP_BACKOFF, _rec(110), executed_kg=110, step_kg=2.5, e1rm_kg=100, set_type=WORKING, reps=3, joint_pain=True
    )
    assert nxt.reason == REASON_PAIN and nxt.load_kg == 92.5 and nxt.plan_index == 1 and nxt.direction == "DECREASE_LOAD"
    # plano acima da carga de dor (top a 90, back-off 76,5 -> 77,5 < 87,5 tambem); sem referencia: so a dor
    sem_ref = live.next_set_load_from_plan(
        [TOP_BACKOFF[1]], [], executed_kg=110, step_kg=2.5, set_type=WORKING, reps=3, joint_pain=True
    )
    assert sem_ref.reason == REASON_PAIN and sem_ref.load_kg == 107.5
    sem_dor = live.next_set_load_from_plan(TOP_BACKOFF, _rec(110), executed_kg=110, step_kg=2.5, set_type=WORKING, reps=3)
    assert sem_dor.reason != REASON_PAIN


def test_aquecimento_extra_nao_consome_a_serie_de_trabalho():
    plano = [
        {"type": "warmup", "load_pct": 50, "load_basis": BASIS_E1RM, "reps_min": 8, "reps_max": 8},
        *TOP_BACKOFF[:2],
    ]
    rows = [{"set_type": "warmup", "weight_kg": 50}, {"set_type": "warmup", "weight_kg": 60}, {"set_type": WORKING, "weight_kg": 110}]
    ptr, matched = live._align(rows, plano)
    assert ptr == 2 and matched[1]["weight_kg"] == 110  # a top e a ancora


def test_dor_sem_carga_do_plano_com_teto_do_par():
    nxt = live.next_set_load_from_plan(
        [TOP_BACKOFF[1]], [], executed_kg=110, step_kg=2.5, max_load_kg=100, set_type=WORKING, reps=3, joint_pain=True
    )
    assert nxt.load_kg == 100.0


def test_strength_plan_index_com_plano_concluido():
    plano = [TOP_BACKOFF[0]]
    cur = _Cursor([{"set_number": 1, "weight_kg": 100, "set_type": WORKING}])
    row = {"set_plan_json": __import__("json").dumps(plano)}
    f = workout_sessions._strength_plan_index
    assert f(cur, 7, row, 2, WORKING, 100, None, False) == 1
    assert f(cur, 7, row, 2, WORKING, 100, object(), False) is None
    assert f(cur, 7, {}, 2, WORKING, 100, None, False) is None


def test_edicao_de_serie_do_meio_nao_ve_as_posteriores():
    linhas = [{"set_number": n, "weight_kg": w, "set_type": k} for n, w, k in ((1, 110, WORKING), (2, 90, BACKOFF), (3, 90, BACKOFF))]
    atual = {"set_number": 1, "weight_kg": 100, "set_type": WORKING}
    recebidas = live.recorded_through(linhas[1:], atual)
    assert [r["set_number"] for r in recebidas] == [1]
    nxt = live.next_planned_set(TOP_BACKOFF, recebidas)
    assert nxt["index"] == 1 and nxt["anchor_executed_kg"] == 100.0  # back-off sobre a top editada
    assert live.planned_rpe_for_set(TOP_BACKOFF, linhas, 2) == 8  # posicao da serie 2 = indice 1


def test_filtro_de_tipos_do_plano():
    plano = [TOP_BACKOFF[0]]  # so top set: so `working` conta
    rows = [{"set_number": 1, "set_type": "warmup", "weight_kg": 40}, {"set_number": 2, "set_type": WORKING, "weight_kg": 100}]
    assert live.plan_position(rows, plano) == 1
    assert live.next_planned_set(plano, rows[:1], e1rm_kg=100)["index"] == 0
    assert live.next_planned_set(plano, rows) is None


def _get_sessao(monkeypatch, sets, *, deload_source=None, plan=None, convention=None, teto=Decimal(90), e1rm=None, prescription=None, intensidade=None):
    import json

    def _intensidade(conn, exercise_id):
        if intensidade is None:
            raise RuntimeError("sem leitura")  # GET cai na carga congelada (sem e1RM)
        return intensidade

    plano = TOP_BACKOFF if plan is None else plan

    class Cur(_Cursor):
        def __init__(self):
            super().__init__([])
            self.etapa = 0

        def fetchone(self):
            return {"id": 1, "deload_source": deload_source}

        def fetchall(self):
            self.etapa += 1
            if self.etapa == 1:
                return [
                    {"id": 7, "sequence": 1, "set_plan_json": json.dumps(plano), "prescription_json": prescription and json.dumps(prescription), "equipment_id": 3, "plan_mapping_id": 5},
                    {"id": 8, "sequence": 2},
                ]
            return sets

    class Conn(_Ctx):
        def cursor(self):
            return cur

    cur = Cur()
    monkeypatch.setattr(workout_sessions, "transaction", lambda: Conn())
    monkeypatch.setattr(workout_sessions, "_session_read_summary", lambda *a: {"id": 1})
    monkeypatch.setattr(workout_sessions, "_strength_pair_inputs_bulk", lambda *a: {7: (Decimal("2.5"), teto)})
    monkeypatch.setattr(workout_sessions, "read_pair_load_convention", lambda *a: convention)
    monkeypatch.setattr(workout_sessions, "_strength_current_e1rm", lambda c, u, pairs, *a: e1rm or {})
    monkeypatch.setattr(
        effective_intensity, "resolve_for_logged_exercises", lambda conn, ids: {i: _intensidade(conn, i) for i in ids}
    )
    return workout_sessions.get_session_detail(1, type("I", (), {"user_id": 1})())


SERIES_GET = [
    {"exercise_id": 7, "set_number": 1, "set_type": WORKING, "weight_kg": Decimal(110), "reps": 3},
    {"exercise_id": 7, "set_number": 2, "set_type": BACKOFF, "weight_kg": Decimal(90), "reps_pending": 1},
]


def test_get_sessao_expoe_posicao_do_servidor(monkeypatch):
    out = _get_sessao(monkeypatch, SERIES_GET)
    # a serie 2 e pendente: so a top conta (indice 1); back-off sobre a ancora 110 = 92,5, no teto 90
    assert [e["strength_current_index"] for e in out["exercises"]] == [1, None]
    assert [e["strength_next_load"] for e in out["exercises"]] == [90.0, None]
    assert [e["strength_plan_active"] for e in out["exercises"]] == [True, False]


def test_get_com_dor_na_top_set_e_igual_ao_post(monkeypatch):
    top = {"exercise_id": 7, "set_number": 1, "set_type": WORKING, "weight_kg": Decimal(100), "reps": 3, "joint_pain": 6}
    out = _get_sessao(monkeypatch, [top])["exercises"][0]["strength_next_load"]
    post = live.next_set_load_from_plan(
        TOP_BACKOFF, _rec(100), executed_kg=100, step_kg=Decimal("2.5"), max_load_kg=Decimal(90),
        set_type=WORKING, reps=3, joint_pain=6,
    )
    assert post.reason == REASON_PAIN
    assert out == post.load_kg == 85.0
    # back-off a 100% da ancora: sem dor mantem 100, com dor reduz um passo (97,5), igual ao POST
    plano = [TOP_BACKOFF[0], {**TOP_BACKOFF[1], "load_pct": 100}]
    sem = _get_sessao(monkeypatch, [{**top, "joint_pain": None}], plan=plano, teto=None)["exercises"][0]["strength_next_load"]
    com = _get_sessao(monkeypatch, [top], plan=plano, teto=None)["exercises"][0]["strength_next_load"]
    assert (sem, com) == (100.0, 97.5)


def test_get_em_deload_segue_o_plano_de_deload(monkeypatch):
    # #508 E5b: 3 series de trabalho -> 2 no deload (top + 1 back-off); back-off sobre a top executada 110
    out = _get_sessao(monkeypatch, SERIES_GET, deload_source="manual", teto=None)
    ex = out["exercises"][0]
    assert ex["strength_plan_active"] is True
    assert ex["strength_current_index"] == 1 and ex["strength_next_load"] == 92.5  # 93,5 -> passo, sem fator


def test_plan_index_no_deload_conta_o_plano_cortado():
    # #508 E5b: TOP_BACKOFF no deload tem 2 series; top + 1 back-off registradas = plano concluido
    cur = _Cursor([{"set_number": 1, "weight_kg": 60, "set_type": WORKING}])
    row = {"set_plan_json": __import__("json").dumps(TOP_BACKOFF), "deload_source": "manual"}
    assert workout_sessions._strength_plan_index(cur, 7, row, 2, BACKOFF, 50, None, False) == 2
    assert workout_sessions._strength_plan_index(cur, 7, {**row, "deload_source": None}, 2, BACKOFF, 50, None, False) is None


def test_serie_expoe_reps_prefill_do_dono():
    item = build_strength_item(TOP_BACKOFF, e1rm_kg=100, step_kg=2.5)
    assert [s["reps_prefill"] for s in item["series"]] == [3, 5, 5]
    assert live.next_planned_set(TOP_BACKOFF, [], frozen_loads=[100, 85, 85])["reps_prefill"] == 3


def test_leitura_em_bloco_do_get_tem_custo_fixo(monkeypatch):
    class Cur(_Ctx):
        def __init__(self):
            self.n = 0
            self.sql = ""

        def execute(self, sql, params=None):
            self.n += 1
            self.sql = sql

        def fetchall(self):
            if "FROM gym_equipment" in self.sql:
                return [{"id": 3, "equipment_id": 9}]
            return [{"old_exercise_id": 5, "canonical_exercise_id": 50}]

    class Conn:
        def cursor(self):
            return cur

    cur = Cur()
    monkeypatch.setattr("app.progression_state.load_equipment_steps", lambda c, ids: {9: Decimal("5")})
    monkeypatch.setattr("app.equipment_load_ceiling.load_user_ceilings", lambda c, u: {(50, 9): Decimal(80)})
    rows = [{"id": i, "equipment_id": 3, "plan_mapping_id": 5} for i in (7, 8, 9)]
    out = workout_sessions._strength_pair_inputs_bulk(Conn(), 1, rows)
    assert cur.n == 2  # 3 exercicios, 2 SELECTs (+ passos e tetos memoizados)
    assert out == {i: (Decimal("5"), Decimal(80)) for i in (7, 8, 9)}


PLANO_AQUEC = [
    {"type": "warmup", "load_pct": 50, "load_basis": BASIS_E1RM, "reps_min": 8, "reps_max": 8},
    *TOP_BACKOFF[:2],
]


def test_aquecimento_pulado_indice_e_ancora():
    rows = [{"set_number": 1, "weight_kg": 110, "set_type": WORKING}]
    assert live.plan_position(rows, PLANO_AQUEC) == 2
    nxt = live.next_planned_set(PLANO_AQUEC, rows, e1rm_kg=100, step_kg=2.5)
    assert nxt["index"] == 2 and nxt["type"] == TYPE_BACK_OFF and nxt["anchor_executed_kg"] == 110.0
    assert live.planned_rpe_for_set(PLANO_AQUEC, rows, 2) == 8


def test_aquecimento_feito_nao_muda():
    rows = [{"set_number": 1, "weight_kg": 50, "set_type": "warmup"}, {"set_number": 2, "weight_kg": 110, "set_type": WORKING}]
    assert live.plan_position(rows[:1], PLANO_AQUEC) == 1
    assert live.plan_position(rows, PLANO_AQUEC) == 2
    assert live.next_planned_set(PLANO_AQUEC, rows, e1rm_kg=100, step_kg=2.5)["anchor_executed_kg"] == 110.0


def test_tipo_avulso_nao_conta_e_backoff_precoce_consome_sem_ancora():
    assert live.plan_position([{"set_type": "drop", "weight_kg": 10}], PLANO_AQUEC) == 0
    rows = [{"set_number": 1, "weight_kg": 80, "set_type": BACKOFF}]
    assert live.plan_position(rows, TOP_BACKOFF) == 1
    assert live.next_planned_set(TOP_BACKOFF, rows)["anchor_executed_kg"] is None


# ---------------------------------------------------------------------------
# Rodada de correcao 1 (E5a): teto de RPE do GET = do POST; janela do e1RM no dono
# ---------------------------------------------------------------------------

PLANO_ANCORA_RPE = [
    {"type": "warmup", "load_pct": 50, "load_basis": BASIS_E1RM, "reps_min": 8, "reps_max": 8},
    {"type": TYPE_TOP_SET, "load_pct": 100, "load_basis": BASIS_ANCHOR, "reps_min": 3, "reps_max": 3, "rpe": 9},
]


def test_get_e_post_com_overlay_que_baixa_o_teto_dao_a_mesma_carga(monkeypatch):
    import json

    from app.domain import effective_intensity
    from app.domain.training_safety import TrainingSafety

    ficha = {"effective_rpe_target": 9, "effective_rpe_ceiling": 10, "failure_allowed": True}
    overlay = TrainingSafety(
        exercise_id=5, equipment_id=9, equipment_exercise_id=None, max_safe_rpe=7, failure_allowed=False, safety_source="user"
    )
    intensidade = effective_intensity.from_prescription(ficha, overlay)
    assert intensidade.ceiling == 7  # o overlay de hoje baixa o teto da ficha (10)
    aquec = {"exercise_id": 7, "set_number": 1, "set_type": "warmup", "weight_kg": Decimal(50), "reps": 8}
    e1rm = {(5, 3): 100.0}

    get = _get_sessao(
        monkeypatch, [aquec], plan=PLANO_ANCORA_RPE, teto=None, e1rm=e1rm, prescription=ficha, intensidade=intensidade
    )["exercises"][0]["strength_next_load"]
    linha = {"mapping_id": 5, "gym_equipment_id": 3, "set_plan_json": json.dumps(PLANO_ANCORA_RPE), "prescription_json": json.dumps(ficha)}
    monkeypatch.setattr(workout_sessions, "_strength_current_e1rm", lambda c, u, pairs, *a: e1rm)
    monkeypatch.setattr(workout_sessions, "load_pair_step_context", lambda c, m, g: PairEngineContext(step_kg=Decimal("2.5")))
    monkeypatch.setattr(workout_sessions, "read_pair_load_ceiling", lambda *a: None)
    monkeypatch.setattr(workout_sessions, "load_published_ruleset", lambda c: workout_sessions.DEFAULT_RULESET)
    _, post = workout_sessions._evaluate_set(
        object(), _Cursor([]), 7, linha, intensidade,
        user_id=1, session_id=1, set_type="warmup", set_number=1, reps=8, weight_kg=Decimal(50), rpe=None,
        joint_pain=None, muscle_pain=None,
    )
    so_ficha = _get_sessao(
        monkeypatch, [aquec], plan=PLANO_ANCORA_RPE, teto=None, e1rm=e1rm, prescription=ficha
    )["exercises"][0]["strength_next_load"]
    assert get == post.load_kg == 82.5
    # leitura de intensidade falha -> sem e1RM: carga congelada (aqui nenhuma), nunca carga sem teto
    assert so_ficha is None
    congelado = _get_sessao(monkeypatch, [aquec], plan=PLANO_ANCORA_RPE, teto=None, e1rm=None, prescription=ficha)
    assert so_ficha == congelado["exercises"][0]["strength_next_load"]


def test_get_com_leitura_de_intensidade_falha_cai_no_congelado(monkeypatch):
    aquec = {"exercise_id": 7, "set_number": 1, "set_type": "warmup", "weight_kg": Decimal(50), "reps": 8}
    presc = {"effective_rpe_ceiling": 10, "set_plan_loads": None}
    frozen = live.read_plan(__import__("json").dumps(PLANO_ANCORA_RPE), None)[1]
    esperado = live.next_planned_set(PLANO_ANCORA_RPE, [{"weight_kg": 50, "set_type": "warmup", "set_number": 1}], frozen_loads=frozen)
    esperado = None if esperado is None else esperado["load_kg"]
    get = _get_sessao(monkeypatch, [aquec], plan=PLANO_ANCORA_RPE, teto=None, e1rm={(5, 3): 100.0}, prescription=presc)
    assert get["exercises"][0]["strength_next_load"] == esperado


def test_get_com_leitura_de_intensidade_falha_devolve_a_carga_congelada_nao_nula(monkeypatch):
    aquec = {"exercise_id": 7, "set_number": 1, "set_type": "warmup", "weight_kg": Decimal(50), "reps": 8}
    presc = {"effective_rpe_ceiling": 10, "series": [{"load_kg": 40.0}, {"load_kg": 77.5}]}
    get = _get_sessao(monkeypatch, [aquec], plan=PLANO_ANCORA_RPE, teto=None, e1rm={(5, 3): 100.0}, prescription=presc)
    # congelado (77,5), nao o recalculado pelo e1RM 100 (82,5)
    assert get["exercises"][0]["strength_next_load"] == 77.5


def test_get_com_leitura_do_e1rm_falha_cai_no_congelado(monkeypatch):
    aquec = {"exercise_id": 7, "set_number": 1, "set_type": "warmup", "weight_kg": Decimal(50), "reps": 8}
    com = _get_sessao(monkeypatch, [aquec], plan=PLANO_ANCORA_RPE, teto=None, e1rm={(5, 3): 100.0}, intensidade=INTENSIDADE)
    sem = _get_sessao(monkeypatch, [aquec], plan=PLANO_ANCORA_RPE, teto=None, e1rm={}, intensidade=INTENSIDADE)
    assert com["exercises"][0]["strength_next_load"] is not None
    assert sem["exercises"][0]["strength_next_load"] is None  # sem e1RM e sem congelado


def test_janela_do_e1rm_termina_na_vespera_do_dia_da_sessao():
    from datetime import date, datetime

    assert live.e1rm_window_end(date(2026, 12, 17), None) == date(2026, 12, 16)
    assert live.e1rm_window_end(None, datetime(2026, 12, 17, 23, 30)) == date(2026, 12, 16)
    assert live.e1rm_window_end(None, "2026-12-17T08:00:00") == date(2026, 12, 16)
    assert live.e1rm_window_end("2026-12-17", None) == date(2026, 12, 16)
    assert live.e1rm_window_end(date(2026, 12, 17), datetime(2026, 12, 18, 1, 0)) == date(2026, 12, 16)  # local_date vence
    assert live.e1rm_window_end(None, None) is None and live.e1rm_window_end("lixo", None) is None


def test_leitura_do_e1rm_usa_a_janela_do_dono_e_cai_no_congelado_sem_data(monkeypatch):
    from datetime import date

    from app import equipment_load_ceiling
    from app.intelligence.dashboard import exposure_service

    par = type("P", (), {"exercise_id": 50, "equipment_id": 9})()
    monkeypatch.setattr(equipment_load_ceiling, "resolve_pairs", lambda c, keys: {(5, 3): par})
    vistos = []
    monkeypatch.setattr(
        exposure_service, "current_e1rm_by_pair", lambda c, u, pairs, today: vistos.append(today) or {(50, 9): 100.0}
    )

    def conn(dia):
        class Cur(_Cursor):
            def fetchone(self):
                return dia

        class Conn:
            def cursor(self):
                return Cur([])

        return Conn()

    out = workout_sessions._strength_current_e1rm(conn({"local_date": None, "started_at": "2026-12-17 08:00:00"}), 1, [(5, 3)], 1)
    assert out == {(5, 3): 100.0} and vistos == [date(2026, 12, 16)]
    assert workout_sessions._strength_current_e1rm(conn({}), 1, [(5, 3)], 1) == {}
