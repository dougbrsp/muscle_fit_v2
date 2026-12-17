"""#552: o "puxar do Modelo" classifica cada dia da semana pelo tempo planejado contra a média da semana."""

from __future__ import annotations

import pytest

from app.domain.nutrition import carb_cycling as cc
from app.domain.nutrition import labels as lb
from app.domain.nutrition import plan as pl

H, N, L = cc.DayKind.HIGH, cc.DayKind.NORMAL, cc.DayKind.LOW


def test_sete_dias_iguais_e_semana_toda_zero_nao_ciclam():
    assert cc.day_kinds_from_planned_load([80.0] * 7) == (N,) * 7
    assert cc.day_kinds_from_planned_load([0.0] * 7) == (N,) * 7


@pytest.mark.parametrize("k", range(1, 7))
def test_k_dias_de_treino_iguais_e_descanso_dao_o_mesmo_da_regra_antiga(k):
    treino = [i < k for i in range(7)]
    carga = [75.0 if t else 0.0 for t in treino]
    assert cc.day_kinds_from_planned_load(carga) == cc.day_kinds_for_week(treino)


def test_borda_exata_da_tolerancia_e_normal_e_passar_dela_e_alto():
    tol = cc.TEMPLATE_CYCLE_TOLERANCE_SHARE
    # média 100: um dia em 100·(1+tol) e outro em 100·(1−tol) (o resto compensa e fica na média).
    na_borda = [100.0 * (1 + tol), 100.0 * (1 - tol), 100.0, 100.0, 100.0, 100.0, 100.0]
    assert cc.day_kinds_from_planned_load(na_borda) == (N,) * 7
    acima = [100.0 * (1 + tol) + 1.0, 100.0 * (1 - tol) - 1.0, 100.0, 100.0, 100.0, 100.0, 100.0]
    assert cc.day_kinds_from_planned_load(acima) == (H, L, N, N, N, N, N)


def test_minutos_de_um_modelo_real_marcam_ter_e_sab_altos_e_qua_e_dom_baixos():
    minutos = [87.3, 91.1, 50.0, 80.6, 85.4, 98.7, 70.0]  # segunda primeiro
    assert cc.day_kinds_from_planned_load(minutos) == (N, H, L, N, N, H, L)


def test_semana_sem_sete_dias_e_erro():
    with pytest.raises(ValueError, match=cc.LIMIT_WEEK_NOT_SEVEN_DAYS):
        cc.day_kinds_from_planned_load([60.0] * 6)


def test_proposta_do_modelo_soma_minutos_por_dia_e_descanso_conta_zero():
    # Dois slots na terça somam; o descanso com minutos (ex.: itens) não pesa.
    slots = [(1, True, 87.3), (2, True, 45.0), (2, True, 46.1), (3, True, 50.0), (4, True, 80.6),
             (5, True, 85.4), (6, True, 98.7), (7, True, 70.0), (7, False, 500.0)]
    proposta = pl.propose_cycle_from_template(slots)
    assert proposta is not None and proposta.cycles
    assert proposta.kinds == (N, H, L, N, N, H, L)
    assert pl.training_weekdays_from_template(slots) == tuple(range(7))


def test_modelo_com_sessoes_parecidas_explica_com_a_tolerancia_da_constante():
    proposta = pl.propose_cycle_from_template([(i, True, 60.0 + i) for i in range(1, 8)])
    assert proposta is not None and proposta.cycles is False
    rotulo = lb.limitation_label(pl.NOTE_TEMPLATE_NO_CYCLE)
    assert f"{cc.TEMPLATE_CYCLE_TOLERANCE_SHARE:.0%}" in rotulo
