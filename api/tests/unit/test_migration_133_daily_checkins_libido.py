"""Plano da migracao 133 (`daily_checkins.libido`, #423). Rodar: cd api && python -m pytest tests/unit/test_migration_133_daily_checkins_libido.py -q --tb=line"""

from __future__ import annotations

import importlib

import pytest


def _m():
    return importlib.import_module("db.migrations.133_daily_checkins_libido")


class _Db:
    def __init__(self, tables, columns):
        self.tables, self.columns = set(tables), set(columns)

    def query(self, sql, params):
        if "information_schema.TABLES" in sql:
            return [{"TABLE_NAME": params[0]}] if params[0] in self.tables else []
        return [{"COLUMN_NAME": params[1]}] if params[1] in self.columns else []


def test_adiciona_a_coluna_nula_sem_fk_nem_check():
    (sql, params), = _m().plan(_Db({"daily_checkins"}, set()))
    assert sql == "ALTER TABLE daily_checkins ADD COLUMN libido TINYINT NULL" and params is None
    assert "REFERENCES" not in sql and "CHECK" not in sql


def test_idempotente_e_reversivel():
    m = _m()
    pronto = _Db({"daily_checkins"}, {"libido"})
    assert m.plan(pronto) == []
    assert m.plan_down(pronto) == [("ALTER TABLE daily_checkins DROP COLUMN libido", None)]
    assert m.plan_down(_Db({"daily_checkins"}, set())) == []


def test_sem_a_tabela_da_050_recusa():
    m = _m()
    with pytest.raises(m.DailyCheckinsLibidoMigrationError):
        m.plan(_Db(set(), set()))
