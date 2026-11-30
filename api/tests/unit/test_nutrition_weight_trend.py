"""Peso de tendência (EMA, outliers, aquecimento, suficiência). Spec §8 e §21."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.domain.nutrition import weight_trend as wt

D0 = date(2026, 1, 1)


def _dia(i: int) -> date:
    return D0 + timedelta(days=i)


def _rampa(n: int, kg_por_dia: float, inicio: float = 90.0):
    return [(_dia(i), inicio + kg_por_dia * i) for i in range(n)]


def test_alpha_derivado_da_meia_vida():
    assert wt.WEIGHT_ALPHA == pytest.approx(0.0943, abs=1e-4)
    # Depois de uma meia-vida, metade da distância até o novo patamar foi percorrida.
    estado = wt.TrendState()
    estado, _ = wt.trend_step(estado, _dia(0), [80.0])
    for i in range(1, 1 + int(wt.WEIGHT_HALF_LIFE_DAYS)):
        estado, _ = wt.trend_step(estado, _dia(i), [82.0])
    assert estado.trend_kg == pytest.approx(81.0, abs=1e-6)


def test_primeira_pesagem_semeia_a_tendencia():
    estado, ponto = wt.trend_step(wt.TrendState(), _dia(0), [80.0])
    assert estado.trend_kg == 80.0 and estado.first_day == _dia(0)
    assert ponto.measured_kg == 80.0 and ponto.used


def test_peso_ausente_carrega_tendencia_sem_pesagem_ficticia():
    estado, _ = wt.trend_step(wt.TrendState(), _dia(0), [80.0])
    estado, ponto = wt.trend_step(estado, _dia(1), [])
    assert ponto.measured_kg is None and ponto.trend_kg == 80.0 and not ponto.used
    assert estado.trend_kg == 80.0


def test_sem_nenhuma_pesagem_nao_ha_tendencia():
    serie = wt.weight_trend_series([], _dia(30))
    assert all(p.trend_kg is None for p in serie.points)
    assert serie.window.slope_kg_per_day is None
    assert not serie.window.sufficient
    assert wt.FLAG_WEIGHT_MISSING in serie.window.flags
    assert serie.window.history_days == 0


def test_varias_pesagens_no_dia_valem_a_media():
    _, ponto = wt.trend_step(wt.TrendState(), _dia(0), [80.0, 82.0])
    assert ponto.measured_kg == 81.0


def test_valores_impossiveis_sao_ignorados_e_contados():
    estado, ponto = wt.trend_step(wt.TrendState(), _dia(0), [0, -5, "x", None, 10.0, 500.0, True, 80.0])
    assert ponto.measured_kg == 80.0
    assert ponto.invalid_readings == 7
    assert estado.trend_kg == 80.0
    estado, ponto = wt.trend_step(wt.TrendState(), _dia(0), [0.0])
    assert ponto.measured_kg is None and estado.trend_kg is None


def test_outlier_e_sinalizado_e_nao_move_a_tendencia():
    estado, _ = wt.trend_step(wt.TrendState(), _dia(0), [80.0])
    estado, ponto = wt.trend_step(estado, _dia(1), [80.0 + wt.OUTLIER_DEVIATION_KG + 1.0])
    assert ponto.outlier and not ponto.used and not ponto.level_shift
    assert estado.trend_kg == 80.0 and estado.outlier_streak == 1


def test_outlier_persistente_vira_mudanca_de_patamar():
    estado, _ = wt.trend_step(wt.TrendState(), _dia(0), [80.0])
    novo = 90.0
    pontos = []
    for i in range(1, wt.OUTLIER_ACCEPT_STREAK + 1):
        estado, ponto = wt.trend_step(estado, _dia(i), [novo])
        pontos.append(ponto)
    assert [p.outlier for p in pontos] == [True] * (wt.OUTLIER_ACCEPT_STREAK - 1) + [False]
    assert pontos[-1].level_shift and estado.trend_kg == novo and estado.outlier_streak == 0


def test_pesagem_normal_zera_a_sequencia_de_outliers():
    estado, _ = wt.trend_step(wt.TrendState(), _dia(0), [80.0])
    estado, _ = wt.trend_step(estado, _dia(1), [90.0])
    assert estado.outlier_streak == 1
    estado, _ = wt.trend_step(estado, _dia(2), [80.5])
    assert estado.outlier_streak == 0


@pytest.mark.parametrize("kg_por_dia", [-0.06, 0.04])
def test_inclinacao_de_perda_e_ganho_tem_o_sinal_certo(kg_por_dia):
    serie = wt.weight_trend_series(_rampa(80, kg_por_dia), _dia(79))
    inclinacao = serie.window.slope_kg_per_day
    assert inclinacao is not None
    assert inclinacao == pytest.approx(kg_por_dia, rel=0.02)


def test_inclinacao_nao_depende_do_aquecimento_da_ema():
    # adaptive-v3: a inclinação sai das pesagens (OLS), não da EMA; com ou sem histórico anterior, a rampa exata.
    # (Até a v2 a EMA sem aquecimento subestimava a inclinação; este teste afirmava essa diferença.)
    leituras = _rampa(60, -0.06)
    fim = _dia(59)
    com_historico = wt.weight_trend_series(leituras, fim).window.slope_kg_per_day
    so_janela = wt.weight_trend_series(leituras[-wt.TREND_WINDOW_DAYS :], fim).window.slope_kg_per_day
    assert com_historico == pytest.approx(-0.06, abs=1e-9)
    assert so_janela == pytest.approx(-0.06, abs=1e-9)


def test_inclinacao_correta_com_pesagens_irregulares_e_lacuna():
    # Pesagens em dias irregulares e uma lacuna de 8 dias: a regressão usa as datas reais, sem pontos carregados.
    dias = [0, 1, 3, 4, 5, 14, 15, 17, 20, 21, 24, 26, 27]
    fim = _dia(27)
    leituras = [(_dia(i), 90.0 - 0.05 * i) for i in dias]
    janela = wt.weight_trend_series(leituras, fim).window
    assert janela.slope_kg_per_day == pytest.approx(-0.05, abs=1e-9)
    assert janela.max_gap_days == 8  # dias 6 a 13
    assert janela.slope_se_kg_per_day == pytest.approx(0.0, abs=1e-9)  # pontos exatos na reta


def test_serie_devolve_exatamente_a_janela_e_ignora_futuro():
    leituras = _rampa(40, 0.0, 80.0) + [(_dia(50), 99.0)]
    serie = wt.weight_trend_series(leituras, _dia(39))
    assert len(serie.points) == wt.TREND_WINDOW_DAYS
    assert serie.points[-1].day == _dia(39) and serie.points[0].day == _dia(39 - (wt.TREND_WINDOW_DAYS - 1))
    assert serie.state.trend_kg == 80.0


def test_janela_comeca_antes_da_primeira_pesagem_sem_tendencia():
    serie = wt.weight_trend_series(_rampa(5, 0.0, 80.0), _dia(10))
    assert serie.points[0].trend_kg is None
    assert serie.points[-1].trend_kg == 80.0
    assert serie.window.history_days == 11


def test_suficiencia_historico_e_pesagens_por_semana():
    curto = wt.weight_trend_series(_rampa(10, -0.05), _dia(9)).window
    assert not curto.sufficient and wt.FLAG_WEIGHT_HISTORY_SHORT in curto.flags

    diario = wt.weight_trend_series(_rampa(40, -0.05), _dia(39)).window
    assert diario.sufficient and diario.history_days == 40
    assert diario.weighins_per_week == pytest.approx(wt.DAYS_PER_WEEK)
    assert wt.FLAG_WEIGHINS_BELOW_RECOMMENDED not in diario.flags

    ideal_apenas = wt.weight_trend_series(_rampa(14, -0.05), _dia(13)).window
    assert wt.FLAG_WEIGHT_HISTORY_BELOW_IDEAL in ideal_apenas.flags

    # 3 pesagens por semana: acima do mínimo duro, abaixo do recomendado.
    tres = [(d, kg) for d, kg in _rampa(42, -0.05) if (d - D0).days % 7 in (0, 2, 4)]
    janela = wt.weight_trend_series(tres, _dia(41)).window
    assert janela.sufficient and wt.FLAG_WEIGHINS_BELOW_RECOMMENDED in janela.flags

    # 1 pesagem por semana: abaixo do mínimo duro.
    uma = [(d, kg) for d, kg in _rampa(42, -0.05) if (d - D0).days % 7 == 0]
    janela = wt.weight_trend_series(uma, _dia(41)).window
    assert not janela.sufficient and wt.FLAG_WEIGHINS_BELOW_MIN in janela.flags


def test_outlier_aparece_nas_flags_da_janela():
    leituras = _rampa(30, 0.0, 80.0) + [(_dia(30), 95.0)]
    janela = wt.weight_trend_series(leituras, _dia(30)).window
    assert wt.FLAG_WEIGHT_OUTLIER in janela.flags


def test_to_dict_serializavel():
    import json

    serie = wt.weight_trend_series(_rampa(30, -0.05), _dia(29))
    json.dumps(serie.to_dict())
    # v3: aditivo (erro-padrão da inclinação e maior lacuna); as chaves da v2 seguem.
    assert set(serie.window.to_dict()) == {
        "slope", "weighin_days", "weighins_per_week", "history_days", "flags", "sufficient",
        "slope_se_kg_per_day", "max_gap_days",
    }


def test_mudanca_de_patamar_nao_vira_inclinacao():
    leituras = _rampa(40, 0.0, 80.0) + [(_dia(i), 90.0) for i in range(40, 52)]
    janela = wt.weight_trend_series(leituras, _dia(51)).window
    assert wt.FLAG_WEIGHT_LEVEL_SHIFT in janela.flags
    assert janela.slope_kg_per_day == pytest.approx(0.0, abs=1e-9)


def test_pouco_tempo_depois_da_mudanca_de_patamar_a_inclinacao_fica_indisponivel():
    leituras = _rampa(40, 0.0, 80.0) + [(_dia(i), 90.0) for i in range(40, 44)]
    janela = wt.weight_trend_series(leituras, _dia(43)).window
    assert janela.slope_kg_per_day is None and not janela.sufficient


# --- Degrau persistente abaixo do outlier: limitação conhecida (#385 L92) ---------------------------------------------

_RUIDO = (0.5, -0.5, 0.2, -0.3, 0.4, -0.1, -0.4, 0.3, -0.2, 0.1, 0.5, -0.5, 0.0, 0.3, -0.3, 0.2, -0.4, 0.4, -0.1, 0.1,
          -0.5, 0.5, 0.2, -0.2, 0.3, -0.3, 0.0, 0.1)


def _janela(pesos):
    return wt.weight_trend_series([(_dia(i), kg) for i, kg in enumerate(pesos)], _dia(len(pesos) - 1)).window


def test_limitacao_degrau_persistente_abaixo_do_patamar_vira_inclinacao():
    # Limitação documentada: sem detecção automática de degrau (42-68% de falso positivo medido em 90 dias). Um degrau
    # persistente de +2 kg (abaixo de `OUTLIER_DEVIATION_KG`) NÃO corta o segmento e é lido como inclinação: a perda
    # observada fica abaixo da real. O tratamento é por evento conhecido (#385 L93).
    verdadeira = -0.05
    pesos = [80.0 + verdadeira * i + (2.0 if i >= 18 else 0.0) + _RUIDO[i] * 0.4 for i in range(28)]
    janela = _janela(pesos)
    assert 2.0 < wt.OUTLIER_DEVIATION_KG
    assert wt.FLAG_WEIGHT_LEVEL_SHIFT not in janela.flags and janela.segment_start == 0
    assert janela.slope_kg_per_day > verdadeira + 0.03  # o degrau puxa a inclinação para cima (perda subestimada)


def test_erro_padrao_da_inclinacao_exige_minimo_de_pesagens():
    pontos = [(0.0, 80.0), (1.0, 80.3), (2.0, 79.8), (3.0, 80.1), (4.0, 79.9)]
    assert wt._slope_standard_error(pontos[: wt.SLOPE_SE_MIN_READINGS - 1], 0.0) is None
    assert wt._slope_standard_error(pontos[: wt.SLOPE_SE_MIN_READINGS], 0.0) is not None


def test_replay_igual_aos_steps_encadeados():
    pesos = [80.0 - 0.05 * i + (2.0 if i >= 18 else 0.0) + _RUIDO[i % 28] * 0.4 for i in range(40)]
    leituras = [(_dia(i), kg) for i, kg in enumerate(pesos)]
    estado, pontos = wt.TrendState(), []
    for i, kg in enumerate(pesos):
        estado, ponto = wt.trend_step(estado, _dia(i), [kg])
        pontos.append(ponto)
    serie = wt.weight_trend_series(leituras, _dia(39))
    assert serie.state == estado and serie.points == tuple(pontos[-wt.TREND_WINDOW_DAYS:])
    assert serie == wt.weight_trend_series(leituras, _dia(39))
