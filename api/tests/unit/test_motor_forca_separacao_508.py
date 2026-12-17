"""#508 E5a: o historico do motor de forca fica fora da progressao de hipertrofia
(decisao do usuario de 2026-12-17) e continua no e1RM e no recorde.

Dono: `app/domain/strength/history.py`. Rodar:
cd api && python -m pytest tests/unit/test_motor_forca_separacao_508.py
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from app import services
from app.domain.training_goal import TrainingGoal
from app.domain.strength import history
from app.domain.strength.history import sql_counts_for_hypertrophy_progression
from app.intelligence.dashboard import exposure_service as svc
from app.intelligence.progression_service import ProgressionService
from tests.support.fake_db import fake_transaction
from tests.unit.test_last_session_sets import _Cursor

FORCA = 1  # item de ficha com plano por serie
HIPERTROFIA = 2  # item de ficha sem plano por serie
LIVRE = 3  # treino livre (sem item de ficha)


def _linhas_que_contam(alias: str = "e") -> set[int]:
    """Roda o predicado do dono num SQLite em memoria (SQL portavel, sem MySQL)."""
    db = sqlite3.connect(":memory:")
    db.executescript(
        """
        CREATE TABLE workout_plan_exercises (id INTEGER PRIMARY KEY, set_plan_json TEXT);
        CREATE TABLE exercises (id INTEGER PRIMARY KEY, workout_plan_exercise_id INTEGER);
        INSERT INTO workout_plan_exercises VALUES (10, '[{"type": "top_set"}]'), (20, NULL);
        INSERT INTO exercises VALUES (1, 10), (2, 20), (3, NULL);
        """
    )
    sql = f"SELECT {alias}.id FROM exercises {alias} WHERE {sql_counts_for_hypertrophy_progression(alias)}"
    return {row[0] for row in db.execute(sql)}


def test_serie_de_ficha_de_forca_fica_fora_e_livre_e_hipertrofia_dentro():
    assert _linhas_que_contam() == {HIPERTROFIA, LIVRE}
    assert _linhas_que_contam("e2") == {HIPERTROFIA, LIVRE}


def test_alias_invalido_e_recusado():
    with pytest.raises(ValueError):
        sql_counts_for_hypertrophy_progression("e; DROP")


def test_predicado_sem_parametro_nem_chave_de_format():
    sql = sql_counts_for_hypertrophy_progression("e2")
    assert "%" not in sql and "{" not in sql and "}" not in sql


_LEITURAS_DA_PROGRESSAO = {
    "veredito por exercicio": svc.EXPOSURES_SQL_TEMPLATE,
    "lote": svc.BATCH_EXPOSURES_SQL_TEMPLATE,
    "progressoes por sessao": svc.SESSION_PROGRESSION_SQL_TEMPLATE,
    "lista do painel sem progressao": svc._STALL_EXERCISES_SQL,
    "bloco do painel sem progressao": svc._stall_chunk_sql("eqex.load_convention", 2),
}


@pytest.mark.parametrize("nome", sorted(_LEITURAS_DA_PROGRESSAO))
def test_leituras_da_progressao_deixam_a_forca_de_fora(nome):
    assert sql_counts_for_hypertrophy_progression("e2") in _LEITURAS_DA_PROGRESSAO[nome]


def test_e1rm_e_recorde_continuam_com_a_forca():
    # `current_e1rm_by_pair`, recorde e painel de forca leem com `all_goals=True`.
    assert "set_plan_json" not in svc.EXPOSURES_ALL_GOALS_SQL_TEMPLATE


def test_parametros_das_leituras_nao_mudam():
    # O filtro nao tem parametro: a contagem de `%s` e a mesma do template de recorde
    # mais o do objetivo.
    assert svc.EXPOSURES_SQL_TEMPLATE.count("%s") == svc.EXPOSURES_ALL_GOALS_SQL_TEMPLATE.count("%s") + 1


def test_contagem_de_parametros_do_lote_e_das_sessoes_igual_a_base():
    # Contagens medidas na base (develop antes da E5a), apos o `.format` real.
    lote = svc.BATCH_EXPOSURES_SQL_TEMPLATE.format(load_convention="eqex.load_convention")
    assert svc._BATCH_SELECTION_SQL.count("%s") == 6
    assert lote.count("%s") == 6
    for n_ids in (1, 3):
        sessoes = svc.SESSION_PROGRESSION_SQL_TEMPLATE.format(
            load_convention="eqex.load_convention", placeholders=", ".join(["%s"] * n_ids)
        )
        # (date_from, owner, date_to, *ids, date_from, lookback, limite) de `session_progressions`.
        assert sessoes.count("%s") == 6 + n_ids


def test_busca_da_curva_por_objetivo_deixa_a_forca_de_fora_e_o_recorde_nao():
    from app.analytics import _exercise_progress_match_sql

    predicado = sql_counts_for_hypertrophy_progression("e")
    assert predicado in _exercise_progress_match_sql(with_goal=True)
    assert "set_plan_json" not in _exercise_progress_match_sql(with_goal=False)
    assert _exercise_progress_match_sql(True).count("%s") == _exercise_progress_match_sql(False).count("%s") + 1


def test_sessoes_recentes_da_ia_deixam_a_forca_de_fora():
    service = object.__new__(ProgressionService)
    vistos: list[str] = []
    service._days_ago = lambda user_id, days: date(2026, 11, 1)
    service.fetch_all = lambda sql, params=(): vistos.append(sql) or []

    service.get_recent_sessions(days=30, user_id=1)

    assert sql_counts_for_hypertrophy_progression("e") in vistos[0]


def test_sessao_anterior_sem_forca_e_e1rm_com_forca(monkeypatch):
    cur = _Cursor([])
    monkeypatch.setattr(services, "transaction", fake_transaction(cur))

    services.get_last_session_sets(11, exclude_activity_id=99, training_goal=TrainingGoal.HYPERTROPHY.value)

    filtro = " ".join(sql_counts_for_hypertrophy_progression("e").split())
    anterior = next(sql for sql in cur.sql if "AS global_equipment_id" in sql)
    e1rm = next(sql for sql in cur.sql if sql.startswith("SELECT es.weight_kg, es.reps, es.rpe"))
    assert filtro in anterior
    assert "set_plan_json" not in e1rm


# Leitor por item (#508 E5): item de forca ve o historico completo; hipertrofia e
# treino livre nao veem a sessao de forca.
def _classifica(activity_id: int) -> bool:
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript(
        """
        CREATE TABLE workout_plan_exercises (id INTEGER PRIMARY KEY, plan_id INTEGER, sequence INTEGER,
                                             mapping_id INTEGER, set_plan_json TEXT);
        CREATE TABLE exercises (id INTEGER PRIMARY KEY, activity_id INTEGER, sequence INTEGER,
                                mapping_id INTEGER, workout_plan_exercise_id INTEGER);
        CREATE TABLE activities (id INTEGER PRIMARY KEY, workout_plan_id INTEGER);
        CREATE TABLE exercise_legacy_id_map (old_exercise_id INTEGER, canonical_exercise_id INTEGER);
        INSERT INTO workout_plan_exercises VALUES (10, 7, 1, 11, '[{"type": "top_set"}]'), (20, 8, 1, 11, NULL),
                                                  (30, 9, 1, 11, '[{"type": "top_set"}]');
        INSERT INTO activities VALUES (1, 7), (2, 8), (3, NULL), (4, 9);
        INSERT INTO exercises VALUES (100, 1, 1, 11, 10), (200, 2, 1, 11, 20), (300, 3, 1, 11, NULL);
        """
    )

    class _Cur:
        def execute(self, sql, params):
            self._row = db.execute(sql.replace("%s", "?"), params).fetchone()

        def fetchone(self):
            return dict(self._row) if self._row else None

    return history.current_item_is_strength(_Cur(), activity_id, 11)


def test_classificacao_do_item_atual():
    assert _classifica(1) is True  # linha da sessao com item de forca
    assert _classifica(2) is False  # hipertrofia
    assert _classifica(3) is False  # treino livre
    assert _classifica(4) is True  # sem linha ainda: o item da ficha da sessao
    assert history.current_item_is_strength(None, None, 11) is False


def test_item_de_ficha_lido():
    assert history.is_strength_item([{"type": "top_set"}]) is True
    assert history.is_strength_item(None) is False and history.is_strength_item([]) is False


class _CursorItem(_Cursor):
    def __init__(self, forca: bool):
        super().__init__([])
        self.forca = forca

    def execute(self, sql, params=None):
        super().execute(sql, params)
        if "AS is_strength" in sql:
            self._one = {"is_strength": self.forca}


@pytest.mark.parametrize("forca", [True, False])
def test_sessao_anterior_por_item(monkeypatch, forca):
    cur = _CursorItem(forca)
    monkeypatch.setattr(services, "transaction", fake_transaction(cur))

    services.get_last_session_sets(11, exclude_activity_id=99, training_goal=TrainingGoal.HYPERTROPHY.value)

    filtro = " ".join(sql_counts_for_hypertrophy_progression("e").split())
    anterior = next(sql for sql in cur.sql if "AS global_equipment_id" in sql)
    assert (filtro in anterior) is (not forca)


def test_veredito_do_briefing_por_item():
    class _Conn:
        def __init__(self):
            self.sql = []

        def cursor(self):
            conn = self

            class _C:
                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False

                def execute(self, sql, params=None):
                    conn.sql.append(sql)

                def fetchall(self):
                    return []

                def fetchone(self):
                    return None

            return _C()

    vistos = {}
    for forca in (True, False):
        conn = _Conn()
        svc.get_exposures_between(
            conn, 11, user_id=1, date_from=date(2026, 11, 1), date_to=date(2026, 12, 1),
            strength_item=forca, with_fatigue_context=False,
        )
        vistos[forca] = next(sql for sql in conn.sql if "sel.exercise_row_id" in sql)
    filtro = sql_counts_for_hypertrophy_progression("e2")
    assert filtro not in vistos[True] and filtro in vistos[False]
    assert svc.EXPOSURES_STRENGTH_ITEM_SQL_TEMPLATE.count("%s") == svc.EXPOSURES_SQL_TEMPLATE.count("%s")


def test_briefing_passa_o_item_de_forca(monkeypatch):
    from app import exercise_briefing as eb
    from app.intelligence.dashboard import time_windows

    recebidos = []
    monkeypatch.setattr(svc, "get_exposures_between", lambda *a, **k: recebidos.append(k["strength_item"]) or [])
    monkeypatch.setattr(time_windows, "user_timezone", lambda conn, uid: None)
    monkeypatch.setattr(time_windows, "user_today", lambda tz: date(2026, 12, 1))
    eb._performance(object(), 1, 11, None, None, ..., True)
    eb._performance(object(), 1, 11, None, None, ...)
    assert recebidos == [True, False]
