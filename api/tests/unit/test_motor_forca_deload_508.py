"""Motor de forca (#508 E5b): sessao de deload segue o plano de forca com as regras do dono
`domain/deload.py` (series cortadas do fim, RPE do deload, carga prevista no fator).
Rodar: cd api && python -m pytest tests/unit/test_motor_forca_deload_508.py
"""

from __future__ import annotations

from decimal import Decimal

from app import workout_sessions
from app.domain import deload
from app.domain.strength import live
from app.domain.strength.generation import work_sets_count
from app.domain.strength.set_plan import (
    BASIS_ANCHOR,
    BASIS_E1RM,
    TYPE_BACK_OFF,
    TYPE_PYRAMID,
    TYPE_TOP_SET,
    TYPE_WARMUP,
)
from app.set_types import BACKOFF, WARMUP, WORKING
from tests.unit.test_motor_forca_sessao_508 import (
    TOP_BACKOFF,
    _avaliar,
    _Cursor,
    _get_sessao,
)

BACK = {
    "type": TYPE_BACK_OFF,
    "load_pct": 85,
    "load_basis": BASIS_ANCHOR,
    "reps_min": 5,
    "reps_max": 5,
    "rpe": 8,
}
PLANO = [
    {
        "type": TYPE_WARMUP,
        "load_pct": 50,
        "load_basis": BASIS_E1RM,
        "reps_min": 8,
        "reps_max": 8,
    },
    {
        "type": TYPE_TOP_SET,
        "load_pct": 100,
        "load_basis": BASIS_E1RM,
        "reps_min": 3,
        "reps_max": 3,
        "rpe": 8,
    },
    {**BACK, "reps_min": 6},
    {**BACK, "reps_min": 7},
    {**BACK, "reps_min": 8},
]


def _rec(*pares):
    return [{"weight_kg": w, "set_type": t} for w, t in pares]


def test_plano_de_deload_corta_backoffs_do_fim_e_limita_o_rpe():
    plano = deload.deload_set_plan(PLANO)
    # 4 series de trabalho -> deload_sets(4) = 3: sai a ultima back-off; aquecimento e ancora ficam
    assert work_sets_count(plano) == deload.deload_sets(4) == 3
    assert [s["type"] for s in plano] == [
        TYPE_WARMUP,
        TYPE_TOP_SET,
        TYPE_BACK_OFF,
        TYPE_BACK_OFF,
    ]
    assert [s["reps_min"] for s in plano[2:]] == [6, 7]
    assert [s.get("rpe") for s in plano] == [
        None,
        deload.DELOAD_TARGET_RPE,
        deload.DELOAD_TARGET_RPE,
        deload.DELOAD_TARGET_RPE,
    ]


def test_cargas_no_fator_e_no_passo_e_rpe_do_deload():
    # e1RM 100: aquecimento 50 -> 30, top 100 -> 60, back-off prevista 85 -> 51 -> passo 2,5 = 50
    cargas = [
        live.next_planned_set(
            PLANO, _rec(*feitas), e1rm_kg=100, step_kg=2.5, deload=True
        )["load_kg"]
        for feitas in ([], [(30, WARMUP)])
    ]
    assert (
        cargas
        == [deload.deload_load_kg(50, 2.5), deload.deload_load_kg(100, 2.5)]
        == [30.0, 60.0]
    )
    top = live.next_planned_set(
        PLANO, _rec((30, WARMUP)), e1rm_kg=100, step_kg=2.5, deload=True
    )
    assert top["rpe"] == deload.DELOAD_TARGET_RPE
    # registro fora de ordem: uma back-off (60) gravada no lugar da top consome a posicao da top mas
    # nao vira ancora (`_align`); a back-off seguinte nao tem ancora executada: fator sobre a prevista
    nxt = live.next_planned_set(
        PLANO, _rec((30, WARMUP), (60, BACKOFF)), e1rm_kg=100, step_kg=2.5, deload=True
    )
    assert nxt["index"] == 2 and nxt["anchor_executed_kg"] is None
    assert nxt["load_kg"] == deload.deload_load_kg(85, 2.5)
    # plano concluido no corte: top + 2 back-offs
    feitas = _rec((30, WARMUP), (60, WORKING), (50, BACKOFF), (50, BACKOFF))
    assert (
        live.next_planned_set(PLANO, feitas, e1rm_kg=100, step_kg=2.5, deload=True)
        is None
    )
    assert live.next_planned_set(PLANO, feitas, e1rm_kg=100, step_kg=2.5)["index"] == 4


def test_ancora_pelo_rpe_recebe_o_fator_uma_vez_so():
    # Ancora em % de si mesma (RPE x reps sobre o e1RM): o fator vale sobre a carga do plano NORMAL,
    # nao sobre a resolvida com o RPE do deload (senao a reducao seria dupla).
    plano = [{**PLANO[1], "load_basis": BASIS_ANCHOR}, BACK, BACK]
    normal = live.next_planned_set(plano, [], e1rm_kg=120, step_kg=2.5)["load_kg"]
    assert live.next_planned_set(plano, [], e1rm_kg=120, step_kg=2.5, deload=True)[
        "load_kg"
    ] == deload.deload_load_kg(normal, 2.5)


def test_ancora_executada_no_deload_governa_o_backoff_sem_fator_duplo():
    # top executada 64 (ja reduzida): back-off = 85% de 64 = 54,4 -> 55 (passo 2,5), sem novo fator
    nxt = live.next_planned_set(
        PLANO, _rec((30, WARMUP), (64, WORKING)), e1rm_kg=100, step_kg=2.5, deload=True
    )
    assert nxt["index"] == 2 and nxt["anchor_executed_kg"] == 64.0
    assert nxt["load_kg"] == 55.0 and nxt["rpe"] == deload.DELOAD_TARGET_RPE


def test_carga_congelada_entra_no_fator_e_acompanha_o_corte():
    congeladas = [50, 100, 85, 85, 80]
    feitas = _rec((30, WARMUP), (60, WORKING), (50, BACKOFF))
    # sem e1RM: a ultima back-off mantida (indice 3) usa a congelada do indice 3, nao a do 4
    plano = [
        *PLANO[:2],
        *({k: v for k, v in s.items() if k != "load_pct"} for s in PLANO[2:]),
    ]
    nxt = live.next_planned_set(
        plano, feitas, frozen_loads=congeladas, step_kg=2.5, deload=True
    )
    assert nxt["index"] == 3 and nxt["load_kg"] == deload.deload_load_kg(85, 2.5)


def test_fora_do_deload_nada_muda():
    feitas = _rec((50, WARMUP), (110, WORKING))
    assert live.next_planned_set(
        PLANO, feitas, e1rm_kg=100, step_kg=2.5
    ) == live.next_planned_set(PLANO, feitas, e1rm_kg=100, step_kg=2.5, deload=False)
    assert live.session_plan(PLANO) == PLANO
    nxt = live.next_planned_set(PLANO, feitas, e1rm_kg=100, step_kg=2.5)
    assert nxt["load_kg"] == 92.5 and nxt["rpe"] == 8


def test_get_igual_ao_post_no_deload(monkeypatch):
    sets = [
        {
            "exercise_id": 7,
            "set_number": 1,
            "set_type": WORKING,
            "weight_kg": Decimal(64),
            "reps": 3,
        }
    ]
    get = _get_sessao(monkeypatch, sets, deload_source="period", teto=None)[
        "exercises"
    ][0]
    post = live.next_set_load_from_plan(
        TOP_BACKOFF,
        _rec((64, WORKING)),
        executed_kg=64,
        step_kg=Decimal("2.5"),
        set_type=WORKING,
        reps=3,
        deload=True,
    )
    assert get["strength_current_index"] == post.plan_index == 1
    assert get["strength_next_load"] == post.load_kg == 55.0
    assert post.planned_rpe == deload.DELOAD_TARGET_RPE
    # sem serie: a top congelada no fator, igual nos dois caminhos
    presc = {"series": [{"load_kg": 100}, {"load_kg": 85}, {"load_kg": 85}]}
    get0 = _get_sessao(
        monkeypatch, [], deload_source="manual", teto=None, prescription=presc
    )["exercises"][0]
    post0 = live.next_load_after_confirmed(
        TOP_BACKOFF, [], frozen_loads=[100, 85, 85], step_kg=Decimal("2.5"), deload=True
    )
    assert get0["strength_next_load"] == post0.load_kg == 60.0


def test_rpe_planejado_gravado_e_o_do_plano_de_deload():
    rows = [{"set_number": 1, "weight_kg": 60, "set_type": WORKING}]
    assert (
        live.planned_rpe_for_set(TOP_BACKOFF, rows, 2, deload=True)
        == deload.DELOAD_TARGET_RPE
    )
    assert live.planned_rpe_for_set(TOP_BACKOFF, rows, 2) == 8
    intensidade = type("I", (), {"ceiling": None})()
    row = {
        "set_plan_json": __import__("json").dumps(TOP_BACKOFF),
        "deload_source": "manual",
    }
    assert (
        workout_sessions._strength_planned_rpe(_Cursor(rows), 7, row, 2, intensidade)
        == deload.DELOAD_TARGET_RPE
    )


def test_series_da_ficha_no_deload_cortadas_e_no_fator():
    series = [
        {**s, "load_kg": kg} for s, kg in zip(PLANO, [50.0, 100.0, 85.0, 85.0, 85.0])
    ]
    item = {"sets_count": 4, "load_increment_kg": 2.5, "series": series}
    presc = deload.DeloadPrescription(
        training_goal="strength",
        working_load_kg=None,
        load_kg=None,
        target_rpe=deload.DELOAD_TARGET_RPE,
        reps_target=None,
        sets_count=deload.deload_sets(4),
    )
    out = deload.deload_plan_item(item, presc)
    # sem corte duplo: as series de trabalho batem com o `sets_count` do overlay
    assert work_sets_count(out["series"]) == out["sets_count"] == 3
    assert [s["load_kg"] for s in out["series"]] == [30.0, 60.0, 50.0, 50.0]
    assert {s.get("rpe") for s in out["series"][1:]} == {deload.DELOAD_TARGET_RPE}
    assert item["series"] == series  # a ficha congelada nao muda


def test_post_da_serie_no_deload_usa_o_plano_e_bate_com_o_get(monkeypatch):
    import json

    linha = {
        "mapping_id": 1,
        "set_plan_json": json.dumps(TOP_BACKOFF),
        "prescription_json": None,
        "deload_source": "manual",
    }
    post, chamadas = _avaliar(monkeypatch, linha, [], weight=Decimal(64))
    sets = [
        {
            "exercise_id": 7,
            "set_number": 1,
            "set_type": WORKING,
            "weight_kg": Decimal(64),
            "reps": 3,
        }
    ]
    get = _get_sessao(monkeypatch, sets, deload_source="manual", teto=None)[
        "exercises"
    ][0]
    assert chamadas == []  # nao cai na regra do deload sem plano
    assert (
        (post.load_kg, post.plan_index)
        == (get["strength_next_load"], get["strength_current_index"])
        == (55.0, 1)
    )
    assert post.planned_rpe == deload.DELOAD_TARGET_RPE
    # item sem plano no deload: segue o ramo antigo (fallback)
    monkeypatch.setattr(
        workout_sessions, "load_deload_prescription", lambda *a, **k: None
    )
    _, chamadas = _avaliar(
        monkeypatch,
        {"mapping_id": 1, "prescription_json": None, "deload_source": "manual"},
        [],
    )
    assert chamadas == [1]


def test_deload_pre_preenche_o_piso_da_faixa_e_a_carga_continua_no_fator():
    plano = [{**s, "reps_min": 6, "reps_max": 10} for s in PLANO]
    assert {s["reps_max"] for s in deload.deload_set_plan(plano)} == {6}
    nxt = live.next_planned_set(plano, _rec((30, WARMUP)), e1rm_kg=100, step_kg=2.5, deload=True)
    assert nxt["reps_min"] == nxt["reps_max"] == nxt["reps_prefill"] == 6
    assert nxt["load_kg"] == deload.deload_load_kg(100, 2.5)
    series = [{**s, "reps_prefill": 10, "load_kg": 80.0} for s in plano]
    out = deload.deload_series(series, 2.5, plano)
    assert {s["reps_prefill"] for s in out} == {s["reps_max"] for s in out} == {6}
    assert out[0]["load_kg"] == deload.deload_load_kg(80.0, 2.5)


def test_ancora_da_ficha_no_deload_e_a_do_plano_em_piramide_empatada():
    plano = [{"type": TYPE_PYRAMID, "load_pct": 80, "load_basis": BASIS_E1RM, "reps_min": 8, "reps_max": 8} for _ in range(3)]
    series = [{**s, "load_kg": kg} for s, kg in zip(plano, [80.0, 85.0, 90.0])]  # cargas resolvidas divergem
    out = deload.deload_series(series, 2.5, plano)
    # ancora do plano = a 1a; corta a ultima (nao a 2a, como seria pela carga resolvida)
    assert [s["load_kg"] for s in out] == [deload.deload_load_kg(80.0, 2.5), deload.deload_load_kg(85.0, 2.5)]
    assert deload.deload_kept_set_indices(plano) == [0, 1]


# PLANO com faixas validas para a geracao (reps_max >= reps_min)
VALIDO = [*PLANO[:2], *({**s, "reps_max": s["reps_min"]} for s in PLANO[2:])]


def _ficha(plano, e1rm=100, step=2.5):
    from app.domain.strength.generation import build_strength_item

    return build_strength_item(plano, e1rm_kg=e1rm, step_kg=step)


def _live_cargas(plano, series_deload, **kw):
    """Cargas do ao vivo serie a serie, registrando as da ficha de deload."""
    feitas, cargas = [], []
    while (nxt := live.next_planned_set(plano, feitas, step_kg=2.5, deload=True, **kw)) is not None:
        cargas.append(nxt["load_kg"])
        feitas.append({"weight_kg": series_deload[len(feitas)]["load_kg"], "set_type": nxt["logged_set_type"]})
    return cargas


def test_piramide_ao_vivo_igual_a_ficha_no_deload():
    plano = [
        {"type": TYPE_PYRAMID, "load_pct": pct, "load_basis": BASIS_E1RM, "reps_min": 8, "reps_max": 8, "rpe": 8}
        for pct in (80, 85, 90)
    ]
    ficha = _ficha(plano)
    series = deload.deload_series(ficha["series"], 2.5, ficha["set_plan"])
    # ancora = a de maior % (indice 2), nunca cortada: sai a do meio
    assert deload.deload_kept_set_indices(ficha["set_plan"]) == [0, 2]
    assert _live_cargas(plano, series, e1rm_kg=100) == [s["load_kg"] for s in series]
    assert [s["load_kg"] for s in series] == [deload.deload_load_kg(80, 2.5), deload.deload_load_kg(90, 2.5)]


def test_deload_com_teto_de_rpe_abaixo_do_deload_e_teto_de_carga():
    top = live.next_planned_set(
        PLANO, _rec((30, WARMUP)), e1rm_kg=100, step_kg=2.5, deload=True, rpe_ceiling=5, max_load_kg=55
    )
    # RPE: teto efetivo 5 vence o do deload (6); carga (#561, ordem da ficha): 100 -> teto do par 55 -> fator
    assert top["rpe"] == 5 and top["load_kg"] == deload.deload_load_kg(55, 2.5) == 32.5
    # a ficha aplica a mesma ordem de corte do RPE
    ficha = _ficha(VALIDO)
    assert {s.get("rpe") for s in deload.deload_series(ficha["series"], 2.5, ficha["set_plan"], 5)[1:]} == {5}


def test_prescricao_real_do_item_de_forca_uma_carga_e_um_corte():
    ficha = _ficha(VALIDO)
    item = {
        "sets_count": 4,
        "reps_target": "3",
        "load_increment_kg": 2.5,
        "load_target": "100",
        "set_plan": ficha["set_plan"],
        "series": ficha["series"],
        "prescription": {"sets_count": 4, "suggested_load_kg": 90, "effective_rpe_ceiling": 5},
    }
    presc = deload.item_deload_prescription(
        track_working_load_kg=None, snapshot=item["prescription"], plan_row=item, step_kg=2.5
    )
    out = deload.deload_plan_item(item, presc)
    ancora = out["series"][1]  # top set
    assert ancora["type"] == TYPE_TOP_SET
    # a carga do item e a da ancora das series (60), nao a da prescricao de deload sobre a sugerida (90 -> 55)
    assert presc.load_kg != ancora["load_kg"]
    assert out["suggested_load_kg"] == out["prescription"]["suggested_load_kg"] == ancora["load_kg"] == 60.0
    assert out["load_target"] == "60.0"
    assert out["sets_count"] == out["prescription"]["sets_count"] == work_sets_count(out["series"]) == 3
    # RPE: teto efetivo (5) antes do do deload, nas series e no item
    assert {s.get("rpe") for s in out["series"][1:]} == {5}
    assert out["rpe_target"] == out["prescription"]["rpe_target"] == "5"
    # o bloco `deload` do item conta a mesma historia: 60% da ancora normal (100) = 60, 3 series, RPE 5
    assert {k: out["deload"][k] for k in ("working_load_kg", "load_kg", "sets_count", "target_rpe")} == {
        "working_load_kg": 100.0, "load_kg": 60.0, "sets_count": 3, "target_rpe": 5,
    }
    # item sem series (fora do motor de forca): RPE do item segue o do deload, como antes
    sem_series = {k: v for k, v in item.items() if k not in ("series", "set_plan")}
    assert deload.deload_plan_item(sem_series, presc)["rpe_target"] == str(deload.DELOAD_TARGET_RPE)


def test_series_sem_set_plan_alinhado_usam_as_proprias_series():
    ficha = _ficha(VALIDO)
    # set_plan desalinhado (tamanho diferente): ancora e corte saem das series
    out = deload.deload_series(ficha["series"], 2.5, ficha["set_plan"][:2])
    assert out == deload.deload_series(ficha["series"], 2.5)
    assert work_sets_count(out) == 3 and out[1]["type"] == TYPE_TOP_SET
    item = {"load_increment_kg": 2.5, "set_plan": ficha["set_plan"][:2], "series": ficha["series"]}
    presc = deload.DeloadPrescription("strength", None, None, deload.DELOAD_TARGET_RPE, None, None)
    plano_item = deload.deload_plan_item(item, presc)
    assert plano_item["suggested_load_kg"] == out[1]["load_kg"] and plano_item["sets_count"] == 3
