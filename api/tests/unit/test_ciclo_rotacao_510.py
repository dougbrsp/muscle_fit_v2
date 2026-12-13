"""#510 - a rotacao das opcoes avanca por CICLO (a sequencia dos dias do Modelo
recomeca), nao pela semana do calendario. Dono: `generation/alternative_rotation.py`
(`next_cycle`); leitura do historico: `mode_b.rotation_default_cycle`."""

from __future__ import annotations

import pytest

from app.generation import alternative_rotation as rotation
from app.generation import generation_runs, mode_b
from tests.unit.test_mode_b_alternativas import ALTS, BARRA, DIRETA, FakeConn, _item

# Posicao do slot 10 com 3 opcoes: o Modelo tem N=3 ciclos.
TEMPLATE = {
    "id": 3,
    "slots": [{"sequence": 10, "items": [_item(DIRETA, BARRA, 1, ALTS)]}, {"sequence": 20}, {"sequence": 30}],
}
N = 3


def _linha(seq, ciclo):
    return {"template_slot_sequence": seq, "rotation_cycle": ciclo}


# --- normalize_cycle, cycle_length, opcao por ciclo --------------------------


def test_normalize_cycle():
    assert [rotation.normalize_cycle(c, 3) for c in range(1, 8)] == [1, 2, 3, 1, 2, 3, 1]
    assert rotation.normalize_cycle(8, 3) == 2  # ciclo legado
    assert rotation.normalize_cycle(5, 1) == rotation.normalize_cycle(1, 1) == 1


def test_cycle_length_e_o_maior_numero_de_opcoes():
    assert rotation.cycle_length([2, 3]) == 3
    assert rotation.cycle_length([2]) == 2
    assert rotation.cycle_length([1, 1]) == rotation.cycle_length([]) == 1


def test_opcao_de_cada_exercicio_nos_ciclos_1_a_3():
    assert [rotation.week_option_index(c, 3) + 1 for c in (1, 2, 3)] == [1, 2, 3]
    assert [rotation.week_option_index(c, 2) + 1 for c in (1, 2, 3)] == [1, 2, 1]


def test_template_cycle_length_pega_o_maximo_do_modelo():
    assert rotation.template_cycle_length(TEMPLATE) == N
    dois = {"slots": [{"items": [_item(DIRETA, BARRA, 1, ALTS[:1])]}]}
    assert rotation.template_cycle_length(dois) == 2


# --- next_cycle -------------------------------------------------------------


def test_sem_historico_ciclo_1():
    assert rotation.next_cycle([], 1, N) == rotation.FIRST_CYCLE == 1
    assert rotation.next_cycle([(1, None), (2, None)], 3, N) == 1  # nenhuma com ciclo


def test_sete_dias_em_sequencia_ficam_no_ciclo_1_e_o_d1_seguinte_vai_ao_2():
    history: list = []
    for pos in range(1, 8):
        cycle = rotation.next_cycle(history, pos, N)
        assert cycle == 1
        history.append((pos, cycle))
    assert rotation.next_cycle(history, 1, N) == 2


def test_depois_do_ciclo_n_volta_ao_ciclo_1():
    assert rotation.next_cycle([(1, 3), (2, 3), (3, 3)], 1, N) == 1
    assert rotation.next_cycle([(1, 3), (2, 3)], 3, N) == 3
    assert rotation.next_cycle([(1, 1), (2, 1)], 1, 1) == 1  # sem rotacao


def test_pular_um_dia_nao_atrasa():
    assert rotation.next_cycle([(1, 1), (2, 1)], 4, N) == 1  # D3 pulado


def test_dia_anterior_ao_ultimo_vai_ao_ciclo_seguinte():
    assert rotation.next_cycle([(1, 1), (2, 1), (4, 1)], 3, N) == 2


def test_refazer_o_mesmo_dia_fica_no_ciclo():
    assert rotation.next_cycle([(1, 1), (2, 1)], 2, N) == 1


def test_ciclo_legado_maior_que_n_e_lido_modulo_n():
    # ciclo 8 com N=3 vira 2
    assert rotation.next_cycle([(1, 8), (2, 8), (3, 8)], 4, N) == 2
    assert rotation.next_cycle([(1, 8), (2, 8), (3, 8)], 1, N) == 3


def test_volta_anterior_com_o_mesmo_numero_de_ciclo_nao_conta():
    voltas = [(p, 1) for p in range(1, 8)] + [(p, 2) for p in range(1, 8)] + [(p, 3) for p in range(1, 8)]
    assert rotation.next_cycle(voltas + [(1, 1)], 2, N) == 1  # D1 no ciclo 1 e depois D2: fica
    assert rotation.next_cycle(voltas + [(1, 1), (2, 1)], 3, N) == 1
    assert rotation.next_cycle(voltas + [(1, 1), (2, 1)], 1, N) == 2


def test_entradas_sem_ciclo_nao_atrapalham():
    assert rotation.next_cycle([(1, None), (2, None), (3, 2)], 4, N) == 2
    assert rotation.next_cycle([(5, None), (1, 2), (2, None)], 1, N) == 2  # o D5 sem ciclo nao conta
    assert rotation.next_cycle([(1, 2), (2, None)], 2, N) == 2


def test_ciclo_atual_e_o_da_ultima_ficha_com_ciclo():
    assert rotation.next_cycle([(1, 2), (2, 2), (3, 1)], 4, N) == 1  # historico nao monotono: vale a ultima


# --- rotation_default_cycle -------------------------------------------------


def _ciclo(rows, seq, template=TEMPLATE):
    conn = FakeConn(rows)
    out = mode_b.rotation_default_cycle(conn, 1, template, seq)
    assert conn.queries == [(1, 3)]  # uma consulta, user e modelo
    return out


def test_default_cycle_com_cycle_presente():
    assert _ciclo([_linha(10, "2")], 20) == 2
    assert _ciclo([_linha(10, "4")], 20) == 1  # 4 com N=3 vira 1
    assert _ciclo([_linha(10, "3"), _linha(20, "3")], 10) == 1  # depois do ultimo ciclo, volta ao 1
    assert _ciclo([_linha(10, "8"), _linha(20, "8"), _linha(30, "8")], 10) == 3  # legado 8 = 2; D1 recomecou


def test_default_cycle_sem_historico():
    assert _ciclo([], 10) == 1


def test_default_cycle_modelo_sem_rotacao_fica_no_1():
    tpl = {"id": 3, "slots": [{"sequence": 10}, {"sequence": 20}]}
    assert _ciclo([_linha(10, "1"), _linha(20, "1")], 10, tpl) == 1


def test_default_cycle_sql_cai_no_week_legado():
    captured = []

    class Cur:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return None

        def execute(self, sql, params=None):
            captured.append(sql)

        def fetchall(self):
            return []

    class Conn:
        def cursor(self):
            return Cur()

    mode_b.rotation_default_cycle(Conn(), 1, TEMPLATE, 10)
    sql = captured[0]
    assert "COALESCE" in sql
    audit = generation_runs.audit_sql_expr("raw_payload")
    cycle = f"NULLIF(JSON_UNQUOTE(JSON_EXTRACT({audit}, '$.rotation.cycle')), 'null')"
    assert cycle in sql
    assert f"JSON_EXTRACT({audit}, '$.rotation.week')" in sql
    assert sql.index("$.rotation.cycle") < sql.index("$.rotation.week")


def test_default_cycle_sequence_fora_dos_slots_e_ignorado():
    assert _ciclo([_linha(99, "5")], 10) == 1
    assert _ciclo([_linha(10, "2"), _linha(99, "7")], 20) == 2


@pytest.mark.parametrize("valor", [None, "null", "abc", ""])
def test_default_cycle_ciclo_nao_numerico_e_ignorado(valor):
    assert _ciclo([_linha(10, "2"), _linha(20, valor)], 30) == 2
    assert _ciclo([_linha(10, valor)], 20) == 1


def test_default_cycle_posicao_vem_dos_sequence_ordenados():
    tpl = {"id": 3, "slots": [{"sequence": 30}, {"sequence": 10, "items": TEMPLATE["slots"][0]["items"]}, {"sequence": 20}]}
    conn = FakeConn([_linha(30, "1")])  # posicao 3
    assert mode_b.rotation_default_cycle(conn, 1, tpl, 10) == 2  # posicao 1 < 3: recomecou
    assert mode_b.rotation_default_cycle(FakeConn([_linha(10, "1")]), 1, tpl, 30) == 1


# --- week_reference ---------------------------------------------------------


def test_week_reference_ciclo_escolhido_e_automatico():
    assert rotation.week_reference(3, 5, N) == {"week": 2, "cycle": 2, "source": "user"}  # 5 com N=3 vira 2
    assert rotation.week_reference(3, 2, N) == {"week": 2, "cycle": 2, "source": "user"}
    assert rotation.week_reference(3, None, N) == {"week": 3, "cycle": 3, "source": "auto"}
    assert rotation.week_reference(4, None, N)["cycle"] == 1


@pytest.mark.parametrize("valor", [0, -1, rotation.MAX_ROTATION_WEEK + 1])
def test_week_reference_fora_do_intervalo(valor):
    with pytest.raises(ValueError):
        rotation.week_reference(1, valor, N)
    with pytest.raises(ValueError):
        rotation.week_reference(valor, None, N)


def test_week_reference_limites_validos():
    teto = rotation.MAX_ROTATION_WEEK
    assert rotation.week_reference(1, teto, N)["cycle"] == rotation.normalize_cycle(teto, N)
    assert rotation.week_reference(rotation.FIRST_CYCLE, None, N)["cycle"] == 1


# --- helpers do dono: slot_positions, slot_position, history_from_rows -------


def test_constantes_de_auditoria():
    assert rotation.AUDIT_ROTATION_SUBPATH == "$.rotation"
    assert (rotation.AUDIT_CYCLE_KEY, rotation.AUDIT_LEGACY_WEEK_KEY) == ("cycle", "week")
    assert rotation.FALLBACK_POSITION == 1


def test_slot_positions_ordinal_por_sequence():
    assert rotation.slot_positions([30, 10, 20]) == {10: 1, 20: 2, 30: 3}
    assert rotation.slot_positions([]) == {}
    assert rotation.slot_positions(["5", 2]) == {2: 1, 5: 2}


def test_slot_position_fallback_quando_ausente():
    pos = {10: 1, 20: 2}
    assert rotation.slot_position(pos, 20) == 2
    assert rotation.slot_position(pos, "20") == 2
    assert rotation.slot_position(pos, 99) == rotation.FALLBACK_POSITION
    assert rotation.slot_position({}, 1) == rotation.FALLBACK_POSITION


def test_history_from_rows_converte_e_ignora():
    pos = {10: 1, 20: 2}
    rows = [(10, "3"), (99, "9"), (20, "null"), (20, None), (10, "x"), (20, 4)]
    assert rotation.history_from_rows(rows, pos) == [(1, 3), (2, None), (2, None), (1, None), (2, 4)]
    assert rotation.history_from_rows([], pos) == []
    assert rotation.history_from_rows([(10, "1")], {}) == []
