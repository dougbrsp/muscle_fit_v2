"""Plano da migração 137 (`NA` da TACO vale 0 nos óleos, azeites e sais; ADR 0066).

- Banco com a 081 (NA em NULL) -> 9 UPDATE (4 campos dos óleos + 5 dos sais),
  cada um com `<campo> IS NULL` no WHERE e os ids como parâmetro.
- Reexecução -> 0; campo já preenchido nunca é sobrescrito; ids fora da lista
  nunca aparecem nos parâmetros.
- Tabela/linha ausentes: DRY-RUN planeja; execução real falha.
- `plan_down`: NULL só onde a célula está em 0 (`AND <campo> = 0`).
- As listas batem com os NULL da 081 e não incluem o que a TACO mediu.

Rodar: cd api && python -m pytest tests/unit/test_migration_137_plano.py
"""

from __future__ import annotations

import functools
from decimal import Decimal

import pytest

from app import migrate as m

MIGRATION = m.DEFAULT_MIGRATIONS_DIR / "137_taco_na_zero_oleos_sais.py"
M081 = m.DEFAULT_MIGRATIONS_DIR / "081_food_catalog_seed_taco.py"


@functools.lru_cache(maxsize=None)
def _globals(path) -> dict:
    return m.load_python_migration(path).__globals__


def _mod() -> dict:
    return _globals(MIGRATION)


def _seed_081() -> dict[str, dict]:
    return {r["source_id"]: dict(r) for r in _globals(M081)["seed_records"]()}


def _linhas_137() -> dict[str, dict]:
    """Linhas das listas depois da 137 (NA em 0)."""
    linhas = {sid: dict(_seed_081()[sid]) for sid in _mod()["all_ids"]()}
    for ids, campos in _mod()["GROUPS"]:
        for sid in ids:
            linhas[sid].update({c: Decimal("0.00") for c in campos})
    return linhas


class FakeDB:
    def __init__(self, *, tabela=True, linhas=None, dry_run=False):
        self.tabela = tabela
        self.linhas = {sid: dict(_seed_081()[sid]) for sid in _mod()["all_ids"]()} if linhas is None else linhas
        self.dry_run = dry_run

    def query(self, sql, params=None):
        if "information_schema.TABLES" in sql:
            return [{"TABLE_NAME": "food_items"}] if self.tabela else []
        if "information_schema.COLUMNS" in sql:
            return [{"COLUMN_NAME": c} for c in _globals(M081)["WRITE_COLUMNS"]]
        assert sql.startswith("SELECT source_id, ") and params[0] == "taco", sql
        colunas = sql[len("SELECT "): sql.index(" FROM")].split(", ")
        return [{c: self.linhas[sid].get(c) for c in colunas} for sid in params[1:] if sid in self.linhas]

    def execute(self, sql, params=None):
        raise AssertionError(f"escrita no plano: {sql}")


def _esperado(builder) -> list:
    return [builder(ids, c) for ids, campos in _mod()["GROUPS"] for c in campos]


def test_banco_com_a_081_faz_9_updates_so_onde_e_null():
    statements = _mod()["plan"](FakeDB())
    assert statements == _esperado(_mod()["zero_statement"]) and len(statements) == 9
    oleos = _mod()["OILS_IDS"]
    sql, params = statements[0]
    assert sql == (
        "UPDATE food_items SET protein_g = 0 WHERE source = %s AND source_id IN "
        f"({', '.join(['%s'] * len(oleos))}) AND protein_g IS NULL"
    )
    assert params == ("taco", *oleos)
    for sql, params in statements:
        assert sql.count("%s") == len(params) and "'" not in sql and ":" not in sql
        campo = sql.split(" SET ")[1].split(" = ")[0]
        assert sql.endswith(f"AND {campo} IS NULL"), "nunca sobrescreve campo preenchido"


def test_reexecucao_nao_faz_nada():
    assert _mod()["plan"](FakeDB(linhas=_linhas_137())) == []


def test_so_o_campo_que_ainda_tem_null_volta_ao_plano():
    linhas = _linhas_137()
    linhas["517"]["fiber_g"] = None
    linhas["260"]["sodium_mg"] = Decimal("5.00")  # preenchido (não 0): não é sobrescrito nem replanejado
    statements = _mod()["plan"](FakeDB(linhas=linhas))
    assert statements == [_mod()["zero_statement"](_mod()["SALTS_IDS"], "fiber_g")]


def test_ids_fora_da_lista_nunca_sao_tocados():
    ids = set(_mod()["all_ids"]())
    assert ids == {"259", "260", "267", "268", "269", "270", "271", "272", "516", "517"}
    for sql, params in _mod()["plan"](FakeDB()) + _mod()["plan_down"](FakeDB(linhas=_linhas_137())):
        assert params[0] == "taco" and set(params[1:]) <= ids and "source_id IN (" in sql
    assert not ids & {"450", "472", "261", "262"}  # iogurte abacaxi, aguardente, manteigas


def test_tabela_ou_linha_ausente_dry_run_planeja_e_execucao_real_falha():
    todos = _esperado(_mod()["zero_statement"])
    assert _mod()["plan"](FakeDB(tabela=False, dry_run=True)) == todos
    with pytest.raises(_mod()["TacoNaZeroError"], match="a 080 cria"):
        _mod()["up"](FakeDB(tabela=False))
    assert _mod()["plan"](FakeDB(linhas={}, dry_run=True)) == todos
    with pytest.raises(_mod()["TacoNaZeroError"], match="a 081 grava"):
        _mod()["up"](FakeDB(linhas={}))


def test_plan_down_devolve_null_so_onde_esta_em_0():
    assert _mod()["plan_down"](FakeDB(linhas=_linhas_137())) == _esperado(_mod()["revert_statement"])
    sql, _ = _mod()["revert_statement"](_mod()["SALTS_IDS"], "energy_kcal")
    assert sql.startswith("UPDATE food_items SET energy_kcal = NULL WHERE") and sql.endswith("AND energy_kcal = 0")
    assert _mod()["plan_down"](FakeDB()) == []  # 081 sem a 137: nada a desfazer
    assert _mod()["plan_down"](FakeDB(tabela=False)) == []
    linhas = _linhas_137()
    for ids, campos in _mod()["GROUPS"]:
        for sid in ids:
            linhas[sid].update({c: None for c in campos})
    linhas["517"]["fiber_g"] = Decimal("0.00")
    assert _mod()["plan_down"](FakeDB(linhas=linhas)) == [_mod()["revert_statement"](_mod()["SALTS_IDS"], "fiber_g")]


def test_listas_batem_com_os_null_da_081_e_nao_tocam_o_que_a_taco_mediu():
    seed = _seed_081()
    for ids, campos in _mod()["GROUPS"]:
        for sid in ids:
            assert all(seed[sid][c] is None for c in campos), sid
    for sid in _mod()["OILS_IDS"]:
        assert seed[sid]["energy_kcal"] == Decimal("884.00") and seed[sid]["total_fat_g"] == Decimal("100.00")
    for sid in _mod()["SALTS_IDS"]:
        assert seed[sid]["sodium_mg"] is not None
    assert "sodium_mg" not in _mod()["SALTS_NA_FIELDS"]
    assert not {"energy_kcal", "total_fat_g"} & set(_mod()["OILS_NA_FIELDS"])
    # Saturada, trans e açúcares: a TACO não tem o dado (saturada do óleo não é 0).
    assert not {"saturated_fat_g", "trans_fat_g", "total_sugars_g", "added_sugars_g"} & set(_mod()["all_fields"]())
