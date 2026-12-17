"""Estimador adaptativo (sombra): janela, suavização, confiança, ajuste diário e fold. Spec §7–§13, §21."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, timedelta
from typing import Callable, Optional

import pytest

from app.domain.nutrition import adaptive_energy as ae
from app.domain.nutrition.anthropometrics import NON_EXERCISE_ACTIVITY_FACTORS, ActivityLevel
from app.domain.nutrition.dashboard import DayState
from app.domain.nutrition.energy_density import tissue_energy_density

D0 = date(2026, 1, 1)
BMR = 2020.0
FAT = 20.0
FATOR = NON_EXERCISE_ACTIVITY_FACTORS[ActivityLevel.SEDENTARY]


def _entradas(
    n: int,
    *,
    intake: float = 2400.0,
    peso: Callable[[int], Optional[float]] = lambda i: 80.0,
    logado: Callable[[int], bool] = lambda i: True,
    ativas: Callable[[int], Optional[float]] = lambda i: 600.0,
    confirmado: Callable[[int], bool] = lambda i: True,
    bmr: Optional[float] = BMR,
    gordura: Optional[float] = FAT,
    estado_nao_logado: DayState = DayState.NO_RECORD,
) -> list[ae.DayInput]:
    saida = []
    for i in range(n):
        ok = logado(i)
        p = peso(i)
        saida.append(
            ae.DayInput(
                day=D0 + timedelta(days=i),
                day_state=DayState.LOGGED if ok else estado_nao_logado,
                intake_kcal=intake if ok else None,
                bmr_kcal=bmr,
                weights_kg=(p,) if p is not None else (),
                fat_mass_kg=gordura,
                active_kcal=ativas(i),
                activity_confirmed=confirmado(i),
            )
        )
    return saida


def _final(entradas: list[ae.DayInput]) -> ae.AdaptiveEnergyState:
    return ae.replay(entradas)[-1]


def _com_n_dias_validos(n_validos: int, total: int = 40) -> ae.AdaptiveEnergyState:
    return _final(_entradas(total, logado=lambda i: i >= total - n_validos))


# --- status do dia (D3) -----------------------------------------------------


@pytest.mark.parametrize(
    "estado,ingestao,esperado",
    [
        (DayState.LOGGED, 2000.0, ae.DayStatus.COMPLETE),
        (DayState.LOGGED, ae.COMPLETE_MIN_INTAKE_BMR_SHARE * BMR, ae.DayStatus.COMPLETE),
        (DayState.LOGGED, ae.COMPLETE_MIN_INTAKE_BMR_SHARE * BMR - 1.0, ae.DayStatus.PARTIAL),
        (DayState.LOGGED, None, ae.DayStatus.PARTIAL),
        (DayState.INCOMPLETE, 2000.0, ae.DayStatus.PARTIAL),
        (DayState.NO_RECORD, None, ae.DayStatus.MISSING),
        (DayState.OPEN_TODAY, 500.0, ae.DayStatus.MISSING),
        (DayState.OUT_OF_PLAN, 2000.0, ae.DayStatus.MISSING),
    ],
)
def test_classify_day(estado, ingestao, esperado):
    assert ae.classify_day(estado, ingestao, BMR) is esperado


def test_logged_sem_tmb_nao_pode_ser_completo():
    assert ae.classify_day(DayState.LOGGED, 2000.0, None) is ae.DayStatus.PARTIAL


# --- exemplo da spec §9, com a densidade do dono -----------------------------


def test_exemplo_spec_gasto_observado_com_densidade_do_dono():
    kg_dia = -0.45 / 7
    estado = _final(_entradas(80, peso=lambda i: 90.0 + kg_dia * i))
    inclinacao = estado.weight.slope_kg_per_day
    assert inclinacao == pytest.approx(kg_dia, rel=0.02)
    densidade = tissue_energy_density(FAT)
    assert estado.observed_kcal == pytest.approx(2400.0 - inclinacao * densidade)
    # Equivalente da spec (2.895) trocando 7.700 pela densidade de Hall/Forbes (~6.800).
    assert estado.observed_kcal == pytest.approx(2400.0 + 0.45 / 7 * densidade, rel=0.02)
    assert estado.observed_kcal < 2895.0
    assert estado.adaptive_kcal == pytest.approx(estado.observed_kcal, rel=0.02)
    assert estado.suspension_reasons == ()


def test_ganho_de_peso_reduz_o_gasto_observado_abaixo_da_ingestao():
    estado = _final(_entradas(80, peso=lambda i: 70.0 + 0.03 * i))
    assert estado.weight.slope_kg_per_day > 0
    assert estado.observed_kcal < 2400.0


# --- transição 7 / 14 / 21 dias válidos --------------------------------------


def test_7_dias_validos_nao_atualiza_e_predomina_o_bootstrap():
    estado = _com_n_dias_validos(7)
    assert estado.valid_days == 7
    assert estado.adaptive_kcal is None and estado.observed_kcal is None
    assert estado.confidence == 0.0
    assert estado.base_kcal == pytest.approx(estado.bootstrap_mean_kcal)
    assert ae.FLAG_ADAPTIVE_UNAVAILABLE in estado.flags and ae.FLAG_UPDATE_SUSPENDED in estado.flags
    razao = {r.code: r for r in estado.suspension_reasons}
    assert razao[ae.REASON_COMPLETE_DAYS_BELOW_MIN].have == 7
    assert razao[ae.REASON_COMPLETE_DAYS_BELOW_MIN].need == ae.MIN_COMPLETE_DAYS_IN_WINDOW


def test_13_dias_validos_ainda_suspende_14_atualiza():
    assert _com_n_dias_validos(13).adaptive_kcal is None
    estado = _com_n_dias_validos(14)
    assert estado.suspension_reasons == ()
    assert estado.adaptive_kcal == pytest.approx(2400.0)
    assert estado.last_update_day == estado.day


def test_14_dias_validos_mistura_metade_bootstrap_metade_adaptativo():
    estado = _com_n_dias_validos(14)
    assert estado.confidence == pytest.approx(0.5)
    assert estado.bootstrap_mean_kcal == pytest.approx(BMR * FATOR + 600.0)
    # #385 L92: a base usa o peso da mistura, que parte de 0 e sobe no máximo `MIX_WEIGHT_MAX_DAILY_STEP` por dia.
    # 1º dia com adaptativo: peso 0,05 -> 3024 + (2400 - 3024) x 0,05 = 2992,8 (era 0,5 -> 2712).
    assert estado.mix_weight == pytest.approx(ae.MIX_WEIGHT_MAX_DAILY_STEP)
    esperado = estado.bootstrap_mean_kcal + (estado.adaptive_kcal - estado.bootstrap_mean_kcal) * estado.mix_weight
    assert estado.base_kcal == pytest.approx(esperado)
    assert estado.base_kcal == pytest.approx(2992.8)


def test_21_dias_validos_confianca_total_e_base_igual_ao_adaptativo():
    estado = _com_n_dias_validos(21)
    # v3: janela de 28 dias (era 21); 21 completos em 28 = 0,75 = topo da rampa de cobertura (a mesma da v2).
    assert estado.valid_days == 21 and estado.window_days == ae.WINDOW_DAYS
    assert estado.confidence == 1.0
    # #385 L92: 8 dias com adaptativo (do 14º ao 21º completo) -> peso 8 x 0,05 = 0,40, ainda subindo rumo a 1,0:
    # base = 3024 + (2400 - 3024) x 0,40 = 2774,4 (era a própria adaptativa, 2400).
    assert estado.mix_weight == pytest.approx(8 * ae.MIX_WEIGHT_MAX_DAILY_STEP)
    assert estado.base_kcal == pytest.approx(2774.4)
    convergido = _final(_entradas(80, logado=lambda i: i >= 80 - 21 or i < 80 - 28))
    assert convergido.mix_weight == pytest.approx(1.0) and convergido.base_kcal == pytest.approx(convergido.adaptive_kcal)


def test_confianca_cresce_linearmente_entre_8_e_21_dias():
    # Janela válida só a partir de 14; abaixo disso a confiança fica em 0 (sem adaptativo).
    c = [_com_n_dias_validos(n).confidence for n in (14, 17, 21)]
    assert c == pytest.approx([0.5, 0.5 + 3 / 14, 1.0])


# --- dia parcial, peso ausente, janela inválida ------------------------------


def test_dia_parcial_nao_entra_na_media_de_ingestao():
    # 16 dias completos de 2400 e 5 parciais de 200: o observado usa só os completos.
    parcial = lambda i: i < 5  # noqa: E731
    entradas = [
        replace(e, day_state=DayState.INCOMPLETE, intake_kcal=200.0) if parcial(i) else e
        for i, e in enumerate(_entradas(21))
    ]
    estado = _final(entradas)
    assert estado.valid_days == 16
    assert ae.FLAG_PARTIAL_DAYS_EXCLUDED in estado.flags
    assert estado.observed_kcal == pytest.approx(2400.0)


def test_dia_logado_abaixo_da_fracao_da_tmb_nao_entra_na_media():
    entradas = _entradas(21)
    entradas[3] = replace(entradas[3], intake_kcal=100.0)
    estado = _final(entradas)
    assert estado.valid_days == 20
    assert estado.observed_kcal == pytest.approx(2400.0)


def test_peso_ausente_suspende_com_motivo_exato():
    estado = _final(_entradas(40, peso=lambda i: None))
    codigos = {r.code for r in estado.suspension_reasons}
    assert ae.REASON_WEIGHT_HISTORY_SHORT in codigos and ae.REASON_WEIGHINS_BELOW_MIN in codigos
    assert ae.REASON_COMPLETE_DAYS_BELOW_MIN not in codigos
    assert estado.adaptive_kcal is None


def test_pesagens_esparsas_demais_suspendem():
    estado = _final(_entradas(40, peso=lambda i: 80.0 if i % 14 == 0 else None))
    assert ae.REASON_WEIGHINS_BELOW_MIN in {r.code for r in estado.suspension_reasons}


def test_outlier_de_peso_aparece_nas_flags_e_nao_derruba_o_estado():
    pesos = lambda i: 95.0 if i == 39 else 80.0  # noqa: E731
    estado = _final(_entradas(40, peso=pesos))
    assert "weight_outlier" in estado.flags
    assert estado.observed_kcal == pytest.approx(2400.0)


def test_massa_gorda_ausente_suspende_sem_derrubar():
    estado = _final(_entradas(40, gordura=None))
    assert ae.REASON_FAT_MASS_MISSING in {r.code for r in estado.suspension_reasons}
    assert estado.adaptive_kcal is None


def test_inclinacao_implausivel_suspende():
    estado = _final(_entradas(60, peso=lambda i: 100.0 - 0.25 * i))
    razao = {r.code: r for r in estado.suspension_reasons}
    assert ae.REASON_SLOPE_IMPLAUSIBLE in razao
    assert razao[ae.REASON_SLOPE_IMPLAUSIBLE].need == ae.MAX_PLAUSIBLE_WEEKLY_CHANGE_KG
    # A tendência (EMA) ainda estava subindo de ritmo nos primeiros dias: o valor de então é preservado,
    # mas a atualização do último dia foi suspensa.
    assert estado.last_update_day is None or estado.last_update_day < estado.day
    assert ae.FLAG_UPDATE_SUSPENDED in estado.flags


def test_gasto_observado_implausivel_suspende():
    # Ingestão de 8.000 kcal com peso estável: observado muito acima de 3x a TMB.
    estado = _final(_entradas(40, intake=8000.0))
    assert ae.REASON_OBSERVED_IMPLAUSIBLE in {r.code for r in estado.suspension_reasons}
    assert estado.adaptive_kcal is None


def test_janela_invalida_preserva_o_ultimo_valor_e_reduz_a_confianca():
    historico = _entradas(40)
    ate_aqui = ae.replay(historico)[-1]
    assert ate_aqui.adaptive_kcal == pytest.approx(2400.0) and ate_aqui.confidence == 1.0
    # Dias sem registro nem pesagem até a janela ampliada também falhar na amostragem. v3: a de 42 dias segura a
    # atualização enquanto tiver metade dos dias completos (até 21 dias vazios); a v2 suspendia já com 10 dias vazios.
    vazios = ae.EXTENDED_WINDOW_DAYS - int(ae.EXTENDED_WINDOW_DAYS * ae.MIN_INTAKE_COVERAGE_SHARE) + 1
    depois = [
        ae.DayInput(day=D0 + timedelta(days=40 + i), day_state=DayState.NO_RECORD, bmr_kcal=BMR, fat_mass_kg=FAT)
        for i in range(vazios)
    ]
    estados = ae.replay(depois, initial=ate_aqui)
    final = estados[-1]
    assert final.adaptive_kcal == ate_aqui.adaptive_kcal
    assert final.observed_kcal == ate_aqui.observed_kcal
    assert final.last_update_day is not None and final.last_update_day < final.day
    assert final.confidence <= ae.SUSPENDED_CONFIDENCE_CAP < ate_aqui.confidence
    assert final.base_kcal is not None and final.base_kcal > 0
    assert ae.FLAG_UPDATE_SUSPENDED in final.flags
    assert final.suspension_reasons and final.suspension_reasons[0].code == ae.REASON_COMPLETE_DAYS_BELOW_MIN
    # A confiança nunca sobe durante a suspensão.
    confs = [ate_aqui.confidence] + [e.confidence for e in estados]
    assert all(b <= a + 1e-12 for a, b in zip(confs, confs[1:]))
    # A última estimativa utilizável segue em uso e diz há quantos dias foi atualizada.
    assert final.estimate_age_days == (final.day - final.last_update_day).days >= 1


def test_lacuna_de_8_dias_sem_pesagem_reduz_a_qualidade_com_20_dias_completos():
    sem_peso = set(range(30, 38))  # 8 dias seguidos sem pesagem dentro da janela de 28
    estado = _final(_entradas(40, peso=lambda i: None if i in sem_peso else 80.0))
    assert estado.valid_days >= 20 and estado.suspension_reasons == ()
    assert estado.weight.max_gap_days == 8
    componentes = dict(estado.quality_components)
    esperado = (ae.QUALITY_WEIGHIN_GAP_DAYS_RAMP[0] - 8) / (
        ae.QUALITY_WEIGHIN_GAP_DAYS_RAMP[0] - ae.QUALITY_WEIGHIN_GAP_DAYS_RAMP[1]
    )
    assert componentes[ae.QUALITY_WEIGHIN_GAP] == pytest.approx(esperado)  # 6/11 com os defaults
    assert estado.quality_reasons[0] == ae.QUALITY_WEIGHIN_GAP
    assert estado.confidence == pytest.approx(esperado) and esperado < 1.0


def test_dia_parcial_reduz_a_cobertura_sem_cortar_a_base():
    parcial = set(range(20, 30))
    entradas = [
        replace(e, day_state=DayState.INCOMPLETE, intake_kcal=200.0) if i in parcial else e
        for i, e in enumerate(_entradas(40))
    ]
    estado = _final(entradas)
    cob = estado.intake_coverage
    assert cob.partial == 10 and cob.complete == ae.WINDOW_DAYS - 10  # janela = dias 12..39; os 10 parciais caem nela
    assert cob.share == pytest.approx(18 / 28)
    assert estado.suspension_reasons == ()
    assert estado.observed_kcal == pytest.approx(2400.0)  # o parcial não entra na média nem derruba a base
    assert estado.adaptive_kcal == pytest.approx(2400.0)
    assert estado.base_kcal is not None
    assert estado.confidence < 1.0 and ae.QUALITY_INTAKE_COVERAGE in estado.quality_reasons


def test_janela_amplia_a_42_com_perda_lenta_e_pesagens_ruidosas():
    # Perda lenta (−0,03 kg/dia) com ruído determinístico de ±1,2 kg (abaixo do limiar de outlier): em 28 dias a
    # inclinação fica imprecisa (EP × densidade > WINDOW_EXTEND_SLOPE_SE_KCAL) e a janela amplia para 42.
    ruido = lambda i: 1.2 if (i % 2) == ((i // 2) % 2) else -1.2  # noqa: E731
    from app.domain.nutrition.weight_trend import OUTLIER_DEVIATION_KG

    assert 1.2 < OUTLIER_DEVIATION_KG
    estado = _final(_entradas(60, peso=lambda i: 90.0 - 0.03 * i + ruido(i)))
    assert estado.window_selection_reason == ae.WINDOW_REASON_EXTENDED_IMPRECISE_SLOPE
    assert estado.window_days == ae.EXTENDED_WINDOW_DAYS
    assert estado.weight.slope_kg_per_day == pytest.approx(-0.03, abs=0.005)
    assert estado.observed_uncertainty_kcal is not None and estado.observed_uncertainty_kcal > 0
    sens = estado.composition
    assert sens is not None and sens.observed_low_kcal <= estado.observed_kcal <= sens.observed_high_kcal
    # Sem ruído, a de 28 dias basta.
    assert _final(_entradas(60, peso=lambda i: 90.0 - 0.03 * i)).window_selection_reason == ae.WINDOW_REASON_PRIMARY


def test_ampla_com_inclinacao_implausivel_nao_troca_a_principal_valida(monkeypatch):
    ruido = lambda i: 1.2 if (i % 2) == ((i // 2) % 2) else -1.2  # noqa: E731
    entradas = _entradas(60, peso=lambda i: 90.0 - 0.03 * i + ruido(i))
    assert _final(entradas).window_selection_reason == ae.WINDOW_REASON_EXTENDED_IMPRECISE_SLOPE
    original = ae._evaluate_window

    def avalia(janela, *args):
        r = original(janela, *args)
        if len(janela) > ae.WINDOW_DAYS:  # só a ampla ganha a inclinação implausível
            r = replace(r, reasons=(ae.Shortfall(ae.REASON_SLOPE_IMPLAUSIBLE, 2.0, ae.MAX_PLAUSIBLE_WEEKLY_CHANGE_KG),))
        return r

    monkeypatch.setattr(ae, "_evaluate_window", avalia)
    estado = _final(entradas)
    assert estado.window_selection_reason == ae.WINDOW_REASON_PRIMARY and estado.window_days == ae.WINDOW_DAYS
    assert estado.suspension_reasons == () and estado.last_update_day == estado.day


def test_suspensao_repete_composicao_e_alarga_incerteza_do_ultimo_observado_valido():
    ruido = lambda i: 1.2 if (i % 2) == ((i // 2) % 2) else -1.2  # noqa: E731
    entradas = _entradas(60, peso=lambda i: 90.0 - 0.03 * i + ruido(i))
    # Depois, 10 dias com 20.000 kcal: o observado fica implausível e a atualização é suspensa.
    entradas += [replace(e, day=e.day + timedelta(days=10), intake_kcal=20000.0) for e in entradas[-10:]]
    estados = ae.replay(entradas)
    valido, suspensos = None, 0
    for e in estados:
        if not e.suspension_reasons:
            valido = e
        elif valido is not None and valido.composition is not None:
            suspensos += 1
            assert e.observed_kcal == valido.observed_kcal
            # v5.1 (#547): a incerteza não se repete mais; parte da última válida e cresce com a idade do adaptativo.
            # v5.2: a base guardada não leva o termo do salto de kcal/kg (só a exibida o soma, dia a dia).
            assert e.observed_uncertainty_base_kcal == valido.observed_uncertainty_base_kcal
            assert e.observed_uncertainty_base_kcal <= valido.observed_uncertainty_kcal
            assert e.observed_uncertainty_kcal > e.observed_uncertainty_base_kcal
            assert e.composition == valido.composition
    assert suspensos > 0
    for e in estados:
        if e.composition is not None:
            assert e.composition.observed_low_kcal <= e.observed_kcal <= e.composition.observed_high_kcal


def test_sensibilidade_da_composicao_varia_a_massa_gorda_do_dono():
    ruido = lambda i: 1.2 if (i % 2) == ((i // 2) % 2) else -1.2  # noqa: E731
    estado = _final(_entradas(60, peso=lambda i: 90.0 - 0.03 * i + ruido(i)))
    sens = estado.composition
    baixo, alto = ae.COMPOSITION_FAT_MASS_FACTOR_RANGE
    media = estado.observed_kcal + estado.weight.slope_kg_per_day * tissue_energy_density(FAT)
    extremos = [media - estado.weight.slope_kg_per_day * tissue_energy_density(FAT * f) for f in (baixo, alto)]
    assert (sens.observed_low_kcal, sens.observed_high_kcal) == pytest.approx((min(extremos), max(extremos)))
    assert sens.to_dict()["fat_mass_factor_low"] == baixo and sens.to_dict()["fat_mass_factor_high"] == alto


def test_trocas_de_janela_em_cenario_limitrofe_documentam_a_falta_de_histerese():
    # Sem histerese 28×42 (decisão do lote): perto do limiar de precisão a janela pode alternar. Fixa o comportamento
    # atual em 20 dias consecutivos; uma histerese futura deve reduzir esta contagem.
    import random

    rng = random.Random(1)
    ruido = [rng.uniform(-2.0, 2.0) for _ in range(80)]
    janelas = [e.window_days for e in ae.replay(_entradas(80, peso=lambda i: 90.0 - 0.03 * i + ruido[i]))[-20:]]
    assert set(janelas) == {ae.WINDOW_DAYS, ae.EXTENDED_WINDOW_DAYS}
    assert sum(a != b for a, b in zip(janelas, janelas[1:])) == 2


def test_usuario_novo_com_dias_vazios_antes_nao_e_penalizado_pela_lacuna():
    # Produção alimenta o replay com o horizonte inteiro (dias vazios antes do primeiro registro). Os dias anteriores à
    # primeira pesagem não são lacuna: 14 dias completos dão a mesma confiança da v2 (0,5).
    estado = _final(_entradas(40, logado=lambda i: i >= 26, peso=lambda i: 80.0 if i >= 26 else None))
    assert estado.weight.max_gap_days == 0
    assert estado.confidence == pytest.approx(0.5)


# --- suavização ±75 ----------------------------------------------------------


def test_passo_limitado_a_75_kcal_por_atualizacao():
    base = _final(_entradas(40))
    anterior = replace(base, adaptive_kcal=1500.0)
    proximo = ae.step(anterior, _entradas(41)[-1])
    assert proximo.adaptive_kcal == pytest.approx(1500.0 + ae.EXPENDITURE_MAX_STEP_KCAL)
    assert ae.FLAG_UPDATE_CLAMPED in proximo.flags
    abaixo = ae.step(replace(base, adaptive_kcal=3300.0), _entradas(41)[-1])
    assert abaixo.adaptive_kcal == pytest.approx(3300.0 - ae.EXPENDITURE_MAX_STEP_KCAL)


def test_passo_pequeno_usa_alpha_sem_limite():
    base = _final(_entradas(40))
    proximo = ae.step(replace(base, adaptive_kcal=2350.0), _entradas(41)[-1])
    assert proximo.adaptive_kcal == pytest.approx(ae.EXPENDITURE_ALPHA * 2400.0 + (1 - ae.EXPENDITURE_ALPHA) * 2350.0)
    assert ae.FLAG_UPDATE_CLAMPED not in proximo.flags


def test_primeira_atualizacao_adota_o_observado_sem_suavizar():
    estado = _com_n_dias_validos(14)
    assert estado.adaptive_kcal == estado.observed_kcal
    assert abs(estado.adaptive_kcal - estado.bootstrap_mean_kcal) > ae.EXPENDITURE_MAX_STEP_KCAL


# --- bootstrap e ajuste diário ----------------------------------------------


def test_bootstrap_do_dia_usa_fator_sedentario_do_dono_mais_atividade():
    estado = ae.step(None, _entradas(1, ativas=lambda i: 500.0)[0])
    assert ae.BOOTSTRAP_ACTIVITY_FACTOR == FATOR
    assert estado.bootstrap_today_kcal == pytest.approx(BMR * FATOR + 500.0)


def test_dia_sem_atividade_confirmada_usa_media_esperada_nunca_zero():
    entradas = _entradas(
        3,
        ativas=lambda i: 800.0 if i < 2 else None,
        confirmado=lambda i: i < 2,
    )
    estado = _final(entradas)
    assert estado.activity_today_kcal is None
    assert estado.bootstrap_today_kcal == pytest.approx(BMR * FATOR + 800.0)
    assert estado.bootstrap_today_kcal > BMR * FATOR


def test_sem_nenhuma_atividade_confirmada_so_o_fator_e_flag():
    estado = _final(_entradas(2, ativas=lambda i: None, confirmado=lambda i: False))
    assert estado.bootstrap_today_kcal == pytest.approx(BMR * FATOR)
    assert ae.FLAG_BOOTSTRAP_ACTIVITY_UNKNOWN in estado.flags


def test_descanso_confirmado_entra_como_zero_na_media():
    # [600, 0 (descanso confirmado), 600]: média 400; ajuste = (600 - 400) x 0,60.
    ativas = {0: 600.0, 1: None, 2: 600.0}
    estado = _final(_entradas(3, ativas=lambda i: ativas[i], confirmado=lambda i: True))
    assert estado.activity_average_kcal == pytest.approx(400.0)
    assert estado.activity_adjustment_kcal == pytest.approx(200.0 * ae.ACTIVITY_ADJUSTMENT_COEFFICIENT)


def test_dia_nao_confirmado_fica_fora_da_media():
    estado = _final(
        _entradas(3, ativas=lambda i: 600.0 if i != 1 else None, confirmado=lambda i: i != 1),
    )
    assert estado.activity_average_kcal == pytest.approx(600.0)
    assert estado.activity_adjustment_kcal == 0.0


def test_atividade_nao_sincronizada_hoje_nao_aplica_ajuste():
    entradas = _entradas(10, ativas=lambda i: 600.0 if i < 9 else None, confirmado=lambda i: i < 9)
    estado = _final(entradas)
    assert estado.activity_today_kcal is None
    assert estado.activity_adjustment_kcal == 0.0
    assert ae.FLAG_ACTIVITY_PENDING in estado.flags
    assert estado.estimated_today_kcal == pytest.approx(estado.base_kcal)


def test_kcal_ativa_invalida_com_dia_confirmado_conta_como_nao_confirmado():
    entradas = _entradas(2, ativas=lambda i: -50.0 if i == 1 else 600.0)
    estado = _final(entradas)
    assert estado.activity_today_kcal is None and ae.FLAG_ACTIVITY_PENDING in estado.flags


def test_ajuste_diario_limitado_a_mais_300_e_menos_250():
    def com_ultimo(valor: float) -> ae.AdaptiveEnergyState:
        return _final(_entradas(30, ativas=lambda i: 600.0 if i < 29 else valor))

    alto = com_ultimo(2000.0)
    assert alto.activity_adjustment_kcal == ae.ACTIVITY_ADJUSTMENT_MAX_KCAL
    assert ae.FLAG_ADJUSTMENT_CLAMPED in alto.flags
    baixo = _final(_entradas(30, ativas=lambda i: 1500.0 if i < 29 else 0.0))
    assert baixo.activity_adjustment_kcal == ae.ACTIVITY_ADJUSTMENT_MIN_KCAL
    # Dentro dos limites, sem clamp: (823 - 600) x 0,60 vira ~134 (spec §16), com média ajustada pela janela.
    medio = com_ultimo(823.0)
    media = (600.0 * (ae.WINDOW_DAYS - 1) + 823.0) / ae.WINDOW_DAYS
    assert medio.activity_adjustment_kcal == pytest.approx((823.0 - media) * ae.ACTIVITY_ADJUSTMENT_COEFFICIENT)
    assert ae.FLAG_ADJUSTMENT_CLAMPED not in medio.flags
    assert medio.estimated_today_kcal == pytest.approx(medio.base_kcal + medio.activity_adjustment_kcal)


def test_rotina_estavel_gera_ajuste_zero():
    estado = _final(_entradas(40))
    assert estado.activity_adjustment_kcal == 0.0
    assert estado.estimated_today_kcal == pytest.approx(estado.base_kcal)


# --- fold --------------------------------------------------------------------


def test_cobertura_do_consumo_apos_corte_de_segmento_conta_dias_completos_nao_fracao():
    # Mudança de patamar (+4 kg > `OUTLIER_DEVIATION_KG`) no dia 70 de 80: o período alinhado começa no `level_shift` e
    # tem poucos dias, todos completos (fração 1,0). A rampa é em dias completos (7 -> 0, 21 -> 1), não na fração.
    estado = _final(_entradas(80, peso=lambda i: 90.0 - 0.45 / 7 * i + (4.0 if i >= 70 else 0.0)))
    assert estado.weight.segment_start > 0
    assert estado.intake_coverage.share == pytest.approx(1.0)
    completos = estado.intake_coverage.complete
    baixo, alto = ae.QUALITY_INTAKE_COMPLETE_DAYS_RAMP
    assert completos < alto
    assert dict(estado.quality_components)[ae.QUALITY_INTAKE_COVERAGE] == pytest.approx(
        (completos - baixo) / (alto - baixo))


def test_replay_igual_a_steps_encadeados():
    entradas = _entradas(
        45,
        peso=lambda i: 85.0 - 0.04 * i + (0.3 if i % 3 == 0 else 0.0),
        logado=lambda i: i % 9 != 4,
        ativas=lambda i: 400.0 + 50.0 * (i % 5),
        confirmado=lambda i: i % 11 != 10,
    )
    encadeado = []
    atual = None
    for e in entradas:
        atual = ae.step(atual, e)
        encadeado.append(atual)
    assert ae.replay(entradas) == encadeado
    assert ae.replay(reversed(entradas)) == encadeado  # replay ordena por dia


def test_replay_retomado_do_estado_persistido_igual_ao_completo():
    entradas = _entradas(50, peso=lambda i: 85.0 - 0.03 * i)
    completo = ae.replay(entradas)
    parcial = ae.replay(entradas[:30])
    assert ae.replay(entradas[30:], initial=parcial[-1]) == completo[30:]


def test_dias_pulados_viram_missing():
    entradas = _entradas(40)
    com_buraco = entradas[:30] + entradas[35:]
    explicito = entradas[:30] + [
        ae.DayInput(day=D0 + timedelta(days=i), day_state=DayState.NO_RECORD, bmr_kcal=BMR, fat_mass_kg=FAT) for i in range(30, 35)
    ] + entradas[35:]
    assert ae.replay(com_buraco)[-1].window == ae.replay(explicito)[-1].window


def test_step_exige_dia_posterior():
    estado = _final(_entradas(3))
    with pytest.raises(ValueError):
        ae.step(estado, _entradas(3)[2])


def test_tmb_e_massa_gorda_ausentes_no_dia_usam_o_ultimo_valor_conhecido():
    entradas = _entradas(30)
    entradas[-1] = replace(entradas[-1], bmr_kcal=None, fat_mass_kg=None)
    estado = _final(entradas)
    assert estado.bmr_kcal == BMR and estado.fat_mass_kg == FAT


def test_sem_tmb_nenhum_dia_e_completo_e_ha_flag():
    estado = _final(_entradas(40, bmr=None))
    assert estado.valid_days == 0 and estado.bootstrap_today_kcal is None
    assert ae.FLAG_BMR_MISSING in estado.flags
    assert estado.base_kcal is None and estado.estimated_today_kcal is None


# --- contrato do to_dict -----------------------------------------------------


def test_to_dict_contrato_e_serializavel():
    estado = _final(_entradas(40))
    d = estado.to_dict()
    json.dumps(d)
    # v3: payload aditivo; as chaves da v2 seguem todas (nenhuma removida ou renomeada).
    assert set(d) >= {
        "date",
        "bmr",
        "bootstrap_tdee",
        "bootstrap_mean_tdee",
        "observed_tdee",
        "adaptive_tdee",
        "base_tdee",
        "activity_calories_today",
        "average_activity_calories",
        "activity_adjustment",
        "estimated_tdee_today",
        "confidence",
        "valid_days",
        "window_days",
        "last_update_date",
        "trend_weight_kg",
        "weight_slope_kg_per_day",
        "suspension_reasons",
        "algorithm_version",
        "data_quality_flags",
    }
    novos = {
        "window_selection_reason", "intake_coverage", "quality_components", "quality_reasons", "quality_inputs",
        "weight_slope_se_kg_per_day", "max_weighin_gap_days", "observed_uncertainty_kcal", "composition_sensitivity",
        "estimate_age_days", "mix_weight", "plan_events", "event_steps_kg",
        "phase_excluded_days",  # v5 (#385 L93c1)
        "observed_terms",  # #538
    }
    assert novos <= set(d) and len(d) == 20 + len(novos)
    publico = estado.to_public_dict()
    json.dumps(publico, allow_nan=False)
    assert novos <= set(publico)
    assert d["algorithm_version"] == ae.ALGORITHM_VERSION == "adaptive-v5.2"
    assert d["date"] == (D0 + timedelta(days=39)).isoformat()
    assert isinstance(d["data_quality_flags"], list)


def test_to_dict_lista_o_que_falta():
    d = _com_n_dias_validos(7).to_dict()
    assert d["suspension_reasons"][0] == {"code": ae.REASON_COMPLETE_DAYS_BELOW_MIN, "have": 7, "need": ae.MIN_COMPLETE_DAYS_IN_WINDOW}


# --- forma pública, horizonte e estado da sombra ------------------------------


def test_to_public_dict_arredonda_e_classifica():
    estado = _final(_entradas(80, peso=lambda i: 90.0 - 0.45 / 7 * i))
    pub = estado.to_public_dict()
    json.dumps(pub)
    assert set(pub) == set(estado.to_dict()) | {"confidence_level", "weight_slope_kg_per_week"}
    for chave in ("bmr", "observed_tdee", "adaptive_tdee", "base_tdee", "estimated_tdee_today"):
        assert pub[chave] == round(pub[chave], ae.ROUNDING_DIGITS_PUBLIC)
    assert pub["confidence"] == 1.0 and pub["confidence_level"] == "high"
    assert pub["weight_slope_kg_per_week"] == pytest.approx(-0.45, abs=0.02)
    assert pub["weight_slope_kg_per_week"] == round(pub["weight_slope_kg_per_week"], 2)
    assert pub["trend_weight_kg"] == round(pub["trend_weight_kg"], 2)


def test_to_public_dict_sem_dados_tem_nulos_e_nivel_baixo():
    pub = ae.step(None, _entradas(1, bmr=None)[0]).to_public_dict()
    assert pub["confidence"] == 0.0 and pub["confidence_level"] == "low"
    assert pub["weight_slope_kg_per_day"] is None and pub["weight_slope_kg_per_week"] is None
    assert pub["adaptive_tdee"] is None


@pytest.mark.parametrize(
    "confianca,nivel",
    [(0.0, "low"), (0.39, "low"), (0.40, "medium"), (0.5, "medium"), (0.79, "medium"), (0.80, "high"), (1.0, "high")],
)
def test_confidence_level_limiares(confianca, nivel):
    assert ae.confidence_level(confianca).value == nivel


def test_replay_history_days_aquece_a_ema_e_fecha_a_janela():
    assert ae.REPLAY_HISTORY_DAYS >= ae.WINDOW_DAYS + 4 * 7
    estado = _final(_entradas(ae.REPLAY_HISTORY_DAYS, peso=lambda i: 90.0 - 0.45 / 7 * i))
    assert estado.weight.slope_kg_per_day == pytest.approx(-0.45 / 7, rel=0.01)
    assert estado.suspension_reasons == ()


def test_shadow_day_state_independe_de_plano():
    hoje = date(2026, 3, 10)
    ontem = hoje - timedelta(days=1)
    assert ae.shadow_day_state(hoje, hoje, True, True) is DayState.OPEN_TODAY
    assert ae.shadow_day_state(hoje + timedelta(days=1), hoje, False, False) is DayState.OPEN_TODAY
    assert ae.shadow_day_state(ontem, hoje, False, False) is DayState.NO_RECORD
    assert ae.shadow_day_state(ontem, hoje, True, False) is DayState.INCOMPLETE
    assert ae.shadow_day_state(ontem, hoje, True, True) is DayState.LOGGED
    assert ae.classify_day(ae.shadow_day_state(ontem, hoje, True, True), 2000.0, BMR) is ae.DayStatus.COMPLETE
    assert ae.classify_day(ae.shadow_day_state(hoje, hoje, True, True), 2000.0, BMR) is ae.DayStatus.MISSING


# --- TMB do dia (precedência no motor) ---------------------------------------


@pytest.mark.parametrize(
    "gravada,fallback,esperado",
    [
        (2000.0, 1900.0, 2000.0),
        (None, 1900.0, 1900.0),
        (0, 1900.0, 1900.0),
        (-5, 1900.0, 1900.0),
        ("x", 1900.0, 1900.0),
        (True, 1900.0, 1900.0),
        (float("nan"), 1900.0, 1900.0),
        (None, None, None),
        (0, 0, None),
        (2000.0, None, 2000.0),
    ],
)
def test_resolve_day_bmr(gravada, fallback, esperado):
    assert ae.resolve_day_bmr(gravada, fallback) == esperado


def test_latest_bmr_ultima_valida_na_ordem_dada():
    assert ae.latest_bmr([1900.0, None, 2000.0, 0, None]) == 2000.0
    assert ae.latest_bmr([2000.0, 1900.0]) == 1900.0
    assert ae.latest_bmr([None, 0, "x"]) is None
    assert ae.latest_bmr([]) is None
    assert ae.latest_bmr(iter([1800.0])) == 1800.0


def test_observado_implausivel_informa_o_limite_violado():
    piso, teto = ae.OBSERVED_BMR_SHARE_RANGE
    alto = _final(_entradas(40, intake=8000.0))
    razao = {r.code: r for r in alto.suspension_reasons}[ae.REASON_OBSERVED_IMPLAUSIBLE]
    assert razao.need == pytest.approx(teto * BMR) and razao.have > razao.need
    baixo = _final(_entradas(40, intake=1700.0))
    # 1.700 kcal com TMB de 2.020 fica abaixo do piso (0,9 x TMB = 1.818).
    razao = {r.code: r for r in baixo.suspension_reasons}[ae.REASON_OBSERVED_IMPLAUSIBLE]
    assert razao.need == pytest.approx(piso * BMR) and razao.have < razao.need


def test_mudanca_de_patamar_do_peso_nao_suspende_por_inclinacao_implausivel():
    pesos = lambda i: 80.0 if i < 50 else 90.0  # noqa: E731
    estado = _final(_entradas(64, peso=pesos))
    assert ae.REASON_SLOPE_IMPLAUSIBLE not in {r.code for r in estado.suspension_reasons}


def test_suspension_reasons_publicos_so_com_numero_nos_motivos_de_contagem():
    pub = _com_n_dias_validos(7).to_public_dict()["suspension_reasons"][0]
    assert pub == {"code": ae.REASON_COMPLETE_DAYS_BELOW_MIN, "have": 7, "need": ae.MIN_COMPLETE_DAYS_IN_WINDOW, "unit": "days"}
    sem_gordura = _final(_entradas(40, gordura=None)).to_public_dict()["suspension_reasons"]
    assert sem_gordura == [{"code": ae.REASON_FAT_MASS_MISSING, "have": None, "need": None, "unit": None}]
    implausivel = _final(_entradas(40, intake=8000.0)).to_public_dict()["suspension_reasons"]
    assert implausivel == [{"code": ae.REASON_OBSERVED_IMPLAUSIBLE, "have": None, "need": None, "unit": None}]
    esparso = _final(_entradas(40, peso=lambda i: 80.0 if i % 14 == 0 else None)).to_public_dict()["suspension_reasons"]
    semanal = next(r for r in esparso if r["code"] == ae.REASON_WEIGHINS_BELOW_MIN)
    assert semanal["unit"] == "per_week" and semanal["need"] == ae.MIN_WEIGHINS_PER_WEEK
    # O to_dict interno segue completo.
    assert _final(_entradas(40, intake=8000.0)).to_dict()["suspension_reasons"][0]["have"] > 0


def test_todo_motivo_de_contagem_tem_unidade_e_so_eles():
    assert set(ae.REASON_COUNT_UNITS) == {
        ae.REASON_COMPLETE_DAYS_BELOW_MIN,
        ae.REASON_WEIGHT_HISTORY_SHORT,
        ae.REASON_WEIGHINS_BELOW_MIN,
    }


# --- #385 L92: ampla só com consumo nas duas metades; peso da mistura com passo limitado ----------------------------


def _entradas_dict(estado: ae.AdaptiveEnergyState) -> dict:
    return dict(estado.quality_inputs)


def test_ampla_com_consumo_so_numa_metade_nao_e_escolhida_nem_compara():
    # 42 dias, consumo só nos últimos 21: cobertura total 0,5 (>= mínimo), mas a primeira metade da ampla é 0.
    # Pesagens ruidosas deixam a inclinação imprecisa, o que antes levava à ampla (`window_extended_imprecise_slope`).
    final = _final(_entradas(42, logado=lambda i: i >= 21, peso=lambda i: 80.0 + (1.5 if i % 2 else -1.5)))
    assert final.intake_coverage is not None
    assert final.window_days == ae.WINDOW_DAYS
    assert final.window_selection_reason == ae.WINDOW_REASON_PRIMARY
    assert ae.QUALITY_WINDOW_STABILITY not in dict(final.quality_components)
    assert _entradas_dict(final)["window_comparator_valid"] == 0.0
    assert _entradas_dict(final)["window_difference_kcal"] is None
    # Controle: o mesmo peso com consumo nos 42 dias amplia (o cenário exercita o portão, não outra regra).
    controle = _final(_entradas(42, peso=lambda i: 80.0 + (1.5 if i % 2 else -1.5)))
    assert controle.window_days == ae.EXTENDED_WINDOW_DAYS


def test_ampla_com_consumo_nas_duas_metades_compara():
    final = _final(_entradas(42))
    assert ae.QUALITY_WINDOW_STABILITY in dict(final.quality_components)
    assert _entradas_dict(final)["window_comparator_valid"] == 1.0
    # Buffer ainda curto (sem ampla): não há comparador a avaliar.
    assert _entradas_dict(_final(_entradas(20)))["window_comparator_valid"] is None


def test_queda_brusca_da_qualidade_nao_faz_a_mistura_recuar():
    # 70 dias bons e depois 10 sem pesagem: a qualidade despenca (lacuna de pesagem). Até a v5 a base voltava à fórmula
    # a passo limitado; na v5.1 (#547) a mistura nunca recua e só sobe um passo por dia.
    estados = ae.replay(_entradas(80, peso=lambda i: 80.0 if i < 70 else None))
    quedas = [a.confidence - b.confidence for a, b in zip(estados, estados[1:])]
    assert max(quedas) > ae.MIX_WEIGHT_MAX_DAILY_STEP  # a qualidade cai mais que um passo num dia
    dia_da_maior_queda = quedas.index(max(quedas)) + 1
    conferidos = set()
    for k, (a, b) in enumerate(zip(estados, estados[1:]), start=1):
        assert 0.0 <= b.mix_weight - a.mix_weight <= ae.MIX_WEIGHT_MAX_DAILY_STEP + 1e-9
        if b.adaptive_kcal is not None and b.bootstrap_mean_kcal is not None:
            esperado = b.bootstrap_mean_kcal + (b.adaptive_kcal - b.bootstrap_mean_kcal) * b.mix_weight
            assert b.base_kcal == pytest.approx(esperado)
            if a.adaptive_kcal == b.adaptive_kcal and a.bootstrap_mean_kcal == b.bootstrap_mean_kcal:
                diferenca = abs(b.adaptive_kcal - b.bootstrap_mean_kcal)
                assert abs(b.base_kcal - a.base_kcal) <= ae.MIX_WEIGHT_MAX_DAILY_STEP * diferenca + 1e-6
                conferidos.add(k)
    assert dia_da_maior_queda in conferidos


def test_peso_da_mistura_converge_para_1_com_dados_bons():
    estados = ae.replay(_entradas(90))
    # Primeiro dia parte de 0; nunca sobe mais que um passo por dia.
    assert estados[0].mix_weight <= ae.MIX_WEIGHT_MAX_DAILY_STEP
    assert all(e.mix_weight <= (i + 1) * ae.MIX_WEIGHT_MAX_DAILY_STEP + 1e-9 for i, e in enumerate(estados))
    final = estados[-1]
    assert final.confidence > 0
    # v5.1 (#547): depois da evidência o alvo da mistura é 1, não a qualidade (até a v5, `mix_weight` == confiança).
    assert final.mix_weight == 1.0
    assert final.to_public_dict()["mix_weight"] == round(final.mix_weight, ae.CONFIDENCE_PUBLIC_DECIMALS)


def test_payload_antigo_preservado_e_hash_do_dia_sem_mix_weight():
    estado = _final(_entradas(60))
    d = estado.to_dict()
    # `confidence` continua sendo a qualidade (menor componente), não o peso da mistura.
    assert d["confidence"] == min(v for _, v in estado.quality_components)
    estimativa = ae.estimate_for_day(ae.replay(_entradas(60)), estado.day, estado.day + timedelta(days=1))
    assert estimativa is not None
    assert "mix_weight" not in estimativa.to_dict()
    assert estimativa.snapshot_dict()["mix_weight"] == round(estado.mix_weight, ae.CONFIDENCE_PUBLIC_DECIMALS)
    inicial = ae.bootstrap_only_estimate(D0, BMR)
    assert inicial is not None and inicial.snapshot_dict()["mix_weight"] == 0.0


# --- adaptive-v4 (#385 L93): eventos conhecidos do plano -----------------------


def _com_plano(
    entradas: list[ae.DayInput],
    estrategia: Callable[[int], Optional[str]],
    meta: Callable[[int], Optional[float]] = lambda i: 2400.0,
) -> list[ae.DayInput]:
    return [replace(e, strategy=estrategia(i), kcal_target=meta(i)) for i, e in enumerate(entradas)]


def _metas(
    valores: list[Optional[float]], estrategia: Optional[str] = "cut",
    plano: Optional[Callable[[int, Optional[float]], Optional[int]]] = None,
) -> list[ae.DayInput]:
    """Por padrão cada meta distinta é um plano (a mudança de meta vem com troca de plano)."""
    plano = plano or (lambda i, v: None if v is None else int(v))
    return [
        ae.DayInput(
            day=D0 + timedelta(days=i), day_state=DayState.NO_RECORD, strategy=estrategia, kcal_target=v,
            plan_id=plano(i, v),
        )
        for i, v in enumerate(valores)
    ]


def test_degrau_de_2kg_com_evento_recupera_o_gasto_real():
    from app.domain.nutrition import weight_trend as wt

    s, kg_dia = 25, -0.05
    real = 2400.0 - kg_dia * tissue_energy_density(FAT)
    entradas = _entradas(40, peso=lambda i: 80.0 + kg_dia * i + (2.0 if i >= s else 0.0))
    com = _final(_com_plano(entradas, lambda i: "cut" if i < s else "maintenance"))
    assert com.plan_events == ((D0 + timedelta(days=s), ae.EVENT_KIND_STRATEGY),)
    assert wt.FLAG_WEIGHT_EVENT_STEP in com.flags and wt.FLAG_WEIGHT_LEVEL_SHIFT not in com.flags
    assert com.weight.event_steps_kg[0] == pytest.approx(2.0, abs=1e-6)
    assert com.observed_kcal == pytest.approx(real, rel=0.10)
    d = com.to_public_dict()
    assert d["plan_events"] == [{"date": (D0 + timedelta(days=s)).isoformat(), "kind": ae.EVENT_KIND_STRATEGY}]
    assert d["event_steps_kg"] == [{"date": (D0 + timedelta(days=s)).isoformat(), "kg": 2.0}]
    # Limitação conhecida (como na v3): o mesmo degrau sem evento entra como inclinação.
    sem = _final(entradas)
    assert sem.plan_events == () and wt.FLAG_WEIGHT_EVENT_STEP not in sem.flags
    assert sem.observed_kcal is not None and abs(sem.observed_kcal - real) > 0.10 * real


def test_cutting_para_manutencao_com_agua_na_transicao_sem_queda_brusca():
    dens = tissue_energy_density(FAT)
    s, real = 30, 2600.0
    k = 600.0 / dens

    def peso(i: int) -> float:
        return 80.0 - k * min(i, s) + 1.5 * min(max(i - s + 1, 0), 5) / 5

    base = [replace(e, intake_kcal=2000.0 if i < s else real) for i, e in enumerate(_entradas(s + 25, peso=peso))]
    com = ae.replay(_com_plano(base, lambda i: "cut" if i < s else "maintenance", lambda i: 2000.0 if i < s else real))
    sem = ae.replay(base)
    depois_com = [e.observed_kcal for e in com[s:] if e.observed_kcal is not None]
    depois_sem = [e.observed_kcal for e in sem[s:] if e.observed_kcal is not None]
    assert depois_com and all(abs(o - real) <= 0.10 * real for o in depois_com)
    assert min(depois_com) > min(depois_sem)
    assert com[-1].plan_events == ((D0 + timedelta(days=s), ae.EVENT_KIND_STRATEGY),)


def test_meta_muda_200_kcal_nao_e_evento():
    assert ae.detect_plan_events(_metas([2000.0] * 20 + [2200.0] * 20)) == ()


def test_duas_mudancas_a_3_dias_viram_um_evento():
    eventos = ae.detect_plan_events(_metas([2000.0] * 20 + [2400.0] * 3 + [2800.0] * 20))
    assert len(eventos) == 1 and eventos[0][1] == ae.EVENT_KIND_TARGET
    dias = _metas([2000.0] * 40)
    trocas = [replace(d, strategy="cut" if i < 20 else ("maintenance" if i < 23 else "bulk")) for i, d in enumerate(dias)]
    assert ae.detect_plan_events(trocas) == ((D0 + timedelta(days=20), ae.EVENT_KIND_STRATEGY),)


def test_mudanca_de_meta_ancora_no_dia_do_degrau_e_exige_blocos_completos():
    assert ae.detect_plan_events(_metas([2000.0] * 20 + [2500.0] * 20)) == (
        (D0 + timedelta(days=20), ae.EVENT_KIND_TARGET),
    )
    # Bloco "depois" incompleto (só 3 dias depois da mudança, ou meta faltando): ainda não é julgado.
    assert ae.detect_plan_events(_metas([2000.0] * 20 + [2500.0] * 3)) == ()
    assert ae.detect_plan_events(_metas([2000.0] * 20 + [2500.0] * 4 + [None] * 14)) == ()
    # Propriedade do desenho: com 6 dias depois, o bloco que começa na véspera já passa do limiar (âncora provisória
    # um dia antes); com os dois blocos do dia da mudança completos, a âncora vai para o dia certo.
    assert ae.detect_plan_events(_metas([2000.0] * 20 + [2500.0] * 6)) == (
        (D0 + timedelta(days=19), ae.EVENT_KIND_TARGET),
    )
    # Estratégia None não conta nem apaga a última conhecida.
    dias = _metas([2000.0] * 30)
    seq = [replace(d, strategy=("cut" if i < 10 else None if i < 20 else "cut")) for i, d in enumerate(dias)]
    assert ae.detect_plan_events(seq) == ()


def test_replay_igual_a_step_com_eventos():
    entradas = _com_plano(
        _entradas(40 + ae.EXTENDED_WINDOW_DAYS, peso=lambda i: 80.0 - 0.05 * i + (1.5 if i >= 40 else 0.0)),
        lambda i: "cut" if i < 40 else "maintenance",
        lambda i: 2000.0 if i < 40 else 2600.0,
    )
    estados = ae.replay(entradas)
    atual = None
    for e, esperado in zip(entradas, estados):
        atual = ae.step(atual, e)
        assert atual == esperado
    # No último dia o evento é o primeiro dia do buffer: o bloco "antes" da meta vem do `plan_lookback`.
    assert estados[-1].window[0].day == D0 + timedelta(days=40)
    assert len(estados[-1].plan_lookback) == ae.EVENT_TARGET_WINDOW_DAYS
    assert estados[-1].plan_events == ((D0 + timedelta(days=40), ae.EVENT_KIND_STRATEGY),)
    sem_lookback = ae.detect_plan_events([replace(w, strategy=None) for w in estados[-1].window])
    assert sem_lookback == ()


def test_plano_constante_nao_muda_nada_frente_ao_replay_sem_plano():
    entradas = _entradas(80, peso=lambda i: 80.0 - 0.04 * i, logado=lambda i: i % 5 != 0)
    sem = ae.replay(entradas)
    com = ae.replay(_com_plano(entradas, lambda i: "cut", lambda i: 2100.0))
    for a, b in zip(sem, com):
        assert b.plan_events == ()
        assert a.to_dict() == b.to_dict() and a.weight == b.weight and a.to_public_dict() == b.to_public_dict()


def test_mix_weight_parado_logo_depois_do_degrau_de_patamar():
    from app.domain.nutrition import weight_trend as wt

    estados = ae.replay(_entradas(80, peso=lambda i: 80.0 + (4.0 if i >= 70 else 0.0)))
    parados = 0
    for anterior, e in zip(estados, estados[1:]):
        segmento = e.selected_window[e.weight.segment_start:]
        if (
            e.weight.segment_start > 0 and e.weight.slope_se_kg_per_day is None
            and sum(1 for w in segmento if w.weight.used) < wt.SLOPE_SE_MIN_READINGS
        ):
            assert e.mix_weight == anterior.mix_weight
            parados += 1
    assert parados > 0 and estados[-1].weight.segment_start > 0


def test_meta_do_proprio_dia_nao_entra_na_deteccao_de_eventos():
    # A meta de hoje depende da estimativa: alterar só ela não muda os eventos nem o estado do dia (sem realimentação).
    entradas = _com_plano(_entradas(31), lambda i: "cut", lambda i: 2000.0)
    # Troca de plano no próprio dia: a mudança de meta seria aceita se a meta de hoje entrasse na detecção.
    entradas = [replace(e, plan_id=1 if i < len(entradas) - 1 else 2) for i, e in enumerate(entradas)]
    anteriores = ae.replay(entradas[:-1])[-1]
    base = ae.step(anteriores, entradas[-1])
    alterado = ae.step(anteriores, replace(entradas[-1], kcal_target=2000.0 + 10 * ae.EVENT_TARGET_CHANGE_KCAL))
    assert base.plan_events == alterado.plan_events == ()
    assert base.to_dict() == alterado.to_dict()
    # O teste discrimina: com a meta do dia na detecção, ela sozinha geraria um evento de meta.
    assert ae.detect_plan_events(list(alterado.plan_lookback) + list(alterado.window)) != ()


def test_troca_de_estrategia_prevalece_sobre_meta_proxima_em_todos_os_dias():
    # Estratégia, meta (+500) e plano trocam no dia s; a âncora provisória da meta anda até s, mas o evento não muda.
    s = 20
    valores = [2000.0] * s + [2500.0] * 10
    dias = [replace(d, strategy="cut" if i < s else "maintenance") for i, d in enumerate(_metas(valores))]
    for fim in range(s + 4, s + 10):
        assert ae.detect_plan_events(dias[:fim + 1]) == ((D0 + timedelta(days=s), ae.EVENT_KIND_STRATEGY),)
    # Discrimina: sem a troca de estratégia, a meta sozinha ancora antes de s nos primeiros dias.
    so_meta = ae.detect_plan_events(_metas(valores)[:s + 5])
    assert so_meta and so_meta[0][0] < D0 + timedelta(days=s)
    # Meta a 7+ dias da troca de estratégia continua valendo.
    longe = [replace(d, strategy="cut" if i < 10 else "maintenance") for i, d in enumerate(_metas(valores + [2500.0] * 4))]
    assert ae.detect_plan_events(longe) == (
        (D0 + timedelta(days=10), ae.EVENT_KIND_STRATEGY), (D0 + timedelta(days=s), ae.EVENT_KIND_TARGET),
    )


def test_mudanca_de_meta_so_vale_com_troca_de_plano():
    valores = [2000.0] * 20 + [2500.0] * 20
    assert ae.detect_plan_events(_metas(valores, plano=lambda i, v: 7)) == ()
    assert ae.detect_plan_events(_metas(valores, plano=lambda i, v: None)) == ()
    assert ae.detect_plan_events(_metas(valores, plano=lambda i, v: 7 if i < 20 else 8)) == (
        (D0 + timedelta(days=20), ae.EVENT_KIND_TARGET),
    )
    # Troca de plano fora dos dois blocos da âncora não sustenta a mudança de meta.
    assert ae.detect_plan_events(_metas(valores, plano=lambda i, v: 7 if i < 30 else 8)) == ()


def test_plano_limites_da_condicao_de_troca():
    valores = [2000.0] * 20 + [2500.0] * 20
    esperado = ((D0 + timedelta(days=20), ae.EVENT_KIND_TARGET),)
    # Troca em âncora-7 conta; em âncora+7 não conta.
    assert ae.detect_plan_events(_metas(valores, plano=lambda i, v: 7 if i < 13 else 8)) == esperado
    assert ae.detect_plan_events(_metas(valores, plano=lambda i, v: 7 if i < 27 else 8)) == ()
    # None intercalado entre dois planos iguais não é troca.
    assert ae.detect_plan_events(_metas(valores, plano=lambda i, v: None if 15 <= i < 25 else 7)) == ()


def test_duas_trocas_de_estrategia_a_menos_de_7_dias_mantem_a_primeira():
    dias = _metas([2000.0] * 40)
    trocas = [replace(d, strategy="cut" if i < 20 else ("maintenance" if i < 25 else "bulk")) for i, d in enumerate(dias)]
    assert ae.detect_plan_events(trocas) == ((D0 + timedelta(days=20), ae.EVENT_KIND_STRATEGY),)


def test_degrau_de_meta_truncado_na_borda_esquerda_nao_vira_evento():
    # Degrau no índice 5: o máximo real (índice 5) saiu da sequência; o trecho visível começa no 1º índice avaliável.
    assert ae.detect_plan_events(_metas([2000.0] * 5 + [2500.0] * 15)) == ()
    # O mesmo degrau inteiro visível vira evento.
    assert ae.detect_plan_events(_metas([2000.0] * 10 + [2500.0] * 15)) == (
        (D0 + timedelta(days=10), ae.EVENT_KIND_TARGET),
    )


# ---------------------------------------------------------------------------
# adaptive-v5 (#385 L93c1): dias de refeed / diet break fora do cálculo (sem degrau, sem evento)
# ---------------------------------------------------------------------------

from app.domain.nutrition.phases import DAY_PHASE_KINDS, PhaseKind  # noqa: E402

TDEE_REAL = 2800.0
CONSUMO_DEFICIT = 2200.0  # ~21% de déficit; dias de fase na manutenção (TDEE_REAL)
AGUA_DEPOIS_DA_FASE_KG = {1: 0.7, 2: 0.4, 3: 0.2}  # água/glicogênio nas pesagens dos dias seguintes à fase


def _sintetico(fase: Callable[[int], Optional[PhaseKind]], n: int = 90) -> list[ae.DayInput]:
    """Peso real pelo balanço (densidade do dono) + água depois dos dias de fase; consumo da fase = manutenção."""
    densidade = tissue_energy_density(FAT)
    tecido, saida = 85.0, []
    for i in range(n):
        agua = max((kg for k, kg in AGUA_DEPOIS_DA_FASE_KG.items() if i - k >= 0 and fase(i - k)), default=0.0)
        consumo = TDEE_REAL if fase(i) else CONSUMO_DEFICIT
        saida.append(ae.DayInput(
            day=D0 + timedelta(days=i), day_state=DayState.LOGGED, intake_kcal=consumo, bmr_kcal=BMR,
            weights_kg=(round(tecido + agua, 2),), fat_mass_kg=FAT, active_kcal=600.0, activity_confirmed=True,
            phase_kind=fase(i),
        ))
        tecido += (consumo - TDEE_REAL) / densidade
    return saida


def test_dia_de_fase_e_washout_ficam_fora():
    entradas = _entradas(40)
    entradas[30] = replace(entradas[30], phase_kind=PhaseKind.REFEED)
    estados = ae.replay(entradas)
    janela = estados[-1].window
    excluidos = [w.day for w in janela if w.phase_excluded]
    assert excluidos == [D0 + timedelta(days=30 + k) for k in range(ae.PHASE_WASHOUT_DAYS_REFEED + 1)]
    assert ae.FLAG_PHASE_DAYS_EXCLUDED in estados[-1].flags
    publico = estados[-1].to_public_dict()
    assert publico["phase_excluded_days"] == [d.isoformat() for d in excluidos]
    assert publico["algorithm_version"] == ae.ALGORITHM_VERSION == "adaptive-v5.2"


def test_sem_fase_estado_identico_e_sem_campos_novos_preenchidos():
    base = ae.replay(_entradas(60))
    com_none = ae.replay([replace(e, phase_kind=None) for e in _entradas(60)])
    assert [e.to_dict() for e in base] == [e.to_dict() for e in com_none]
    assert base[-1].to_dict()["phase_excluded_days"] == []
    assert ae.FLAG_PHASE_DAYS_EXCLUDED not in base[-1].flags


def _sem_marcar(entradas: list[ae.DayInput]) -> list[ae.DayInput]:
    return [replace(e, phase_kind=None) for e in entradas]


def _confere_real_e_base_estavel(entradas: list[ae.DayInput], rel: float = 0.03) -> tuple[float, float]:
    """Marcado dentro de 3% do real e não pior que o mesmo cenário sem marcar; devolve (marcado, sem marcar)."""
    estados = ae.replay(entradas)
    final = estados[-1]
    marcado, sem = final.observed_kcal, ae.replay(_sem_marcar(entradas))[-1].observed_kcal
    assert marcado == pytest.approx(TDEE_REAL, rel=rel)
    assert abs(marcado - TDEE_REAL) <= abs(sem - TDEE_REAL)
    assert final.adaptive_kcal == pytest.approx(TDEE_REAL, rel=rel)
    bases = [e.base_kcal for e in estados[-45:]]
    assert max(abs(b - a) for a, b in zip(bases, bases[1:])) < 100.0
    return marcado, sem


def test_refeed_semanal_de_um_dia_mantem_o_observado():
    entradas = _sintetico(lambda i: PhaseKind.REFEED if i % 7 == 5 else None)
    _confere_real_e_base_estavel(entradas)
    assert ae.FLAG_PHASE_DAYS_EXCLUDED in ae.replay(entradas)[-1].flags


@pytest.mark.parametrize("dias_pausa", [7, 14])
def test_diet_break_mantem_o_observado(dias_pausa):
    inicio = 55
    entradas = _sintetico(lambda i: PhaseKind.DIET_BREAK if inicio <= i < inicio + dias_pausa else None)
    # 14 dias + assentamento tiram ~17 dos 42 dias de pesagem: a regressão restante tem ruído inerente (5,3% medido).
    _confere_real_e_base_estavel(entradas, rel=0.03 if dias_pausa == 7 else 0.06)
    assert ae.replay(entradas)[-1].weight.event_days == ()  # sem evento nem degrau pela fase


def test_refeed_de_dois_dias_por_semana_mantem_o_observado():
    entradas = _sintetico(lambda i: PhaseKind.REFEED if i % 7 in (5, 6) else None)
    _confere_real_e_base_estavel(entradas)
    assert ae.FLAG_UPDATE_SUSPENDED not in ae.replay(entradas)[-1].flags


def test_consumo_do_dia_de_fase_entra_na_media_e_na_cobertura():
    entradas = _entradas(40)
    entradas[30] = replace(entradas[30], phase_kind=PhaseKind.REFEED)
    marcado, sem = ae.replay(entradas)[-1], ae.replay(_sem_marcar(entradas))[-1]
    cob = marcado.intake_coverage
    assert cob == sem.intake_coverage
    assert cob.aligned_days == cob.complete_intake_rule + cob.complete_manual_close + cob.partial + cob.missing
    assert marcado.observed_kcal == sem.observed_kcal  # o consumo do dia de fase está na média


def test_assentamento_do_diet_break_isola_3_dias():
    entradas = _entradas(40)
    entradas[30] = replace(entradas[30], phase_kind=PhaseKind.DIET_BREAK)
    janela = ae.replay(entradas)[-1].window
    excluidos = [w.day for w in janela if w.phase_excluded]
    assert excluidos == [D0 + timedelta(days=30 + k) for k in range(ae.PHASE_WASHOUT_DAYS_DIET_BREAK + 1)]


def test_todo_tipo_de_dia_de_fase_tem_assentamento():
    assert set(ae.PHASE_WASHOUT_DAYS) == set(DAY_PHASE_KINDS)
