"""Dono do padrão de movimento canônico (#460). Rodar: cd api && python -m pytest tests/unit/test_movement_patterns.py -q --tb=line"""

from __future__ import annotations

import pytest

from app.domain import movement_patterns as mp


def test_taxonomia_tem_os_20_codigos_na_ordem():
    assert len(mp.MOVEMENT_PATTERNS) == 20
    assert mp.MOVEMENT_PATTERN_CODES[0] == "empurrar_horizontal"
    assert mp.MOVEMENT_PATTERN_CODES[-1] == "punho_antebraco"
    assert len(set(mp.MOVEMENT_PATTERN_CODES)) == 20
    assert len(set(mp.MOVEMENT_PATTERN_LABELS.values())) == 20
    assert all(code == code.strip().lower() for code in mp.MOVEMENT_PATTERN_CODES)
    assert mp.label("dobradica_quadril") == "Dobradiça de quadril"


@pytest.mark.parametrize("code", ["agachar", "tronco_core"])
def test_is_valid_aceita_codigo(code):
    assert mp.is_valid(code)


@pytest.mark.parametrize("code", [None, "", "Agachar", " agachar", "levantar", 5, {"a": 1}])
def test_is_valid_recusa_o_resto(code):
    assert not mp.is_valid(code)


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        ("agachar", "agachar"),
        ("  Puxar_Vertical ", "puxar_vertical"),
        ("", None),
        ("   ", None),
        (None, None),
        ("Agachar livre", None),
        (3, None),
        (["agachar"], None),
    ],
)
def test_normalize(valor, esperado):
    assert mp.normalize(valor) == esperado


def test_export_para_o_frontend():
    exportado = mp.export_for_frontend()
    assert exportado[0] == {"code": "empurrar_horizontal", "label": "Empurrar horizontal"}
    assert [item["code"] for item in exportado] == list(mp.MOVEMENT_PATTERN_CODES)


def test_rotulo_valido_e_codigo_do_rotulo():
    assert mp.is_valid_label("Empurrar horizontal")
    assert not mp.is_valid_label("empurrar horizontal")
    assert not mp.is_valid_label("empurrar_horizontal")
    assert not mp.is_valid_label(None)
    assert mp.code_for_label("Dobradiça de quadril") == "dobradica_quadril"
    assert mp.code_for_label("Levantar") is None
    assert all(mp.code_for_label(text) == code for code, text in mp.MOVEMENT_PATTERNS)


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        ("Empurrar horizontal", "Empurrar horizontal"),
        ("  empurrar HORIZONTAL ", "Empurrar horizontal"),
        ("puxar_vertical", "Puxar vertical"),
        (" Tronco_Core ", "Tronco / core"),
        ("Levantar", None),
        ("", None),
        (None, None),
        (7, None),
    ],
)
def test_normalize_movement_devolve_o_rotulo(valor, esperado):
    assert mp.normalize_movement(valor) == esperado
