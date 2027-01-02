"""#706: a ficha grava em `progression_note` o texto do dono
(`prescription_service.progression_note`), nunca o `reason` técnico do motor.

Roda `prescribe_pairs` e o motor REAIS nos quatro caminhos (rascunho e
congelamento dos Modos A e B); só o banco e o contexto da geração são falsos."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest

import app.generation as generation
from app import db, equipment_recommender, progression_state as ps, services, workout_plan_ai
from app.domain import prescription_service as svc
from app.domain import progression_engine as pe
from app.domain.exercise_briefing import describe_adjustment
from app.domain.training_goal import goal_value
from app.generation import deterministic_prescription as dp
from app.generation import freeze_mode_a, freeze_mode_b, mode_a, mode_b
from app.intelligence import candidate_exercise_provider, template_volume_planner, template_volume_validator
from tests.unit import test_mode_b_alternativas as alt

EX, EQ, GYM_EQ, GID = alt.DIRETA, alt.BARRA, alt.BARRA + 1000, 5
NOW = datetime(2026, 12, 29, 10, 0)
SEM_HISTORICO = "Sem histórico neste equipamento — comece conservador dentro da faixa prescrita."


def _trilha(load: Any = 40, executada: bool = True, **extra: Any) -> pe.TrackState:
    return pe.TrackState(
        exercise_id=EX,
        equipment_id=EQ,
        muscle_group_id=GID,
        working_load_kg=None if load is None else Decimal(load),
        last_executed_at=datetime(2026, 12, 15, 10, 0) if executada else None,
        **extra,
    )


def _grupo(acao: str, goal: str) -> pe.GroupState:
    return replace(pe.new_group_state(GID, NOW, goal), pending_action=acao)


def _banco(monkeypatch, *, trilha=None, acao=None, status=None, teto=None, e1rm=None, goal=None, gym=None):
    """Mundo da geração: o que `prescribe_pairs` e os quatro caminhos leem."""
    alt._prescricao_real(monkeypatch, {})
    goal = goal_value(goal)
    monkeypatch.setattr(ps, "load_tracks", lambda c, uid: {trilha.key: trilha} if trilha else {})
    grupos = {(GID, goal): _grupo(acao, goal)} if acao else {}
    monkeypatch.setattr(ps, "load_all_group_states", lambda c, uid: grupos)
    monkeypatch.setattr(ps, "load_user_load_ceilings", lambda c, uid: {(EX, EQ): Decimal(teto)} if teto else {})
    monkeypatch.setattr(dp, "current_e1rm_for_requests", lambda *a: {(EX, EQ): e1rm} if e1rm else {})
    contrato = pe.ReadinessContract(muscle_group_id=GID, status=status) if status else None
    prontidao = {GID: contrato} if contrato else {}
    contextos = {GYM_EQ: gym} if gym else {}
    monkeypatch.setattr(generation, "deterministic_enabled", lambda: True)
    for modulo in (freeze_mode_a, freeze_mode_b):
        monkeypatch.setattr(modulo, "equipment_by_gym_equipment", lambda c, ids: {})
        monkeypatch.setattr(modulo, "gym_contexts_by_gym_equipment", lambda c, ids: contextos)
        monkeypatch.setattr(modulo, "projected_readiness", lambda *a: prontidao)
        monkeypatch.setattr(modulo, "coherent_equipment_id", lambda *a: EQ)
    monkeypatch.setattr(mode_a, "gym_contexts_by_gym_equipment", lambda c, ids: contextos)
    monkeypatch.setattr(mode_a, "readiness_by_group", lambda projecao: prontidao)
    monkeypatch.setattr(mode_b, "readiness_by_group", lambda projecao: prontidao)


def _linha(goal=None, measure=None) -> dict[str, Any]:
    return {
        "workout_plan_exercise_id": 900,
        "mapping_id": EX,
        "preferred_equipment_id": GYM_EQ,
        "muscle_group_id": GID,
        "sets_count": 3,
        "reps_target": "8-12",
        "rpe_target": "8",
        "load_target": None,
        "training_goal": goal,
        "measure": measure,
    }


def _congelar(monkeypatch, modulo, goal=None, measure=None) -> dict[str, Any]:
    plano = {"id": 55, "user_id": 1, "plan_date": date(2026, 12, 29), "plan_time": None, "template_id": 36}
    monkeypatch.setattr(modulo, "_plan_context", lambda c, pid: {**plano, "items": []})
    if modulo is freeze_mode_b:
        item = alt._item(EX, EQ, 1)
        monkeypatch.setattr(modulo, "match_rows_to_model_items", lambda c, rows, items: {900: item})
    congelar = modulo.freeze_mode_b if modulo is freeze_mode_b else modulo.freeze_mode_a
    return congelar(
        object(), 55, [_linha(goal, measure)], user_id=1, safety_by_row={}, source="PLAN_CREATED", frozen_at=NOW
    )[900]


def _rascunho_b(monkeypatch, goal=None, measure=None, gym=None) -> dict[str, Any]:
    item = {**alt._item(EX, EQ, 1), "training_goal": goal, "measure": measure}
    with monkeypatch.context() as m:
        if gym:  # `_gerar` instala "sem academia"; o caso com academia vale por cima
            real = dp.prescribe_pairs

            def prescrever(conn, uid, pedidos, **k):
                return real(conn, uid, [replace(p, gym_context=gym) for p in pedidos], **k)
        else:
            prescrever = dp.prescribe_pairs
        draft, _conn, _ = alt._gerar(m, [item], prescribe=prescrever)
    return draft["exercises"][0]


def _rascunho_a(monkeypatch) -> dict[str, Any]:
    orcamento = SimpleNamespace(
        muscle_group_id=GID, muscle_group_name="Quadríceps", recovery_status="READY", is_excluded=False,
        prioritize=False, target=3.0, target_min=3.0, target_max=10.0, target_weekly=10.0, realized=0.0,
        planned=0.0, reps_target=None, rpe_target="8", deficit=lambda r: 0.0, as_dict=lambda r: {},
    )
    candidato = mode_a.Candidate(
        exercise_id=EX, exercise_name="Rosca", equipment_id=EQ, equipment_name="Barra",
        gym_equipment_id=GYM_EQ, amazfit_name=None, last_used_by_user_at=None, stars=3, stimulus={GID: 1.0}, fatigue={}, is_compound=False,
    )

    @contextmanager
    def transacao():
        yield object()

    contexto = SimpleNamespace(slots=[{}], muscle_targets={}, recovery_state={})
    monkeypatch.setattr(db, "transaction", transacao)
    monkeypatch.setattr(template_volume_planner, "build_template_cycle_context", lambda *a, **k: contexto)
    monkeypatch.setattr(template_volume_planner, "build_template_volume_plan", lambda *a: [orcamento])
    monkeypatch.setattr(mode_a, "_user_today", lambda uid: NOW.date())
    monkeypatch.setattr(mode_a, "resolve_window", lambda *a: SimpleNamespace(
        days=7, start=NOW.date(), end=NOW.date(), as_dict=lambda: {}))
    monkeypatch.setattr(mode_a, "realized_activation", lambda *a, **k: {})
    monkeypatch.setattr(mode_a, "projected_slot_ids", lambda *a, **k: [])
    monkeypatch.setattr(mode_a, "planned_activation", lambda *a: {})
    monkeypatch.setattr(mode_a, "build_group_budgets", lambda *a: [orcamento])
    monkeypatch.setattr(workout_plan_ai, "gather_ficha_context", lambda *a: {})
    monkeypatch.setattr(workout_plan_ai, "resolve_gym_name", lambda *a: None)
    monkeypatch.setattr(workout_plan_ai, "project_recovery_for_date", lambda *a, **k: [])
    monkeypatch.setattr(workout_plan_ai, "reconcile_with_gym_catalog", lambda ex, rec: (ex, [], []))
    monkeypatch.setattr(equipment_recommender, "recommend_all", lambda *a, **k: {})
    monkeypatch.setattr(candidate_exercise_provider, "build_ranked_candidate_matrix", lambda *a: {})
    monkeypatch.setattr(mode_a, "_candidates_from_matrix", lambda *a: {GID: [candidato]})
    seguranca = {(EX, EQ): mode_a.ts.build_training_safety(exercise_id=EX)}
    monkeypatch.setattr(mode_a.ts, "resolve_training_safety_bulk", lambda *a: seguranca)
    monkeypatch.setattr(mode_a, "_load_redundancy", lambda *a: {})
    monkeypatch.setattr(template_volume_validator, "order_exercises_by_fatigue", lambda ex, p: ex)
    draft = mode_a.generate_plan_draft_from_template_a(
        template={"id": 1, "name": "M"}, slot={"id": 2, "name": "A", "sequence": 1, "items": []},
        gym_id=1, gym_name=None, plan_date=None, user_id=1,
    )
    return draft["exercises"][0]


CASOS = {
    "sem_trilha": ({}, SEM_HISTORICO),
    "trilha_sem_execucao": ({"trilha": _trilha(None, executada=False)}, SEM_HISTORICO),
    "executada_sem_carga": ({"trilha": _trilha(None)}, svc.NO_SUGGESTED_LOAD_NOTE),
    "dose_reduzida_sem_carga": ({"trilha": _trilha(None), "status": "REDUCED_DOSE"}, svc.NO_SUGGESTED_LOAD_NOTE),
    "sem_trabalho_direto_nunca_executado": ({"status": "NO_DIRECT_WORK"}, pe.NO_DIRECT_WORK_NO_LOAD_REASON),
    "manter": ({"trilha": _trilha()}, "Manter carga e faixa de repetições"),
    "sem_trabalho_direto": ({"trilha": _trilha(), "status": "NO_DIRECT_WORK"}, pe.NO_DIRECT_WORK_REASON),
    "sem_trabalho_direto_sem_carga": (
        {"trilha": _trilha(None), "status": "NO_DIRECT_WORK"},
        pe.NO_DIRECT_WORK_NO_LOAD_REASON,
    ),
    "dose_reduzida": ({"trilha": _trilha(), "status": "REDUCED_DOSE"}, "Dose reduzida pela recuperação"),
    "teto": ({"trilha": _trilha(), "teto": 40}, pe.EQUIPMENT_LOAD_CEILING_NOTE),
    "aumento": ({"trilha": _trilha(), "acao": pe.INCREASE_LOAD}, "Aumentar carga: +"),
    "reducao": ({"trilha": _trilha(), "acao": pe.DECREASE_LOAD}, "Reduzir carga: −"),
    "faixa_10_12": ({"trilha": _trilha(), "acao": pe.SET_REP_RANGE_10_12}, "Definir faixa de 10 a 12"),
    "calibracao": (
        {"trilha": _trilha(gym_context=1, load_status=pe.CALIBRATION), "gym": 1},
        svc.CONTEXT_CALIBRATION_NOTE,
    ),
    "outra_academia": ({"trilha": _trilha(gym_context=2), "gym": 1}, svc.OTHER_GYM_START_NOTE),
    "outra_academia_teto": (
        {"trilha": _trilha(gym_context=2), "gym": 1, "teto": 30},
        pe.EQUIPMENT_LOAD_CEILING_START_NOTE,
    ),
    "forca_outra_academia_teto": (
        {"trilha": _trilha(80, gym_context=2, training_goal="strength"), "goal": "strength", "gym": 1,
         "e1rm": 123.33, "teto": 60},
        pe.EQUIPMENT_LOAD_CEILING_START_NOTE,
    ),
    "forca_1rm": (
        {"trilha": _trilha(80, training_goal="strength"), "goal": "strength", "e1rm": 123.33},
        svc.STRENGTH_E1RM_NOTE,
    ),
}


@pytest.mark.parametrize("caso", CASOS)
def test_quatro_caminhos_gravam_o_texto_do_dono(monkeypatch, caso):
    mundo, esperado = CASOS[caso]
    goal, gym = mundo.get("goal"), mundo.get("gym")
    _banco(monkeypatch, **mundo)
    for modulo in (freeze_mode_a, freeze_mode_b):
        snapshot = _congelar(monkeypatch, modulo, goal)
        assert snapshot["progression_note"].startswith(esperado), (modulo.__name__, snapshot["progression_note"])
        assert "Criterios" not in snapshot["progression_note"]
    assert _rascunho_b(monkeypatch, goal, gym=gym)["progression_note"].startswith(esperado)
    nota_a = _rascunho_a(monkeypatch)["progression_note"] if caso_no_modo_a(caso) else esperado
    assert nota_a.startswith(esperado)


def caso_no_modo_a(caso: str) -> bool:
    # o Modo A não põe no rascunho item sem trabalho direto, e o objetivo vem do Modelo
    return not caso.startswith(("sem_trabalho_direto", "forca_"))


@pytest.mark.parametrize("modulo", [freeze_mode_a, freeze_mode_b])
@pytest.mark.parametrize("caso", CASOS)
def test_snapshot_so_muda_a_nota_e_reason_segue_tecnico(monkeypatch, modulo, caso):
    mundo = CASOS[caso][0]
    _banco(monkeypatch, **mundo)
    novo = _congelar(monkeypatch, modulo, mundo.get("goal"))
    with monkeypatch.context() as m:  # como era antes: a nota recebia o `reason`
        m.setattr(modulo, "sheet_progression_note", lambda p, *a: p.decision.reason)
        antes = _congelar(monkeypatch, modulo, mundo.get("goal"))
    assert novo["reason"] == antes["reason"] == antes["progression_note"]
    assert {**novo, "progression_note": None} == {**antes, "progression_note": None}


@pytest.mark.parametrize("measure", ["reps", "max_reps", "duration"])
def test_nota_da_ficha_nao_cita_faixa_numerica(monkeypatch, measure):
    # a linha pede outra faixa (a do Modelo) ou é por tempo; a do motor é a do grupo
    _banco(monkeypatch)
    for nota in (
        _congelar(monkeypatch, freeze_mode_b, measure=measure)["progression_note"],
        _rascunho_b(monkeypatch, measure=measure)["progression_note"],
    ):
        # #754: fora de `reps` a linha não tem faixa, nem sem histórico
        assert nota == (SEM_HISTORICO if measure == "reps" else svc.NO_SUGGESTED_LOAD_NOTE)


@pytest.mark.parametrize("measure", ["max_reps", "duration"])
def test_item_sem_alvo_de_reps_ja_executado_sem_carga(monkeypatch, measure):
    _banco(monkeypatch, trilha=_trilha(None))
    for nota in (
        _congelar(monkeypatch, freeze_mode_b, measure=measure)["progression_note"],
        _rascunho_b(monkeypatch, measure=measure)["progression_note"],
    ):
        assert nota == svc.NO_SUGGESTED_LOAD_NOTE


@pytest.mark.parametrize(
    "mundo, esperado",
    [
        ({"trilha": _trilha(None)}, svc.NO_SUGGESTED_LOAD_NOTE),
        ({"trilha": _trilha(None, executada=False)}, svc.NO_HISTORY_NOTE),
        ({"status": "NO_DIRECT_WORK"}, pe.NO_DIRECT_WORK_NO_LOAD_REASON),
    ],
    ids=["executado_sem_carga", "nunca_executado", "nunca_executado_sem_trabalho_direto"],
)
def test_sugestao_das_outras_telas_sem_carga_nao_finge_falta_de_historico(monkeypatch, mundo, esperado):
    _banco(monkeypatch, **mundo)
    monkeypatch.setattr(ps, "load_equipment_steps", lambda c, ids: {})
    prontidao = {GID: pe.ReadinessContract(muscle_group_id=GID, status=mundo["status"])} if "status" in mundo else {}
    sugestao = svc.suggest_for_pairs(object(), 1, [svc.PairQuery(EX, EQ)], readiness=prontidao, logs=[])[(EX, EQ)]
    assert svc.progression_note(sugestao).startswith(esperado)


def test_briefing_mostra_a_nota_na_ficha_nova_e_o_motivo_na_antiga(monkeypatch):
    _banco(monkeypatch, trilha=_trilha())
    nova = _congelar(monkeypatch, freeze_mode_b)
    assert describe_adjustment(nova)["reason"] == nova["progression_note"] != nova["reason"]
    antiga = {**nova, "progression_note": nova["reason"]}
    assert describe_adjustment(antiga)["reason"] == nova["reason"]
    sem_nota = {**nova, "progression_note": None}
    assert describe_adjustment(sem_nota)["reason"] == nova["reason"]


def _teto(estado: str) -> dict[str, Any]:
    return {pe.EVIDENCE_EQUIPMENT_LOAD_CEILING: estado}


_ADIADA = {pe.EVIDENCE_TRANSITION_DEFERRED: True}


@pytest.mark.parametrize(
    "decisao, esperado",
    [
        ({"decision": pe.INCREASE_LOAD}, svc.STRENGTH_E1RM_NOTE),
        ({"decision": pe.DECREASE_LOAD}, svc.STRENGTH_E1RM_NOTE),
        ({"decision": pe.HOLD}, svc.STRENGTH_E1RM_NOTE),
        ({"evidence": _ADIADA}, svc.STRENGTH_E1RM_NOTE),
        ({"evidence": _teto(pe.EQUIPMENT_CEILING_REACHED)}, pe.EQUIPMENT_LOAD_CEILING_NOTE),
        ({"evidence": {**_ADIADA, **_teto(pe.EQUIPMENT_CEILING_REACHED)}}, pe.EQUIPMENT_LOAD_CEILING_NOTE),
        ({"evidence": _teto(pe.EQUIPMENT_CEILING_LIMITED)}, pe.EQUIPMENT_LOAD_CEILING_LIMITED_NOTE),
        ({"decision": pe.ADD_SET}, "Acrescentar série"),
    ],
)
def test_forca_so_o_teto_vence_o_texto_de_percentual_do_1rm(decisao, esperado):
    evidencia = {pe.EVIDENCE_STRENGTH_E1RM_LOAD: {"suggested_kg": 100}, **decisao.get("evidence", {})}
    sugestao = svc.PairSuggestion(
        exercise_id=EX,
        equipment_id=EQ,
        decision={"decision": pe.HOLD, **decisao, "evidence": evidencia},
        suggested_load_kg=100.0,
        load_source=None,
        load_increment_kg=2.5,
    )
    nota = svc.progression_note(sugestao)
    assert nota.startswith(esperado), nota


@pytest.mark.parametrize("code", [pe.ADD_SET, pe.APPLY_TECHNIQUE, pe.SET_REP_RANGE_10_12])
@pytest.mark.parametrize(
    "decisao, load_source",
    [
        ({"evidence": {pe.EVIDENCE_CONTEXT_CALIBRATION: pe.CALIBRATION_CODE_CONTEXT}}, None),
        ({"evidence": {pe.EVIDENCE_CONTEXT_CALIBRATION: pe.CALIBRATION_CODE_START_OTHER_GYM}}, None),
        ({}, svc.LOAD_SOURCE_OTHER_GYM_START),
    ],
    ids=["calibracao", "outra_academia_ficha", "outra_academia_load_source"],
)
def test_sem_carga_em_calibracao_nao_manda_manter_carga(code, decisao, load_source):
    # o motor hoje só calibra com carga na trilha; a condição não depende disso
    sugestao = svc.PairSuggestion(
        exercise_id=EX,
        equipment_id=EQ,
        decision={"decision": code, **decisao},
        suggested_load_kg=None,
        load_source=load_source,
        load_increment_kg=2.5,
        track_executed=True,
    )
    assert svc.progression_note(sugestao) == svc.NO_SUGGESTED_LOAD_NOTE


# --- #709: a sugestão ao vivo lê a calibração que o motor decidiu; 0 kg não é carga ---
def _sugestao(monkeypatch, gym=None, logs=(), status=None, measure=None) -> svc.PairSuggestion:
    monkeypatch.setattr(ps, "load_equipment_steps", lambda c, ids: {})
    prontidao = {GID: pe.ReadinessContract(muscle_group_id=GID, status=status)} if status else {}
    pedido = svc.PairQuery(EX, EQ, muscle_group_id=GID, gym_context=gym, measure=measure)
    return svc.suggest_for_pairs(object(), 1, [pedido], readiness=prontidao, logs=list(logs))[(EX, EQ)]


@pytest.mark.parametrize(
    "trilha, gym, codigo",
    [
        (_trilha(gym_context=1, load_status=pe.CALIBRATION), 1, pe.CALIBRATION_CODE_CONTEXT),
        (_trilha(gym_context=2), 1, pe.CALIBRATION_CODE_START_OTHER_GYM),
        (_trilha(gym_context=1, load_status=pe.ACTIVE), 1, None),
        (_trilha(), None, None),
    ],
    ids=["calibrando", "outra_academia", "maquina_calibrada", "peso_livre"],
)
def test_calibracao_do_motor_chega_a_sugestao_e_ao_modo_treino(monkeypatch, trilha, gym, codigo):
    _banco(monkeypatch, trilha=trilha, gym=gym)
    ficha = _congelar(monkeypatch, freeze_mode_b)["progression_note"]
    sugestao = _sugestao(monkeypatch, gym=gym)

    assert (sugestao.calibrating, sugestao.calibration_code) == (codigo is not None, codigo)
    assert svc.progression_note(sugestao) == ficha
    payload = services._suggested_progression_payload(sugestao)
    assert (payload["calibrating"], payload["calibration_code"]) == (codigo is not None, codigo)

    monkeypatch.setattr(freeze_mode_b, "equipment_by_gym_equipment", lambda c, ids: {GYM_EQ: EQ})
    monkeypatch.setattr(dp, "gym_contexts_by_gym_equipment", lambda c, ids: {GYM_EQ: gym})
    monkeypatch.setattr(services, "list_exercise_logs", lambda **kw: [])
    monkeypatch.setattr(svc, "current_readiness", lambda uid: {})
    linha = _linha()
    # a função engole a exceção e devolve "sem calibração": sem isto os casos None passariam com falha
    monkeypatch.setattr(services.logger, "exception", lambda *a, **k: pytest.fail("a chamada ao motor falhou"))
    services.attach_current_calibration(object(), [linha], user_id=1)
    assert (linha["calibrating"], linha["calibration_code"]) == (codigo is not None, codigo)


def _log_sem_peso() -> dict[str, Any]:
    serie = {"set_number": 1, "set_type": "working", "reps": 12, "weight_kg": 0}
    return {"mapping_id": EX, "equipment_catalog_id": EQ, "local_date": "2026-12-15", "sets": [serie]}


@pytest.mark.parametrize(
    "mundo, pedido, esperado",
    [
        ({"trilha": _trilha(0)}, {"measure": "duration"}, svc.NO_SUGGESTED_LOAD_NOTE),
        ({"trilha": _trilha(0)}, {"logs": [_log_sem_peso()]}, svc.NO_SUGGESTED_LOAD_NOTE),
        ({}, {"logs": [_log_sem_peso()]}, svc.NO_SUGGESTED_LOAD_NOTE),
        ({"trilha": _trilha(0)}, {"status": "NO_DIRECT_WORK"}, pe.NO_DIRECT_WORK_NO_LOAD_REASON),
        ({"trilha": _trilha(0, executada=False)}, {}, svc.NO_HISTORY_NOTE),
    ],
    ids=["tempo", "peso_corporal", "peso_corporal_sem_trilha", "sem_trabalho_direto", "nunca_executado"],
)
def test_carga_zero_nao_e_carga_no_texto(monkeypatch, mundo, pedido, esperado):
    _banco(monkeypatch, **mundo)
    sugestao = _sugestao(monkeypatch, **pedido)
    assert sugestao.suggested_load_kg == 0
    assert services._suggested_progression_payload(sugestao)["suggested_load_kg"] == 0
    assert svc.progression_note(sugestao).startswith(esperado)


def test_aumento_a_partir_de_zero_segue_como_aumento(monkeypatch):
    _banco(monkeypatch, trilha=_trilha(0), acao=pe.INCREASE_LOAD)
    sugestao = _sugestao(monkeypatch)
    assert sugestao.suggested_load_kg > 0
    assert svc.progression_note(sugestao).startswith("Aumentar carga: +")
