"""Migracao 140 (#508, entrega 4): `workout_plan_exercises.set_plan_json` (db falso)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest


def _m140():
    path = Path(__file__).resolve().parents[2] / "db" / "migrations" / "140_ficha_set_plan.py"
    spec = importlib.util.spec_from_file_location("m140", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _MigDB:
    def __init__(self, m, existe=False, tabelas=None, override=None):
        self.tabelas = tabelas if tabelas is not None else {t for t, *_ in m.COLUMNS}
        self.colunas = {
            (t, c): {"TABLE_NAME": t, "COLUMN_NAME": c, "COLUMN_TYPE": ty, "IS_NULLABLE": n, **(override or {})}
            for t, c, ty, n, _ in m.COLUMNS
            if existe
        }
        self.executed: list[str] = []

    def query(self, sql, params=None):
        if "information_schema.TABLES" in sql:
            return [{"TABLE_NAME": t} for t in self.tabelas]
        return list(self.colunas.values())

    def execute(self, sql, params=None):
        self.executed.append(sql)


def test_m140_adiciona_a_coluna_json_nula():
    m = _m140()
    db = _MigDB(m)
    assert [s for s, _ in m.plan(db)] == ["ALTER TABLE workout_plan_exercises ADD COLUMN set_plan_json JSON NULL"]
    m.up(db)
    assert db.executed == ["ALTER TABLE workout_plan_exercises ADD COLUMN set_plan_json JSON NULL"]


def test_m140_reexecucao_gera_zero_statements():
    m = _m140()
    db = _MigDB(m, existe=True)
    assert m.plan(db) == []
    m.up(db)
    assert db.executed == []


def test_m140_tipo_ou_nulabilidade_divergente_levanta_sem_executar():
    m = _m140()
    for over in ({"COLUMN_TYPE": "text"}, {"IS_NULLABLE": "NO"}):
        db = _MigDB(m, existe=True, override=over)
        with pytest.raises(m.FichaSetPlanError):
            m.up(db)
        assert db.executed == []


def test_m140_tabela_ausente_levanta_e_dry_run_planeja():
    m = _m140()
    with pytest.raises(m.FichaSetPlanError):
        m.plan(_MigDB(m, tabelas=set()))
    db = _MigDB(m, tabelas=set())
    db.dry_run = True
    assert len(m.plan(db)) == 1


def test_m140_down_so_dropa_se_existe():
    m = _m140()
    db = _MigDB(m, existe=True)
    m.down(db)
    assert db.executed == ["ALTER TABLE workout_plan_exercises DROP COLUMN set_plan_json"]
    vazio = _MigDB(m)
    m.down(vazio)
    assert vazio.executed == []
