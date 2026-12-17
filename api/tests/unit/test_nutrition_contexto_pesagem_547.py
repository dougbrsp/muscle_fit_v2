"""#547 adaptive-v5.2: contexto da pesagem (WLS) e incerteza pelo salto de kcal/kg. Huber/IRLS foi descartado.

Só dados sintéticos. O gerador é o do backtest da v6 (#547): peso real pelo balanço, água AR(1) e ruído de balança,
sem usar o próprio estimador. A referência "v5.1" é o mesmo motor sem contexto, que é exatamente o caminho da v5.1
para a base (o salto de kcal/kg só mexe na incerteza)."""

from __future__ import annotations

import random
import statistics
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Callable, Optional

import pytest

from app.domain.nutrition import adaptive_energy as ae
from app.domain.nutrition import weight_trend as wt
from app.domain.nutrition.dashboard import DayState
from app.domain.nutrition.energy_density import tissue_energy_density

D0 = date(2026, 1, 1)
DIAS = 90
MUDANCA = 60
TMB, MASSA_GORDA, ATIVAS, PESO0 = 1900.0, 20.0, 400.0, 88.0
RHO = tissue_energy_density(MASSA_GORDA)
RUIDO_KG, AGUA_PERSISTENCIA, AGUA_DP_KG = 0.25, 0.8, 0.3
SEMENTES = range(1, 9)
MANHA, NOITE = 7 * 60, 19 * 60


def _degrau(antes: float, depois: float) -> Callable[[int], float]:
    return lambda i: antes if i < MUDANCA else depois


def _agua(kg: float) -> Callable[[int], float]:
    return lambda i: kg if MUDANCA <= i < MUDANCA + 4 else 0.0


def _serie(
    gasto: Callable[[int], float], ingestao: Callable[[int], float], semente: int,
    agua: Callable[[int], float] = lambda i: 0.0, pesa: Callable[[int], bool] = lambda i: True,
    pos_treino: Callable[[int], bool] = lambda i: False, com_contexto: bool = True,
) -> list[ae.DayInput]:
    rng = random.Random(semente)
    peso, ar, saida = PESO0, 0.0, []
    choque = AGUA_DP_KG * (1.0 - AGUA_PERSISTENCIA**2) ** 0.5
    for i in range(DIAS):
        ar = AGUA_PERSISTENCIA * ar + rng.gauss(0.0, choque)
        lido = peso + ar + agua(i) + rng.gauss(0.0, RUIDO_KG)
        pesos = (round(lido, 2),) if pesa(i) else ()
        contexto = ((NOITE, wt.WEIGH_CONTEXT_POST_WORKOUT) if pos_treino(i) else (MANHA, None),)
        saida.append(ae.DayInput(
            day=D0 + timedelta(days=i), day_state=DayState.LOGGED, intake_kcal=ingestao(i), bmr_kcal=TMB,
            weights_kg=pesos, fat_mass_kg=MASSA_GORDA, active_kcal=ATIVAS, activity_confirmed=True,
            weigh_contexts=contexto if pesos and com_contexto else (),
        ))
        peso += (ingestao(i) - gasto(i)) / RHO
    return saida


def _v51(monkeypatch: pytest.MonkeyPatch, entradas: list[ae.DayInput]) -> list[ae.AdaptiveEnergyState]:
    """Mesmo motor sem contexto: a base da v5.1."""
    return ae.replay([replace(e, weigh_contexts=()) for e in entradas])


def _dias_ate_150(bases: list[Optional[float]], alvo: float) -> int:
    return next((d - MUDANCA for d in range(MUDANCA, DIAS) if all(abs(b - alvo) <= 150 for b in bases[d:])), 99)


def _deslocamento(estados: list[ae.AdaptiveEnergyState]) -> float:
    return max(abs(estados[i].base_kcal - estados[MUDANCA - 1].base_kcal) for i in range(MUDANCA, DIAS))


# ---------------------------------------------------------------- dono weight_trend


def _pontos(pesos: list[float], contextos: Optional[list] = None) -> list[wt.TrendPoint]:
    estado, pontos = wt.TrendState(), []
    for i, kg in enumerate(pesos):
        estado, ponto = wt.trend_step(estado, D0 + timedelta(days=i), (kg,), contextos[i] if contextos else ())
        pontos.append(ponto)
    return pontos


def _rampa(dias: int = 28, kg_dia: float = -0.05, semente: int = 7) -> list[float]:
    rng = random.Random(semente)
    return [90.0 + kg_dia * i + rng.gauss(0.0, 0.2) for i in range(dias)]


def _ols(pesos: list[float]) -> float:
    ts = range(len(pesos))
    mt, my = statistics.mean(ts), statistics.mean(pesos)
    return sum((t - mt) * (y - my) for t, y in zip(ts, pesos)) / sum((t - mt) ** 2 for t in ts)


def test_sem_contexto_a_inclinacao_e_o_ols_da_v51() -> None:
    pesos = [kg + (1.2 if 20 <= i < 23 else 0.0) for i, kg in enumerate(_rampa())]
    janela = wt.assess_window(_pontos(pesos), 60)
    assert janela.slope.slope_kg_per_day == wt.weight_trend(pesos).slope_kg_per_day
    assert janela.slope_se_kg_per_day == wt._slope_standard_error(
        [(float(i), kg) for i, kg in enumerate(pesos)], janela.slope.slope_kg_per_day
    )
    assert not hasattr(wt, "HUBER_TUNING")


def test_contexto_neutro_e_identico_ao_ols() -> None:
    """Todas as pesagens no mesmo horário e sem pós-treino: pesos 1, o caminho é o da v5.1 bit a bit."""
    pesos = _rampa()
    sem = wt.assess_window(_pontos(pesos), 60)
    manha = wt.assess_window(_pontos(pesos, [((MANHA, None),)] * len(pesos)), 60)
    assert manha == sem


def test_horario_na_virada_da_meia_noite_nao_e_fora_do_padrao() -> None:
    assert wt._clock_distance(23 * 60 + 50, 10) == 20
    pesos = _rampa()
    virada = [((23 * 60 + 50 if i % 2 else 10, None),) for i in range(len(pesos))]
    assert wt._context_priors(_pontos(pesos, virada)) == [1.0] * len(pesos)
    # Uma pesagem ao meio-dia numa janela de pesagens à meia-noite é fora do horário.
    virada[5] = ((12 * 60, None),)
    priors = wt._context_priors(_pontos(pesos, virada))
    assert priors[5] == 1.0 / wt.OFF_HOUR_VARIANCE_FACTOR
    assert priors[:5] + priors[6:] == [1.0] * (len(pesos) - 1)


def test_contexto_nulo_nao_muda_nada() -> None:
    pesos = [kg + (1.2 if 20 <= i < 23 else 0.0) for i, kg in enumerate(_rampa())]
    sem = wt.assess_window(_pontos(pesos), 60)
    nulo = wt.assess_window(_pontos(pesos, [((None, None),)] * len(pesos)), 60)
    assert nulo == sem


def test_pos_treino_e_fora_do_horario_pesam_menos() -> None:
    base = _rampa()
    pesos = [kg + (1.2 if 20 <= i < 23 else 0.0) for i, kg in enumerate(base)]
    manha = [((MANHA, None),)] * len(pesos)
    marcado = [((NOITE, wt.WEIGH_CONTEXT_POST_WORKOUT),) if 20 <= i < 23 else c for i, c in enumerate(manha)]
    sem = wt.assess_window(_pontos(pesos, manha), 60).slope.slope_kg_per_day
    com = wt.assess_window(_pontos(pesos, marcado), 60).slope.slope_kg_per_day
    assert abs(com - _ols(base)) < abs(sem - _ols(base))


def test_vocabulario_do_contexto_aceito_pela_api_e_o_que_o_estimador_pondera() -> None:
    """A API valida com `body_composition.WEIGH_CONTEXTS`; o estimador pondera `WEIGH_CONTEXT_POST_WORKOUT`: um só valor.
    (`diary.MealSlot.POST_WORKOUT` é o slot de refeição, outro vocabulário: não é contexto de pesagem.)"""
    from app import body_composition as bc

    assert bc.WEIGH_CONTEXTS == (wt.WEIGH_CONTEXT_POST_WORKOUT,)
    for valor in bc.WEIGH_CONTEXTS:
        bc._check_weigh_context(valor)  # não levanta
        pontos = _pontos([90.0] * 10, [((MANHA, None),)] * 9 + [((NOITE, valor),)])
        assert wt._context_priors(pontos)[-1] < 1.0  # o valor aceito pela API é ponderado


def test_evento_de_plano_com_contexto_marcado_difere_do_neutro_na_direcao_certa() -> None:
    """Ramo `_event_fit`: degrau de 1 kg no evento (dia 14) e água de 1,5 kg pós-treino nos dias 20 a 22."""
    verdade = -0.05
    pesos = [90.0 + verdade * i + (1.0 if i >= 14 else 0.0) + (1.5 if 20 <= i < 23 else 0.0) for i in range(35)]
    manha = [((MANHA, None),)] * len(pesos)
    marcado = [((NOITE, wt.WEIGH_CONTEXT_POST_WORKOUT),) if 20 <= i < 23 else c for i, c in enumerate(manha)]
    evento = (D0 + timedelta(days=14),)
    neutro = wt.assess_window(_pontos(pesos, manha), 60, evento, 2)
    com = wt.assess_window(_pontos(pesos, marcado), 60, evento, 2)
    assert wt.FLAG_WEIGHT_EVENT_STEP in neutro.flags
    assert com.slope.slope_kg_per_day != neutro.slope.slope_kg_per_day
    assert abs(com.slope.slope_kg_per_day - verdade) < abs(neutro.slope.slope_kg_per_day - verdade)


def test_linha_de_composicao_com_contexto_chega_ao_day_input(monkeypatch) -> None:
    """Fim a fim: linha de `body_composition` (measured_at + weigh_context) -> `load_user_inputs` -> `compute_history` ->
    `DayInput.weigh_contexts`, com cursor stub local."""
    from app import nutrition_energy_service as svc
    from app import nutrition_targets_service as tgt

    dia = D0 + timedelta(days=89)
    linhas = [{"local_date": dia, "measured_at": datetime(2026, 3, 31, 19, 30), "weigh_context": "post_workout",
               "weight_kg": 88.4, "body_fat_percent": None, "fat_free_mass_kg": None, "bmr_kcal": None},
              {"local_date": dia - timedelta(days=1), "measured_at": None, "weigh_context": None,
               "weight_kg": 88.0, "body_fat_percent": None, "fat_free_mass_kg": None, "bmr_kcal": None}]

    class Cur:
        sql = ""

        def execute(self, sql, params=None):
            self.sql = sql

        def fetchone(self):
            return {"sex": "male", "birth_date": date(1990, 1, 1), "height_cm": 180, "activity_level": None}

        def fetchall(self):
            return linhas if self.sql == tgt._COMPOSITION_SQL else []

    monkeypatch.setattr(tgt, "has_body_measurements_table", lambda cur: False)
    monkeypatch.setattr(tgt, "_load_energy", lambda *a, **k: {})
    entradas = tgt.load_user_inputs(Cur(), 1, dia, dia, dia)
    capturado = []
    monkeypatch.setattr(svc.adaptive_mod, "replay", lambda e: capturado.extend(e) or [])
    svc.compute_history(svc.ShadowRows(), entradas.series, dia, "UTC")
    por_dia = {e.day: e for e in capturado}
    assert por_dia[dia].weigh_contexts == ((19 * 60 + 30, "post_workout"),)
    assert por_dia[dia - timedelta(days=1)].weigh_contexts == ((None, None),)


# ---------------------------------------------------------------- aceitação nos sintéticos (motor inteiro)


@pytest.mark.parametrize("gasto,ingestao", [
    (_degrau(2800, 3100), lambda i: 2500),
    (_degrau(2800, 2500), lambda i: 2500),
    (_degrau(3000, 2650), _degrau(2600, 2650)),  # platô após perda
], ids=["degrau_+300", "degrau_-300", "plato_apos_perda"])
def test_mudanca_real_nao_atrasa_mais_de_3_dias(monkeypatch, gasto, ingestao) -> None:
    alvo = gasto(DIAS - 1)
    v52, v51 = [], []
    for s in SEMENTES:
        entradas = _serie(gasto, ingestao, s)
        v52.append(_dias_ate_150([e.base_kcal for e in ae.replay(entradas)], alvo))
        v51.append(_dias_ate_150([e.base_kcal for e in _v51(monkeypatch, entradas)], alvo))
    assert statistics.median(v52) <= statistics.median(v51) + 3


@pytest.mark.parametrize("kg", [1.5, -1.5], ids=["agua_+1,5_pos_treino", "agua_-1,5_pos_treino"])
def test_agua_pos_treino_de_4_dias_desloca_menos_que_a_v51(monkeypatch, kg) -> None:
    v52, v51 = [], []
    for s in SEMENTES:
        entradas = _serie(lambda i: 2800, lambda i: 2800, s, agua=_agua(kg),
                          pos_treino=lambda i: MUDANCA <= i < MUDANCA + 4)
        v52.append(_deslocamento(ae.replay(entradas)))
        v51.append(_deslocamento(_v51(monkeypatch, entradas)))
    assert statistics.mean(v52) < statistics.mean(v51)


@pytest.mark.parametrize("pesa", [lambda i: True, lambda i: not MUDANCA <= i < MUDANCA + 8], ids=["nulo", "buraco_8d"])
def test_nulo_e_buraco_sem_piora(monkeypatch, pesa) -> None:
    v52, v51 = [], []
    for s in SEMENTES:
        entradas = _serie(lambda i: 2800, lambda i: 2500, s, pesa=pesa)
        v52.append(statistics.mean(abs(e.base_kcal - 2800) for e in ae.replay(entradas)[MUDANCA:]))
        v51.append(statistics.mean(abs(e.base_kcal - 2800) for e in _v51(monkeypatch, entradas)[MUDANCA:]))
    assert statistics.mean(v52) <= statistics.mean(v51) * 1.05


def test_salto_de_kcal_por_kg_so_alarga_a_incerteza(monkeypatch) -> None:
    # O degrau sintético de 300 kcal anda ~1 kcal/kg por semana, abaixo do limiar de produção: o limiar baixa aqui
    # só para exercitar o mecanismo.
    entradas = _serie(_degrau(2800, 3100), lambda i: 2500, 1)
    with monkeypatch.context() as m:
        m.setattr(ae, "KCAL_PER_KG_JUMP_THRESHOLD", 0.5)
        com = ae.replay(entradas)
    with monkeypatch.context() as m:
        m.setattr(ae, "KCAL_PER_KG_JUMP_THRESHOLD", float("inf"))
        sem = ae.replay(entradas)
    assert [e.base_kcal for e in com] == [e.base_kcal for e in sem]
    assert [e.flags for e in com] == [e.flags for e in sem]
    pares = [(a.observed_uncertainty_kcal, b.observed_uncertainty_kcal) for a, b in zip(com, sem)
             if a.observed_uncertainty_kcal is not None]
    assert all(a >= b for a, b in pares)
    assert any(a > b for a, b in pares)


def test_sem_contexto_a_base_e_identica_a_da_v51(monkeypatch) -> None:
    entradas = _serie(_degrau(2800, 3100), lambda i: 2500, 3)
    neutro = ae.replay(entradas)  # todas de manhã, sem pós-treino: pesos 1
    assert [e.base_kcal for e in neutro] == [e.base_kcal for e in _v51(monkeypatch, entradas)]


def test_historico_de_kcal_por_kg_nao_e_publico() -> None:
    estado = ae.replay(_serie(lambda i: 2800, lambda i: 2500, 1))[-1]
    assert len(estado.kcal_per_kg_recent) == ae.KCAL_PER_KG_JUMP_DAYS
    assert "kcal_per_kg_recent" not in estado.to_dict()
    assert "kcal_per_kg_recent" not in estado.to_public_dict()


def test_versao() -> None:
    assert ae.ALGORITHM_VERSION == "adaptive-v5.2"
