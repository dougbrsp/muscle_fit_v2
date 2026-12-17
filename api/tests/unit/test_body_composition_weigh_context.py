"""#547 E2: contexto da pesagem (weigh_context) e measured_at automatico (db falso)."""

from __future__ import annotations

import importlib.util
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

from app import body_composition, mcp_server, services
from app.models import BodyCompositionIn
from app.request_models import BodyCompositionUpdateIn

TZ = ZoneInfo("America/Sao_Paulo")


class _Cur:
    def __init__(self):
        self.calls = []

    def execute(self, sql, params=None):
        self.calls.append((sql, params))

    def fetchone(self):
        return {"timezone": "America/Sao_Paulo"}

    lastrowid = 7

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _Conn:
    def __init__(self, cur):
        self._cur = cur

    def cursor(self):
        return self._cur


def _upsert(monkeypatch, payload, **kw):
    cur = _Cur()

    class _Tx:
        def __enter__(self):
            return _Conn(cur)

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(services, "transaction", lambda: _Tx())
    services.upsert_body_composition(payload, user_id=1, **kw)
    sql, params = cur.calls[-1]
    return sql, params


def test_hoje_sem_horario_preenche_measured_at_no_fuso(monkeypatch):
    hoje = datetime.now(TZ).date()
    sql, params = _upsert(monkeypatch, {"local_date": hoje, "weight_kg": 80})
    assert isinstance(params[2], datetime) and params[2].tzinfo is None
    assert params[2].date() == hoje


def test_dia_passado_sem_horario_fica_null(monkeypatch):
    _, params = _upsert(monkeypatch, {"local_date": date(2020, 1, 1)})
    assert params[2] is None


def test_horario_enviado_e_respeitado_e_contexto_gravado(monkeypatch):
    t = datetime(2026, 12, 1, 7, 30)
    sql, params = _upsert(monkeypatch, {"local_date": date(2026, 12, 1), "measured_at": t, "weigh_context": "post_workout"})
    assert params[2] == t and params[3] == "post_workout"


def test_repost_sem_horario_nao_sobrescreve_measured_at(monkeypatch):
    # o "agora" vai so no VALUES do INSERT; o UPDATE recebe o horario enviado (NULL aqui) e preserva o existente
    sql, params = _upsert(monkeypatch, {"local_date": datetime.now(TZ).date()})
    assert "measured_at=COALESCE(%s, measured_at)" in sql
    assert params[2] is not None and params[-2] is None
    t = datetime(2026, 12, 1, 7, 30)
    _, params = _upsert(monkeypatch, {"local_date": date(2026, 12, 1), "measured_at": t})
    assert params[-2] == t


def test_weigh_context_ausente_preserva_e_null_explicito_limpa(monkeypatch):
    sql, params = _upsert(monkeypatch, {"local_date": date(2020, 1, 1)})
    assert "weigh_context=IF(%s, VALUES(weigh_context), weigh_context)" in sql
    assert params[-1] is False  # ausente: preserva
    _, params = _upsert(monkeypatch, {"local_date": date(2020, 1, 1), "weigh_context": None}, weigh_context_sent=True)
    assert params[3] is None and params[-1] is True  # null explicito: limpa


def test_router_distingue_campo_ausente_de_null(monkeypatch):
    vistos = []
    monkeypatch.setattr(body_composition, "upsert_body_composition", lambda p, user_id=None, weigh_context_sent=False: vistos.append(weigh_context_sent))
    ident = type("I", (), {"user_id": 1})()
    body_composition.create_or_update_body_composition(BodyCompositionIn(local_date=date(2026, 12, 1)), identity=ident)
    body_composition.create_or_update_body_composition(BodyCompositionIn(local_date=date(2026, 12, 1), weigh_context=None), identity=ident)
    assert vistos == [False, True]


def test_fuso_data_utc_difere_da_local(monkeypatch):
    # 2026-12-02 01:30 UTC = 2026-12-01 22:30 em Sao Paulo: "hoje" e a data local
    monkeypatch.setattr(services, "_agora_local", lambda tz: datetime(2026, 12, 1, 22, 30, 45, 123, tzinfo=ZoneInfo(tz)))
    _, params = _upsert(monkeypatch, {"local_date": date(2026, 12, 1)})
    assert params[2] == datetime(2026, 12, 1, 22, 30, 45)
    _, params = _upsert(monkeypatch, {"local_date": date(2026, 12, 2)})  # data UTC, nao e hoje local
    assert params[2] is None


def test_valor_invalido_da_422_no_post_e_no_put():
    with pytest.raises(HTTPException) as e:
        body_composition.create_or_update_body_composition(
            BodyCompositionIn(local_date=date(2026, 12, 1), weigh_context="x"), identity=type("I", (), {"user_id": 1})()
        )
    assert e.value.status_code == 422
    with pytest.raises(HTTPException) as e:
        body_composition.update_body_composition(
            1, BodyCompositionUpdateIn(weigh_context="x"), identity=type("I", (), {"user_id": 1})()
        )
    assert e.value.status_code == 422


def test_put_so_envia_o_campo_informado(monkeypatch):
    cur = _Cur()
    cur.rowcount = 1

    class _C:
        def cursor(self):
            return cur

        def commit(self): ...
        def close(self): ...

    monkeypatch.setattr(body_composition, "_connect", lambda: _C())
    body_composition.update_body_composition(
        1, BodyCompositionUpdateIn(weigh_context="post_workout"), identity=type("I", (), {"user_id": 1})()
    )
    sql, values = cur.calls[-1]
    assert sql.startswith("UPDATE body_composition SET weigh_context=%s WHERE") and values == ["post_workout", 1, 1]


def test_mcp_expoe_weigh_context_com_enum():
    for nome in ("registrar_composicao", "corrigir_composicao"):
        tool = {t.name: t for t in mcp_server.all_tools()}[nome]
        p = {p.name: p for p in tool.params}["weigh_context"]
        assert p.in_body and tuple(p.enum) == body_composition.WEIGH_CONTEXTS
        assert "post_workout" in p.description
    assert "weigh_context" in mcp_server._PODA_DETALHE["/body-composition"]


def test_migracao_141_adiciona_e_e_idempotente():
    path = Path(__file__).resolve().parents[2] / "db" / "migrations" / "141_body_composition_weigh_context.py"
    spec = importlib.util.spec_from_file_location("m141", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)

    class DB:
        def __init__(self, existe):
            self.existe, self.executed = existe, []

        def query(self, sql, params=None):
            if "information_schema.TABLES" in sql:
                return [{"TABLE_NAME": "body_composition"}]
            return [{"TABLE_NAME": "body_composition", "COLUMN_NAME": "weigh_context", "COLUMN_TYPE": "varchar(32)", "IS_NULLABLE": "YES"}] if self.existe else []

        def execute(self, sql, params=None):
            self.executed.append(sql)

    db = DB(False)
    m.up(db)
    assert db.executed == ["ALTER TABLE body_composition ADD COLUMN weigh_context VARCHAR(32) NULL"]
    db = DB(True)
    m.up(db)
    assert db.executed == []
    m.down(db)
    assert db.executed == ["ALTER TABLE body_composition DROP COLUMN weigh_context"]
