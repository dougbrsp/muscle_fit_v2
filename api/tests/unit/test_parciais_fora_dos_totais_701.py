"""#701: a aplicação de repetições PARCIAIS fica fora das repetições totais e da
tonelagem, pelo dono `set_types` (par SQL/Python) e nos três caminhos de escrita.

Rodar: cd api && python -m pytest tests/unit/test_parciais_fora_dos_totais_701.py
"""

from __future__ import annotations

import re
import sqlite3
from decimal import Decimal
from pathlib import Path

import pytest

from app import services, set_types
from app.load_conventions import sql_counts_in_tonnage
from app.services import compute_exercise_stats
from app.workout_sessions import _refresh_exercise_aggregates
from tests.unit import test_cod12_executemany as importacao
from tests.unit import test_f5_edicao_registro_vinculo_tecnica as edicao

# (nome, set_type, technique_code, anchor_set_number, soma?)
CASOS = [
    ("nulo", None, None, None, True),
    ("trabalho", "working", None, None, True),
    ("ancora_antiga_marcada", "working", "partial_reps", None, True),
    ("ancora_antiga_sem_tipo", None, "partial_reps", None, True),
    ("parcial_com_ancora", "forced_rep", "partial_reps", 1, False),
    ("parcial_sem_ancora", "forced_rep", "partial_reps", None, False),
    ("parcial_como_working_com_ancora", "working", "partial_reps", 1, False),
    ("parcial_grafia_legada", "forced_reps", "partial_reps", None, False),
    ("forcada", "forced_rep", "forced_reps", 1, True),
    ("negativa", "forced_rep", "negative_reps", 1, True),
    ("roubada", "forced_rep", "cheat_reps", 1, True),
    ("aplicacao_sem_codigo", "forced_rep", None, 1, True),
    ("rest_pause", "rest_pause", "rest_pause", 1, True),
    ("drop", "drop_set", "drop_set", 1, True),
    ("preparatoria", "warmup", None, None, True),
]


@pytest.mark.parametrize("nome,set_type,code,anchor,soma", CASOS, ids=[c[0] for c in CASOS])
def test_par_sql_e_python_concordam(nome, set_type, code, anchor, soma):
    row = {"set_type": set_type, "technique_code": code, "anchor_set_number": anchor}
    assert set_types.counts_in_rep_totals(row) is soma
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE s (set_type TEXT, technique_code TEXT, anchor_set_number INTEGER, measure TEXT)")
    conn.execute("INSERT INTO s VALUES (?, ?, ?, NULL)", (set_type, code, anchor))
    for sql in (set_types.sql_counts_in_rep_totals("es"), sql_counts_in_tonnage("NULL", set_alias="es")):
        assert bool(conn.execute(f"SELECT {sql} FROM s AS es").fetchone()[0]) is soma, sql


def test_alias_invalido():
    with pytest.raises(ValueError):
        set_types.sql_counts_in_rep_totals("es; DROP")


def _serie(n, reps, kg, set_type="working", code=None, anchor=None, rpe=8):
    return {"set_number": n, "set_type": set_type, "reps": reps, "weight_kg": Decimal(kg), "rpe": rpe,
            "technique_code": code, "anchor_set_number": anchor}


def _com_parciais():
    base = [_serie(n, 10, "45") for n in (1, 2, 3)]
    # carga menor e RPE diferente: provam que min/best/rpe não mudam com o corte
    return base + [_serie(n, reps, "45" if n == 4 else "20", "forced_rep", "partial_reps", 3, rpe=10)
                   for n, reps in ((4, 5), (5, 4))]


def test_agregado_corta_so_reps_e_volume():
    series = _com_parciais()
    stats = compute_exercise_stats(series)
    sem_corte = compute_exercise_stats([{**s, "technique_code": None} for s in series])
    assert (stats["reps_total"], sem_corte["reps_total"]) == (30, 39)
    assert stats["volume_kg"] == Decimal(1350)
    assert stats["sets_count"] == 5
    for chave in ("sets_count", "min_weight_kg", "best_weight_kg", "avg_rpe"):
        assert stats[chave] == sem_corte[chave], chave
    assert stats["min_weight_kg"] == Decimal(20)


def test_rest_pause_continua_somando():
    series = [_serie(n, 10, "33") for n in (1, 2, 3)]
    series += [_serie(n, reps, "33", "rest_pause", "rest_pause", 3) for n, reps in ((4, 4), (5, 3), (6, 2))]
    stats = compute_exercise_stats(series)
    assert (stats["reps_total"], stats["volume_kg"]) == (39, Decimal(1287))


class _SqliteCur:
    def __init__(self, conn):
        self.cur = conn.cursor()

    def execute(self, sql, params=()):
        self.cur.execute(sql.replace("%s", "?"), tuple(float(p) if isinstance(p, Decimal) else p for p in params))

    def fetchone(self):
        row = self.cur.fetchone()
        return dict(row) if row else None

    def fetchall(self):
        return [dict(r) for r in self.cur.fetchall()]


def test_escrita_pela_sessao_grava_sem_parciais():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE exercises (id, sets_count, reps_total, volume_kg, min_weight_kg,"
                 " best_weight_kg, avg_rpe, muscle_pain, joint_pain)")
    conn.execute("CREATE TABLE exercise_sets (exercise_id, set_number, set_type, reps, weight_kg, rpe, measure,"
                 " technique_code, anchor_set_number, muscle_pain, joint_pain, reps_pending DEFAULT 0)")
    conn.execute("INSERT INTO exercises (id) VALUES (1)")
    for s in _com_parciais():
        conn.execute(
            "INSERT INTO exercise_sets (exercise_id, set_number, set_type, reps, weight_kg, rpe, technique_code,"
            " anchor_set_number) VALUES (1, ?, ?, ?, ?, ?, ?, ?)",
            (s["set_number"], s["set_type"], s["reps"], float(s["weight_kg"]), s["rpe"], s["technique_code"],
             s["anchor_set_number"]),
        )
    _refresh_exercise_aggregates(_SqliteCur(conn), 1)
    row = conn.execute("SELECT sets_count, reps_total, volume_kg FROM exercises").fetchone()
    assert (row["sets_count"], row["reps_total"], row["volume_kg"]) == (5, 30, 1350)


@pytest.mark.parametrize("vinculo_gravado", [True, False], ids=["gravado", "derivado_da_ficha"])
def test_escrita_pela_edicao_grava_sem_parciais(monkeypatch, vinculo_gravado):
    updates: list = []
    original = edicao._Cursor.execute

    def execute(self, sql, params=None):
        if " ".join(sql.split()).startswith("UPDATE exercises"):
            updates.append(params)
        original(self, sql, params)

    monkeypatch.setattr(edicao._Cursor, "execute", execute)
    stored = [
        {"set_number": n, "set_type": s["set_type"],
         "technique_code": s["technique_code"] if vinculo_gravado else None,
         "anchor_set_number": s["anchor_set_number"] if vinculo_gravado else None}
        for n, s in enumerate(_com_parciais(), 1)
    ]
    sets = [{"set_number": s["set_number"], "set_type": s["set_type"], "reps": s["reps"],
             "weight_kg": s["weight_kg"]} for s in _com_parciais()]
    linhas, _ = edicao._run_update(monkeypatch, sets, stored, plan_technique="partial_reps")
    assert [code for _, _, code, _ in linhas] == [None] * 3 + ["partial_reps"] * 2
    sets_count, reps_total, volume = updates[0][4:7]
    assert (sets_count, reps_total, volume) == (5, 30, Decimal(1350))


def test_escrita_pela_importacao_agrega_o_que_grava(monkeypatch):
    """A importação não recebe `technique_code` e deriva `forced_reps`, nunca
    parcial: o agregado bate com o dono aplicado às linhas inseridas."""
    cur = importacao._ImportCursor()
    importacao._patch_import(monkeypatch, cur)
    sets = [{"set_number": 1, "set_type": "working", "reps": 10, "weight_kg": Decimal(45)},
            {"set_number": 2, "set_type": "forced_reps", "reps": 4, "weight_kg": Decimal(45)}]
    services.upsert_activity(
        {"external_id": "i701", "local_date": "2026-10-01", "name": "T",
         "exercises": [{"sequence": 1, "original_name": "Supino", "sets": sets}]},
        user_id=7,
    )
    exercicio = next(c[2] for c in cur.calls if c[1].startswith("INSERT INTO exercises"))
    linhas = next(c[2] for c in cur.calls if c[0] == "many" and "INSERT INTO exercise_sets" in c[1])
    assert [(r[2], r[10], r[11]) for r in linhas] == [("working", None, None), ("forced_rep", "forced_reps", 1)]
    assert (exercicio[5], exercicio[6], exercicio[7]) == (2, 14, Decimal(630))
    assert sets[1]["set_type"] == "forced_reps"  # o payload (hash) não é mutado


def test_regra_das_parciais_so_no_dono():
    """Guarda: ninguém compara o código das parciais fora de `set_types`."""
    literal = r"""['"]partial_reps['"]"""
    comparacao = re.compile(rf"(==|!=|<>|=|\bin\b|\bIN\b)\s*\(?\s*{literal}|{literal}\s*(==|!=|<>)")
    assert comparacao.search("WHERE es.technique_code <> 'partial_reps'")
    app = Path(set_types.__file__).parent
    achados = [
        f"{p.relative_to(app)}: {linha.strip()}"
        for p in app.rglob("*.py")
        if p.name != "set_types.py"
        for linha in p.read_text(encoding="utf-8").splitlines()
        if comparacao.search(linha)
    ]
    assert achados == []
