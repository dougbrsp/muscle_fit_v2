"""Plano da migração 127 (alternatives_json no item do slot, issue #356 fase A)
contra um `information_schema` sintético.

Rodar: cd api && python -m pytest tests/unit/test_migration_127_plano.py
"""

from __future__ import annotations

import functools

import pytest

from app import migrate as m

MIGRATION = m.DEFAULT_MIGRATIONS_DIR / "127_template_item_alternatives.py"
TABLE = "workout_plan_template_slot_items"


@functools.lru_cache(maxsize=1)
def _mod() -> dict:
    return m.load_python_migration(MIGRATION).__globals__


class FakeDB:
    def __init__(self, *, tabela=True, coluna=None):
        self.tabela = tabela
        self.coluna = coluna  # (tipo, nullable) ou None
        self.executed: list[str] = []

    def query(self, sql, params=None):
        assert ":" not in sql
        if "information_schema.TABLES" in sql:
            return [{"TABLE_NAME": TABLE}] if self.tabela else []
        if "information_schema.COLUMNS" in sql and self.coluna:
            tipo, nul = self.coluna
            return [{"TABLE_NAME": TABLE, "COLUMN_NAME": "alternatives_json", "COLUMN_TYPE": tipo, "IS_NULLABLE": nul}]
        return []

    def execute(self, sql, params=None):
        assert params is None
        self.executed.append(sql)


def test_coluna_ausente_gera_um_add_column():
    db = FakeDB()
    _mod()["up"](db)
    assert db.executed == [f"ALTER TABLE {TABLE} ADD COLUMN alternatives_json JSON NULL"]


def test_coluna_na_forma_esperada_nao_faz_nada():
    db = FakeDB(coluna=("json", "YES"))
    _mod()["up"](db)
    assert db.executed == []


@pytest.mark.parametrize("forma, erro", [(("text", "YES"), "esperado json"), (("json", "NO"), "IS_NULLABLE=NO")])
def test_forma_divergente_falha_antes_do_primeiro_statement(forma, erro):
    db = FakeDB(coluna=forma)
    with pytest.raises(Exception, match=erro) as exc:
        _mod()["up"](db)
    assert type(exc.value).__name__ == "TemplateItemAlternativesError"
    assert db.executed == []


def test_tabela_ausente_falha():
    db = FakeDB(tabela=False)
    with pytest.raises(Exception, match="nao existe"):
        _mod()["up"](db)
    assert db.executed == []


def test_down_so_solta_se_existe():
    db = FakeDB(coluna=("json", "YES"))
    _mod()["down"](db)
    assert db.executed == [f"ALTER TABLE {TABLE} DROP COLUMN alternatives_json"]
    vazio = FakeDB()
    _mod()["down"](vazio)
    assert vazio.executed == []


def test_ddl_sem_fk_default_nem_backfill():
    codigo = MIGRATION.read_text(encoding="utf-8").split('"""', 2)[2]
    for proibido in ("FOREIGN KEY", "REFERENCES", "exercise_catalog", "DEFAULT", "UPDATE ", "INSERT "):
        assert proibido not in codigo, proibido
