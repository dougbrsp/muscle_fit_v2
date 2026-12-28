"""Migracao 150 (issue #689, Stiff no Smith -> barra olimpica) no MySQL, nos
dois backends - PyMySQL e o caminho de PRODUCAO (shim `app/db_dataapi.py` +
dublê da RDS Data API): `up` duas vezes e `down`, nenhuma serie muda e o
estado depois do `down` e igual ao inicial.

Schema proprio (`*_p150_test`), apagado ao final. A semeadura desliga
FOREIGN_KEY_CHECKS para nao montar os pais irrelevantes; a migracao roda em
outra conexao, com as FKs ligadas.
"""

from __future__ import annotations

import json
import os

import pytest

from app import migrate as m
from tests.support.dataapi_backend import BACKENDS, raw_mysql, use_dataapi
from tests.support.migrations import recreate_schema_with_all_migrations

MIGRATION = m.DEFAULT_MIGRATIONS_DIR / "150_stiff_smith_para_barra_olimpica.py"
NEW_NAME = "Stiff com barra olímpica"
USER, GYM_A, GYM_B, GYM_SEM = 9001, 9001, 9002, 9003
USER_2, PAIR_OLD, PAIR_NEW = 9002, 9001, 9002
LINK_A_OLD, LINK_A_NEW, LINK_B_OLD, LINK_B_NEW, LINK_SEM_OLD = 9001, 9002, 9003, 9004, 9005

# tabela -> (filtro, ordem)
SNAPSHOT = {
    "exercise_catalog": ("id IN (42, 145)", "id"),
    "exercises": ("1 = 1", "id"),
    "exercise_sets": ("1 = 1", "id"),
    "workout_plan_exercises": ("1 = 1", "id"),
    "workout_plan_template_slot_items": ("1 = 1", "id"),
    "workout_plan_template_drafts": ("1 = 1", "template_id"),
    "progression_tracks": ("1 = 1", "id"),
    "progression_decisions": ("1 = 1", "id"),
    "exercise_aliases": ("exercise_id IN (42, 145)", "id"),
    "exercise_external_mappings": ("exercise_id IN (42, 145)", "id"),
    "equipment_exercises": ("exercise_id IN (42, 145)", "id"),
    "user_equipment_exercise_preferences": ("1 = 1", "user_id, equipment_exercise_id"),
    "exercise_progression_resets": ("1 = 1", "id"),
}


def _kwargs() -> dict:
    return dict(
        host=os.environ["MYSQL_HOST"],
        port=int(os.environ["MYSQL_PORT"]),
        user=os.environ["MYSQL_USER"],
        password=os.environ["MYSQL_PASSWORD"],
    )


@pytest.fixture(scope="module")
def schema():
    base = os.environ["MYSQL_DATABASE"]
    database = f"{base[: -len('_test')]}_p150_test"
    recreate_schema_with_all_migrations(database=database, **_kwargs())
    yield database
    assert database.endswith("_test")
    with raw_mysql(database="information_schema", **_kwargs()) as conn:
        with conn.cursor() as cur:
            cur.execute(f"DROP DATABASE IF EXISTS `{database}`")


def _insert(cur, table: str, **row) -> None:
    marks = ", ".join(["%s"] * len(row))
    cur.execute(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({marks})", tuple(row.values()))


def _seed(cur) -> None:
    cur.execute("SET FOREIGN_KEY_CHECKS = 0")
    cur.execute("DROP TABLE IF EXISTS data_migration_689_backup")
    for table in SNAPSHOT:
        if table != "exercise_catalog":
            cur.execute(f"DELETE FROM {table}")
    cur.execute("DELETE FROM users WHERE id IN (%s, %s)", (USER, USER_2))
    cur.execute("DELETE FROM gym_equipment WHERE mapping_id IN (42, 145) OR gym_id IN (%s, %s, %s)",
                (GYM_A, GYM_B, GYM_SEM))
    cur.execute("DELETE FROM equipment_exercises WHERE exercise_id IN (42, 145)")
    cur.execute("DELETE FROM exercise_catalog WHERE id IN (42, 145) OR name IN (%s, %s)", ("Stiff no Smith", NEW_NAME))
    cur.execute("DELETE FROM equipment WHERE id IN (23, 34) OR name IN (%s, %s)",
                ("Smith Machine vertical", "Barra reta"))

    _insert(cur, "users", id=USER, username="stiff689", password_hash="!")
    _insert(cur, "users", id=USER_2, username="stiff689b", password_hash="!")
    _insert(cur, "exercise_catalog", id=42, name="Stiff no Smith",
            keywords="stiff, romanian deadlift, rdl, smith, levantamento romeno")
    _insert(cur, "exercise_catalog", id=145, name=NEW_NAME, keywords="stiff barra, rdl barra")
    _insert(cur, "equipment", id=23, name="Smith Machine vertical")
    _insert(cur, "equipment", id=34, name="Barra reta")
    _insert(cur, "equipment_exercises", id=PAIR_OLD, equipment_id=23, exercise_id=42)
    _insert(cur, "equipment_exercises", id=PAIR_NEW, equipment_id=34, exercise_id=145)
    # USER sem conflito; USER_2 ja avaliou o par novo
    for user, pair, stars in ((USER, PAIR_OLD, 5), (USER_2, PAIR_OLD, 4), (USER_2, PAIR_NEW, 3)):
        _insert(cur, "user_equipment_exercise_preferences", user_id=user, equipment_exercise_id=pair,
                stars=stars, updated_at="2026-01-01 12:00:00")
    for link, gym, exercise, equipment in (
        (LINK_A_OLD, GYM_A, 42, 23), (LINK_A_NEW, GYM_A, 145, 34),
        (LINK_B_OLD, GYM_B, 42, 23), (LINK_B_NEW, GYM_B, 145, 34),
        (LINK_SEM_OLD, GYM_SEM, 42, 23),
    ):
        _insert(cur, "gym_equipment", id=link, gym_id=gym, mapping_id=exercise, equipment_id=equipment)

    for row_id, link, name in (
        (1, LINK_A_OLD, "Stiff no Smith"),
        (2, LINK_B_OLD, "Stiff na Smith Machine"),
        (3, None, "Stiff no Smith"),
        (4, LINK_SEM_OLD, "Stiff no Smith"),
    ):
        _insert(cur, "exercises", id=row_id, activity_id=1, sequence=row_id, original_name=name,
                mapping_id=42, equipment_id=link)
        _insert(cur, "exercise_sets", id=row_id, exercise_id=row_id, set_number=1, reps=12, weight_kg=10, rpe=9)
    for row_id, link, equipment_name in (
        (1, LINK_A_OLD, "Smith Machine vertical"), (2, None, None), (3, LINK_SEM_OLD, "Smith Machine vertical"),
    ):
        _insert(cur, "workout_plan_exercises", id=row_id, plan_id=1, sequence=row_id, exercise_name="Stiff no Smith",
                mapping_id=42, preferred_equipment_id=link, equipment_name=equipment_name,
                prescription_json=json.dumps({"load_target": "10kg"}))

    items = "workout_plan_template_slot_items"
    alternative = json.dumps([{"mapping_id": 42, "equipment_id": 23}])
    _insert(cur, items, id=1, slot_id=1, item_order=1, item_kind="equipment", mapping_id=42, equipment_id=23)
    _insert(cur, items, id=2, slot_id=1, item_order=2, item_kind="equipment", mapping_id=None, equipment_id=None,
            alternatives_json=alternative)
    _insert(cur, items, id=3, slot_id=1, item_order=3, item_kind="exercise", mapping_id=42, equipment_id=None)
    _insert(cur, "workout_plan_template_drafts", template_id=1, payload=json.dumps(
        {"name": "Modelo", "slots": [{"items": [{"mapping_id": 42, "equipment_id": 23, "rest_seconds": None}]}]}))

    track = dict(user_id=USER, engine_version="progression-v2.0.0", working_load_kg=75)
    # par descansado em conflito (a do 145 e mais recente e mesmo assim sai) e pre-fatigado sem conflito
    _insert(cur, "progression_tracks", id=1, exercise_id=42, equipment_id=23, fatigue_context="rested",
            last_executed_at="2026-02-01 10:00:00", updated_at="2026-02-01 12:00:00", **track)
    _insert(cur, "progression_tracks", id=2, exercise_id=42, equipment_id=23, fatigue_context="pre_fatigued",
            last_executed_at=None, updated_at="2026-02-01 12:00:00", **track)
    _insert(cur, "progression_tracks", id=3, exercise_id=145, equipment_id=34, fatigue_context="rested",
            last_executed_at="2026-03-01 10:00:00", updated_at="2026-03-01 12:00:00", **track)
    _insert(cur, "progression_decisions", id=1, group_state_id=1, track_id=3, user_id=USER, kind="EVALUATION",
            decision="HOLD", engine_version="progression-v2.0.0")

    for alias in ("stiff", "rdl", "romanian deadlift", "levantamento romeno", "smith", "Stiff na Smith Machine"):
        _insert(cur, "exercise_aliases", exercise_id=42, alias=alias)
    _insert(cur, "exercise_aliases", exercise_id=145, alias="Stiff")
    _insert(cur, "exercise_external_mappings", exercise_id=42, provider="AMAZFIT",
            external_name="Dumbell Romanian Deadlift", updated_at="2026-01-01 12:00:00")
    _insert(cur, "exercise_progression_resets", id=1, user_id=USER, canonical_exercise_id=42,
            reset_at="2026-01-15 00:00:00")
    cur.execute("SET FOREIGN_KEY_CHECKS = 1")


def _snapshot(conn) -> dict:
    out = {}
    with conn.cursor() as cur:
        for table, (where, order) in SNAPSHOT.items():
            cur.execute(f"SELECT * FROM {table} WHERE {where} ORDER BY {order}")
            out[table] = list(cur.fetchall())
    return out


@pytest.fixture(params=BACKENDS)
def backend(request, monkeypatch, fake_rds, schema) -> str:
    if request.param == "data-api":
        use_dataapi(monkeypatch, fake_rds, schema)
    else:
        monkeypatch.setenv("MYSQL_DATABASE", schema)
    yield request.param
    if request.param == "data-api":
        assert fake_rds.open_transactions == [], "deixou transacao Data API aberta"


def _run(direction: str) -> int:
    """Executa `up`/`down` e devolve quantos statements foram emitidos."""
    import app.db as db  # atributo trocado por use_dataapi

    conn = db.get_conn()
    try:
        facade = m.MigrationDB(conn)
        m.load_python_migration(MIGRATION).__globals__[direction](facade)
        conn.commit()
        return len(facade.statements)
    finally:
        conn.close()


def test_up_duas_vezes_e_down_volta_ao_inicio(backend, schema):
    with raw_mysql(database=schema, **_kwargs()) as raw:
        with raw.cursor() as cur:
            _seed(cur)
        before = _snapshot(raw)

        assert _run("up") > 0
        after = _snapshot(raw)
        assert _run("up") == 0
        assert _snapshot(raw) == after

        assert after["exercise_sets"] == before["exercise_sets"]
        assert [(r["mapping_id"], r["equipment_id"], r["original_name"]) for r in after["exercises"]] == [
            (145, LINK_A_NEW, NEW_NAME), (145, LINK_B_NEW, NEW_NAME), (145, None, NEW_NAME),
            (42, LINK_SEM_OLD, "Stiff no Smith"),
        ]
        campos = ("mapping_id", "preferred_equipment_id", "exercise_name", "equipment_name")
        assert [tuple(r[c] for c in campos) for r in after["workout_plan_exercises"]] == [
            (145, LINK_A_NEW, NEW_NAME, "Barra reta"),
            (145, None, NEW_NAME, None),
            (42, LINK_SEM_OLD, "Stiff no Smith", "Smith Machine vertical"),
        ]
        items = after["workout_plan_template_slot_items"]
        assert [(r["mapping_id"], r["equipment_id"]) for r in items] == [(145, 34), (None, None), (145, None)]
        assert json.loads(items[1]["alternatives_json"]) == [{"mapping_id": 145, "equipment_id": 34}]
        draft = json.loads(after["workout_plan_template_drafts"][0]["payload"])
        assert draft["slots"][0]["items"][0] == {"mapping_id": 145, "equipment_id": 34, "rest_seconds": None}
        assert [(r["id"], r["exercise_id"], r["equipment_id"]) for r in after["progression_tracks"]] == [
            (1, 145, 34), (2, 145, 34),
        ]
        assert [r["track_id"] for r in after["progression_decisions"]] == [1]
        aliases = {(r["exercise_id"], r["alias"]) for r in after["exercise_aliases"]}
        assert aliases == {
            (42, "smith"), (42, "Stiff na Smith Machine"), (145, "Stiff"), (145, "rdl"),
            (145, "romanian deadlift"), (145, "levantamento romeno"),
        }
        assert [r["exercise_id"] for r in after["exercise_external_mappings"]] == [145]
        assert [(r["id"], r["is_active"], r["keywords"]) for r in after["exercise_catalog"]] == [
            (42, 1, "smith"),
            (145, 1, "stiff barra, rdl barra, stiff, romanian deadlift, rdl, levantamento romeno"),
        ]

        campos = ("user_id", "equipment_exercise_id", "stars")
        assert [tuple(r[c] for c in campos) for r in after["user_equipment_exercise_preferences"]] == [
            (USER, PAIR_NEW, 5), (USER_2, PAIR_NEW, 3),
        ]
        assert [(r["id"], r["max_safe_rpe_override"]) for r in after["equipment_exercises"]] == [
            (PAIR_OLD, None), (PAIR_NEW, 10),
        ]

        assert [r["canonical_exercise_id"] for r in after["exercise_progression_resets"]] == [145]

        _run("down")
        assert _snapshot(raw) == before
        _run("down")
        assert _snapshot(raw) == before

        # nota nova no 42 depois da migracao: o `down` pula essa linha em vez de cair na chave unica
        _run("up")
        with raw.cursor() as cur:
            _insert(cur, "user_equipment_exercise_preferences", user_id=USER, equipment_exercise_id=PAIR_OLD, stars=2)
        _run("down")
        notas = _snapshot(raw)["user_equipment_exercise_preferences"]
        assert [tuple(r[c] for c in campos) for r in notas if r["user_id"] == USER] == [
            (USER, PAIR_OLD, 2), (USER, PAIR_NEW, 5),
        ]
