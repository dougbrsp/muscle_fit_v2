"""Migracao 151 (#695): nutrition_phase_periods.training_expected, idempotente, com down e sem FK."""

from __future__ import annotations

import pytest

from app import migrate
from app import nutrition_schema as schema

_PATH = migrate.DEFAULT_MIGRATIONS_DIR / "151_phase_periods_training_expected.py"
_M = migrate.load_python_migration(_PATH).__globals__


class _Db:
    def __init__(self, *, tabela=True, coluna=None, dry_run=False):
        self.tabela, self.coluna, self.dry_run = tabela, coluna, dry_run
        self.sql: list[str] = []

    def query(self, sql, params=None):
        assert ":" not in sql
        if "information_schema.TABLES" in sql:
            return [{"TABLE_NAME": "nutrition_phase_periods"}] if self.tabela else []
        return [] if self.coluna is None else [{"COLUMN_TYPE": self.coluna[0], "IS_NULLABLE": self.coluna[1]}]

    def execute(self, sql, params=None):
        self.sql.append(sql)


def test_adiciona_a_coluna_nula_e_reexecucao_e_no_op():
    db = _Db()
    _M["up"](db)
    assert db.sql == ["ALTER TABLE nutrition_phase_periods ADD COLUMN training_expected TINYINT(1) NULL"]
    pronto = _Db(coluna=("tinyint(1)", "YES"))
    _M["up"](pronto)
    assert pronto.sql == []
    assert "FOREIGN KEY" not in _PATH.read_text(encoding="utf-8").upper()
    assert (_M["TABLE"], _M["COLUMN"]) == (schema.PHASE_PERIODS_TABLE, schema.PHASE_TRAINING_COLUMN)


def test_estado_incompativel_falha_antes_de_executar():
    for db in (_Db(coluna=("int", "YES")), _Db(coluna=("tinyint(1)", "NO")), _Db(tabela=False)):
        with pytest.raises(_M["PhaseTrainingExpectedError"]):
            _M["up"](db)
        assert db.sql == []


def test_dry_run_sem_tabela_planeja_e_down():
    assert len(_M["plan"](_Db(tabela=False, dry_run=True))) == 1
    db = _Db(coluna=("tinyint(1)", "YES"))
    _M["down"](db)
    assert db.sql == ["ALTER TABLE nutrition_phase_periods DROP COLUMN training_expected"]
    vazio = _Db()
    _M["down"](vazio)
    assert vazio.sql == []
