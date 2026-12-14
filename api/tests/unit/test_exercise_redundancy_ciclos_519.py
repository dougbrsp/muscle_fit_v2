"""#519: nivel de exibicao e semelhanca entre ciclos da rotacao (dono `exercise_redundancy`) e a rota redundancy-cycles."""

from __future__ import annotations

from itertools import combinations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import exercise_redundancy_routes as mod
from app.domain import exercise_redundancy as er
from app.generation.alternative_rotation import MAX_OPTIONS, week_option_index
from app.intelligence import redundancy_candidates as loader
from app.security import Identity, get_current_identity
from tests.unit.test_exercise_redundancy import c, other
from tests.unit.test_exercise_redundancy_routes import _DB

pytestmark = pytest.mark.usefixtures("permissoes_por_papel")

URL = "/workout-plan-templates/redundancy-cycles"


def _dl(a, b):
    return er.display_level(er.compare(a, b))


# ---- display_level
def test_unknown_vira_insufficient():
    r = er.compare(c(), other(contributions={}))
    assert r.level == er.UNKNOWN and er.display_level(r) == er.INSUFFICIENT


def test_low_por_falta_de_perfil_vira_insufficient():
    r = er.compare(c(resistance=None), other(resistance=None))
    assert r.level == er.LOW and "no_reliable_profile" in r.reasons
    assert er.display_level(r) == er.INSUFFICIENT


def test_low_legitimo_continua_low():
    r3 = er.compare(c(), other(contributions={99: "PRIMARY"}))  # regra 3
    r4 = er.compare(c(), other(biomechanical_pattern="pull"))  # regra 4
    for r in (r3, r4):
        assert r.level == er.LOW and "no_reliable_profile" not in r.reasons
        assert er.display_level(r) == er.LOW


def test_high_moderate_e_near_duplicate_nao_mudam():
    casos = {
        er.NEAR_DUPLICATE: er.compare(c(), c()),
        er.HIGH: er.compare(c(), other()),
        er.MODERATE: er.compare(c(), other(resistance={**c()["resistance"], "profile": "descending"})),
    }
    for nivel, r in casos.items():
        assert r.level == nivel and er.display_level(r) == nivel


def test_vocabulario_de_exibicao():
    assert er.DISPLAY_LEVEL_ORDER[0] == er.INSUFFICIENT and er.UNKNOWN not in er.DISPLAY_LEVELS
    assert set(er.DISPLAY_LEVELS) == set(er.DISPLAY_LEVEL_ORDER)


# ---- cycle_similarity
A = [c(), other(), other(contributions={99: "PRIMARY"})]  # 3 opcoes: high, low
B = [c(), other(biomechanical_pattern="pull")]  # 2 opcoes: ciclos 1/2/1
SOLO = [c()]
COM_NONE = [c(), None]


def test_ciclos_contra_o_ciclo_1_com_option_index():
    n = MAX_OPTIONS
    out = er.cycle_similarity([A, B, SOLO], n)
    assert out["version"] == er.REDUNDANCY_VERSION and out["cycle_length"] == n
    assert [i["item_index"] for i in out["items"]] == [0, 1]  # item de 1 opcao fica fora
    ia, ib = out["items"]
    assert (ia["base_option_index"], ib["base_option_index"]) == (0, 0)
    assert [x["cycle"] for x in ia["comparisons"]] == list(range(2, n + 1))
    for item, opts in ((ia, A), (ib, B)):
        for x in item["comparisons"]:
            idx = week_option_index(x["cycle"], len(opts))
            assert x["option_index"] == idx
            assert x["display_level"] == _dl(opts[0], opts[idx])
            assert x["display_label"] == er.DISPLAY_LEVELS[x["display_level"]]
    # B: ciclo 3 volta a opcao 1 -> mesma opcao -> near_duplicate
    b3 = [x for x in ib["comparisons"] if x["cycle"] == 3]
    assert b3 and b3[0]["option_index"] == 0 and b3[0]["display_level"] == er.NEAR_DUPLICATE
    assert ia["comparisons"][0]["option_index"] == 1 and ib["comparisons"][0]["option_index"] == 1


def test_pairs_somam_contagens_por_nivel():
    n = MAX_OPTIONS
    itens = [A, B, SOLO, COM_NONE]
    out = er.cycle_similarity(itens, n)
    assert [(p["cycle_a"], p["cycle_b"]) for p in out["pairs"]] == list(combinations(range(1, n + 1), 2))
    for p in out["pairs"]:
        esperado = dict.fromkeys(er.DISPLAY_LEVEL_ORDER, 0)
        for o in (A, B, COM_NONE):  # SOLO fora
            a, b = (o[week_option_index(k, len(o))] or er.Candidate() for k in (p["cycle_a"], p["cycle_b"]))
            esperado[_dl(a, b)] += 1
        assert p["counts"] == esperado and sum(p["counts"].values()) == 3
        assert list(p["counts"]) == list(er.DISPLAY_LEVEL_ORDER)


def test_opcao_none_vira_insufficient():
    out = er.cycle_similarity([COM_NONE], 2)
    x = out["items"][0]["comparisons"][0]
    assert x["option_index"] == 1 and x["display_level"] == er.INSUFFICIENT and x["level"] == er.UNKNOWN
    assert out["pairs"][0]["counts"][er.INSUFFICIENT] == 1


def test_sem_item_com_duas_opcoes():
    out = er.cycle_similarity([SOLO, []], 2)
    assert out["items"] == [] and out["pairs"][0]["counts"] == dict.fromkeys(er.DISPLAY_LEVEL_ORDER, 0)


# ---- rota
@pytest.fixture
def db(monkeypatch):
    banco = _DB()
    monkeypatch.setattr(mod, "get_conn", banco.conn)
    prim = [{"muscle_group_id": 5, "role": "PRIMARY"}, {"muscle_group_id": 6, "role": "SECONDARY"}]
    monkeypatch.setattr(loader, "resolve_muscle_contributions_with_cursor",
                        lambda cur, ids, group_names=None: {10: prim, 11: prim, 12: prim})
    return banco


def _client(papel="admin"):
    app = FastAPI()
    app.include_router(mod.router)
    app.dependency_overrides[get_current_identity] = lambda: Identity(user_id=1, role=papel, source="session")
    return TestClient(app, raise_server_exceptions=False)


def _op(m, e=None):
    return {"mapping_id": m, **({"equipment_id": e} if e else {})}


def test_rota_sem_permissao_403(db):
    r = _client("regular").post(URL, json={"cycle_length": 2, "items": [[_op(10, 1), _op(11, 2)]]})
    assert r.status_code == 403 and db.sql == []


def test_rota_formato_e_somente_leitura(db):
    r = _client().post(URL, json={"cycle_length": 3, "items": [[_op(10, 1), _op(11, 2), _op(12)], [_op(10, 1), _op(99)]]})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["version"] == er.REDUNDANCY_VERSION and j["cycle_length"] == 3
    assert [d["level"] for d in j["display_levels"]] == list(er.DISPLAY_LEVEL_ORDER)
    assert [i["item_index"] for i in j["items"]] == [0, 1]
    assert len(j["pairs"]) == 3
    # item 2: opcao 99 fora do catalogo -> insufficient
    assert j["items"][1]["comparisons"][0]["display_level"] == er.INSUFFICIENT
    assert not any(s.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE")) for s in db.sql)


def test_rota_422_limites(db):
    cl = _client()
    ok = [_op(10, 1), _op(11, 2)]
    assert cl.post(URL, json={"cycle_length": MAX_OPTIONS + 1, "items": [ok]}).status_code == 422
    assert cl.post(URL, json={"cycle_length": 2, "items": [[_op(10, 1)] * (MAX_OPTIONS + 1)]}).status_code == 422
    assert cl.post(URL, json={"cycle_length": 0, "items": [ok]}).status_code == 422
    assert cl.post(URL, json={"cycle_length": 2, "items": []}).status_code == 422
