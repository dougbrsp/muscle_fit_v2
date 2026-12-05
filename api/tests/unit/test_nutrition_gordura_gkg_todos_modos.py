"""#450: gordura em g/kg de nível de plano em qualquer estratégia (inclusive Ritmo de perda), sem `calorie_balance`."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from app.domain.nutrition import labels as lb
from app.domain.nutrition import plan as pl
from app.domain.nutrition.anthropometrics import ActivityLevel, Sex, Subject
from app.domain.nutrition import weekly_checkin as wc
from app.domain.nutrition.daily_target import DayContext, compute_daily_target, rest_day_context
from app.domain.nutrition.macros import PROTEIN_FAT_EXCESS_FIELDS, macro_split
from app.nutrition_plans import _calorie_balance_reference

DIA = date(2026, 1, 5)
PESADO = Subject(sex=Sex.MALE, age_years=30, height_cm=180, weight_kg=90, body_fat_percent=18, activity_level=ActivityLevel.MODERATE)
GKG = pl.PLAN_FAT_G_PER_KG_KEY


def _plano(estrategia="cutting", gordura=0.8, **kw):
    mt = kw.pop("manual_targets", {GKG: gordura} if gordura is not None else None)
    return pl.build_plan_settings(strategy=estrategia, protein_g_per_kg=kw.pop("protein_g_per_kg", 2.0), manual_targets=mt, **kw)


def _meta(settings, sujeito=PESADO):
    params = settings.plan_params()
    return compute_daily_target(sujeito, params, rest_day_context(params.tdee_mode, DIA))


@pytest.mark.parametrize("estrategia", ["cutting", "bulking", "maintenance"])
def test_exemplo_da_issue_2200_kcal_90kg(estrategia):
    s = _plano(estrategia).settings
    m = macro_split(2200, s.strategy_params(), weight_kg=90)
    assert (m.protein_g, m.fat_g, m.carb_g) == (180.0, pytest.approx(72.0), pytest.approx(208.0))
    assert not m.limitations


def test_ritmo_de_perda_mantem_o_ritmo_e_usa_gramas_por_kg():
    v = _plano("cutting", weekly_rate_share=0.006)
    assert v.ok, v.errors
    s = v.settings
    assert s.weekly_rate_share == 0.006 and s.calorie_balance is None and s.manual_macros is None
    macros = _meta(s).macros
    assert macros.fat_g == pytest.approx(0.8 * 90) and macros.protein_g == pytest.approx(180.0)
    kcal = macros.kcal
    assert macros.carb_g == pytest.approx((kcal - 4 * 180 - 9 * 72) / 4)


def test_salvar_e_reabrir_preserva_a_unidade_e_o_valor_com_decimais():
    s = _plano(gordura=0.85).settings
    gravado = s.manual_targets_json()
    assert gravado == {GKG: 0.85}
    relido = pl.build_plan_settings(
        strategy="cutting", protein_g_per_kg=s.protein_g_per_kg, fat_kcal_share=s.fat_kcal_share,
        weekly_rate_share=s.weekly_rate_share, manual_targets=gravado,
    )
    assert relido.ok and relido.settings == s and relido.settings.fingerprint_dict() == s.fingerprint_dict()
    assert s.to_dict()[GKG] == 0.85 and s.to_dict()["manual_targets"] is None


def test_plano_em_percentual_ou_com_calorie_balance_le_e_calcula_identico():
    pct = pl.build_plan_settings(strategy="cutting", fat_kcal_share=0.27).settings
    assert pct.fat_g_per_kg is None and pct.manual_targets_json() is None
    assert GKG not in pct.to_dict() and GKG not in pct.fingerprint_dict()
    assert pct.strategy_params().fat_g_per_kg is None
    antigo = {pl.CALORIE_BALANCE_KEY: {"share": 0.075, "fat_g_per_kg": 0.85}}
    cb = pl.build_plan_settings(strategy="cutting", manual_targets=antigo).settings
    assert cb.fat_g_per_kg is None and cb.manual_targets_json() == antigo
    assert cb.strategy_params().fat_g_per_kg == 0.85 and cb.strategy_params().balance_share == 0.075
    assert _preview_ref(cb) == {**cb.calorie_balance.to_dict(), "protein_g_per_kg": cb.protein_g_per_kg,
                                "tdee_kcal": None, "weight_kg": 90, "weight_date": None}


def _preview_ref(settings):
    comp = SimpleNamespace(
        settings=settings, target=SimpleNamespace(tdee=SimpleNamespace(kcal=None)),
        subject=SimpleNamespace(subject=PESADO, weight_date=None),
    )
    return _calorie_balance_reference(comp)


def test_previa_expoe_gordura_proteina_peso_de_referencia():
    ref = _preview_ref(_plano().settings)
    assert ref[GKG] == 0.8 and ref["protein_g_per_kg"] == 2.0 and ref["weight_kg"] == 90 and "share" not in ref
    assert _preview_ref(pl.build_plan_settings(strategy="cutting").settings) is None


@pytest.mark.parametrize("valor", [0, -1, "x", True])
def test_valor_invalido_recusa_com_codigo_de_faixa(valor):
    assert f"param_out_of_range:{pl.FIELD_FAT_G_PER_KG}" in _plano(gordura=valor).errors


def test_incompatibilidades_nao_sao_silenciosas():
    bal = {pl.CALORIE_BALANCE_KEY: {"share": 0.1, "fat_g_per_kg": 0.8}, GKG: 0.8}
    assert pl.ERR_FAT_G_PER_KG_WITH_BALANCE_OR_MANUAL in _plano(manual_targets=bal).errors
    man = {"protein_g": 160, "carb_g": 200, "fat_g": 60, GKG: 0.8}
    assert pl.ERR_FAT_G_PER_KG_WITH_BALANCE_OR_MANUAL in _plano(manual_targets=man).errors
    assert pl.ERR_FAT_G_PER_KG_WITH_PRIORITY in _plano(macro_priority="high_carb").errors
    for codigo in (pl.ERR_FAT_G_PER_KG_WITH_BALANCE_OR_MANUAL, pl.ERR_FAT_G_PER_KG_WITH_PRIORITY):
        assert lb.limitation_label(codigo) != codigo


def test_viavel_publica_e_inviavel_bloqueia_apontando_os_campos():
    ok = _plano().settings
    assert pl.calorie_balance_checks(ok, PESADO, _meta(ok))[0] == ()
    s = _plano(protein_g_per_kg=2.4, gordura=2.5).settings  # 216 g + 225 g passam da meta do cutting
    macros = _meta(s).macros
    assert macros.carb_g == 0 and macros.protein_fat_excess_kcal is not None  # nada de carbo negativo nem ajuste silencioso
    bloqueios, _ = pl.calorie_balance_checks(s, PESADO, _meta(s))
    assert bloqueios == tuple(f"{pl.ERR_BALANCE_PROTEIN_FAT_EXCESS}:{c}" for c in PROTEIN_FAT_EXCESS_FIELDS)


def test_sem_peso_bloqueia_a_publicacao():
    sem_peso = Subject(sex=Sex.MALE, age_years=30, height_cm=180, weight_kg=None, body_fat_percent=18, activity_level=ActivityLevel.MODERATE)
    assert pl.calorie_balance_checks(_plano().settings, sem_peso, None)[0] == (pl.ERR_BALANCE_REQUIRES_WEIGHT,)


def test_ciclo_com_compensacao_avisa_que_foi_ignorada():
    ciclo = {str(d): "normal" for d in range(7)} | {"0": "high", "3": "low"}
    s = _plano(cycle_days=ciclo, cycle_policy="fat_compensation").settings
    _erros, avisos = pl.check_cycle_floors(s, PESADO)
    assert "fat_compensation_ignored_fat_g_per_kg" in avisos
    assert _meta(s).limitations.count("fat_compensation_ignored_fat_g_per_kg") <= 1


def test_chave_presente_com_null_e_erro_nao_volta_a_percentual_em_silencio():
    v = _plano(manual_targets={GKG: None})
    assert f"param_out_of_range:{pl.FIELD_FAT_G_PER_KG}" in v.errors and not v.ok


def test_carbo_minimo_com_gordura_em_gkg_e_recusado_com_codigo_e_rotulo():
    codigo = f"{pl.ERR_FAT_G_PER_KG_REPLACES_FIELD}:carb_min_g_per_kg"
    assert codigo == "fat_g_per_kg_replaces_field:carb_min_g_per_kg"
    assert codigo in _plano("bulking", carb_min_g_per_kg=3.0).errors
    assert lb.limitation_label(codigo) != codigo
    ok = _plano("bulking")  # sem informar: passa e o padrão não fica gravado
    assert ok.ok and ok.settings.carb_min_g_per_kg is None


def test_dia_sem_treino_em_gkg_bloqueia_com_codigo_rest_day():
    s = _plano("cutting", protein_g_per_kg=2.4, gordura=1.8, tdee_mode="explicit_training").settings
    hoje = compute_daily_target(PESADO, s.plan_params(), DayContext(day=DIA, is_training_day=True, training_kcal_reported=1500))
    assert pl.calorie_balance_checks(s, PESADO, hoje)[0] == ()
    bloqueios, _ = pl.calorie_balance_checks(s, PESADO, hoje, rest_day=DIA)
    assert bloqueios == tuple(f"{pl.ERR_BALANCE_PROTEIN_FAT_EXCESS_REST_DAY}:{c}" for c in PROTEIN_FAT_EXCESS_FIELDS)


def test_checkin_semanal_preserva_a_chave_em_gkg():
    s = _plano("cutting", gordura=0.85).settings
    assert wc._builder_args(s)["manual_targets"] == {GKG: 0.85}
    v = wc.apply_changes(s, {"protein_g_per_kg": 2.2})
    assert not v.errors and v.settings.fat_g_per_kg == 0.85 and v.settings.manual_targets_json() == {GKG: 0.85}
