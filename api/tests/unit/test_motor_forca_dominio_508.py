"""Motor de força, entrega 2 (#508): carga e tempo do plano por série.

Valores esperados escritos à mão (Epley/RIR e passo conferidos nos donos);
constantes de tempo vêm dos donos. Rodar: cd api && python -m pytest tests/unit/test_motor_forca_dominio_508.py
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from app import models
from app.domain import prescription_limits as limits
from app.domain.progression_engine import load_increment
from app.domain.strength import ENGINE_STANDARD, ENGINE_STRENGTH_V1
from app.domain.strength import set_plan as sp
from app.domain.strength.prescription import anchor_index, estimate_set_plan_seconds, resolve_set_loads
from app.periodization.time_estimate import REST_WHEN_UNDEFINED_SECONDS, reps_execution_seconds
from tests.unit.test_motor_forca_fronteira_508 import _corpo, _serie, _top_e_backoff
from tests.unit.test_motor_forca_fronteira_508 import api  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("permissoes_por_papel")

D = Decimal
_INC = load_increment(is_compound=True)  # passo 2,5 kg


def _s(type_, **kw):
    return {"type": type_, "reps_min": 3, "reps_max": 5, **kw}


# --- âncora -----------------------------------------------------------------


@pytest.mark.parametrize("plano, esperado", [
    ([], None),
    ([_s("warmup", load_kg=40), _s("back_off", load_pct=90, load_basis="anchor")], None),
    ([_s("back_off", load_kg=80), _s("top_set", load_kg=100), _s("top_set", load_kg=120)], 1),
    # top_set vence a série mais pesada da pirâmide
    ([_s("pyramid", load_kg=120), _s("top_set", load_kg=100)], 1),
    ([_s("pyramid", load_kg=60), _s("pyramid", load_kg=100), _s("pyramid", load_kg=80)], 1),
    ([_s("pyramid", load_kg=100), _s("pyramid", load_kg=100)], 0),  # empate: a primeira
    ([_s("pyramid", load_pct=70, load_basis="e1rm"), _s("pyramid", load_pct=85, load_basis="e1rm")], 1),
])
def test_anchor_index(plano, esperado):
    assert anchor_index(plano) == esperado


# --- golden de carga --------------------------------------------------------


def test_top_set_100_e_back_off_menos_10_pct():
    plano = [_s("top_set", load_kg=100), _s("back_off", load_pct=90, load_basis="anchor")]
    assert resolve_set_loads(plano, increment=_INC) == [D("100"), D("90")]
    # âncora informada vence o load_kg da série âncora e as séries partem dela
    assert resolve_set_loads(plano, anchor_kg=D("110"), increment=_INC) == [D("110"), D("100")]  # 90% de 110 = 99 -> 100


def test_piramide_sem_top_set_parte_da_mais_pesada():
    plano = [_s("pyramid", load_kg=60), _s("pyramid", load_kg=100), _s("back_off", load_pct=80, load_basis="anchor")]
    assert resolve_set_loads(plano, increment=_INC) == [D("60"), D("100"), D("80")]


def test_kg_absoluto_nao_e_arredondado():
    assert resolve_set_loads([_s("warmup", load_kg=101.3)], increment=_INC) == [D("101.3")]


def test_pct_do_e1rm_arredonda_ao_passo():
    # 85% de 143 = 121,55 -> 48,62 passos -> 49 x 2,5
    assert resolve_set_loads([_s("top_set", load_pct=85, load_basis="e1rm")], e1rm_kg=D("143"),
                             increment=_INC) == [D("122.5")]


def test_rpe_alvo_com_e1rm():
    # RIR 2, Epley 1 + 7/30: 100 / 1,2333 = 81,08 -> 80
    plano = [_s("top_set", load_kg=90), _s("back_off", rpe=8, reps_min=5, reps_max=5)]
    assert resolve_set_loads(plano, e1rm_kg=D("100"), increment=_INC) == [D("90"), D("80")]


def test_sem_referencia_devolve_none():
    plano = [_s("top_set", load_pct=90, load_basis="e1rm"), _s("back_off", load_pct=80, load_basis="anchor"),
             {"type": "back_off", "rpe": 8, "reps_min": 5, "reps_max": 5}]
    assert resolve_set_loads(plano, increment=_INC) == [None, None, None]
    assert resolve_set_loads([], increment=_INC) == []
    # pct sem âncora resolvida, mesmo com e1RM, continua None; a base e1rm resolve
    saida = resolve_set_loads(plano, e1rm_kg=D("100"), increment=_INC)
    assert saida[0] == D("90") and saida[1] == D("72.5")  # 80% de 90 = 72 -> 72,5
    assert saida[2] == D("80")


@pytest.mark.parametrize("composto", [True, False])
@pytest.mark.parametrize("passo, esperado", [(None, D("102.5")), (5, D("100")), (1.25, D("101.25"))])
def test_arredondamento_ao_passo_com_o_meio_exato(composto, passo, esperado):
    inc = load_increment(is_compound=composto, load_increment_kg=passo)
    # 25% de 405 = 101,25 (exato): no meio de 100 e 102,5 sobe
    assert resolve_set_loads([_s("top_set", load_pct=25, load_basis="e1rm")], e1rm_kg=D("405"),
                             increment=inc) == [esperado]


# --- tempo ------------------------------------------------------------------


def test_tempo_soma_execucao_e_descanso_por_serie():
    plano = [_s("top_set", load_kg=100, rest_seconds=240), _s("back_off", load_kg=90, reps_max=8)]
    esperado = (reps_execution_seconds(5) + 240) + (reps_execution_seconds(8) + REST_WHEN_UNDEFINED_SECONDS)
    assert estimate_set_plan_seconds(plano) == esperado
    assert estimate_set_plan_seconds(plano, peak_contraction_seconds=1) == (
        reps_execution_seconds(5, 1) + 240 + reps_execution_seconds(8, 1) + REST_WHEN_UNDEFINED_SECONDS
    )
    assert estimate_set_plan_seconds([]) == 0


# --- P2 / P3 ----------------------------------------------------------------


def test_descanso_minimo_do_set_plan_e_1():
    assert limits.REST_SECONDS_FIELD_MIN == 1 and sp.REST_SECONDS_MIN == limits.REST_SECONDS_FIELD_MIN
    with pytest.raises(ValueError, match="rest_seconds"):
        sp.normalize_set_plan([_serie(rest_seconds=0)])
    assert sp.normalize_set_plan([_serie(rest_seconds=1)])[0]["rest_seconds"] == 1


def test_teto_do_descanso_vem_do_dono_e_models_reexporta():
    assert models.REST_SECONDS_FIELD_MAX == limits.REST_SECONDS_FIELD_MAX == 600
    assert models.REST_SECONDS_FIELD_MAX is limits.REST_SECONDS_FIELD_MAX


def test_draft_de_modelo_padrao_com_set_plan_e_422_e_nao_grava(api):  # noqa: F811
    for engine in (None, ENGINE_STANDARD):
        r = api.client.put("/workout-plan-templates/5/draft", json=_corpo(engine, _top_e_backoff()))
        assert r.status_code == 422 and "set_plan" in r.json()["detail"]
        assert api.db.draft is None


def test_draft_de_modelo_de_forca_com_set_plan_e_motor_ecoado_passa(api):  # noqa: F811
    api.db.engine_gravado = ENGINE_STRENGTH_V1
    r = api.client.put("/workout-plan-templates/5/draft", json=_corpo(ENGINE_STRENGTH_V1, _top_e_backoff()))
    assert r.status_code == 200, r.text
    assert api.db.draft is not None
