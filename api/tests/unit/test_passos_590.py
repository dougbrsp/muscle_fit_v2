"""#590: passos diarios - dono `domain/steps.py`, rotas `app/steps.py`, token de ingestao e migracao 144 (db falso)."""

from __future__ import annotations

import importlib.util
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient

from app import security, steps
from app.access import deps
from app.body_measurements import local_date_max
from app.domain import steps as dono
from app.security import Identity, get_current_identity

HOJE = date(2026, 12, 19)
D = lambda n: (HOJE - timedelta(days=n)).isoformat()  # noqa: E731


# --- dono (puro) ---------------------------------------------------------------------------------


def test_validate_steps_teto_e_tipo():
    assert dono.validate_steps(0) == 0 and dono.validate_steps(dono.STEPS_MAX_PER_DAY) == dono.STEPS_MAX_PER_DAY
    for ruim in (-1, dono.STEPS_MAX_PER_DAY + 1, True, 1.5, "100", None):
        with pytest.raises(ValueError):
            dono.validate_steps(ruim)


def test_normalize_source():
    assert dono.normalize_source("  Health_Connect ") == "health_connect"
    for ruim in ("", "   ", "a b", "x" * (dono.STEPS_SOURCE_MAX_LENGTH + 1), "zé", None, 3):
        with pytest.raises(ValueError):
            dono.normalize_source(ruim)


def test_varias_fontes_no_dia_vale_a_maior_nunca_a_soma():
    rows = [
        {"local_date": "2026-12-01", "steps": 4000, "source": "a"},
        {"local_date": date(2026, 12, 1), "steps": 6000, "source": "b"},
    ]
    assert dono.daily_max(rows) == {date(2026, 12, 1): (6000, "b")}


def test_media_7_dias_so_dos_dias_registrados_e_arredonda_meio_para_cima():
    end = date(2026, 12, 10)
    by_day = {
        date(2026, 12, 10): (1000, "a"),
        date(2026, 12, 8): (2001, "a"),
        date(2026, 12, 4): (9999, "a"),  # 1o dia da janela (end - 6): entra
        date(2026, 12, 3): (50000, "a"),  # fora da janela
    }
    m = dono.avg7(by_day, end)
    assert m.days_count == 3 and m.value == 4333  # (1000+2001+9999)/3 = 4333,33
    assert dono.avg7({date(2026, 12, 9): (3, "a"), date(2026, 12, 10): (4, "a")}, end).value == 4  # 3,5 -> 4
    vazio = dono.avg7({}, end)
    assert vazio.value is None and vazio.days_count == 0 and vazio.window_start == date(2026, 12, 4)


def test_steps_for_day_contrato_591():
    rows = [{"local_date": "2026-12-08", "steps": 8000, "source": "a"},
            {"local_date": "2026-12-06", "steps": 6000, "source": "a"},
            {"local_date": "2026-12-20", "steps": 1, "source": "a"}]  # futuro em relacao ao dia: ignorado
    dia = dono.steps_for_day(rows, date(2026, 12, 8))
    assert (dia.steps, dia.source, dia.last_date) == (8000, "day", date(2026, 12, 8))
    sem = dono.steps_for_day(rows, date(2026, 12, 10))  # ausencia: media dos 7 anteriores, nunca 0
    assert (sem.steps, sem.source, sem.last_date) == (7000, "avg7", date(2026, 12, 8))
    nada = dono.steps_for_day(rows, date(2026, 12, 30))  # janela [23, 29] sem registro (o dia 20 fica fora)
    assert (nada.steps, nada.source, nada.last_date) == (None, None, date(2026, 12, 20))
    assert dono.steps_for_day([], date(2026, 12, 8)) == dono.StepsForDay(None, None, None)
    assert dono.STEPS_AVG_WINDOW_DAYS == 7


def test_summarize_period_ausencia_nao_e_zero():
    rows = [{"local_date": "2026-12-01", "steps": 5000, "source": "a"}]
    out = dono.summarize_period(rows, date(2026, 12, 1), date(2026, 12, 3), today=date(2026, 12, 3))
    assert [d["steps"] for d in out["days"]] == [5000, None, None]
    assert [d["registered"] for d in out["days"]] == [True, False, False]
    assert out["latest"] == {"local_date": "2026-12-01", "steps": 5000, "source": "a", "is_today": False, "days_ago": 2}
    assert out["avg_7d"]["value"] == 5000 and out["avg_7d"]["days_count"] == 1
    vazio = dono.summarize_period([], date(2026, 12, 1), date(2026, 12, 1), today=date(2026, 12, 1))
    assert vazio["latest"] is None and vazio["avg_7d"]["value"] is None and vazio["days"][0]["steps"] is None


# --- db falso ------------------------------------------------------------------------------------


class FakeDB:
    def __init__(self):
        self.steps: dict[tuple[int, date, str], int] = {}
        self.tokens: list[dict] = []
        self.inactive: set[int] = set()


class _Cur:
    def __init__(self, db: FakeDB):
        self.db, self._one, self._all, self.rowcount, self.lastrowid = db, None, [], 0, None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def fetchone(self):
        return self._one

    def fetchall(self):
        return self._all

    def execute(self, sql, p=None):  # noqa: C901 - emula so os statements de app/steps.py
        db = self.db
        if sql.startswith("INSERT INTO daily_steps"):
            assert "GREATEST(steps, VALUES(steps))" in sql
            uid, d, src, n = p
            db.steps[(uid, d, src)] = max(n, db.steps.get((uid, d, src), -1))
        elif "FROM daily_steps WHERE user_id = %s AND local_date = %s AND source" in sql:
            n = db.steps.get(tuple(p))
            self._one = None if n is None else {"local_date": p[1], "source": p[2], "steps": n, "updated_at": None}
        elif "BETWEEN" in sql:
            uid, a, b = p
            self._all = [{"local_date": d, "source": s, "steps": n}
                         for (u, d, s), n in sorted(db.steps.items()) if u == uid and a <= d <= b]
        elif "SELECT MAX(local_date)" in sql:
            uid, _, end = p
            dias = [d for (u, d, _s) in db.steps if u == uid and d <= end]
            last = max(dias) if dias else None
            self._all = [{"local_date": d, "source": s, "steps": n} for (u, d, s), n in db.steps.items()
                         if u == uid and d == last]
        elif "JOIN users" in sql:
            t = next((t for t in db.tokens if t["token_hash"] == p[0] and t["revoked_at"] is None), None)
            self._one = t and {"id": t["id"], "user_id": t["user_id"], "is_active": t["user_id"] not in db.inactive}
        elif "SET last_used_at" in sql:
            next(t for t in db.tokens if t["id"] == p[0])["last_used_at"] = "agora"
        elif sql.startswith("SELECT id, prefix"):
            self._all = [{k: t[k] for k in ("id", "prefix", "created_at", "last_used_at", "revoked_at")}
                         for t in reversed(db.tokens) if t["user_id"] == p[0]]
        elif "COUNT(*)" in sql:
            self._one = {"total": sum(1 for t in db.tokens if t["user_id"] == p[0] and t["revoked_at"] is None)}
        elif sql.startswith("INSERT INTO steps_ingest_tokens"):
            self.lastrowid = len(db.tokens) + 1
            db.tokens.append({"id": self.lastrowid, "user_id": p[0], "token_hash": p[1], "prefix": p[2],
                              "created_at": "c", "last_used_at": None, "revoked_at": None})
        elif "SET revoked_at" in sql:
            alvo = [t for t in db.tokens if t["id"] == p[0] and t["user_id"] == p[1] and t["revoked_at"] is None]
            for t in alvo:
                t["revoked_at"] = "r"
            self.rowcount = len(alvo)
        else:
            raise AssertionError(f"SQL inesperado: {sql}")


class _Conn:
    def __init__(self, db):
        self.db = db

    def cursor(self):
        return _Cur(self.db)


class _Tx:
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        return _Conn(self.db)

    def __exit__(self, *a):
        return False


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    monkeypatch.setattr(steps, "transaction", lambda: _Tx(fake))
    # "hoje" do usuario congelado em HOJE: independe do relogio e do fuso da maquina/CI
    monkeypatch.setattr(steps, "user_today_for", lambda conn, uid: HOJE)
    # validador de data (hoje UTC + 1) tambem congelado em HOJE
    monkeypatch.setattr(steps, "local_date_max", lambda: local_date_max(HOJE))
    return fake


def _app(identity: Identity | None) -> TestClient:
    app = FastAPI()
    app.include_router(steps.ingest_router)
    app.include_router(steps.router)
    if identity is not None:
        app.dependency_overrides[get_current_identity] = lambda: identity
    return TestClient(app)


@pytest.fixture
def user(db, monkeypatch):
    """Sessao do usuario 7 com a permissao concedida (RBAC fora do escopo deste teste)."""
    monkeypatch.setattr(deps, "permissions_for_request", lambda request, identity: None)
    monkeypatch.setattr(deps.service, "require", lambda perms, resource, action: None)
    monkeypatch.setattr(deps.service, "resolve_permissions", lambda identity: None)
    return _app(Identity(user_id=7, role="regular", source="session"))


def _token(client) -> str:
    r = client.post("/steps/ingest-tokens")
    assert r.status_code == 200, r.text
    return r.json()["token"]


def _ingest(client, token, **body):
    return client.post("/ingest/steps", json=body, headers={"Authorization": f"Bearer {token}"})


# --- ingestao ------------------------------------------------------------------------------------


def test_token_exibido_uma_vez_e_so_o_hash_guardado(user, db):
    raw = _token(user)
    assert raw.startswith(security.STEPS_INGEST_TOKEN_PREFIX)
    guardado = db.tokens[0]
    assert guardado["token_hash"] == steps._hash(raw) and raw not in guardado.values()
    lista = user.get("/steps/ingest-tokens").json()["items"]
    assert lista == [{"id": 1, "prefix": raw[:8], "created_at": "c", "last_used_at": None, "revoked_at": None,
                      "revoked": False}]
    assert raw not in str(lista)


def test_ingestao_idempotente_e_reenvio_menor_nao_reduz(user, db):
    raw = _token(user)
    r1 = _ingest(user, raw, date=D(0), steps=5000, source="Health_Connect")
    assert r1.status_code == 200 and r1.json()["steps"] == 5000 and r1.json()["source"] == "health_connect"
    assert _ingest(user, raw, date=D(0), steps=5000, source="health_connect").json()["steps"] == 5000
    menor = _ingest(user, raw, date=D(0), steps=3000, source="health_connect").json()
    assert menor["steps"] == 5000 and menor["received_steps"] == 3000
    assert _ingest(user, raw, date=D(0), steps=7000, source="health_connect").json()["steps"] == 7000
    assert db.steps == {(7, HOJE, "health_connect"): 7000}
    assert db.tokens[0]["last_used_at"] == "agora"


@pytest.mark.parametrize("body", [
    {"date": D(0), "steps": dono.STEPS_MAX_PER_DAY + 1, "source": "a"},
    {"date": D(0), "steps": -1, "source": "a"},
    {"date": D(0), "steps": "100", "source": "a"},
    {"date": D(0), "steps": 1.5, "source": "a"},
    {"date": D(0), "steps": 100, "source": "a b"},
    {"date": (HOJE + timedelta(days=3)).isoformat(), "steps": 100, "source": "a"},
    {"date": D(0), "steps": 100, "source": "a", "user_id": 99},
])
def test_ingestao_valida_o_corpo(user, db, body):
    raw = _token(user)
    assert _ingest(user, raw, **body).status_code == 422
    assert db.steps == {}


def test_token_invalido_revogado_ou_usuario_inativo_da_401(user, db):
    raw = _token(user)
    body = {"date": D(0), "steps": 10, "source": "a"}
    assert user.post("/ingest/steps", json=body).status_code == 401
    assert _ingest(user, "mfs_inexistente", **body).status_code == 401
    assert _ingest(user, "mfp_" + raw[4:], **body).status_code == 401
    assert user.post("/ingest/steps", json=body, headers={"Authorization": raw}).status_code == 401  # sem Bearer
    db.inactive.add(7)
    assert _ingest(user, raw, **body).status_code == 401
    db.inactive.clear()
    assert user.delete("/steps/ingest-tokens/1").json() == {"status": "ok", "id": 1, "revoked": True}
    r = _ingest(user, raw, **body)
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"
    assert user.delete("/steps/ingest-tokens/1").status_code == 404
    assert db.steps == {}


def test_token_de_um_usuario_grava_so_nele_e_nao_revoga_o_alheio(user, db):
    raw7 = _token(user)
    outro = _app(Identity(user_id=8, role="regular", source="session"))
    raw8 = _token(outro)
    _ingest(user, raw8, date=D(0), steps=100, source="a")
    _ingest(user, raw7, date=D(0), steps=200, source="a")
    assert db.steps == {(8, HOJE, "a"): 100, (7, HOJE, "a"): 200}
    assert user.delete("/steps/ingest-tokens/2").status_code == 404  # token do 8 pela sessao do 7
    assert db.tokens[1]["revoked_at"] is None
    assert [t["id"] for t in outro.get("/steps/ingest-tokens").json()["items"]] == [2]


def test_ingestao_reavalia_rbac_do_dono(user, db, monkeypatch):
    raw = _token(user)
    body = {"date": D(0), "steps": 10, "source": "a"}
    assert _ingest(user, raw, **body).status_code == 200

    def negar(perms, resource, action):
        assert (resource, action) == ("corpo.indicadores", "editar")
        raise deps.service.forbidden()

    db.steps.clear()
    monkeypatch.setattr(deps.service, "require", negar)
    r = _ingest(user, raw, **body)
    assert r.status_code == 403 and db.steps == {}


def test_limite_de_tokens_ativos(user, db):
    for _ in range(steps.STEPS_INGEST_TOKEN_MAX_ACTIVE_PER_USER):
        _token(user)
    assert user.post("/steps/ingest-tokens").status_code == 409


@pytest.mark.parametrize("source", ["mcp_token", "device", "master_token"])
def test_gestao_de_tokens_so_pela_sessao(db, monkeypatch, source):
    monkeypatch.setattr(deps, "permissions_for_request", lambda request, identity: None)
    monkeypatch.setattr(deps.service, "require", lambda perms, resource, action: None)
    c = _app(Identity(user_id=7, role="regular", source=source))
    assert c.post("/steps/ingest-tokens").status_code == 403
    assert c.get("/steps/ingest-tokens").status_code == 403
    assert c.delete("/steps/ingest-tokens/1").status_code == 403
    assert db.tokens == []


# --- o token de ingestao nao abre outras rotas -----------------------------------------------------


def test_token_de_ingestao_e_recusado_pela_autenticacao_geral(user, db):
    raw = _token(user)
    with pytest.raises(HTTPException) as exc:
        security.resolve_identity(raw)
    assert exc.value.status_code == 401
    with pytest.raises(HTTPException) as exc:
        security.resolve_identity_from_credentials(None, raw)
    assert exc.value.status_code == 401

    sem_override = _app(None)  # autenticacao real: header, cookie ou Bearer com o token valido
    for kw in ({"headers": {"X-API-Token": raw}}, {"headers": {"Authorization": f"Bearer {raw}"}},
               {"cookies": {security.SESSION_COOKIE_NAME: raw}}):
        assert sem_override.get("/steps", **kw).status_code == 401
        assert sem_override.post("/steps", json={"date": D(0), "steps": 1, "source": "a"}, **kw).status_code == 401
        assert sem_override.post("/steps/ingest-tokens", **kw).status_code == 401
        assert sem_override.get("/steps/ingest-tokens", **kw).status_code == 401
    assert len(db.tokens) == 1 and db.steps == {}

    outra = FastAPI()  # qualquer outra rota protegida da API

    @outra.get("/qualquer")
    def qualquer(identity: Identity = Depends(get_current_identity)):
        return {"ok": True}

    c = TestClient(outra)
    assert c.get("/qualquer", headers={"X-API-Token": raw}).status_code == 401
    assert c.get("/qualquer", headers={"Authorization": f"Bearer {raw}"}).status_code == 401


def test_so_a_rota_de_ingestao_aceita_o_token_de_ingestao():
    from fastapi.routing import APIRoute

    def usa(route: APIRoute) -> bool:
        pilha = [route.dependant]
        while pilha:
            d = pilha.pop()
            if d.call is steps.require_ingest_token:
                return True
            pilha.extend(d.dependencies)
        return False

    rotas = [r for r in (*steps.ingest_router.routes, *steps.router.routes) if isinstance(r, APIRoute)]
    assert {(r.path, tuple(r.methods)) for r in rotas if usa(r)} == {("/ingest/steps", ("POST",))}


# --- leitura por periodo --------------------------------------------------------------------------


def test_leitura_por_periodo_com_ultimo_registro_e_media(user, db):
    db.steps.update({(7, HOJE - timedelta(days=2), "a"): 4000, (7, HOJE - timedelta(days=2), "b"): 6000,
                     (7, HOJE - timedelta(days=5), "a"): 8000, (8, HOJE, "a"): 99999})
    out = user.get("/steps", params={"date_from": D(2), "date_to": D(0)}).json()
    assert [d["steps"] for d in out["days"]] == [6000, None, None]
    assert out["latest"]["local_date"] == D(2) and out["latest"]["steps"] == 6000 and out["latest"]["days_ago"] == 2
    assert out["avg_7d"]["value"] == 7000 and out["avg_7d"]["days_count"] == 2


def test_leitura_sem_registro_no_periodo_traz_o_ultimo_anterior(user, db):
    db.steps[(7, HOJE - timedelta(days=40), "a")] = 1234
    out = user.get("/steps").json()
    assert len(out["days"]) == dono.STEPS_PERIOD_DEFAULT_DAYS and all(d["steps"] is None for d in out["days"])
    assert out["latest"]["steps"] == 1234 and out["latest"]["days_ago"] == 40
    assert out["avg_7d"]["value"] is None


def test_hoje_e_o_do_fuso_do_usuario_as_02h30_utc(user, db, monkeypatch):
    from datetime import datetime, timezone

    from app.intelligence.dashboard.time_windows import user_today

    agora = datetime(2026, 12, 19, 2, 30, tzinfo=timezone.utc)  # ainda 18/12 em Sao Paulo
    monkeypatch.setattr(steps, "user_today_for", lambda conn, uid: user_today("America/Sao_Paulo", agora))
    db.steps[(7, date(2026, 12, 18), "a")] = 4321
    out = user.get("/steps").json()
    assert out["today"] == "2026-12-18"
    assert out["latest"]["local_date"] == "2026-12-18" and out["latest"]["is_today"] is True
    assert out["latest"]["days_ago"] == 0


def test_leitura_periodo_invalido(user, db):
    assert user.get("/steps", params={"date_from": D(0), "date_to": D(1)}).status_code == 422
    assert user.get("/steps", params={"date_from": D(dono.STEPS_PERIOD_MAX_DAYS), "date_to": D(0)}).status_code == 422


def test_registro_pela_sessao_usa_o_mesmo_upsert(user, db):
    assert user.post("/steps", json={"date": D(1), "steps": 900, "source": "manual"}).json()["steps"] == 900
    assert user.post("/steps", json={"date": D(1), "steps": 100, "source": "manual"}).json()["steps"] == 900
    assert db.steps == {(7, HOJE - timedelta(days=1), "manual"): 900}


def test_load_daily_steps_aceita_conexao(db):
    db.steps[(7, date(2026, 12, 1), "a")] = 10
    esperado = [{"local_date": date(2026, 12, 1), "source": "a", "steps": 10}]
    assert steps.load_daily_steps(_Conn(db), 7, date(2026, 12, 1), date(2026, 12, 1)) == esperado
    assert steps.load_daily_steps(_Cur(db), 7, date(2026, 12, 1), date(2026, 12, 1)) == esperado


# --- migracao 144 ---------------------------------------------------------------------------------


def _m144():
    path = Path(__file__).resolve().parents[2] / "db" / "migrations" / "144_daily_steps.py"
    spec = importlib.util.spec_from_file_location("m144", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _MigDB:
    def __init__(self, tabelas):
        self.tabelas, self.executed = set(tabelas), []

    def query(self, sql, params=None):
        assert "information_schema.TABLES" in sql
        return [{"TABLE_NAME": params[0]}] if params[0] in self.tabelas else []

    def execute(self, sql, params=None):
        self.executed.append(sql)


def test_m144_cria_idempotente_e_reverte():
    m = _m144()
    db = _MigDB(set())
    m.up(db)
    assert [s.split("(")[0].strip() for s in db.executed] == [
        "CREATE TABLE IF NOT EXISTS daily_steps", "CREATE TABLE IF NOT EXISTS steps_ingest_tokens"]
    assert "UNIQUE KEY uq_daily_steps_user_date_source (user_id, local_date, source)" in m.CREATE_STEPS_SQL
    assert "token_hash CHAR(64) NOT NULL" in m.CREATE_TOKENS_SQL and "UNIQUE KEY uq_steps_ingest_tokens_hash" in m.CREATE_TOKENS_SQL
    assert ":" not in m.CREATE_STEPS_SQL + m.CREATE_TOKENS_SQL  # Data API: sem literal com dois-pontos

    existe = _MigDB({"daily_steps", "steps_ingest_tokens"})
    m.up(existe)
    assert existe.executed == [] and m.plan(existe) == []
    m.down(existe)
    assert existe.executed == ["DROP TABLE IF EXISTS steps_ingest_tokens", "DROP TABLE IF EXISTS daily_steps"]
    nada = _MigDB(set())
    m.down(nada)
    assert nada.executed == []
