"""#538: curvas da projeção (plano e ritmo observado) em `phases.project_curves`."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.domain.nutrition import phases
from app.domain.nutrition.labels import limitation_items
from app.domain.nutrition.phases import GoalProjection, ProjectionStatus, project_curves, project_goal
from app.domain.nutrition.strategy import Strategy, StrategyParams

HOJE = date(2026, 12, 16)
RITMO = 0.005


def _cutting(**kw):
    return project_goal(
        StrategyParams.defaults_for(Strategy.CUTTING), 90.0, as_of=HOJE, weekly_rate_share=RITMO, **kw
    )


def test_ultimo_ponto_da_curva_do_plano_bate_com_project_goal():
    proj = _cutting(goal_weight_kg=80.0)
    plano = project_curves(proj, 90.0, None, HOJE)["plan"]
    assert plano["status"] == "projected" and plano["weeks"] == proj.weeks
    assert plano["eta_date"] == proj.eta_date.isoformat()
    pts = plano["points"]
    assert pts[0] == {"week": 0.0, "date": HOJE.isoformat(), "weight_kg": 90.0}
    assert pts[-1] == {"week": proj.weeks, "date": proj.eta_date.isoformat(), "weight_kg": 80.0}
    assert all(a["weight_kg"] > b["weight_kg"] for a, b in zip(pts, pts[1:]))
    assert pts[1]["weight_kg"] == pytest.approx(90.0 * (1 - RITMO), abs=0.01)


def test_meta_por_percentual_de_gordura_usa_o_peso_alvo():
    proj = project_goal(
        StrategyParams.defaults_for(Strategy.CUTTING), 90.0, goal_body_fat_percent=12.0, current_body_fat_percent=20.0,
        as_of=HOJE, weekly_rate_share=RITMO,
    )
    assert proj.status == ProjectionStatus.PROJECTED
    plano = project_curves(proj, 90.0, -0.4, HOJE)["plan"]
    assert plano["points"][-1]["weight_kg"] == proj.target_weight_kg
    assert plano["points"][-1]["date"] == proj.eta_date.isoformat()


def test_curva_observada_linear_chega_no_alvo():
    proj = _cutting(goal_weight_kg=80.0)
    obs = project_curves(proj, 90.0, -0.5, HOJE)["observed"]
    assert obs["status"] == "projected" and obs["weeks"] == pytest.approx(20.0) and obs["weekly_rate_kg"] == -0.5
    assert obs["eta_date"] == (HOJE + timedelta(days=140)).isoformat()
    assert [p["weight_kg"] for p in obs["points"][:3]] == [90.0, 89.5, 89.0]
    assert obs["points"][-1] == {"week": 20.0, "date": obs["eta_date"], "weight_kg": 80.0}
    assert len(obs["points"]) == 21


def test_curva_observada_com_semana_fracionaria_termina_no_alvo():
    obs = project_curves(_cutting(goal_weight_kg=80.0), 90.0, -0.3, HOJE)["observed"]
    assert obs["weeks"] == pytest.approx(10 / 0.3)
    assert obs["points"][-1]["weight_kg"] == 80.0 and obs["points"][-1]["week"] == obs["weeks"]
    assert obs["points"][-2]["week"] == 33.0


@pytest.mark.parametrize(
    ("ritmo", "motivo"),
    [
        (0.0, phases.REASON_CURVE_OBSERVED_RATE_ZERO),
        (0.4, phases.REASON_CURVE_OBSERVED_RATE_AWAY),  # sobe, alvo abaixo
        (None, phases.REASON_CURVE_OBSERVED_RATE_MISSING),
        (float("nan"), phases.REASON_CURVE_OBSERVED_RATE_MISSING),
        (-0.001, phases.REASON_BEYOND_HORIZON),  # 10 kg / 0,001 = 10.000 semanas, acima do teto
    ],
)
def test_observada_sem_convergencia_vem_vazia_com_motivo_rotulado(ritmo, motivo):
    curvas = project_curves(_cutting(goal_weight_kg=80.0), 90.0, ritmo, HOJE)
    obs = curvas["observed"]
    assert obs["status"] == "unavailable" and obs["points"] == [] and obs["weeks"] is None and obs["eta_date"] is None
    assert obs["reason"] == motivo
    assert limitation_items([motivo])[0]["label"] != motivo  # tem rótulo em labels.py
    assert curvas["plan"]["status"] == "projected"  # o plano não depende do ritmo real


def test_teto_de_semanas_no_plano_e_na_observada():
    # `project_goal` devolve este estado quando o prazo passa do teto (o ritmo por si só não o produz com o peso na faixa).
    proj = GoalProjection(
        status=ProjectionStatus.INSUFFICIENT_DATA, goal_kind=phases.GoalKind.WEIGHT, current=90.0, target=80.0,
        target_weight_kg=80.0, reasons=(phases.REASON_BEYOND_HORIZON,),
    )
    curvas = project_curves(proj, 90.0, -0.5, HOJE)
    assert curvas["plan"]["points"] == [] and curvas["plan"]["reason"] == phases.REASON_BEYOND_HORIZON
    assert curvas["observed"]["status"] == "projected"  # o ritmo real cabe no teto
    dentro = project_curves(_cutting(goal_weight_kg=80.0), 90.0, -10.0 / (phases.PROJECTION_MAX_WEEKS - 0.5), HOJE)["observed"]
    assert dentro["status"] == "projected" and len(dentro["points"]) == int(phases.PROJECTION_MAX_WEEKS) + 1
    fora = project_curves(_cutting(goal_weight_kg=80.0), 90.0, -10.0 / (phases.PROJECTION_MAX_WEEKS + 0.5), HOJE)["observed"]
    assert fora["status"] != "projected" and fora["points"] == []


def test_alvo_ja_atingido():
    proj = _cutting(goal_weight_kg=90.05)
    assert proj.status == ProjectionStatus.GOAL_REACHED
    curvas = project_curves(proj, 90.0, -0.4, HOJE)
    for c in curvas.values():
        assert c["status"] == "goal_reached" and c["weeks"] == 0.0 and c["eta_date"] == HOJE.isoformat()
        assert c["points"] == [{"week": 0.0, "date": HOJE.isoformat(), "weight_kg": 90.0}]


def test_sentido_oposto_da_estrategia_nao_quebra():
    proj = project_goal(StrategyParams.defaults_for(Strategy.CUTTING), 90.0, goal_weight_kg=100.0, as_of=HOJE, weekly_rate_share=RITMO)
    assert proj.status == ProjectionStatus.INCOHERENT
    curvas = project_curves(proj, 90.0, 0.3, HOJE)
    assert curvas["plan"]["points"] == [] and curvas["plan"]["reason"] == phases.REASON_TARGET_AGAINST_STRATEGY
    assert curvas["observed"]["status"] == "projected"  # o ritmo real sobe rumo ao alvo de cima


def test_sem_alvo_ou_sem_peso_nada_quebra():
    sem_alvo = project_goal(StrategyParams.defaults_for(Strategy.CUTTING), 90.0, as_of=HOJE)
    for c in project_curves(sem_alvo, 90.0, -0.4, HOJE).values():
        assert c["status"] == "unavailable" and c["points"] == [] and c["weeks"] is None and c["reason"]
    sem_peso = GoalProjection(status=ProjectionStatus.INSUFFICIENT_DATA, goal_kind=None)
    c = project_curves(sem_peso, None, -0.4, HOJE)
    assert c["plan"]["reason"] == phases.REASON_MISSING_WEIGHT and c["observed"]["points"] == []
    assert limitation_items([c["plan"]["reason"]])[0]["label"] != c["plan"]["reason"]


@pytest.mark.parametrize("tendencia", [None, 79.0])  # 79,0 já passou do peso-alvo (~79,9 kg)
def test_meta_de_gordura_a_um_decimo_nao_vira_curva_alcancada(tendencia):
    proj = project_goal(
        StrategyParams.defaults_for(Strategy.CUTTING), 80.0, goal_body_fat_percent=15.0, current_body_fat_percent=15.1,
        as_of=HOJE, weekly_rate_share=RITMO, trend_weight_kg=tendencia,
    )
    assert proj.status == ProjectionStatus.PROJECTED and proj.weeks < 1
    curvas = project_curves(proj, tendencia or 80.0, -0.4, HOJE)
    plano, observada = curvas["plan"], curvas["observed"]
    assert plano["status"] == "projected" and plano["eta_date"] == proj.eta_date.isoformat()
    assert plano["points"][0]["weight_kg"] == (tendencia or 80.0)
    assert plano["points"][-1]["weight_kg"] == pytest.approx(proj.target_weight_kg, abs=0.01)
    if tendencia is None:
        assert observada["status"] == "projected" and observada["points"][-1]["weight_kg"] == pytest.approx(
            proj.target_weight_kg, abs=0.01
        )
    else:
        assert observada["status"] == "unavailable" and observada["reason"] == phases.REASON_TREND_PAST_TARGET_WEIGHT
        assert limitation_items([observada["reason"]])[0]["label"] != observada["reason"]
