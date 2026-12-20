"""#617: progresso da semana corrente (meta da semana × consumido até hoje).

Motor: `weekly_budget.week_progress`. Rota: bloco `current_week_progress` do
`GET /nutrition/dashboard`, com as mesmas metas e consumidos do `GET /nutrition/weeks`."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from app.domain.nutrition import weekly_budget as wb
from tests.unit.test_nutrition_dashboard_routes import ALUNO, HOJE, _client, _publicar, _refeicao, db  # noqa: F401
from tests.unit.test_nutrition_weekly_budget import SEGUNDA, _meta, _total

pytestmark = pytest.mark.usefixtures("permissoes_por_papel")

SEMANA = wb.week_days(SEGUNDA)
QUARTA = SEMANA[2]


def _progresso(totais, metas=None, hoje=QUARTA):
    metas = metas if metas is not None else [_meta(2000.0)] * len(SEMANA)
    return wb.week_progress(SEMANA, metas, totais, hoje)


def test_faltante_conta_dias_futuros_so_na_meta_e_percentual():
    totais = [_total(1500.0), _total(1800.0), _total(1000.0), _total(9999.0), None, None, None]
    progresso = _progresso(totais)
    assert progresso.target_kcal == 14000.0  # 7 metas, futuras incluídas
    assert progresso.consumed_kcal == 4300.0  # quinta é futura: os 9999 não entram
    assert progresso.remaining_kcal == 9700.0 and progresso.excess_kcal is None
    assert progresso.consumed_share == pytest.approx(4300.0 / 14000.0)
    quinta = progresso.days[3]
    assert quinta.is_future and quinta.consumed_kcal is None and quinta.target_kcal == 2000.0
    assert progresso.limitations == ()
    json.dumps(progresso.to_dict())


def test_excedente_tem_valor_e_faltante_some():
    metas = [_meta(1000.0)] + [None] * 6
    progresso = _progresso([_total(800.0), _total(900.0), _total(300.0), None, None, None, None], metas)
    assert progresso.target_kcal == 1000.0 and progresso.consumed_kcal == 2000.0
    assert progresso.excess_kcal == 1000.0 and progresso.remaining_kcal is None
    assert progresso.consumed_share == 2.0


def test_consumido_igual_a_meta_falta_zero():
    progresso = _progresso([_total(1000.0)] + [None] * 6, [_meta(1000.0)] + [None] * 6)
    assert progresso.remaining_kcal == 0.0 and progresso.excess_kcal is None


def test_dia_sem_meta_fica_fora_da_meta_e_vira_limitacao():
    metas = [_meta(2000.0), None, wb.target_macros(None, 150, None, None), *[_meta(2000.0)] * 4]
    progresso = _progresso([None] * 7, metas)
    assert progresso.target_kcal == 10000.0  # o mesmo `weekly_budget` (só meta calculável)
    assert progresso.days[1].target_kcal is None and progresso.days[2].target_kcal is None
    assert progresso.consumed_kcal == 0.0 and progresso.consumed_share == 0.0
    assert progresso.limitations == (wb.LIMIT_NO_DAY_TARGET,)


def test_sem_nenhuma_meta_nada_de_faltante_nem_percentual():
    progresso = _progresso([_total(1500.0)] + [None] * 6, [None] * 7)
    assert progresso.target_kcal is None and progresso.consumed_kcal == 1500.0
    assert progresso.remaining_kcal is None and progresso.excess_kcal is None and progresso.consumed_share is None


def test_ingestao_incompleta_fica_fora_do_consumido_e_vira_limitacao():
    totais = [_total(1500.0), _total(700.0, incompletos=("energy_kcal",)), None, None, None, None, None]
    progresso = _progresso(totais)
    assert progresso.consumed_kcal == 1500.0
    assert progresso.days[1].intake_incomplete and progresso.days[1].consumed_kcal is None
    assert progresso.limitations == (wb.LIMIT_INCOMPLETE_INTAKE_DAYS,)


# ---------------------------------------------------------------------------
# Rota
# ---------------------------------------------------------------------------


def test_dashboard_traz_o_bloco_igual_ao_da_semana_do_diario(db):  # noqa: F811
    _publicar(db, strategy="maintenance")
    db.add_body(ALUNO, HOJE - timedelta(days=10), weight=80)  # antes da segunda: meta em todos os dias
    segunda = wb.week_start(HOJE)
    sal = db.add_food("Sal, grosso", sodium_mg=39943.20)
    cliente = _client()
    _refeicao(cliente, segunda, db.arroz, 500)
    _refeicao(cliente, HOJE - timedelta(days=1), sal, 5)  # total incompleto
    _refeicao(cliente, HOJE, db.arroz, 300)  # hoje entra com o que já foi lançado

    bloco = cliente.get("/nutrition/dashboard").json()["current_week_progress"]
    semana = cliente.get("/nutrition/weeks").json()

    assert [d["local_date"] for d in bloco["days"]] == [d["local_date"] for d in semana["days"]]
    for nosso, deles in zip(bloco["days"], semana["days"]):
        assert nosso["target_kcal"] == (deles["target"] or {}).get("kcal")
        assert nosso["consumed_kcal"] == deles["intake_kcal"]
        assert nosso["intake_incomplete"] == deles["intake_incomplete"]
    assert bloco["target_kcal"] == semana["report"]["budget"]["kcal"]
    assert bloco["consumed_kcal"] == pytest.approx(sum(d["intake_kcal"] or 0.0 for d in semana["days"]))
    assert bloco["consumed_kcal"] > 0 and bloco["days"][-1]["is_future"]  # domingo, HOJE é sábado
    assert bloco["target_kcal"] and all(d["target_kcal"] for d in bloco["days"])
    assert bloco["remaining_kcal"] == pytest.approx(bloco["target_kcal"] - bloco["consumed_kcal"])
    assert [item["code"] for item in bloco["limitations"]] == [wb.LIMIT_INCOMPLETE_INTAKE_DAYS]
    assert all(item["label"] for item in bloco["limitations"])


def test_dashboard_faz_backfill_da_semana_e_nao_avisa_dia_sem_meta(db):  # noqa: F811
    _publicar(db, strategy="maintenance")  # plano iniciado antes da semana
    db.add_body(ALUNO, HOJE - timedelta(days=10), weight=80)
    dia = HOJE - timedelta(days=2)
    cliente = _client()
    _refeicao(cliente, dia, db.arroz, 500)
    db.targets.pop((ALUNO, dia), None)  # garante que só o dashboard pode gravar a meta
    corpo = cliente.get("/nutrition/dashboard").json()
    assert (ALUNO, dia) in db.targets
    assert corpo["adherence"]["meal_days_without_target"] == 0


@pytest.mark.parametrize("hoje", [SEMANA[0], SEMANA[6]], ids=["segunda", "domingo"])
def test_bordas_da_semana_hoje_na_segunda_e_no_domingo(hoje):
    totais = [_total(1000.0)] * 7
    progresso = _progresso(totais, hoje=hoje)
    ate_hoje = SEMANA.index(hoje) + 1
    assert [d.is_future for d in progresso.days] == [i >= ate_hoje for i in range(7)]
    assert progresso.consumed_kcal == 1000.0 * ate_hoje  # hoje entra, futuros não
    assert progresso.target_kcal == 14000.0


def test_hoje_com_total_incompleto_fica_fora_do_consumido():
    totais = [None, None, _total(700.0, incompletos=("energy_kcal",)), None, None, None, None]
    progresso = _progresso(totais, hoje=QUARTA)
    assert progresso.days[2].intake_incomplete and progresso.consumed_kcal == 0.0
    assert progresso.limitations == (wb.LIMIT_INCOMPLETE_INTAKE_DAYS,)


def test_dashboard_sem_plano_devolve_bloco_sem_meta(db):  # noqa: F811
    bloco = _client().get("/nutrition/dashboard").json()["current_week_progress"]
    assert bloco["target_kcal"] is None and bloco["remaining_kcal"] is None
    assert bloco["excess_kcal"] is None and bloco["consumed_share"] is None
    assert len(bloco["days"]) == 7
