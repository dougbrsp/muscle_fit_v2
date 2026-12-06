"""Bug #186: nome de equipamento duplicado nao pode sobrescrever o registro existente.

Rodar: cd api && python -m pytest tests/unit/test_gyms_equipamento_nome_duplicado.py
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import gyms, security
from app.security import Identity

DETAIL = "Já existe um equipamento com esse nome e fabricante."


class _Banco:
    """Tabela `equipment` em memoria com UNIQUE(nome, fabricante normalizado); so entende os SQLs de gyms.py."""

    def __init__(self, linhas, corrida=False):
        self.linhas = linhas
        self.corrida = corrida  # SELECT nao ve a linha, mas o INSERT bate no UNIQUE
        self.erro_insert = None  # excecao qualquer no INSERT (nao e nome duplicado)
        self.writes = []
        self._rows = []
        self._next = 100
        self.lastrowid = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def cursor(self):
        return self

    @staticmethod
    def _fab(valor):  # IFNULL(TRIM(manufacturer), '')
        return (valor or "").strip(" ")

    def _por_nome(self, nome, fab=None):
        return [r for r in self.linhas if r["name"] == nome and (fab is None or self._fab(r.get("manufacturer")) == fab)]

    def _colide(self, nome, fab, ignorar=None):
        return any(r["id"] != ignorar for r in self._por_nome(nome, self._fab(fab)))

    def execute(self, sql, params=None):
        flat = " ".join(sql.split())
        self._rows = []
        if flat.startswith("SELECT id, is_active FROM equipment WHERE name = %s AND IFNULL(TRIM(manufacturer)"):
            if not self.corrida:
                self._rows = [dict(r) for r in self._por_nome(params[0], params[1])]
        elif flat.startswith("SELECT * FROM equipment WHERE id"):
            self._rows = [dict(r) for r in self.linhas if r["id"] == params[0]]
        elif flat.startswith("INSERT INTO equipment"):
            if self.erro_insert is not None:
                raise self.erro_insert
            if self._colide(params[0], params[3]):  # violacao do UNIQUE: nada e gravado
                raise RuntimeError("Duplicate entry 'x' for key 'uq_equipment_nome_fabricante'")
            self.writes.append(flat)
            self._next += 1
            self.lastrowid = self._next
            self.linhas.append({"id": self._next, "name": params[0], "notes": params[1], "is_active": 1,
                                "equipment_type_id": params[2], "manufacturer": params[3],
                                "model": params[4], "location": params[5]})
        elif flat.startswith("UPDATE equipment SET notes"):
            self.writes.append(flat)
            alvo = next(r for r in self.linhas if r["id"] == params[-1])
            alvo.update(notes=params[0], equipment_type_id=params[1], manufacturer=params[2],
                        model=params[3], location=params[4], is_active=1)
        elif flat.startswith("UPDATE equipment SET name"):
            alvo = next(r for r in self.linhas if r["id"] == params[-1])
            novo = params[0] or alvo["name"]
            if self._colide(novo, params[4], params[-1]):
                raise RuntimeError("Duplicate entry 'x' for key 'uq_equipment_nome_fabricante'")
            self.writes.append(flat)
            alvo.update(name=novo, notes=params[1], manufacturer=params[4])
        else:
            raise AssertionError(flat)

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


def _client(monkeypatch, banco):
    monkeypatch.setattr(gyms, "_connect", lambda: banco)
    admin = Identity(user_id=1, role="admin", source="master_token")
    monkeypatch.setattr(security, "resolve_identity", lambda token: admin)
    app = FastAPI()
    app.include_router(gyms.router)
    return TestClient(app, raise_server_exceptions=False)


def _linhas():
    return [
        {"id": 1, "name": "Leg press", "notes": "original", "is_active": 1,
         "equipment_type_id": 3, "manufacturer": "A", "model": "M", "location": "L"},
        {"id": 2, "name": "Hack", "notes": "x", "is_active": 1,
         "equipment_type_id": None, "manufacturer": None, "model": None, "location": None},
        {"id": 3, "name": "Antigo", "notes": "velho", "is_active": 0},
    ]


def _post(client, nome, notes="novo", **extra):
    return client.post("/equipment", json={"name": nome, "notes": notes, **extra}, headers={"X-API-Token": "t"})


def test_post_nome_de_ativo_da_409_e_nao_altera_o_original(monkeypatch):
    banco = _Banco(_linhas())
    antes = [dict(r) for r in banco.linhas]
    resp = _post(_client(monkeypatch, banco), "Leg press", manufacturer="A")
    assert resp.status_code == 409, resp.text
    assert resp.json()["detail"] == DETAIL
    assert banco.writes == []
    assert banco.linhas == antes


def test_post_nome_de_inativo_reativa_com_valores_enviados(monkeypatch):
    banco = _Banco(_linhas())
    resp = _post(
        _client(monkeypatch, banco), "Antigo", notes="reativado",
        equipment_type_id=5, manufacturer="", model="Mod", location="Sala 2",
    )
    assert resp.status_code == 200, resp.text
    item = resp.json()["item"]
    assert item["is_active"] == 1
    assert (item["notes"], item["equipment_type_id"], item["manufacturer"], item["model"], item["location"]) == (
        "reativado", 5, "", "Mod", "Sala 2",
    )
    assert not any("INSERT" in w for w in banco.writes)


def test_post_nome_novo_insere(monkeypatch):
    banco = _Banco(_linhas())
    resp = _post(_client(monkeypatch, banco), "Cadeira")
    assert resp.status_code == 200, resp.text
    assert resp.json()["item"]["name"] == "Cadeira"
    # #186: o defeito original era um upsert que sobrescrevia o existente
    inserts = [w for w in banco.writes if w.startswith("INSERT INTO equipment")]
    assert inserts and not any("ON DUPLICATE" in w.upper() for w in inserts)


def test_post_erro_de_banco_que_nao_e_duplicado_nao_vira_409(monkeypatch):
    banco = _Banco(_linhas())
    banco.erro_insert = RuntimeError("Lost connection to MySQL server")
    antes = [dict(r) for r in banco.linhas]
    resp = _post(_client(monkeypatch, banco), "Cadeira")
    assert resp.status_code == 500, resp.text
    assert banco.linhas == antes


def test_post_corrida_insert_em_duplicate_key_vira_409(monkeypatch):
    banco = _Banco(_linhas(), corrida=True)
    antes = [dict(r) for r in banco.linhas]
    resp = _post(_client(monkeypatch, banco), "Leg press", manufacturer="A")
    assert resp.status_code == 409, resp.text
    assert resp.json()["detail"] == DETAIL
    assert banco.linhas == antes


def test_put_renomear_para_nome_de_outro_da_409(monkeypatch):
    banco = _Banco(_linhas())
    antes = [dict(r) for r in banco.linhas]
    resp = _client(monkeypatch, banco).put(
        "/equipment/2", json={"name": "Leg press", "notes": "x", "manufacturer": "A"}, headers={"X-API-Token": "t"}
    )
    assert resp.status_code == 409, resp.text
    assert resp.json()["detail"] == DETAIL
    assert banco.linhas == antes


def test_put_renomear_para_nome_livre_funciona(monkeypatch):
    banco = _Banco(_linhas())
    resp = _client(monkeypatch, banco).put(
        "/equipment/2", json={"name": "Hack 2", "notes": "x"}, headers={"X-API-Token": "t"}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["item"]["name"] == "Hack 2"


def test_post_mesmo_nome_com_fabricante_diferente_e_aceito(monkeypatch):
    banco = _Banco(_linhas())
    resp = _post(_client(monkeypatch, banco), "Leg press", manufacturer="B")
    assert resp.status_code == 200, resp.text
    item = resp.json()["item"]
    assert (item["name"], item["manufacturer"], item["id"]) == ("Leg press", "B", 101)  # releitura por id
    assert len([r for r in banco.linhas if r["name"] == "Leg press"]) == 2


def test_post_mesmo_nome_e_mesmo_fabricante_da_409(monkeypatch):
    banco = _Banco(_linhas())
    resp = _post(_client(monkeypatch, banco), "Leg press", manufacturer=" A ")
    assert resp.status_code == 409, resp.text
    assert resp.json()["detail"] == DETAIL


def test_post_null_e_vazio_sao_o_mesmo_fabricante(monkeypatch):
    banco = _Banco(_linhas())  # "Hack" tem manufacturer NULL
    client = _client(monkeypatch, banco)
    assert _post(client, "Hack", manufacturer="").status_code == 409
    assert _post(client, "Hack", manufacturer="   ").status_code == 409
    assert _post(client, "Hack").status_code == 409


def test_post_reativa_inativo_so_do_mesmo_fabricante(monkeypatch):
    banco = _Banco(_linhas())
    banco.linhas[2]["manufacturer"] = "Fab"
    resp = _post(_client(monkeypatch, banco), "Antigo", notes="r", manufacturer="Fab")
    assert resp.status_code == 200, resp.text
    assert resp.json()["item"]["id"] == 3 and resp.json()["item"]["is_active"] == 1
    # outro fabricante: nao reativa o inativo, cria outro
    resp = _post(_client(monkeypatch, _Banco(_linhas())), "Antigo", manufacturer="Outra")
    assert resp.status_code == 200 and resp.json()["item"]["id"] == 101


def test_put_colidindo_nome_e_fabricante_da_409_e_fabricante_diferente_passa(monkeypatch):
    banco = _Banco(_linhas())
    client = _client(monkeypatch, banco)
    h = {"X-API-Token": "t"}
    r = client.put("/equipment/2", json={"name": "Leg press", "manufacturer": "A"}, headers=h)
    assert r.status_code == 409 and r.json()["detail"] == DETAIL
    r = client.put("/equipment/2", json={"name": "Leg press", "manufacturer": "C"}, headers=h)
    assert r.status_code == 200, r.text


def test_put_sem_chave_manufacturer_herda_o_atual_e_manufacturer_none_explicito_colide(monkeypatch):
    banco = _Banco(_linhas() + [{"id": 4, "name": "Hack 2", "notes": "y", "is_active": 1, "equipment_type_id": None, "manufacturer": "B", "model": None, "location": None}])
    client = _client(monkeypatch, banco)
    h = {"X-API-Token": "t"}
    # sem a chave: herda 'B'; (Hack, 'B') nao colide com o Hack de fabricante NULL
    resp = client.put("/equipment/4", json={"name": "Hack"}, headers=h)
    assert resp.status_code == 200, resp.text
    assert resp.json()["item"]["manufacturer"] == "B"
    assert next(r for r in banco.linhas if r["id"] == 4)["manufacturer"] == "B"
    # None explicito limpa o fabricante: (Hack, NULL) colide com o id 2
    antes = [dict(r) for r in banco.linhas]
    resp = client.put("/equipment/4", json={"name": "Hack", "manufacturer": None}, headers=h)
    assert resp.status_code == 409, resp.text
    assert resp.json()["detail"] == DETAIL
    assert banco.linhas == antes
