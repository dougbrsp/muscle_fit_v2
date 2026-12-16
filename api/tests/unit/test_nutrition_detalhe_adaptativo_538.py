"""#538: termos do gasto observado no estado público do adaptativo (observado = ingestão − inclinação × densidade)."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import timedelta

import pytest

from app.domain.nutrition import adaptive_energy as ae
from app.domain.nutrition.energy_density import tissue_energy_density
from tests.unit.test_nutrition_adaptive_energy import FAT, _entradas, _final


def _coerente(publico: dict) -> None:
    t = publico["observed_terms"]
    assert t is not None
    assert publico["observed_tdee"] == pytest.approx(t["intake_mean_kcal"] - t["slope_term_kcal"], abs=1.01)
    # A inclinação exibida × densidade fecha com o termo guardado (tolerância do arredondamento da inclinação).
    assert t["slope_kg_per_day"] * t["energy_density_kcal_per_kg"] == pytest.approx(t["slope_term_kcal"], abs=0.5 * 10 ** -ae.SLOPE_KG_PER_DAY_PUBLIC_DECIMALS * t["energy_density_kcal_per_kg"] + 1.0)
    assert t["slope_kg_per_week"] == pytest.approx(t["slope_kg_per_day"] * ae.DAYS_PER_WEEK, abs=0.01)


def test_termos_batem_com_o_observado_e_a_densidade_do_dono():
    estado = _final(_entradas(40, intake=2200.0, peso=lambda i: 90.0 - 0.03 * i))
    publico = estado.to_public_dict()
    json.dumps(publico, allow_nan=False)
    t = publico["observed_terms"]
    assert t["intake_mean_kcal"] == 2200.0
    assert t["intake_days"] == estado.intake_coverage.complete
    assert t["energy_density_kcal_per_kg"] == round(tissue_energy_density(FAT), ae.ROUNDING_DIGITS_PUBLIC)
    assert t["slope_term_kcal"] < 0  # perdendo peso: o termo é negativo e o gasto passa da ingestão
    _coerente(publico)
    # to_dict (não público) também fecha sem arredondar.
    bruto = estado.to_dict()["observed_terms"]
    assert bruto["intake_mean_kcal"] - bruto["slope_term_kcal"] == pytest.approx(estado.observed_kcal)


def test_sem_observado_valido_nao_ha_termos():
    estado = _final(_entradas(10))
    assert estado.observed_kcal is None
    assert estado.to_public_dict()["observed_terms"] is None


def test_suspensao_repete_os_termos_do_ultimo_observado_valido():
    entradas = _entradas(40, intake=2200.0, peso=lambda i: 90.0 - 0.03 * i)
    entradas += [replace(e, day=e.day + timedelta(days=40), intake_kcal=20000.0) for e in entradas[-30:]]
    valido, suspensos = None, 0
    for e in ae.replay(entradas):
        if not e.suspension_reasons and e.observed_terms is not None:
            valido = e
        elif valido is not None and e.suspension_reasons:
            suspensos += 1
            assert e.observed_terms == valido.observed_terms
            _coerente(e.to_public_dict())
    assert suspensos > 0
