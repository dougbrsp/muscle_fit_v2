"""#684: `secondary_muscles` da ficha sai da participacao muscular.

Rodar: cd api && python -m pytest tests/unit/test_ficha_secundarios_684.py
"""

from __future__ import annotations

import logging
from contextlib import contextmanager
from unittest.mock import MagicMock

import pytest

from app import services
from app.intelligence import muscle_contribution_resolver as resolver
from app.intelligence.volume_service import VolumeService


def _c(name, role, weight, group_id=1):
    return {"muscle_group_id": group_id, "muscle_group_name": name, "role": role, "stimulus_weight": weight}


PUXADA = [
    _c("Bíceps", "SECONDARY", 0.4),
    _c("Costas", "PRIMARY", 1.0),
    _c("Antebraço", "STABILIZER", 0.9),
    _c("Glúteos", "SECONDARY", 0.7),
    _c("Ombros", "SINERGISTA", 0.2),  # papel fora dos três: secundário, como na tabela
    _c("Costas", "SECONDARY", 0.3),  # o principal nunca entra
]
OUTROS = [_c("Outros", "PRIMARY", 1.0, group_id=None)]


def _names(contributions, primary="Costas", stored=None):
    return resolver.secondary_muscle_names(contributions, primary_group=primary, stored_secondary=stored)


def test_ordem_por_peso_sem_principal_nem_estabilizador():
    assert _names(PUXADA, stored="Antigo") == ["Glúteos", "Bíceps", "Ombros"]
    # o PRIMARY da participação também fica fora quando a ficha grava outro texto
    assert "Costas" not in _names(PUXADA, primary="Dorsal")
    assert _names(PUXADA, primary="Bíceps") == ["Glúteos", "Ombros"]


def test_participacao_sem_secundario_nao_volta_ao_campo_gravado():
    assert _names([_c("Costas", "PRIMARY", 1.0)], stored="Antigo") == []


@pytest.mark.parametrize("contributions", [OUTROS, []])
def test_sem_participacao_usa_o_campo_gravado_se_houver(contributions):
    assert _names(contributions, stored="Antigo") == ["Antigo"]
    assert _names(contributions, stored=None) == []
    assert _names(contributions, stored="Costas") == []


def test_mesma_classificacao_e_ordem_da_tabela(monkeypatch):
    monkeypatch.setattr(resolver, "_resolve_muscle_contributions_for_mappings", lambda ids: {7: PUXADA})
    row = VolumeService().get_muscle_activation_breakdown_by_exercise(
        [{"mapping_id": 7, "sets_count": 2}], catalog=object()
    )[0]
    table = [item["muscle_group_name"] for item in row["secondary"]]
    assert [name for name in table if name != "Costas"] == _names(PUXADA)
    assert [item["muscle_group_name"] for item in row["stabilizer"]] == ["Antebraço"]


def _attach(monkeypatch, resolve):
    monkeypatch.setattr(resolver, "resolve_muscle_contributions_with_cursor", resolve)
    exercises = [
        {"muscle_primary": "Costas", "muscle_secondary": None},
        {"muscle_primary": "Peitoral", "muscle_secondary": "Tríceps"},
        {"muscle_primary": "Costas", "muscle_secondary": None},
    ]
    services._attach_secondary_muscles(object(), exercises, [7, None, 7], plan_id=1)
    return [ex["secondary_muscles"] for ex in exercises]


def test_uma_leitura_por_ficha(monkeypatch):
    calls = []

    def resolve(cursor, ids):
        calls.append(ids)
        return {7: PUXADA}

    lista = ["Glúteos", "Bíceps", "Ombros"]
    assert _attach(monkeypatch, resolve) == [lista, ["Tríceps"], lista]
    assert calls == [{7, None}]  # o resolver descarta o None


def test_falha_na_leitura_nao_derruba_a_ficha(monkeypatch, caplog):
    def resolve(cursor, ids):
        raise RuntimeError("boom")

    with caplog.at_level(logging.WARNING):
        assert _attach(monkeypatch, resolve) == [[], ["Tríceps"], []]
    assert "participacao muscular" in caplog.text


def test_get_workout_plan_resolve_pelo_id_canonico_uma_vez(monkeypatch):
    calls = []

    def resolve(cursor, ids):
        calls.append(ids)
        return {42: PUXADA}

    conn = MagicMock()
    cur = conn.cursor.return_value.__enter__.return_value
    cur.fetchone.return_value = {"id": 1, "status": "planned"}
    cur.fetchall.return_value = [
        {"mapping_id": 900, "card_exercise_id": 42, "muscle_primary": "Costas", "muscle_secondary": None}
    ]

    @contextmanager
    def fake_transaction():
        yield conn

    monkeypatch.setattr(services, "transaction", fake_transaction)
    monkeypatch.setattr(services, "_expose_frozen_prescriptions", lambda *args, **kwargs: None)
    monkeypatch.setattr(resolver, "resolve_muscle_contributions_with_cursor", resolve)

    exercise = services.get_workout_plan(1, user_id=1)["exercises"][0]
    assert calls == [{42}]
    assert exercise["secondary_muscles"] == ["Glúteos", "Bíceps", "Ombros"]
    assert exercise["muscle_secondary"] is None and "card_exercise_id" not in exercise
