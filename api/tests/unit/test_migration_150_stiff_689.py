"""Migracao 150 (issue #689, Stiff no Smith -> barra olimpica), banco falso em SQLite.

O SQLite executa os statements reais (join do vinculo, NOT EXISTS, cascata das
decisoes e chaves unicas); so a sintaxe propria do MySQL e traduzida.

Rodar: cd api && python -m pytest tests/unit/test_migration_150_stiff_689.py
"""

from __future__ import annotations

import functools
import json
import logging
import re
import sqlite3

import pytest

from app import migrate as m
from app.exercise_mapping_canonical import linha_do_pool, match_mapping

MIGRATION = m.DEFAULT_MIGRATIONS_DIR / "150_stiff_smith_para_barra_olimpica.py"
NEW_NAME = "Stiff com barra olímpica"


@functools.lru_cache(maxsize=1)
def _mod() -> dict:
    return m.load_python_migration(MIGRATION).__globals__


def _j(value) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def _json_extract(doc, path):
    if doc is None:
        return None
    node = json.loads(doc)
    if path == "$.track_key[0]":
        key = node.get("track_key")
        return key[0] if key else None
    assert path == "$**.mapping_id", path
    found = []

    def walk(n):
        if isinstance(n, dict):
            if "mapping_id" in n:
                found.append(n["mapping_id"])
            for v in n.values():
                walk(v)
        elif isinstance(n, list):
            for v in n:
                walk(v)

    walk(node)
    return _j(found) if found else None


SCHEMA = """
CREATE TABLE exercise_catalog (id INTEGER PRIMARY KEY, name TEXT, is_active INT, keywords TEXT, updated_at TEXT);
CREATE TABLE equipment (id INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE equipment_exercises (id INTEGER PRIMARY KEY, equipment_id INT, exercise_id INT,
  max_safe_rpe_override INT, updated_at TEXT);
CREATE TABLE user_equipment_exercise_preferences (user_id INT, equipment_exercise_id INT, stars INT,
  updated_at TEXT, PRIMARY KEY (user_id, equipment_exercise_id));
CREATE TABLE gym_equipment (id INTEGER PRIMARY KEY, gym_id INT, mapping_id INT, equipment_id INT);
CREATE TABLE exercises (id INTEGER PRIMARY KEY, mapping_id INT, equipment_id INT, original_name TEXT);
CREATE TABLE exercise_sets (id INTEGER PRIMARY KEY, exercise_id INT, reps INT, weight_kg TEXT, rpe TEXT);
CREATE TABLE workout_plan_exercises (id INTEGER PRIMARY KEY, mapping_id INT, preferred_equipment_id INT,
  exercise_name TEXT, equipment_name TEXT, prescription_json TEXT);
CREATE TABLE workout_plan_template_slot_items (id INTEGER PRIMARY KEY, mapping_id INT, equipment_id INT,
  alternatives_json TEXT);
CREATE TABLE workout_plan_template_drafts (template_id INTEGER PRIMARY KEY, payload TEXT);
CREATE TABLE progression_tracks (id INTEGER PRIMARY KEY, user_id INT, exercise_id INT, equipment_id INT,
  fatigue_context TEXT, training_goal TEXT, gym_context_id INT, working_load_kg TEXT, last_executed_at TEXT,
  updated_at TEXT,
  UNIQUE (user_id, exercise_id, equipment_id, fatigue_context, training_goal, gym_context_id));
CREATE TABLE progression_decisions (id INTEGER PRIMARY KEY,
  track_id INT REFERENCES progression_tracks(id) ON DELETE CASCADE);
CREATE TABLE progression_group_states (id INTEGER PRIMARY KEY, technique_target_exercise_id INT, pending_payload TEXT);
CREATE TABLE exercise_aliases (id INTEGER PRIMARY KEY, exercise_id INT, alias TEXT COLLATE NOCASE,
  UNIQUE (exercise_id, alias));
CREATE TABLE exercise_progression_resets (id INTEGER PRIMARY KEY, user_id INT, canonical_exercise_id INT,
  reset_at TEXT);
CREATE TABLE user_equipment_load_ceilings (user_id INT, equipment_exercise_id INT, max_load_kg TEXT,
  PRIMARY KEY (user_id, equipment_exercise_id));
CREATE TABLE exercise_legacy_id_map (old_exercise_id INTEGER PRIMARY KEY, canonical_exercise_id INT);
CREATE TABLE exercise_external_mappings (id INTEGER PRIMARY KEY, exercise_id INT, provider TEXT,
  external_name TEXT COLLATE NOCASE, is_active INT, updated_at TEXT, UNIQUE (exercise_id, provider, external_name));
"""


class FakeDB:
    def __init__(self):
        self.con = sqlite3.connect(":memory:", isolation_level=None)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA foreign_keys = ON")
        self.con.create_function("JSON_EXTRACT", 2, _json_extract)
        self.con.create_function("JSON_CONTAINS", 2, lambda doc, value: int(json.loads(value) in json.loads(doc)))
        self.con.executescript(SCHEMA)
        self.fail_at: int | None = None
        self.executed = 0

    def insert(self, table, *rows):
        for row in rows:
            marks = ", ".join("?" * len(row))
            self.con.execute(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({marks})", tuple(row.values()))

    def set(self, sql, *params):
        self.con.execute(sql, params)

    @staticmethod
    def _sqlite(sql):
        return sql.replace("CAST(%s AS JSON)", "json(%s)").replace("<=>", "IS").replace("%s", "?")

    def query(self, sql, params=None):
        return [dict(r) for r in self.con.execute(self._sqlite(sql), params or ())]

    def execute(self, sql, params=None):
        if self.fail_at is not None and self.executed >= self.fail_at:
            raise RuntimeError("queda no meio")
        self.executed += 1
        sql = sql.split(") ENGINE=")[0] + ")" if sql.startswith("CREATE TABLE") else sql
        sql = self._sqlite(sql)
        sql = sql.replace("INSERT IGNORE", "INSERT OR IGNORE").replace("UPDATE IGNORE", "UPDATE OR IGNORE")
        sql = re.sub(
            r"ON DUPLICATE KEY UPDATE .*",
            "ON CONFLICT (table_name, row_id) DO UPDATE SET old_values = excluded.old_values, "
            "new_values = excluded.new_values",
            sql,
        )
        return self.con.execute(sql, params or ()).rowcount

    def table_exists(self, table):
        return bool(self.query("SELECT 1 FROM sqlite_master WHERE name = %s", (table,)))

    def dump(self) -> dict:
        names = [r["name"] for r in self.query("SELECT name FROM sqlite_master WHERE type = 'table'")]
        return {t: self.query(f"SELECT * FROM {t} ORDER BY 1, 2") for t in names if t != _mod()["BACKUP"]}

    def one(self, table, row_id, key="id"):
        rows = self.query(f"SELECT * FROM {table} WHERE {key} = %s", (row_id,))
        return rows[0] if rows else None


def _track(track_id, exercise, equipment, last, context="rested", load="75.00", user=1):
    return {
        "id": track_id, "user_id": user, "exercise_id": exercise, "equipment_id": equipment,
        "fatigue_context": context, "training_goal": "hypertrophy", "gym_context_id": 0,
        "working_load_kg": load, "last_executed_at": last, "updated_at": "2026-01-01 00:00:00",
    }


DRAFT = {
    "name": "modelo",
    "slots": [{"items": [
        {"mapping_id": 42, "equipment_id": 23, "sets_count": 3},
        {"mapping_id": 7, "equipment_id": 9, "alternatives": [{"mapping_id": 42, "equipment_id": 23}]},
        {"mapping_id": 42, "equipment_id": None},
    ]}],
}


def _cenario() -> FakeDB:
    db = FakeDB()
    db.insert(
        "exercise_catalog",
        {"id": 42, "name": "Stiff no Smith", "is_active": 1,
         "keywords": "stiff, romanian deadlift, rdl, smith, levantamento romeno", "updated_at": "a"},
        {"id": 145, "name": NEW_NAME, "is_active": 1, "keywords": "stiff barra, rdl barra", "updated_at": "b"},
    )
    db.insert("equipment", {"id": 23, "name": "Smith Machine vertical"}, {"id": 34, "name": "Barra reta"})
    db.insert(
        "equipment_exercises",
        {"id": 280, "equipment_id": 23, "exercise_id": 42, "max_safe_rpe_override": None, "updated_at": "d"},
        {"id": 417, "equipment_id": 34, "exercise_id": 145, "max_safe_rpe_override": None, "updated_at": "e"},
    )
    db.insert("user_equipment_exercise_preferences", *(
        {"user_id": u, "equipment_exercise_id": pair, "stars": stars, "updated_at": at}
        for u, pair, stars, at in ((1, 280, 5, "p1"), (2, 280, 4, "p2"), (2, 417, 3, "p3"), (3, 417, 2, "p4"))
    ))
    for link, gym, exercise, equipment in (
        (10, 1, 42, 23), (11, 1, 145, 34), (20, 2, 42, 23), (21, 2, 145, 34), (30, 3, 42, 23), (40, 1, 7, 23),
    ):
        db.insert("gym_equipment", {"id": link, "gym_id": gym, "mapping_id": exercise, "equipment_id": equipment})
    for ex_id, mapping, link, name in (
        (1, 42, 10, "Stiff no Smith"),
        (2, 42, 20, "Stiff na Smith Machine"),
        (3, 42, None, "Stiff no Smith"),
        (4, 42, 30, "Stiff no Smith"),  # academia sem vinculo do 145
        (5, 42, 40, "Stiff no Smith"),  # vinculo de outro exercicio
        (6, 7, 40, "Outro"),
    ):
        db.insert("exercises", {"id": ex_id, "mapping_id": mapping, "equipment_id": link, "original_name": name})
        db.insert("exercise_sets", {"id": ex_id, "exercise_id": ex_id, "reps": 12, "weight_kg": "10.00", "rpe": "9"})
    for row_id, link, name, equipment_name in (
        (1, 10, "Stiff no Smith", "Smith Machine vertical"),
        (2, 20, "Stiff na Smith Machine", "Vertical Smith Machine"),
        (3, None, "Meu stiff", None),
        (4, 30, "Stiff no Smith", "Smith Machine vertical"),
    ):
        db.insert("workout_plan_exercises", {
            "id": row_id, "mapping_id": 42, "preferred_equipment_id": link, "exercise_name": name,
            "equipment_name": equipment_name, "prescription_json": _j({"load_target": "10kg"}),
        })
    db.insert(
        "workout_plan_template_slot_items",
        {"id": 1, "mapping_id": 42, "equipment_id": 23, "alternatives_json": None},
        {"id": 2, "mapping_id": 7, "equipment_id": 9,
         "alternatives_json": _j([{"mapping_id": 42, "equipment_id": 23}])},
        {"id": 3, "mapping_id": 42, "equipment_id": None, "alternatives_json": None},
        {"id": 4, "mapping_id": 7, "equipment_id": 9, "alternatives_json": None},
    )
    db.insert("workout_plan_template_drafts", {"template_id": 5, "payload": _j(DRAFT)},
              {"template_id": 6, "payload": _j({"slots": []})})
    db.insert(
        "progression_tracks",
        _track(1, 42, 23, "2026-02-01 10:00:00"),
        _track(2, 42, 23, "2026-01-01 10:00:00", context="pre_fatigued", load="40.00"),
    )
    db.insert("progression_decisions", {"id": 1, "track_id": 1})
    db.insert(
        "exercise_aliases",
        *({"id": i, "exercise_id": 42, "alias": a} for i, a in enumerate(
            ("levantamento romeno", "rdl", "romanian deadlift", "smith", "stiff", "Stiff na Smith Machine"), 1)),
        {"id": 7, "exercise_id": 145, "alias": "rdl com barra"},
    )
    db.insert("exercise_external_mappings", {
        "id": 1, "exercise_id": 42, "provider": "AMAZFIT", "external_name": "Dumbell Romanian Deadlift",
        "is_active": 1, "updated_at": "c",
    })
    return db


def _up(db):
    _mod()["up"](db)


def _down(db):
    _mod()["down"](db)


def _migrated(db, table, key="id"):
    rows = db.query(f"SELECT * FROM {table} ORDER BY {key}")
    return {r[key]: r for r in rows}


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE exercise_catalog SET name = 'Stiff Smith' WHERE id = 42",
        "UPDATE exercise_catalog SET name = 'Outro' WHERE id = 145",
        "UPDATE exercise_catalog SET is_active = 0 WHERE id = 145",
        "DELETE FROM exercise_catalog WHERE id = 145",
        "UPDATE equipment SET name = 'Outro' WHERE id = 23",
        "UPDATE equipment SET name = 'Outro' WHERE id = 34",
        "DELETE FROM equipment_exercises WHERE exercise_id = 145",
        "DELETE FROM equipment_exercises WHERE exercise_id = 42",
    ],
)
def test_guarda_que_falha_da_zero_statements(sql):
    db = _cenario()
    db.set(sql)
    assert _mod()["plan"](db) == []
    before = db.dump()
    _up(db)
    assert db.executed == 1 and db.dump() == before


def test_banco_vazio_so_cria_a_tabela_de_backup():
    db = FakeDB()
    _up(db)
    assert db.executed == 1 and db.table_exists(_mod()["BACKUP"])
    _up(db)
    _down(db)
    assert db.executed == 1


def test_plan_so_le_e_comeca_pela_tabela_de_backup():
    db = _cenario()
    before = db.dump()
    plano = _mod()["plan"](db)
    assert plano[0][0] == _mod()["CREATE_BACKUP_SQL"]
    assert db.executed == 0 and db.dump() == before
    # cada mudanca vem logo depois do seu backup
    assert all(s[0] == _mod()["BACKUP_SQL"] for s in plano[1::2])


def test_historico_troca_identidade_pelo_vinculo_da_mesma_academia():
    db = _cenario()
    sets = db.query("SELECT * FROM exercise_sets ORDER BY id")
    _up(db)
    ex = _migrated(db, "exercises")
    assert [(ex[i]["mapping_id"], ex[i]["equipment_id"], ex[i]["original_name"]) for i in (1, 2, 3)] == [
        (145, 11, NEW_NAME), (145, 21, NEW_NAME), (145, None, NEW_NAME)
    ]
    # academia sem vinculo do 145 e vinculo de outro exercicio: ficam inteiras
    assert [(ex[i]["mapping_id"], ex[i]["equipment_id"]) for i in (4, 5, 6)] == [(42, 30), (42, 40), (7, 40)]
    wpe = _migrated(db, "workout_plan_exercises")
    campos = ("mapping_id", "preferred_equipment_id", "exercise_name", "equipment_name")
    assert [tuple(wpe[i][c] for c in campos) for i in (1, 2, 3, 4)] == [
        (145, 11, NEW_NAME, "Barra reta"),
        (145, 21, NEW_NAME, "Barra reta"),
        (145, None, "Meu stiff", None),
        (42, 30, "Stiff no Smith", "Smith Machine vertical"),
    ]
    assert wpe[1]["prescription_json"] == _j({"load_target": "10kg"})
    assert db.query("SELECT * FROM exercise_sets ORDER BY id") == sets
    assert db.one("exercise_catalog", 42)["is_active"] == 1
    assert db.query("SELECT COUNT(*) AS n FROM gym_equipment WHERE mapping_id = 42")[0]["n"] == 3


def test_modelos_alternativas_e_rascunhos():
    db = _cenario()
    _up(db)
    items = _migrated(db, "workout_plan_template_slot_items")
    assert [(items[i]["mapping_id"], items[i]["equipment_id"]) for i in (1, 2, 3, 4)] == [
        (145, 34), (7, 9), (145, None), (7, 9)
    ]
    assert json.loads(items[2]["alternatives_json"]) == [{"mapping_id": 145, "equipment_id": 34}]
    payload = json.loads(db.one("workout_plan_template_drafts", 5, "template_id")["payload"])
    a, b, c = payload["slots"][0]["items"]
    assert (a["mapping_id"], a["equipment_id"], a["sets_count"]) == (145, 34, 3)
    assert b["alternatives"] == [{"mapping_id": 145, "equipment_id": 34}]
    assert (c["mapping_id"], c["equipment_id"]) == (145, None)


def test_item_do_42_com_outro_aparelho_fica(caplog):
    db = _cenario()
    db.set("UPDATE workout_plan_template_slot_items SET equipment_id = 9 WHERE id = 1")
    with caplog.at_level(logging.WARNING, logger="fitness.migrate"):
        _up(db)
    item = db.one("workout_plan_template_slot_items", 1)
    assert (item["mapping_id"], item["equipment_id"]) == (42, 9)
    assert "item do 42 com outro aparelho" in caplog.text


def test_log_conta_linhas_por_tabela_e_puladas(caplog):
    db = _cenario()
    db.insert("progression_group_states", {"id": 1, "technique_target_exercise_id": None,
                                           "pending_payload": _j({"track_key": [42, 23, "rested"]})})
    with caplog.at_level(logging.INFO, logger="fitness.migrate"):
        _up(db)
    assert "'exercises': 3" in caplog.text and "'progression_tracks': 2" in caplog.text
    assert "pulou 1 linha(s), exercises: academia sem vinculo" in caplog.text
    assert "pulou 1 linha(s), progression_group_states" in caplog.text


def test_trilhas_sem_conflito_mudam_de_par_e_mantem_updated_at():
    db = _cenario()
    _up(db)
    tracks = _migrated(db, "progression_tracks")
    assert [(t["exercise_id"], t["equipment_id"]) for t in tracks.values()] == [(145, 34), (145, 34)]
    assert {t["updated_at"] for t in tracks.values()} == {"2026-01-01 00:00:00"}
    assert db.one("progression_decisions", 1)["track_id"] == 1


@pytest.mark.parametrize("rival_last", ["2026-03-01 10:00:00", "2026-02-01 10:00:00", "2026-01-15 10:00:00", None])
def test_conflito_de_trilha_fica_a_do_42_mesmo_mais_antiga_e_down_recria_a_outra(rival_last, caplog):
    db = _cenario()
    db.insert("progression_tracks", _track(9, 145, 34, rival_last, load="80.00"))
    db.insert("progression_decisions", {"id": 2, "track_id": 9})
    before = db.dump()
    with caplog.at_level(logging.WARNING, logger="fitness.migrate"):
        _up(db)
    tracks = _migrated(db, "progression_tracks")
    assert sorted(tracks) == [1, 2]
    assert [tracks[1][c] for c in ("exercise_id", "equipment_id", "working_load_kg", "last_executed_at")] == [
        145, 34, "75.00", "2026-02-01 10:00:00"
    ]
    # nenhuma decisao some com o DELETE
    assert {d["track_id"] for d in db.query("SELECT * FROM progression_decisions")} == {1}
    assert "user_id=1 tinha trilha nos dois pares, rodar o replay" in caplog.text
    _down(db)
    assert db.dump() == before


def _notas(db) -> list[tuple]:
    rows = db.query("SELECT * FROM user_equipment_exercise_preferences ORDER BY user_id, equipment_exercise_id")
    return [(r["user_id"], r["equipment_exercise_id"], r["stars"], r["updated_at"]) for r in rows]


def test_nota_passa_para_o_par_novo_e_a_ja_dada_no_novo_fica():
    db = _cenario()
    before = db.dump()
    _up(db)
    # usuario 1 sem conflito; 2 ja tinha avaliado o novo; 3 so tem o novo
    assert _notas(db) == [(1, 417, 5, "p1"), (2, 417, 3, "p3"), (3, 417, 2, "p4")]
    _down(db)
    assert db.dump() == before


def test_teto_do_par_novo():
    db = _cenario()
    _up(db)
    assert db.one("equipment_exercises", 417)["max_safe_rpe_override"] == 10
    assert db.one("equipment_exercises", 280)["max_safe_rpe_override"] is None
    assert db.one("equipment_exercises", 417)["updated_at"] == "e"
    _down(db)
    assert db.one("equipment_exercises", 417)["max_safe_rpe_override"] is None


@pytest.mark.parametrize("teto, avisa", [(9, True), (10, False)])
def test_teto_ja_preenchido_fica_e_down_nao_o_apaga(teto, avisa, caplog):
    db = _cenario()
    db.set("UPDATE equipment_exercises SET max_safe_rpe_override = %s WHERE id = 417".replace("%s", "?"), teto)
    with caplog.at_level(logging.WARNING, logger="fitness.migrate"):
        _up(db)
    assert db.one("equipment_exercises", 417)["max_safe_rpe_override"] == teto
    assert ("outro teto de RPE" in caplog.text) is avisa
    _down(db)
    assert db.one("equipment_exercises", 417)["max_safe_rpe_override"] == teto


def test_apelidos_amazfit_e_palavras_chave():
    db = _cenario()
    _up(db)
    aliases = {r["alias"]: r["exercise_id"] for r in db.query("SELECT * FROM exercise_aliases")}
    assert aliases == {
        "levantamento romeno": 145, "rdl": 145, "romanian deadlift": 145, "stiff": 145,
        "smith": 42, "Stiff na Smith Machine": 42, "rdl com barra": 145,
    }
    assert db.one("exercise_external_mappings", 1)["exercise_id"] == 145
    assert db.one("exercise_catalog", 42)["keywords"] == "smith"
    assert db.one("exercise_catalog", 145)["keywords"] == (
        "stiff barra, rdl barra, stiff, romanian deadlift, rdl, levantamento romeno"
    )
    assert [db.one("exercise_catalog", i)["updated_at"] for i in (42, 145)] == ["a", "b"]


def _casa(db, nome):
    pool = []
    for row in db.query("SELECT id, name AS exercise_name, keywords FROM exercise_catalog ORDER BY id"):
        aliases = [r["alias"] for r in db.query("SELECT alias FROM exercise_aliases WHERE exercise_id = %s", (row["id"],))]
        amazfit = [r["external_name"] for r in db.query(
            "SELECT external_name FROM exercise_external_mappings WHERE exercise_id = %s", (row["id"],))]
        pool.append(linha_do_pool({**row, "primary_group": "Posterior de coxa"}, aliases, amazfit))
    return match_mapping(nome, None, pool)["id"]


def test_casamento_de_nomes_depois_da_migracao():
    db = _cenario()
    _up(db)
    genericos = ("Stiff", "RDL", "Romanian Deadlift", "Levantamento romeno", "Dumbell Romanian Deadlift", NEW_NAME)
    assert {nome: _casa(db, nome) for nome in genericos} == dict.fromkeys(genericos, 145)
    do_smith = ("Stiff no Smith", "Stiff na Smith Machine")
    assert {nome: _casa(db, nome) for nome in do_smith} == dict.fromkeys(do_smith, 42)


def test_apelido_e_mapeamento_ja_repetidos_no_145():
    db = _cenario()
    db.insert("exercise_aliases", {"id": 8, "exercise_id": 145, "alias": "Stiff"})
    db.insert("exercise_external_mappings", {
        "id": 2, "exercise_id": 145, "provider": "AMAZFIT", "external_name": "dumbell romanian deadlift",
        "is_active": 1, "updated_at": "d",
    })
    before = db.dump()
    _up(db)
    assert db.one("exercise_aliases", 5) is None and db.one("exercise_external_mappings", 1) is None
    assert db.one("exercise_aliases", 8)["exercise_id"] == 145
    _down(db)
    assert db.dump() == before


def test_segunda_execucao_nao_emite_statement():
    db = _cenario()
    _up(db)
    after = db.dump()
    assert _mod()["plan"](db) == []
    _up(db)
    assert db.dump() == after


def test_queda_em_qualquer_statement_termina_na_reexecucao_e_o_down_volta_ao_inicio():
    def cenario():
        db = _cenario()
        db.insert("progression_tracks", _track(9, 145, 34, "2026-03-01 10:00:00"))
        db.insert("progression_decisions", {"id": 2, "track_id": 9})
        db.insert("progression_decisions", {"id": 3, "track_id": 1})
        db.insert("exercise_aliases", {"id": 8, "exercise_id": 145, "alias": "stiff"})
        return db

    limpo = cenario()
    inicial = limpo.dump()
    _up(limpo)
    final, total = limpo.dump(), limpo.executed
    for ponto in range(total):
        db = cenario()
        db.fail_at = ponto
        with pytest.raises(RuntimeError, match="queda"):
            _up(db)
        db.fail_at = None
        _up(db)
        assert db.dump() == final, ponto
        _down(db)
        assert db.dump() == inicial, ponto


def test_down_volta_ao_inicio_e_e_idempotente(caplog):
    db = _cenario()
    inicial = db.dump()
    _up(db)
    with caplog.at_level(logging.WARNING, logger="fitness.migrate"):
        _down(db)
        assert db.dump() == inicial
        _down(db)
    assert db.dump() == inicial
    assert "nao restaurou" not in caplog.text
    # em dry-run nada e executado, entao nao ha o que conferir
    _up(db)
    db.dry_run, db.execute = True, lambda sql, params=None: 0
    with caplog.at_level(logging.WARNING, logger="fitness.migrate"):
        _down(db)
    assert "nao restaurou" not in caplog.text


def test_down_nao_toca_o_que_mudou_depois():
    db = _cenario()
    _up(db)
    db.set("UPDATE exercises SET original_name = 'renomeado' WHERE id = 1")
    db.set("UPDATE progression_tracks SET working_load_kg = '80.00' WHERE id = 1")
    db.set("UPDATE user_equipment_exercise_preferences SET stars = 1 WHERE user_id = 1")
    db.set("UPDATE equipment_exercises SET max_safe_rpe_override = 8 WHERE id = 417")
    _down(db)
    assert (1, 417, 1, "p1") in _notas(db)
    assert db.one("equipment_exercises", 417)["max_safe_rpe_override"] == 8
    assert (db.one("exercises", 1)["mapping_id"], db.one("exercises", 1)["original_name"]) == (145, "renomeado")
    assert db.one("progression_tracks", 1)["exercise_id"] == 145
    assert db.one("exercises", 2)["mapping_id"] == 42 and db.one("progression_tracks", 2)["exercise_id"] == 42


def test_down_nao_colide_com_linha_criada_depois_no_42(caplog):
    db = _cenario()
    _up(db)
    # o Smith continua ativo: nota e trilha novas no lugar antigo
    db.insert("user_equipment_exercise_preferences",
              {"user_id": 1, "equipment_exercise_id": 280, "stars": 2, "updated_at": "n"})
    db.insert("progression_tracks", _track(20, 42, 23, "2026-04-01 10:00:00"))
    with caplog.at_level(logging.WARNING, logger="fitness.migrate"):
        _down(db)
    assert "nao restaurou 1 linha(s) de progression_tracks" in caplog.text
    assert "nao restaurou 1 linha(s) de user_equipment_exercise_preferences" in caplog.text
    assert caplog.text.count("nao restaurou") == 2
    assert [n for n in _notas(db) if n[0] == 1] == [(1, 280, 2, "n"), (1, 417, 5, "p1")]
    assert db.one("progression_tracks", 1)["exercise_id"] == 145
    assert db.one("progression_tracks", 2)["exercise_id"] == 42
    assert db.one("exercises", 1)["mapping_id"] == 42


@pytest.mark.parametrize("no_145", [None, "2026-01-01 00:00:00", "2026-04-01 00:00:00"])
def test_reinicio_passa_para_o_145_sem_apagar_o_que_ja_havia(no_145):
    db = _cenario()
    db.insert("exercise_progression_resets",
              {"id": 1, "user_id": 1, "canonical_exercise_id": 42, "reset_at": "2026-03-01 00:00:00"})
    if no_145:
        db.insert("exercise_progression_resets",
                  {"id": 2, "user_id": 1, "canonical_exercise_id": 145, "reset_at": no_145})
    before = db.dump()
    _up(db)
    resets = _migrated(db, "exercise_progression_resets")
    assert {r["canonical_exercise_id"] for r in resets.values()} == {145}
    assert [r["reset_at"] for r in resets.values()] == ["2026-03-01 00:00:00"] + ([no_145] if no_145 else [])
    _down(db)
    assert db.dump() == before


def test_teto_de_carga_e_id_legado_so_avisam(caplog):
    db = _cenario()
    db.insert("user_equipment_load_ceilings", {"user_id": 1, "equipment_exercise_id": 280, "max_load_kg": "90"},
              {"user_id": 2, "equipment_exercise_id": 280, "max_load_kg": "80"},
              {"user_id": 1, "equipment_exercise_id": 417, "max_load_kg": "70"})
    db.insert("exercise_legacy_id_map", {"old_exercise_id": 42, "canonical_exercise_id": 42},
              {"old_exercise_id": 900, "canonical_exercise_id": 42})
    db.insert("exercises", {"id": 7, "mapping_id": 900, "equipment_id": None, "original_name": "legado"})
    db.insert("workout_plan_exercises", {"id": 5, "mapping_id": 900, "exercise_name": "legado"})
    ceilings = db.query("SELECT * FROM user_equipment_load_ceilings")
    with caplog.at_level(logging.WARNING, logger="fitness.migrate"):
        _up(db)
    assert "pulou 2 linha(s), user_equipment_load_ceilings" in caplog.text
    assert "pulou 1 linha(s), exercises: id legado" in caplog.text
    assert "pulou 1 linha(s), workout_plan_exercises: id legado" in caplog.text
    assert db.query("SELECT * FROM user_equipment_load_ceilings") == ceilings
    assert db.one("exercises", 7)["mapping_id"] == 900 and db.one("workout_plan_exercises", 5)["mapping_id"] == 900


def test_down_sem_backup_nao_faz_nada():
    db = _cenario()
    assert _mod()["plan_down"](db) == []


def test_sql_sem_dois_pontos_e_sem_chave_estrangeira():
    db = _cenario()
    db.insert("progression_tracks", _track(9, 145, 34, None))
    sqls = [s for s, _ in _mod()["plan"](db)]
    _up(db)
    sqls += [s for s, _ in _mod()["plan_down"](db)]
    sqls += [v for k, v in _mod().items() if k.endswith("_SQL")]
    assert not [s for s in sqls if ":" in s]
    assert "REFERENCES" not in _mod()["CREATE_BACKUP_SQL"]
