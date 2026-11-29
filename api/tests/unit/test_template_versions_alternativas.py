"""Alternativas da posição (#356 fase A): coluna `alternatives_json` em
`ITEM_FIELDS` (SELECT, INSERT, cópia), leitura como `alternatives`, e forma
canônica que só muda quando as alternativas mudam (inclusive a ordem)."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from app import template_versions as tv
from app.models import SlotItemAlternativeIn, WorkoutPlanTemplateSlotItemIn

P2 = {"mapping_id": 20, "equipment_id": 4}
P3 = {"mapping_id": 30, "equipment_id": 5}


def _item(**extra):
    base = {"item_order": 1, "item_kind": "equipment", "muscle_group_id": 1, "mapping_id": 2, "equipment_id": 3}
    return {**base, **extra}


def _slots(**extra):
    return [{"sequence": 1, "name": "A", "items": [_item(sets_count=3, **extra)]}]


def test_modelo_aceita_0_1_e_2_e_recusa_3_e_ids_nao_positivos():
    assert WorkoutPlanTemplateSlotItemIn(**_item()).alternatives == []
    assert len(WorkoutPlanTemplateSlotItemIn(**_item(alternatives=[P2])).alternatives) == 1
    assert len(WorkoutPlanTemplateSlotItemIn(**_item(alternatives=[P2, P3])).alternatives) == 2
    with pytest.raises(ValidationError):
        WorkoutPlanTemplateSlotItemIn(**_item(alternatives=[P2, P3, {"mapping_id": 1, "equipment_id": 1}]))
    for ruim in ({"mapping_id": 0, "equipment_id": 1}, {"mapping_id": 1, "equipment_id": -1}):
        with pytest.raises(ValidationError):
            SlotItemAlternativeIn(**ruim)


def test_coluna_esta_nos_tres_sql():
    assert tv.ITEM_FIELDS[-1] == "alternatives_json"
    assert "i.alternatives_json" in tv.VERSION_ITEMS_SQL
    assert "i.alternatives_json" in tv.COPY_ITEMS_SQL
    assert "alternatives_json" in tv.INSERT_ITEM_SQL
    assert tv.INSERT_ITEM_SQL.count("%s") == len(tv.ITEM_FIELDS) + 1


class _Cur:
    lastrowid = 7

    def __init__(self):
        self.calls = []

    def execute(self, sql, params=None):
        self.calls.append((sql, params))


def _gravado(item):
    cur = _Cur()
    tv.insert_version_slots(cur, 1, 1, [{"sequence": 1, "name": "A", "items": [item]}])
    sql, params = cur.calls[-1]
    assert sql == tv.INSERT_ITEM_SQL
    return params[1 + tv.ITEM_FIELDS.index("alternatives_json")]


def test_insert_recebe_lista_de_dicts_ou_none():
    assert _gravado(WorkoutPlanTemplateSlotItemIn(**_item())) is None
    modelo = WorkoutPlanTemplateSlotItemIn(**_item(alternatives=[P2, P3]))
    assert _gravado(modelo) == [P2, P3]
    assert _gravado(_item(alternatives=[])) is None


class _Leitor:
    def __init__(self, valor):
        self.valor = valor
        self.n = 0

    def execute(self, sql, params=None):
        self.n += 1

    def fetchall(self):
        if self.n == 1:
            return [{"id": 1, "sequence": 1}]
        return [{"id": 9, "slot_id": 1, "item_order": 1, "alternatives_json": self.valor}]


@pytest.mark.parametrize(
    "bruto, esperado",
    [
        (None, []),
        ("", []),
        (json.dumps([P2, P3]), [P2, P3]),
        (json.dumps([P3, P2]).encode(), [P3, P2]),
        ([P2], [P2]),
    ],
)
def test_leitura_entrega_alternatives_sem_a_coluna_crua(bruto, esperado):
    item = tv.load_version_tree(_Leitor(bruto), 1)[0]["items"][0]
    assert item["alternatives"] == esperado
    assert "alternatives_json" not in item


def test_sem_alternativas_mantem_a_forma_canonica_antiga():
    antigo = tv.canonical_slots(_slots())
    for vazio in ([], None, ""):
        assert tv.canonical_slots(_slots(alternatives=vazio)) == antigo
        assert tv.canonical_slots(_slots(alternatives_json=vazio)) == antigo


def test_forma_canonica_muda_ao_acrescentar_remover_trocar_e_reordenar():
    base = tv.canonical_slots(_slots(alternatives=[P2, P3]))
    assert base != tv.canonical_slots(_slots())
    assert base != tv.canonical_slots(_slots(alternatives=[P2]))
    assert base != tv.canonical_slots(_slots(alternatives=[P2, {"mapping_id": 31, "equipment_id": 5}]))
    assert base != tv.canonical_slots(_slots(alternatives=[P3, P2]))


def test_payload_e_banco_tem_a_mesma_forma_canonica():
    payload = [{"sequence": 1, "name": "A", "items": [WorkoutPlanTemplateSlotItemIn(**_item(alternatives=[P2, P3]))]}]
    for bruto in (json.dumps([P2, P3]), json.dumps([P2, P3]).encode()):
        banco = [{"sequence": 1, "name": "A", "items": [_item(alternatives_json=bruto, sets_count="3", prioritize=0)]}]
        assert tv.canonical_slots(payload) == tv.canonical_slots(banco)


def _col(value):
    return tv._alternative_pairs({"alternatives_json": value})


@pytest.mark.parametrize("bad", ["{nao json", "[", '{"mapping_id": 1}', "5", 7, [None, 3, "x"]])
def test_leitura_tolera_valor_corrompido(bad):
    assert _col(bad) == []


def test_uma_entrada_invalida_descarta_todas_as_alternativas():
    raw = [P2, {"mapping_id": 9}, P3]
    assert _col(raw) == []
    assert _col(json.dumps(raw)) == []
    assert _col(json.dumps(raw).encode()) == []


_PARIDADE = [
    [P2, P3],
    [P2, P3, {"mapping_id": 40, "equipment_id": 6}],
    [P2, P3, {"mapping_id": 40, "equipment_id": 6}, {"mapping_id": 50, "equipment_id": 7}],
    [P3],
    [],
    None,
    "",
    "  ",
    "{nao json",
    '{"mapping_id": 1}',
    "5",
    7,
    [P2, {"mapping_id": 9}, P3],
    [P2, {"mapping_id": None, "equipment_id": 1}],
    [P2, {"mapping_id": "abc", "equipment_id": 1}],
    [P2, "lixo"],
    [None, 3, "x"],
    [{"mapping_id": True, "equipment_id": 2.7}],
    [{"mapping_id": "4", "equipment_id": "5"}],
    [{"mapping_id": -1, "equipment_id": 0}],
    [{"mapping_id": 1.5, "equipment_id": []}],
    [P2, {"mapping_id": float("inf"), "equipment_id": 1}],  # `Infinity` no JSON: int(inf) -> OverflowError
    [{"mapping_id": 4, "equipment_id": float("-inf")}],
]


@pytest.mark.parametrize("raw", _PARIDADE, ids=repr)
@pytest.mark.parametrize("como", [lambda v: v, lambda v: json.dumps(v) if isinstance(v, list) else v,
                                  lambda v: json.dumps(v).encode() if isinstance(v, list) else v],
                         ids=["lista", "json", "bytes"])
def test_paridade_com_item_options_do_dono(raw, como):
    from app.generation import alternative_rotation as dono

    valor = como(raw)
    item = {"mapping_id": 1, "equipment_id": 1, "alternatives_json": valor}
    esperado = [{"mapping_id": m, "equipment_id": e} for m, e in dono.item_options(item)[1:]]
    assert _col(valor) == esperado


def test_excedente_e_truncado_em_max_options_menos_1():
    extra = [P2, P3, {"mapping_id": 40, "equipment_id": 6}]
    assert _col(extra) == [P2, P3]


def test_item_sem_par_fixo_difere_do_dono_de_proposito():
    from app.generation import alternative_rotation as dono

    item = {"alternatives_json": [P2]}
    assert dono.item_options(item) == []
    assert tv._alternative_pairs(item) == [P2]


def test_leitura_bem_formada_inalterada():
    assert _col(json.dumps([P3, P2])) == [P3, P2]
    assert _col(None) == [] and _col("") == []
