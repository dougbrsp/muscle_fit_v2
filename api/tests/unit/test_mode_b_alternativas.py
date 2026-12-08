"""#356 fase B - rotacao semanal das alternativas por posicao no Modo B.

A regra (semana, indice, ordem, formato do registro) mora em
`generation/alternative_rotation.py`; aqui se confere so o consumo em
`mode_b.generate_plan_draft_from_equipment_template`.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime
from typing import Any, Optional

import pytest

import app.generation as generation
from app import services, workout_plan_ai
from app.generation import mode_b
from app.intelligence import volume_service
from app.domain.prescription import WARNING_MODEL_TECHNIQUE_INVALID
from app.intelligence.dashboard import time_windows
from tests.support import progression_fixtures as fx

DIRETA, SCOTT, MARTELO, SUPINO = 10, 11, 12, 20
HALTER, BARRA, CABO = 1, 2, 3
NOMES = {DIRETA: "Rosca Direta", SCOTT: "Rosca Scott", MARTELO: "Rosca Martelo", SUPINO: "Supino"}
ALTS = [{"mapping_id": SCOTT, "equipment_id": HALTER}, {"mapping_id": MARTELO, "equipment_id": CABO}]
BASE = "2026-11-02"  # segunda: semana 1


class FakeCursor:
    def __init__(self, conn: "FakeConn") -> None:
        self.conn = conn
        self.row: Optional[dict[str, Any]] = None

    def __enter__(self) -> "FakeCursor":
        return self

    def __exit__(self, *exc: Any) -> None:
        return None

    def execute(self, sql: str, params: Any = None) -> None:
        assert "FROM workout_plans" in sql and "ORDER BY id ASC" in sql, sql
        self.conn.queries.append(params)
        self.row = self.conn.first_plan

    def fetchone(self) -> Optional[dict[str, Any]]:
        return self.row


class FakeConn:
    def __init__(self, first_plan: Optional[dict[str, Any]] = None) -> None:
        self.first_plan = first_plan
        self.queries: list[Any] = []

    def cursor(self) -> FakeCursor:
        return FakeCursor(self)


def _item(mapping_id: int, equipment_id: int, order: int, alternatives: Any = None) -> dict[str, Any]:
    item = {
        "item_kind": "equipment",
        "item_order": order,
        "muscle_group_id": 5,
        "mapping_id": mapping_id,
        "equipment_id": equipment_id,
        "sets_count": 3,
        "rest_seconds": 60,
        "reps_target": "8-12",
        "rpe_target": "8",
    }
    if alternatives is not None:
        item["alternatives"] = alternatives
    return item


def _gerar(
    monkeypatch: pytest.MonkeyPatch,
    items: list[dict[str, Any]],
    *,
    plan_date: Optional[str] = "2026-11-04",
    first_plan: Optional[dict[str, Any]] = None,
    gym_id: Optional[int] = None,
    inactive: frozenset[tuple[int, int]] = frozenset(),
    all_inactive: bool = False,
    prescribe: Any = None,
    rotation_week: Optional[int] = None,
    conn: Optional[FakeConn] = None,
    template: Optional[dict[str, Any]] = None,
):
    conn = conn or FakeConn(first_plan if first_plan is not None else {"plan_date": date.fromisoformat(BASE), "created_at": None})
    prescribed: list[Any] = []

    @contextmanager
    def fake_transaction():
        yield conn

    def fake_resolve(c, item, gym, user_id=None, exclude_exercise_ids=()):
        pair = (int(item["mapping_id"]), int(item["equipment_id"]))
        if gym and (all_inactive or pair in inactive):
            return mode_b.ResolvedEquipment(
                pair[0], None, None, None, requires_user_choice=True,
                audit={"from_equipment_id": pair[1], "to_equipment_id": None, "rejected": []},
            )
        return mode_b.ResolvedEquipment(pair[0], pair[1], f"eq {pair[1]}", pair[1] + 1000)

    monkeypatch.setattr(generation, "deterministic_enabled", lambda: True)
    monkeypatch.setattr(mode_b, "transaction", fake_transaction)
    monkeypatch.setattr(workout_plan_ai, "gather_ficha_context", lambda gym_id, user_id: {"gyms": [], "muscle_recovery": []})
    monkeypatch.setattr(workout_plan_ai, "resolve_gym_name", lambda gym_id, gym_name, gyms: gym_name)
    monkeypatch.setattr(workout_plan_ai, "project_recovery_for_date", lambda *a, **k: [])
    monkeypatch.setattr(mode_b, "resolve_item_equipment", fake_resolve)
    monkeypatch.setattr(
        services,
        "is_gym_equipment_pair_active",
        lambda gym, m, e: not all_inactive and (m, e) not in inactive,
    )
    monkeypatch.setattr(mode_b, "_load_names", lambda c, table, ids: {i: NOMES.get(i) for i in ids})
    monkeypatch.setattr(mode_b, "_load_amazfit_names", lambda c, ids: {})
    monkeypatch.setattr(mode_b, "gym_contexts_by_gym_equipment", lambda c, ids: {})
    monkeypatch.setattr(mode_b, "load_laboral_defaults", lambda c, ids: {})
    monkeypatch.setattr(
        mode_b, "prescribe_pairs", prescribe or (lambda c, user_id, requests, **k: prescribed.extend(requests) or {})
    )
    monkeypatch.setattr(time_windows, "user_today_for", lambda c, user_id: date(2026, 11, 4))
    monkeypatch.setattr(volume_service.VolumeService, "get_muscle_activation_for_exercises", lambda self, payload: [])
    draft = mode_b.generate_plan_draft_from_equipment_template(
        template=template or {"id": 3, "name": "T"},
        slot={"id": 7, "name": "A", "sequence": 1, "slot_type": "treino", "items": items},
        gym_id=gym_id,
        gym_name=None,
        plan_date=plan_date,
        user_id=1,
        min_rest_seconds=60,
        max_rest_seconds=90,
        **({"rotation_week": rotation_week} if rotation_week is not None else {}),
    )
    return draft, conn, prescribed


def _rosca(*, with_alts: bool = True) -> list[dict[str, Any]]:
    return [_item(DIRETA, BARRA, 1, ALTS if with_alts else None)]


def _audit(draft: dict[str, Any]) -> dict[str, Any]:
    return draft["raw_payload"]["generation_audit"]


def _avisos(draft: dict[str, Any]) -> list[str]:
    return draft["raw_payload"]["volume_planning"]["warnings"]


@pytest.mark.parametrize(
    "plan_date,esperado",
    [("2026-11-04", DIRETA), ("2026-11-09", SCOTT), ("2026-11-18", MARTELO), ("2026-11-23", DIRETA)],
)
def test_rotacao_semanal_direta_scott_martelo_direta(monkeypatch, plan_date, esperado):
    draft, conn, prescribed = _gerar(monkeypatch, _rosca(), plan_date=plan_date)
    assert [e["mapping_id"] for e in draft["exercises"]] == [esperado]
    assert [r.exercise_id for r in prescribed] == [esperado]  # a progressao usa o par escolhido
    assert conn.queries == [(1, 3)]  # uma consulta so


def test_mesma_semana_mesma_opcao(monkeypatch):
    a, _, _ = _gerar(monkeypatch, _rosca(), plan_date="2026-11-10")
    b, _, _ = _gerar(monkeypatch, _rosca(), plan_date="2026-11-15")
    assert a["exercises"][0]["mapping_id"] == b["exercises"][0]["mapping_id"] == SCOTT


def test_sem_ficha_anterior_e_semana_1(monkeypatch):
    conn_row = None
    draft, conn, _ = _gerar(monkeypatch, _rosca(), plan_date="2026-12-30", first_plan=conn_row or {})
    # `{}` e falso: nenhuma ficha -> a data da geracao e a base
    assert draft["exercises"][0]["mapping_id"] == DIRETA
    registro = _audit(draft)["alternative_rotations"][0]
    assert registro["rotation_week"] == 1 and registro["chosen_option"] == 1


def test_base_pelo_created_at_quando_plan_date_nula(monkeypatch):
    # created_at (UTC) 2026-11-02 01:00 = domingo 01/11 no fuso do usuario (semana anterior):
    # base = 26/10; 04/11 e a semana 2 -> Scott
    monkeypatch.setattr(time_windows, "user_timezone", lambda c, user_id: "America/Sao_Paulo")
    draft, _, _ = _gerar(
        monkeypatch, _rosca(), first_plan={"plan_date": None, "created_at": datetime(2026, 11, 2, 1, 0)}
    )
    assert draft["exercises"][0]["mapping_id"] == SCOTT


def test_sem_plan_date_usa_hoje_do_usuario(monkeypatch):
    draft, _, _ = _gerar(monkeypatch, _rosca(), plan_date=None)
    assert draft["exercises"][0]["mapping_id"] == DIRETA  # hoje = 04/11, semana 1


def test_opcao_inativa_na_academia_vai_para_a_proxima_viavel(monkeypatch):
    # semana 2 -> Scott; inativa; Martelo serve
    draft, _, prescribed = _gerar(
        monkeypatch, _rosca(), plan_date="2026-11-09", gym_id=9, inactive=frozenset({(SCOTT, HALTER)})
    )
    assert draft["exercises"][0]["mapping_id"] == MARTELO
    assert [r.equipment_id for r in prescribed] == [CABO]
    registro = _audit(draft)["alternative_rotations"][0]
    assert registro["predicted_option"] == 2 and registro["chosen_option"] == 3
    assert registro["reason"] == "OPTION_UNAVAILABLE_IN_GYM"
    assert registro["kind"] == "ALTERNATIVE_ROTATION" and registro["sequence"] == 1
    assert "Rosca Scott indisponível nesta academia: usada a opção 3 de 3 (Rosca Martelo)" in _avisos(draft)
    assert _audit(draft)["substitutions"] == []  # rotacao nao e substituicao


def test_ordem_circular_volta_ao_inicio(monkeypatch):
    # semana 3 -> Martelo inativo; circular: Direta
    draft, _, _ = _gerar(
        monkeypatch, _rosca(), plan_date="2026-11-16", gym_id=9, inactive=frozenset({(MARTELO, CABO)})
    )
    assert draft["exercises"][0]["mapping_id"] == DIRETA


def test_nenhuma_viavel_segue_o_fluxo_atual_a_partir_da_prevista(monkeypatch):
    draft, _, _ = _gerar(monkeypatch, _rosca(), plan_date="2026-11-09", gym_id=9, all_inactive=True)
    linha = draft["exercises"][0]
    assert linha["mapping_id"] == SCOTT and linha["requires_user_choice"] is True
    registro = _audit(draft)["alternative_rotations"][0]
    assert registro["chosen_option"] == registro["predicted_option"] == 2
    assert registro["reason"] == "OPTION_UNAVAILABLE_IN_GYM"
    subs = _audit(draft)["substitutions"]
    assert len(subs) == 1 and subs[0]["exercise_id"] == SCOTT and "kind" not in subs[0]
    assert not any("usada a opção" in aviso for aviso in _avisos(draft))


def test_exercicio_em_uso_em_outra_posicao_pula(monkeypatch):
    # semana 2 -> Scott, mas a posicao 2 do slot ja e Scott
    items = _rosca() + [_item(SCOTT, HALTER, 2)]
    draft, _, _ = _gerar(monkeypatch, items, plan_date="2026-11-09")
    assert [e["mapping_id"] for e in draft["exercises"]] == [MARTELO, SCOTT]
    registro = _audit(draft)["alternative_rotations"][0]
    assert registro["reason"] == "OPTION_TAKEN_IN_SLOT" and registro["chosen_option"] == 3
    assert "Rosca Scott já usado em outra posição do slot: usada a opção 3 de 3 (Rosca Martelo)" in _avisos(draft)


def test_posicao_anterior_ja_escolheu_a_opcao(monkeypatch):
    # duas posicoes com as mesmas opcoes: a 2a nao repete o que a 1a escolheu
    items = [
        _item(DIRETA, BARRA, 1, ALTS),
        _item(MARTELO, CABO, 2, [{"mapping_id": SCOTT, "equipment_id": HALTER}, {"mapping_id": SUPINO, "equipment_id": BARRA}]),
    ]
    draft, _, _ = _gerar(monkeypatch, items, plan_date="2026-11-09")
    assert [e["mapping_id"] for e in draft["exercises"]] == [SCOTT, SUPINO]


def test_sem_academia_vale_a_prevista(monkeypatch):
    draft, _, _ = _gerar(monkeypatch, _rosca(), plan_date="2026-11-09", gym_id=None, all_inactive=True)
    assert draft["exercises"][0]["mapping_id"] == SCOTT
    assert _audit(draft)["alternative_rotations"][0]["reason"] == "WEEKLY_ROTATION"


def test_rotacao_normal_nao_gera_aviso(monkeypatch):
    draft, _, _ = _gerar(monkeypatch, _rosca(), plan_date="2026-11-09")
    assert not any("usada a opção" in aviso for aviso in _avisos(draft))


def test_slot_sem_alternativas_nao_consulta_nem_muda_o_audit(monkeypatch):
    draft, conn, _ = _gerar(monkeypatch, [_item(SUPINO, BARRA, 1), _item(DIRETA, BARRA, 2, [])])
    assert conn.queries == []
    assert "alternative_rotations" not in _audit(draft)
    assert [e["mapping_id"] for e in draft["exercises"]] == [SUPINO, DIRETA]


def test_json_de_alternativas_ruim_cai_na_opcao_1(monkeypatch):
    draft, conn, _ = _gerar(monkeypatch, [_item(DIRETA, BARRA, 1, "{ruim")], plan_date="2026-11-09")
    assert conn.queries == []
    assert draft["exercises"][0]["mapping_id"] == DIRETA


def test_linha_do_rascunho_sem_chave_nova(monkeypatch):
    com, _, _ = _gerar(monkeypatch, _rosca(), plan_date="2026-11-04")
    sem, _, _ = _gerar(monkeypatch, _rosca(with_alts=False), plan_date="2026-11-04")
    assert com["exercises"][0].keys() == sem["exercises"][0].keys()


def _prescricao_real(monkeypatch, safety_by_pair):
    """`prescribe_pairs` REAL (motor da tecnica e do aviso); so o banco e simulado."""
    from app import progression_state as ps
    from app.generation import deterministic_prescription as dp
    from app.intelligence import session_fatigue_reader

    monkeypatch.setattr(ps, "load_laboral_ids", lambda conn, ids: frozenset())
    monkeypatch.setattr(dp, "resolve_training_safety_bulk", lambda conn, pairs: safety_by_pair)
    monkeypatch.setattr(ps, "load_technique_catalog", lambda conn: fx.CATALOG)
    monkeypatch.setattr(ps, "load_primary_groups", lambda conn, ids: ({i: 5 for i in ids}, {i: 1.0 for i in ids}))
    monkeypatch.setattr(ps, "load_exercise_flags", lambda conn, ids: {})
    monkeypatch.setattr(ps, "load_equipment_steps", lambda conn, ids: {})
    monkeypatch.setattr(ps, "load_user_flags", lambda conn, uid: False)
    monkeypatch.setattr(ps, "load_all_group_states", lambda conn, uid: {})
    monkeypatch.setattr(ps, "load_tracks", lambda conn, uid: {})
    monkeypatch.setattr(ps, "load_user_load_ceilings", lambda conn, uid: {})
    monkeypatch.setattr(dp, "current_e1rm_for_requests", lambda conn, uid, reqs, now: {})
    monkeypatch.setattr(session_fatigue_reader, "load_contributions", lambda conn, ids: {})
    return dp.prescribe_pairs


def test_tecnica_incompativel_com_a_opcao_da_semana_sai_sem_tecnica_e_a_rotacao_nao_pula(monkeypatch):
    # Direta (opcao 1) aceita FST-7; Scott (opcao da semana 2) nao. A rotacao fica
    # na Scott: a ficha perde a tecnica e avisa, sem trocar de opcao por isso.
    safety = {
        (DIRETA, BARRA): fx.safety(max_safe_rpe=10, exercise_id=DIRETA, equipment_id=BARRA),
        (SCOTT, HALTER): fx.safety(max_safe_rpe=10, exercise_id=SCOTT, equipment_id=HALTER, techniques={"fst7": 0}),
        (MARTELO, CABO): fx.safety(max_safe_rpe=10, exercise_id=MARTELO, equipment_id=CABO),
    }
    aviso = mode_b._warning_text(WARNING_MODEL_TECHNIQUE_INVALID, "Rosca Scott")

    draft, _, _ = _gerar(monkeypatch, _com_fst7(), plan_date="2026-11-09", prescribe=_prescricao_real(monkeypatch, safety))
    assert [e["mapping_id"] for e in draft["exercises"]] == [SCOTT]
    assert draft["exercises"][0]["advanced_technique"] is None
    assert aviso in _avisos(draft)

    # controle: na semana 1 (Direta, compativel) a tecnica fica e nao ha aviso
    draft, _, _ = _gerar(monkeypatch, _com_fst7(), plan_date="2026-11-04", prescribe=_prescricao_real(monkeypatch, safety))
    assert [e["mapping_id"] for e in draft["exercises"]] == [DIRETA]
    assert draft["exercises"][0]["advanced_technique"] == "fst7"
    assert not any("técnica avançada" in a for a in _avisos(draft))


def _com_fst7() -> list[dict[str, Any]]:
    items = _rosca()
    items[0]["advanced_technique"] = "fst7"
    return items


def test_slot_sem_alternativas_num_modelo_com_rotacao_grava_a_semana(monkeypatch):
    # #483: a semana aparece em qualquer slot de um Modelo que gira.
    sem_alts = [_item(SUPINO, BARRA, 1), _item(DIRETA, BARRA, 2, [])]
    modelo = {"id": 3, "name": "T", "slots": [{"items": sem_alts}, {"items": _rosca()}]}
    draft, _, _ = _gerar(monkeypatch, sem_alts, plan_date="2026-11-09", template=modelo)
    assert _audit(draft)["rotation"]["week"] == 2
    assert "alternative_rotations" not in _audit(draft)
