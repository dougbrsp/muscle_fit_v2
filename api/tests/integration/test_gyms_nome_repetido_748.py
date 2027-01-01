"""#748: nome repetido em `POST /gyms` e `PUT /gyms/{gym_id}`, com o indice e a colacao reais (roda so no CI)."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import gyms, security
from app.security import Identity


def _linhas(conn, sql, params):
    conn.commit()  # outra conexao gravou: encerra o snapshot desta antes de ler
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def test_nome_repetido_nao_altera_e_inativa_e_reativada(db_conn, catalog, monkeypatch):
    db_conn.commit()  # a app le e grava por outra conexao: o usuario do catalogo precisa estar visivel
    identidade = Identity(user_id=catalog.user_id, role="admin", source="master_token")
    monkeypatch.setattr(security, "resolve_identity", lambda token: identidade)
    app = FastAPI()
    app.include_router(gyms.router)
    client = TestClient(app)

    def post(corpo):
        return client.post("/gyms", json=corpo, headers={"X-API-Token": "t"})

    try:
        criada = post({"name": "Ácademia 748", "notes": "original"})
        assert criada.status_code == 200, criada.text
        gym_id = criada.json()["item"]["id"]
        consulta = "SELECT * FROM gyms WHERE id = %s"
        antes = _linhas(db_conn, consulta, (gym_id,))

        repetida = post({"name": "academia 748 ", "notes": "outra", "is_recurring": False})
        assert repetida.status_code == 409, repetida.text
        assert _linhas(db_conn, consulta, (gym_id,)) == antes

        outra = post({"name": "Outra 748"})
        assert outra.status_code == 200, outra.text
        outra_id = outra.json()["item"]["id"]
        antes_outra = _linhas(db_conn, consulta, (outra_id,))
        renomeada = client.put(
            f"/gyms/{outra_id}",
            json={"name": "academia 748", "opens_at": "06:00"},
            headers={"X-API-Token": "t"},
        )
        assert renomeada.status_code == 409, renomeada.text
        assert _linhas(db_conn, consulta, (outra_id,)) == antes_outra
        assert _linhas(db_conn, consulta, (gym_id,)) == antes

        assert client.delete(f"/gyms/{gym_id}", headers={"X-API-Token": "t"}).status_code == 200
        reativada = post({"name": "academia 748", "notes": "de volta"})
        assert reativada.status_code == 200, reativada.text
        depois = _linhas(db_conn, consulta, (gym_id,))[0]
        assert (depois["is_active"], depois["notes"], depois["name"]) == (1, "de volta", "Ácademia 748")
        assert depois["owner_user_id"] == antes[0]["owner_user_id"]
    finally:
        db_conn.rollback()
        with db_conn.cursor() as cur:
            cur.execute("DELETE FROM gyms WHERE name IN (%s, %s)", ("Ácademia 748", "Outra 748"))
        db_conn.commit()
