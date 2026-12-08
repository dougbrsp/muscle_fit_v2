"""`movement` do mapeamento passa pelo dono (#460). Rodar: cd api && python -m pytest tests/unit/test_exercise_mapping_catalog_movement.py -q --tb=line"""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from app.exercise_mapping_catalog import _clean_item


def _item(**extra):
    return _clean_item({"exercise_name": "Supino", "amazfit_name": "Bench", **extra})


def test_rotulo_aceito():
    assert _item(movement="Empurrar horizontal")["movement"] == "Empurrar horizontal"


def test_codigo_vira_rotulo():
    from app.domain.movement_patterns import MOVEMENT_PATTERNS

    code, label = MOVEMENT_PATTERNS[0]
    assert _item(movement=code)["movement"] == label


def test_invalido_da_erro_400():
    with pytest.raises(HTTPException) as exc:
        _item(movement="texto livre qualquer")
    assert exc.value.status_code == 400


@pytest.mark.parametrize("vazio", [None, "", "  ", "—"])
def test_vazio_vira_none(vazio):
    assert _item(movement=vazio)["movement"] is None
