"""#356 fase A: detalhe de versao com nomes e ida e volta (duplicar, reverter, rascunho)."""

from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace

from app import workout_plan_templates as wpt


def slot_gravado(alts):
    return {
        "id": 9, "template_id": 1, "sequence": 1, "name": "S1",
        "items": [
            {"id": 1, "item_order": 1, "item_kind": "equipment", "muscle_group_id": 1, "equipment_id": 5,
             "mapping_id": 100, "sets_count": 3, "rpe_target": None, "rpe_targets_by_set": [],
             "alternatives": alts},
            {"id": 2, "item_order": 2, "item_kind": "equipment", "muscle_group_id": 1, "equipment_id": 5,
             "mapping_id": 101, "sets_count": 3, "alternatives": []},
        ],
    }


def test_slot_in_as_stored_ida_e_volta():
    alts = [{"mapping_id": 200, "equipment_id": 6}, {"mapping_id": 201, "equipment_id": 7}]
    parsed = wpt._slot_in_as_stored(slot_gravado(alts))
    assert [a.model_dump() for a in parsed.items[0].alternatives] == alts
    assert parsed.items[1].alternatives == []


def test_slot_antigo_sem_a_chave_continua_lendo():
    slot = slot_gravado([])
    del slot["items"][0]["alternatives"]
    assert wpt._slot_in_as_stored(slot).items[0].alternatives == []


def test_draft_payload_mantem_alternativas():
    alts = [{"mapping_id": 200, "equipment_id": 6}]
    template = {"name": "M", "volume_mode": "equipment_series", "slots": [slot_gravado(alts)]}
    out = wpt.draft_payload_from_template(template)
    assert out["slots"][0]["items"][0]["alternatives"] == alts


class Cur:
    def __init__(self):
        self.sql = []
        self.rows = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=()):
        self.sql.append(sql)
        ids = [int(p) for p in params]
        table = sql.split("FROM ")[1].split(" ")[0]
        if not sql.startswith("SELECT id, name FROM"):
            self.rows = []
            return
        nomes = {
            "exercise_catalog": {100: "Supino", 101: "Crucifixo", 200: "Supino inclinado", 201: "Flexao"},
            "equipment": {5: "Barra", 6: "Halter", 7: "Maquina"},
            "muscle_groups": {1: "Peito"},
        }[table]
        self.rows = [{"id": i, "name": nomes[i]} for i in ids if i in nomes]

    def fetchone(self):
        return {}

    def fetchall(self):
        return self.rows


def test_detalhe_de_versao_traz_nomes_das_alternativas_em_um_lote(monkeypatch):
    cur = Cur()
    conn = SimpleNamespace(cursor=lambda: cur)

    @contextmanager
    def tx():
        yield conn

    alts = [{"mapping_id": 200, "equipment_id": 6}, {"mapping_id": 201, "equipment_id": 7}]
    version = SimpleNamespace(
        id=3, number=1, template_type="x", training_type_id=None, volume_mode="equipment_series",
        grid_rows=None, grid_cols=None, volume_counting_mode=None, training_goal=None,
        effective_from=None, superseded_at=None, is_current=True, change_summary=None, intent=lambda: {},
    )
    monkeypatch.setattr(wpt, "transaction", tx)
    monkeypatch.setattr(wpt, "_live_template_or_404", lambda c, t: {"name": "M", "description": None, "is_active": 1})
    monkeypatch.setattr(wpt, "_version_or_404", lambda c, t, v: version)
    monkeypatch.setattr(wpt, "_load_version_tree", lambda c, v: [slot_gravado(alts)])

    out = wpt.get_template_version(1, 3)
    items = out["slots"][0]["items"]
    assert items[0]["alternatives"] == [
        {"mapping_id": 200, "equipment_id": 6, "exercise_name": "Supino inclinado", "equipment_name": "Halter"},
        {"mapping_id": 201, "equipment_id": 7, "exercise_name": "Flexao", "equipment_name": "Maquina"},
    ]
    assert items[1]["alternatives"] == []
    # uma consulta por catalogo (tres), sem consulta por item
    assert sum(s.startswith("SELECT id, name FROM") for s in cur.sql) == 3
