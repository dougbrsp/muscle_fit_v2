"""GET /gym-equipment-catalog (#746): `exercises_count` segue o que o motor enxerga, antes e depois de
associar/desassociar, e nada que aponta para o equipamento e alterado. MySQL real (roda so no CI)."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import gyms, security
from app.gym_equipment_sync import sync_gym_equipment_for_gym
from app.security import Identity


def _rows(conn, sql, params=()):
    conn.commit()  # outra conexao gravou: encerra o snapshot desta antes de ler
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def test_exercises_count_antes_e_depois_de_associar_e_desassociar(db_conn, catalog, monkeypatch):
    polia = catalog.equipment["Polia"]
    with db_conn.cursor() as cur:
        cur.execute("UPDATE equipment SET model = 'M746', max_safe_rpe = 8 WHERE id = %s", (polia,))
        cur.execute(
            "INSERT INTO gym_equipment_catalog (gym_id, equipment_id) VALUES (%s, %s)", (catalog.other_gym_id, polia)
        )
    sync_gym_equipment_for_gym(db_conn, catalog.gym_id)
    sync_gym_equipment_for_gym(db_conn, catalog.other_gym_id)
    with db_conn.cursor() as cur:  # contagens diferentes por academia: so uma linha ativa na outra
        cur.execute(
            "UPDATE gym_equipment SET is_active = 0 WHERE gym_id = %s AND equipment_id = %s AND mapping_id = %s",
            (catalog.other_gym_id, polia, catalog.exercises["Crucifixo"]),
        )
    ge_id = _rows(
        db_conn, "SELECT MIN(id) AS id FROM gym_equipment WHERE gym_id = %s AND equipment_id = %s",
        (catalog.gym_id, polia),
    )[0]["id"]
    plan_id = activity_id = None
    try:
        # workout_plans/activities nao estao em CATALOG_TABLES: o teste apaga o que cria.
        with db_conn.cursor() as cur:
            cur.execute("INSERT INTO workout_plans (name, user_id) VALUES ('Ficha 746', %s)", (catalog.user_id,))
            plan_id = cur.lastrowid
            cur.execute(
                "INSERT INTO workout_plan_exercises (plan_id, sequence, exercise_name, preferred_equipment_id)"
                " VALUES (%s, 1, 'Crucifixo', %s)",
                (plan_id, ge_id),
            )
            cur.execute(
                "INSERT INTO activities (user_id, local_date, name, activity_type)"
                " VALUES (%s, CURDATE(), 'Treino', 'Musculacao')",
                (catalog.user_id,),
            )
            activity_id = cur.lastrowid
            cur.execute(
                "INSERT INTO exercises (activity_id, sequence, original_name, equipment_id, sets_count)"
                " VALUES (%s, 1, 'Crucifixo', %s, 1)",
                (activity_id, ge_id),
            )
        db_conn.commit()
        _conferir(db_conn, catalog, polia, monkeypatch)
    finally:
        db_conn.rollback()
        with db_conn.cursor() as cur:
            cur.execute("DELETE FROM exercises WHERE activity_id = %s", (activity_id,))
            cur.execute("DELETE FROM activities WHERE id = %s", (activity_id,))
            cur.execute("DELETE FROM workout_plan_exercises WHERE plan_id = %s", (plan_id,))
            cur.execute("DELETE FROM workout_plans WHERE id = %s", (plan_id,))
        db_conn.commit()


def _conferir(db_conn, catalog, polia, monkeypatch):
    def referencias():
        return (
            _rows(db_conn, "SELECT * FROM workout_plan_exercises ORDER BY id"),
            _rows(db_conn, "SELECT * FROM exercises ORDER BY id"),
        )

    antes = referencias()
    monkeypatch.setattr(
        security, "resolve_identity", lambda token: Identity(user_id=catalog.user_id, role="admin", source="session")
    )
    app = FastAPI()
    app.include_router(gyms.router)
    client = TestClient(app)
    auth = {"X-API-Token": "teste"}

    def item(gym_id=catalog.gym_id):
        r = client.get(f"/gym-equipment-catalog?gym_id={gym_id}&equipment_id={polia}", headers=auth)
        assert r.status_code == 200, r.text
        return r.json()["items"]

    [antes_item] = item()
    assert antes_item["exercises_count"] == 2  # Crucifixo e Remada baixa
    assert {"equipment_type_id", "equipment_type_name", "model", "load_increment_kg", "max_safe_rpe"} <= set(antes_item)
    assert (antes_item["model"], antes_item["max_safe_rpe"]) == ("M746", 8)
    assert item(catalog.other_gym_id)[0]["exercises_count"] == 1

    assert client.delete(f"/gym-equipment-catalog/{antes_item['id']}", headers=auth).status_code == 200
    assert item() == []
    inativo = client.get(f"/gym-equipment-catalog?gym_id={catalog.gym_id}&active_only=false", headers=auth).json()
    assert next(i for i in inativo["items"] if i["equipment_id"] == polia)["exercises_count"] == 0

    body = {"gym_id": catalog.gym_id, "equipment_id": polia}
    assert client.post("/gym-equipment-catalog", json=body, headers=auth).status_code == 200
    assert item()[0]["exercises_count"] == 2
    assert referencias() == antes
