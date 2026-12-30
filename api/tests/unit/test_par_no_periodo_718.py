"""Issue #718: no lote por exercicio as posicoes do par apontam para
`_exposures` (so o periodo pedido), como no detalhe do exercicio."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from app.intelligence import progression_service
from app.intelligence.dashboard import exposure_service as svc

from tests.unit.test_calibracao_contexto_maquina import EX, sessao

# Sessoes nos dias 1, 3, 5 e 7 de 09/2026; `activity_id` = 1..4.
HISTORICO = (sessao(1, 1, [10, 10]), sessao(2, 3, [11, 11]), sessao(3, 5, [12, 12]), sessao(4, 7, [13, 13]))


def _rows(*sessoes):
    return [linha for s in sessoes for linha in s]


def _lote(rows, date_from):
    (item,), _ = svc.classify_batch(rows, per_exercise_limit=8, date_from=date_from)
    return item


def _detalhe(monkeypatch, rows, date_from):
    lidas = svc.mark_verdict_context(svc.assemble_exposures(svc.build_exposures(rows), EX), date_from)
    monkeypatch.setattr(svc, "_fetch_exercise", lambda *a: {"exercise_id": EX, "name": "Leg press"})
    monkeypatch.setattr(svc, "get_exercise_exposures", lambda *a, **k: lidas)
    monkeypatch.setattr(svc, "_all_goal_exposures", lambda *a: [])
    window = SimpleNamespace(
        kind=SimpleNamespace(value="custom"), date_from=date_from, date_to=date(2026, 9, 30), timezone="UTC"
    )
    for name in ("deload_sessions_between", "_fetch_progression_decisions"):
        monkeypatch.setattr(svc, name, lambda *a, **k: [])
    monkeypatch.setattr(svc, "_fetch_latest_reset_at", lambda *a: None)
    return svc.build_exercise_progress(None, EX, user_id=1, window=window)


@pytest.mark.parametrize(
    "sessoes, date_from, posicoes, anterior",
    [
        # anterior dentro do periodo (com 2 de contexto antes dele)
        (HISTORICO, date(2026, 9, 5), (0, 1), 3),
        # idem com 1 de contexto: sem a correcao nao estoura, devolve a propria atual
        (HISTORICO, date(2026, 9, 3), (1, 2), 3),
        # so uma execucao no periodo: a anterior fica fora dele
        (HISTORICO, date(2026, 9, 7), (None, 0), None),
        # anterior comparavel fora do periodo, com outra execucao (outra academia) dentro
        (HISTORICO[:3] + (sessao(4, 7, [6, 6], gym=2), sessao(5, 9, [13, 13])), date(2026, 9, 7), (None, 1), None),
        # sem par (uma execucao so no historico)
        (HISTORICO[:1], date(2026, 9, 1), (None, 0), None),
    ],
)
def test_lote_e_detalhe_apontam_a_mesma_anterior(monkeypatch, sessoes, date_from, posicoes, anterior):
    rows = _rows(*sessoes)
    item = _lote(rows, date_from)
    par = item["_latest_comparison"]
    assert (par["previous_index"], par["current_index"]) == posicoes

    detalhe = _detalhe(monkeypatch, rows, date_from)
    do_detalhe = detalhe["latest_comparison"]
    assert (do_detalhe["previous_index"], do_detalhe["current_index"]) == posicoes

    [ctx] = progression_service.exercise_progression_context([item])
    if anterior is None:
        assert ctx["previous_comparable"] is None
    else:
        previous = item["_exposures"][posicoes[0]]
        assert previous["activity_id"] == anterior == detalhe["exposures"][posicoes[0]]["activity_id"]
        assert ctx["previous_comparable"] == svc.exposure_snapshot(previous)
    assert ctx["latest"] == svc.exposure_snapshot(item["_exposures"][-1])
