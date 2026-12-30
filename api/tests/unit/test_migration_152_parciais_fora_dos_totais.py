"""Migracao 152 (issue #701, parciais fora de reps_total/volume_kg), banco falso em SQLite.

Rodar: cd api && python -m pytest tests/unit/test_migration_152_parciais_fora_dos_totais.py
"""

from __future__ import annotations

import functools
import itertools
import logging
import sqlite3
from decimal import Decimal

from app import migrate as m
from app import set_types
from app.services import compute_exercise_stats

MIGRATION = m.DEFAULT_MIGRATIONS_DIR / "152_parciais_fora_dos_totais.py"
P = "partial_reps"


@functools.lru_cache(maxsize=1)
def _mod() -> dict:
    return m.load_python_migration(MIGRATION).__globals__


SCHEMA = """
CREATE TABLE exercises (id INTEGER PRIMARY KEY, user_id INT, sets_count INT, reps_total INT,
  volume_kg NUMERIC, best_weight_kg NUMERIC, avg_rpe NUMERIC, notes TEXT);
CREATE TABLE exercise_sets (id INTEGER PRIMARY KEY, exercise_id INT, set_number INT, set_type TEXT,
  reps INT, weight_kg NUMERIC, measure TEXT, technique_code TEXT, anchor_set_number INT,
  reps_pending INT DEFAULT 0);
"""


class FakeDB:
    def __init__(self, dry_run=False):
        self.con = sqlite3.connect(":memory:", isolation_level=None)
        self.con.row_factory = sqlite3.Row
        self.con.executescript(SCHEMA)
        self.dry_run = dry_run
        self.writes: list[str] = []

    @staticmethod
    def _args(sql, params):
        return sql.replace("%s", "?"), tuple(str(p) if isinstance(p, Decimal) else p for p in params or ())

    def query(self, sql, params=None):
        return [dict(r) for r in self.con.execute(*self._args(sql, params))]

    def execute(self, sql, params=None):
        self.writes.append(sql)
        if self.dry_run:
            return 0
        sql = sql.split(") ENGINE=")[0] + ")" if sql.startswith("CREATE TABLE") else sql
        return self.con.execute(*self._args(sql.replace("INSERT IGNORE", "INSERT OR IGNORE"), params)).rowcount

    def column_exists(self, table, column):
        return any(r["name"] == column for r in self.query(f"PRAGMA table_info({table})"))


def _set(reps=10, weight=20, set_type="working", code=None, anchor=None, measure=None, pending=0):
    return {
        "set_type": set_type, "reps": reps, "weight_kg": weight, "measure": measure,
        "technique_code": code, "anchor_set_number": anchor, "reps_pending": pending,
    }


def _partial(reps=4, weight=20, set_type="drop_set", anchor=1, **extra):
    return _set(reps, weight, set_type, P, anchor, **extra)


# id -> (usuario, series)
CASOS = {
    1: (1, [_set(), _partial()]),
    2: (2, [_set(), _partial(set_type="rest_pause", anchor=None)]),
    3: (1, [_set(), _set(3, set_type="rest_pause", code="rest_pause", anchor=1)]),  # rest-pause soma
    4: (2, [_set(), _set()]),  # sem tecnica
    5: (1, [_partial(), _partial(5)]),  # so parciais
    6: (2, [_set(weight=None), _partial(weight=None)]),  # sem carga
    7: (1, [_set(set_type="warm-up"), _set(), _partial()]),  # com preparatoria
    8: (2, [_set(None, measure="duration"), _set(8, measure="max_reps"), _set(), _partial()]),  # tempo
    9: (1, [_set(), _partial(), _partial(None, pending=1)]),  # pendente
    10: (2, [_set(code=P, anchor=None), _partial(set_type="working")]),  # ancora antiga marcada conta
    11: (1, [_set(), _partial(pending=1)]),  # so parcial pendente: fora do alvo
    12: (2, [_set(), _partial(set_type="warmup")]),  # parcial preparatoria: fora do alvo
}
ALVOS = [1, 2, 5, 6, 7, 8, 9, 10]
def _antigo(series):
    """O que o codigo anterior gravava (somava as parciais)."""
    stats = compute_exercise_stats([{**s, "technique_code": None} for s in series])
    return stats["reps_total"], stats["volume_kg"]


def _num(value):
    return None if value is None else Decimal(str(value))


def _cenario(**kwargs) -> FakeDB:
    db = FakeDB(**kwargs)
    ids = itertools.count(1)
    for exercise_id, (user, series) in CASOS.items():
        reps, volume = _antigo(series)
        db.con.execute(
            "INSERT INTO exercises VALUES (?, ?, 9, ?, ?, 20, 8, 'n')",
            (exercise_id, user, reps, None if volume is None else str(volume)),
        )
        for number, row in enumerate(series, 1):
            row = {"id": next(ids), "exercise_id": exercise_id, "set_number": number, **row}
            db.con.execute(
                f"INSERT INTO exercise_sets ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
                tuple(row.values()),
            )
    return db


def _exercicios(db) -> dict:
    return {r["id"]: r for r in db.query("SELECT * FROM exercises ORDER BY id")}


def _up(db):
    _mod()["up"](db)


def test_paridade_com_compute_exercise_stats():
    db = _cenario()
    _up(db)
    depois = _exercicios(db)
    for exercise_id, (_, series) in CASOS.items():
        stats = compute_exercise_stats(series)
        atual = depois[exercise_id]
        if exercise_id in ALVOS:
            assert (atual["reps_total"], _num(atual["volume_kg"])) == (stats["reps_total"], stats["volume_kg"]), exercise_id
    assert (depois[5]["reps_total"], depois[5]["volume_kg"]) == (0, None)
    assert (depois[6]["reps_total"], depois[6]["volume_kg"]) == (10, None)


def test_regra_congelada_igual_a_do_dono():
    tipos = [None, "", "outro", " Drop_Set ", *set_types.KNOWN_SET_TYPES, *set_types._ALIASES]
    medidas = [None, "", "reps", "duration", "max_reps", "x"]
    for set_type, code, anchor, measure, pending in itertools.product(tipos, (None, P, " Partial_Reps ", "drop_set"), (None, 1), medidas, (0, 1)):
        series = [_set(), _set(3, 7, set_type, code, anchor, measure, pending)]
        stats = compute_exercise_stats(series)
        assert _mod()["_totals"](series)[1:] == (stats["reps_total"], stats["volume_kg"]), series[1]


def test_so_alvos_mudam_e_so_as_duas_colunas():
    db = _cenario()
    antes, series = _exercicios(db), db.query("SELECT * FROM exercise_sets ORDER BY id")
    _up(db)
    depois = _exercicios(db)
    assert [i for i in depois if depois[i] != antes[i]] == ALVOS
    for i in ALVOS:
        assert {k for k in depois[i] if depois[i][k] != antes[i][k]} <= {"reps_total", "volume_kg"}
    assert db.query("SELECT * FROM exercise_sets ORDER BY id") == series


def test_backup_idempotencia_e_log(caplog):
    db = _cenario()
    antes = _exercicios(db)
    with caplog.at_level(logging.INFO, logger="fitness.migrate"):
        _up(db)
    assert "examinados=8 alterados=8 repeticoes retiradas=37 quilos retirados=660" in caplog.text
    backup = db.query("SELECT * FROM data_migration_701_backup ORDER BY exercise_id")
    assert [(r["exercise_id"], r["reps_total"], r["volume_kg"]) for r in backup] == [
        (i, antes[i]["reps_total"], antes[i]["volume_kg"]) for i in ALVOS
    ]
    assert all(r["created_at"] for r in backup)
    depois = _exercicios(db)
    caplog.clear()
    db.writes.clear()
    with caplog.at_level(logging.INFO, logger="fitness.migrate"):
        _up(db)
    assert db.writes == [_mod()["CREATE_BACKUP_SQL"]]
    assert "examinados=8 alterados=0" in caplog.text
    assert _exercicios(db) == depois
    assert db.query("SELECT * FROM data_migration_701_backup ORDER BY exercise_id") == backup
    # linha regravada com o valor antigo: corrige, sem sobrescrever o backup
    db.con.execute("UPDATE exercises SET reps_total = 99 WHERE id = 1")
    _up(db)
    assert _exercicios(db) == depois
    assert db.query("SELECT * FROM data_migration_701_backup ORDER BY exercise_id") == backup


def test_linha_ja_recalculada_por_edicao_fica():
    db = _cenario()
    db.con.execute("UPDATE exercises SET reps_total = 10, volume_kg = 200 WHERE id = 1")
    _up(db)
    assert db.query("SELECT * FROM data_migration_701_backup WHERE exercise_id = 1") == []
    assert _exercicios(db)[1]["reps_total"] == 10


def test_dry_run_nao_escreve_e_banco_atrasado_nao_le_colunas_novas():
    db = _cenario(dry_run=True)
    antes = _exercicios(db)
    _up(db)
    assert db.writes and _exercicios(db) == antes
    db = FakeDB(dry_run=True)
    db.con.executescript("DROP TABLE exercise_sets; CREATE TABLE exercise_sets (id INTEGER)")
    _up(db)
    assert db.writes == []


def test_sql_sem_dois_pontos_e_sem_chave_estrangeira():
    assert not [v for k, v in _mod().items() if k.endswith("_SQL") and ":" in v]
    assert "REFERENCES" not in _mod()["CREATE_BACKUP_SQL"]
