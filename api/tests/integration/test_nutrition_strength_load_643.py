"""#643: a leitura NEAT das sessões e séries (`nutrition_targets_service.load_sessions`) contra um MySQL real.

O que só o banco prova: as colunas e os JOINs existem (vínculo do relógio, catálogo direto e pelo mapa legado), a série
com reps pendentes fica de fora, o exercício sem vínculo não perde as séries e nada de outro usuário entra."""

from __future__ import annotations

import uuid
from datetime import date

import pytest

from app import nutrition_targets_service as svc
from app.db import transaction
from tests.support.muscle_groups_mapped import raw_connection

DIA = date(2026, 3, 10)
CATALOGO, LEGADO = 964301, 964302


def _insert(cur, tabela: str, **valores) -> int:
    colunas = ", ".join(valores)
    marcas = ", ".join(["%s"] * len(valores))
    cur.execute(f"INSERT INTO {tabela} ({colunas}) VALUES ({marcas})", tuple(valores.values()))
    return cur.lastrowid


@pytest.fixture
def cenario(mysql_schema):
    with raw_connection(mysql_schema) as conn, conn.cursor() as cur:
        usuarios = [
            _insert(cur, "users", username=f"forca-643-{uuid.uuid4().hex[:12]}", password_hash="x", role="regular")
            for _ in range(2)
        ]
        cur.execute("SET FOREIGN_KEY_CHECKS = 0")  # o id legado não está no catálogo
        try:
            cur.execute("DELETE FROM exercise_legacy_id_map WHERE old_exercise_id = %s", (LEGADO,))
            cur.execute("DELETE FROM exercise_catalog WHERE id = %s", (CATALOGO,))
            _insert(cur, "exercise_catalog", id=CATALOGO, name=f"Agachamento 643 {uuid.uuid4().hex[:8]}", movement="Agachar")
            _insert(cur, "exercise_legacy_id_map", old_exercise_id=LEGADO, canonical_exercise_id=CATALOGO)

            def sessao(user_id: int, **extra) -> int:
                return _insert(cur, "activities", user_id=user_id, local_date=DIA, name="Treino", session_status="done",
                               duration_seconds=10800, **extra)

            def exercicio(activity_id: int, sequencia: int, mapping_id, *series: dict) -> None:
                exercise_id = _insert(cur, "exercises", activity_id=activity_id, sequence=sequencia,
                                      original_name=f"ex {sequencia}", mapping_id=mapping_id, sets_count=len(series))
                for numero, serie in enumerate(series, 1):
                    _insert(cur, "exercise_sets", exercise_id=exercise_id, set_number=numero, **serie)

            principal = sessao(usuarios[0], calories_kcal=600)
            exercicio(principal, 1, CATALOGO, {"reps": 12, "set_type": "warmup"}, {"reps": 8, "reps_left": 8, "reps_right": 9},
                      {"reps": None, "reps_pending": 1})
            exercicio(principal, 2, LEGADO, {"reps": 10})
            exercicio(principal, 3, None, {"reps": None, "duration_seconds": 40, "measure": "duration"})
            relogio = _insert(cur, "intervals_activities", user_id=usuarios[0], external_id=f"i-{uuid.uuid4().hex}",
                              activity_date=DIA, elapsed_time_seconds=5400, moving_time_seconds=1200, calories_kcal=600)
            _insert(cur, "activity_intervals_link", user_id=usuarios[0], activity_id=principal, intervals_activity_id=relogio,
                    intervals_external_id="x", match_status="MATCHED", match_delta_seconds=0, calories_kcal=600)

            manual = sessao(usuarios[0], calories_kcal=350, calories_source="manual")
            alheia = sessao(usuarios[1], calories_kcal=999)
            exercicio(alheia, 1, CATALOGO, {"reps": 99})
        finally:
            cur.execute("SET FOREIGN_KEY_CHECKS = 1")
    yield usuarios[0], principal, manual
    with raw_connection(mysql_schema) as conn, conn.cursor() as cur:
        marcas = (usuarios[0], usuarios[1])
        for tabela in ("activities", "intervals_activities"):  # cascata: exercícios, séries e vínculo
            cur.execute(f"DELETE FROM {tabela} WHERE user_id IN (%s, %s)", marcas)
        cur.execute("DELETE FROM users WHERE id IN (%s, %s)", marcas)
        cur.execute("DELETE FROM exercise_legacy_id_map WHERE old_exercise_id = %s", (LEGADO,))
        cur.execute("DELETE FROM exercise_catalog WHERE id = %s", (CATALOGO,))


def test_le_series_relogio_e_kcal_manual_so_do_usuario(cenario):
    user_id, _principal, _manual = cenario
    with transaction() as conn, conn.cursor() as cur:
        fatos = svc.load_sessions(cur, user_id, DIA, DIA, strength_facts=True)[DIA]
    principal, manual = fatos
    assert [(s.reps, s.duration_seconds, s.movement, s.measure) for s in principal.sets] == [
        (12, None, "Agachar", "reps"), (8, None, "Agachar", "reps"), (10, None, "Agachar", "reps"),
        (None, 40, None, "duration"),
    ]
    assert (principal.sets[1].reps_left, principal.sets[1].reps_right) == (8, 9)
    assert principal.watch_duration_seconds == 5400 and principal.manual_kcal is False
    assert manual.sets == () and manual.watch_duration_seconds is None and manual.manual_kcal is True
