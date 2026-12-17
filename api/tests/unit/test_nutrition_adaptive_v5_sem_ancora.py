"""adaptive-v5.1 (#547): a fórmula é só a partida; depois da evidência a mistura não recua e a base não volta à fórmula."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest

from tests.unit.test_nutrition_adaptive_energy import _entradas

from app.domain.nutrition import adaptive_energy as ae


def _lerp(e: ae.AdaptiveEnergyState) -> float:
    return e.bootstrap_mean_kcal + (e.adaptive_kcal - e.bootstrap_mean_kcal) * e.mix_weight


def test_oscilacao_da_confianca_depois_da_evidencia_nao_move_a_base_para_a_formula():
    # Pesagens somem entre os dias 22 e 33: a confiança cai de 1,0 a 0,18 com a mistura ainda abaixo de 1.
    estados = ae.replay(_entradas(60, peso=lambda i: None if 22 <= i < 34 else 80.0))
    quedas = 0
    for a, b in zip(estados, estados[1:]):
        assert b.mix_weight >= a.mix_weight  # nunca recua
        assert b.mix_weight - a.mix_weight <= ae.MIX_WEIGHT_MAX_DAILY_STEP + 1e-9
        if a.mix_weight > 0 and b.confidence < a.confidence:
            quedas += 1
            # adaptativo 2400 e bootstrap 3024 constantes: a base não se aproxima do bootstrap.
            assert abs(b.base_kcal - b.bootstrap_mean_kcal) >= abs(a.base_kcal - a.bootstrap_mean_kcal) - 1e-6
        if b.adaptive_kcal is not None:
            assert b.base_kcal == pytest.approx(_lerp(b))
    assert quedas >= 5
    assert min(e.confidence for e in estados[30:]) < ae.MIX_EVIDENCE_MIN_CONFIDENCE
    assert estados[-1].mix_weight == 1.0 and estados[-1].base_kcal == pytest.approx(estados[-1].adaptive_kcal)


def test_sem_evidencia_a_base_fica_no_bootstrap(monkeypatch):
    # Antes do primeiro adaptativo válido, base = bootstrap médio.
    estados = ae.replay(_entradas(40))
    for e in estados:
        if e.adaptive_kcal is None:
            assert e.mix_weight == 0.0 and e.base_kcal == e.bootstrap_mean_kcal
    # Adaptativo válido, mas sem confiança suficiente (limiar inalcançável): a mistura não sai de 0.
    monkeypatch.setattr(ae, "MIX_EVIDENCE_MIN_CONFIDENCE", 1.01)
    estados = ae.replay(_entradas(40))
    assert any(e.adaptive_kcal is not None and not e.suspension_reasons for e in estados)
    assert all(e.mix_weight == 0.0 and e.base_kcal == e.bootstrap_mean_kcal for e in estados)


def test_suspensao_mantem_a_base_e_alarga_a_incerteza():
    entradas = _entradas(60)
    # 10 dias com 20.000 kcal: o observado fica implausível e a atualização é suspensa.
    entradas += [replace(e, day=e.day + timedelta(days=10), intake_kcal=20000.0) for e in entradas[-10:]]
    estados = ae.replay(entradas)
    suspensos = 0
    for a, b in zip(estados, estados[1:]):
        if not b.suspension_reasons or a.adaptive_kcal is None:
            continue
        suspensos += 1
        assert b.mix_weight == a.mix_weight and b.adaptive_kcal == a.adaptive_kcal
        if b.bootstrap_mean_kcal == a.bootstrap_mean_kcal:
            assert b.base_kcal == a.base_kcal
        idade = b.estimate_age_days
        assert idade > 0
        esperado2 = b.observed_uncertainty_base_kcal**2 + idade * ae.UNCERTAINTY_DRIFT_KCAL_PER_SQRT_DAY**2
        # v5.2: mais o excesso do salto de kcal/kg em 7 dias (a.kcal_per_kg_recent[0] = 7 dias antes de b).
        excesso = abs(b.base_kcal / b.trend.trend_kg - a.kcal_per_kg_recent[0]) - ae.KCAL_PER_KG_JUMP_THRESHOLD
        esperado = (esperado2 + (max(excesso, 0.0) * b.trend.trend_kg) ** 2) ** 0.5
        assert b.observed_uncertainty_kcal == pytest.approx(esperado)
        # O salto de kcal/kg só alarga; a exibida pode recuar quando ele passa (v5.2), nunca abaixo da parte da idade.
        assert b.observed_uncertainty_kcal >= esperado2**0.5
    assert suspensos > 0


def test_replay_deterministico_e_igual_ao_passo_a_passo():
    entradas = _entradas(70, peso=lambda i: None if 22 <= i < 34 else 80.0 - 0.02 * i)
    a, b = ae.replay(entradas), ae.replay(entradas)
    assert [e.to_dict() for e in a] == [e.to_dict() for e in b]
    estado = None
    for entrada, esperado in zip(entradas, a):
        estado = ae.step(estado, entrada)
        assert estado.to_dict() == esperado.to_dict()
        assert estado.mix_weight == esperado.mix_weight
    assert a[-1].algorithm_version == ae.ALGORITHM_VERSION == "adaptive-v5.2"


def test_diferenca_entre_janelas_alarga_a_incerteza():
    # Inclinação muda no meio da série: 28 e 42 dias discordam, e a diferença entra na incerteza (v5.1).
    estados = ae.replay(_entradas(70, peso=lambda i: 80.0 - 0.05 * i if i < 45 else 77.75 + 0.03 * (i - 45)))
    com_diferenca = 0
    for e in estados:
        q = dict(e.quality_inputs)
        dif, se = q.get("window_difference_kcal"), q.get("slope_se_kcal_per_day")
        if not e.suspension_reasons and dif and se is not None and e.observed_uncertainty_kcal is not None:
            com_diferenca += 1
            # incerteza = raiz(se² + intake_se² + dif²); intake_se não é exposto, então é piso em quadratura.
            assert e.observed_uncertainty_kcal >= (se**2 + dif**2) ** 0.5 - 1e-6
    assert com_diferenca > 0
