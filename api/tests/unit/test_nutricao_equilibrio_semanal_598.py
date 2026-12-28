"""#598: equilíbrio semanal do plano alimentar (ADR 0085). Dono: `weekly_balance`."""

from __future__ import annotations

import importlib.util
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from app import nutrition_targets_service as svc
from app.nutrition_energy_service import WeightReading
from app.domain.nutrition import plan as plan_mod
from app.domain.nutrition import weekly_balance as wb
from app.domain.nutrition.daily_target import SessionFacts
from app.domain.nutrition.subject import Reading, SubjectSeries

SEG = date(2026, 12, 14)
SEMANA = [SEG + timedelta(days=i) for i in range(7)]


def _dias(gastos, deficit=300.0, **kw):
    return [wb.DayInput(d, g, g - deficit, **kw) for d, g in zip(SEMANA, gastos)]


GASTOS = [3250, 2210, 3250, 2210, 3250, 2210, 3250]  # 4 treinos, 3 descansos


def test_exemplo_da_issue_e_soma_fecha():
    dist = wb.distribute(_dias(GASTOS))
    assert round(dist.mean_target_kcal) == 2504
    assert dist.days[0].kcal in (2727, 2728) and dist.days[1].kcal == 2207  # o resíduo de 1 kcal vai a um dia de treino
    assert abs(sum(d.kcal for d in dist.days) - dist.weekly_target_kcal) < 1.0
    assert round(dist.mean_expenditure_kcal) == 2804


def test_piso_corta_e_redistribui_aos_demais():
    dist = wb.distribute(_dias(GASTOS, min_kcal=2300.0))
    descansos = [d for d in dist.days if d.expenditure_kcal == 2210]
    assert all(d.kcal == 2300 and d.floor_applied for d in descansos)
    assert all(d.kcal < 2727 for d in dist.days if d.expenditure_kcal == 3250)  # o excedente saiu dos treinos
    assert abs(sum(d.kcal for d in dist.days) - dist.weekly_target_kcal) < 1.0
    assert dist.limitations == ()


def test_teto_corta_e_redistribui_aos_demais():
    dist = wb.distribute(_dias(GASTOS, max_kcal=2600.0))
    assert all(d.kcal == 2600 and d.cap_applied for d in dist.days if d.expenditure_kcal == 3250)
    assert all(d.kcal > 2207 for d in dist.days if d.expenditure_kcal == 2210)
    assert abs(sum(d.kcal for d in dist.days) - dist.weekly_target_kcal) < 1.0


def test_inviavel_nao_quebra_e_avisa():
    dist = wb.distribute(_dias(GASTOS, min_kcal=3000.0))  # piso acima da média: não fecha
    assert wb.LIMIT_WEEKLY_BALANCE_INFEASIBLE in dist.limitations
    assert all(d.kcal == 3000 for d in dist.days)


def test_dias_passados_congelados_e_resto_fecha():
    base = _dias(GASTOS)
    entradas = [replace(d, fixed_kcal=2950.0) if i < 3 else d for i, d in enumerate(base)]
    dist = wb.distribute(entradas)
    assert [d.kcal for d in dist.days[:3]] == [2950, 2950, 2950]
    assert abs(sum(d.kcal for d in dist.days) - dist.weekly_target_kcal) < 1.0
    livres = dist.days[3:]
    assert livres[1].kcal > livres[0].kcal  # treino (gasto maior) segue com alvo maior


def test_validacao_das_faixas():
    assert wb.validate_limits(None, None) == (None, None, ())
    assert wb.validate_limits(1800, 3000)[2] == ()
    assert wb.validate_limits(500, None)[2] == (wb.ERR_WEEKLY_BALANCE_FLOOR_OUT_OF_RANGE,)
    assert wb.validate_limits(3000, 2000)[2] == (wb.ERR_WEEKLY_BALANCE_CAP_BELOW_FLOOR,)


def test_modo_fator_incluido_e_manual_ignoram_a_chave():
    assert wb.applies("explicit_training", True)
    assert not wb.applies("included_in_factor", True)
    assert not wb.applies("explicit_training", True, manual_macros=True)
    assert not wb.applies("explicit_training", False)


def _settings(**kw):
    v = plan_mod.build_plan_settings(strategy=kw.pop("strategy", "cutting"), tdee_mode=kw.pop("mode", "explicit_training"), activity_level="moderate", **kw)
    assert v.ok, v.errors
    return v.settings


def test_chave_so_entra_no_hash_quando_ligada():
    assert "weekly_balance" not in _settings().fingerprint_dict()
    ligada = _settings(weekly_balance=True, weekly_balance_floor_kcal=1800)
    assert ligada.fingerprint_dict()["weekly_balance"] is True
    assert ligada.fingerprint_dict()["weekly_balance_floor_kcal"] == 1800
    erro = plan_mod.build_plan_settings(strategy="cutting", weekly_balance=True, weekly_balance_floor_kcal=10)
    assert wb.ERR_WEEKLY_BALANCE_FLOOR_OUT_OF_RANGE in erro.errors


def _entradas(stored=None):
    series = SubjectSeries(
        sex="male", birth_date=date(1990, 1, 1), height_cm=180.0, activity_level="moderate",
        weight=(WeightReading(90.0, date(2026, 12, 1), None, None),),
        bioimpedance_body_fat=(Reading(15.0, date(2026, 12, 1)),),
    )
    sessoes = {d: [SessionFacts(calories_kcal=500.0, duration_seconds=3600, start=datetime.combine(d, datetime.min.time()))]
               for d in (SEMANA[0], SEMANA[2], SEMANA[4], SEMANA[6])}
    return svc.UserInputs(series=series, sessions=sessoes, balance_loaded=True, stored_kcal=stored or {})


def test_servico_chave_desligada_identica_ao_dia_isolado():
    entradas, hoje = _entradas(), SEMANA[0]
    settings = _settings()
    a = svc.compute_day(entradas, settings, SEMANA[0], hoje)
    assert a.weekly_balance is None and a.target.kcal_target.kcal == svc.compute_day_raw(entradas, settings, SEMANA[0], hoje).target.kcal_target.kcal


def test_servico_equilibrada_fecha_semana_e_expoe_bloco():
    entradas, hoje = _entradas(), SEMANA[0]
    settings = _settings(weekly_balance=True)
    dias = [svc.compute_day(entradas, settings, d, hoje) for d in SEMANA]
    bruto = [svc.compute_day_raw(entradas, settings, d, hoje).target.kcal_target.kcal for d in SEMANA]
    assert abs(sum(c.target.kcal_target.kcal for c in dias) - sum(bruto)) < 7
    bloco = dias[0].weekly_balance
    assert {"mean_expenditure_kcal", "mean_target_kcal", "floor_kcal", "cap_kcal", "days"} <= set(bloco)
    assert len(bloco["days"]) == 7 and {"local_date", "tdee_kcal", "kcal", "floor_applied", "cap_applied"} <= set(bloco["days"][0])
    assert svc.day_public(dias[0], hoje)["weekly_balance"] == bloco
    assert max(c.target.kcal_target.kcal for c in dias) - min(c.target.kcal_target.kcal for c in dias) < max(bruto) - min(bruto)


def test_servico_modo_fator_incluido_ignora_a_chave():
    entradas, hoje = _entradas(), SEMANA[0]
    comp = svc.compute_day(entradas, _settings(mode="included_in_factor", weekly_balance=True), SEMANA[1], hoje)
    assert comp.weekly_balance is None


CICLO = {"0": "high", "1": "low", "2": "normal", "3": "normal", "4": "high", "5": "low", "6": "low"}


def _kcal_final(comps):
    return [c.target.macros.kcal for c in comps]


def test_servico_dia_passado_mantem_gravado_e_ciclo_por_cima():
    hoje = SEMANA[3]
    entradas = _entradas(stored={d: 2950.0 for d in SEMANA[:3]})  # alvo PRÉ-ciclo gravado
    com = [svc.compute_day(entradas, _settings(strategy="maintenance", weekly_balance=True, cycle_days=CICLO), d, hoje) for d in SEMANA]
    sem = [svc.compute_day(entradas, _settings(strategy="maintenance", weekly_balance=True), d, hoje) for d in SEMANA]
    assert com[0].weekly_balance["days"][0]["fixed"] and com[0].weekly_balance["days"][0]["kcal"] == 2950
    assert com[0].target.kcal_target.kcal == sem[0].target.kcal_target.kcal == 2950  # o ciclo não mexe no alvo da estratégia
    assert abs(sum(_kcal_final(com)) - sum(_kcal_final(sem))) < 3  # a soma semanal fecha: base única do ciclo (`_cycle_base`)
    assert com[0].target.macros.carb_g > com[1].target.macros.carb_g  # alto > baixo


def _entradas_modelo(com_historico=True, dias_modelo=frozenset({0, 2, 4, 6}), minutos=None):
    """Semana atual SEM nenhuma sessão; as 4 semanas anteriores treinaram seg/qua/sex/dom."""
    base = _entradas()
    sessoes = {}
    if com_historico:
        for d in (SEMANA[0], SEMANA[2], SEMANA[4], SEMANA[6]):
            for k in range(1, wb.WEEKLY_BALANCE_HISTORY_WEEKS + 1):
                dia = d - timedelta(weeks=k)
                sessoes[dia] = [SessionFacts(calories_kcal=500.0, duration_seconds=3600, start=datetime.combine(dia, datetime.min.time()))]
    return replace(base, sessions=sessoes, model_weekdays=dias_modelo, model_minutes=minutos or {})


def _tdee_dos_dias(entradas, hoje, **kw):
    settings = _settings(weekly_balance=True, **kw)
    comps = [svc.compute_day(entradas, settings, d, hoje) for d in SEMANA]
    return comps, [d["tdee_kcal"] for d in comps[0].weekly_balance["days"]]


def test_treino_futuro_pela_media_do_historico_antes_de_treinar():
    comps, gastos = _tdee_dos_dias(_entradas_modelo(), SEMANA[0])
    assert gastos[2] > gastos[1] and gastos[4] > gastos[3]  # qua/sex (treino) > ter/qui (descanso), sem sessão na semana
    kcal = [d["kcal"] for d in comps[0].weekly_balance["days"]]
    assert kcal[2] > kcal[1]
    assert abs(sum(kcal) - comps[0].weekly_balance["weekly_target_kcal"]) < 2
    assert wb.LIMIT_WEEKLY_BALANCE_NO_FORECAST not in [i["code"] for i in comps[0].weekly_balance["limitations"]]


def test_treino_futuro_sem_historico_usa_o_previsto_pelos_minutos_do_slot():
    entradas = _entradas_modelo(com_historico=False, minutos={0: 60.0, 2: 60.0, 4: 60.0, 6: 60.0})
    _, gastos = _tdee_dos_dias(entradas, SEMANA[0])
    assert gastos[2] > gastos[1]  # treino: previsto do motor; descanso: gasto base


def test_modelo_sem_dia_da_semana_nao_preve_e_rotula():
    comps, gastos = _tdee_dos_dias(_entradas_modelo(dias_modelo=None), SEMANA[0])
    assert gastos[2] == gastos[1]
    assert wb.LIMIT_WEEKLY_BALANCE_NO_FORECAST in [i["code"] for i in comps[0].weekly_balance["limitations"]]


def test_previsao_do_dono_treino_com_treino_descanso_com_descanso():
    hoje = SEMANA[2]
    ontem, antes = hoje - timedelta(days=1), hoje - timedelta(days=2)
    f = wb.forecast_expenditure(True, [(antes, True, 3000.0), (antes, False, 2000.0), (ontem, True, 3200.0)], hoje)
    assert (f.source, f.tdee_kcal) == (wb.FORECAST_HISTORY, 3100.0)
    assert wb.forecast_expenditure(False, [(ontem, True, 3000.0)], hoje) == wb.Forecast(wb.FORECAST_BASE)
    # sem histórico: treino com minutos no slot = previsto; adaptativo ou sem minutos = gasto base
    assert wb.forecast_expenditure(True, [], hoje, planned_minutes=60.0) == wb.Forecast(wb.FORECAST_PLANNED, planned_minutes=60.0)
    assert wb.forecast_expenditure(True, [], hoje, is_adaptive=True, planned_minutes=60.0) == wb.Forecast(wb.FORECAST_BASE)
    assert wb.forecast_expenditure(True, [], hoje) == wb.Forecast(wb.FORECAST_BASE)
    assert wb.needs_forecast(SEMANA[3], hoje, False, False, False)
    assert wb.needs_forecast(hoje, hoje, False, True, False) and not wb.needs_forecast(hoje, hoje, True, True, False)
    assert not wb.needs_forecast(SEMANA[1], hoje, False, True, False)


def test_previsao_ignora_historico_de_hoje_em_diante():
    hoje = SEMANA[2]
    f = wb.forecast_expenditure(True, [(hoje, True, 9000.0), (hoje + timedelta(days=1), True, 9000.0), (hoje - timedelta(days=7), True, 3000.0)], hoje)
    assert f.tdee_kcal == 3000.0


def test_minutos_planejados_por_dia_da_semana_soma_treinos_e_ignora_descanso():
    slots = [(1, True, 30.0), (1, True, 20.0), (2, False, 60.0), (7, True, 45.0), (None, True, 10.0)]
    assert wb.planned_minutes_by_weekday(slots) == (50.0, 0.0, 0.0, 0.0, 0.0, 0.0, 45.0)


def test_semana_toda_passada_nao_emite_inviavel_e_fecha_nos_gravados():
    entradas = [replace(d, fixed_kcal=2950.0 + i) for i, d in enumerate(_dias(GASTOS))]
    dist = wb.distribute(entradas)
    assert dist.limitations == () and dist.weekly_target_kcal == sum(2950.0 + i for i in range(7))
    assert [d.kcal for d in dist.days] == [2950.0 + i for i in range(7)]


def test_servico_semana_inteira_passada_sem_inviavel_com_gravado_diferente_do_bruto():
    entradas, hoje = _entradas(stored={d: 2950.0 for d in SEMANA}), SEMANA[0] + timedelta(days=7)
    settings = _settings(weekly_balance=True)
    comps = [svc.compute_day(entradas, settings, d, hoje) for d in SEMANA]
    bloco = comps[0].weekly_balance
    assert wb.LIMIT_WEEKLY_BALANCE_INFEASIBLE not in [i["code"] for i in bloco["limitations"]]
    assert bloco["weekly_target_kcal"] == 7 * 2950 and [c.target.kcal_target.kcal for c in comps] == [2950.0] * 7


def test_sem_folga_em_nenhum_dia_livre_o_residuo_nao_e_aplicado():
    dias = [wb.DayInput(d, 2000.4, 1700.4, max_kcal=1700.4) for d in SEMANA]  # alvo 1700,4: arredonda a 1700, sobram 2,8
    dist = wb.distribute(dias)
    assert [d.kcal for d in dist.days] == [1700.0] * 7  # nenhum recebe o ajuste (estouraria o teto)
    assert abs(sum(d.kcal for d in dist.days) - dist.weekly_target_kcal) <= 0.5 * len(dias)  # tolerância documentada


def test_falha_na_leitura_do_modelo_tem_sinal_proprio_e_rotulo(monkeypatch, caplog):
    def quebra(user_id):
        raise RuntimeError("boom")

    monkeypatch.setattr(svc, "load_template_slots", quebra)
    with caplog.at_level("WARNING"):
        assert svc._model_weekdays(1) == (None, {}, True, None)
    assert any(r.exc_info for r in caplog.records)
    entradas = replace(_entradas_modelo(dias_modelo=None), model_failed=True)
    comp = svc.compute_day(entradas, _settings(weekly_balance=True), SEMANA[1], SEMANA[0])
    itens = comp.weekly_balance["limitations"]
    codigos = [i["code"] for i in itens]
    assert wb.LIMIT_WEEKLY_BALANCE_FORECAST_UNAVAILABLE in codigos and wb.LIMIT_WEEKLY_BALANCE_NO_FORECAST not in codigos
    assert all(i["label"] for i in itens)


def test_modelo_sem_dias_via_leitura_ok_nao_marca_falha(monkeypatch):
    monkeypatch.setattr(svc, "load_template_slots", lambda uid: [(None, True, 30.0)])
    assert svc._model_weekdays(1) == (None, {}, False, None)
    monkeypatch.setattr(svc, "load_template_slots", lambda uid: [(1, True, 30.0), (3, False, 0.0)])
    assert svc._model_weekdays(1) == (frozenset({0}), {0: 30.0, 1: 0.0, 2: 0.0, 3: 0.0, 4: 0.0, 5: 0.0, 6: 0.0}, False, None)


def test_residuo_de_arredondamento_respeita_piso_e_teto():
    dias = [replace(d, max_kcal=2504.0 if i == 0 else None) for i, d in enumerate(_dias(GASTOS))]
    dist = wb.distribute(dias)
    assert dist.days[0].kcal <= 2504 and abs(sum(d.kcal for d in dist.days) - dist.weekly_target_kcal) < 1


def test_gasto_medio_e_dos_dias_em_aberto():
    base = _dias(GASTOS)
    entradas = [replace(d, fixed_kcal=2950.0) if i < 3 else d for i, d in enumerate(base)]
    assert wb.distribute(entradas).mean_expenditure_kcal == sum(GASTOS[3:]) / 4


def test_limites_do_dia_pelo_dono_piso_tmb_e_cutting():
    from app.domain.nutrition.strategy import CUT_MAX_DEFICIT_SHARE, Strategy
    piso, teto = wb.day_limits(Strategy.CUTTING, 3000.0, 1800.0, None, None)
    assert piso == 3000.0 * (1.0 - CUT_MAX_DEFICIT_SHARE) and teto is None  # o mínimo diário da estratégia vence a TMB
    assert wb.day_limits(Strategy.CUTTING, 3000.0, 1800.0, 2400.0, 2900.0) == (2400.0, 2900.0)
    assert wb.day_limits(Strategy.MAINTENANCE, 3000.0, None, None, None)[1] is None


def test_servico_piso_padrao_tmb_e_piso_configurado():
    hoje, entradas = SEMANA[0], _entradas()
    padrao = svc.compute_day(entradas, _settings(weekly_balance=True), hoje, hoje)
    assert padrao.weekly_balance["floor_kcal"] >= round(padrao.target.bmr.kcal)
    alto = svc.compute_day(entradas, _settings(weekly_balance=True, weekly_balance_floor_kcal=2600), hoje, hoje)
    assert alto.weekly_balance["floor_kcal"] >= 2600


def test_chave_desligada_replay_e_hash_identicos():
    hoje = SEMANA[2]
    entradas = _entradas_modelo()
    settings = _settings()
    for d in SEMANA:
        ligado = svc.compute_day(entradas, settings, d, hoje)
        cru = svc.compute_day_raw(entradas, settings, d, hoje)
        assert svc.inputs_fingerprint(1, ligado) == svc.inputs_fingerprint(1, cru)
        assert "kcal_override" not in ligado.context.to_dict() and "tdee_override_kcal" not in ligado.context.to_dict()


def test_dia_sem_gasto_volta_isolado_com_limitacao_rotulada():
    entradas = replace(_entradas(), series=SubjectSeries(sex="male", birth_date=date(1990, 1, 1)))
    settings = _settings(weekly_balance=True)
    comp = svc.compute_day(entradas, settings, SEMANA[1], SEMANA[1])
    assert comp.target.kcal_target.kcal == svc.compute_day_raw(entradas, settings, SEMANA[1], SEMANA[1]).target.kcal_target.kcal
    itens = comp.weekly_balance["limitations"]
    assert [i["code"] for i in itens] == [wb.LIMIT_WEEKLY_BALANCE_UNAVAILABLE] and itens[0]["label"]


def test_neat_com_passos_por_dia_dentro_da_distribuicao():
    hoje = SEMANA[3]
    passos = {d: (16000 if i % 2 == 0 else 4000) for i, d in enumerate(SEMANA)}
    entradas = replace(_entradas(), steps=passos, sessions={})
    settings = _settings(mode="neat_steps", weekly_balance=True)
    comps = [svc.compute_day(entradas, settings, d, hoje) for d in SEMANA]
    kcal = [d["kcal"] for d in comps[0].weekly_balance["days"]]
    gastos = [d["tdee_kcal"] for d in comps[0].weekly_balance["days"]]
    assert gastos[0] > gastos[1] and kcal[0] > kcal[1]  # dia de muitos passos recebe mais
    assert abs(sum(kcal) - comps[0].weekly_balance["weekly_target_kcal"]) <= 2


def test_ensure_daily_targets_congelado_nao_regrava_e_passado_em_aberto_recalcula(monkeypatch):
    hoje = SEMANA[3]  # seg e ter congelados (hoje >= dia + 2); qua e qui em aberto
    pre_ciclo = {SEMANA[0]: 2950.0, SEMANA[1]: 2950.0, SEMANA[2]: 2950.0}
    settings = _settings(weekly_balance=True, cycle_days=CICLO)
    entradas = _entradas(stored=pre_ciclo)
    gravados = []

    class Cur:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def execute(self, *a): pass
        def executemany(self, sql, lote): gravados.extend(lote)

    class Conn:
        def cursor(self): return Cur()

    planos = svc.PublishedPlans(refs=(svc.PublishedPlanRef(1, SEMANA[0] - timedelta(days=30), datetime(2026, 1, 1)),), settings={1: settings})
    monkeypatch.setattr(svc, "load_published_plans", lambda cur, uid: planos)
    monkeypatch.setattr(svc, "read_targets", lambda cur, uid, a, b: [])
    monkeypatch.setattr(svc, "load_user_inputs", lambda *a, **k: entradas)
    janela = svc.TargetWindow(SEMANA[0], SEMANA[3], SEMANA[3])
    svc.ensure_daily_targets(Conn(), 1, janela, today=hoje, inputs=entradas)
    dias = [row[svc.UPSERT_COLUMNS.index("local_date")] for row in gravados]
    assert SEMANA[0] not in dias and SEMANA[1] not in dias  # congelados: nada escrito
    assert SEMANA[2] in dias and SEMANA[3] in dias  # quarta (passada em aberto) recalcula
    kcal_qua = gravados[dias.index(SEMANA[2])][svc.UPSERT_COLUMNS.index("kcal_target")]
    assert kcal_qua > 0


def test_migracao_146_idempotente_com_down_e_dryrun():
    spec = importlib.util.spec_from_file_location("m146", Path(svc.__file__).parents[1] / "db" / "migrations" / "146_nutrition_plans_weekly_balance.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    class Db:
        dry_run = False

        def __init__(self, colunas):
            self.colunas, self.sql = colunas, []

        def query(self, sql, params=None):
            if "information_schema.TABLES" in sql:
                return [{"TABLE_NAME": "nutrition_plans"}]
            return [{"TABLE_NAME": "nutrition_plans", "COLUMN_NAME": c, "COLUMN_TYPE": t, "IS_NULLABLE": n} for c, t, n in self.colunas]

        def execute(self, sql, params=None):
            self.sql.append(sql)

    vazio = Db([])
    mod.up(vazio)
    assert len(vazio.sql) == 3 and all(s.startswith("ALTER TABLE nutrition_plans ADD COLUMN") and ";" not in s for s in vazio.sql)
    pronto = Db([("weekly_balance", "tinyint(1)", "NO"), ("weekly_balance_floor_kcal", "int", "YES"), ("weekly_balance_cap_kcal", "int", "YES")])
    mod.up(pronto)
    assert pronto.sql == []
    mod.down(pronto)
    assert len(pronto.sql) == 3 and all("DROP COLUMN" in s for s in pronto.sql)
    mod.down(Db([]))


def test_custo_os_7_dias_brutos_rodam_uma_vez_por_semana(monkeypatch):
    chamadas = []
    original = svc._compute_day_raw
    monkeypatch.setattr(svc, "_compute_day_raw", lambda i, s, d, t: chamadas.append(d) or original(i, s, d, t))
    entradas, hoje = _entradas(), SEMANA[0]
    settings = _settings(weekly_balance=True)
    primeiro = [svc.compute_day(entradas, settings, d, hoje) for d in SEMANA]
    assert len(chamadas) == 7  # nao 49: a semana e a distribuicao sao calculadas uma vez
    segundo = [svc.compute_day(entradas, settings, d, hoje) for d in SEMANA]
    assert len(chamadas) == 7
    assert [c.target.kcal_target.kcal for c in primeiro] == [c.target.kcal_target.kcal for c in segundo]


def test_custo_com_previsao_do_modelo_le_cada_dia_bruto_uma_vez(monkeypatch):
    chamadas = []
    original = svc._compute_day_raw
    monkeypatch.setattr(svc, "_compute_day_raw", lambda i, s, d, t: chamadas.append(d) or original(i, s, d, t))
    entradas, hoje = _entradas_modelo(), SEMANA[0]
    settings = _settings(weekly_balance=True)
    for d in SEMANA:
        svc.compute_day(entradas, settings, d, hoje)
    assert len(chamadas) == len(set(chamadas)) <= 7 * (1 + wb.WEEKLY_BALANCE_HISTORY_WEEKS)


@pytest.mark.parametrize("gravados, livres", [  # números da `develop` (85ac78c9): dia comum passado não muda com a #695
    ((2900.0, 2400.0), [2315, 2040, 2290, 2115, 2090]), ((2100.0, 1700.0), [2615, 2340, 2590, 2415, 2390]),
])
def test_dia_comum_passado_com_previsto_diferente_do_real_vai_para_os_livres(gravados, livres):
    gastos = [2900.0, 2500.0, 3000.0, 2450.0, 2950.0, 2600.0, 2550.0]
    dist = wb.distribute([
        wb.DayInput(d, g, g - 400, fixed_kcal=gravados[i] if i < 2 else None) for i, (d, g) in enumerate(zip(SEMANA, gastos))
    ])
    assert [d.kcal for d in dist.days] == [*gravados, *livres]
    assert dist.weekly_target_kcal == 16150 and dist.phase_discount_kcal == 0
