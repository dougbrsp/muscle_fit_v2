"""`POST /exercises/{id}/duplicate` estendido pelo #453: `dry_run` (previa sem
escrita), 409 com `atual` e `pendencias` completas no erro de validacao. O
corpo, o status e o `detail` de antes (#467) seguem iguais; o fake e o mesmo
de `test_exercise_catalog_duplicar.py`, com as leituras da previa."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import exercise_catalog_admin as eca
from app import exercise_import as ei
from app import exercise_mapping_catalog as emc
from app.access import service as access_service
from app.access.service import FORBIDDEN_DETAIL
from app.domain import laboral as laboral_domain
from app.security import Identity, get_current_identity
from tests.unit.test_exercise_catalog_duplicar import (
    CATALOGO_E_SEGURANCA,
    ORIGEM,
    SO_CATALOGO,
    SO_LEITURA,
    FakeConn,
    FakeCursor,
    FakeDb,
    FakePermissoes,
    _corpo,
)

URL = f"/exercises/{ORIGEM}/duplicate"


class PreviewCursor(FakeCursor):
    """Acrescenta as leituras da previa e a do `atual` do 409."""

    def execute(self, sql, params=()):
        flat = " ".join(sql.split())
        db = self.db
        if flat.startswith("SELECT id, name, primary_muscles, secondary_muscles FROM muscle_groups WHERE id = %s"):
            db.sql.append(flat)
            self._result = (
                {"id": params[0], "name": f"Grupo {params[0]}", "primary_muscles": None, "secondary_muscles": None}
                if params[0] in db.muscle_groups else None
            )
        elif flat.startswith("SELECT id, name FROM equipment WHERE id = %s"):
            db.sql.append(flat)
            self._result = {"id": params[0], "name": f"Equip {params[0]}"} if params[0] in db.equipment else None
        elif flat.startswith("SELECT id, name, is_active FROM exercise_catalog WHERE name = %s"):
            db.sql.append(flat)
            found = [r for r in db.exercises.values() if r["name"] == params[0]]
            self._result = {k: found[0][k] for k in ("id", "name", "is_active")} if found else None
        elif flat.startswith("SELECT id, name, is_active FROM exercise_catalog WHERE name LIKE %s"):
            db.sql.append(flat)
            term = params[0].strip("%")
            self._rows = [{k: r[k] for k in ("id", "name", "is_active")} for r in db.exercises.values() if term in r["name"]]
        elif flat.startswith("SELECT 1 AS found FROM exercise_catalog"):
            db.sql.append(flat)
            self._result = None
        else:
            super().execute(sql, params)

    def fetchall(self):
        return getattr(self, "_rows", [])


class PreviewConn(FakeConn):
    def cursor(self):
        return PreviewCursor(self.db)


@pytest.fixture
def ctx(monkeypatch):
    db = FakeDb()
    db.equipment = {5}
    calls = {"reclassify": [], "links": [], "events": []}
    monkeypatch.setattr(access_service, "_db", FakePermissoes())
    monkeypatch.setattr(eca, "log_event", lambda event, **fields: calls["events"].append((event, fields)))
    for module in (eca, emc, ei):
        monkeypatch.setattr(module, "_connect", lambda: PreviewConn(db))
    monkeypatch.setattr(eca, "reclassify_after_catalog_change", calls["reclassify"].append)
    monkeypatch.setattr(emc, "reclassify_after_catalog_change", calls["reclassify"].append)
    monkeypatch.setattr(eca, "ensure_safety_codes", lambda safety: None)
    monkeypatch.setattr(ei, "lancamentos_sem_vinculo", lambda: [])
    monkeypatch.setattr(ei, "load_mapping_rows", lambda: [])

    def fake_upsert_link(conn, equipment_id, exercise_id, notes=None, notes_provided=False, convention=None, convention_provided=False):
        link_id = 500 + len(conn.db.links)
        conn.db.links[link_id] = {"equipment_id": equipment_id, "exercise_id": exercise_id}
        calls["links"].append((equipment_id, exercise_id))
        return {"id": link_id}

    monkeypatch.setattr(eca, "upsert_equipment_exercise", fake_upsert_link)

    app = FastAPI()
    app.include_router(eca.router)
    state = {"identity": Identity(user_id=CATALOGO_E_SEGURANCA, role="regular", source="session")}
    app.dependency_overrides[get_current_identity] = lambda: state["identity"]
    return TestClient(app, raise_server_exceptions=False), state, db, calls


def _sem_escrita_sql(db):
    assert not [s for s in db.sql if s.split()[0] in ("INSERT", "UPDATE", "DELETE")]


def test_dry_run_nao_grava_nem_faz_commit_e_so_le_o_original(ctx):
    client, state, db, calls = ctx
    antes = db.state()
    resp = client.post(URL, params={"dry_run": "true"}, json=_corpo())
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "previa" and body["bloqueantes"] == []
    assert [c["muscle_group_id"] for c in body["resolvido"]["contributions"]] == [1, 2]
    assert body["resolvido"]["equipment"] == [{"equipment_name": None, "equipment_id": 5}]
    assert body["plano_de_chamadas"][-2:] == ["COMMIT", "reclassificação x1"]
    assert "lancamentos_sem_vinculo_analisados" in body["estimativa_reclassificacao"]
    assert db.state() == antes and db.commits == 0 and db.rollbacks == 1
    _sem_escrita_sql(db)
    assert "SELECT id FROM exercise_catalog WHERE id = %s" in db.sql  # original: so leitura
    assert (calls["reclassify"], calls["links"]) == ([], [])
    assert [(e, f["status"], f["dry_run"]) for e, f in calls["events"]] == [("catalog.duplicate", 200, True)]


def test_previa_lista_todas_as_pendencias(ctx):
    client, state, db, calls = ctx
    antes = db.state()
    corpo = _corpo(
        name="Supino reto",
        movement="xpto",
        default_measure="xpto",
        muscle_contributions=[
            {"muscle_group_id": 1, "role": "QUALQUER", "stimulus_weight": 9, "fatigue_weight": 1.0},
            {"muscle_group_id": 999, "role": "SECONDARY", "stimulus_weight": 0.5, "fatigue_weight": 0.5},
        ],
        equipment_links=[{"equipment_id": 5, "load_convention": "xpto"}, {"equipment_id": 77}],
    )
    resp = client.post("/exercises/999/duplicate", params={"dry_run": "true"}, json=corpo)
    assert resp.status_code == 200, resp.text
    campos = [b["campo"] for b in resp.json()["bloqueantes"]]
    for esperado in (
        "equipment_links[0].load_convention",
        "default_measure",
        "movement",
        "muscle_contributions[0].role",
        "muscle_contributions[0].stimulus_weight",
        "exercise_id",
        "muscle_contributions[1]",
        "equipment_links",
        "name",
    ):
        assert esperado in campos, (esperado, campos)
    atual = [b for b in resp.json()["bloqueantes"] if b.get("atual")]
    assert atual[0]["atual"] == {"id": ORIGEM, "name": "Supino reto", "is_active": 1}
    assert db.state() == antes and db.commits == 0
    _sem_escrita_sql(db)


def test_nome_repetido_e_409_com_atual_e_desfaz(ctx):
    client, state, db, calls = ctx
    antes = db.state()
    resp = client.post(URL, json=_corpo(name="Supino reto"))
    assert resp.status_code == 409
    assert resp.json() == {
        "detail": "Já existe um exercício com esse nome.",
        "atual": {"id": ORIGEM, "name": "Supino reto", "is_active": 1},
    }
    # A gravacao desfez; o `atual` vem de uma leitura curta depois do rollback.
    assert db.state() == antes and db.rollbacks == 1 and calls["reclassify"] == []
    assert db.sql[-1] == "SELECT id, name, is_active FROM exercise_catalog WHERE name = %s"
    assert calls["events"] == [
        ("catalog.duplicate", {"user_id": CATALOGO_E_SEGURANCA, "status": 409, "dry_run": False, "contributions": 2, "equipment": 1})
    ]


def test_gravacao_continua_igual(ctx):
    client, state, db, calls = ctx
    resp = client.post(URL, json=_corpo())
    assert resp.status_code == 200
    body = resp.json()
    assert set(body) == {"status", "item"} and body["status"] == "ok" and body["item"]["id"] == 100
    assert db.commits == 1 and calls["reclassify"] == ["exercises.duplicate"] and calls["links"] == [(5, 100)]
    # So contagens e status, sem nome nem texto livre
    assert calls["events"] == [
        ("catalog.duplicate", {"user_id": CATALOGO_E_SEGURANCA, "item_id": 100, "status": 200, "dry_run": False,
                               "reclassificacao": None, "contributions": 2, "equipment": 1})
    ]


def test_erro_de_validacao_mantem_status_e_detail_e_traz_pendencias(ctx):
    client, state, db, calls = ctx
    corpo = _corpo(
        movement="xpto",
        muscle_contributions=[{"muscle_group_id": 1, "role": "QUALQUER", "stimulus_weight": 1.0, "fatigue_weight": 1.0}],
    )
    resp = client.post(URL, json=corpo)
    assert resp.status_code == 422
    assert resp.json()["detail"] == "movement: movimento desconhecido."
    assert [p["campo"] for p in resp.json()["pendencias"]] == ["movement", "muscle_contributions[0].role"]
    assert db.sql == []

    # O primeiro erro (na ordem de antes) decide: laboral (400) vem antes de movement (422).
    corpo = _corpo(movement="xpto", **{laboral_domain.DEFAULT_SETS_FIELD: laboral_domain.LABORAL_MAX_SETS + 1})
    resp = client.post(URL, json=corpo)
    assert resp.status_code == 400 and len(resp.json()["pendencias"]) == 2
    assert resp.json()["pendencias"][0]["campo"] == "laboral"
    assert db.sql == [] and calls["reclassify"] == []


@pytest.mark.parametrize("dry_run", ["false", "true"])
def test_403_sem_permissao(ctx, dry_run):
    client, state, db, calls = ctx
    state["identity"] = Identity(user_id=SO_LEITURA, role="regular", source="session")
    resp = client.post(URL, params={"dry_run": dry_run}, json=_corpo(equipment_links=[]))
    assert resp.status_code == 403 and resp.json()["detail"] == FORBIDDEN_DETAIL
    # Safety sem a permissao extra tambem barra a previa.
    state["identity"] = Identity(user_id=SO_CATALOGO, role="regular", source="session")
    resp = client.post(URL, params={"dry_run": dry_run}, json=_corpo())
    assert resp.status_code == 403
    assert db.sql == []
