"""#460: GET /equipment-exercises devolve o resumo do perfil de resistencia calculado pelo dono."""

from __future__ import annotations

import pytest

from app import equipment_exercises as ee
from app.domain import resistance_profile as rp

_PERFIL = {
    "rp_source": "cable", "rp_mechanism": "simple_pulley", "rp_trajectory": "cable_free_path",
    "rp_profile": "mid_peak", "rp_line": "cable_angle_variable", "rp_direction_changes": "no",
}


def _com(row):
    return ee._with_resistance_summary({"id": 1, **row})


@pytest.mark.parametrize("status,confiavel", [("reviewed", True), ("verified", True), ("suggested", False)])
def test_com_perfil(status, confiavel):
    out = _com({**_PERFIL, "rp_status": status})
    esperado = {c[3:]: v for c, v in _PERFIL.items()}
    assert out["resistance_signature"] == rp.signature(esperado)
    assert out["resistance_label"] == rp.signature_label(esperado)
    assert out["resistance_status"] == status and out["resistance_reliable"] is confiavel
    assert not any(k.startswith("rp_") for k in out) and out["id"] == 1


@pytest.mark.parametrize("row", [{"rp_status": None}, {**_PERFIL, "rp_status": "rejected"}])
def test_sem_perfil_ou_rejeitado(row):
    out = _com(row)
    assert out == {"id": 1, **ee._RP_NONE}


def test_vocabulario_invalido_nao_derruba(caplog):
    with caplog.at_level("WARNING"):
        out = _com({**_PERFIL, "rp_source": "inexistente", "rp_status": "reviewed"})
    assert out == {"id": 1, **ee._RP_NONE}
    assert "equipment_exercise_id=1" in caplog.text


def test_contrato_da_listagem(monkeypatch):
    calls: list = []
    row = {"id": 5, **_PERFIL, "rp_status": "reviewed"}

    class _Cur:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def execute(self, sql, params=None):
            calls.append(" ".join(sql.split()))

        def fetchall(self):
            return [row]

    class _Conn(_Cur):
        def cursor(self):
            return _Cur()

    monkeypatch.setattr(ee, "_connect", lambda: _Conn())
    monkeypatch.setattr(ee, "load_convention_select_expr", lambda cursor: "NULL")
    items = ee.list_equipment_exercises(None, None, None, True, None, None)["items"]
    sql = next(c for c in calls if "FROM equipment_exercises eqex" in c)
    assert "LEFT JOIN equipment_exercise_resistance_profiles" in sql and "AS rp_status" in sql
    assert {k for k in items[0] if k.startswith("resistance_")} == set(ee._RP_NONE)
    assert not any(k.startswith("rp_") for k in items[0])
