"""Plano da migracao 134 (#421): `exercise_progression_resets`.

- Banco atual -> 1 statement (CREATE); convergido -> 0; `down` = DROP, idempotente.
"""

from __future__ import annotations

import functools
import re

from app import migrate as m

MIGRATION = m.DEFAULT_MIGRATIONS_DIR / "134_exercise_progression_resets.py"


@functools.lru_cache(maxsize=1)
def _module() -> dict:
    return m.load_python_migration(MIGRATION).__globals__


class FakeDB:
    def __init__(self, *, tabela=False):
        self.tabela = tabela
        self.executed: list = []

    def query(self, sql, params=None):
        assert ":" not in sql
        assert "information_schema.TABLES" in sql
        return [{"TABLE_NAME": "exercise_progression_resets"}] if self.tabela else []

    def execute(self, sql, params=None):
        assert ":" not in sql
        self.executed.append((sql, params))


def test_banco_atual_cria_a_tabela_num_statement():
    db = FakeDB()
    _module()["up"](db)
    assert db.executed == [(_module()["CREATE_SQL"], None)]


def test_convergido_nao_faz_nada_e_down_e_idempotente():
    db = FakeDB(tabela=True)
    _module()["up"](db)
    assert db.executed == []
    _module()["down"](db)
    assert db.executed == [(_module()["DROP_SQL"], None)]
    db2 = FakeDB()
    _module()["down"](db2)
    assert db2.executed == []


def test_ddl_forma_do_contrato():
    sql = " ".join(_module()["CREATE_SQL"].split())
    assert "CREATE TABLE IF NOT EXISTS exercise_progression_resets" in sql
    assert re.findall(r"REFERENCES (\w+)", sql) == ["users"]
    assert "ON DELETE CASCADE" in sql
    assert "canonical_exercise_id BIGINT NOT NULL" in sql and "exercise_catalog" not in sql
    assert "reset_at DATETIME NOT NULL" in sql
    assert "KEY idx_exercise_progression_resets_lookup (user_id, canonical_exercise_id, reset_at)" in sql
    assert "UNIQUE" not in sql
    for statement in (_module()["CREATE_SQL"], _module()["DROP_SQL"]):
        assert ":" not in statement and ";" not in statement


def test_tabela_da_migracao_e_a_do_dono():
    from app.domain.progression_reset import PROGRESSION_RESETS_TABLE

    assert _module()["TABLE"] == PROGRESSION_RESETS_TABLE
