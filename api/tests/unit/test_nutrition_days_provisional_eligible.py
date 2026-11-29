"""Dia do Diário (`nutrition_days.energy_detail`): `provisional_eligible` com a MESMA regra do bloco do dashboard
(`nutrition_energy_service.activity_day_public`, janela do dono `adaptive_energy.in_provisional_window`)."""

from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from app import nutrition_days as days_mod
from app.domain.nutrition import activity_energy as ae
from app.domain.nutrition import adaptive_energy as adaptive

HOJE = date(2026, 11, 28)


def _detalhe(monkeypatch, dia: date, confirmado: bool):
    atividade = ae.DayActivity(day=dia, confirmed=confirmado, active_kcal=300.0 if confirmado else None)
    monkeypatch.setattr(days_mod, "history_key_for_day", lambda *a, **k: None)
    monkeypatch.setattr(days_mod, "load_day_energy", lambda *a, **k: SimpleNamespace(activity=atividade, completeness_source=None))
    return days_mod.energy_detail(None, 2, dia, HOJE, {"inputs_json": {}}, SimpleNamespace(series=None))


@pytest.mark.parametrize("atras", range(adaptive.ACTIVITY_PROVISIONAL_MAX_AGE_DAYS + 1))
def test_pendente_dentro_da_janela_e_elegivel(monkeypatch, atras):
    assert _detalhe(monkeypatch, HOJE - timedelta(days=atras), False)["activities"]["provisional_eligible"] is True


def test_pendente_mais_velho_que_a_janela_nao_e_elegivel(monkeypatch):
    dia = HOJE - timedelta(days=adaptive.ACTIVITY_PROVISIONAL_MAX_AGE_DAYS + 1)
    assert _detalhe(monkeypatch, dia, False)["activities"]["provisional_eligible"] is False


def test_confirmado_nao_e_elegivel_e_o_resto_do_dia_fica_igual(monkeypatch):
    atividades = _detalhe(monkeypatch, HOJE, True)["activities"]
    assert atividades["provisional_eligible"] is False
    esperado = ae.DayActivity(day=HOJE, confirmed=True, active_kcal=300.0).to_dict()
    assert {k: v for k, v in atividades.items() if k != "provisional_eligible"} == esperado
