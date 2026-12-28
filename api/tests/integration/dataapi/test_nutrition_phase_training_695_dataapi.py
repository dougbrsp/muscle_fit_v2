"""#695: `nutrition_phase_periods.training_expected` (migração 151) contra MySQL real, nos DOIS backends (PyMySQL de dev
e shim da RDS Data API de produção): o `TINYINT(1)` faz ida e volta como booleano, a troca e o "não informado" (NULL)
gravam, e a 151 converge no schema da suíte."""

from __future__ import annotations

import datetime as _dt

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import db, migrate
from app import nutrition_phase_periods as periods
from app import nutrition_plans  # noqa: F401 - importado no topo (use_backend troca o backend de modulos ja importados)
from app import nutrition_targets_service  # noqa: F401 - idem
from app.nutrition_schema import reset_nutrition_tables_cache
from app.security import Identity, get_current_identity
from tests.support.dataapi_backend import BACKENDS, use_backend
from tests.support.relogio_usuario import hoje_do_usuario

INICIO = hoje_do_usuario() + _dt.timedelta(days=30)
TABELAS = ("nutrition_phase_periods", "user_access_groups", "users")


def _client(user_id: int) -> TestClient:
    app = FastAPI()
    app.include_router(periods.router)
    app.dependency_overrides[get_current_identity] = lambda: Identity(user_id=user_id, role="regular", source="session")
    return TestClient(app, raise_server_exceptions=False)


def test_resposta_sobre_o_treino_faz_ida_e_volta_nos_dois_backends(raw, conceder_grupo, monkeypatch, fake_rds, mysql_schema):
    modulo = migrate.load_python_migration(migrate.DEFAULT_MIGRATIONS_DIR / "151_phase_periods_training_expected.py").__globals__
    reset_nutrition_tables_cache()
    for backend in BACKENDS:
        use_backend(backend, monkeypatch, fake_rds, mysql_schema)
        with raw.cursor() as cur:
            cur.execute("SET FOREIGN_KEY_CHECKS = 0")
            for tabela in TABELAS:
                cur.execute(f"TRUNCATE TABLE {tabela}")
            cur.execute("SET FOREIGN_KEY_CHECKS = 1")
            cur.execute("INSERT INTO users (username, password_hash, role) VALUES ('aluno_695', 'x', 'regular')")
            aluno = cur.lastrowid
            conceder_grupo(cur, aluno, "regular")

            class _Leitor:  # `plan` só lê information_schema pela interface `db.query`
                def query(self, sql, params=None):
                    cur.execute(sql, params)
                    return cur.fetchall()

            assert modulo["plan"](_Leitor()) == [], backend
        raw.commit()
        cliente = _client(aluno)
        criado = cliente.post("/nutrition/phase-periods", json={
            "kind": "diet_break", "starts_on": INICIO.isoformat(), "ends_on": INICIO.isoformat(), "training_expected": True})
        assert criado.status_code == 201, (backend, criado.text)
        assert criado.json()["item"]["training_expected"] is True, backend
        assert criado.json()["item"]["training_unanswered_note"] is None, backend
        pid = criado.json()["item"]["id"]
        for valor in (False, None):
            trocado = cliente.patch(f"/nutrition/phase-periods/{pid}", json={"training_expected": valor})
            assert trocado.status_code == 200, (backend, trocado.text)
            assert trocado.json()["item"]["training_expected"] is valor, backend
            assert cliente.get("/nutrition/phase-periods").json()["items"][0]["training_expected"] is valor, backend
            with db.transaction() as conn, conn.cursor() as cur:
                assert periods.load_phase_periods(cur, aluno)[0].training_expected is valor, backend
