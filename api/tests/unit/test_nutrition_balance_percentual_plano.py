"""#372: plano com ajuste calórico percentual e proteína/gordura em g/kg (persistência, validações e prévia)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from types import SimpleNamespace

import pytest

from app.domain.nutrition import adaptive_energy
from app.domain.nutrition import labels as lb
from app.domain.nutrition import plan as pl
from app.domain.nutrition.anthropometrics import ActivityLevel, Sex, Subject
from app.domain.nutrition.body_composition import resolved_fat_mass_kg
from app.domain.nutrition.daily_target import DayContext, compute_daily_target, rest_day_context
from app.domain.nutrition.macros import PROTEIN_FAT_EXCESS_FIELDS
from app.domain.nutrition.strategy import CUT_WEEKLY_RATE_SHARE_DEFAULT, balance_share_max_for, Strategy, weekly_rate_share_for

DIA = date(2026, 1, 5)
SUJEITO = Subject(sex=Sex.MALE, age_years=30, height_cm=178, weight_kg=80, body_fat_percent=20, activity_level=ActivityLevel.MODERATE)


def _balanco(share=0.075, gordura=0.85):
    return {pl.CALORIE_BALANCE_KEY: {pl.CALORIE_BALANCE_SHARE_KEY: share, pl.CALORIE_BALANCE_FAT_KEY: gordura}}


def _plano(estrategia="cutting", **kw):
    kw.setdefault("manual_targets", _balanco())
    return pl.build_plan_settings(strategy=estrategia, protein_g_per_kg=kw.pop("protein_g_per_kg", 2.0), **kw)


def _meta(settings, sujeito=SUJEITO):
    params = settings.plan_params()
    return compute_daily_target(sujeito, params, rest_day_context(params.tdee_mode, DIA))


def test_salvar_e_reabrir_preserva_percentual_e_g_por_kg_com_decimais():
    salvo = _plano()
    assert salvo.ok, salvo.errors
    s = salvo.settings
    gravado = s.manual_targets_json()
    assert gravado == {pl.CALORIE_BALANCE_KEY: {"share": 0.075, "fat_g_per_kg": 0.85}}
    # Releitura como `settings_from_row`: as colunas gravadas (ritmo nulo) e o JSON.
    relido = pl.build_plan_settings(
        strategy=s.strategy.value, protein_g_per_kg=s.protein_g_per_kg, fat_kcal_share=s.fat_kcal_share,
        weekly_rate_share=s.weekly_rate_share, surplus_share=s.surplus_share, carb_min_g_per_kg=s.carb_min_g_per_kg,
        manual_targets=gravado,
    )
    assert relido.ok and relido.settings == s
    assert relido.settings.fingerprint_dict() == s.fingerprint_dict()
    assert s.to_dict()[pl.CALORIE_BALANCE_KEY] == {"share": 0.075, "fat_g_per_kg": 0.85}
    assert s.weekly_rate_share is None and s.manual_macros is None and s.to_dict()["manual_targets"] is None


@pytest.mark.parametrize("estrategia", ["cutting", "bulking"])
def test_strategy_params_liga_o_modo_sem_ritmo_nem_superavit_explicito(estrategia):
    p = _plano(estrategia).settings.strategy_params()
    assert (p.balance_share, p.fat_g_per_kg) == (0.075, 0.85)
    assert p.weekly_rate_share is None and p.surplus_share is None and p.carb_min_g_per_kg is None


def test_plano_sem_a_chave_nao_muda_dicionario_nem_json():
    s = pl.build_plan_settings(strategy="cutting").settings
    assert pl.CALORIE_BALANCE_KEY not in s.to_dict() and pl.CALORIE_BALANCE_KEY not in s.fingerprint_dict()
    assert s.manual_targets_json() is None and s.calorie_balance is None
    manual = pl.build_plan_settings(strategy="cutting", manual_targets={"protein_g": 160, "carb_g": 200, "fat_g": 60}).settings
    assert manual.manual_targets_json() == manual.manual_macros.to_dict()


def test_json_so_com_calorie_balance_nao_vira_gramas_manuais():
    s = _plano().settings
    assert s.manual_macros is None and s.plan_params().manual_macros is None
    erros = _plano(manual_training_mode="add_training", tdee_mode="explicit_training").errors
    assert f"{pl.ERR_PARAM_NOT_APPLICABLE}:{pl.FIELD_MANUAL_TRAINING_MODE}" in erros


@pytest.mark.parametrize(
    "estrategia,kw,codigo",
    [
        ("cutting", {"manual_targets": _balanco(share=balance_share_max_for(Strategy.CUTTING) + 0.01)}, "param_out_of_range:balance_share"),
        ("bulking", {"manual_targets": _balanco(share=balance_share_max_for(Strategy.BULKING) + 0.01)}, "param_out_of_range:balance_share"),
        ("cutting", {"manual_targets": _balanco(share=0)}, "param_out_of_range:balance_share"),
        ("cutting", {"manual_targets": _balanco(share="x")}, "param_out_of_range:balance_share"),
        ("cutting", {"manual_targets": _balanco(gordura=-1)}, "param_out_of_range:fat_g_per_kg"),
        ("maintenance", {}, f"{pl.ERR_PARAM_NOT_APPLICABLE}:balance_share"),
        ("cutting", {"manual_targets": {pl.CALORIE_BALANCE_KEY: {"share": 0.1}}}, f"{pl.ERR_BALANCE_INCOMPLETE}:fat_g_per_kg"),
        ("cutting", {"manual_targets": {pl.CALORIE_BALANCE_KEY: {"fat_g_per_kg": 0.8}}}, f"{pl.ERR_BALANCE_INCOMPLETE}:balance_share"),
        ("cutting", {"manual_targets": {pl.CALORIE_BALANCE_KEY: {"share": 0.1, "fat_g_per_kg": 0.8, "x": 1}}}, "invalid_code:calorie_balance"),
        ("cutting", {"manual_targets": {**_balanco(), "protein_g": 160, "carb_g": 200, "fat_g": 60}}, pl.ERR_BALANCE_WITH_MANUAL),
        ("cutting", {"macro_priority": "high_carb"}, pl.ERR_BALANCE_WITH_PRIORITY),
        ("cutting", {"weekly_rate_share": 0.005}, f"{pl.ERR_BALANCE_REPLACES_FIELD}:weekly_rate_share"),
        ("bulking", {"surplus_share": 0.1}, f"{pl.ERR_BALANCE_REPLACES_FIELD}:surplus_share"),
        ("bulking", {"carb_min_g_per_kg": 3.0}, f"{pl.ERR_BALANCE_REPLACES_FIELD}:carb_min_g_per_kg"),
    ],
)
def test_validacoes_e_incompatibilidades_recusam_com_codigo_rotulado(estrategia, kw, codigo):
    validacao = _plano(estrategia, **kw)
    assert not validacao.ok and codigo in validacao.errors
    assert lb.limitation_label(codigo) != codigo


def test_faixa_da_estrategia_da_gordura_em_g_por_kg_so_avisa():
    validacao = _plano("bulking", manual_targets=_balanco(share=0.1, gordura=0.3))
    assert validacao.ok, validacao.errors
    bloqueios, avisos = pl.calorie_balance_checks(validacao.settings, SUJEITO, _meta(validacao.settings))
    assert "param_out_of_range:fat_g_per_kg" in avisos
    # 0,3 g/kg × 80 kg = 24 g (216 kcal) numa meta de bulking: abaixo do piso de bloqueio da fração de gordura.
    assert f"{pl.ERR_BALANCE_BLOCKED_BELOW}:fat_g_per_kg" in bloqueios


def test_plano_viavel_publica_sem_bloqueio():
    s = _plano(manual_targets=_balanco(share=0.15, gordura=0.9)).settings
    assert pl.calorie_balance_checks(s, SUJEITO, _meta(s))[0] == ()


def test_proteina_e_gordura_acima_da_meta_bloqueiam_a_publicacao_apontando_os_campos():
    validacao = _plano(protein_g_per_kg=2.2, manual_targets=_balanco(share=balance_share_max_for(Strategy.CUTTING), gordura=4.0))
    assert validacao.ok, validacao.errors  # o rascunho salva
    leve = Subject(sex=Sex.FEMALE, age_years=30, height_cm=160, weight_kg=55, body_fat_percent=25, activity_level=ActivityLevel.MODERATE)
    bloqueios, _ = pl.calorie_balance_checks(validacao.settings, leve, _meta(validacao.settings, leve))
    assert bloqueios == tuple(f"{pl.ERR_BALANCE_PROTEIN_FAT_EXCESS}:{campo}" for campo in PROTEIN_FAT_EXCESS_FIELDS)
    assert all(lb.limitation_label(c) != c for c in bloqueios)


def test_sem_peso_ou_sem_gasto_informa_o_dado_que_falta():
    s = _plano().settings
    sem_peso = Subject(sex=Sex.MALE, age_years=30, height_cm=178, weight_kg=None)
    assert pl.calorie_balance_checks(s, sem_peso, None)[0] == (pl.ERR_BALANCE_REQUIRES_WEIGHT,)
    sem_gasto = SimpleNamespace(kcal_target=SimpleNamespace(kcal=None, limitations=("missing_tdee",)))
    assert pl.calorie_balance_checks(s, SUJEITO, sem_gasto)[0] == (pl.ERR_BALANCE_REQUIRES_TDEE,)
    assert pl.calorie_balance_checks(pl.build_plan_settings(strategy="cutting").settings, SUJEITO, None) == ((), ())


def test_projecao_usa_o_ritmo_derivado_do_percentual():
    s = _plano(goal_weight_kg=70).settings
    tdee = 2800.0
    projecao = pl.project_plan_goal(s, SUJEITO, tdee_kcal=tdee, as_of=DIA)
    esperado = weekly_rate_share_for(s.strategy_params(), tdee, SUJEITO.weight_kg, resolved_fat_mass_kg(SUJEITO))
    assert projecao.weekly_rate_share == pytest.approx(esperado)
    assert projecao.weekly_rate_share != pytest.approx(CUT_WEEKLY_RATE_SHARE_DEFAULT)


def test_ciclo_com_compensacao_avisa_que_a_gordura_em_g_por_kg_fica_fixa():
    s = _plano(cycle_days={str(d): "normal" for d in range(7)} | {"0": "high", "3": "low"}, cycle_policy="fat_compensation").settings
    _erros, avisos = pl.check_cycle_floors(s, SUJEITO)
    assert "fat_compensation_ignored_fat_g_per_kg" in avisos


# --- Viabilidade também no dia de descanso (revisão da #372) ---------------------------------------------------------

PESADO = Subject(sex=Sex.MALE, age_years=30, height_cm=180, weight_kg=90, body_fat_percent=18, activity_level=ActivityLevel.MODERATE)


def _treino(settings, kcal, sujeito=PESADO):
    params = settings.plan_params()
    contexto = DayContext(day=DIA, is_training_day=True, training_kcal_reported=kcal)
    return compute_daily_target(sujeito, params, contexto)


def _corte_pesado(**kw):
    # L94: antes fração 0,25 e gordura 1,5 g/kg; no teto único 0,20 o descanso só passa da meta com gordura 1,8 g/kg.
    validacao = _plano(protein_g_per_kg=2.4, manual_targets=_balanco(share=balance_share_max_for(Strategy.CUTTING), gordura=1.8), **kw)
    assert validacao.ok, validacao.errors
    return validacao.settings


def test_viavel_hoje_e_inviavel_no_descanso_bloqueia_com_o_codigo_do_descanso():
    s = _corte_pesado(tdee_mode="explicit_training")
    hoje = _treino(s, 1500)
    assert pl.calorie_balance_checks(s, PESADO, hoje)[0] == ()  # só hoje: a conta fecha
    descanso = _meta(s, PESADO)
    assert descanso.macros.protein_fat_excess_kcal is not None  # premissa: no descanso P + G passam da meta
    bloqueios, _ = pl.calorie_balance_checks(s, PESADO, hoje, rest_day=DIA)
    assert bloqueios == tuple(f"{pl.ERR_BALANCE_PROTEIN_FAT_EXCESS_REST_DAY}:{c}" for c in PROTEIN_FAT_EXCESS_FIELDS)
    assert all(lb.limitation_label(c) != c and "sem treino" in lb.limitation_label(c) for c in bloqueios)


def test_viavel_nos_dois_nao_bloqueia():
    s = _plano(manual_targets=_balanco(share=0.15, gordura=0.9), tdee_mode="explicit_training").settings
    assert pl.calorie_balance_checks(s, SUJEITO, _treino(s, 600, SUJEITO), rest_day=DIA)[0] == ()


def test_inviavel_nos_dois_nao_duplica():
    s = _corte_pesado(tdee_mode="explicit_training")
    descanso = _meta(s, PESADO)
    bloqueios, _ = pl.calorie_balance_checks(s, PESADO, descanso, rest_day=DIA)
    assert bloqueios == tuple(f"{pl.ERR_BALANCE_PROTEIN_FAT_EXCESS}:{c}" for c in PROTEIN_FAT_EXCESS_FIELDS)


@pytest.mark.parametrize("share,gordura", [(0.15, 0.9), (balance_share_max_for(Strategy.CUTTING), 1.5), (0.1, 0.3)])
def test_gasto_que_nao_varia_por_dia_da_o_mesmo_resultado_de_antes(share, gordura):
    s = _plano(protein_g_per_kg=2.2, manual_targets=_balanco(share=share, gordura=gordura)).settings
    meta = _meta(s, PESADO)
    assert pl.calorie_balance_checks(s, PESADO, meta, rest_day=DIA) == pl.calorie_balance_checks(s, PESADO, meta)


LEVE = Subject(sex=Sex.FEMALE, age_years=30, height_cm=165, weight_kg=70, body_fat_percent=25, activity_level=ActivityLevel.MODERATE)


def _adaptativo_com_gasto(settings, kcal):
    """Meta de hoje no adaptativo com o gasto aprendido `kcal` (como o serviço monta com o histórico)."""
    params = settings.plan_params()
    inicial = adaptive_energy.bootstrap_only_estimate(DIA, _meta(settings, LEVE).bmr.kcal)
    aprendida = replace(inicial, estimated_kcal=kcal, base_kcal=kcal, bootstrap=False, confidence=1.0)
    return compute_daily_target(LEVE, params, DayContext(day=DIA, energy_estimate=aprendida))


def test_adaptativo_nao_confere_o_descanso_pela_estimativa_inicial():
    s = _plano(protein_g_per_kg=2.4, manual_targets=_balanco(share=balance_share_max_for(Strategy.CUTTING), gordura=1.5), tdee_mode="adaptive_balance").settings
    hoje = _adaptativo_com_gasto(s, 2600.0)
    assert pl.calorie_balance_checks(s, LEVE, hoje)[0] == ()  # hoje, com o gasto aprendido, a conta fecha
    pelo_bootstrap = _meta(s, LEVE)  # caminho antigo: descanso sem a estimativa = TMB × fator
    assert pl.calorie_balance_checks(s, LEVE, pelo_bootstrap)[0] != ()  # premissa: por essa base bloquearia
    bloqueios, _ = pl.calorie_balance_checks(s, LEVE, hoje, rest_day=DIA)
    assert not any("_rest_day" in c for c in bloqueios)
    assert bloqueios == ()


def test_adaptativo_inviavel_hoje_continua_bloqueando_sem_codigo_do_descanso():
    s = _plano(protein_g_per_kg=2.4, manual_targets=_balanco(share=balance_share_max_for(Strategy.CUTTING), gordura=1.5), tdee_mode="adaptive_balance").settings
    hoje = _adaptativo_com_gasto(s, 1800.0)
    bloqueios, _ = pl.calorie_balance_checks(s, LEVE, hoje, rest_day=DIA)
    assert bloqueios == tuple(f"{pl.ERR_BALANCE_PROTEIN_FAT_EXCESS}:{c}" for c in PROTEIN_FAT_EXCESS_FIELDS)


@pytest.mark.parametrize("rotina", [None, "sedentary", "light"])
def test_automatico_pelo_intervals_confere_o_descanso_pela_rotina(rotina):
    kw = {"activity_level": rotina} if rotina else {}
    s = _corte_pesado(tdee_mode="auto_intervals", **kw)
    params = s.plan_params()
    hoje = compute_daily_target(
        PESADO, params, DayContext(day=DIA, is_training_day=True, training_kcal_reported=1500, intervals_in_sync=True)
    )
    assert pl.calorie_balance_checks(s, PESADO, hoje)[0] == ()  # só hoje: a conta fecha
    bloqueios, _ = pl.calorie_balance_checks(s, PESADO, hoje, rest_day=DIA)
    assert bloqueios == tuple(f"{pl.ERR_BALANCE_PROTEIN_FAT_EXCESS_REST_DAY}:{c}" for c in PROTEIN_FAT_EXCESS_FIELDS)


def test_automatico_pelo_intervals_a_rotina_muda_o_resultado_do_descanso():
    """Mesma configuração: a rotina leve fecha a conta no descanso e a sedentária não (prova que a rotina é lida)."""
    resultado = {}
    for rotina in ("light", "sedentary"):
        validacao = _plano(
            protein_g_per_kg=2.4, manual_targets=_balanco(share=0.15, gordura=1.5), tdee_mode="auto_intervals",
            activity_level=rotina,
        )
        assert validacao.ok, validacao.errors
        s = validacao.settings
        params = s.plan_params()
        hoje = compute_daily_target(
            PESADO, params, DayContext(day=DIA, is_training_day=True, training_kcal_reported=1500, intervals_in_sync=True)
        )
        assert pl.calorie_balance_checks(s, PESADO, hoje)[0] == ()  # só hoje: a conta fecha nas duas
        descanso = compute_daily_target(PESADO, params, rest_day_context(params.tdee_mode, DIA))
        resultado[rotina] = (descanso.macros.kcal, pl.calorie_balance_checks(s, PESADO, hoje, rest_day=DIA)[0])
    assert resultado["light"][0] > resultado["sedentary"][0]  # premissa: a rotina muda o alvo do descanso
    assert not any("_rest_day" in c for c in resultado["light"][1]) and resultado["light"][1] == ()
    esperados = tuple(f"{pl.ERR_BALANCE_PROTEIN_FAT_EXCESS_REST_DAY}:{c}" for c in PROTEIN_FAT_EXCESS_FIELDS)
    assert resultado["sedentary"][1] == esperados


def test_ciclo_que_varia_as_kcal_com_o_modo_avisa():
    ciclo = {str(d): "normal" for d in range(7)} | {"0": "high", "3": "low"}
    s = _plano(cycle_days=ciclo).settings
    assert pl.WARN_BALANCE_WITH_CYCLE in pl.check_cycle_floors(s, SUJEITO)[1]
    assert lb.limitation_label(pl.WARN_BALANCE_WITH_CYCLE) != pl.WARN_BALANCE_WITH_CYCLE
    compensa = _plano(cycle_days=ciclo, cycle_policy="fat_compensation").settings
    assert pl.WARN_BALANCE_WITH_CYCLE not in pl.check_cycle_floors(compensa, SUJEITO)[1]
    sem_modo = pl.build_plan_settings(strategy="cutting", cycle_days=ciclo).settings
    assert pl.WARN_BALANCE_WITH_CYCLE not in pl.check_cycle_floors(sem_modo, SUJEITO)[1]


def test_rotulos_novos_do_modo():
    for codigo in ("param_out_of_range:balance_share", "balance_share_ignored_phase", "calorie_balance_no_auto_proposal"):
        assert lb.limitation_label(codigo) != codigo
    assert "fonte" not in lb.limitation_label("param_out_of_range:balance_share")


def test_espelho_exporta_a_palavra_da_direcao_nas_estrategias_do_teto():
    from app.domain.nutrition import export_for_frontend

    bloco = export_for_frontend()["form_ranges"]["calorie_balance"]
    assert set(bloco["direction_labels"]) == set(bloco["share_max"])
    assert bloco["direction_labels"] == {s.value: lb.BALANCE_DIRECTION_LABELS[s] for s in (Strategy.CUTTING, Strategy.BULKING)}
