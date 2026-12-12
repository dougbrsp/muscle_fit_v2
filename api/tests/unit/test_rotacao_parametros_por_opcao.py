"""#507: parametros proprios por opcao da rotacao (dono `alternative_rotation`)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from datetime import date, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException

from app.intelligence.dashboard import engine_service as es
from app import template_safety_validation as tsv
from app import template_versions as tv
from app.generation import alternative_rotation as rot
from app.models import SlotItemAlternativeIn, WorkoutPlanTemplateIn, WorkoutPlanTemplateSlotItemIn
from app.workout_plan_templates import _validate_template_payload

sys.path.insert(0, str(Path(__file__).parent))  # reaproveita as fixtures dos testes irmaos (sem prepend do pytest aqui)
from test_mode_b_alternativas import ALTS, DIRETA, MARTELO, SCOTT, _gerar, _item as _mb_item
from test_template_safety_alternativas import LOW, OK, _patch

P2 = {"mapping_id": 20, "equipment_id": 4}
P3 = {"mapping_id": 30, "equipment_id": 5}


def _base(**extra):
    return {"mapping_id": 2, "equipment_id": 3, "sets_count": 3, "rpe_target": "8", "rest_seconds": 60,
            "measure": "reps", "reps_target": "8-12", **extra}


# 1. Dono --------------------------------------------------------------------

def test_campos_do_dono():
    assert rot.OPTION_PARAM_FIELDS == ("sets_count", "rpe_target", "rest_seconds", "measure", "time_window_seconds")


def test_entry_params_omite_ausente_e_nulo_dict_e_objeto():
    assert rot.entry_params({"mapping_id": 1, "equipment_id": 2, "sets_count": None, "rest_seconds": 0}) == {"rest_seconds": 0}
    assert rot.entry_params(SimpleNamespace(sets_count=4, rpe_target=None)) == {"sets_count": 4}
    assert rot.entry_params({}) == {}


def test_heranca_campo_ausente_vem_do_item():
    item = _base(alternatives=[{**P2, "sets_count": 5}])
    eff = rot.effective_item(item, 1)
    assert (eff["mapping_id"], eff["equipment_id"]) == (20, 4)
    assert eff["sets_count"] == 5
    assert (eff["rpe_target"], eff["rest_seconds"], eff["measure"]) == ("8", 60, "reps")


@pytest.mark.parametrize("campo,valor", [("sets_count", 5), ("rpe_target", "9"), ("rest_seconds", 120), ("measure", "reps"),
                                          ("time_window_seconds", 90)])
def test_cada_campo_sobrepoe_o_do_item(campo, valor):
    item = _base(alternatives=[{**P2, campo: valor}, P3])
    assert rot.option_params(item, 1) == {campo: valor}
    assert rot.effective_item(item, 1)[campo] == valor
    assert rot.effective_item(item, 2).get(campo) == item.get(campo)  # a opcao 3 nao herda da 2


def test_opcao_1_e_o_proprio_item():
    item = _base(alternatives=[{**P2, "sets_count": 9}])
    assert rot.option_params(item, 0) == {}
    assert rot.effective_item(item, 0) == item


@pytest.mark.parametrize("k", [3, 7, -1])
def test_opcao_inexistente_ou_negativa_nao_levanta(k):
    item = _base(alternatives=[{**P2, "sets_count": 9}])
    assert rot.option_params(item, k) == {}
    assert rot.effective_item(item, k) == item


def test_alternativas_corrompidas_sem_parametros():
    item = _base(alternatives_json="{nao e json")
    assert rot.option_params(item, 1) == {}
    assert rot.effective_item(item, 1) == item


def test_alternatives_json_texto_traz_os_parametros():
    item = _base(alternatives_json=json.dumps([{**P2, "rpe_target": "10"}]))
    assert rot.option_params(item, 1) == {"rpe_target": "10"}


def test_troca_de_medida_zera_duracao_e_janela_herdadas():
    item = _base(measure="duration", duration_seconds_target=45, time_window_seconds=30, alternatives=[{**P2, "measure": "max_reps"}])
    eff = rot.effective_item(item, 1)
    assert eff["measure"] == "max_reps"
    assert eff["duration_seconds_target"] is None and eff["time_window_seconds"] is None


def test_troca_de_medida_mantem_a_janela_propria_da_opcao():
    item = _base(duration_seconds_target=45, alternatives=[{**P2, "measure": "max_reps", "time_window_seconds": 60}])
    eff = rot.effective_item(item, 1)
    assert eff["duration_seconds_target"] is None and eff["time_window_seconds"] == 60


def test_mesma_medida_nao_zera_a_duracao():
    item = _base(measure="duration", duration_seconds_target=45, alternatives=[{**P2, "measure": "duration"}])
    assert rot.effective_item(item, 1)["duration_seconds_target"] == 45


def test_param_sem_medida_nao_zera_a_duracao():
    item = _base(measure="duration", duration_seconds_target=45, alternatives=[{**P2, "sets_count": 2}])
    assert rot.effective_item(item, 1)["duration_seconds_target"] == 45


def test_effective_item_nao_muta_o_item():
    item = _base(alternatives=[{**P2, "sets_count": 5}])
    antes = json.dumps(item, sort_keys=True)
    rot.effective_item(item, 1)
    assert json.dumps(item, sort_keys=True) == antes


def test_effective_item_aceita_modelo_pydantic():
    m = WorkoutPlanTemplateSlotItemIn(item_order=1, item_kind="equipment", muscle_group_id=1, mapping_id=2, equipment_id=3,
                                      sets_count=3, alternatives=[{**P2, "sets_count": 6}])
    assert rot.effective_item(m, 1)["sets_count"] == 6


# Modelo de entrada ------------------------------------------------------------

def test_modelo_omite_nulos_no_dump_e_guarda_os_preenchidos():
    assert SlotItemAlternativeIn(**P2).model_dump() == P2
    assert SlotItemAlternativeIn(**P2, sets_count=4, rest_seconds=90).model_dump() == {**P2, "sets_count": 4, "rest_seconds": 90}
    item = WorkoutPlanTemplateSlotItemIn(item_order=1, item_kind="equipment", muscle_group_id=1, mapping_id=2, equipment_id=3,
                                         alternatives=[P2, {**P3, "rpe_target": "9"}])
    dumped = item.model_dump()["alternatives"]
    assert dumped[0] == P2 and dumped[1]["rpe_target"] == "9"


@pytest.mark.parametrize("rest", [0, 601])
def test_modelo_recusa_descanso_fora_da_faixa(rest):
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        SlotItemAlternativeIn(**P2, rest_seconds=rest)


# 2. Validacao -----------------------------------------------------------------

def _modelo(item_extra):
    item = {"item_order": 1, "item_kind": "equipment", "muscle_group_id": 1, "equipment_id": 5, "mapping_id": 100,
            "sets_count": 3, **item_extra}
    return WorkoutPlanTemplateIn(name="M", volume_mode="equipment_series",
                                 slots=[{"sequence": 1, "name": "S1", "items": [item]}])


def _recusa(model):
    with pytest.raises(HTTPException) as exc:
        _validate_template_payload(model)
    assert exc.value.status_code == 422
    assert "S1" in exc.value.detail and "alternativa 2" in exc.value.detail
    return exc.value.detail


def test_422_max_reps_com_reps_target_do_item():
    _recusa(_modelo({"reps_target": "8-12", "alternatives": [{"mapping_id": 200, "equipment_id": 6, "measure": "max_reps"}]}))


def test_422_max_reps_com_bloco_avancado_do_item():
    _recusa(_modelo({"advanced_technique": "drop_set", "alternatives": [{"mapping_id": 200, "equipment_id": 6, "measure": "max_reps"}]}))


def test_422_cita_a_opcao_certa_quando_e_a_terceira():
    m = _modelo({"reps_target": "8-12", "alternatives": [
        {"mapping_id": 200, "equipment_id": 6, "sets_count": 4},
        {"mapping_id": 201, "equipment_id": 6, "measure": "max_reps"}]})
    with pytest.raises(HTTPException) as exc:
        _validate_template_payload(m)
    assert "alternativa 3" in exc.value.detail


def test_422_medida_desconhecida_na_opcao():
    _recusa(_modelo({"alternatives": [{"mapping_id": 200, "equipment_id": 6, "measure": "banana"}]}))


def test_opcao_max_reps_sem_reps_target_e_valida():
    _validate_template_payload(_modelo({"alternatives": [{"mapping_id": 200, "equipment_id": 6, "measure": "max_reps"}]}))


def test_opcao_so_com_series_ou_rpe_nao_dispara_a_validacao_de_medida():
    # item com reps_target segue valido: so a medida/janela propria da opcao e revalidada
    _validate_template_payload(_modelo({"reps_target": "8-12", "alternatives": [
        {"mapping_id": 200, "equipment_id": 6, "sets_count": 4, "rpe_target": "9"}]}))


def test_rpe_da_opcao_acima_do_teto_do_par_vira_achado_na_alternativa(monkeypatch):
    _patch(monkeypatch)
    item = {"item_kind": "equipment", "item_order": 1, "mapping_id": OK[0], "equipment_id": OK[1], "rpe_target": "8",
            "alternatives": [{"mapping_id": LOW[0], "equipment_id": LOW[1], "rpe_target": "9"}]}
    report = tsv.build_safety_report(None, [{"sequence": 1, "name": "A", "items": [item]}])
    assert [(e["code"], e["option_index"], e["rpe_target"]) for e in report] == [(tsv.CODE_RPE_ABOVE_CEILING, 2, "9")]


def test_rpe_proprio_abaixo_do_teto_evita_o_achado_que_o_do_item_geraria(monkeypatch):
    _patch(monkeypatch)
    item = {"item_kind": "equipment", "item_order": 1, "mapping_id": OK[0], "equipment_id": OK[1], "rpe_target": "9",
            "alternatives": [{"mapping_id": LOW[0], "equipment_id": LOW[1], "rpe_target": "7"}]}
    assert tsv.build_safety_report(None, [{"sequence": 1, "name": "A", "items": [item]}]) == []


def test_alternativa_sem_rpe_proprio_herda_o_do_item(monkeypatch):
    _patch(monkeypatch)
    item = {"item_kind": "equipment", "item_order": 1, "mapping_id": OK[0], "equipment_id": OK[1], "rpe_target": "9",
            "alternatives": [{"mapping_id": LOW[0], "equipment_id": LOW[1]}]}
    report = tsv.build_safety_report(None, [{"sequence": 1, "name": "A", "items": [item]}])
    assert [(e["code"], e["rpe_target"]) for e in report] == [(tsv.CODE_RPE_ABOVE_CEILING, "9")]


def test_rpe_so_na_alternativa_conta_como_entrada_de_seguranca():
    s = lambda alt: [{"sequence": 1, "name": "A", "items": [{"item_kind": "equipment", "item_order": 1, "alternatives": [alt]}]}]
    assert not tsv.has_safety_relevant_input(s({"mapping_id": 1, "equipment_id": 2}))
    assert tsv.has_safety_relevant_input(s({"mapping_id": 1, "equipment_id": 2, "rpe_target": "9"}))


def _fp(alts):
    return tsv._item_fingerprint({"item_kind": "equipment", "item_order": 1, "mapping_id": 1, "equipment_id": 2,
                                  "alternatives": alts})


def test_fingerprint_muda_com_parametro_da_alternativa_e_nao_sem_ele():
    a = {"mapping_id": 20, "equipment_id": 4}
    assert _fp([a]) == _fp([dict(a)])
    assert _fp([a]) != _fp([{**a, "rpe_target": "9"}])
    assert _fp([{**a, "rpe_target": "9"}]) != _fp([{**a, "rpe_target": "10"}])
    assert _fp([{**a, "sets_count": None}]) == _fp([a])  # nulo = herda


# 3. Persistencia --------------------------------------------------------------

def _slots(**extra):
    item = {"item_order": 1, "item_kind": "equipment", "muscle_group_id": 1, "mapping_id": 2, "equipment_id": 3,
            "sets_count": 3, **extra}
    return [{"sequence": 1, "name": "A", "items": [item]}]


def test_alternative_pairs_forma_de_antes_sem_parametros():
    assert tv._alternative_pairs({"alternatives": [P2, P3]}) == [P2, P3]
    assert tv._alternative_pairs({"alternatives": [{**P2, "sets_count": None}]}) == [P2]


def test_alternative_pairs_leva_os_parametros():
    assert tv._alternative_pairs({"alternatives": [{**P2, "sets_count": 4, "measure": "max_reps"}]}) == [
        {**P2, "sets_count": 4, "measure": "max_reps"}]


def test_canonica_sem_parametros_e_a_tupla_de_pares_de_antes():
    canon = tv.canonical_slots(_slots(alternatives=[P2, P3]))
    assert _alts_canonicas(canon) == (tv._ALTERNATIVES_FIELD, ((20, 4), (30, 5)))


def _alts_canonicas(canon):
    return next(t for t in _flatten(canon) if t and t[0] == tv._ALTERNATIVES_FIELD)


def _flatten(x):
    if isinstance(x, tuple):
        yield x
        for y in x:
            yield from _flatten(y)
    elif isinstance(x, list):
        for y in x:
            yield from _flatten(y)


def test_canonica_com_nulos_e_igual_a_sem_parametros():
    assert tv.canonical_slots(_slots(alternatives=[{**P2, "sets_count": None, "rpe_target": None}, P3])) == \
        tv.canonical_slots(_slots(alternatives=[P2, P3]))


@pytest.mark.parametrize("param", [{"sets_count": 4}, {"rpe_target": "9"}, {"rest_seconds": 90}, {"measure": "max_reps"},
                                    {"time_window_seconds": 60}])
def test_mudar_um_parametro_muda_a_forma_canonica(param):
    sem = tv.canonical_slots(_slots(alternatives=[P2, P3]))
    com = tv.canonical_slots(_slots(alternatives=[{**P2, **param}, P3]))
    assert com != sem
    outro = {k: (v + 1 if isinstance(v, int) else ("10" if v == "9" else "duration")) for k, v in param.items()}
    assert tv.canonical_slots(_slots(alternatives=[{**P2, **outro}, P3])) != com


def test_parametro_em_outra_opcao_tambem_muda_a_forma():
    a = tv.canonical_slots(_slots(alternatives=[{**P2, "sets_count": 4}, P3]))
    b = tv.canonical_slots(_slots(alternatives=[P2, {**P3, "sets_count": 4}]))
    assert a != b


def test_canonica_normaliza_escala_do_banco_vs_payload():
    payload = tv.canonical_slots(_slots(alternatives=[{**P2, "sets_count": 4, "rest_seconds": 90}]))
    banco = tv.canonical_slots(_slots(alternatives_json=json.dumps([{**P2, "sets_count": "4", "rest_seconds": "90"}])))
    assert payload == banco


def test_ida_e_volta_json_com_parametros():
    model = WorkoutPlanTemplateSlotItemIn(item_order=1, item_kind="equipment", muscle_group_id=1, mapping_id=2, equipment_id=3,
                                          sets_count=3, alternatives=[{**P2, "sets_count": 5, "rpe_target": "9", "rest_seconds": 45},
                                                                       {**P3, "measure": "max_reps", "time_window_seconds": 60}])
    gravado = json.dumps(model.model_dump()["alternatives"])
    volta = tv.load_version_tree(_Leitor(gravado), 1)[0]["items"][0]["alternatives"]
    assert volta == json.loads(gravado)
    assert volta[0] == {**P2, "sets_count": 5, "rpe_target": "9", "rest_seconds": 45}
    # so o trecho das alternativas: o resto da tupla difere por defaults do pydantic
    assert _alts_canonicas(tv.canonical_slots([{"sequence": 1, "name": "A", "items": [model]}])) == \
        _alts_canonicas(tv.canonical_slots(_slots(alternatives_json=gravado)))


class _Leitor:
    def __init__(self, valor):
        self.valor, self.n = valor, 0

    def execute(self, sql, params=None):
        self.n += 1

    def fetchall(self):
        if self.n == 1:
            return [{"id": 1, "sequence": 1}]
        return [{"id": 9, "slot_id": 1, "item_order": 1, "alternatives_json": self.valor}]


# 4/5. Geracao e congelamento -----------------------------------------------------

def _linha(draft, mapping_id):
    return next(e for e in draft["exercises"] if e["mapping_id"] == mapping_id)


def _rosca(alts):
    return [_mb_item(DIRETA, 2, 1, alts)]


PARAMS_SCOTT = {"sets_count": 5, "rpe_target": "9", "rest_seconds": 120}



def test_geracao_semana_2_usa_parametros_da_opcao(monkeypatch):
    alts = [{**ALTS[0], **PARAMS_SCOTT}, ALTS[1]]
    draft, _, prescribed = _gerar(monkeypatch, _rosca(alts), plan_date="2026-11-09")
    linha = _linha(draft, SCOTT)
    assert linha["rpe_target"] == "9" and linha["rest_seconds"] == 120
    assert prescribed[0].model_sets_count == 5 and prescribed[0].model_rpe_target == "9"
    assert linha["measure"] == "reps"


def test_geracao_opcao_1_e_opcao_3_sem_parametros_mantem_os_do_item(monkeypatch):
    alts = [{**ALTS[0], **PARAMS_SCOTT}, ALTS[1]]
    for data, par in (("2026-11-04", DIRETA), ("2026-11-18", MARTELO)):
        draft, _, prescribed = _gerar(monkeypatch, _rosca(alts), plan_date=data)
        linha = _linha(draft, par)
        assert (linha["rpe_target"], linha["rest_seconds"]) == ("8", 60)
        assert prescribed[0].model_sets_count == 3


def test_geracao_reps_continuam_do_motor_mesmo_com_opcao_parametrizada(monkeypatch):
    alts = [{**ALTS[0], **PARAMS_SCOTT}, ALTS[1]]
    sem = _gerar(monkeypatch, _rosca(ALTS), plan_date="2026-11-09")[0]
    com = _gerar(monkeypatch, _rosca(alts), plan_date="2026-11-09")[0]
    assert _linha(com, SCOTT)["reps_target"] == _linha(sem, SCOTT)["reps_target"]


def test_geracao_opcao_com_medida_propria(monkeypatch):
    alts = [{**ALTS[0], "measure": "max_reps", "time_window_seconds": 60}, ALTS[1]]
    items = [{k: v for k, v in _rosca(alts)[0].items() if k != "reps_target"}]
    draft, _, _ = _gerar(monkeypatch, items, plan_date="2026-11-09")
    assert _linha(draft, SCOTT)["measure"] == "max_reps"


def test_regressao_geracao_sem_parametros_igual_a_de_antes(monkeypatch):
    # alternativas so com o par (forma de antes) x alternativas com parametros nulos
    nulos = [{**a, **{f: None for f in rot.OPTION_PARAM_FIELDS}} for a in ALTS]
    for data in ("2026-11-04", "2026-11-09", "2026-11-18"):
        a = _gerar(monkeypatch, _rosca(ALTS), plan_date=data)[0]
        b = _gerar(monkeypatch, _rosca(nulos), plan_date=data)[0]
        assert a["exercises"] == b["exercises"]
        assert a["raw_payload"]["generation_audit"] == b["raw_payload"]["generation_audit"]


# Congelamento ---------------------------------------------------------------------

NOW = datetime(2026, 11, 9, 8, 0)


def _congelar(monkeypatch, item, row_extra, *, capture=None):
    import app.generation as generation
    from app.generation import freeze_mode_b as fz

    monkeypatch.setattr(generation, "deterministic_enabled", lambda: True)
    monkeypatch.setattr(fz, "_plan_context", lambda conn, plan_id: {
        "id": plan_id, "user_id": 1, "plan_date": date(2026, 11, 9), "plan_time": None, "template_id": 3, "items": [dict(item)]})
    monkeypatch.setattr(fz, "equipment_by_gym_equipment", lambda conn, ids: {})
    monkeypatch.setattr(fz, "gym_contexts_by_gym_equipment", lambda conn, ids: {})
    monkeypatch.setattr(fz, "projected_readiness", lambda *a: {})
    monkeypatch.setattr(fz, "coherent_equipment_id", lambda conn, by_gym, row, plan_id: int(row["preferred_equipment_id"]) - 1000)
    from app import progression_state as ps
    monkeypatch.setattr(ps, "load_primary_groups", lambda conn, ids: ({}, {}))

    def fake_prescribe(conn, user_id, requests, **k):
        if capture is not None:
            capture.extend(requests)
        out = {}
        for r in requests:
            decision = SimpleNamespace(to_dict=lambda r=r: {"suggested_sets": r.model_sets_count, "suggested_reps_max": 12,
                                                            "reason": "teste"})
            out[r.key] = SimpleNamespace(warnings=[], decision=decision, reps_target="8-12", technique=None,
                                         suggested_load_kg=20.0, safety=None)
        return out

    monkeypatch.setattr(fz, "prescribe_pairs", fake_prescribe)
    row = {"workout_plan_exercise_id": 900, "sequence": 1, "mapping_id": SCOTT, "preferred_equipment_id": 1 + 1000,
           "sets_count": 3, "reps_target": "8-12", "rpe_target": "8", "rest_seconds": 60, "training_goal": None,
           "measure": "reps", "load_target": None, **row_extra}
    return fz.freeze_mode_b(object(), 55, [row], user_id=1, safety_by_row={}, source="PLAN_CREATED", frozen_at=NOW)


def _item_modelo(alts):
    return {**_mb_item(DIRETA, 2, 1), "alternatives": alts}


def test_snapshot_da_linha_da_opcao_parametrizada_bate_com_o_rascunho(monkeypatch):
    alts = [{**ALTS[0], **PARAMS_SCOTT}, ALTS[1]]
    draft, _, _ = _gerar(monkeypatch, _rosca(alts), plan_date="2026-11-09")
    linha = _linha(draft, SCOTT)
    visto: list[Any] = []
    snaps = _congelar(monkeypatch, _item_modelo(alts), {
        k: linha[k] for k in ("sets_count", "rpe_target", "rest_seconds", "measure")}, capture=visto)
    snap = snaps[900]
    assert snap["sets_count"] == linha["sets_count"] == 5
    assert snap["rpe_target"] == linha["rpe_target"] == "9"
    assert linha["rest_seconds"] == 120  # o snapshot nao leva descanso: ele fica na linha da ficha
    assert snap["reps_target"] == "8-12"  # reps: do motor
    assert visto[0].model_rpe_target == "9"


def test_snapshot_opcao_parametrizada_ignora_os_parametros_do_item_na_linha(monkeypatch):
    # linha antiga/sem os parametros gravados: o RPE do modelo vem da opcao
    alts = [{**ALTS[0], **PARAMS_SCOTT}, ALTS[1]]
    snap = _congelar(monkeypatch, _item_modelo(alts), {"sets_count": 3, "rpe_target": "8"})[900]
    assert snap["rpe_target"] == "9"


def test_regressao_snapshot_sem_parametros_igual_ao_de_antes(monkeypatch):
    a = _congelar(monkeypatch, _item_modelo(ALTS), {})[900]
    nulos = [{**x, **{f: None for f in rot.OPTION_PARAM_FIELDS}} for x in ALTS]
    b = _congelar(monkeypatch, _item_modelo(nulos), {})[900]
    assert a == b
    assert a["rpe_target"] == "8" and a["sets_count"] == 3


@pytest.mark.parametrize("linha,esperado", [(5, 5), (4, 5), (3, 3)])
def test_congelamento_parte_das_series_da_opcao_casada(monkeypatch, linha, esperado):
    # 5 = o que o rascunho grava; 4 = ceil(5 x 0,75) (dose reduzida): a partida e a da opcao (5).
    # 3 = as series do item numa linha da opcao 5: `base_sets_for_freeze` a le como edicao do usuario.
    alts = [{**ALTS[0], "sets_count": 5}, ALTS[1]]
    assert _congelar(monkeypatch, _item_modelo(alts), {"sets_count": linha})[900]["sets_count"] == esperado


# --- sets_count da alternativa -------------------------------------------------------

@pytest.mark.parametrize("n", [0, -1])
def test_modelo_recusa_series_da_alternativa_menor_que_1(n):
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match="alternativa: sets_count deve ser >= 1"):
        SlotItemAlternativeIn(**P2, sets_count=n)


def test_422_series_da_alternativa_invalida_via_item():
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match="alternativa"):
        _modelo({"alternatives": [{"mapping_id": 200, "equipment_id": 6, "sets_count": 0}]})


def test_modelo_aceita_uma_serie_na_alternativa():
    assert SlotItemAlternativeIn(**P2, sets_count=1).sets_count == 1


def test_descanso_do_item_tem_o_mesmo_teto_da_alternativa():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        WorkoutPlanTemplateSlotItemIn(item_order=1, item_kind="equipment", mapping_id=2, equipment_id=3, rest_seconds=601)


# --- RPE da alternativa renormalizado com as series do item ---------------------------

def test_rpe_da_alternativa_sem_series_proprias_sai_como_o_do_item_com_as_series_dele():
    rampa = "7-8-9-9-9"
    item = {"item_order": 1, "item_kind": "equipment", "mapping_id": 2, "equipment_id": 3, "sets_count": 3}
    com_alt = WorkoutPlanTemplateSlotItemIn(**item, alternatives=[{**P2, "rpe_target": rampa}])
    do_item = WorkoutPlanTemplateSlotItemIn(**item, rpe_target=rampa)
    assert com_alt.alternatives[0].rpe_target == do_item.rpe_target


# --- engine_service.match_planned: PLANEJADO da opcao casada --------------------------

def _linha_ficha(alts, **extra):
    return {"template_item_id": 1, "item_order": 1, "item_kind": "equipment", "exercise_id": 10, "equipment_id": 7,
            "sets_count": 3, "rpe_target": "8", "reps_target": "8-12", "advanced_technique": "drop_set",
            "alternatives_json": json.dumps(alts), **extra}


def _casar(exercicio, alts):
    usados: set[int] = set()
    return es.match_planned(exercise_id=exercicio, template_rows=[_linha_ficha(alts)], used_template_items=usados), usados


def test_planejado_da_opcao_casada_traz_series_e_rpe_proprios_e_o_resto_do_item():
    planejado, usados = _casar(20, [{"mapping_id": 20, "equipment_id": 8, "sets_count": 5, "rpe_target": "9"}])
    assert (planejado["sets_count"], planejado["rpe_target"]) == (5, "9")
    assert (planejado["reps_target"], planejado["advanced_technique"]) == ("8-12", "drop_set")
    assert usados == {1}


def test_planejado_da_opcao_sem_parametros_e_a_opcao_1_valem_os_do_item():
    planejado, usados = _casar(20, [{"mapping_id": 20, "equipment_id": 8}])
    assert (planejado["sets_count"], planejado["rpe_target"]) == (3, "8")
    assert usados == {1}
    # opcao 1 (exercicio do proprio item): o item, ignorando parametros das alternativas
    planejado, _ = _casar(10, [{"mapping_id": 20, "equipment_id": 8, "sets_count": 5, "rpe_target": "9"}])
    assert (planejado["sets_count"], planejado["rpe_target"]) == (3, "8")


def test_planejado_so_series_proprias_herda_o_rpe_do_item():
    planejado, _ = _casar(20, [{"mapping_id": 20, "equipment_id": 8, "sets_count": 4}])
    assert (planejado["sets_count"], planejado["rpe_target"]) == (4, "8")


# --- objetivo diferente de hipertrofia: opcao primeiro, depois o ajuste do objetivo ----

def test_geracao_forca_ajusta_os_parametros_da_opcao_ao_objetivo(monkeypatch):
    # 5 series e RPE 10 (opcao) acima do teto de forca: o ajuste incide sobre a opcao
    alts = [{**ALTS[0], "sets_count": 5, "rpe_target": "10"}, ALTS[1]]
    draft, _, prescribed = _gerar(monkeypatch, _rosca(alts), plan_date="2026-11-09",
                                  template={"id": 3, "name": "T", "training_goal": "strength"})
    linha = _linha(draft, SCOTT)
    assert linha["rpe_target"] == "9"  # teto de forca, nao o 8 do item nem o 10 da opcao
    assert prescribed[0].model_sets_count == 3 and linha["sets_count"] == 3  # teto de series de forca
    assert prescribed[0].model_rpe_target == "9"


def test_congelamento_forca_ajusta_os_parametros_da_opcao(monkeypatch):
    alts = [{**ALTS[0], "rpe_target": "10"}, ALTS[1]]
    visto: list[Any] = []
    _congelar(monkeypatch, _item_modelo(alts), {"training_goal": "strength", "rpe_target": "10"}, capture=visto)
    assert visto[0].model_rpe_target == "9"
