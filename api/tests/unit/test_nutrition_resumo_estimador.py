"""#385 L96a: resumo explicável do estimador (`labels.adaptive_explanation`), AdaptiveWeek, relatório e espelho.

Rodar: cd api && python -m pytest tests/unit/test_nutrition_resumo_estimador.py
(O check-in grava/devolve `estimator`: ver test_nutrition_checkins_routes.py.)
"""

from __future__ import annotations

import dataclasses
import json
from datetime import timedelta

import pytest

from app import nutrition_energy_service as energy_svc
from app import nutrition_targets_service as svc
from app.domain import nutrition
from app.domain.nutrition import labels, report_window
from app.domain.nutrition import weekly_checkin as wc
from app.intelligence.report.markdown_renderer import render_markdown
from tests.unit.test_nutrition_energy_detail import DESDE, _plano_adaptativo_publicado, db  # noqa: F401  (db é fixture)
from tests.unit.test_nutrition_modo_adaptativo_servico import ALUNO, HOJE, _historico
from tests.unit.test_reports_markdown_renderer import full_report_data

pytestmark = pytest.mark.usefixtures("permissoes_por_papel")

CHAVES = {
    "as_of", "algorithm_version", "base_kcal", "base_source", "base_source_label", "confidence", "confidence_level",
    "confidence_level_label", "quality_reasons", "uncertainty_kcal", "max_weighin_gap_days", "estimate_age_days",
    "window_days", "valid_days", "window_selection_reason", "window_selection_label", "plan_events", "plan_event_count",
    "phase_excluded_days", "phase_excluded_label", "suspension_items",
}


def _estados(db):  # noqa: F811
    _historico(db)
    _plano_adaptativo_publicado(db, "gross", DESDE)
    cursor = db.conn().cursor()
    em_vigor = svc.load_published_plans(cursor, ALUNO).for_day(HOJE)
    series = svc.load_user_inputs(cursor, ALUNO, HOJE, HOJE, HOJE).series
    estados = energy_svc.adaptive_states_for_report(cursor, ALUNO, HOJE, em_vigor[1] if em_vigor else None, series)
    assert estados
    return estados


def test_resumo_de_estado_real_tem_todas_as_chaves_e_vira_json(db):  # noqa: F811
    estado = _estados(db)[-1]
    exp = labels.adaptive_explanation(estado)
    assert set(exp) == CHAVES
    assert json.loads(json.dumps(exp)) == exp
    assert exp["as_of"] == estado.day.isoformat()
    assert exp["plan_event_count"] == len(exp["plan_events"])
    assert exp["base_source_label"] and exp["confidence_level_label"] and exp["window_selection_label"]


def test_codigo_sem_rotulo_cai_no_proprio_codigo_sem_erro(db):  # noqa: F811
    estado = dataclasses.replace(
        _estados(db)[-1], quality_components=(("componente_novo", 0.3),), window_selection_reason="motivo_novo"
    )
    exp = labels.adaptive_explanation(estado)
    assert exp["quality_reasons"] == [{"code": "componente_novo", "label": "componente_novo", "value": 0.3}]
    assert exp["window_selection_reason"] == "motivo_novo" and exp["window_selection_label"] == "motivo_novo"
    json.dumps(exp)


def test_adaptive_week_ignora_o_estado_na_igualdade(db):  # noqa: F811
    estado = _estados(db)[-1]
    com = wc.AdaptiveWeek(0.1, 0.8, state=estado)
    sem = wc.AdaptiveWeek(0.1, 0.8)
    assert com == sem and com.state is estado and sem.state is None
    assert "state" not in repr(com)


def test_adaptive_week_do_motor_leva_o_estado(db):  # noqa: F811
    estado = _estados(db)[-1]
    semana = wc.adaptive_week(estado, estado.day - timedelta(days=6))
    assert semana is not None and semana.state is estado


def test_resumo_do_relatorio_traz_explanation_e_o_markdown_mostra_as_linhas(db):  # noqa: F811
    estados = _estados(db)
    dias = [HOJE - timedelta(days=i) for i in range(10, -1, -1)]
    resumo = report_window.adaptive_report_summary(dias, estados)
    assert resumo["explanation"] == labels.adaptive_explanation(estados[-1])
    assert resumo["base_kcal"] == resumo["explanation"]["base_kcal"]

    exp = dict(resumo["explanation"])
    exp.update(
        quality_reasons=[{"code": "x", "label": "Poucas pesagens", "value": 0.4}],
        uncertainty_kcal=180.0, max_weighin_gap_days=5,
        plan_events=[{"date": "2026-11-01", "kind": "strategy", "label": "Troca de estratégia"}],
        phase_excluded_days=3, phase_excluded_label="Dias de fase fora da média",
        suspension_items=[{"code": "y", "label": "Peso fora do esperado"}],
    )
    dados = full_report_data()
    dados["nutrition"] = {
        "available": True, "has_records": True, "window_days": 30, "logged_days": 3, "no_record_days": 5,
        "incomplete_days": 0, "summary": {"nutrients": {}}, "weeks": [], "days": [], "adaptive": {**resumo, "explanation": exp},
    }
    trecho = render_markdown(dados).split("## 7. Nutrição")[1].split("## 8.")[0]
    for esperado in ("O que limita a confiança", "Poucas pesagens", "40%", "Incerteza do gasto observado", "180",
                     "Maior intervalo sem pesagem", "5 dia(s)", "Troca de estratégia em", "Dias de fase fora da média",
                     "Atualização suspensa", "Peso fora do esperado"):
        assert esperado in trecho, esperado


def test_markdown_sem_explanation_nao_quebra():
    dados = full_report_data()
    dados["nutrition"] = {
        "available": True, "has_records": True, "window_days": 30, "logged_days": 3, "no_record_days": 5,
        "incomplete_days": 0, "summary": {"nutrients": {}}, "weeks": [], "days": [],
        "adaptive": {"base_kcal": 2500.0, "days_with_state": 3},
    }
    trecho = render_markdown(dados).split("## 7. Nutrição")[1].split("## 8.")[0]
    assert "O que limita a confiança" not in trecho


def test_espelho_tem_os_tres_grupos_novos():
    rotulos = nutrition.export_for_frontend()["adaptive_energy_labels"]
    assert rotulos["quality_component"] == dict(labels.QUALITY_COMPONENT_LABELS) and rotulos["quality_component"]
    assert rotulos["window_selection_reason"] == dict(labels.WINDOW_SELECTION_REASON_LABELS)
    assert rotulos["plan_event_kind"] == dict(labels.PLAN_EVENT_KIND_LABELS) and len(rotulos["plan_event_kind"]) == 2
