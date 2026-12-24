"""#643 E2b: regras da rotina diária (`daily_routine`) e origem do fechamento do dia. Puro: sem banco."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from app.domain.nutrition import adaptive_energy as adp
from app.domain.nutrition import daily_routine as rotina
from app.domain.nutrition import daily_target, export_for_frontend, labels
from app.domain.nutrition.adaptive_energy import DayInput, DayState, DayStatus
from app.domain.nutrition.plan import PublishedPlanRef
from app.domain.nutrition.report_window import adaptive_report_summary
from app.intelligence.dashboard.time_windows import user_today
from app.intelligence.report.markdown_renderer import _nutrition_adaptive

HOJE = date(2026, 11, 3)
TMB = 2000.0


def test_passos_por_execucao():
    passo = rotina.RoutineStep
    assert rotina.steps_for("nightly") == (
        passo.SYNC_ACTIVITIES, passo.CLOSE_DAY, passo.RECOMPUTE_TARGETS, passo.WEEKLY_CHECKIN,
    )
    assert rotina.steps_for(rotina.RoutineRun.CATCH_UP) == (passo.SYNC_ACTIVITIES, passo.WEEKLY_CHECKIN)
    assert [p.value for p in passo] == ["sync_activities", "close_day", "recompute_targets", "weekly_checkin"]
    with pytest.raises(ValueError):
        rotina.steps_for("outra")


def test_execucao_padrao_nao_fecha_dia():
    assert rotina.RoutineStep.CLOSE_DAY not in rotina.steps_for(rotina.DEFAULT_RUN)


@pytest.mark.parametrize(
    "fuso,esperado",
    [
        ("America/Sao_Paulo", date(2026, 11, 2)),
        ("Europe/Lisbon", date(2026, 11, 2)),
        ("America/Manaus", date(2026, 11, 1)),  # 23:01 do dia 2: o dia 2 ainda está em curso e não é fechado
    ],
)
def test_dia_a_fechar_no_fuso_do_usuario(fuso, esperado):
    execucao = datetime(2026, 11, 3, 3, 1, tzinfo=timezone.utc)  # 00:01 em São Paulo
    assert rotina.day_to_close(user_today(fuso, execucao)) == esperado


def test_janela_de_recalculo_so_atualiza_o_que_existe():
    inicio = daily_target.first_recomputable_day(HOJE)
    ultima = HOJE + timedelta(days=5)
    janela = rotina.routine_target_window(HOJE, ultima)
    assert (janela.date_from, janela.date_to) == (inicio, ultima) and janela.create_until < inicio
    existentes = [inicio, HOJE, ultima]
    assert daily_target.days_to_materialize(janela, HOJE, existentes) == tuple(existentes)
    # Sem metas futuras: só os dias abertos já gravados.
    assert rotina.routine_target_window(HOJE, inicio).days() == (inicio,)
    assert rotina.routine_target_window(HOJE, inicio - timedelta(days=1)) is None
    assert rotina.routine_target_window(HOJE, None) is None


def test_elegibilidade_exige_plano_publicado_em_vigor_hoje():
    assert rotina.is_eligible([PublishedPlanRef(1, HOJE)], HOJE)
    assert not rotina.is_eligible([PublishedPlanRef(1, HOJE + timedelta(days=1))], HOJE)
    assert not rotina.is_eligible([], HOJE)


@pytest.mark.parametrize("gravado", [None, "", "manual", "AUTO", "outro"])
def test_origem_ausente_ou_desconhecida_e_manual(gravado):
    assert adp.close_source(gravado) == adp.CLOSE_SOURCE_MANUAL
    assert labels.closure_source_label(gravado) == "Fechado por você"
    assert adp.classify_day_with_source(DayState.INCOMPLETE, 500.0, TMB, True, gravado) == (
        DayStatus.COMPLETE, adp.COMPLETENESS_SOURCE_MANUAL_CLOSE,
    )


def test_fechamento_automatico():
    assert adp.close_source("auto") == adp.CLOSE_SOURCE_AUTO
    assert labels.closure_source_label("auto") == "Fechado automaticamente"
    assert adp.classify_day_with_source(DayState.INCOMPLETE, 500.0, TMB, True, "auto") == (
        DayStatus.COMPLETE, adp.COMPLETENESS_SOURCE_AUTO_CLOSE,
    )
    # Sem registro não há o que completar; dia reaberto volta à regra mesmo com origem.
    assert adp.classify_day_with_source(DayState.NO_RECORD, None, TMB, True, "auto") == (DayStatus.MISSING, None)
    assert adp.classify_day_with_source(DayState.LOGGED, 500.0, TMB, False, "auto") == (DayStatus.PARTIAL, None)


def _replay(origem):
    entradas = [
        DayInput(
            day=HOJE - timedelta(days=30 - i), day_state=DayState.INCOMPLETE, intake_kcal=1800.0, bmr_kcal=TMB,
            weights_kg=(80.0,), fat_mass_kg=16.0, manually_closed=True, closure_source=origem,
        )
        for i in range(30)
    ]
    return adp.replay(entradas)


def test_auto_e_manual_tem_o_mesmo_efeito():
    manual, auto = _replay(None), _replay("auto")
    a, b = manual[-1].to_dict(), auto[-1].to_dict()
    cob_a, cob_b = a.pop("intake_coverage"), b.pop("intake_coverage")
    assert a == b
    assert "complete_auto_close" not in cob_a  # retrato de quem só fecha à mão não muda
    assert cob_b.pop("complete_auto_close") == cob_a["complete_manual_close"] > 0
    assert cob_b == {**cob_a, "complete_manual_close": 0}
    assert (auto[-1].auto_closed_days, auto[-1].manually_closed_days) == (manual[-1].manually_closed_days, 0)


def test_relatorio_separa_automaticos_e_nao_muda_sem_eles():
    dias = [HOJE - timedelta(days=30 - i) for i in range(30)]
    manual = adaptive_report_summary(dias, _replay(None))
    auto = adaptive_report_summary(dias, _replay("auto"))
    assert (manual["manually_closed_days"], manual["auto_closed_days"]) == (30, 0)
    assert (auto["manually_closed_days"], auto["auto_closed_days"], auto["complete_days"]) == (0, 30, 30)
    assert 'manualmente ("Fechei o dia")\n' in _nutrition_adaptive(manual)
    assert "automaticamente" not in _nutrition_adaptive(manual)
    assert '0 fechado(s) manualmente ("Fechei o dia"); 30 fechado(s) automaticamente\n' in _nutrition_adaptive(auto)


def test_codigos_e_rotulos_no_espelho_do_frontend():
    nut = export_for_frontend()
    assert nut["adaptive_codes"]["completeness_source_auto_close"] == adp.COMPLETENESS_SOURCE_AUTO_CLOSE
    assert nut["adaptive_codes"]["close_source_auto"] == adp.CLOSE_SOURCE_AUTO
    assert nut["adaptive_codes"]["close_source_manual"] == adp.CLOSE_SOURCE_MANUAL
    assert nut["adaptive_energy_labels"]["completeness_source"]["auto_close"] == "Fechado automaticamente"
