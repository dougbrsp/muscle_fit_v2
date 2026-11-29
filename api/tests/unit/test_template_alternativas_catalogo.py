"""#356 fase A: validacao de catalogo das alternativas (conn falso)."""

from __future__ import annotations

from contextlib import contextmanager

import pytest
from fastapi import HTTPException

from app import workout_plan_templates as wpt
from app.models import WorkoutPlanTemplateIn


class Cur:
    def __init__(self, links, contribs):
        self.links, self.contribs, self.sql = links, contribs, []
        self._rows = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=()):
        self.sql.append(sql)
        if "FROM equipment_exercises" in sql:
            self._rows = [{"exercise_id": e, "equipment_id": q} for e, q in self.links]
        elif "FROM exercise_muscle_contributions" in sql:
            self._rows = [
                {"exercise_id": e, "muscle_group_id": g, "role": r, "stimulus_weight": 1, "fatigue_weight": 1}
                for e, g, r in self.contribs
            ]
        else:
            self._rows = []

    def fetchall(self):
        return self._rows


class Conn:
    def __init__(self, links=(), contribs=()):
        self.cur = Cur(links, contribs)

    def cursor(self):
        return self.cur


def modelo(alts):
    item = {"item_order": 1, "item_kind": "equipment", "muscle_group_id": 1, "equipment_id": 5,
            "mapping_id": 100, "sets_count": 3, "alternatives": alts}
    return WorkoutPlanTemplateIn(
        name="M", volume_mode="equipment_series", slots=[{"sequence": 1, "name": "S1", "items": [item]}]
    )


ALT = [{"mapping_id": 200, "equipment_id": 6}]


def test_valida_passa():
    conn = Conn(links=[(200, 6)], contribs=[(200, 1, "PRIMARY")])
    assert wpt._alternative_catalog_errors(conn, modelo(ALT)) == []


def test_par_inexistente_recusa():
    errs = wpt._alternative_catalog_errors(Conn(links=[(200, 9)], contribs=[(200, 1, "PRIMARY")]), modelo(ALT))
    assert len(errs) == 1 and "opção 2" in errs[0] and "vinculado" in errs[0]


@pytest.mark.parametrize("contribs", [[(200, 1, "SECONDARY")], [(200, 2, "PRIMARY")], []])
def test_sem_primary_no_grupo_da_posicao_recusa(contribs):
    errs = wpt._alternative_catalog_errors(Conn(links=[(200, 6)], contribs=contribs), modelo(ALT))
    assert len(errs) == 1 and "principal" in errs[0]


def test_sem_alternativas_nao_consulta_nem_abre_transacao(monkeypatch):
    conn = Conn()
    assert wpt._alternative_catalog_errors(conn, modelo([])) == []
    assert conn.cur.sql == []

    def boom():
        raise AssertionError("transaction aberta")

    monkeypatch.setattr(wpt, "transaction", boom)
    wpt._validate_alternatives_catalog(modelo([]))


def test_uma_leitura_de_vinculos_para_todas_as_alternativas():
    alts = [{"mapping_id": 200, "equipment_id": 6}, {"mapping_id": 201, "equipment_id": 7}]
    conn = Conn(links=[(200, 6), (201, 7)], contribs=[(200, 1, "PRIMARY"), (201, 1, "PRIMARY")])
    assert wpt._alternative_catalog_errors(conn, modelo(alts)) == []
    assert sum("FROM equipment_exercises" in s for s in conn.cur.sql) == 1


def test_validate_catalogo_levanta_422(monkeypatch):
    @contextmanager
    def tx():
        yield Conn(links=[], contribs=[])

    monkeypatch.setattr(wpt, "transaction", tx)
    with pytest.raises(HTTPException) as exc:
        wpt._validate_alternatives_catalog(modelo(ALT))
    assert exc.value.status_code == 422


def test_revert_chama_a_validacao_de_catalogo():
    slots = [{"sequence": 1, "name": "S1", "items": [modelo(ALT).slots[0].items[0].model_dump()]}]
    version = type(
        "V", (),
        dict(template_type="x", training_type_id=None, volume_mode="equipment_series", grid_rows=None,
             grid_cols=None, volume_counting_mode=None, training_goal=None),
    )()
    errs = wpt._revert_validation_errors(Conn(links=[], contribs=[]), version, slots, [])
    assert any("opção 2" in e for e in errs)


def _vigente(grupo=1, alts=ALT):
    return {"slots": [{"items": [{"muscle_group_id": grupo, "alternatives": alts}]}]}


def test_put_alternativa_ja_existente_invalida_nao_bloqueia():
    conn = Conn(links=[], contribs=[])
    assert wpt._alternative_catalog_errors(conn, modelo(ALT), _vigente()) == []
    assert conn.cur.sql == []


def test_put_alternativa_nova_invalida_bloqueia():
    novas = ALT + [{"mapping_id": 201, "equipment_id": 7}]
    errs = wpt._alternative_catalog_errors(Conn(links=[(200, 6)], contribs=[(200, 1, "PRIMARY")]), modelo(novas), _vigente())
    assert len(errs) == 1 and "opção 3" in errs[0]


def test_put_mesma_alternativa_em_outro_grupo_conta_como_nova():
    errs = wpt._alternative_catalog_errors(Conn(links=[], contribs=[]), modelo(ALT), _vigente(grupo=2))
    assert len(errs) == 1 and "opção 2" in errs[0]


def test_post_valida_todas_sem_existing():
    assert len(wpt._alternative_catalog_errors(Conn(links=[], contribs=[]), modelo(ALT), None)) == 1
