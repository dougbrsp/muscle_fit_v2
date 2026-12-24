"""Migracao 149 (#643): nutrition_day_closures.source, idempotente, com down e sem FK."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from app.domain.nutrition.adaptive_energy import CLOSE_SOURCE_AUTO, CLOSE_SOURCE_MANUAL

_PATH = Path(__file__).resolve().parents[2] / "db" / "migrations" / "149_nutrition_day_closures_source.py"


def _mod():
    spec = importlib.util.spec_from_file_location("m149", _PATH)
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
            return [{"TABLE_NAME": "nutrition_day_closures"}] if self.tabela else []
        if self.coluna is None:
            return []
        tipo, nulo = self.coluna
        return [{"TABLE_NAME": "nutrition_day_closures", "COLUMN_NAME": "source", "COLUMN_TYPE": tipo, "IS_NULLABLE": nulo}]

    def execute(self, sql, params=None):
        self.sql.append(sql)


def test_adiciona_a_origem_manual_e_reexecucao_e_no_op():
    db = _Db()
    m.up(db)
    assert db.sql == [
        f"ALTER TABLE nutrition_day_closures ADD COLUMN source VARCHAR(16) NOT NULL DEFAULT '{CLOSE_SOURCE_MANUAL}'"
    ]
    assert len(CLOSE_SOURCE_MANUAL) <= 16 and len(CLOSE_SOURCE_AUTO) <= 16
    pronto = _Db(coluna=("varchar(16)", "NO"))
    m.up(pronto)
    assert pronto.sql == []
    assert "FOREIGN KEY" not in _PATH.read_text(encoding="utf-8").upper()


def test_estado_incompativel_falha_antes_de_executar():
    for db in (_Db(coluna=("varchar(8)", "NO")), _Db(coluna=("varchar(16)", "YES")), _Db(tabela=False)):
        with pytest.raises(m.DayClosureSourceError):
            m.up(db)
        assert db.sql == []


def test_dry_run_sem_tabela_planeja_e_down():
    assert len(m.plan(_Db(tabela=False, dry_run=True))) == 1
    db = _Db(coluna=("varchar(16)", "NO"))
    m.down(db)
    assert db.sql == ["ALTER TABLE nutrition_day_closures DROP COLUMN source"]
    vazio = _Db()
    m.down(vazio)
    assert vazio.sql == []
