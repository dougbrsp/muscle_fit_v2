"""Discriminante do reinicio da progressao (#421, dono `domain/progression_reset.py`).

80 kg -> reinicio -> 60 kg: prescricao, recorde, e1RM, progresso e exposicoes nao veem os 80 kg;
os 60 kg viram a base sem REGRESSION; outro exercicio fica intacto; o diario (`list_exercise_logs`)
segue com os 80 kg e sem "Tecnica"; com a tabela de reinicios vazia, as saidas sao identicas.
"""

from __future__ import annotations

import contextlib
import datetime as _dt
import sqlite3
from dataclasses import replace
from decimal import Decimal

from app import analytics, services
from app.domain import prescription_service as ps
from app.domain import progression_evaluator as ev
from app.domain import training_goal as tg
from app.domain.progression_reset import sql_excluded_by_reset
from app.intelligence import exercise_performance as perf
from app.intelligence import volume_service as vs
from app.intelligence.dashboard import session_records
from tests.support import progression_fixtures as fx
from tests.support import progression_parity_fixture as parity

H = tg.TrainingGoal.HYPERTROPHY.value

# ---------------------------------------------------------------------------
# Recorde: a consulta REAL do historico num SQLite em memoria
# ---------------------------------------------------------------------------

_SCHEMA = """
CREATE TABLE activities (id INTEGER PRIMARY KEY, user_id INTEGER, local_date TEXT, started_at TEXT,
                         ended_at TEXT, created_at TEXT, deload_source TEXT);
CREATE TABLE exercises (id INTEGER PRIMARY KEY, activity_id INTEGER, mapping_id INTEGER, sequence INTEGER,
                        equipment_id INTEGER, workout_plan_exercise_id INTEGER,
                        form_practice INTEGER NOT NULL DEFAULT 0);
CREATE TABLE exercise_sets (id INTEGER PRIMARY KEY, is_cluster INTEGER NOT NULL DEFAULT 0, exercise_id INTEGER, set_number INTEGER, set_type TEXT,
                            reps INTEGER, weight_kg REAL, rpe REAL, measure TEXT NOT NULL DEFAULT 'reps',
                            reps_pending INTEGER NOT NULL DEFAULT 0);
CREATE TABLE exercise_legacy_id_map (old_exercise_id INTEGER, canonical_exercise_id INTEGER);
CREATE TABLE gym_equipment (id INTEGER PRIMARY KEY, equipment_id INTEGER);
CREATE TABLE equipment_exercises (equipment_id INTEGER, exercise_id INTEGER, is_active INTEGER);
CREATE TABLE workout_plan_exercises (id INTEGER PRIMARY KEY, reps_target INTEGER, mapping_id INTEGER);
CREATE TABLE exercise_progression_resets (id INTEGER PRIMARY KEY, user_id INTEGER, canonical_exercise_id INTEGER,
                                          reset_at TEXT);
"""

# (activity_id, local_date, mapping_id, weight_kg); 22 reinicia, 23 nao. 99 = id legado absorvido por 22.
_EXECUCOES = [
    (1, "2026-11-01", 22, 80.0),
    (1, "2026-11-01", 23, 100.0),
    (2, "2026-11-08", 99, 85.0),  # legado do 22: o reinicio vale para o canonico inteiro
    (3, "2026-11-15", 22, 60.0),
    (3, "2026-11-15", 23, 90.0),
    (4, "2026-11-22", 22, 65.0),
]
_RESET_AT = "2026-11-10 12:00:00"


def _historico(*, reinicios=(), sem_fragmento=False):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA)
    conn.execute("INSERT INTO gym_equipment VALUES (7, 50)")
    conn.execute("INSERT INTO gym_equipment VALUES (8, 51)")
    conn.execute("INSERT INTO equipment_exercises VALUES (50, 22, 1)")
    conn.execute("INSERT INTO equipment_exercises VALUES (51, 23, 1)")
    conn.execute("INSERT INTO exercise_legacy_id_map VALUES (99, 22)")
    for n, (activity_id, day, mapping_id, weight) in enumerate(_EXECUCOES, start=1):
        conn.execute(
            "INSERT OR IGNORE INTO activities (id, user_id, local_date, started_at, ended_at) VALUES (?, 1, ?, ?, ?)",
            (activity_id, day, f"{day} 18:00:00", f"{day} 19:00:00"),
        )
        conn.execute(
            "INSERT INTO exercises VALUES (?, ?, ?, ?, ?, NULL, 0)",
            (n, activity_id, mapping_id, n, 8 if mapping_id == 23 else 7),
        )
        conn.execute(
            "INSERT INTO exercise_sets (id, exercise_id, set_number, set_type, reps, weight_kg, rpe) "
            "VALUES (?, ?, 1, 'working', 8, ?, 8)",
            (n, n, weight),
        )
    for user_id, canonical, reset_at in reinicios:
        conn.execute(
            "INSERT INTO exercise_progression_resets (user_id, canonical_exercise_id, reset_at) VALUES (?, ?, ?)",
            (user_id, canonical, reset_at),
        )
    sql = session_records.history_sql("NULL").replace("{placeholders}", "?, ?")
    if sem_fragmento:  # o predicado de antes do #421
        sql = sql.replace(f" AND NOT {sql_excluded_by_reset('e')}", "")
    rows = [dict(r) for r in conn.execute(sql.replace("%s", "?"), (1, "2026-12-31", 22, 23)).fetchall()]
    conn.close()
    return rows


def test_recorde_recomeca_no_reinicio_e_o_outro_exercicio_fica_intacto():
    historico = session_records.parse_history(_historico(reinicios=[(1, 22, _RESET_AT)]))
    vistos = [(h.activity_id, h.exercise_id) for h in historico]
    assert (1, 22) not in vistos and (2, 22) not in vistos  # 80 e 85 (legado) antes do reinicio
    assert (3, 22) in vistos and (4, 22) in vistos
    assert (1, 23) in vistos and (3, 23) in vistos  # outro exercicio intacto
    eventos = {(e.exposure.activity_id, e.exposure.exercise_id): e for e in session_records.record_events(historico)}
    assert eventos[(4, 22)].previous_best == 60.0  # 60 vira a base; 65 e recorde
    assert (3, 23) not in eventos  # 90 < 100: o 23 segue com o recorde antigo


def test_reinicio_de_outro_usuario_ou_posterior_a_sessao_nao_corta():
    alheio = _historico(reinicios=[(2, 22, _RESET_AT), (1, 22, "2026-10-01 00:00:00")])
    assert alheio == _historico()


def test_tabela_vazia_saida_identica_ao_predicado_de_antes():
    assert _historico() == _historico(sem_fragmento=True)
    assert len(_historico()) == len(_EXECUCOES)


# ---------------------------------------------------------------------------
# Motor: 60 kg apos o reinicio vira a base sem REGRESSION
# ---------------------------------------------------------------------------


def _supino_com_peso(session, weight, reset):
    def ajusta(e):
        if e.exercise_id != parity.SUPINO:
            return e
        sets = tuple(replace(s, weight_kg=Decimal(str(weight))) for s in e.sets)
        return replace(e, sets=sets, progression_reset=reset)

    return replace(session, exercises=tuple(ajusta(e) for e in session.exercises))


def _variantes():
    base = parity.history()[:12]
    com = [_supino_com_peso(s, 80, True) if i < 6 else _supino_com_peso(s, 60, False) for i, s in enumerate(base)]
    sem = [
        replace(s, exercises=tuple(e for e in s.exercises if e.exercise_id != parity.SUPINO)) if i < 6 else s
        for i, s in enumerate(com)
    ]
    controle = [replace(s, exercises=tuple(replace(e, progression_reset=False) for e in s.exercises)) for s in com]
    return com, sem, controle


def _supino_outcomes(result):
    chave = f"{parity.SUPINO}:"
    return [
        t["outcome"]
        for d in result.decisions
        for k, t in (d.to_dict()["evidence"].get("tracks") or {}).items()
        if k.startswith(chave)
    ]


def _carga_supino(result):
    (track,) = [t for k, t in result.tracks.items() if k[0] == parity.SUPINO]
    return track.working_load_kg


def test_motor_ignora_o_pre_reinicio_e_60_vira_base_sem_regressao():
    com, sem, controle = _variantes()
    inputs = fx.inputs(tracks=parity.TRACKS)
    r_com = ev.evaluate_history_by_goal(com, inputs=inputs).results[H]
    r_sem = ev.evaluate_history_by_goal(sem, inputs=inputs).results[H]
    assert r_com.tracks == r_sem.tracks
    assert [d.to_dict() for d in r_com.decisions] == [d.to_dict() for d in r_sem.decisions]
    assert "REGRESSION" not in _supino_outcomes(r_com)
    assert _carga_supino(r_com) == Decimal("60")
    # controle: sem a marca, os 80 kg seguem como base
    r_ctl = ev.evaluate_history_by_goal(controle, inputs=inputs).results[H]
    assert _carga_supino(r_ctl) == Decimal("80")


# ---------------------------------------------------------------------------
# Prescricao (referencia de carga), grafico, e1RM de referencia e desempenho
# ---------------------------------------------------------------------------


def _log(day, weight, *, reset=None, mapping_id=22):
    entry = {
        "mapping_id": mapping_id,
        "local_date": day,
        "form_practice": 0,
        "sets": [{"set_number": 1, "set_type": "working", "reps": 8, "weight_kg": weight, "rpe": 8}],
    }
    if reset is not None:
        entry["progression_reset"] = reset
    return entry


def test_prescricao_nao_usa_carga_anterior_ao_reinicio():
    assert ps.last_execution_from_logs([_log("2026-11-01", 80, reset=1)], 22) is None
    ultima = ps.last_execution_from_logs([_log("2026-11-15", 60, reset=0), _log("2026-11-01", 80, reset=1)], 22)
    assert ultima.last_load_kg == 60.0
    # tabela vazia (coluna 0/ausente) = referencia de sempre
    assert ps.last_execution_from_logs([_log("2026-11-01", 80, reset=0)], 22).last_load_kg == 80.0
    assert ps.last_execution_from_logs([_log("2026-11-01", 80)], 22).last_load_kg == 80.0


def _linha_grafico(activity_id, weight, *, reset=None, form_practice=0):
    row = {
        "activity_id": activity_id,
        "local_date": _dt.date(2026, 11, activity_id),
        "activity_name": "Treino",
        "mapping_id": 22,
        "set_number": 1,
        "set_type": "working",
        "reps": 8,
        "weight_kg": weight,
        "rpe": 8,
        "measure": "reps",
        "exercise_row_id": activity_id * 10,
        "training_goal": "hypertrophy",
        "form_practice": form_practice,
        "deload_source": None,
    }
    if reset is not None:
        row["progression_reset"] = reset
    return row


def test_grafico_comeca_no_reinicio_sem_fallback_para_a_serie_anterior():
    sessoes = analytics._build_progression_sessions(
        [_linha_grafico(1, 80.0, reset=1), _linha_grafico(2, 80.0, reset=1, form_practice=1), _linha_grafico(3, 60.0, reset=0)]
    )
    assert [s["best_load_kg"] for s in sessoes] == [60.0]
    # tabela vazia: identico a linha sem a coluna
    sem = analytics._build_progression_sessions([_linha_grafico(1, 80.0), _linha_grafico(3, 60.0)])
    zero = analytics._build_progression_sessions([_linha_grafico(1, 80.0, reset=0), _linha_grafico(3, 60.0, reset=0)])
    assert sem == zero and len(sem) == 2


def _hist(activity_id, day, e1rm, *, reset=0):
    return {
        "activity_id": activity_id,
        "exercise_id": activity_id * 10,
        "mapping_id": 900,
        "local_date": day,
        "trained_at": _dt.datetime.combine(day, _dt.time(19)),
        "best_e1rm": e1rm,
        "deload_source": None,
        "form_practice": 0,
        "progression_reset": reset,
        "set_rows": [],
    }


def test_e1rm_de_referencia_da_recuperacao_corta_no_reinicio():
    d = _dt.date
    antes = [_hist(1, d(2026, 11, 1), 140.0, reset=1), _hist(2, d(2026, 11, 3), 140.0, reset=1)]
    depois = [_hist(n, d(2026, 11, 3 + n), e) for n, e in ((3, 100.0), (4, 104.0), (5, 102.0), (6, 103.0))]
    ident = vs.VolumeService._exercise_identity(depois[0])

    def ref(items):
        return vs.VolumeService()._compute_session_dose_context(items)["reference_e1rm_by_identity_session"].get((ident, 6))

    assert ref([*antes, *depois]) == ref(depois) is not None
    assert ref([*[{**i, "progression_reset": 0} for i in antes], *depois]) != ref(depois)  # controle
    # a dose (e1RM da propria sessao) nao muda
    ctx = vs.VolumeService()._compute_session_dose_context([*antes, *depois])
    assert ctx["best_e1rm_by_identity_session"][(ident, 1)] == 140.0


def _item(activity_id, day, weight, reps, *, reset=None):
    item = {
        "activity_id": activity_id,
        "exercise_id": activity_id * 10,
        "mapping_id": 1,
        "local_date": day,
        "trained_at": _dt.datetime.combine(day, _dt.datetime.min.time()),
        "equipment_id": 7,
        "load_convention": None,
        "deload_source": None,
        "set_rows": [
            {"set_number": n, "reps": reps, "weight_kg": weight, "rpe": 9, "set_type": "working"} for n in (1, 2, 3)
        ],
    }
    if reset is not None:
        item["progression_reset"] = reset
    return item


def test_desempenho_recente_ignora_o_pre_reinicio():
    d = _dt.date

    def ratios(items):
        return perf.latest_performance_ratios(items, identity=lambda i: i["mapping_id"], sort_key=lambda i: i["trained_at"])

    antes = [_item(1, d(2026, 10, 1), 80, 10, reset=1), _item(2, d(2026, 10, 4), 80, 10, reset=1)]
    depois = [_item(3, d(2026, 10, 7), 60, 10, reset=0)]
    assert ratios([*antes, *depois]) == ratios(depois)
    assert ratios([*[{**i, "progression_reset": 0} for i in antes], *depois]) != ratios(depois)


# ---------------------------------------------------------------------------
# Diario: segue com os 80 kg e sem "Tecnica"
# ---------------------------------------------------------------------------


class _Cursor:
    def __init__(self, batches):
        self.batches = list(batches)
        self.sql: list[str] = []

    def execute(self, sql, params=None):
        self.sql.append(sql)

    def fetchall(self):
        return self.batches.pop(0)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_diario_mantem_a_execucao_anterior_ao_reinicio(monkeypatch):
    linha = {"exercise_id": 5, "activity_id": 1, "mapping_id": 22, "form_practice": 0, "progression_reset": 1}
    serie = {"exercise_id": 5, "set_number": 1, "set_type": "working", "reps": 8, "weight_kg": 80.0, "rpe": 8}
    cur = _Cursor([[linha], [serie]])

    class _Conn:
        def cursor(self):
            return cur

    monkeypatch.setattr(services, "transaction", lambda: contextlib.nullcontext(_Conn()))
    (log,) = services.list_exercise_logs(user_id=1)
    assert log["sets"][0]["weight_kg"] == 80.0
    assert log["form_practice"] == 0  # nao vira "Tecnica"
    # o diario so projeta a coluna; nao filtra por ela
    assert cur.sql[0].count(sql_excluded_by_reset("e")) == 1
    assert "NOT EXISTS" not in cur.sql[0] and "AND NOT" not in cur.sql[0]
