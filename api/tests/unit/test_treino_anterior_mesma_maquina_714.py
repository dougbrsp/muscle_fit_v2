"""#714: o "Treino anterior" da preparação usa a mesma escolha de sessão da
execução (`services.select_previous_session`). Banco sqlite em memória: os
filtros do SQL (sessão atual, objetivo, deload, máquina, pendentes) rodam de
verdade.

Rodar: cd api && python -m pytest tests/unit/test_treino_anterior_mesma_maquina_714.py
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

import pytest

from app import exercise_briefing, services
from app.domain.training_goal import goal_value
from tests.support.fake_db import fake_transaction

GOAL = goal_value(None)
USER = 1
EXERCISE = 10
MINHA, OUTRA = 55, 66  # gym_equipment.id
NOMES = {MINHA: "Supino máquina A", OUTRA: "Supino máquina B"}

SCHEMA = """
CREATE TABLE activities (id INTEGER PRIMARY KEY, user_id, local_date, deload_source, started_at, ended_at);
CREATE TABLE exercises (id INTEGER PRIMARY KEY, activity_id, mapping_id, equipment_id, training_goal,
    form_practice DEFAULT 0, workout_plan_exercise_id);
CREATE TABLE exercise_sets (id INTEGER PRIMARY KEY, exercise_id, set_number, set_type, reps, weight_kg, rpe,
    reps_pending DEFAULT 0, technique_code, anchor_set_number, measure, duration_seconds, reps_left,
    reps_right, rpe_left, rpe_right, is_cluster DEFAULT 0);
CREATE TABLE gym_equipment (id INTEGER PRIMARY KEY, equipment_id);
CREATE TABLE equipment (id INTEGER PRIMARY KEY, name);
CREATE TABLE equipment_exercises (equipment_id, exercise_id, is_active, load_convention);
CREATE TABLE exercise_legacy_id_map (old_exercise_id, canonical_exercise_id);
CREATE TABLE workout_plan_exercises (id INTEGER PRIMARY KEY, plan_id, mapping_id, set_plan_json, sequence,
    training_goal);
CREATE TABLE exercise_progression_resets (user_id, canonical_exercise_id, reset_at);
"""


class Db:
    def __init__(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        for gym_equipment_id, name in NOMES.items():
            self.conn.execute("INSERT INTO gym_equipment VALUES (?, ?)", (gym_equipment_id, gym_equipment_id + 100))
            self.conn.execute("INSERT INTO equipment VALUES (?, ?)", (gym_equipment_id + 100, name))
        self._cur = None

    def sessao(self, activity_id, dias_atras, machine=MINHA, *, goal=GOAL, deload=None, user=USER,
               mapping_id=EXERCISE, sets=(("working", 10, 40, 0),)):
        day = date(2026, 12, 30) - timedelta(days=dias_atras)
        self.conn.execute("INSERT INTO activities (id, user_id, local_date, deload_source) VALUES (?, ?, ?, ?)",
                          (activity_id, user, day.isoformat(), deload))
        row = self.conn.execute(
            "INSERT INTO exercises (activity_id, mapping_id, equipment_id, training_goal) VALUES (?, ?, ?, ?)",
            (activity_id, mapping_id, machine, goal),
        ).lastrowid
        for number, (set_type, reps, weight, pending) in enumerate(sets, 1):
            self.conn.execute(
                "INSERT INTO exercise_sets (exercise_id, set_number, set_type, reps, weight_kg, rpe, reps_pending)"
                " VALUES (?, ?, ?, ?, ?, 8, ?)",
                (row, number, set_type, reps, weight, pending),
            )

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=()):
        self._cur = self.conn.execute(sql.replace("%s", "?"), tuple(params or ()))

    def fetchone(self):
        row = self._cur.fetchone()
        return dict(row) if row else None

    def fetchall(self):
        return [dict(row) for row in self._cur.fetchall()]


@pytest.fixture(autouse=True)
def _convencao(monkeypatch):
    # A leitura real consulta `information_schema`, que o sqlite não tem.
    monkeypatch.setattr(services, "load_convention_select_expr", lambda cur: "eqex.load_convention")


def _briefing(db, *, session_id=None, machine=MINHA):
    return exercise_briefing._last_execution(db, USER, EXERCISE, session_id, GOAL, False, machine)


def test_mesma_maquina_mesmo_com_treino_mais_recente_em_outra():
    db = Db()
    db.sessao(1, 10, MINHA)
    db.sessao(2, 2, OUTRA)
    last = _briefing(db)
    assert (last["activity_id"], last["scope"], last["equipment_name"]) == (1, "equipment", NOMES[MINHA])


def test_sem_historico_na_maquina_mostra_a_outra_com_o_nome():
    db = Db()
    db.sessao(1, 10, OUTRA)
    db.sessao(2, 2, OUTRA)
    last = _briefing(db)
    assert (last["activity_id"], last["scope"], last["equipment_name"]) == (2, "exercise", NOMES[OUTRA])


def test_item_sem_maquina_tem_escopo_de_exercicio():
    db = Db()
    db.sessao(1, 2, OUTRA)
    assert _briefing(db, machine=None)["scope"] == "exercise"


def test_nunca_feito():
    db = Db()
    db.sessao(1, 2, user=99)
    assert _briefing(db) is None


def test_sessao_atual_fica_de_fora():
    db = Db()
    db.sessao(1, 7)
    db.sessao(2, 0)
    assert _briefing(db)["activity_id"] == 2
    assert _briefing(db, session_id=2)["activity_id"] == 1


def test_historico_alem_de_21_sessoes():
    db = Db()
    db.sessao(1, 100)
    for activity_id in range(2, 27):
        db.sessao(activity_id, 30 - activity_id, mapping_id=999)
    assert _briefing(db)["activity_id"] == 1


def test_objetivo_deload_e_id_antigo():
    db = Db()
    db.conn.execute("INSERT INTO exercise_legacy_id_map VALUES (7, ?)", (EXERCISE,))
    db.sessao(1, 20, mapping_id=7)
    db.sessao(2, 10, goal="outro_objetivo")
    db.sessao(3, 5, deload="manual")
    assert _briefing(db)["activity_id"] == 1


def test_so_series_confirmadas_e_sem_preparatorias():
    db = Db()
    db.sessao(1, 2, sets=(("warmup", 15, 20, 0), ("working", 10, 40, 0), ("working", 0, 50, 1)))
    last = _briefing(db)
    assert [s["weight_kg"] for s in last["sets"]] == [40.0]
    assert (last["working_sets"], last["top_weight_kg"]) == (1, 40.0)


def test_set_type_nulo_conta_como_serie_de_trabalho():
    db = Db()
    db.sessao(1, 10)
    db.sessao(2, 2, sets=((None, 10, 40, 0),))
    assert _briefing(db)["activity_id"] == 2


def _execucao(db, monkeypatch, machine=MINHA):
    monkeypatch.setattr(services, "transaction", fake_transaction(db))
    monkeypatch.setattr(services, "session_item_goal", lambda *a: GOAL)
    monkeypatch.setattr(services, "current_item_is_strength", lambda *a: False)
    return services.get_last_session_sets(EXERCISE, 4, user_id=USER, equipment_id=machine, training_goal=GOAL)


def _sem_recorde(monkeypatch):
    # O recorde usa SQL de janela próprio, fora do escopo daqui.
    monkeypatch.setattr(services, "current_mark_with_exposures", lambda *a, **k: (None, []))
    from app.intelligence.dashboard import session_records

    monkeypatch.setattr(session_records, "history_sql", lambda _: "SELECT 1 WHERE 0 AND {placeholders} IN (%s, %s)")


SEM_SERIE_VALIDA = {
    "sem_series": (),
    "so_aquecimento": (("warmup", 15, 20, 0), ("warm-up", 12, 30, 0)),
    "so_pendentes": (("working", 10, 80, 1),),
}


@pytest.mark.parametrize("sets", SEM_SERIE_VALIDA.values(), ids=SEM_SERIE_VALIDA)
def test_exercicio_pulado_nao_esconde_o_historico(monkeypatch, sets):
    _sem_recorde(monkeypatch)
    db = Db()
    db.sessao(1, 10)
    antes = _execucao(db, monkeypatch)
    db.sessao(2, 2, sets=sets)
    depois = _execucao(db, monkeypatch)
    assert _briefing(db, session_id=4)["activity_id"] == depois["activity_id"] == 1
    assert depois["sets"] == antes["sets"]
    assert antes["e1rm_kg"] is not None
    e1rm = {key: value for key, value in antes.items() if "e1rm" in key}
    assert e1rm and e1rm == {key: depois[key] for key in e1rm}
    with db.cursor() as cur:
        where = services.select_previous_session(
            cur, EXERCISE, exclude_activity_id=4, user_id=USER, equipment_id=MINHA, goal=GOAL, strength_item=False
        )[1]
    assert "EXISTS (SELECT 1 FROM exercise_sets" not in where


def test_falha_de_leitura_vira_none(monkeypatch):
    def _quebra(*args, **kwargs):
        raise RuntimeError("timeout do banco")

    monkeypatch.setattr(services, "select_previous_session", _quebra)
    assert _briefing(Db()) is None


@pytest.mark.parametrize("machine", [MINHA, OUTRA])
def test_briefing_e_last_session_sets_escolhem_a_mesma_sessao(monkeypatch, machine):
    db = Db()
    db.sessao(1, 20, MINHA)
    db.sessao(2, 10, OUTRA)
    db.sessao(3, 5, MINHA, deload="manual")
    db.sessao(4, 0, machine)  # sessão atual
    monkeypatch.setattr(services, "transaction", fake_transaction(db))
    monkeypatch.setattr(services, "session_item_goal", lambda *a: GOAL)
    monkeypatch.setattr(services, "current_item_is_strength", lambda *a: False)
    execucao = services.get_last_session_sets(EXERCISE, 4, equipment_id=machine, training_goal=GOAL)
    preparacao = _briefing(db, session_id=4, machine=machine)
    assert preparacao["activity_id"] == execucao["activity_id"] == (1 if machine == MINHA else 2)


def test_aprimoramento_de_tecnica_fica_de_fora():
    db = Db()
    db.sessao(1, 10)
    db.sessao(2, 2)
    db.conn.execute("UPDATE exercises SET form_practice = 1 WHERE activity_id = 2")
    assert _briefing(db)["activity_id"] == 1


@pytest.mark.parametrize("strength_item, esperado", [(False, 1), (True, 2)])
def test_sessao_de_forca_so_vale_para_item_de_forca(strength_item, esperado):
    db = Db()
    db.sessao(1, 10)
    db.sessao(2, 2)
    db.conn.execute("INSERT INTO workout_plan_exercises (id, set_plan_json) VALUES (1, '[]')")
    db.conn.execute("UPDATE exercises SET workout_plan_exercise_id = 1 WHERE activity_id = 2")
    last = exercise_briefing._last_execution(db, USER, EXERCISE, None, GOAL, strength_item, MINHA)
    assert last["activity_id"] == esperado


def test_deload_mais_pesado_nao_vira_sessao_anterior_nem_entra_no_e1rm(monkeypatch):
    _sem_recorde(monkeypatch)
    db = Db()
    db.sessao(1, 10)
    antes = _execucao(db, monkeypatch)
    db.sessao(2, 2, deload="manual", sets=(("working", 10, 100, 0),))
    depois = _execucao(db, monkeypatch)
    e1rm = {key: value for key, value in antes.items() if "e1rm" in key}
    assert antes["e1rm_kg"] is not None
    assert {key: depois[key] for key in e1rm} == e1rm
    assert _briefing(db, session_id=4)["activity_id"] == depois["activity_id"] == 1


def test_historico_sem_maquina_so_aparece_no_briefing(monkeypatch):
    db = Db()
    db.sessao(1, 10, None)  # treino importado: `equipment_id` nulo
    last = _briefing(db)
    assert (last["activity_id"], last["scope"], last["equipment_name"]) == (1, "exercise", None)
    assert _execucao(db, monkeypatch) is None
