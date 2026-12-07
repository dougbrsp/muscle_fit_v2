"""Plano da migracao 136 (`exercise_catalog.movement` padronizado, #460). Rodar: cd api && python -m pytest tests/unit/test_migration_136_exercise_movement_pattern.py -q --tb=line"""

from __future__ import annotations

import importlib

import pytest

from app.domain import movement_patterns as mp


def _m():
    return importlib.import_module("db.migrations.136_exercise_movement_padronizado")


class _Db:
    """exercise_catalog fake: {id: [name, movement]}; aplica os UPDATEs do plano."""

    def __init__(self, rows, table=True, dry_run=False):
        self.rows = {i: list(v) for i, v in rows.items()}
        self.table, self.dry_run = table, dry_run

    def query(self, sql, params):
        if "information_schema.TABLES" in sql:
            return [{"TABLE_NAME": params[0]}] if self.table else []
        assert sql.startswith("SELECT id, name, movement FROM exercise_catalog WHERE id IN")
        return [
            {"id": i, "name": name.encode("utf-8"), "movement": movement}
            for i, (name, movement) in self.rows.items()
            if i in params
        ]

    def execute(self, sql, params):
        m = _m()
        value, i, name, ref = params
        assert sql in (m.UPDATE_SQL, m.DOWN_SQL)
        if i not in self.rows or self.rows[i][0] != name:
            return
        # UPDATE: grava se o atual != ref (NOT <=>); down: grava se o atual == ref.
        if (self.rows[i][1] != ref) if sql == m.UPDATE_SQL else (self.rows[i][1] == ref):
            self.rows[i][1] = value


def _prod_rows():
    return {i: [name, old] for i, name, old, _ in _m().REWRITE}


def test_dados_tem_ids_unicos_rotulos_do_dono_e_nada_igual():
    rewrite = _m().REWRITE
    assert len(rewrite) == 120  # 124 da proposta menos 4 que ja tinham o rotulo
    assert len({i for i, *_ in rewrite}) == 120
    assert [item for item in rewrite if not mp.is_valid_label(item[3])] == []
    assert all(old != new for _, _, old, new in rewrite)
    assert all(isinstance(name, str) and name for _, name, _, _ in rewrite)


def test_plano_reescreve_os_120_so_o_movement():
    m = _m()
    db = _Db(_prod_rows())
    plan = m.plan(db)
    assert len(plan) == 120
    assert all(sql == m.UPDATE_SQL for sql, _ in plan)
    assert "NOT (movement <=> %s)" in m.UPDATE_SQL and "biomechanical_pattern" not in m.UPDATE_SQL
    assert not any(sql.upper().startswith(("ALTER", "CREATE", "DROP")) for sql, _ in plan)
    m.up(db)
    assert {i: v[1] for i, v in db.rows.items()} == {i: new for i, _, _, new in m.REWRITE}


def test_reexecucao_gera_zero_statements():
    m = _m()
    db = _Db(_prod_rows())
    m.up(db)
    assert m.plan(db) == []


def test_nome_ou_id_divergente_nao_grava():
    m = _m()
    rows = _prod_rows()
    primeiro, segundo = m.REWRITE[0][0], m.REWRITE[1][0]
    rows[primeiro][0] = "Outro exercicio"
    del rows[segundo]
    db = _Db(rows)
    assert len(m.plan(db)) == 118
    m.up(db)
    assert db.rows[primeiro][1] == m.REWRITE[0][2]
    assert m.plan(db) == []


def test_valor_ja_editado_e_substituido_pelo_padrao():
    m = _m()
    rows = _prod_rows()
    alvo = m.REWRITE[0][0]
    rows[alvo][1] = "Tronco / core"
    db = _Db(rows)
    plan = m.plan(db)
    assert len(plan) == 120 and any(params[1] == alvo for _, params in plan)
    m.up(db)
    assert db.rows[alvo][1] == m.REWRITE[0][3]
    assert m.plan(db) == []


def test_down_restaura_o_antigo_so_onde_ainda_e_o_rotulo_gravado():
    m = _m()
    db = _Db(_prod_rows())
    m.up(db)
    editado = m.REWRITE[0][0]
    db.rows[editado][1] = "Agachar"
    down = m.plan_down(db)
    assert len(down) == 119 and all(sql == m.DOWN_SQL for sql, _ in down)
    m.down(db)
    esperado = {i: old for i, _, old, _ in m.REWRITE}
    esperado[editado] = "Agachar"
    assert {i: v[1] for i, v in db.rows.items()} == esperado
    assert m.plan_down(db) == []


def test_banco_sem_as_linhas_gera_zero():
    m = _m()
    assert m.plan(_Db({})) == []
    assert m.plan_down(_Db({})) == []


def test_sem_tabela_recusa_e_dry_run_planeja_nada():
    m = _m()
    with pytest.raises(m.ExerciseMovementMigrationError):
        m.plan(_Db({}, table=False))
    assert m.plan(_Db({}, table=False, dry_run=True)) == []
