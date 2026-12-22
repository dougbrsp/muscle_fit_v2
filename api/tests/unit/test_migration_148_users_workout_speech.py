"""Migracao 148 (#626): users.workout_speech_enabled, idempotente, com down e sem FK."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parents[2] / "db" / "migrations" / "148_users_workout_speech.py"


def _mod():
    spec = importlib.util.spec_from_file_location("m148", _PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


m = _mod()


class _Db:
    def __init__(self, *, tabela=True, coluna=None, dry_run=False):
        self.tabela, self.coluna, self.dry_run = tabela, coluna, dry_run
        self.sql: list[str] = []

    def query(self, sql, params=None):
        if "information_schema.TABLES" in sql:
            return [{"TABLE_NAME": "users"}] if self.tabela else []
        if self.coluna is None:
            return []
        tipo, nulo = self.coluna
        return [{"TABLE_NAME": "users", "COLUMN_NAME": "workout_speech_enabled", "COLUMN_TYPE": tipo, "IS_NULLABLE": nulo}]

    def execute(self, sql, params=None):
        self.sql.append(sql)


def test_adiciona_coluna_desligada_e_reexecucao_e_no_op():
    db = _Db()
    m.up(db)
    assert db.sql == ["ALTER TABLE users ADD COLUMN workout_speech_enabled TINYINT(1) NOT NULL DEFAULT 0"]
    pronto = _Db(coluna=("tinyint(1)", "NO"))
    m.up(pronto)
    assert pronto.sql == []
    assert "FOREIGN KEY" not in _PATH.read_text(encoding="utf-8").upper()


def test_estado_incompativel_falha_antes_de_executar():
    for db in (_Db(coluna=("int", "NO")), _Db(coluna=("tinyint(1)", "YES")), _Db(tabela=False)):
        with pytest.raises(m.WorkoutSpeechError):
            m.up(db)
        assert db.sql == []


def test_dry_run_sem_tabela_planeja_e_down():
    assert len(m.plan(_Db(tabela=False, dry_run=True))) == 1
    db = _Db(coluna=("tinyint(1)", "NO"))
    m.down(db)
    assert db.sql == ["ALTER TABLE users DROP COLUMN workout_speech_enabled"]
    vazio = _Db()
    m.down(vazio)
    assert vazio.sql == []
