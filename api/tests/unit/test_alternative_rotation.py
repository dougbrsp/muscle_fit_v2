import json
from datetime import date, datetime

from app.generation import alternative_rotation as ar

MON = date(2026, 11, 23)  # segunda


def test_week_monday():
    assert ar.week_monday(date(2026, 11, 29)) == MON  # domingo
    assert ar.week_monday(MON) == MON
    assert ar.week_monday(date(2026, 11, 30)) == date(2026, 11, 30)  # segunda seguinte
    assert ar.week_monday(datetime(2026, 11, 25, 23, 0)) == MON


def test_option_index_issue_example():
    base = date(2026, 11, 25)
    datas = [date(2026, 11, 25), date(2026, 12, 2), date(2026, 12, 9), date(2026, 12, 16)]
    got = [ar.option_index(base, d, 3) for d in datas]
    assert got == [(0, 1), (1, 2), (2, 3), (0, 4)]
    assert ar.option_index(base, date(2026, 11, 29), 3) == (0, 1)  # mesma semana
    assert ar.option_index(base, date(2026, 11, 30), 3) == (1, 2)  # segunda seguinte


def test_option_index_n2_n1_sem_base_anterior_ano():
    base = date(2026, 11, 25)
    assert ar.option_index(base, date(2026, 12, 3), 2) == (1, 2)
    assert ar.option_index(base, date(2026, 12, 10), 2) == (0, 3)
    assert ar.option_index(base, date(2027, 3, 1), 1)[0] == 0
    assert ar.option_index(None, date(2026, 11, 28), 3) == (0, 1)
    assert ar.option_index(base, date(2026, 11, 18), 3) == (2, 0)  # semana antes da base
    assert ar.option_index(date(2026, 12, 28), date(2027, 1, 4), 3) == (1, 2)  # virada de ano


def _item(**kw):
    return {"mapping_id": 1, "equipment_id": 10, **kw}


ALTS = [{"mapping_id": 2, "equipment_id": 20}, {"mapping_id": 3, "equipment_id": 30}]


def test_item_options_formas():
    full = [(1, 10), (2, 20), (3, 30)]
    assert ar.item_options(_item()) == [(1, 10)]
    assert ar.item_options(_item(alternatives=ALTS)) == full
    assert ar.item_options(_item(alternatives_json=json.dumps(ALTS))) == full
    assert ar.item_options(_item(alternatives_json=json.dumps(ALTS).encode())) == full
    assert ar.item_options(_item(alternatives_json=ALTS)) == full

    class O:
        mapping_id, equipment_id = 2, 20

    assert ar.item_options(_item(alternatives=[O()])) == [(1, 10), (2, 20)]
    for vazio in (None, "", "  ", []):
        assert ar.item_options(_item(alternatives_json=vazio)) == [(1, 10)]


def test_item_options_corrompido_e_motor_escolhe():
    assert ar.item_options(_item(alternatives_json="{nao json")) == [(1, 10)]
    assert ar.item_options(_item(alternatives=[{"mapping_id": 2}])) == [(1, 10)]
    assert ar.item_options(_item(alternatives="42")) == [(1, 10)]
    # `Infinity` no JSON vira float inf: int(inf) levanta OverflowError, tratado como valor inválido.
    assert ar.item_options(_item(alternatives_json='[{"mapping_id": Infinity, "equipment_id": 2}]')) == [(1, 10)]
    assert ar.item_options(_item(alternatives=[{"mapping_id": 2, "equipment_id": float("-inf")}])) == [(1, 10)]
    assert ar.item_options({"mapping_id": None, "equipment_id": None, "alternatives": ALTS}) == []
    assert ar.item_options({"mapping_id": 1, "equipment_id": None}) == []


def test_circular_order():
    assert ar.circular_order(3, 1) == [1, 2, 0]
    assert ar.circular_order(1, 0) == [0]


def test_find_option():
    item = _item(alternatives=ALTS)
    assert ar.find_option(item, 2, 20) == (1, True)
    assert ar.find_option(item, 3) == (2, True)
    assert ar.find_option(item, 2, 99) == (1, False)
    assert ar.find_option(item, 9, 10) is None


def test_build_rotation_audit():
    a = ar.build_rotation_audit(
        sequence=4, options=[(1, 10), (2, 20), (3, 30)], predicted_index=1, chosen_index=2,
        rotation_week_number=2, reason=ar.REASON_OPTION_UNAVAILABLE_IN_GYM,
    )
    assert a == {
        "kind": "ALTERNATIVE_ROTATION", "sequence": 4, "predicted_option": 2, "chosen_option": 3,
        "options_count": 3, "rotation_week": 2,
        "predicted": {"mapping_id": 2, "equipment_id": 20},
        "chosen": {"mapping_id": 3, "equipment_id": 30},
        "reason": "OPTION_UNAVAILABLE_IN_GYM",
    }
    json.dumps(a)


def test_export_option_by_week_bate_com_option_index():
    out = ar.export_for_frontend()
    assert out["max_options"] == ar.MAX_OPTIONS
    assert out["kind"] == ar.KIND_ALTERNATIVE_ROTATION
    base = date(2026, 1, 5)
    assert set(out["option_by_week"]) == {str(n) for n in range(1, ar.MAX_OPTIONS + 1)}
    for n in range(1, ar.MAX_OPTIONS + 1):
        esperado = [ar.option_index(base, date(2026, 1, 5 + 7 * w), n)[0] + 1 for w in range(ar.MAX_OPTIONS)]
        assert out["option_by_week"][str(n)] == esperado
    assert out["option_by_week"]["3"] == [1, 2, 3]
    assert out["option_by_week"]["2"] == [1, 2, 1]
    assert out["option_by_week"]["1"] == [1, 1, 1]
    json.dumps(out)


def test_todo_motivo_tem_rotulo():
    motivos = {v for k, v in vars(ar).items() if k.startswith("REASON_") and isinstance(v, str)}
    assert motivos and set(ar.export_for_frontend()["reason_labels"]) == motivos
    assert all(r.strip() for r in ar.REASON_LABELS.values())
