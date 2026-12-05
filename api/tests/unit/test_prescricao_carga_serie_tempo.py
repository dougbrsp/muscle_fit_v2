"""#422: serie por TEMPO repete a ultima carga por tempo do aparelho (dono:
`prescription_service.suggest_for_pairs`, fonte `LOAD_SOURCE_KEEP_TIMED`)."""

from __future__ import annotations

from decimal import Decimal

from app import services
from app.domain import prescription_service as svc
from app.domain.equipment_context import MACHINE_TYPE_CODES
from app.generation import deterministic_prescription, freeze_mode_b
from tests.unit.test_teto_carga_equipamento_rodada1 import (
    BANCO,
    NOW,
    SUPINO,
    _motor_sem_banco,
    _trilha_com_aumento_pendente,
)

ENGINE_LOAD = 62.5  # carga do motor (reps) na trilha do fixture: aumento pendente


def _set(load, measure="duration", set_type="working", n=1):
    return {"set_number": n, "set_type": set_type, "reps": None if measure == "duration" else 10,
            "weight_kg": load, "measure": measure, "duration_seconds": 40 if measure == "duration" else None}


def _log(sets, equipment=BANCO, date="2026-10-24", **extra):
    return {"mapping_id": SUPINO, "equipment_catalog_id": equipment, "local_date": date, "sets": sets, **extra}


def _sugere(monkeypatch, logs, measure="duration", tetos=None, gym_context=None):
    tracks, groups = _trilha_com_aumento_pendente()
    _motor_sem_banco(monkeypatch, tracks, groups, tetos or {})
    query = svc.PairQuery(exercise_id=SUPINO, equipment_id=BANCO, training_goal="hypertrophy",
                          measure=measure, gym_context=gym_context)
    return svc.suggest_for_pairs(object(), 1, [query], readiness={}, logs=logs, now=NOW)[query.key]


def test_tempo_com_historico_por_tempo_no_aparelho_repete_a_ultima_carga(monkeypatch):
    logs = [_log([_set(30, n=1), _set(32.5, n=2)]), _log([_set(20)], date="2026-10-01")]
    r = _sugere(monkeypatch, logs)
    assert (r.suggested_load_kg, r.load_source) == (32.5, svc.LOAD_SOURCE_KEEP_TIMED)


def test_tempo_com_historico_em_outro_aparelho_nao_usa(monkeypatch):
    r = _sugere(monkeypatch, [_log([_set(30)], equipment=999)])
    assert (r.suggested_load_kg, r.load_source) == (ENGINE_LOAD, svc.LOAD_SOURCE_ENGINE)


def test_tempo_so_aquecimento_ou_pratica_de_forma_nao_usa(monkeypatch):
    logs = [
        _log([_set(30, set_type="warmup")]),
        _log([_set(35)], **{svc.FORM_PRACTICE_COLUMN: 1}),
    ]
    r = _sugere(monkeypatch, logs)
    assert r.load_source != svc.LOAD_SOURCE_KEEP_TIMED and r.suggested_load_kg == ENGINE_LOAD


def test_tempo_sem_historico_mantem_o_que_havia(monkeypatch):
    r = _sugere(monkeypatch, [])
    assert (r.suggested_load_kg, r.load_source) == (ENGINE_LOAD, svc.LOAD_SOURCE_ENGINE)


def test_repeticoes_e_max_reps_inalterados(monkeypatch):
    logs = [_log([_set(30)])]
    for measure in (None, "reps", "max_reps"):
        r = _sugere(monkeypatch, logs, measure=measure)
        assert (r.suggested_load_kg, r.load_source) == (ENGINE_LOAD, svc.LOAD_SOURCE_ENGINE)


def test_carga_de_reps_nao_vira_base_de_tempo_nem_o_contrario(monkeypatch):
    r = _sugere(monkeypatch, [_log([_set(80, measure="reps")])])
    assert r.load_source != svc.LOAD_SOURCE_KEEP_TIMED and r.suggested_load_kg == ENGINE_LOAD
    assert svc.last_execution_from_logs([_log([_set(30)])], SUPINO, BANCO) is None
    assert svc.last_execution_from_logs(
        [_log([_set(80, measure="reps")])], SUPINO, BANCO, measure=svc.SetMeasure.DURATION
    ) is None


def test_teto_nunca_reduz_a_carga_executada_no_aparelho(monkeypatch):
    r = _sugere(monkeypatch, [_log([_set(32.5)])], tetos={(SUPINO, BANCO): Decimal("25")})
    assert (r.suggested_load_kg, r.max_load_kg) == (32.5, 25.0)


def test_teto_corta_a_carga_por_tempo_de_outra_academia(monkeypatch):
    maquina = sorted(MACHINE_TYPE_CODES)[0]
    logs = [_log([_set(32.5)], equipment_type_code=maquina, equipment_gym_id=1)]
    r = _sugere(monkeypatch, logs, tetos={(SUPINO, BANCO): Decimal("25")}, gym_context=2)
    assert (r.suggested_load_kg, r.load_source) == (25.0, svc.LOAD_SOURCE_KEEP_TIMED)


def test_modo_treino_entrega_a_carga_por_tempo_em_load_within_ceiling(monkeypatch):
    monkeypatch.setattr(freeze_mode_b, "equipment_by_gym_equipment", lambda conn, ids: {100: 1, 200: 2})
    monkeypatch.setattr(deterministic_prescription, "gym_contexts_by_gym_equipment", lambda conn, ids: {})
    monkeypatch.setattr(services, "list_exercise_logs", lambda **kw: [])
    calls = []

    def sug(exercise_id, equipment_id, source):
        return svc.PairSuggestion(exercise_id=exercise_id, equipment_id=equipment_id, decision={},
                                  suggested_load_kg=30.0, load_source=source, load_increment_kg=2.5)

    def suggest(conn, user_id, queries, **kw):
        calls.extend(queries)
        return {(1, 1): sug(1, 1, svc.LOAD_SOURCE_KEEP_TIMED), (2, 2): sug(2, 2, svc.LOAD_SOURCE_ENGINE)}

    monkeypatch.setattr(svc, "suggest_for_pairs", suggest)
    tempo = {"workout_plan_exercise_id": 1, "mapping_id": 1, "preferred_equipment_id": 100,
             "measure": "duration", "load_within_ceiling": None}
    reps = {"workout_plan_exercise_id": 2, "mapping_id": 2, "preferred_equipment_id": 200,
            "measure": "reps", "load_within_ceiling": None}
    services.attach_current_calibration(object(), [tempo, reps], user_id=5)
    assert [q.measure for q in calls] == ["duration", "reps"]
    assert (tempo["load_within_ceiling"], reps["load_within_ceiling"]) == (30.0, None)


def test_tempo_sem_historico_por_tempo_nao_recebe_carga_do_motor_de_reps(monkeypatch):
    monkeypatch.setattr(freeze_mode_b, "equipment_by_gym_equipment", lambda conn, ids: {100: 1, 200: 2})
    monkeypatch.setattr(deterministic_prescription, "gym_contexts_by_gym_equipment", lambda conn, ids: {})
    monkeypatch.setattr(services, "list_exercise_logs", lambda **kw: [])

    def suggest(conn, user_id, queries, **kw):
        return {
            q.key: svc.PairSuggestion(exercise_id=q.exercise_id, equipment_id=q.equipment_id, decision={},
                                      suggested_load_kg=62.5, load_source=svc.LOAD_SOURCE_ENGINE, load_increment_kg=2.5)
            for q in queries
        }

    monkeypatch.setattr(svc, "suggest_for_pairs", suggest)
    tempo = {"mapping_id": 1, "preferred_equipment_id": 100, "measure": "duration", "load_within_ceiling": 62.5}
    reps = {"mapping_id": 2, "preferred_equipment_id": 200, "measure": "reps", "load_within_ceiling": 55.0}
    services.attach_current_calibration(object(), [tempo, reps], user_id=5)
    assert (tempo["load_within_ceiling"], reps["load_within_ceiling"]) == (None, 55.0)


def test_tempo_sem_aparelho_vinculado_fica_vazio(monkeypatch):
    tempo = {"mapping_id": 1, "preferred_equipment_id": None, "measure": "duration", "load_within_ceiling": 40.0}
    reps = {"mapping_id": 2, "preferred_equipment_id": None, "measure": "reps", "load_within_ceiling": 55.0}
    services.attach_current_calibration(object(), [tempo, reps], user_id=5)
    assert (tempo["load_within_ceiling"], reps["load_within_ceiling"]) == (None, 55.0)


def test_tempo_fica_vazio_mesmo_se_o_bloco_de_sugestao_falhar(monkeypatch):
    monkeypatch.setattr(freeze_mode_b, "equipment_by_gym_equipment", lambda conn, ids: {100: 1, 200: 2})
    monkeypatch.setattr(deterministic_prescription, "gym_contexts_by_gym_equipment", lambda conn, ids: {})
    monkeypatch.setattr(services, "list_exercise_logs", lambda **kw: [])

    def boom(*a, **kw):
        raise RuntimeError("falha")

    monkeypatch.setattr(svc, "suggest_for_pairs", boom)
    tempo = {"mapping_id": 1, "preferred_equipment_id": 100, "measure": "duration", "load_within_ceiling": 62.5}
    reps = {"mapping_id": 2, "preferred_equipment_id": 200, "measure": "reps", "load_within_ceiling": 55.0}
    services.attach_current_calibration(object(), [tempo, reps], user_id=5)
    assert (tempo["load_within_ceiling"], reps["load_within_ceiling"]) == (None, 55.0)


def test_tempo_nao_altera_last_execution_e_ignora_carga_zero(monkeypatch):
    base = _sugere(monkeypatch, [_log([_set(20, measure="reps")])])
    logs = [_log([_set(32.5)], date="2026-10-20"), _log([_set(0)], date="2026-10-24")]
    r = _sugere(monkeypatch, logs + [_log([_set(20, measure="reps")])])
    assert (r.suggested_load_kg, r.load_source) == (32.5, svc.LOAD_SOURCE_KEEP_TIMED)
    assert r.last_execution == base.last_execution
    z = _sugere(monkeypatch, [_log([_set(0)])])
    assert z.load_source != svc.LOAD_SOURCE_KEEP_TIMED
