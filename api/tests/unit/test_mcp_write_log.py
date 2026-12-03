"""Idempotencia e registro das escritas MCP (#417, lote 2), com banco falso em memoria.

Rodar: cd api && python -m pytest tests/unit/test_mcp_write_log.py -q --tb=line
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
from types import SimpleNamespace

import pytest

from app import mcp_write_log as wl

KEY = "chave-0001"


class FakeDb:
    def __init__(self):
        self.rows: list[dict] = []
        self.race_row: dict | None = (
            None  # linha que "outro processo" grava entre o UPDATE e o INSERT
        )
        self.open_tx = 0
        self.tx_seq = 0
        self.cur_tx = 0
        self.select_tx_ids: list[int] = []
        self.failed_insert_tx_ids: list[int] = []
        self.purge_error: Exception | None = None

    @contextmanager
    def transaction(self):
        self.open_tx += 1
        self.tx_seq += 1
        self.cur_tx = self.tx_seq
        try:
            yield SimpleNamespace(cursor=lambda: _Cur(self))
        finally:
            self.open_tx -= 1

    def add(self, **kw):
        row = {
            "id": len(self.rows) + 1,
            "token_id": 1,
            "idempotency_key": KEY,
            "request_hash": "h",
            "status": "pending",
            "http_status": None,
            "response_body": None,
            "age_h": 0,
            "age_s": 0,
            **kw,
        }
        self.rows.append(row)
        return row


class _Cur:
    def __init__(self, db):
        self.db, self.lastrowid, self._rows = db, None, []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        flat = " ".join(sql.split())
        rows = self.db.rows
        if flat.startswith("UPDATE mcp_write_log SET response_body = NULL"):
            assert "ORDER BY created_at LIMIT" in flat
            if self.db.purge_error:
                raise self.db.purge_error
            for r in rows:
                if r["response_body"] is not None and r["age_h"] >= params[0]:
                    r["response_body"] = None
        elif flat.startswith("INSERT"):
            if self.db.race_row:
                self.db.add(**self.db.race_row)
                self.db.race_row = None
            token_id, user_id, target, tool, key, h, status = params
            if any(
                r["token_id"] == token_id and r["idempotency_key"] == key for r in rows
            ):
                self.db.failed_insert_tx_ids.append(self.db.cur_tx)
                raise RuntimeError(
                    "(1062, \"Duplicate entry '1-chave-0001' for key 'uq_mcp_write_log_key'\")"
                )
            self.lastrowid = self.db.add(
                token_id=token_id,
                user_id=user_id,
                target_user_id=target,
                tool=tool,
                idempotency_key=key,
                request_hash=h,
                status=status,
            )["id"]
        elif flat.startswith("SELECT request_hash"):
            ttl, stale_s, token_id, key = params
            self.db.select_tx_ids.append(self.db.cur_tx)
            self._rows = [
                {**r, "expired": r["age_h"] >= ttl, "stale": r["age_s"] >= stale_s}
                for r in rows
                if r["token_id"] == token_id and r["idempotency_key"] == key
            ]
        elif flat.startswith("UPDATE mcp_write_log SET status"):
            status, http, body, target, log_id = params
            r = next(r for r in rows if r["id"] == log_id)
            if target is not None:
                r["target_user_id"] = target
            r.update(
                status=status,
                http_status=http,
                response_body=body,
                completed_at=datetime.now(),
            )
        else:
            raise AssertionError(flat)

    def fetchone(self):
        return self._rows[0] if self._rows else None


@pytest.fixture
def db(monkeypatch):
    fake = FakeDb()
    monkeypatch.setattr(wl, "transaction", fake.transaction)
    return fake


def _reserve(key=KEY, h="h"):
    return wl.reserve(1, 7, 7, "registrar_refeicao", key, h)


def test_reserva_nova_e_complete(db):
    r = _reserve()
    assert (
        r == wl.Novo(id=1)
        and db.rows[0]["status"] == "pending"
        and db.rows[0]["user_id"] == 7
    )
    wl.complete(r.id, 200, '{"ok":true}')
    assert db.rows[0]["status"] == "done" and db.rows[0]["http_status"] == 200


def test_replay_identico_nao_duplica(db):
    wl.complete(_reserve().id, 201, "corpo")
    assert _reserve() == wl.Replay(http_status=201, body="corpo")
    assert len(db.rows) == 1


def test_argumentos_diferentes(db):
    wl.complete(_reserve().id, 200, "x")
    assert _reserve(h="outro") == wl.Conflito("argumentos_diferentes")


def test_em_andamento(db):
    _reserve()
    assert _reserve() == wl.Conflito("em_andamento")


def test_expirada(db):
    wl.complete(_reserve().id, 200, "x")
    db.rows[0]["age_h"] = wl.MCP_IDEMPOTENCY_TTL_HOURS + 1
    assert _reserve() == wl.Conflito("expirada")
    # limpeza oportunista anulou o corpo, a linha continua como auditoria
    assert db.rows[0]["response_body"] is None and len(db.rows) == 1


def test_duplicata_no_insert_por_corrida(db):
    db.race_row = {
        "request_hash": "h",
        "status": "done",
        "http_status": 200,
        "response_body": "venceu",
    }
    assert _reserve() == wl.Replay(http_status=200, body="venceu")
    db.rows.clear()
    db.race_row = {"request_hash": "h", "status": "pending"}
    assert _reserve() == wl.Conflito("em_andamento")


def test_duplicata_relida_em_transacao_nova(db):
    wl.complete(_reserve().id, 200, "x")
    _reserve()
    # o SELECT roda numa transacao diferente da do INSERT que falhou (desfeita)
    assert len(db.failed_insert_tx_ids) == 1 and len(db.select_tx_ids) == 1
    assert db.select_tx_ids[0] != db.failed_insert_tx_ids[0] and db.open_tx == 0


def test_falha_na_purga_nao_bloqueia_reserve(db):
    db.purge_error = RuntimeError("segredo-da-chave")
    assert _reserve() == wl.Novo(id=1)


def test_corpo_acima_do_teto_vira_null_e_replay_sem_corpo(db):
    wl.complete(
        _reserve().id, 200, "é" * wl.MCP_WRITE_LOG_MAX_BODY_BYTES
    )  # 2 bytes cada
    assert db.rows[0]["response_body"] is None
    assert _reserve() == wl.Replay(http_status=200, body=None)
    wl.complete(
        _reserve(key="chave-0002").id, 200, "a" * wl.MCP_WRITE_LOG_MAX_BODY_BYTES
    )
    assert len(db.rows[1]["response_body"]) == wl.MCP_WRITE_LOG_MAX_BODY_BYTES


def test_limpeza_global_sem_filtro_de_token(db):
    db.add(token_id=99, idempotency_key="outra-chave", response_body="velho", age_h=48)
    db.add(token_id=98, idempotency_key="recente-01", response_body="novo", age_h=1)
    _reserve()
    assert db.rows[0]["response_body"] is None and db.rows[1]["response_body"] == "novo"


def test_pending_antigo_vira_resultado_desconhecido(db):
    _reserve()
    db.rows[0]["age_s"] = wl.MCP_PENDING_STALE_SECONDS
    assert _reserve() == wl.Conflito("resultado_desconhecido")


@pytest.mark.parametrize("status", [500, 504])
def test_done_5xx_vira_resultado_desconhecido(db, status):
    wl.complete(_reserve().id, status, "erro")
    assert _reserve() == wl.Conflito("resultado_desconhecido")


def test_complete_registra_target_user_id(db):
    log_id = _reserve().id
    wl.complete(log_id, 200, "x", target_user_id=42)
    assert db.rows[0]["target_user_id"] == 42
    wl.complete(log_id, 200, "x")  # sem alvo: preserva o gravado
    assert db.rows[0]["target_user_id"] == 42


def test_erro_que_nao_e_duplicata_propaga(db, monkeypatch):
    monkeypatch.setattr(wl, "is_duplicate_key_error", lambda exc: False)
    db.add()
    with pytest.raises(RuntimeError):
        _reserve()


@pytest.mark.parametrize(
    "key", ["curta", "x" * 65, "chave com espaco", "chave:0001!", "", None, "áááááááá"]
)
def test_chave_invalida(db, key):
    with pytest.raises(ValueError):
        _reserve(key=key)
    assert db.rows == []


def test_chave_valida_limites():
    assert wl.is_valid_idempotency_key("a" * 8) and wl.is_valid_idempotency_key(
        "A_-9" * 16
    )


def test_request_hash_canonico():
    assert wl.request_hash({"b": 1, "a": [1, 2]}) == wl.request_hash(
        {"a": [1, 2], "b": 1}
    )
    assert wl.request_hash({"a": 1}) != wl.request_hash({"a": 2})
    assert len(wl.request_hash({})) == 64
