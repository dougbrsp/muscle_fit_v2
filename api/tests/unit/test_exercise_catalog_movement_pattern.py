"""`exercise_catalog.movement` padronizado na API (#460, ADR 0062).

- POST, PUT e duplicate validam `movement` pelo dono (`domain/movement_patterns.py`)
  e gravam o RÓTULO canônico (rótulo ou código na entrada); vazio/null = NULL;
  fora da taxonomia = 422 sem escrita; PUT sem o campo não muda o valor.
- GET /equipment-exercises devolve `exercise_movement` em cada par.

Rodar: cd api && python -m pytest tests/unit/test_exercise_catalog_movement_pattern.py -q --tb=line"""

from __future__ import annotations

import inspect

import pytest
from fastapi import HTTPException

from app import equipment_exercises as ee
from app import exercise_catalog_admin as eca
from app.security import Identity

_ADMIN = Identity(user_id=1, role="admin", source="session")
_ROW = {"id": 55, "name": "Agachamento", "is_active": 1, "is_unilateral": 0, "is_compound": None, "movement": "Levantar"}


class _Cursor:
    def __init__(self, calls):
        self.calls = calls
        self.lastrowid = 55
        self._last = ""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=()):
        self._last = " ".join(sql.split())
        self.calls.append((self._last, params))

    def fetchone(self):
        return {**_ROW, "total": 1}

    def fetchall(self):
        return [dict(_ROW)] if self._last.startswith("SELECT ec.*") else []


class _Conn:
    def __init__(self, calls):
        self.calls = calls

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def cursor(self):
        return _Cursor(self.calls)


@pytest.fixture
def chamadas(monkeypatch):
    calls: list = []
    monkeypatch.setattr(eca, "_connect", lambda: _Conn(calls))
    monkeypatch.setattr(eca, "reclassify_after_catalog_change", lambda source: None)
    monkeypatch.setattr(eca, "load_convention_select_expr", lambda cursor: "NULL")
    return calls


def _movement(calls, prefix):
    """Valor de `movement` no INSERT (3ª coluna) ou no UPDATE principal (3º parâmetro)."""
    return [params[2] for sql, params in calls if sql.startswith(prefix)]


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [(None, None), ("", None), ("  ", None), ("—", None), (" agachar ", "Agachar"), ("Puxar vertical", "Puxar vertical"), ("dobradica_quadril", "Dobradiça de quadril")],
)
def test_clean_devolve_o_rotulo_ou_nulo(valor, esperado):
    assert eca.clean_movement(valor) == esperado


@pytest.mark.parametrize("valor", ["Levantar", "Agachar livre", 3, "press"])
def test_clean_desconhecido_e_422(valor):
    with pytest.raises(HTTPException) as exc_info:
        eca.clean_movement(valor)
    assert exc_info.value.status_code == 422
    assert "movimento desconhecido" in exc_info.value.detail


def test_post_grava_o_rotulo_normalizado(chamadas):
    eca.create_exercise(item={"name": "Agachamento", "movement": "agachar"})
    assert _movement(chamadas, "INSERT INTO exercise_catalog") == ["Agachar"]


def test_post_sem_o_campo_grava_null(chamadas):
    eca.create_exercise(item={"name": "Agachamento"})
    assert _movement(chamadas, "INSERT INTO exercise_catalog") == [None]


def test_put_parcial_mantem_quando_ausente_normaliza_e_aceita_null(chamadas):
    eca.update_exercise(55, item={"name": "Agachamento"}, identity=_ADMIN)
    eca.update_exercise(55, item={"movement": "tronco_core"}, identity=_ADMIN)
    eca.update_exercise(55, item={"movement": None}, identity=_ADMIN)
    # ausente = valor atual (legado "Levantar" fica até o admin trocar)
    assert _movement(chamadas, "UPDATE exercise_catalog SET name") == ["Levantar", "Tronco / core", None]


def test_post_e_put_com_movimento_desconhecido_nao_escrevem_nada(chamadas):
    for chamar in (
        lambda: eca.create_exercise(item={"name": "Agachamento", "movement": "Levantar"}),
        lambda: eca.update_exercise(55, item={"movement": "Levantar"}, identity=_ADMIN),
    ):
        with pytest.raises(HTTPException) as exc_info:
            chamar()
        assert exc_info.value.status_code == 422
    assert chamadas == []


def test_listagem_de_pares_devolve_o_movimento():
    src = inspect.getsource(ee.list_equipment_exercises)
    assert "ec.movement AS exercise_movement" in src
    assert "movement_pattern" not in src
