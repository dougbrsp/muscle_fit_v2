"""#748: nome ja usado em `POST /gyms` e `PUT /gyms/{gym_id}` da 409 sem alterar nada.

Identidades e concessoes vem do teste de RBAC; o duble daqui recusa INSERT/UPDATE como o indice unico.

Rodar: cd api && python -m pytest tests/unit/test_gyms_nome_repetido_748.py
"""

from __future__ import annotations

import pytest

from app import gyms

from .test_gyms_permissoes_rbac import DONO, GYM_BASE, TERCEIRO, _chamar, _Conn, _Cursor, ctx  # noqa: F401

DETALHE = "Já existe uma academia com esse nome."
CORPO = {"name": "Academia", "usual_weekdays": [1, 3], "is_recurring": True, "notes": "nova"}


class _CursorNomeRepetido(_Cursor):
    def __init__(self, existente):
        super().__init__()
        self.existente = existente

    def execute(self, sql, params=None):
        super().execute(sql, params)
        flat = self.executed[-1][0]
        if flat.startswith("INSERT INTO gyms"):
            raise RuntimeError("Duplicate entry 'Academia' for key 'gyms.uq_gyms_name'")
        if flat.startswith("SELECT") and "FROM gyms" in flat:
            self._rows = [dict(self.existente)]


def _post(ctx, monkeypatch, quem, dono, ativa):  # noqa: F811
    client = ctx[0]
    cur = _CursorNomeRepetido({**GYM_BASE, "id": 5, "owner_user_id": dono, "is_active": ativa})
    monkeypatch.setattr(gyms, "_connect", lambda: _Conn(cur))
    return _chamar(client, quem, "POST", "/gyms", CORPO), cur


def test_nome_novo_so_insere(ctx):  # noqa: F811
    client, cur, perms = ctx
    resp = _chamar(client, "dono", "POST", "/gyms", CORPO)
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "ok"
    (insert,) = cur.writes()
    assert insert.startswith("INSERT INTO gyms") and "ON DUPLICATE" not in insert
    assert cur.executed[-1] == ("SELECT * FROM gyms WHERE id = %s", (cur.lastrowid,))


@pytest.mark.parametrize(
    "quem,dono,ativa",
    [
        ("dono", DONO, 1),  # ativa propria
        ("dono", TERCEIRO, 1),  # ativa alheia
        ("admin", TERCEIRO, 1),  # ativa: escopo `todos` tambem nao sobrescreve
        ("dono", TERCEIRO, 0),  # inativa alheia
        ("dono", None, 0),  # inativa sem dono
    ],
)
def test_nome_repetido_da_409_e_nao_grava(ctx, monkeypatch, quem, dono, ativa):  # noqa: F811
    resp, cur = _post(ctx, monkeypatch, quem, dono, ativa)
    assert resp.status_code == 409, resp.text
    assert resp.json() == {"detail": DETALHE}
    assert [sql for sql in cur.writes() if not sql.startswith("INSERT")] == []


@pytest.mark.parametrize(
    "quem,dono",
    [
        ("dono", DONO),  # inativa propria
        ("admin", TERCEIRO),  # inativa alheia com escopo `todos`
        ("admin", None),  # inativa sem dono com escopo `todos`
    ],
)
def test_inativa_e_reativada_sem_mudar_dono_nem_nome(ctx, monkeypatch, quem, dono):  # noqa: F811
    resp, cur = _post(ctx, monkeypatch, quem, dono, 0)
    assert resp.status_code == 200, resp.text
    ((sql, params),) = [(s, p) for s, p in cur.executed if s.startswith("UPDATE")]
    assert sql == (
        "UPDATE gyms SET usual_weekdays = CAST(%s AS JSON), is_recurring = %s, notes = %s, is_active = 1 WHERE id = %s"
    )
    assert params == ("[1, 3]", True, "nova", 5)


class _CursorUpdateFalha(_Cursor):
    def __init__(self, erro):
        super().__init__()
        self.erro = erro

    def execute(self, sql, params=None):
        super().execute(sql, params)
        if self.executed[-1][0].startswith("UPDATE gyms SET name"):
            raise RuntimeError(self.erro)


class _ConnTransacao(_Conn):
    erro = None

    def __exit__(self, exc_type, exc, tb):
        self.erro = exc_type  # excecao na saida do `with` = rollback
        return False


def _put(ctx, monkeypatch, erro):  # noqa: F811
    cur = _CursorUpdateFalha(erro)
    conn = _ConnTransacao(cur)
    monkeypatch.setattr(gyms, "_connect", lambda: conn)
    corpo = {"name": "Em uso", "opens_at": "06:00"}
    return _chamar(ctx[0], "admin", "PUT", "/gyms/5", corpo), cur, conn


def test_renomear_para_nome_em_uso_da_409_e_desfaz(ctx, monkeypatch):  # noqa: F811
    resp, cur, conn = _put(ctx, monkeypatch, "Duplicate entry 'Em uso' for key 'gyms.uq_gyms_name'")
    assert resp.status_code == 409, resp.text
    assert resp.json() == {"detail": DETALHE}
    assert conn.erro is not None
    assert cur.executed[-1][0].startswith("UPDATE gyms SET name")


def test_outro_erro_do_banco_no_update_continua_subindo(ctx, monkeypatch):  # noqa: F811
    resp, _, conn = _put(ctx, monkeypatch, "Lock wait timeout exceeded")
    assert resp.status_code == 500
    assert conn.erro is not None


def test_renomear_para_nome_livre_segue_igual(ctx):  # noqa: F811
    client, cur, _ = ctx
    resp = _chamar(client, "admin", "PUT", "/gyms/5", {"name": "Livre"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "ok"
    (update,) = cur.writes()
    assert update.startswith("UPDATE gyms SET name")
    assert cur.executed[-1] == ("SELECT * FROM gyms WHERE id = %s", (5,))
