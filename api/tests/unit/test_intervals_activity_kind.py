"""#591: `STEP_PATTERNS` mora no dono da classificação (`intervals_activity_kind`) e é subconjunto do cardio."""

from __future__ import annotations

import pytest

from app import intervals_activity_kind as kind
from app.domain.nutrition import neat

# Fixado antes da #591 (termos que já eram cardio): a classificação não pode mudar.
CARDIO_ANTES = (
    "virtualrun", "walk", "walking", "caminhada", "run", "running", "corrida", "ride", "virtualride", "bike", "biking",
    "cycling", "bicycle", "bicicleta", "indoorcycling", "spinning", "hike", "hiking", "trail", "treadmill", "elliptical",
    "cardio", "row", "rowing", "swim", "swimming",
)


def test_cardio_nao_perde_termo_e_so_ganha_equivalentes_pt():
    assert set(CARDIO_ANTES) <= set(kind.CARDIO_PATTERNS)
    assert set(kind.CARDIO_PATTERNS) - set(CARDIO_ANTES) == {"trilha", "esteira"}  # PT de trail/treadmill


@pytest.mark.parametrize("termo", CARDIO_ANTES)
def test_classificacao_dos_termos_antigos_continua_cardio(termo):
    assert kind.classify(termo) == kind.CARDIO


def test_forca_continua_vencendo_e_outras_nao_viram_cardio():
    assert kind.classify("WeightTraining", "Treino de força") == kind.STRENGTH
    assert kind.classify("Yoga") == kind.OTHER


def test_step_patterns_subconjunto_do_cardio_e_neat_consome():
    assert set(kind.STEP_PATTERNS) <= set(kind.CARDIO_PATTERNS)
    assert all(kind.classify(p) == kind.CARDIO for p in kind.STEP_PATTERNS)
    assert not hasattr(neat, "STEP_ACTIVITY_PATTERNS")
    assert neat.generates_steps("Hike") and neat.generates_steps(None, "Trilha") and not neat.generates_steps("Ride")
