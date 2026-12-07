"""Plano da migracao 135: UNIQUE (name) -> UNIQUE (name, fabricante normalizado) em `equipment`."""

from __future__ import annotations

import pytest

from app import migrate as m

MOD = m.load_python_migration(m.DEFAULT_MIGRATIONS_DIR / "135_equipment_nome_por_fabricante.py").__globals__
CREATE = "ALTER TABLE equipment ADD UNIQUE KEY uq_equipment_nome_fabricante (name, (IFNULL(TRIM(manufacturer), '')))"
DROP = "ALTER TABLE equipment DROP INDEX uq_equipment_name"

OLD = [("uq_equipment_name", "name", None, 0)]
NEW = [
    ("uq_equipment_nome_fabricante", "name", None, 0),
    ("uq_equipment_nome_fabricante", None, "ifnull(trim(`manufacturer`),_utf8mb4'')", 0),
]


class _DB:
    def __init__(self, indexes, engine="InnoDB", duplicatas=None, tabela=True):
        self.indexes, self.engine, self.duplicatas, self.tabela = indexes, engine, duplicatas or [], tabela
        self.statements = []

    def query(self, sql, params=None):
        if "information_schema.TABLES" in sql:
            return [{"TABLE_NAME": "equipment", "ENGINE": self.engine}] if self.tabela else []
        if "information_schema.STATISTICS" in sql:
            return [
                {"INDEX_NAME": i, "COLUMN_NAME": c, "EXPRESSION": e, "NON_UNIQUE": nu} for i, c, e, nu in self.indexes
            ]
        assert "HAVING COUNT(*) > 1" in sql
        return self.duplicatas

    def execute(self, sql, params=None):
        self.statements.append(sql)


def _plan(db):
    return [sql for sql, _ in MOD["plan"](db)]


def test_so_indice_antigo_cria_o_novo_antes_de_remover_o_antigo():
    assert _plan(_DB(OLD)) == [CREATE, DROP]


def test_so_indice_novo_nao_faz_nada():
    assert _plan(_DB(NEW)) == []


def test_ambos_remove_so_o_antigo():
    assert _plan(_DB(OLD + NEW)) == [DROP]


def test_nenhum_confere_conflito_e_cria_o_novo():
    assert _plan(_DB([])) == [CREATE]


def test_nenhum_com_conflito_falha_sem_aplicar_nada():
    db = _DB([], duplicatas=[{"name": "Leg press", "fabricante": "", "n": 2}])
    with pytest.raises(MOD["EquipmentNomeFabricanteError"], match="Nenhum statement executado"):
        MOD["up"](db)
    assert db.statements == []


@pytest.mark.parametrize(
    "indexes",
    [
        [("uq_equipment_name", "name", None, 1)],  # nao unico
        [("uq_equipment_name", "notes", None, 0)],  # coluna errada
        [("uq_equipment_nome_fabricante", "name", None, 0), ("uq_equipment_nome_fabricante", "manufacturer", None, 0)],
        [("uq_equipment_nome_fabricante", "name", None, 0), ("uq_equipment_nome_fabricante", None, "lower(`model`)", 0)],
    ],
)
def test_formato_incompativel_falha_sem_aplicar_nada(indexes):
    db = _DB(indexes)
    with pytest.raises(MOD["EquipmentNomeFabricanteError"]):
        MOD["up"](db)
    assert db.statements == []


def test_tabela_ausente_ou_nao_innodb_falha():
    with pytest.raises(MOD["EquipmentNomeFabricanteError"]):
        _plan(_DB(OLD, tabela=False))
    with pytest.raises(MOD["EquipmentNomeFabricanteError"]):
        _plan(_DB(OLD, engine="MyISAM"))


def test_reexecucao_converge_para_zero_statements():
    db = _DB(OLD)
    MOD["up"](db)
    assert db.statements == [CREATE, DROP]
    db.indexes = NEW  # estado apos aplicar
    db.statements.clear()
    MOD["up"](db)
    assert db.statements == []
