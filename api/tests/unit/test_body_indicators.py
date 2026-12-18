"""Indicadores corporais (#572): RCQ e %G Marinha por data, deltas e variação brusca.

Valores fictícios. O esperado da Marinha foi calculado à mão pela forma
métrica em cm (decisão do usuário de 18/12/2026) e fica como literal, sem
chamar o motor.
"""

from __future__ import annotations

from datetime import date, timedelta

from app.domain.nutrition import body_composition as bc
from app.domain.nutrition import body_indicators as bi

D0 = date(2026, 1, 5)


def _d(n: int) -> date:
    return D0 + timedelta(days=n)


def test_constantes_do_dono():
    assert (bi.ROLLING_MEAN_PREVIOUS, bi.ABRUPT_CHANGE_CM, bi.ABRUPT_MAX_GAP_DAYS) == (4, 2.0, 3)
    assert bi.ABRUPT_CHANGE_DECIMALS == 1
    assert bi.HISTORY_READINGS_BEFORE_WINDOW == 60


def test_waist_to_hip():
    assert bc.waist_to_hip(80, 100) == 0.8
    assert bc.waist_to_hip("85.5", "99") == 85.5 / 99
    for ruim in ((None, 100), (80, 0), (80, -1), ("x", 100), (80, None)):
        assert bc.waist_to_hip(*ruim) is None


def test_rcq_so_em_datas_pareadas_sem_interpolacao():
    leituras = [
        (_d(0), "waist", 80.0), (_d(0), "hip", 100.0),
        (_d(10), "waist", 79.0),  # sem quadril: lacuna
        (_d(20), "hip", 99.0),  # sem cintura: lacuna
        (_d(30), "waist", 78.0), (_d(30), "hip", 98.5),
    ]
    serie = bi.waist_hip_series(leituras)
    assert [(p["local_date"], p["value"]) for p in serie["points"]] == [
        (_d(0), round(80 / 100, 3)), (_d(30), round(78 / 98.5, 3)),
    ]
    assert serie["decimals"] == 3 and serie["missing_reason"] is None
    assert serie["latest"] == {"local_date": _d(30), "value": 0.792}
    assert serie["previous"] == {"local_date": _d(0), "value": 0.8}
    assert serie["delta_previous"] == -0.008


def test_rcq_sem_par_declara_no_paired_dates():
    serie = bi.waist_hip_series([(_d(0), "waist", 80.0), (_d(1), "hip", 100.0)])
    assert serie["points"] == [] and serie["latest"] is None
    assert serie["missing_reason"] == bi.NO_PAIRED_DATES
    assert serie["delta_previous"] is None and serie["delta_mean"] is None and serie["mean_previous_count"] == 0


def test_marinha_homem_confere_com_calculo_manual_e_ignora_quadril():
    leituras = [(_d(0), "neck", 38.0), (_d(0), "waist", 85.0), (_d(7), "neck", 38.0), (_d(7), "waist", 84.0)]
    serie = bi.navy_body_fat_series(leituras, height_cm=178, sex="male")
    assert [p["value"] for p in serie["points"]] == [16.4, 15.7]  # cálculo manual: 16,436 e 15,654
    assert serie["missing_reason"] is None


def test_marinha_mulher_exige_quadril_no_mesmo_dia():
    leituras = [
        (_d(0), "neck", 32.0), (_d(0), "waist", 70.0), (_d(0), "hip", 98.0),
        (_d(7), "neck", 32.0), (_d(7), "waist", 69.0),  # sem quadril: lacuna
    ]
    serie = bi.navy_body_fat_series(leituras, height_cm=165, sex="F")
    assert [(p["local_date"], p["value"]) for p in serie["points"]] == [(_d(0), 26.4)]  # cálculo manual: 26,406


def test_marinha_motivos_de_ausencia():
    leituras = [(_d(0), "neck", 38.0), (_d(0), "waist", 85.0)]
    assert bi.navy_body_fat_series(leituras, height_cm=None, sex="male")["missing_reason"] == bi.MISSING_HEIGHT
    assert bi.navy_body_fat_series(leituras, height_cm=50, sex="male")["missing_reason"] == bi.MISSING_HEIGHT
    for sexo in (None, "other", "?"):
        serie = bi.navy_body_fat_series(leituras, height_cm=178, sex=sexo)
        assert serie["missing_reason"] == bi.MISSING_SEX and serie["points"] == []
    sem_par = bi.navy_body_fat_series([(_d(0), "neck", 38.0), (_d(1), "waist", 85.0)], height_cm=178, sex="male")
    assert sem_par["missing_reason"] == bi.NO_PAIRED_DATES


def test_marinha_fora_da_faixa_valida_vira_lacuna():
    # cintura quase igual ao pescoço: %G absurdo, descartado como erro de medida
    serie = bi.navy_body_fat_series([(_d(0), "neck", 40.0), (_d(0), "waist", 41.0)], height_cm=178, sex="male")
    assert serie["points"] == [] and serie["missing_reason"] == bi.NO_PAIRED_DATES


def _rcq_por_semana(cinturas):
    leituras = []
    for i, cm in enumerate(cinturas):
        leituras += [(_d(7 * i), "waist", cm), (_d(7 * i), "hip", 100.0)]
    return bi.waist_hip_series(leituras)


def test_delta_media_com_menos_de_quatro_anteriores_usa_todas():
    serie = _rcq_por_semana([90.0, 88.0, 86.0])
    assert serie["mean_previous_count"] == 2
    assert serie["mean_previous"] == 0.89
    assert serie["delta_mean"] == round(0.86 - 0.89, 3)
    assert serie["delta_previous"] == -0.02


def test_delta_media_usa_so_as_quatro_anteriores():
    serie = _rcq_por_semana([99.0, 90.0, 89.0, 88.0, 87.0, 86.0])
    assert serie["mean_previous_count"] == 4
    assert serie["mean_previous"] == round((0.90 + 0.89 + 0.88 + 0.87) / 4, 3)
    assert serie["delta_mean"] == round(0.86 - serie["mean_previous"], 3)


def test_uma_leitura_so_sem_deltas():
    serie = _rcq_por_semana([90.0])
    assert serie["latest"]["value"] == 0.9
    assert serie["previous"] is None and serie["delta_previous"] is None
    assert serie["mean_previous"] is None and serie["mean_previous_count"] == 0


def _pontos_cintura(primeira, segunda, dias):
    leituras = [(_d(0), "waist", primeira), (_d(0), "hip", 100.0), (_d(dias), "waist", segunda), (_d(dias), "hip", 100.0)]
    return bi.waist_hip_series(leituras)["points"]


def test_variacao_brusca_nas_bordas():
    assert _pontos_cintura(80.0, 82.0, 3)[1]["abrupt"] is True  # 2,0 cm em 3 dias
    assert _pontos_cintura(63.1, 65.1, 3)[1]["abrupt_sites"] == ["waist"]  # float 1,9999... conta como 2,0
    assert _pontos_cintura(82.0, 80.0, 1)[1]["abrupt"] is True  # queda também
    assert _pontos_cintura(80.0, 81.9, 1)[1]["abrupt"] is False  # 1,9 cm
    assert _pontos_cintura(80.0, 82.0, 4)[1]["abrupt"] is False  # 4 dias
    primeiro = _pontos_cintura(80.0, 82.0, 3)[0]
    assert primeiro["abrupt"] is False and primeiro["abrupt_sites"] == []


def test_variacao_brusca_compara_com_leitura_anterior_do_local_mesmo_sem_par():
    leituras = [
        (_d(0), "waist", 80.0), (_d(0), "hip", 100.0),
        (_d(2), "hip", 97.0),  # quadril solto (sem cintura): não vira ponto, mas é a leitura anterior do quadril
        (_d(4), "waist", 80.0), (_d(4), "hip", 99.5),
    ]
    pontos = bi.waist_hip_series(leituras)["points"]
    assert [p["local_date"] for p in pontos] == [_d(0), _d(4)]
    assert pontos[1]["abrupt"] is True and pontos[1]["abrupt_sites"] == ["hip"]


def test_variacao_brusca_da_marinha_masculina_ignora_quadril():
    leituras = [
        (_d(0), "neck", 38.0), (_d(0), "waist", 85.0), (_d(0), "hip", 100.0),
        (_d(1), "neck", 38.0), (_d(1), "waist", 85.0), (_d(1), "hip", 104.0),
    ]
    serie = bi.navy_body_fat_series(leituras, height_cm=178, sex="male")
    assert [p["abrupt"] for p in serie["points"]] == [False, False]
    mulher = bi.navy_body_fat_series(leituras, height_cm=178, sex="female")
    assert mulher["points"][1]["abrupt_sites"] == ["hip"]


def test_body_indicators_expoe_os_parametros():
    out = bi.body_indicators([], height_cm=None, sex=None)
    assert out["waist_hip"]["missing_reason"] == bi.NO_PAIRED_DATES
    assert out["navy_body_fat"]["missing_reason"] == bi.MISSING_HEIGHT
    assert (out["rolling_mean_previous"], out["abrupt_change_cm"], out["abrupt_max_gap_days"]) == (4, 2.0, 3)
    assert (out["navy_typical_error_pp_min"], out["navy_typical_error_pp_max"]) == (3, 4)


def test_circunferencia_nao_positiva_e_descartada():
    leituras = [
        (_d(0), "waist", 80.0), (_d(0), "hip", 100.0),
        (_d(2), "waist", 0), (_d(2), "hip", 100.0),  # cintura zero: data sem par
        (_d(3), "waist", -5.0), (_d(3), "hip", 99.0),  # negativa idem
        (_d(4), "waist", 81.0), (_d(4), "hip", 100.0),
    ]
    pontos = bi.waist_hip_series(leituras)["points"]
    assert [p["local_date"] for p in pontos] == [_d(0), _d(4)]
    assert pontos[1]["abrupt"] is False  # a leitura anterior válida da cintura é a de 80,0 (4 dias)


def test_historico_antes_da_janela_alimenta_anterior_media_e_brusca():
    # 5 semanas de histórico (_d(0).._d(28)) + 1 ponto na janela (_d(30)), que começa em _d(29).
    leituras = []
    for i, cm in enumerate((95.0, 90.0, 89.0, 88.0, 87.0)):
        leituras += [(_d(7 * i), "waist", cm), (_d(7 * i), "hip", 100.0)]
    leituras += [(_d(30), "waist", 84.0), (_d(30), "hip", 100.0)]  # 3 cm em 2 dias: brusca
    serie = bi.waist_hip_series(leituras, display_from=_d(29))
    assert [p["local_date"] for p in serie["points"]] == [_d(30)]
    assert serie["latest"] == {"local_date": _d(30), "value": 0.84}
    assert serie["previous"] == {"local_date": _d(28), "value": 0.87}
    assert serie["delta_previous"] == -0.03
    assert serie["mean_previous_count"] == 4
    assert serie["mean_previous"] == round((0.90 + 0.89 + 0.88 + 0.87) / 4, 3)
    assert serie["points"][0]["abrupt_sites"] == ["waist"]
    # sem `display_from`, a série inteira aparece e as contas não mudam
    inteira = bi.waist_hip_series(leituras)
    assert len(inteira["points"]) == 6 and inteira["mean_previous"] == serie["mean_previous"]


def test_janela_vazia_com_historico_nao_tem_atual():
    leituras = [(_d(0), "waist", 80.0), (_d(0), "hip", 100.0)]
    serie = bi.waist_hip_series(leituras, display_from=_d(1))
    assert serie["points"] == [] and serie["latest"] is None and serie["previous"] is None
    assert serie["missing_reason"] == bi.NO_POINTS_IN_WINDOW
