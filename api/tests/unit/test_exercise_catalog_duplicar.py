"""Duplicar exercicio do catalogo (#467): `POST /exercises/{id}/duplicate`.

O endpoint so copia e grava com as validacoes existentes (sem peso, default ou
calculo novo): contribuicoes via `upsert_muscle_contribution_row`, vinculos via
`equipment_exercises.upsert_equipment_exercise` e override de seguranca via
`write_equipment_exercise_safety`, tudo numa transacao. O banco e um fake com
estado que desfaz tudo na excecao (como o `Connection.__exit__` do Data API).
O resolvedor REAL de permissoes roda sobre concessoes sinteticas.

Rodar: cd api && python -m pytest tests/unit/test_exercise_catalog_duplicar.py
"""

from __future__ import annotations

import copy

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app import equipment_exercises
from app import exercise_catalog_admin as eca
from app import exercise_mapping_catalog as emc
from app import training_safety_admin as tsa
from app.access import service as access_service
from app.access.service import FORBIDDEN_DETAIL
from app.domain import laboral as laboral_domain
from app.domain.set_measures import SetMeasure
from app.security import Identity, get_current_identity

SO_CATALOGO, CATALOGO_E_SEGURANCA, SO_LEITURA = 31, 32, 33
ORIGEM = 10

GRANTS = {
    SO_CATALOGO: [("admin.catalogos", "editar")],
    CATALOGO_E_SEGURANCA: [("admin.catalogos", "editar"), ("admin.seguranca_treino", "editar")],
    SO_LEITURA: [("exercicios.catalogo", "ver")],
}


class FakePermissoes:
    def fetch_rows(self, sql, params=()):
        return [
            {"group_key": "sint", "is_system": 0, "resource": r, "action": a, "scope": "todos"}
            for r, a in GRANTS.get(params[0], [])
        ]


class FakeDb:
    def __init__(self):
        self.exercises = {
            ORIGEM: {
                "id": ORIGEM,
                "name": "Supino reto",
                "movement": "press",
                "is_active": 1,
                "execution_description": "Deite no banco.",
            }
        }
        self.contribs = {(ORIGEM, 1): {"role": "PRIMARY", "stimulus_weight": 1.0, "fatigue_weight": 1.0}}
        self.aliases = {ORIGEM: ["Bench press"]}
        self.external = {ORIGEM: [("hevy", "abc")]}
        self.links: dict = {}
        self.overrides: list = []
        self.muscle_groups = {1, 2}
        self.equipment: set = set()  # so para o `upsert_equipment_exercise` real
        self.next_id = 100
        self.sql: list[str] = []
        self.commits = 0
        self.rollbacks = 0

    def state(self):
        return copy.deepcopy(
            (self.exercises, self.contribs, self.aliases, self.external, self.links, self.overrides, self.next_id)
        )

    def restore(self, snap):
        (self.exercises, self.contribs, self.aliases, self.external, self.links, self.overrides, self.next_id) = snap


class FakeCursor:
    def __init__(self, db):
        self.db = db
        self.lastrowid = None
        self.rowcount = 0
        self._result = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=()):
        db = self.db
        sql = " ".join(sql.split())
        db.sql.append(sql)
        self._result = None
        if sql.startswith("SELECT id FROM exercise_catalog WHERE id = %s"):
            self._result = {"id": params[0]} if params[0] in db.exercises else None
        elif sql.startswith("INSERT INTO exercise_catalog "):
            name = params[0]
            if any(row["name"] == name for row in db.exercises.values()):
                raise Exception(f"Duplicate entry '{name}' for key 'uk_name'")
            cols = [
                "name", "body_position", "movement", "trajectory", "biomechanical_pattern", "primary_joint",
                "resistance_vector", "keywords", "description", "is_active", "is_unilateral", "is_compound",
            ]
            new_id = db.next_id
            db.next_id += 1
            db.exercises[new_id] = {"id": new_id, **dict(zip(cols, params))}
            self.lastrowid = new_id
        elif sql.startswith("UPDATE exercise_catalog SET "):
            names = [part.split(" =")[0] for part in sql[len("UPDATE exercise_catalog SET "):].split(" WHERE")[0].split(", ")]
            db.exercises[params[-1]].update(dict(zip(names, params[:-1])))
        elif sql.startswith("SELECT * FROM exercise_catalog WHERE id = %s"):
            self._result = dict(db.exercises[params[0]])
        elif sql.startswith("SELECT id FROM muscle_groups WHERE id = %s"):
            self._result = {"id": params[0]} if params[0] in db.muscle_groups else None
        elif sql.startswith("INSERT INTO exercise_muscle_contributions"):
            ex, mg, role, stim, fat = params
            db.contribs[(ex, mg)] = {"role": role, "stimulus_weight": stim, "fatigue_weight": fat}
        elif sql.startswith("SELECT emc.id"):
            ex, mg = params
            self._result = {"id": 1, "exercise_id": ex, "muscle_group_id": mg, **db.contribs[(ex, mg)]}
        elif sql.startswith("SELECT id FROM equipment WHERE id = %s"):
            self._result = {"id": params[0]} if params[0] in db.equipment else None
        elif sql.startswith("SELECT id FROM equipment_exercises WHERE id = %s"):
            self._result = {"id": params[0]} if params[0] in db.links else None
        elif sql.startswith("UPDATE equipment_exercises SET "):
            names = [part.split(" =")[0] for part in sql[len("UPDATE equipment_exercises SET "):].split(" WHERE")[0].split(", ")]
            db.links[params[-1]].update(dict(zip(names, params[:-1])))
        elif sql.startswith("INSERT INTO equipment_exercise_technique_overrides"):
            db.overrides.append(tuple(params))
        elif sql.startswith("DELETE FROM equipment_exercise_technique_overrides"):
            db.overrides.append(("DEL", *params))
        elif sql.startswith("SELECT id, name, is_active FROM exercise_catalog WHERE name = %s"):
            found = [r for r in db.exercises.values() if r["name"] == params[0]]
            self._result = {k: found[0][k] for k in ("id", "name", "is_active")} if found else None
        else:
            raise AssertionError(f"SQL inesperado: {sql}")

    def fetchone(self):
        return self._result

    def fetchall(self):
        return []


class FakeConn:
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        self._snap = self.db.state()
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            self.db.commits += 1
        else:
            self.db.restore(self._snap)
            self.db.rollbacks += 1
        return False

    def cursor(self):
        return FakeCursor(self.db)


@pytest.fixture
def ctx(monkeypatch):
    db = FakeDb()
    calls = {"reclassify": [], "codes": [], "links": []}
    monkeypatch.setattr(access_service, "_db", FakePermissoes())
    monkeypatch.setattr(eca, "_connect", lambda: FakeConn(db))
    monkeypatch.setattr(emc, "_connect", lambda: FakeConn(db))
    monkeypatch.setattr(eca, "reclassify_after_catalog_change", calls["reclassify"].append)
    monkeypatch.setattr(emc, "reclassify_after_catalog_change", calls["reclassify"].append)
    monkeypatch.setattr(eca, "ensure_safety_codes", calls["codes"].append)

    def fake_upsert_link(conn, equipment_id, exercise_id, notes=None, notes_provided=False, convention=None, convention_provided=False):
        link_id = 500 + len(conn.db.links)
        conn.db.links[link_id] = {"equipment_id": equipment_id, "exercise_id": exercise_id, "notes": notes, "load_convention": convention}
        calls["links"].append((equipment_id, exercise_id, notes, notes_provided, convention, convention_provided))
        return {"id": link_id}

    monkeypatch.setattr(eca, "upsert_equipment_exercise", fake_upsert_link)

    app = FastAPI()
    app.include_router(eca.router)
    state = {"identity": Identity(user_id=CATALOGO_E_SEGURANCA, role="regular", source="session")}
    app.dependency_overrides[get_current_identity] = lambda: state["identity"]
    return TestClient(app, raise_server_exceptions=False), state, db, calls


def _como(state, uid):
    state["identity"] = Identity(user_id=uid, role="regular", source="session")


def _corpo(**extra):
    corpo = {
        "name": "Supino reto (cópia)",
        "movement": "Empurrar horizontal",
        "is_unilateral": False,
        "default_measure": SetMeasure.REPS.value,
        "is_active": False,  # ignorado: a copia nasce ativa
        "execution_description": "não copia",  # ignorado
        "aliases": ["x"],  # ignorado
        "muscle_contributions": [
            {"muscle_group_id": 1, "role": "PRIMARY", "stimulus_weight": 1.0, "fatigue_weight": 1.0},
            {"muscle_group_id": 2, "role": "secondary", "stimulus_weight": 0.5, "fatigue_weight": 0.5},
        ],
        "equipment_links": [
            {
                "equipment_id": 5,
                "exercise_id": ORIGEM,  # ignorado: o vinculo usa o id novo
                "notes": "banco 30°",
                "safety": {"max_safe_rpe_override": 8, "safety_notes": "cuidado", "techniques": {"DROP": True}},
            }
        ],
    }
    corpo.update(extra)
    return corpo


def _sem_escrita(db, antes):
    assert db.state() == antes


def test_duplica_com_contribuicoes_vinculos_e_safety(ctx):
    client, state, db, calls = ctx
    original = copy.deepcopy(db.exercises[ORIGEM])
    contrib_original = copy.deepcopy(db.contribs[(ORIGEM, 1)])

    laboral = {laboral_domain.FLAG_FIELD: True, laboral_domain.DEFAULT_SETS_FIELD: 2}
    resp = client.post(f"/exercises/{ORIGEM}/duplicate", json=_corpo(**laboral))

    assert resp.status_code == 200, resp.text
    assert db.exercises[100][laboral_domain.FLAG_FIELD] == 1 and db.exercises[100][laboral_domain.DEFAULT_SETS_FIELD] == 2
    body = resp.json()
    assert body["status"] == "ok"
    novo = body["item"]
    assert novo["id"] == 100 and novo["name"] == "Supino reto (cópia)"
    assert novo["is_active"] is True and novo["default_measure"] == SetMeasure.REPS.value
    assert "execution_description" not in novo
    assert db.contribs[(100, 1)] == {"role": "PRIMARY", "stimulus_weight": 1.0, "fatigue_weight": 1.0}
    assert db.contribs[(100, 2)]["role"] == "SECONDARY"
    assert calls["links"] == [(5, 100, "banco 30°", True, None, False)]
    assert db.links[500]["max_safe_rpe_override"] == 8 and db.links[500]["safety_notes"] == "cuidado"
    assert db.overrides == [(500, "DROP", 1, CATALOGO_E_SEGURANCA)]
    assert len(calls["codes"]) == 1
    assert db.commits == 1 and db.rollbacks == 0
    assert calls["reclassify"] == ["exercises.duplicate"]
    # original intacto; aliases e mapeamentos externos nao copiados
    assert db.exercises[ORIGEM] == original and db.contribs[(ORIGEM, 1)] == contrib_original
    assert db.aliases == {ORIGEM: ["Bench press"]} and db.external == {ORIGEM: [("hevy", "abc")]}
    assert not any("exercise_aliases" in s or "external_mappings" in s or "execution_description" in s for s in db.sql)


def test_copia_preserva_load_convention_do_vinculo(ctx):
    client, state, db, calls = ctx
    corpo = _corpo(equipment_links=[{"equipment_id": 5, "load_convention": "per_side"}])
    resp = client.post(f"/exercises/{ORIGEM}/duplicate", json=corpo)
    assert resp.status_code == 200, resp.text
    assert calls["links"] == [(5, 100, None, False, "per_side", True)]
    assert db.links[500]["load_convention"] == "per_side"


def test_sem_safety_nao_exige_permissao_de_seguranca(ctx):
    client, state, db, calls = ctx
    _como(state, SO_CATALOGO)
    corpo = _corpo(equipment_links=[{"equipment_id": 5, "load_convention": None}])
    resp = client.post(f"/exercises/{ORIGEM}/duplicate", json=corpo)
    assert resp.status_code == 200, resp.text
    assert calls["links"] == [(5, 100, None, False, None, True)]
    assert db.overrides == [] and calls["codes"] == []


def test_safety_sem_permissao_extra_e_403_sem_nada_criado(ctx):
    client, state, db, calls = ctx
    _como(state, SO_CATALOGO)
    antes = db.state()
    resp = client.post(f"/exercises/{ORIGEM}/duplicate", json=_corpo())
    assert resp.status_code == 403 and resp.json()["detail"] == FORBIDDEN_DETAIL
    _sem_escrita(db, antes)
    assert db.sql == [] and calls["reclassify"] == [] and calls["codes"] == []


def test_sem_admin_catalogos_e_403(ctx):
    client, state, db, calls = ctx
    _como(state, SO_LEITURA)
    resp = client.post(f"/exercises/{ORIGEM}/duplicate", json=_corpo(equipment_links=[]))
    assert resp.status_code == 403 and resp.json()["detail"] == FORBIDDEN_DETAIL
    assert db.sql == []


def test_nome_repetido_e_409_e_desfaz(ctx):
    client, state, db, calls = ctx
    antes = db.state()
    resp = client.post(f"/exercises/{ORIGEM}/duplicate", json=_corpo(name="Supino reto"))
    assert resp.status_code == 409 and resp.json()["detail"] == "Já existe um exercício com esse nome."
    existente = next(r for r in db.exercises.values() if r["name"] == "Supino reto")
    assert resp.json()["atual"]["id"] == existente["id"]
    _sem_escrita(db, antes)
    assert db.rollbacks == 1 and calls["reclassify"] == []


def test_origem_inexistente_e_404(ctx):
    client, state, db, calls = ctx
    antes = db.state()
    resp = client.post("/exercises/999/duplicate", json=_corpo())
    assert resp.status_code == 404
    _sem_escrita(db, antes)
    assert calls["reclassify"] == []


def test_contribuicao_invalida_no_meio_desfaz_tudo(ctx):
    client, state, db, calls = ctx
    antes = db.state()
    contribs = [
        {"muscle_group_id": 1, "role": "PRIMARY", "stimulus_weight": 1.0, "fatigue_weight": 1.0},
        {"muscle_group_id": 999, "role": "SECONDARY", "stimulus_weight": 0.5, "fatigue_weight": 0.5},
    ]
    resp = client.post(f"/exercises/{ORIGEM}/duplicate", json=_corpo(muscle_contributions=contribs))
    assert resp.status_code == 404 and resp.json()["detail"] == "Grupo muscular não encontrado."
    assert any(s.startswith("INSERT INTO exercise_muscle_contributions") for s in db.sql)  # gravou a 1a
    _sem_escrita(db, antes)
    assert db.rollbacks == 1 and db.commits == 0 and calls["reclassify"] == [] and calls["links"] == []


def test_contribuicao_com_role_invalido_e_422_antes_de_gravar(ctx):
    client, state, db, calls = ctx
    contribs = [{"muscle_group_id": 1, "role": "QUALQUER", "stimulus_weight": 1.0, "fatigue_weight": 1.0}]
    resp = client.post(f"/exercises/{ORIGEM}/duplicate", json=_corpo(muscle_contributions=contribs))
    assert resp.status_code == 422
    assert db.sql == []


def test_laboral_fora_do_limite_e_400_antes_de_gravar(ctx):
    client, state, db, calls = ctx
    corpo = _corpo(**{laboral_domain.DEFAULT_SETS_FIELD: laboral_domain.LABORAL_MAX_SETS + 1})
    resp = client.post(f"/exercises/{ORIGEM}/duplicate", json=corpo)
    assert resp.status_code == 400
    assert db.sql == []


def test_vinculo_invalido_e_400_antes_de_gravar(ctx):
    client, state, db, calls = ctx
    resp = client.post(f"/exercises/{ORIGEM}/duplicate", json=_corpo(equipment_links=[{"equipment_id": 5, "load_convention": "xpto"}]))
    assert resp.status_code == 400
    assert db.sql == []


def test_falha_no_vinculo_desfaz_exercicio_e_contribuicoes(ctx, monkeypatch):
    client, state, db, calls = ctx
    antes = db.state()

    def vinculo_falha(conn, equipment_id, exercise_id, *args):
        conn.db.links[600] = {"equipment_id": equipment_id, "exercise_id": exercise_id}  # escrita parcial
        raise HTTPException(status_code=404, detail="equipment_id não encontrado no catálogo.")

    monkeypatch.setattr(eca, "upsert_equipment_exercise", vinculo_falha)
    resp = client.post(f"/exercises/{ORIGEM}/duplicate", json=_corpo())
    assert resp.status_code == 404 and resp.json()["detail"] == "equipment_id não encontrado no catálogo."
    assert any(s.startswith("INSERT INTO exercise_muscle_contributions") for s in db.sql)
    _sem_escrita(db, antes)
    assert db.rollbacks == 1 and db.commits == 0 and calls["reclassify"] == []


def test_falha_na_safety_desfaz_vinculo_e_exercicio(ctx, monkeypatch):
    client, state, db, calls = ctx
    antes = db.state()
    escrever = eca.write_equipment_exercise_safety

    def safety_falha(cursor, link_id, safety, user_id):
        escrever(cursor, link_id, safety, user_id)  # grava de verdade e so depois falha
        raise HTTPException(status_code=400, detail="falha na segurança")

    monkeypatch.setattr(eca, "write_equipment_exercise_safety", safety_falha)
    resp = client.post(f"/exercises/{ORIGEM}/duplicate", json=_corpo())
    assert resp.status_code == 400 and resp.json()["detail"] == "falha na segurança"
    assert calls["links"] and any(s.startswith("INSERT INTO equipment_exercise_technique_overrides") for s in db.sql)
    _sem_escrita(db, antes)
    assert db.rollbacks == 1 and db.commits == 0 and calls["reclassify"] == []


def test_vinculo_real_com_equipamento_inexistente_e_404_e_desfaz(ctx, monkeypatch):
    client, state, db, calls = ctx
    monkeypatch.setattr(eca, "upsert_equipment_exercise", equipment_exercises.upsert_equipment_exercise)
    antes = db.state()
    resp = client.post(f"/exercises/{ORIGEM}/duplicate", json=_corpo(equipment_links=[{"equipment_id": 77}]))
    assert resp.status_code == 404 and resp.json()["detail"] == "equipment_id não encontrado no catálogo."
    assert "SELECT id FROM equipment WHERE id = %s" in db.sql
    _sem_escrita(db, antes)
    assert db.rollbacks == 1 and db.commits == 0 and calls["reclassify"] == []


# ---------------------------------------------------------------------------
# Rotas antigas que passaram a usar os helpers extraidos
# ---------------------------------------------------------------------------


def test_post_exercicio_continua_igual(ctx):
    _, _, db, calls = ctx
    out = eca.create_exercise(item={"name": "Remada", "is_active": False, "default_measure": SetMeasure.DURATION.value})
    assert out["status"] == "ok" and out["item"]["id"] == 100
    assert out["item"]["is_active"] is False and out["item"]["default_measure"] == SetMeasure.DURATION.value
    assert calls["reclassify"] == ["exercises.create"]


def test_post_exercicio_com_nome_repetido_continua_409(ctx):
    client, _, db, calls = ctx
    antes = db.state()
    resp = client.post("/exercises", json={"name": "Supino reto"})
    assert resp.status_code == 409 and resp.json()["detail"] == "Já existe um exercício com esse nome."
    _sem_escrita(db, antes)
    assert db.rollbacks == 1 and db.commits == 0 and calls["reclassify"] == []


def test_put_contribuicao_continua_igual(ctx):
    _, _, db, calls = ctx
    out = emc.upsert_muscle_contribution(ORIGEM, 2, item={"role": "stabilizer", "stimulus_weight": 0.2, "fatigue_weight": 0.1})
    assert out["item"]["role"] == "STABILIZER" and db.contribs[(ORIGEM, 2)]["fatigue_weight"] == 0.1
    assert calls["reclassify"] == ["muscle-contributions.upsert"]
    with pytest.raises(Exception) as exc:
        emc.upsert_muscle_contribution(ORIGEM, 2, item={"role": "X", "stimulus_weight": 1, "fatigue_weight": 1})
    assert exc.value.status_code == 422
    with pytest.raises(Exception) as exc:
        emc.upsert_muscle_contribution(999, 2, item={"role": "PRIMARY", "stimulus_weight": 1, "fatigue_weight": 1})
    assert exc.value.status_code == 404
    # corpo invalido continua 422 antes de abrir a conexao (mesmo com mapeamento inexistente)
    n_sql = len(db.sql)
    with pytest.raises(Exception) as exc:
        emc.upsert_muscle_contribution(999, 2, item={"role": "X", "stimulus_weight": 1, "fatigue_weight": 1})
    assert exc.value.status_code == 422 and len(db.sql) == n_sql


def test_put_safety_do_par_continua_igual(ctx, monkeypatch):
    _, _, db, _ = ctx
    db.links[700] = {"equipment_id": 5, "exercise_id": ORIGEM}
    monkeypatch.setattr(tsa, "transaction", lambda: FakeConn(db))
    monkeypatch.setattr(tsa, "ensure_valid_codes", lambda codes: list(codes))
    monkeypatch.setattr(tsa, "read_equipment_exercise_safety", lambda conn, link_id: {"id": link_id})
    payload = tsa.EquipmentExerciseSafetyIn(safety_notes="x", techniques={"DROP": False, "REST": None})
    out = tsa.put_equipment_exercise_safety(700, payload, identity=Identity(user_id=1, role="admin", source="session"))
    assert out == {"id": 700}
    assert db.links[700]["safety_notes"] == "x" and "max_safe_rpe_override" not in db.links[700]
    assert db.overrides == [(700, "DROP", 0, 1), ("DEL", 700, "REST")]


def test_duplica_normalizando_o_movimento_para_o_rotulo(ctx):
    client, state, db, calls = ctx
    resp = client.post(f"/exercises/{ORIGEM}/duplicate", json=_corpo(movement=" empurrar_horizontal "))
    assert resp.status_code == 200, resp.text
    assert db.exercises[100]["movement"] == "Empurrar horizontal"
    assert resp.json()["item"]["movement"] == "Empurrar horizontal"


def test_duplica_sem_movimento_grava_null(ctx):
    client, state, db, calls = ctx
    resp = client.post(f"/exercises/{ORIGEM}/duplicate", json=_corpo(movement=None))
    assert resp.status_code == 200, resp.text
    assert db.exercises[100]["movement"] is None


def test_movimento_desconhecido_e_422_antes_de_gravar(ctx):
    client, state, db, calls = ctx
    resp = client.post(f"/exercises/{ORIGEM}/duplicate", json=_corpo(movement="press"))
    assert resp.status_code == 422
    assert "movimento desconhecido" in resp.text
    assert db.sql == []
