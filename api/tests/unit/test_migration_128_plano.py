"""Plano da migracao 128 (#385, L93c2): `nutrition_phase_periods` + `nutrition_plans.refeed_weekdays`.

- Banco atual -> 2 statements (CREATE + ADD COLUMN INSTANT); convergido -> 0.
- Forma divergente -> erro antes do primeiro statement; `down` = DROP COLUMN + DROP TABLE.
"""

from __future__ import annotations

import functools
import re

import pytest

from app import migrate as m

MIGRATION = m.DEFAULT_MIGRATIONS_DIR / "128_nutrition_phase_periods.py"
T = "nutrition_phase_periods"
COL_OK = ("varchar(16)", "YES", None)


@functools.lru_cache(maxsize=1)
def _module() -> dict:
    return m.load_python_migration(MIGRATION).__globals__


class FakeDB:
    def __init__(self, *, tabela=False, users=True, plans=True, coluna=None, colunas=None, indice=None, dry_run=False):
        self.tabela = tabela
        self.users = users
        self.plans = plans
        self.coluna = coluna  # (COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT) de refeed_weekdays; None = ausente
        self.colunas = dict(_module()["EXPECTED_COLUMNS"] if colunas is None else colunas)
        self.indice = _module()["EXPECTED_INDEX_COLUMNS"] if indice is None else indice
        self.dry_run = dry_run
        self.executed: list = []

    def query(self, sql, params=None):
        assert ":" not in sql
        if "information_schema.TABLES" in sql:
            return (
                ([{"TABLE_NAME": T, "ENGINE": "InnoDB"}] if self.tabela else [])
                + ([{"TABLE_NAME": "users", "ENGINE": "InnoDB"}] if self.users else [])
                + ([{"TABLE_NAME": "nutrition_plans", "ENGINE": "InnoDB"}] if self.plans else [])
            )
        if "information_schema.COLUMNS" in sql:
            linhas = (
                [{"TABLE_NAME": "users", "COLUMN_NAME": "id", "COLUMN_TYPE": "bigint", "IS_NULLABLE": "NO",
                  "COLUMN_KEY": "PRI", "COLUMN_DEFAULT": None}]
                if self.users
                else []
            )
            if self.tabela:
                linhas += [{"TABLE_NAME": T, "COLUMN_NAME": n, "COLUMN_TYPE": t, "IS_NULLABLE": nu, "COLUMN_KEY": "",
                            "COLUMN_DEFAULT": None} for n, (t, nu) in self.colunas.items()]
            if self.plans and self.coluna is not None:
                tipo, nul, default = self.coluna
                linhas.append({"TABLE_NAME": "nutrition_plans", "COLUMN_NAME": "refeed_weekdays", "COLUMN_TYPE": tipo,
                               "IS_NULLABLE": nul, "COLUMN_KEY": "", "COLUMN_DEFAULT": default})
            return linhas
        if "information_schema.STATISTICS" in sql:
            if not self.tabela:
                return []
            return [{"INDEX_NAME": "idx_npp_user_period", "SEQ_IN_INDEX": seq, "COLUMN_NAME": col}
                    for seq, col in enumerate(self.indice, 1)]
        raise AssertionError(f"leitura inesperada: {sql}")

    def execute(self, sql, params=None):
        assert ":" not in sql
        self.executed.append((sql, params))


CONVERGIDO = {"tabela": True, "coluna": COL_OK}


def test_banco_atual_cria_a_tabela_e_a_coluna():
    db = FakeDB()
    _module()["up"](db)
    assert db.executed == [(_module()["CREATE_SQL"], None), (_module()["ADD_COLUMN_SQL"], None)]
    assert _module()["ADD_COLUMN_SQL"] == (
        "ALTER TABLE nutrition_plans ADD COLUMN refeed_weekdays VARCHAR(16) NULL DEFAULT NULL, ALGORITHM=INSTANT"
    )


def test_so_a_coluna_falta_ou_so_a_tabela_falta():
    assert [s for s, _ in _module()["plan"](FakeDB(tabela=True))] == [_module()["ADD_COLUMN_SQL"]]
    assert [s for s, _ in _module()["plan"](FakeDB(coluna=COL_OK))] == [_module()["CREATE_SQL"]]


def test_convergido_nao_faz_nada():
    db = FakeDB(**CONVERGIDO)
    _module()["up"](db)
    assert db.executed == []
    assert _module()["plan"](FakeDB(**{**CONVERGIDO, "coluna": ("varchar(16)", "yes", None)})) == []


@pytest.mark.parametrize(
    "ajuste",
    [
        {"coluna": ("varchar(8)", "YES", None)},
        {"coluna": ("varchar(16)", "NO", None)},
        {"coluna": ("varchar(16)", "YES", "5")},
        {"colunas": {**_module()["EXPECTED_COLUMNS"], "kind": ("varchar(16)", "NO")}},
        {"colunas": {**_module()["EXPECTED_COLUMNS"], "kind": ("enum('diet_break','refeed')", "NO")}},
        {"colunas": {**_module()["EXPECTED_COLUMNS"], "ends_on": ("datetime", "NO")}},
        {"colunas": {k: v for k, v in _module()["EXPECTED_COLUMNS"].items() if k != "cancelled_at"}},
        {"indice": ("user_id",)},
    ],
)
def test_forma_divergente_falha_antes_do_primeiro_statement(ajuste):
    db = FakeDB(**{**CONVERGIDO, **ajuste})
    with pytest.raises(_module()["NutritionPhasePeriodsError"], match="Nenhum statement executado"):
        _module()["up"](db)
    assert db.executed == []


def test_tabelas_base_ausentes_e_dry_run():
    with pytest.raises(_module()["NutritionPhasePeriodsError"], match="128"):
        _module()["plan"](FakeDB(users=False))
    with pytest.raises(_module()["NutritionPhasePeriodsError"], match="128"):
        _module()["plan"](FakeDB(plans=False))
    assert len(_module()["plan"](FakeDB(users=False, plans=False, dry_run=True))) == 2


def test_down_solta_coluna_e_tabela_e_e_idempotente():
    db = FakeDB(**CONVERGIDO)
    _module()["down"](db)
    assert db.executed == [(_module()["DROP_COLUMN_SQL"], None), (_module()["DROP_TABLE_SQL"], None)]
    db2 = FakeDB()
    _module()["down"](db2)
    assert db2.executed == []


def test_ddl_fk_so_para_users_enum_fechado_e_sem_dois_pontos():
    sql = " ".join(_module()["CREATE_SQL"].split())
    assert re.findall(r"REFERENCES (\w+)", sql) == ["users"]
    assert "ON DELETE CASCADE" in sql and "exercise_catalog" not in sql and "UNIQUE" not in sql
    assert "kind ENUM('refeed','diet_break') NOT NULL" in sql
    assert "KEY idx_npp_user_period (user_id, starts_on, ends_on)" in sql
    for statement in (_module()["CREATE_SQL"], _module()["ADD_COLUMN_SQL"], _module()["DROP_COLUMN_SQL"]):
        assert ":" not in statement


def test_expected_columns_e_o_create_descrevem_as_mesmas_colunas():
    linhas = [linha.strip() for linha in _module()["CREATE_SQL"].splitlines()]
    nomes = [
        linha.split()[0]
        for linha in linhas
        if re.match(r"^[a-z_]+ ", linha) and not linha.startswith(("CREATE", "UNIQUE", "KEY", "CONSTRAINT"))
    ]
    assert set(nomes) == set(_module()["EXPECTED_COLUMNS"])
