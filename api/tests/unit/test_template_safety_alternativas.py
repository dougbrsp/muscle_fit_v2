"""#356 fase A: o relatorio de seguranca avalia cada alternativa com a prescricao do item."""

from __future__ import annotations

from app import template_safety_validation as tsv
from app.domain import training_safety as ts
from app.models import WorkoutPlanTemplateSlotItemIn

REQ = {"drop": "NONE"}
OK = (1, 10)  # par com a tecnica compativel e teto 10
OK2 = (2, 20)
BAD = (3, 30)  # tecnica nao marcada compativel
LOW = (4, 40)  # teto de RPE 7


def _safety_for(pair):
    return ts.build_training_safety(
        exercise_id=pair[0],
        equipment_id=pair[1],
        equipment_max_safe_rpe=7 if pair == LOW else 10,
        equipment_techniques={} if pair == BAD else {"drop": True},
        technique_failure_requirements=REQ,
    )


def _patch(monkeypatch):
    calls = []

    def fake(conn, pairs):
        calls.append(list(pairs))
        return {tuple(p): _safety_for(tuple(p)) for p in pairs}

    monkeypatch.setattr(tsv, "resolve_training_safety_bulk", fake)
    return calls


def _item(pair=OK, alts=(), technique="drop", rpe="8", order=1):
    d = {
        "item_kind": "equipment",
        "item_order": order,
        "mapping_id": pair[0],
        "equipment_id": pair[1],
        "advanced_technique": technique,
        "rpe_target": rpe,
    }
    if alts is not None:
        d["alternatives"] = [{"mapping_id": m, "equipment_id": e} for m, e in alts]
    return d


def _slots(item):
    return [{"sequence": 1, "name": "A", "items": [item]}]


def test_sem_alternativas_formato_inalterado(monkeypatch):
    _patch(monkeypatch)
    bad = tsv.build_safety_report(None, _slots(_item(BAD, rpe=None)))
    legado = tsv.build_safety_report(None, _slots(_item(BAD, rpe=None, alts=None)))  # sem a chave
    assert bad == legado and len(bad) == 1
    assert "option_index" not in bad[0] and "alternativa" not in bad[0]["message"]
    assert set(bad[0]) == {
        "slot_sequence", "slot_name", "item_order", "muscle_group_id", "mapping_id",
        "equipment_id", "technique", "max_safe_rpe", "rpe_target", "code", "message",
    }


def test_tecnica_incompativel_so_na_opcao_3(monkeypatch):
    calls = _patch(monkeypatch)
    report = tsv.build_safety_report(None, _slots(_item(OK, alts=[OK2, BAD])))
    assert len(report) == 1
    assert report[0]["option_index"] == 3
    assert (report[0]["mapping_id"], report[0]["equipment_id"]) == BAD
    assert report[0]["code"] == tsv.CODE_TECHNIQUE_INVALID
    assert len(calls) == 1 and set(calls[0]) == {OK, OK2, BAD}


def test_rpe_acima_do_teto_da_alternativa(monkeypatch):
    _patch(monkeypatch)
    report = tsv.build_safety_report(None, _slots(_item(OK, alts=[LOW], technique=None, rpe="9")))
    assert [(e["code"], e["option_index"]) for e in report] == [(tsv.CODE_RPE_ABOVE_CEILING, 2)]


def test_item_pydantic_e_dict_cru(monkeypatch):
    _patch(monkeypatch)
    raw = _item(OK, alts=[BAD])
    model = WorkoutPlanTemplateSlotItemIn.model_validate(raw)
    from_model = tsv.build_safety_report(None, [{"sequence": 1, "name": "A", "items": [model]}])
    assert from_model == tsv.build_safety_report(None, _slots(raw))
    assert from_model and from_model[0]["option_index"] == 2


def _split(old_alts, new_alts):
    report = [{"slot_sequence": 1, "item_order": 1}]
    return tsv.split_report_by_authorship(report, _slots(_item(alts=new_alts)), _slots(_item(alts=old_alts)))


def test_autoria_alternativa_trocada_acrescentada_removida_e_erro():
    for old, new in [([OK2], [BAD]), ([], [OK2]), ([OK2], []), ([OK2, BAD], [BAD, OK2])]:
        errors, warnings = _split(old, new)
        assert len(errors) == 1 and not warnings


def test_autoria_nada_trocado_e_legado():
    for alts in ([OK2, BAD], []):
        errors, warnings = _split(alts, alts)
        assert not errors and len(warnings) == 1


def test_autoria_legado_sem_a_chave_compara_igual_a_lista_vazia():
    errors, warnings = _split(None, [])
    assert not errors and len(warnings) == 1


def test_has_safety_relevant_input_nao_muda_por_causa_de_alternativas():
    assert not tsv.has_safety_relevant_input(_slots(_item(alts=[OK2], technique=None, rpe=None)))
