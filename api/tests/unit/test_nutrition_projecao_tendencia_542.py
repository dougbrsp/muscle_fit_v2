"""#542: partida pela tendência, ritmo do plano, avisos do ritmo real e meta média."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.domain.nutrition import labels
from app.domain.nutrition import phases as ph
from app.domain.nutrition.dashboard import average_target_kcal
from app.domain.nutrition.strategy import Strategy, StrategyParams

HOJE = date(2026, 12, 16)
RITMO = 0.005


def _proj(peso):
    return ph.project_goal(
        StrategyParams.defaults_for(Strategy.CUTTING), peso, goal_weight_kg=80.0, as_of=HOJE, weekly_rate_share=RITMO
    )


def test_partida_pela_tendencia_e_fallback_na_ultima_pesagem():
    assert ph.select_start_weight(89.5, 90.0) == (89.5, ph.START_SOURCE_TREND)
    assert ph.select_start_weight(None, 90.0) == (90.0, ph.START_SOURCE_LAST_WEIGHING)
    assert ph.select_start_weight(0, 90.0) == (90.0, ph.START_SOURCE_LAST_WEIGHING)
    assert ph.select_start_weight(None, None) == (None, None)


def test_card_e_curva_do_plano_batem_com_a_partida_pela_tendencia():
    proj = _proj(89.5)
    plano = ph.project_curves(proj, 89.5, None, HOJE)["plan"]
    assert plano["points"][0]["weight_kg"] == 89.5
    assert plano["weeks"] == proj.weeks and plano["eta_date"] == proj.eta_date.isoformat()
    assert proj.weeks < _proj(90.0).weeks  # partir da tendência encurta o caminho


def test_ritmo_do_plano_assinado_com_origem_rotulada():
    plano = ph.project_curves(_proj(90.0), 90.0, None, HOJE)["plan"]
    assert plano["weekly_rate_kg"] == pytest.approx(-0.45) and plano["weekly_rate_share"] == RITMO
    assert plano["source"] == {"kind": ph.CURVE_SOURCE_PLAN_RATE}
    assert labels.projection_plan_rate_label(RITMO) == "ritmo do plano: 0,5% do peso por semana"


def test_observada_traz_janela_e_avisos():
    obs = ph.project_curves(_proj(90.0), 90.0, -0.5, HOJE, 28, [ph.WARN_EXECUTION_DIVERGES])["observed"]
    assert obs["source"] == {"kind": ph.CURVE_SOURCE_PAST_WINDOW, "window_days": 28}
    assert obs["warnings"] == [ph.WARN_EXECUTION_DIVERGES]
    assert "28" in labels.projection_observed_source_label(ph.CURVE_SOURCE_PAST_WINDOW, 28)
    assert labels.limitation_items(obs["warnings"])[0]["label"] != ph.WARN_EXECUTION_DIVERGES


def _bloco(janela=28, eventos=(), media=2551.0, gasto=3000.0, inclinacao=-0.5, termos=True, available=True):
    estado = {
        "window_days": janela, "plan_events": [{"date": d.isoformat(), "kind": "x"} for d in eventos],
        "observed_tdee": gasto, "base_tdee": None, "weight_slope_kg_per_week": inclinacao,
        "observed_terms": {"intake_mean_kcal": media, "slope_kg_per_week": inclinacao} if termos else None,
    }
    return {"available": available, "state": estado}


def _dias(kcal, n=ph.RECENT_INTAKE_DAYS):
    """n dias fechados terminando ontem (hoje fica None, como `adaptive_intake_kcal`)."""
    dias = [HOJE - timedelta(days=i) for i in range(n, -1, -1)]
    return dias, [*kcal, None] if isinstance(kcal, list) else [kcal] * n + [None]


def test_aviso_de_plano_mudou_na_janela_da_inclinacao():
    dentro = _bloco(janela=28, eventos=[HOJE - timedelta(days=27)])
    fora = _bloco(janela=28, eventos=[HOJE - timedelta(days=28)])
    assert ph.execution_warnings(dentro, HOJE, [], []) == [ph.WARN_PLAN_CHANGED_IN_WINDOW]
    assert ph.execution_warnings(fora, HOJE, [], []) == []
    # mesma regra com outra janela: o evento de 20 dias atrás sai quando a janela encolhe para 14
    assert ph.execution_warnings(_bloco(janela=14, eventos=[HOJE - timedelta(days=20)]), HOJE, [], []) == []


def test_sem_bloco_disponivel_ou_sem_janela_nao_ha_aviso():
    ev = [HOJE - timedelta(days=1)]
    assert ph.execution_warnings(_bloco(eventos=ev, available=False), HOJE, [], []) == []
    assert ph.execution_warnings(_bloco(janela=0, eventos=ev), HOJE, [], []) == []
    assert ph.execution_warnings(None, HOJE, [], []) == []


def test_aviso_de_execucao_diverge_pelo_limiar_do_gasto():
    limiar = ph.EXECUTION_DIVERGENCE_SHARE * 3000.0
    assert ph.execution_warnings(_bloco(), HOJE, *_dias(2551.0 + limiar + 1)) == [ph.WARN_EXECUTION_DIVERGES]
    assert ph.execution_warnings(_bloco(), HOJE, *_dias(2551.0 + limiar - 1)) == []
    # gasto cai para base_tdee quando não há observado
    base = _bloco(); base["state"].update(observed_tdee=None, base_tdee=3000.0)
    assert ph.execution_warnings(base, HOJE, *_dias(2551.0 + limiar + 1)) == [ph.WARN_EXECUTION_DIVERGES]


def test_recentes_exigem_o_minimo_de_dias_com_dado_e_ignoram_hoje():
    alto = 2551.0 + 1000
    poucos = [None] * (ph.RECENT_INTAKE_DAYS - ph.MIN_RECENT_INTAKE_DAYS + 1) + [alto] * (ph.MIN_RECENT_INTAKE_DAYS - 1)
    assert ph.execution_warnings(_bloco(), HOJE, *_dias(poucos)) == []
    ok = [None] * (ph.RECENT_INTAKE_DAYS - ph.MIN_RECENT_INTAKE_DAYS) + [alto] * ph.MIN_RECENT_INTAKE_DAYS
    assert ph.execution_warnings(_bloco(), HOJE, *_dias(ok)) == [ph.WARN_EXECUTION_DIVERGES]
    dias, kcal = _dias(2551.0)
    kcal[-1] = 9999.0  # hoje (aberto) nunca entra
    assert ph.execution_warnings(_bloco(), HOJE, dias, kcal) == []


def _proj_gordura(trend):
    return ph.project_goal(
        StrategyParams.defaults_for(Strategy.CUTTING), 90.0, goal_body_fat_percent=12.0, current_body_fat_percent=20.0,
        as_of=HOJE, weekly_rate_share=RITMO, trend_weight_kg=trend,
    )


def test_meta_de_gordura_parte_da_tendencia_com_peso_alvo_da_ultima_pesagem():
    peso, origem = ph.select_start_weight(89.5, 90.0)
    assert (peso, origem) == (89.5, ph.START_SOURCE_TREND)
    com, sem = _proj_gordura(peso), _proj_gordura(None)
    assert com.target_weight_kg == sem.target_weight_kg and com.current == sem.current == 20.0
    assert com.weeks < sem.weeks and com.progress_percent == sem.progress_percent
    plano = ph.project_curves(com, peso, None, HOJE)["plan"]  # paridade card x curva
    assert plano["weeks"] == com.weeks and plano["eta_date"] == com.eta_date.isoformat()


def test_meta_de_gordura_sem_tendencia_parte_da_ultima_pesagem():
    assert ph.select_start_weight(None, 90.0) == (90.0, ph.START_SOURCE_LAST_WEIGHING)


def test_ritmo_real_vem_da_janela_do_adaptativo():
    assert ph.select_observed_rate(_bloco(janela=28, inclinacao=-0.4), -0.9, 30) == (-0.4, 28, ph.CURVE_SOURCE_PAST_WINDOW)
    sem_termos = _bloco(janela=21, inclinacao=-0.3, termos=False)  # cai na inclinação do mesmo estado
    assert ph.select_observed_rate(sem_termos, -0.9, 30) == (-0.3, 21, ph.CURVE_SOURCE_PAST_WINDOW)


@pytest.mark.parametrize("bloco", [None, _bloco(available=False), _bloco(janela=0), _bloco(inclinacao=None, termos=False)])
def test_ritmo_real_sem_adaptativo_cai_no_periodo_da_tela(bloco):
    assert ph.select_observed_rate(bloco, -0.9, 30) == (-0.9, 30, ph.CURVE_SOURCE_SCREEN_PERIOD)
    obs = ph.project_curves(_proj(90.0), 90.0, -0.9, HOJE, 30, [], ph.CURVE_SOURCE_SCREEN_PERIOD)["observed"]
    assert obs["source"] == {"kind": ph.CURVE_SOURCE_SCREEN_PERIOD, "window_days": 30}
    assert labels.projection_observed_source_label(ph.CURVE_SOURCE_SCREEN_PERIOD, 30) == "ritmo do período selecionado na tela"


def test_card_e_curva_do_plano_batem_em_semanas_e_eta_partindo_da_tendencia():
    peso, _ = ph.select_start_weight(89.5, 90.0)
    proj = _proj(peso)
    plano = ph.project_curves(proj, peso, None, HOJE)["plan"]
    assert plano["weeks"] == proj.weeks and plano["eta_date"] == proj.eta_date.isoformat()


def test_meta_media_da_semana():
    from app.domain.nutrition.macros import MacroTargets

    def alvo(kcal):
        return MacroTargets(kcal, 150.0, 200.0, 60.0, None, None, None, None)

    dias = [HOJE - timedelta(days=i) for i in (3, 2, 1, 0, -1)]  # o último é futuro e fica de fora
    r = average_target_kcal(dias, HOJE, [None, alvo(2000.0), alvo(3000.0), None, alvo(9000.0)])
    assert r["kcal"] == 2500.0 and r["days_with_target"] == 2
    assert average_target_kcal(dias[:1], HOJE, [None])["kcal"] is None


def _cruzou(strategy, atual, alvo, trend, ritmo):
    return ph.project_goal(
        StrategyParams.defaults_for(strategy), 90.0, goal_body_fat_percent=alvo, current_body_fat_percent=atual,
        as_of=HOJE, weekly_rate_share=ritmo, trend_weight_kg=trend, start_body_fat_percent=atual + (2.0 if alvo < atual else -2.0),
    )


@pytest.mark.parametrize(
    "strategy,atual,alvo,ritmo,sinal",
    [(Strategy.CUTTING, 20.0, 12.0, RITMO, -1), (Strategy.BULKING, 12.0, 20.0, 0.0025, 1)],
)
def test_tendencia_alem_do_peso_alvo_zera_prazo_e_mantem_sinal_da_estrategia(strategy, atual, alvo, ritmo, sinal):
    base = _cruzou(strategy, atual, alvo, None, ritmo)
    trend = base.target_weight_kg + sinal * 0.5  # além do peso-alvo no sentido da estratégia
    proj = _cruzou(strategy, atual, alvo, trend, ritmo)
    assert proj.status == ph.ProjectionStatus.PROJECTED and proj.weeks == 0.0 and proj.eta_date == HOJE
    assert proj.current == atual and proj.target == alvo and proj.progress_percent < 100
    assert ph.REASON_TREND_PAST_TARGET_WEIGHT in proj.reasons
    curvas = ph.project_curves(proj, trend, -sinal * 0.3, HOJE)
    plano, obs = curvas["plan"], curvas["observed"]
    assert plano["status"] == ph.CURVE_STATUS_PROJECTED and plano["weekly_rate_kg"] * sinal > 0
    assert [p["weight_kg"] for p in plano["points"]] == pytest.approx([trend, base.target_weight_kg], abs=0.01)
    assert obs["status"] == ph.CURVE_STATUS_UNAVAILABLE and obs["reason"] == ph.REASON_TREND_PAST_TARGET_WEIGHT


def test_tendencia_no_lado_de_ca_do_alvo_nao_marca_cruzou():
    proj = _cruzou(Strategy.CUTTING, 20.0, 12.0, 89.5, RITMO)
    assert proj.weeks > 0 and ph.REASON_TREND_PAST_TARGET_WEIGHT not in proj.reasons
