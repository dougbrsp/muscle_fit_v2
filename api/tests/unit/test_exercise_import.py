"""Import de exercicio canonico (#453): `POST /exercises/import`.

Banco fake com estado que desfaz tudo na excecao (como o `Connection.__exit__`
do Data API) e conta commits e rollbacks. O resolvedor REAL de permissoes roda
sobre concessoes sinteticas. Plano: docs/mcp/PLANO_EXERCICIOS_453.md, secao 13.

Rodar: cd api && python -m pytest tests/unit/test_exercise_import.py
"""

from __future__ import annotations

import copy

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import exercise_catalog_admin as eca
from app import exercise_import as ei
from app import exercise_mapping_catalog as emc
from app.access import service as access_service
from app.access.service import FORBIDDEN_DETAIL
from app.security import Identity, get_current_identity

ADMIN_CATALOGO, SO_LEITURA = 41, 42
GRANTS = {ADMIN_CATALOGO: [("admin.catalogos", "editar")], SO_LEITURA: [("exercicios.catalogo", "ver")]}
EXISTENTE_ATIVO, EXISTENTE_INATIVO = 10, 11


class FakePermissoes:
    def fetch_rows(self, sql, params=()):
        return [
            {"group_key": "sint", "is_system": 0, "resource": r, "action": a, "scope": "todos"}
            for r, a in GRANTS.get(params[0], [])
        ]


class FakeDb:
    def __init__(self):
        self.exercises = {
            EXISTENTE_ATIVO: {"id": EXISTENTE_ATIVO, "name": "Leg Press 45°", "is_active": 1, "trajectory": "Linear"},
            EXISTENTE_INATIVO: {"id": EXISTENTE_INATIVO, "name": "Hack antigo", "is_active": 0},
        }
        self.contribs: dict = {}
        self.mappings: list = []
        self.aliases: list = []
        self.descriptions: list = []
        self.groups = {
            1: {"id": 1, "name": "Anterior de coxas", "primary_muscles": "Quadríceps", "secondary_muscles": None},
            2: {"id": 2, "name": "Glúteos", "primary_muscles": "Glúteo máximo", "secondary_muscles": None},
            3: {"id": 3, "name": "Outros", "primary_muscles": None, "secondary_muscles": None},
        }
        self.equipment = {7: {"id": 7, "name": "Máquina Leg Press 40°"}}
        self.next_id = 100
        self.commits = 0
        self.rollbacks = 0
        self.fail_on = None
        self.sql: list = []

    def state(self):
        return copy.deepcopy((self.exercises, self.contribs, self.mappings, self.aliases, self.descriptions, self.next_id))

    def restore(self, snap):
        (self.exercises, self.contribs, self.mappings, self.aliases, self.descriptions, self.next_id) = snap


def _by(rows, ident, name):
    for row in rows.values():
        if (ident is not None and row["id"] == ident) or (name is not None and row["name"].casefold() == name.casefold()):
            return dict(row)
    return None


class FakeCursor:
    def __init__(self, db):
        self.db = db
        self.lastrowid = None
        self._one = None
        self._all: list = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=()):
        db = self.db
        sql = " ".join(sql.split())
        db.sql.append(sql)
        if db.fail_on and sql.startswith(db.fail_on):
            raise RuntimeError("falha injetada")
        self._one, self._all = None, []
        if sql.startswith("SELECT id, name, primary_muscles, secondary_muscles FROM muscle_groups WHERE "):
            by_id = "WHERE id" in sql
            self._one = _by(db.groups, params[0] if by_id else None, None if by_id else params[0])
        elif sql.startswith("SELECT id, name FROM equipment WHERE "):
            by_id = "WHERE id" in sql
            self._one = _by(db.equipment, params[0] if by_id else None, None if by_id else params[0])
        elif sql.startswith("SELECT id, name, is_active FROM exercise_catalog WHERE name = %s"):
            self._one = _by({k: v for k, v in db.exercises.items()}, None, params[0])
            if self._one:
                self._one = {key: self._one[key] for key in ("id", "name", "is_active")}
        elif sql.startswith("SELECT id, name, is_active FROM exercise_catalog WHERE name LIKE %s"):
            term = params[0].strip("%").casefold()
            self._all = [
                {"id": r["id"], "name": r["name"], "is_active": r["is_active"]}
                for r in db.exercises.values() if term in r["name"].casefold()
            ]
        elif sql.startswith("SELECT 1 AS found FROM exercise_catalog WHERE "):
            field = sql.split("WHERE ")[1].split(" =")[0]
            self._one = {"found": 1} if any(r.get(field) == params[0] for r in db.exercises.values()) else None
        elif sql.startswith("INSERT INTO exercise_catalog "):
            if _by(db.exercises, None, params[0]):
                raise Exception(f"Duplicate entry '{params[0]}' for key 'uq_exercise_catalog_name'")
            cols = ["name", "body_position", "movement", "trajectory", "biomechanical_pattern", "primary_joint",
                    "resistance_vector", "keywords", "description", "is_active", "is_unilateral", "is_compound"]
            new_id = db.next_id
            db.next_id += 1
            db.exercises[new_id] = {"id": new_id, **dict(zip(cols, params))}
            self.lastrowid = new_id
        elif sql.startswith("UPDATE exercise_catalog SET execution_description = %s"):
            db.descriptions.append((params[-1], params[0], params[1]))  # (id, texto, reviewed_by)
        elif sql.startswith("UPDATE exercise_catalog SET "):
            names = [p.split(" =")[0] for p in sql[len("UPDATE exercise_catalog SET "):].split(" WHERE")[0].split(", ")]
            db.exercises[params[-1]].update(dict(zip(names, params[:-1])))
        elif sql.startswith("SELECT * FROM exercise_catalog WHERE id = %s"):
            self._one = dict(db.exercises[params[0]])
        elif sql.startswith("SELECT id FROM muscle_groups WHERE id = %s"):
            self._one = {"id": params[0]} if params[0] in db.groups else None
        elif sql.startswith("INSERT INTO exercise_muscle_contributions"):
            ex, mg, role, stim, fat = params
            db.contribs[(ex, mg)] = {"role": role, "stimulus_weight": stim, "fatigue_weight": fat}
        elif sql.startswith("SELECT emc.id"):
            ex, mg = params
            self._one = {"id": 1, "exercise_id": ex, "muscle_group_id": mg, **db.contribs[(ex, mg)]}
        elif sql.startswith("INSERT INTO exercise_external_mappings"):
            if any(m[0] == params[0] and m[1] == params[1] and m[3] == params[3] for m in db.mappings):
                raise Exception("Duplicate entry for key 'uq_eem_exercise_provider_name'")
            db.mappings.append(tuple(params))
            self.lastrowid = len(db.mappings)
        elif sql.startswith("SELECT * FROM exercise_external_mappings WHERE id = %s"):
            self._one = {"id": params[0]}
        elif sql.startswith("INSERT INTO exercise_aliases"):
            db.aliases.append(tuple(params))
            self.lastrowid = len(db.aliases)
        elif sql.startswith("SELECT id FROM exercise_catalog WHERE id = %s"):
            self._one = {"id": params[0]} if params[0] in db.exercises else None
        elif sql.startswith("SELECT id, exercise_id, alias, source, created_at FROM exercise_aliases WHERE id = %s"):
            ex, alias, source = db.aliases[params[0] - 1]
            self._one = {"id": params[0], "exercise_id": ex, "alias": alias, "source": source, "created_at": None}
        else:
            raise AssertionError(f"SQL inesperado: {sql}")

    def fetchone(self):
        return self._one

    def fetchall(self):
        return self._all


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
    calls = {"reclassify": [], "links": [], "events": [], "unlinked_reads": 0}

    def fake_reclassify(source):
        calls["reclassify"].append((source, db.commits))
        return {"processed": 3, "updated": 1, "unresolved": 2, "written": 1}

    def fake_upsert_link(conn, equipment_id, exercise_id, notes=None, notes_provided=False, convention=None, provided=False):
        if db.fail_on == "LINK":
            raise RuntimeError("falha injetada no vinculo")
        assert db.exercises[exercise_id]["is_active"] in (1, True)  # o vinculo exige exercicio ativo
        calls["links"].append((equipment_id, exercise_id, notes, notes_provided, convention, provided))
        return {"id": 900}

    def fake_unlinked():
        calls["unlinked_reads"] += 1
        return [{"id": 1, "original_name": "Leg press 40"}, {"id": 2, "original_name": "Rosca direta"}]

    monkeypatch.setattr(access_service, "_db", FakePermissoes())
    monkeypatch.setattr(ei, "_connect", lambda: FakeConn(db))
    monkeypatch.setattr(eca, "_connect", lambda: FakeConn(db))
    monkeypatch.setattr(emc, "_connect", lambda: FakeConn(db))
    monkeypatch.setattr(ei, "reclassify_after_catalog_change", fake_reclassify)
    monkeypatch.setattr(eca, "reclassify_after_catalog_change", fake_reclassify)
    monkeypatch.setattr(emc, "reclassify_after_catalog_change", fake_reclassify)
    monkeypatch.setattr(ei, "upsert_equipment_exercise", fake_upsert_link)
    monkeypatch.setattr(ei, "lancamentos_sem_vinculo", fake_unlinked)
    monkeypatch.setattr(ei, "load_mapping_rows", lambda: [])
    monkeypatch.setattr(ei, "log_event", lambda event, **fields: calls["events"].append((event, fields)))

    app = FastAPI()
    app.include_router(ei.router)
    app.include_router(eca.router)
    app.include_router(emc.muscle_contributions_router)
    state = {"identity": Identity(user_id=ADMIN_CATALOGO, role="regular", source="session")}
    app.dependency_overrides[get_current_identity] = lambda: state["identity"]
    return TestClient(app, raise_server_exceptions=False), state, db, calls


def _corpo(**extra):
    corpo = {
        "exercise": {
            "name": "Leg Press 40°",
            "body_position": "Sentado",
            "movement": "Agachar",
            "trajectory": "Linear 40°",
            "biomechanical_pattern": "Extensão de joelho e quadril",
            "primary_joint": "Joelho",
            "resistance_vector": "Diagonal",
            "keywords": "leg press 40, 40 degree leg press",
            "is_compound": True,
        },
        "execution_description": "Empurre a plataforma.",
        "contributions": [
            {"muscle_group_name": "Anterior de coxas", "role": "PRIMARY", "stimulus_weight": 1.0, "fatigue_weight": 0.9},
            {"muscle_group_id": 2, "role": "secondary", "stimulus_weight": 0.6, "fatigue_weight": 0.5},
        ],
        "external_mappings": [{"provider": "AMAZFIT", "external_name": "Hack Squat", "notes": "Amazfit aproximado"}],
        "equipment": [{"equipment_name": "Máquina Leg Press 40°"}],
        "aliases": ["Leg press inclinado 40"],
    }
    corpo.update(extra)
    return corpo


def _post(client, corpo, dry_run=False):
    return client.post("/exercises/import" + ("?dry_run=true" if dry_run else ""), json=corpo)


# --- gravacao ---------------------------------------------------------------


def test_grava_tudo_numa_transacao_e_reclassifica_uma_vez_apos_o_commit(ctx):
    client, _, db, calls = ctx
    resp = _post(client, _corpo())
    assert resp.status_code == 200, resp.text
    body = resp.json()
    new_id = body["item"]["id"]
    assert body["status"] == "ok" and body["item"]["is_active"] in (1, True)
    assert body["gravado"] == {"contributions": 2, "external_mappings": 1, "equipment": 1, "aliases": 1}
    assert body["reclassificacao"] == {"processed": 3, "updated": 1, "unresolved": 2, "written": 1}
    assert db.exercises[new_id]["movement"] == "Agachar" and db.exercises[new_id]["keywords"].startswith("leg press")
    assert db.contribs[(new_id, 1)]["role"] == "PRIMARY" and db.contribs[(new_id, 2)]["role"] == "SECONDARY"
    assert db.mappings[0][:4] == (new_id, "AMAZFIT", None, "Hack Squat") and db.mappings[0][6] == "Amazfit aproximado"
    assert db.aliases == [(new_id, "Leg press inclinado 40", None)]
    assert db.descriptions == [(new_id, "Empurre a plataforma.", ADMIN_CATALOGO)]  # revisado pelo dono do token
    # sem `load_convention` no corpo: nao enviado (NULL = total)
    assert calls["links"] == [(7, new_id, None, False, None, False)]
    assert db.commits == 1 and db.rollbacks == 0
    assert calls["reclassify"] == [("catalog.import", 1)]  # uma vez, depois do commit
    event, fields = calls["events"][-1]
    assert event == "catalog.import" and fields["item_id"] == new_id and "name" not in fields


def test_load_convention_enviado_vai_para_o_vinculo(ctx):
    client, _, _, calls = ctx
    resp = _post(client, _corpo(equipment=[{"equipment_id": 7, "load_convention": "total"}]))
    assert resp.status_code == 200, resp.text
    assert calls["links"][0][4:] == ("total", True)


@pytest.mark.parametrize(
    "fail_on",
    ["INSERT INTO exercise_muscle_contributions", "INSERT INTO exercise_external_mappings", "INSERT INTO exercise_aliases", "LINK"],
)
def test_falha_no_meio_nao_grava_nada_nem_reclassifica(ctx, fail_on):
    client, _, db, calls = ctx
    antes = db.state()
    db.fail_on = fail_on
    resp = _post(client, _corpo())
    assert resp.status_code == 500
    assert db.state() == antes
    assert db.commits == 0 and db.rollbacks == 1
    assert calls["reclassify"] == []


# --- previa -----------------------------------------------------------------


def test_previa_nao_grava_nao_commita_e_nao_reclassifica(ctx):
    client, _, db, calls = ctx
    antes = db.state()
    resp = _post(client, _corpo(), dry_run=True)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "previa" and body["bloqueantes"] == []
    assert db.state() == antes and db.commits == 0 and calls["reclassify"] == [] and calls["links"] == []
    assert not [sql for sql in db.sql if sql.startswith(("INSERT", "UPDATE", "DELETE"))]
    assert body["resolvido"]["contributions"][0] == {"muscle_group_name": "Anterior de coxas", "muscle_group_id": 1, "role": "PRIMARY"}
    assert body["resolvido"]["equipment"] == [{"equipment_name": "Máquina Leg Press 40°", "equipment_id": 7}]
    # "Linear" existe no catalogo; "Linear 40°" nao
    assert {"campo": "trajectory", "valor": "Linear 40°"} in body["valores_novos"]
    assert any(a["tipo"] == "busca_existente" for a in body["avisos"]) is False  # nenhum nome contem "Leg Press 40°"
    estimativa = body["estimativa_reclassificacao"]
    # pelo matcher do dono: "Leg press 40" casa o nome "Leg Press 40°"; "Rosca direta" nao
    assert estimativa["lancamentos_sem_vinculo_analisados"] == 2 and estimativa["capturariam"] == 1
    # so nomes distintos, sem id nem dado de usuario
    assert estimativa["exemplos"] == ["Leg press 40"] and estimativa["teto"] == 20000
    assert body["plano_de_chamadas"][-2:] == ["COMMIT", "reclassificação x1"]


def test_previa_mostra_bloqueantes_avisos_de_tamanho_e_nome_existente(ctx):
    client, _, _, _ = ctx
    corpo = _corpo(equipment=[{"equipment_name": "Inexistente"}])
    corpo["exercise"].update(name="leg press 45°", trajectory="x" * 130, body_position=None)
    body = _post(client, corpo, dry_run=True).json()
    assert body["status"] == "previa"
    campos = {b["campo"]: b for b in body["bloqueantes"]}
    assert campos["equipment[0]"]["motivo"] == "não encontrado: Inexistente"
    assert campos["exercise.name"]["atual"] == {"id": EXISTENTE_ATIVO, "name": "Leg Press 45°", "is_active": 1}
    assert {"campo": "exercise.trajectory", "limite": 120, "tamanho": 130, "tipo": "texto_acima_do_tamanho"} in body["avisos"]
    assert {"campo": "exercise.body_position", "tipo": "campo_ausente"} in body["avisos"]
    assert any(a["tipo"] == "busca_existente" for a in body["avisos"])


def test_previa_sem_primary_valido_nao_le_lancamentos(ctx):
    client, _, _, calls = ctx
    corpo = _corpo(contributions=[{"muscle_group_id": 3, "role": "PRIMARY", "stimulus_weight": 1, "fatigue_weight": 1}])
    body = _post(client, corpo, dry_run=True).json()
    assert body["estimativa_reclassificacao"]["no_pool"] is False  # "Outros" fica fora do pool
    assert body["estimativa_reclassificacao"]["capturariam"] == 0 and calls["unlinked_reads"] == 0


# --- 409 e 422 --------------------------------------------------------------


@pytest.mark.parametrize("existente,nome", [(EXISTENTE_ATIVO, "LEG PRESS 45°"), (EXISTENTE_INATIVO, "hack antigo")])
def test_nome_existente_ativo_ou_inativo_da_409_com_atual(ctx, existente, nome):
    client, _, db, calls = ctx
    antes = db.state()
    corpo = _corpo()
    corpo["exercise"]["name"] = nome
    resp = _post(client, corpo)
    assert resp.status_code == 409
    assert resp.json()["atual"]["id"] == existente
    assert db.state() == antes and db.commits == 0 and calls["reclassify"] == []


def test_422_traz_todas_as_pendencias_e_nada_grava(ctx):
    client, _, db, calls = ctx
    antes = db.state()
    corpo = _corpo(
        contributions=[
            {"muscle_group_name": "Inexistente", "role": "SECONDARY", "stimulus_weight": 2.5, "fatigue_weight": 0.5},
            {"muscle_group_id": 1, "role": "CHEFE", "stimulus_weight": 1, "fatigue_weight": -1},
        ],
        equipment=[{"equipment_name": "Inexistente"}, {"equipment_id": 7, "load_convention": "meia"}],
        aliases=["A", "a"],
        external_mappings=[
            {"provider": "AMAZFIT", "external_name": "Hack Squat"},
            {"provider": "amazfit", "external_name": "hack squat", "notes": "n" * 501},
        ],
    )
    corpo["exercise"].update(movement="Dançar", default_measure="furlongs", primary_joint="j" * 161)
    resp = _post(client, corpo)
    assert resp.status_code == 422, resp.text
    body = resp.json()
    assert body["detail"] == ei.PENDENCIAS_DETAIL
    pend = {(p["campo"], p["motivo"]) for p in body["pendencias"]}
    assert all(p["tipo"] == "bloqueante" for p in body["pendencias"])
    assert ("contributions[0].stimulus_weight", "stimulus_weight deve estar entre 0.0 e 2.0.") in pend
    assert ("contributions[0]", "grupo muscular não encontrado: Inexistente") in pend
    assert ("contributions[1].role", "role deve ser um de ['PRIMARY', 'SECONDARY', 'STABILIZER'].") in pend
    assert ("contributions[1].fatigue_weight", "fatigue_weight deve estar entre 0.0 e 2.0.") in pend
    assert ("contributions", "informe uma contribuição PRIMARY.") in pend
    assert ("equipment[0]", "não encontrado: Inexistente") in pend
    assert any(c == "equipment[1].load_convention" for c, _ in pend)
    assert ("aliases[1]", "alias repetido no payload.") in pend
    assert ("external_mappings[1]", "mapeamento repetido no payload.") in pend
    assert ("external_mappings[1].notes", "notes deve ter no máximo 500 caracteres.") in pend
    assert ("exercise.movement", "movement: movimento desconhecido.") in pend
    assert any(c == "exercise.default_measure" for c, _ in pend)
    assert any(c == "exercise.primary_joint" and "161 > 160" in m for c, m in pend)
    assert db.state() == antes and db.commits == 0 and calls["reclassify"] == []


def test_mais_de_uma_primary_e_bloqueante(ctx):
    client, _, _, _ = ctx
    corpo = _corpo(contributions=[
        {"muscle_group_id": 1, "role": "PRIMARY", "stimulus_weight": 1, "fatigue_weight": 1},
        {"muscle_group_id": 2, "role": "PRIMARY", "stimulus_weight": 1, "fatigue_weight": 1},
    ])
    resp = _post(client, corpo)
    assert resp.status_code == 422
    assert {"campo": "contributions", "motivo": "só uma contribuição PRIMARY por exercício.", "tipo": "bloqueante"} in resp.json()["pendencias"]


@pytest.mark.parametrize(
    "roles, erro",
    [
        (["PRIMARY", "SECONDARY", None], None),
        (["SECONDARY", None], "informe uma contribuição PRIMARY."),
        ([], "informe uma contribuição PRIMARY."),
        (["PRIMARY", "PRIMARY"], "só uma contribuição PRIMARY por exercício."),
    ],
)
def test_nucleo_do_dono_exatamente_uma_primary(roles, erro):
    assert emc.contribution_primary_error(roles) == erro


def test_corrida_de_nome_no_insert_da_409_com_atual_e_nada_grava(ctx, monkeypatch):
    client, _, db, calls = ctx
    antes = db.state()
    lidos = []

    def insert_corrida(cursor, exercise):
        cursor.execute("INSERT INTO exercise_catalog (name) VALUES (%s)", (exercise["name"],))
        raise eca.NameTakenError(status_code=409, detail="Já existe um exercício com esse nome.")

    def outro_gravou(name):
        lidos.append(name)
        return {"id": 77, "name": name, "is_active": 1}

    monkeypatch.setattr(ei, "_insert_exercise", insert_corrida)
    monkeypatch.setattr(ei, "_exercise_by_name", outro_gravou)
    resp = _post(client, _corpo())
    assert resp.status_code == 409
    assert resp.json() == {"detail": "Já existe um exercício com esse nome.", "atual": {"id": 77, "name": "Leg Press 40°", "is_active": 1}}
    assert lidos == ["Leg Press 40°"]
    assert db.state() == antes and db.commits == 0 and db.rollbacks == 1
    assert calls["reclassify"] == [] and calls["links"] == []


def test_previa_escapa_curingas_do_like():
    assert ei._like_escape("100%_a!b") == "100!%!_a!!b"


def test_previa_usa_escape_no_like(ctx):
    client, _, db, _ = ctx
    corpo = _corpo()
    corpo["exercise"]["name"] = "Leg_%"
    assert _post(client, corpo, dry_run=True).status_code == 200
    like = [sql for sql in db.sql if " LIKE " in sql]
    assert like and all(ei.LIKE_ESCAPE_SQL in sql for sql in like)
    # Regressao (Data API, medida em producao): barra invertida no ESCAPE quebra o :pN seguinte (1064).
    assert all("\\" not in sql for sql in like)


def test_laboral_invalido_vira_pendencia_com_a_mensagem_do_dono(ctx):
    client, _, _, _ = ctx
    corpo = _corpo()
    corpo["exercise"]["laboral_default_sets"] = 99
    resp = _post(client, corpo)
    assert resp.status_code == 422
    assert {"campo": "exercise", "motivo": "laboral_default_sets: use um valor entre 1 e 10.", "tipo": "bloqueante"} in resp.json()["pendencias"]


# --- contrato estrito e permissao --------------------------------------------


@pytest.mark.parametrize(
    "mutar",
    [
        lambda c: c.update(primary_muscles="Quadríceps"),
        lambda c: c["exercise"].update(foo=1),
        lambda c: c["contributions"][0].update(mapping_status="CONFIRMED"),
        lambda c: c["equipment"][0].update(is_preferred=True),
        lambda c: c["external_mappings"][0].update(source="x"),
        lambda c: c["contributions"][0].update(muscle_group_id=1),  # id e nome juntos
        lambda c: c["equipment"][0].pop("equipment_name"),  # nem id nem nome
        lambda c: c["exercise"].pop("name"),
        lambda c: c["contributions"][0].pop("role"),
        lambda c: c.update(aliases=["a"] * (ei.MAX_ALIASES + 1)),
        lambda c: c.update(contributions=c["contributions"][:1] * (ei.MAX_CONTRIBUTIONS + 1)),
        lambda c: c.update(external_mappings=c["external_mappings"] * (ei.MAX_EXTERNAL_MAPPINGS + 1)),
        lambda c: c.update(equipment=c["equipment"] * (ei.MAX_EQUIPMENT + 1)),
    ],
)
def test_contrato_estrito_422_do_pydantic(ctx, mutar):
    client, _, db, _ = ctx
    corpo = _corpo()
    mutar(corpo)
    resp = _post(client, corpo)
    assert resp.status_code == 422
    assert "pendencias" not in resp.json()
    assert db.commits == 0 and not db.sql


@pytest.mark.parametrize("dry_run", [False, True])
def test_sem_permissao_403_e_nada_grava(ctx, dry_run):
    client, state, db, calls = ctx
    state["identity"] = Identity(user_id=SO_LEITURA, role="regular", source="session")
    resp = _post(client, _corpo(), dry_run=dry_run)
    assert resp.status_code == 403 and resp.json()["detail"] == FORBIDDEN_DETAIL
    assert not db.sql and calls["reclassify"] == []


# --- regressao dos nucleos extraidos nas rotas atuais -------------------------


def test_rotas_atuais_mantem_status_e_detail_dos_validadores(ctx):
    client, _, _, _ = ctx
    resp = client.put("/muscle-contributions/10/1", json={"role": "PRIMARY", "stimulus_weight": 2.5, "fatigue_weight": 1})
    assert (resp.status_code, resp.json()["detail"]) == (422, "stimulus_weight deve estar entre 0.0 e 2.0.")
    resp = client.put("/muscle-contributions/10/1", json={"role": "PRIMARY", "stimulus_weight": "x", "fatigue_weight": 1})
    assert (resp.status_code, resp.json()["detail"]) == (422, "stimulus_weight deve ser numérico.")
    resp = client.put("/muscle-contributions/10/1", json={"role": "X", "stimulus_weight": 1, "fatigue_weight": 1})
    assert (resp.status_code, resp.json()["detail"]) == (422, "role deve ser um de ['PRIMARY', 'SECONDARY', 'STABILIZER'].")
    resp = client.post("/exercises", json={"name": "Novo", "movement": "Dançar"})
    assert (resp.status_code, resp.json()["detail"]) == (422, "movement: movimento desconhecido.")
    resp = client.post("/exercises", json={"name": "Novo", "laboral_default_sets": 99})
    assert (resp.status_code, resp.json()["detail"]) == (400, "laboral_default_sets: use um valor entre 1 e 10.")
    resp = client.post("/exercises", json={"name": "Novo", "default_measure": "furlongs"})
    assert resp.status_code == 400 and resp.json()["detail"].startswith("default_measure: ")


def test_post_de_mapeamento_repetido_na_rota_atual_da_500(ctx):
    """Plano, secao 17, ponto 1: a rota atual nao trata a UK
    `uq_eem_exercise_provider_name`. So documenta o comportamento (500); a
    rota nao foi alterada."""
    client, _, db, _ = ctx
    corpo = {"provider": "AMAZFIT", "external_name": "Hack Squat"}
    assert client.post(f"/exercises/{EXISTENTE_ATIVO}/external-mappings", json=corpo).status_code == 200
    assert client.post(f"/exercises/{EXISTENTE_ATIVO}/external-mappings", json=corpo).status_code == 500
    assert len(db.mappings) == 1


def test_post_de_alias_na_rota_atual_continua_igual(ctx):
    client, _, db, _ = ctx
    resp = client.post(f"/exercises/{EXISTENTE_ATIVO}/aliases", json={"alias": "  Leg 45 ", "source": "admin"})
    assert resp.status_code == 200
    assert db.aliases == [(EXISTENTE_ATIVO, "Leg 45", "admin")]


@pytest.mark.parametrize("valor", [float("nan"), float("inf"), float("-inf")])
def test_peso_nao_finito_e_rejeitado(valor):
    from app.exercise_mapping_catalog import contribution_weight

    with pytest.raises(ValueError, match="deve estar entre"):
        contribution_weight(valor, "stimulus_weight")
