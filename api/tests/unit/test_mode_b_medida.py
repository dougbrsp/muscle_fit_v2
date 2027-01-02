"""Medida da série do Modelo até a ficha do Modo B (Lote T2).

`mode_b.item_measure_and_reps` monta a parte da linha da ficha que depende da
medida: copia `measure`/`duration_seconds_target`/`time_window_seconds` do item
do Modelo e, fora de `reps` (`set_measures.is_rep_based`), deixa `reps_target`
e `suggested_reps` em None. Em `reps` (ou sem medida) o resultado é o de
sempre. `freeze_mode_b.reps_fields_for_measure` aplica a mesma regra ao
congelar."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.domain import prescription_service as svc
from app.domain import progression_engine as pe
from app.domain import set_measures
from app.domain.laboral import FLAG_FIELD, LaboralDefaults, laboral_row_fields
from app.domain.prescription_defaults import DEFAULT_REPS_TARGET
from app.domain.set_measures import SetMeasure
from app.generation import freeze_mode_b, mode_b


def _prescricao(reps_target="8-10", reps_max=10):
    return SimpleNamespace(reps_target=reps_target, decision=SimpleNamespace(suggested_reps_max=reps_max))


def test_item_sem_medida_e_o_comportamento_de_antes():
    linha = mode_b.item_measure_and_reps({"reps_target": "12"}, _prescricao())
    assert linha == {
        "measure": SetMeasure.REPS.value,
        "duration_seconds_target": None,
        "time_window_seconds": None,
        "reps_target": "8-10",
        "suggested_reps": 10,
    }
    assert mode_b.item_measure_and_reps({"reps_target": "12"}, None)["reps_target"] == "12"
    assert mode_b.item_measure_and_reps({}, None)["reps_target"] == DEFAULT_REPS_TARGET


def test_item_por_tempo_herda_a_medida_e_fica_sem_reps():
    item = {"measure": SetMeasure.DURATION.value, "duration_seconds_target": 60, "reps_target": None}
    linha = mode_b.item_measure_and_reps(item, _prescricao())
    assert linha["measure"] == SetMeasure.DURATION.value
    assert linha["duration_seconds_target"] == 60
    assert linha["reps_target"] is None and linha["suggested_reps"] is None


def test_item_de_maximo_de_reps_herda_a_janela_e_fica_sem_alvo():
    item = {"measure": SetMeasure.MAX_REPS.value, "time_window_seconds": 30}
    linha = mode_b.item_measure_and_reps(item, None)
    assert linha["measure"] == SetMeasure.MAX_REPS.value
    assert linha["time_window_seconds"] == 30
    assert linha["reps_target"] is None and linha["suggested_reps"] is None


def test_medida_desconhecida_na_linha_le_como_reps():
    linha = mode_b.item_measure_and_reps({"measure": "minutos"}, _prescricao())
    assert linha["measure"] == SetMeasure.REPS.value and linha["reps_target"] == "8-10"


def test_geracao_usa_o_helper_na_linha_da_ficha():
    import inspect

    fonte = inspect.getsource(mode_b.generate_plan_draft_from_equipment_template)
    # M97 F2: o objetivo do item entra para o default de reps (prescription_defaults)
    assert "**item_measure_and_reps(item, prescription, item_goal)" in fonte


# Fora de `reps`: tudo o que o dono marca como só de repetições, mais a sugestão.
SEM_REPS = dict.fromkeys((*set_measures.REP_BASED_ONLY_ITEM_FIELDS, "suggested_reps"))


@pytest.mark.parametrize(
    ("measure", "esperado"),
    [
        (None, {}),
        (SetMeasure.REPS.value, {}),
        (SetMeasure.DURATION.value, SEM_REPS),
        (SetMeasure.MAX_REPS.value, SEM_REPS),
    ],
)
def test_congelamento_tira_as_reps_fora_de_reps(measure, esperado):
    assert freeze_mode_b.reps_fields_for_measure({"measure": measure}) == esperado


def test_congelamento_le_a_medida_da_linha_da_ficha():
    from app import services

    for coluna in ("measure", "duration_seconds_target", "time_window_seconds"):
        assert coluna in services._FREEZE_COLUMNS


# ---------------------------------------------------------------------------
# #754: exercício trocado ou escolhido pelo motor, no orquestrador
# ---------------------------------------------------------------------------

MODELO, ENTROU, EQ = 10, 20, 3

_ITEM = {
    "item_kind": "equipment",
    "item_order": 1,
    "muscle_group_id": 5,
    "mapping_id": MODELO,
    "equipment_id": EQ,
    "sets_count": 3,
    "rest_seconds": 60,
    "reps_target": "10-12",
    "rpe_target": "8",
    "advanced_technique": "drop_set",
    "advanced_technique_applications": 1,
    "warmup_sets_count": 1,
    "warmup_reps": 15,
    "feeler_set_sets_count": 1,
    "feeler_set_reps": 5,
    "peak_contraction_seconds": 2,
}


def _gerar(monkeypatch, item, audit, catalogo=None, segundos=(), *, nota=None, laboral=None):
    """Draft de um slot com um item (ou lista); `audit` é o da resolução. Com
    `nota` (campos da prescrição), a nota é a real, sem dublê."""
    from contextlib import contextmanager

    from app import generation, workout_plan_ai
    from app.intelligence import volume_service

    trocou = bool(audit) and audit.get("kind") != "EQUIPMENT"
    mapping_id = ENTROU if trocou else MODELO
    pedidos, lidos = [], []

    @contextmanager
    def transacao():
        yield object()

    def prescreve(conn, user_id, requests, **_):
        pedidos.extend(requests)
        # A progressão propõe técnica e reps, como faria num par de reps.
        prescricao = SimpleNamespace(
            reps_target="8-10",
            technique="drop_set",
            warnings=(),
            suggested_load_kg=None,
            rpe_target=None,
            decision=SimpleNamespace(
                suggested_reps_max=10,
                suggested_sets=None,
                advanced_technique_parameters=None,
                evidence={},
                to_dict=lambda: dict((nota or {}).get("decision", {})),
            ),
            track_executed=False,
        )
        vars(prescricao).update({k: v for k, v in (nota or {}).items() if k != "decision"})
        return {(mapping_id, EQ): prescricao}

    def medidas(conn, user_id, ids):
        lidos.extend(ids)
        return {i: (catalogo, list(segundos)) for i in lidos}

    patches = {
        "transaction": transacao,
        "resolve_item_equipment": lambda *a, **k: mode_b.ResolvedEquipment(mapping_id, EQ, "eq", 99, audit=audit),
        "_load_names": lambda c, table, ids: {i: f"n{i}" for i in ids},
        "_load_amazfit_names": lambda c, ids: {},
        "gym_contexts_by_gym_equipment": lambda c, ids: {},
        "load_laboral_defaults": lambda c, ids: laboral or {},
        "prescribe_pairs": prescreve,
        "load_entered_measures": medidas,
    }
    if nota is None:
        patches["sheet_progression_note"] = lambda *a: None
    for name, value in patches.items():
        monkeypatch.setattr(mode_b, name, value)
    monkeypatch.setattr(generation, "deterministic_enabled", lambda: True)
    monkeypatch.setattr(workout_plan_ai, "gather_ficha_context", lambda g, u: {"gyms": [], "muscle_recovery": []})
    monkeypatch.setattr(workout_plan_ai, "resolve_gym_name", lambda gym_id, gym_name, gyms: gym_name)
    monkeypatch.setattr(workout_plan_ai, "project_recovery_for_date", lambda *a, **k: [])
    monkeypatch.setattr(volume_service.VolumeService, "get_muscle_activation_for_exercises", lambda self, p: [])
    items = item if isinstance(item, list) else [item]
    draft = mode_b.generate_plan_draft_from_equipment_template(
        template={"id": 3, "name": "T"},
        slot={"id": 7, "name": "A", "sequence": 1, "slot_type": "treino", "items": items},
        gym_id=None,
        gym_name=None,
        plan_date="2027-01-02",
        user_id=1,
        min_rest_seconds=60,
        max_rest_seconds=90,
    )
    return (draft["exercises"] if isinstance(item, list) else draft["exercises"][0]), pedidos[0], lidos


TROCA = {"kind": "EXERCISE", "from_exercise_id": MODELO, "to_exercise_id": ENTROU}
LIVRE = {"kind": mode_b.KIND_FREE_EXERCISE, "from_exercise_id": None, "to_exercise_id": ENTROU}
SEM_TECNICA = (
    "advanced_technique",
    "advanced_technique_applications",
    "warmup_sets_count",
    "warmup_reps",
    "feeler_set_sets_count",
    "feeler_set_reps",
    "peak_contraction_seconds",
)


@pytest.mark.parametrize("audit", [TROCA, LIVRE])
@pytest.mark.parametrize(("segundos", "alvo"), [((60, 40), 40), ((), None)])
def test_troca_para_exercicio_por_tempo(monkeypatch, audit, segundos, alvo):
    linha, pedido, _ = _gerar(monkeypatch, dict(_ITEM), audit, SetMeasure.DURATION.value, segundos)
    assert linha["measure"] == SetMeasure.DURATION.value
    assert linha["duration_seconds_target"] == alvo
    assert linha["reps_target"] is None and linha["suggested_reps"] is None
    assert all(linha[campo] is None for campo in SEM_TECNICA)
    assert linha["sets_count"] == 3 and linha["rest_seconds"] == 60
    assert pedido.model_technique is None and pedido.model_technique_applications is None
    # o snapshot lê a medida da linha
    assert freeze_mode_b.reps_fields_for_measure(linha)["suggested_reps"] is None


def test_troca_para_maximo_de_reps(monkeypatch):
    linha, _, _ = _gerar(monkeypatch, dict(_ITEM), TROCA, SetMeasure.MAX_REPS.value)
    assert linha["measure"] == SetMeasure.MAX_REPS.value
    assert linha["time_window_seconds"] is None and linha["reps_target"] is None
    assert all(linha[campo] is None for campo in SEM_TECNICA)


def test_troca_de_tempo_para_reps(monkeypatch):
    item = {**_ITEM, "measure": SetMeasure.DURATION.value, "duration_seconds_target": 60, "reps_target": None}
    linha, _, _ = _gerar(monkeypatch, item, TROCA, None)
    assert linha["measure"] == SetMeasure.REPS.value
    assert linha["duration_seconds_target"] is None and linha["time_window_seconds"] is None
    assert linha["reps_target"] == "8-10"


@pytest.mark.parametrize("audit", [{}, {"kind": "EQUIPMENT", "from_exercise_id": MODELO, "to_exercise_id": MODELO}])
def test_sem_troca_de_exercicio_a_linha_e_a_do_modelo(monkeypatch, audit):
    item = {**_ITEM, "measure": SetMeasure.DURATION.value, "duration_seconds_target": 60}
    linha, pedido, lidos = _gerar(monkeypatch, item, audit, None)
    assert lidos == []
    assert linha["measure"] == SetMeasure.DURATION.value and linha["duration_seconds_target"] == 60
    assert pedido.model_technique == "drop_set"
    # Fora de `reps`, a linha não leva nenhum campo só de repetições, com ou sem troca.
    assert all(linha[campo] is None for campo in SEM_TECNICA)
    assert "set_plan" not in linha


def test_maximo_de_reps_trocado_por_exercicio_sem_medida_sai_como_hoje(monkeypatch):
    item = {"item_kind": "equipment", "item_order": 1, "muscle_group_id": 5, "mapping_id": MODELO,
            "equipment_id": EQ, "sets_count": 3, "rest_seconds": 60, "measure": SetMeasure.MAX_REPS.value,
            "time_window_seconds": 30}
    sem_troca, _, _ = _gerar(monkeypatch, dict(item), {})
    trocado, pedido, lidos = _gerar(monkeypatch, dict(item), TROCA, None)
    assert lidos == [ENTROU]
    assert trocado["measure"] == SetMeasure.MAX_REPS.value and trocado["time_window_seconds"] == 30
    assert pedido.model_technique is None
    do_exercicio = ("mapping_id", "exercise_name", "amazfit_name")
    assert {k: v for k, v in trocado.items() if k not in do_exercicio} == {
        k: v for k, v in sem_troca.items() if k not in do_exercicio
    }


def test_troca_entre_exercicios_por_tempo_mantem_o_alvo_do_modelo(monkeypatch):
    item = {"item_kind": "equipment", "item_order": 1, "muscle_group_id": 5, "mapping_id": MODELO,
            "equipment_id": EQ, "sets_count": 3, "measure": SetMeasure.DURATION.value, "duration_seconds_target": 60}
    linha, _, _ = _gerar(monkeypatch, item, TROCA, SetMeasure.DURATION.value, (20, 30))
    assert linha["duration_seconds_target"] == 60


def test_troca_de_item_de_forca_tira_o_plano_e_mantem_as_series_de_trabalho(monkeypatch):
    plano = [{"set_type": "warmup"}, {"set_type": "working"}]
    monkeypatch.setattr(mode_b, "engine_value", lambda *_: mode_b.ENGINE_STRENGTH_V1)
    monkeypatch.setattr(mode_b.strength_generation, "work_sets_count", lambda p: 5)
    monkeypatch.setattr(mode_b, "strength_load_inputs", lambda *a: ({}, {}))
    monkeypatch.setattr("app.engine_decision_context.read_pair_load_ceiling", lambda *a: None)
    linha, _, _ = _gerar(monkeypatch, {**_ITEM, "set_plan": plano}, TROCA, SetMeasure.DURATION.value)
    assert linha["sets_count"] == 5
    assert "set_plan" not in linha and "series" not in linha


# ---------------------------------------------------------------------------
# #754: o congelamento relê o item do Modelo; vale a medida da LINHA
# ---------------------------------------------------------------------------


def _congelar(monkeypatch, measure, proposta=None, item_extra=None, nota=None):
    """Snapshot e pedido de uma linha; `proposta` = técnica da progressão."""
    from app import generation
    from app import progression_state as ps

    item = {**_ITEM, **(item_extra or {})}
    pedidos = []

    def prescreve(conn, user_id, requests, **_):
        pedidos.extend(requests)
        decisao = SimpleNamespace(to_dict=lambda: {"suggested_reps_max": 12, **(nota or {}).get("decision", {})})
        prescricao = SimpleNamespace(
            warnings=(), decision=decisao, reps_target="8-12", technique=proposta, suggested_load_kg=None, safety=None, track_executed=False
        )
        vars(prescricao).update({k: v for k, v in (nota or {}).items() if k != "decision"})
        return {r.key: prescricao for r in requests}

    plano = {"id": 55, "user_id": 1, "plan_date": None, "plan_time": None, "template_id": 3, "items": [item]}
    monkeypatch.setattr(generation, "deterministic_enabled", lambda: True)
    monkeypatch.setattr(freeze_mode_b, "_plan_context", lambda *a: plano)
    monkeypatch.setattr(freeze_mode_b, "equipment_by_gym_equipment", lambda *a: {})
    monkeypatch.setattr(freeze_mode_b, "gym_contexts_by_gym_equipment", lambda *a: {})
    monkeypatch.setattr(freeze_mode_b, "projected_readiness", lambda *a: {})
    monkeypatch.setattr(freeze_mode_b, "coherent_equipment_id", lambda *a: EQ)
    monkeypatch.setattr(freeze_mode_b, "prescribe_pairs", prescreve)
    monkeypatch.setattr(ps, "load_primary_groups", lambda *a: ({}, {}))
    row = {"workout_plan_exercise_id": 900, "mapping_id": MODELO, "sets_count": 3, "rpe_target": "8",
           "measure": measure, "duration_seconds_target": 60,
           "preferred_equipment_id": 99}
    if measure == SetMeasure.DURATION.value:
        row.update(reps_target=None, advanced_technique=None)
    else:
        row.update(reps_target="8-12", advanced_technique="drop_set")
    snapshots = freeze_mode_b.freeze_mode_b(
        object(), 55, [row], user_id=1, safety_by_row={}, source="PLAN_CREATED", frozen_at=None
    )
    return snapshots[900], pedidos[0]


@pytest.mark.parametrize("proposta", [None, "drop_set", "gvt"])
def test_congelamento_de_linha_por_tempo_sai_sem_tecnica_nem_reps(monkeypatch, proposta):
    item = {"advanced_technique_duration_seconds": 15, "measure": SetMeasure.REPS.value}
    snapshot, pedido = _congelar(monkeypatch, SetMeasure.DURATION.value, proposta, item)
    assert pedido.model_technique is None
    assert pedido.model_technique_applications is None and pedido.model_technique_duration_seconds is None
    assert snapshot["advanced_technique"] is None and snapshot["advanced_technique_parameters"] is None
    assert snapshot["reps_target"] is None and snapshot["suggested_reps"] is None
    assert snapshot["measure"] == SetMeasure.DURATION.value and snapshot["duration_seconds_target"] == 60


@pytest.mark.parametrize("origem", [None, SetMeasure.DURATION.value])
def test_congelamento_de_linha_por_reps_mantem_a_tecnica(monkeypatch, origem):
    snapshot, pedido = _congelar(monkeypatch, SetMeasure.REPS.value, "drop_set", {"measure": origem})
    assert pedido.model_technique == "drop_set" and pedido.model_technique_applications == 1
    assert snapshot["advanced_technique"] == "drop_set"
    assert snapshot["reps_target"] == "8-12" and snapshot["suggested_reps"] == 12
    assert freeze_mode_b.reps_fields_for_measure({"measure": SetMeasure.REPS.value}) == {}


# ---------------------------------------------------------------------------
# #754: nota da ficha fora de `reps` (nota real, rascunho e congelamento)
# ---------------------------------------------------------------------------

_EXECUTADO = {"track_executed": True, "suggested_load_kg": 40}
_DECISOES = {
    "tecnica": {"decision": pe.APPLY_TECHNIQUE},
    "faixa": {"decision": pe.SET_REP_RANGE_10_12},
    "aumento": {"decision": pe.INCREASE_LOAD, "evidence": {"load_increment_kg": 2.5}},
}


def _notas(monkeypatch, measure, nota):
    rascunho, _, _ = _gerar(monkeypatch, {**_ITEM, "measure": measure}, {}, nota=nota)
    snapshot, _ = _congelar(monkeypatch, measure, nota=nota)
    return rascunho["progression_note"], snapshot["progression_note"]


@pytest.mark.parametrize("measure", [SetMeasure.DURATION.value, SetMeasure.MAX_REPS.value])
@pytest.mark.parametrize("decisao", _DECISOES)
@pytest.mark.parametrize(("carga", "esperado"), [(40, svc.SERIES_TARGET_NOTE), (None, svc.NO_SUGGESTED_LOAD_NOTE)])
def test_nota_fora_de_reps_nao_cita_progressao(monkeypatch, measure, decisao, carga, esperado):
    nota = {**_EXECUTADO, "suggested_load_kg": carga, "decision": _DECISOES[decisao]}
    assert _notas(monkeypatch, measure, nota) == (esperado, esperado)


@pytest.mark.parametrize("decisao", _DECISOES)
def test_nota_em_reps_continua_citando_a_decisao(monkeypatch, decisao):
    notas = _notas(monkeypatch, SetMeasure.REPS.value, {**_EXECUTADO, "decision": _DECISOES[decisao]})
    assert notas[0] == notas[1]
    assert notas[0] not in (svc.SERIES_TARGET_NOTE, svc.NO_SUGGESTED_LOAD_NOTE)


@pytest.mark.parametrize("measure", [SetMeasure.DURATION.value, SetMeasure.MAX_REPS.value])
def test_nota_fora_de_reps_sem_historico_nao_cita_repeticoes(monkeypatch, measure):
    for nota in _notas(monkeypatch, measure, {"decision": {}}):
        assert nota == svc.NO_SUGGESTED_LOAD_NOTE
        assert "faixa" not in nota


@pytest.mark.parametrize("measure", [SetMeasure.DURATION.value, SetMeasure.MAX_REPS.value])
def test_laboral_fora_de_reps_sai_por_reps_como_no_save(monkeypatch, measure):
    linha, _, _ = _gerar(monkeypatch, {**_ITEM, "measure": measure}, {}, laboral={MODELO: LaboralDefaults()})
    no_save = laboral_row_fields(LaboralDefaults(), linha, str)
    assert linha[FLAG_FIELD] is True
    assert no_save["reps_target"] and no_save["suggested_reps"]
    assert (linha["reps_target"], linha["suggested_reps"]) == (no_save["reps_target"], no_save["suggested_reps"])


@pytest.mark.parametrize("measure", [SetMeasure.DURATION.value, SetMeasure.MAX_REPS.value])
@pytest.mark.parametrize(
    ("carga", "esperado"), [(40, svc.NO_DIRECT_WORK_REASON), (None, svc.NO_DIRECT_WORK_NO_LOAD_REASON)]
)
def test_nota_de_skip_fora_de_reps_e_a_do_dia_sem_trabalho_direto(monkeypatch, measure, carga, esperado):
    nota = {**_EXECUTADO, "suggested_load_kg": carga, "decision": {"decision": pe.SKIP}}
    assert _notas(monkeypatch, measure, nota) == (esperado, esperado)


# ---------------------------------------------------------------------------
# #754: selo de aquecimento
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("medidas", "selos"),
    [
        ((SetMeasure.DURATION.value, None, None), [False, True, False]),
        ((None, SetMeasure.DURATION.value, None), [True, False, False]),
    ],
)
def test_selo_de_aquecimento_so_em_linha_por_reps(monkeypatch, medidas, selos):
    itens = [{**_ITEM, "item_order": n, "measure": m} for n, m in enumerate(medidas, start=1)]
    linhas, _, _ = _gerar(monkeypatch, itens, {})
    assert [linha["warmup"] for linha in linhas] == selos
