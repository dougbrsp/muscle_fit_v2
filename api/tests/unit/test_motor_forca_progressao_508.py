"""Motor de forca (#508, entrega 5a): progressao da ancora pelo e1RM atual.

A carga da top set sai do e1RM da top set executada (dono `domain/e1rm`) pela regra RPE x reps
da propria top set, arredondada ao passo; o Modo Treino recalcula com o e1RM lido a cada
requisicao e cai na carga congelada sem ele. Rodar:
cd api && python -m pytest tests/unit/test_motor_forca_progressao_508.py
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal

from app import workout_sessions
from app.domain.e1rm import reliable_e1rm
from app.domain.progression_engine import load_increment, round_to_equipment_step
from app.domain.strength import live
from app.domain.strength.generation import build_strength_item
from app.domain.strength.prescription import resolve_set_loads
from app.domain.strength.set_plan import BASIS_ANCHOR, BASIS_E1RM, TYPE_BACK_OFF, TYPE_TOP_SET, TYPE_WARMUP, TYPE_WORK
from app.domain.strength.structures import STRUCTURES
from app.engine_decision_context import PairEngineContext, safe_read
from app.equipment_load_ceiling import ResolvedPair
from app.set_types import WARMUP, WORKING
from tests.unit.test_motor_forca_sessao_508 import _Cursor, _get_sessao
from tests.unit.test_next_set_load_facts_sessao import INTENSIDADE

D = Decimal
_INC = load_increment(is_compound=True)  # passo 2,5 kg

# Alvo do usuario: 1 x 3 @ RPE 8, back-off 85% da ancora.
ALVO = [
    {"type": TYPE_TOP_SET, "load_pct": 100, "load_basis": BASIS_ANCHOR, "reps_min": 3, "reps_max": 3, "rpe": 8},
    {"type": TYPE_BACK_OFF, "load_pct": 85, "load_basis": BASIS_ANCHOR, "reps_min": 5, "reps_max": 5},
]
E1RM_RPE7 = reliable_e1rm(100, 3, 7)  # top set feita: 100 kg x 3 @ RPE 7 (mais leve que o alvo)
E1RM_RPE9 = reliable_e1rm(100, 3, 9)  # top set feita: 100 kg x 3 @ RPE 9 (mais pesada que o alvo)


def test_exemplos_do_usuario():
    assert resolve_set_loads(ALVO, e1rm_kg=D(str(E1RM_RPE7)), increment=_INC)[0] == D("102.5")
    assert resolve_set_loads(ALVO, e1rm_kg=D(str(E1RM_RPE9)), increment=_INC)[0] == D("97.5")


def test_back_off_parte_da_ancora_calculada():
    # 85% de 102,5 = 87,125 -> 87,5
    assert resolve_set_loads(ALVO, e1rm_kg=D(str(E1RM_RPE7)), increment=_INC) == [D("102.5"), D("87.5")]


def test_sem_e1rm_a_ancora_fica_none():
    assert resolve_set_loads(ALVO, increment=_INC) == [None, None]
    sem_rpe = [{k: v for k, v in ALVO[0].items() if k != "rpe"}, ALVO[1]]
    assert resolve_set_loads(sem_rpe, e1rm_kg=D("120"), increment=_INC) == [None, None]


def test_preset_top_back_off_tem_carga_na_top_set_e_back_off_derivado():
    preset = STRUCTURES["top_back_off"]["sets"]
    item = build_strength_item(preset, e1rm_kg=E1RM_RPE7, step_kg=2.5)
    loads = [s["load_kg"] for s in item["series"]]
    assert loads[0] is not None and item["load_target_kg"] == loads[0]
    back_off = round_to_equipment_step(preset[1]["load_pct"] / 100 * loads[0], 2.5)
    assert loads[1:] == [back_off] * (len(preset) - 1)
    # sem e1RM: segue sem carga (o usuario digita)
    assert [s["load_kg"] for s in build_strength_item(preset, step_kg=2.5)["series"]] == [None] * len(preset)


def test_ancora_executada_continua_valendo_para_o_back_off():
    nxt = live.next_planned_set(ALVO, [{"weight_kg": 110, "set_type": "working"}], e1rm_kg=E1RM_RPE7, step_kg=2.5)
    assert nxt["index"] == 1 and nxt["anchor_executed_kg"] == 110.0 and nxt["load_kg"] == 92.5  # 93,5


def test_teto_de_carga_do_par_corta_a_ancora_calculada():
    nxt = live.next_planned_set(ALVO, [], e1rm_kg=E1RM_RPE7, step_kg=2.5, max_load_kg=D(100))
    assert nxt["load_kg"] == 100.0


# --- Modo Treino: segunda sessao recalcula (GET e POST) ---------------------

PAR = (5, 3)  # (mapping_id, gym_equipment_id) do exercicio no fixture do GET
CONGELADO = {"series": [{"load_kg": 100}, {"load_kg": 85}]}


def _post_apos_aquecimento(monkeypatch, plano, e1rm_por_par, intensidade=INTENSIDADE):
    """POST de um aquecimento: a proxima serie do plano e a top set."""
    monkeypatch.setattr(workout_sessions, "_strength_current_e1rm", lambda c, u, pairs, *a: e1rm_por_par)
    monkeypatch.setattr(workout_sessions, "load_pair_step_context", lambda c, m, g: PairEngineContext(step_kg=2.5))
    monkeypatch.setattr(workout_sessions, "read_pair_load_ceiling", lambda *a: None)
    monkeypatch.setattr(workout_sessions, "load_published_ruleset", lambda c: workout_sessions.DEFAULT_RULESET)
    linha = {"mapping_id": PAR[0], "gym_equipment_id": PAR[1], "set_plan_json": json.dumps(plano),
             "prescription_json": json.dumps({"series": [{"load_kg": 50}, *CONGELADO["series"]]})}
    _, nxt = workout_sessions._evaluate_set(
        object(), _Cursor([]), 1, linha, intensidade,
        user_id=1, session_id=1, set_type=WARMUP, set_number=1, reps=5, weight_kg=D(50), rpe=None,
        joint_pain=None, muscle_pain=None,
    )
    return nxt


def _post_apos_aquecimento_linha(monkeypatch, linha, e1rm_por_par):
    monkeypatch.setattr(workout_sessions, "_strength_current_e1rm", lambda c, u, pairs, *a: e1rm_por_par)
    monkeypatch.setattr(workout_sessions, "load_pair_step_context", lambda c, m, g: PairEngineContext(step_kg=2.5))
    monkeypatch.setattr(workout_sessions, "read_pair_load_ceiling", lambda *a: None)
    monkeypatch.setattr(workout_sessions, "load_published_ruleset", lambda c: workout_sessions.DEFAULT_RULESET)
    _, nxt = workout_sessions._evaluate_set(
        object(), _Cursor([{"weight_kg": D(80), "set_type": WORKING, "set_number": 1}]), 1, linha, INTENSIDADE,
        user_id=1, session_id=1, set_type=WORKING, set_number=1, reps=8, weight_kg=D(80), rpe=D(8),
        joint_pain=None, muscle_pain=None,
    )
    return nxt


def test_segunda_sessao_recalcula_no_get_e_no_post(monkeypatch):
    aquec = [{"type": TYPE_WARMUP, "load_pct": 50, "load_basis": BASIS_E1RM, "reps_min": 5, "reps_max": 5}, *ALVO]
    for e1rm, esperado in ((E1RM_RPE7, 102.5), (E1RM_RPE9, 97.5)):
        get = _get_sessao(monkeypatch, [], plan=ALVO, teto=None, e1rm={PAR: e1rm}, prescription=CONGELADO, intensidade=INTENSIDADE)
        assert get["exercises"][0]["strength_next_load"] == esperado
        post = _post_apos_aquecimento(monkeypatch, aquec, {PAR: e1rm})
        assert post.plan_index == 1 and post.load_kg == esperado


def test_sem_e1rm_cai_no_congelado(monkeypatch):
    get = _get_sessao(monkeypatch, [], plan=ALVO, teto=None, e1rm={}, prescription=CONGELADO, intensidade=INTENSIDADE)
    assert get["exercises"][0]["strength_next_load"] == 100.0
    aquec = [{"type": TYPE_WARMUP, "load_pct": 50, "load_basis": BASIS_E1RM, "reps_min": 5, "reps_max": 5}, *ALVO]
    assert _post_apos_aquecimento(monkeypatch, aquec, {}).load_kg == 100.0


# --- Leitura do e1RM atual (helper unico das rotas) --------------------------


class _ConnDia:
    """Conexao falsa: a sessao tem `local_date` (ou so `started_at`)."""

    def __init__(self, local_date, started_at=None):
        self.row = {"local_date": local_date, "started_at": started_at}

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        pass

    def fetchone(self):
        return self.row


def test_leitura_termina_na_vespera_do_dia_da_sessao_nao_no_relogio(monkeypatch):
    pedidos = []
    monkeypatch.setattr("app.equipment_load_ceiling.resolve_pairs", lambda c, pairs: {(5, 3): ResolvedPair(50, 9)})
    monkeypatch.setattr(
        "app.intelligence.dashboard.exposure_service.current_e1rm_by_pair",
        lambda c, u, pairs, today: pedidos.append(today) or {},
    )
    # sessao iniciada ontem e ainda aberta hoje: vale o dia dela; sem local_date, o dia de started_at
    workout_sessions._strength_current_e1rm(_ConnDia(date(2026, 12, 16)), 1, [(5, 3)], 9)
    workout_sessions._strength_current_e1rm(_ConnDia(None, datetime(2026, 12, 16, 23, 50)), 1, [(5, 3)], 9)
    assert pedidos == [date(2026, 12, 15)] * 2


def test_serie_de_trabalho_confirmada_nao_muda_a_carga_em_pct_do_e1rm(monkeypatch):
    plano = [{"type": TYPE_WORK, "load_pct": 80, "load_basis": BASIS_E1RM, "reps_min": 8, "reps_max": 8}] * 3
    feita = [{"exercise_id": 7, "set_number": 1, "set_type": WORKING, "weight_kg": D(80), "reps": 8, "rpe": 8}]
    depois = _get_sessao(monkeypatch, feita, plan=plano, teto=None, e1rm={PAR: 100.0}, intensidade=INTENSIDADE)["exercises"][0]
    # o e1RM lido exclui a propria sessao (vespera): 80% de 100 segue 80 apos a serie; GET == POST
    linha = {"mapping_id": PAR[0], "gym_equipment_id": PAR[1], "set_plan_json": json.dumps(plano), "prescription_json": None}
    post = _post_apos_aquecimento_linha(monkeypatch, linha, {PAR: 100.0})
    assert depois["strength_next_load"] == post.load_kg == 80.0


def test_leitura_traduz_o_par_para_o_canonico(monkeypatch):
    pedidos = []
    monkeypatch.setattr("app.equipment_load_ceiling.resolve_pairs", lambda c, pairs: {(5, 3): ResolvedPair(50, 9)})
    monkeypatch.setattr(
        "app.intelligence.dashboard.exposure_service.current_e1rm_by_pair",
        lambda c, u, pairs, today: pedidos.append((list(pairs), today)) or {(50, 9): 120.0},
    )
    out = workout_sessions._strength_current_e1rm(_ConnDia(date(2026, 12, 17)), 1, [(5, 3), (None, 3)], 9)
    assert out == {(5, 3): 120.0} and pedidos == [([(50, 9)], date(2026, 12, 16))]


def test_par_nao_resolvido_ou_sem_par_nao_le_nada(monkeypatch):
    monkeypatch.setattr("app.equipment_load_ceiling.resolve_pairs", lambda c, pairs: {})
    assert workout_sessions._strength_current_e1rm(object(), 1, [(5, 3)], 9) == {}
    assert workout_sessions._strength_current_e1rm(object(), 1, [(None, None)], 9) == {}


def test_falha_na_leitura_vira_dict_vazio(monkeypatch):
    def boom(*a):
        raise RuntimeError("banco fora")

    monkeypatch.setattr("app.equipment_load_ceiling.resolve_pairs", boom)
    assert safe_read(workout_sessions._strength_current_e1rm, object(), 1, [(5, 3)], default={}) == {}


def test_teto_de_rpe_corta_o_rpe_antes_da_carga_da_ancora(monkeypatch):
    # plano @8 com teto 7: a ancora sai do RPE 7 (e1RM 120 / Epley(3, RIR 3) = 100), no GET e no POST
    assert live.next_planned_set(ALVO, [], e1rm_kg=E1RM_RPE7, step_kg=2.5, rpe_ceiling=7)["load_kg"] == 100.0
    # P3: o RPE da proxima serie e o da serie planejada, ambos cortados pelo mesmo teto
    cortado = live.next_planned_set(ALVO, [], e1rm_kg=E1RM_RPE7, step_kg=2.5, rpe_ceiling=7)["rpe"]
    assert cortado == live.planned_rpe_for_set(ALVO, [], 1, ceiling=7) == 7
    presc = {**CONGELADO, "effective_rpe_ceiling": 7}
    get = _get_sessao(monkeypatch, [], plan=ALVO, teto=None, e1rm={PAR: E1RM_RPE7}, prescription=presc, intensidade=replace(INTENSIDADE, ceiling=7))
    assert get["exercises"][0]["strength_next_load"] == 100.0
    aquec = [{"type": TYPE_WARMUP, "load_pct": 50, "load_basis": BASIS_E1RM, "reps_min": 5, "reps_max": 5}, *ALVO]
    post = _post_apos_aquecimento(monkeypatch, aquec, {PAR: E1RM_RPE7}, replace(INTENSIDADE, ceiling=7))
    assert post.load_kg == 100.0 and post.planned_rpe == 7
