"""Motor de força, entrega 1 (#508): fronteira e armazenamento.

Cobre o `set_plan` (formato e limites do dono), o motor no PUT/POST/duplicar,
a forma canônica das versões (Modelo antigo não abre versão), o rascunho e a
recusa de gerar ficha de Modelo `strength_v1`.

Rodar: cd api && python -m pytest tests/unit/test_motor_forca_fronteira_508.py
"""

from __future__ import annotations

import copy
import inspect
import json
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app import plan_generation_core as pgc
from app import template_versions as tv
from app import workout_plan_templates as wpt
from app.domain.strength import (
    DEFAULT_TRAINING_ENGINE,
    ENGINE_STANDARD,
    ENGINE_STRENGTH_V1,
    engine_value,
    optional_engine_value,
)
from app.domain import strength
from app.domain.strength import STALE_CLIENT_MESSAGE
from app.domain.strength import set_plan as sp
from app.models import WorkoutPlanGenerateIn, WorkoutPlanTemplateIn
from tests.unit.test_template_drafts import FakeCursor as DraftCursor
from tests.unit.test_template_drafts import FakeDB as DraftDB
from app.domain.training_history import rpe_target_scale
from app.models import REST_SECONDS_FIELD_MAX
from tests.unit.test_template_drafts import _client
from tests.unit.test_template_versions import FakeCur, _item, _payload, _slot, _version_row
from tests.unit.test_training_goal_versoes import _canonico_antes_da_093


pytestmark = pytest.mark.usefixtures("permissoes_por_papel")


def _top_e_backoff() -> list[dict]:
    return [
        {"type": "top_set", "load_pct": 100, "load_basis": "anchor", "reps_min": 3, "reps_max": 5, "rpe": 8.5},
        {"type": "back_off", "load_pct": 85, "load_basis": "anchor", "reps_min": 5, "reps_max": 8,
         "rest_seconds": 180, "tempo": "30X0", "note": "  sem pressa  "},
    ]


def _serie(**over) -> dict:
    base = {"type": "top_set", "load_pct": 90, "load_basis": "e1rm", "reps_min": 3, "reps_max": 5}
    base.update(over)
    return {k: v for k, v in base.items() if v is not None}


# ---------------------------------------------------------------------------
# normalize_set_plan
# ---------------------------------------------------------------------------


def test_plano_valido_top_set_e_back_off_com_pct_da_ancora():
    out = sp.normalize_set_plan(_top_e_backoff())
    assert out[0] == {"type": "top_set", "load_pct": 100.0, "load_basis": "anchor", "reps_min": 3,
                      "reps_max": 5, "rpe": 8.5}
    assert out[1]["load_pct"] == 85.0 and out[1]["load_basis"] == "anchor"
    assert out[1]["note"] == "sem pressa" and out[1]["tempo"] == "30X0" and out[1]["rest_seconds"] == 180


def test_carga_em_kg_absoluto():
    (s,) = sp.normalize_set_plan([{"type": "warmup", "load_kg": 40, "reps_min": 8, "reps_max": 8}])
    assert s == {"type": "warmup", "load_kg": 40.0, "reps_min": 8, "reps_max": 8}
    assert "load_pct" not in s and "load_basis" not in s


@pytest.mark.parametrize("vazio", [None, [], ()])
def test_sem_plano_e_lista_vazia(vazio):
    assert sp.normalize_set_plan(vazio) == []


@pytest.mark.parametrize("tipo", ["drop", "", None, "TOP_SET", 3])
def test_tipo_invalido(tipo):
    with pytest.raises(ValueError, match="type"):
        sp.normalize_set_plan([_serie(type=tipo)])


def test_pct_e_kg_juntos_e_recusado():
    with pytest.raises(ValueError, match="nunca os dois"):
        sp.normalize_set_plan([_serie(load_kg=100)])
    with pytest.raises(ValueError, match="nunca os dois"):
        sp.normalize_set_plan([{"type": "top_set", "load_basis": "anchor", "load_kg": 100, "reps_min": 1, "reps_max": 1}])


@pytest.mark.parametrize("serie", [
    {"type": "top_set", "reps_min": 3, "reps_max": 5},
    {"type": "top_set", "load_pct": 90, "reps_min": 3, "reps_max": 5},
    {"type": "top_set", "load_basis": "anchor", "reps_min": 3, "reps_max": 5},
])
def test_sem_carga_ou_carga_incompleta(serie):
    with pytest.raises(ValueError, match="load_pct com load_basis, ou load_kg"):
        sp.normalize_set_plan([serie])


_RPE_MIN, _RPE_MAX, _RPE_STEP = (float(x) for x in rpe_target_scale())


@pytest.mark.parametrize("over, trecho", [
    ({"load_basis": "peso"}, "load_basis"),
    ({"load_pct": sp.LOAD_PCT_MIN - 0.1}, "load_pct"),
    ({"load_pct": sp.LOAD_PCT_MAX + 0.1}, "load_pct"),
    ({"load_pct": float("nan")}, "load_pct"),
    ({"load_pct": True}, "load_pct"),
    ({"load_pct": "90"}, "load_pct"),
    ({"reps_min": 0}, "reps_min"),
    ({"reps_max": sp.REPS_MAX + 1}, "reps_max"),
    ({"reps_min": 6, "reps_max": 5}, "reps_min nao pode"),
    ({"reps_min": 2.5}, "reps_min"),
    ({"reps_min": None}, "reps_min"),
    ({"rpe": _RPE_MIN - _RPE_STEP}, "rpe"),
    ({"rpe": _RPE_MAX + _RPE_STEP}, "rpe"),
    ({"rpe": _RPE_MIN + _RPE_STEP / 5}, "rpe"),
    ({"rest_seconds": sp.REST_SECONDS_MIN - 1}, "rest_seconds"),
    ({"rest_seconds": REST_SECONDS_FIELD_MAX + 1}, "rest_seconds"),
    ({"tempo": "x" * (sp.TEMPO_MAX_LEN + 1)}, "tempo"),
    ({"note": "x" * (sp.NOTE_MAX_LEN + 1)}, "note"),
    ({"note": 5}, "note"),
    ({"campo_novo": 1}, "desconhecidos"),
])
def test_fora_dos_limites(over, trecho):
    serie = _serie()
    serie.update(over)
    if over.get("reps_min", 0) is None:
        serie.pop("reps_min")
    with pytest.raises(ValueError, match=trecho):
        sp.normalize_set_plan([serie])


def test_kg_fora_dos_limites():
    for kg in (0, -5, sp.LOAD_KG_MAX + 1):
        with pytest.raises(ValueError, match="load_kg"):
            sp.normalize_set_plan([{"type": "warmup", "load_kg": kg, "reps_min": 5, "reps_max": 5}])


def test_limites_inclusivos_passam():
    ok = [_serie(load_pct=sp.LOAD_PCT_MIN, reps_min=sp.REPS_MIN, reps_max=sp.REPS_MAX, rpe=_RPE_MIN,
                 rest_seconds=REST_SECONDS_FIELD_MAX),
          _serie(load_pct=sp.LOAD_PCT_MAX, rpe=_RPE_MAX, rest_seconds=sp.REST_SECONDS_MIN)]
    assert len(sp.normalize_set_plan(ok)) == 2


def test_numero_de_series():
    assert len(sp.normalize_set_plan([_serie()] * sp.MAX_SETS)) == sp.MAX_SETS
    with pytest.raises(ValueError, match="no maximo"):
        sp.normalize_set_plan([_serie()] * (sp.MAX_SETS + 1))


@pytest.mark.parametrize("ruim", ["top_set", {"type": "top_set"}, 5])
def test_plano_que_nao_e_lista(ruim):
    with pytest.raises(ValueError, match="lista"):
        sp.normalize_set_plan(ruim)


def test_serie_que_nao_e_objeto_cita_o_numero_da_serie():
    with pytest.raises(ValueError, match="serie 2: formato invalido"):
        sp.normalize_set_plan([_serie(), "oops"])


def test_forma_canonica_estavel_ordem_fixa_e_idempotente():
    embaralhado = [dict(reversed(list(s.items()))) for s in _top_e_backoff()]
    a, b = sp.normalize_set_plan(_top_e_backoff()), sp.normalize_set_plan(embaralhado)
    assert a == b
    assert json.dumps(a) == json.dumps(b)
    for s in a:
        chaves = list(s)
        assert chaves == [f for f in sp.FIELDS if f in s]
    assert sp.normalize_set_plan(a) == a
    # texto vazio/so espacos some da forma canonica
    (s,) = sp.normalize_set_plan([_serie(tempo="  ", note="")])
    assert "tempo" not in s and "note" not in s


# ---------------------------------------------------------------------------
# Vocabulario do motor
# ---------------------------------------------------------------------------


def test_vocabulario_leitura_estrita_e_tolerante():
    assert optional_engine_value(None) is None
    assert optional_engine_value(ENGINE_STRENGTH_V1) == ENGINE_STRENGTH_V1
    with pytest.raises(ValueError):
        optional_engine_value("turbo")
    assert engine_value(None) == DEFAULT_TRAINING_ENGINE == ENGINE_STANDARD
    assert engine_value("turbo") == ENGINE_STANDARD
    assert engine_value(b"strength_v1") == ENGINE_STRENGTH_V1


# ---------------------------------------------------------------------------
# Modelo (pydantic)
# ---------------------------------------------------------------------------


def _corpo(engine=None, plano=None, **extra) -> dict:
    item = {"item_order": 1, "item_kind": "equipment", "mapping_id": 7100, "equipment_id": 9001,
            "sets_count": 3, "reps_target": "3-5", "rpe_target": "8"}
    if plano is not None:
        item["set_plan"] = plano
    corpo = {"name": "Forca A", "training_type_id": 1, "volume_mode": "equipment_series",
             "slots": [{"sequence": 1, "name": "Dia 1", "slot_type": "normal", "items": [item]}]}
    if engine is not None:
        corpo["training_engine"] = engine
    corpo.update(extra)
    return corpo


def test_modelo_sem_campos_novos_nao_os_carrega_no_dump():
    dump = WorkoutPlanTemplateIn(**_corpo()).model_dump(mode="json")
    assert "training_engine" not in dump
    assert "set_plan" not in dump["slots"][0]["items"][0]


def test_modelo_com_motor_e_plano_faz_round_trip_no_dump():
    dump = WorkoutPlanTemplateIn(**_corpo(ENGINE_STRENGTH_V1, _top_e_backoff())).model_dump(mode="json")
    assert dump["training_engine"] == ENGINE_STRENGTH_V1
    assert dump["slots"][0]["items"][0]["set_plan"] == sp.normalize_set_plan(_top_e_backoff())


def test_motor_e_plano_invalidos_sao_422_do_pydantic():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        WorkoutPlanTemplateIn(**_corpo("turbo"))
    with pytest.raises(ValidationError):
        WorkoutPlanTemplateIn(**_corpo(ENGINE_STRENGTH_V1, [_serie(type="drop")]))


# ---------------------------------------------------------------------------
# PUT / POST / duplicar (cursor falso)
# ---------------------------------------------------------------------------


class _Cur(DraftCursor):
    """Cursor do teste de rascunho + o SELECT/INSERT/UPDATE do Modelo."""

    def execute(self, sql, params=None):
        flat = " ".join(sql.split())
        if flat.startswith("SELECT id, template_type, volume_counting_mode, training_goal, visibility, training_engine"):
            self.db.sql.append(flat)
            self._rows = [self.db.current] if self.db.current else []
            return
        if flat.startswith(("INSERT INTO workout_plan_templates", "UPDATE workout_plan_templates")):
            self.db.sql.append(flat)
            self.db.writes.append((flat, params))
            self.lastrowid = 99
            self._rows = []
            return
        super().execute(sql, params)


class _DB(DraftDB):
    def __init__(self, engine_gravado=None):
        super().__init__()
        self.engine_gravado = engine_gravado
        self.current = {"id": 5, "template_type": "abc", "volume_counting_mode": "equipment_series",
                        "training_goal": "hypertrophy", "training_engine": engine_gravado,
                        "visibility": "privado"}
        self.writes: list[tuple[str, tuple]] = []

    def transaction(self):
        import contextlib

        db = self

        @contextlib.contextmanager
        def tx():
            class Conn:
                def cursor(conn_self):
                    return _Cur(db)

            yield Conn()

        return tx()


@pytest.fixture
def api(monkeypatch):
    """Cliente com o Modelo 5 existente e tudo que nao e do motor neutralizado."""
    capturado: list = []
    db = _DB()
    cliente = _client(monkeypatch, db)
    existente = {"id": 5, "name": "M", "slots": [], "methodology_intent": None}
    monkeypatch.setattr(wpt, "_get_template", lambda *a, **k: copy.deepcopy(existente))
    for nome in ("_validate_template_payload", "_validate_alternatives_catalog", "_validate_technique_codes",
                 "_enforce_template_safety"):
        monkeypatch.setattr(wpt, nome, lambda *a, **k: None)
    monkeypatch.setattr(wpt, "_write_version", lambda cur, tid, payload, intent, *, actor: capturado.append(payload))
    monkeypatch.setattr(wpt.template_drafts, "discard_draft", lambda *a, **k: False)
    monkeypatch.setattr(wpt, "_present", lambda t, v: t)
    monkeypatch.setattr(wpt, "_with_draft_flags", lambda t, *a, **k: t)
    monkeypatch.setattr(wpt, "_attach_safety_warnings", lambda t: t)
    monkeypatch.setattr(wpt, "_attach_methodology_volume_warnings", lambda t: t)
    monkeypatch.setattr(wpt, "_attach_volume_coverage_warnings", lambda t: t)
    monkeypatch.setattr(wpt, "_copy_methodology_intent", lambda *a, **k: None)
    return SimpleNamespace(client=cliente, db=db, versions=capturado, monkeypatch=monkeypatch)


def _update_params(db: _DB) -> tuple:
    (params,) = [p for sql, p in db.writes if sql.startswith("UPDATE workout_plan_templates")]
    return params


def test_put_com_set_plan_e_motor_padrao_e_422_e_nao_grava(api):
    r = api.client.put("/workout-plan-templates/5", json=_corpo(ENGINE_STANDARD, _top_e_backoff()))
    assert r.status_code == 422 and "set_plan" in r.json()["detail"]
    assert api.db.writes == [] and api.versions == []


def test_put_com_set_plan_sem_motor_contra_modelo_padrao_e_422(api):
    r = api.client.put("/workout-plan-templates/5", json=_corpo(None, _top_e_backoff()))
    assert r.status_code == 422
    assert api.db.writes == []


def test_put_com_strength_v1_e_aceito_e_grava_motor_e_plano(api):
    r = api.client.put("/workout-plan-templates/5", json=_corpo(ENGINE_STRENGTH_V1, _top_e_backoff()))
    assert r.status_code == 200, r.text
    assert _update_params(api.db)[10] == ENGINE_STRENGTH_V1  # posicao do `training_engine` no UPDATE
    (estrutural,) = api.versions
    assert estrutural["training_engine"] == ENGINE_STRENGTH_V1
    assert estrutural["slots"][0].items[0].set_plan == sp.normalize_set_plan(_top_e_backoff())


def test_put_de_cliente_antigo_em_modelo_de_forca_e_409_e_nao_grava(api):
    api.db.current["training_engine"] = ENGINE_STRENGTH_V1
    r = api.client.put("/workout-plan-templates/5", json=_corpo(None, _top_e_backoff()))
    assert r.status_code == 409 and r.json()["detail"] == STALE_CLIENT_MESSAGE
    assert api.db.writes == [] and api.versions == []


def test_put_que_ecoa_o_motor_em_modelo_de_forca_passa(api):
    api.db.current["training_engine"] = ENGINE_STRENGTH_V1
    r = api.client.put("/workout-plan-templates/5", json=_corpo(ENGINE_STRENGTH_V1, _top_e_backoff()))
    assert r.status_code == 200, r.text
    assert _update_params(api.db)[10] == ENGINE_STRENGTH_V1
    assert api.versions[0]["training_engine"] == ENGINE_STRENGTH_V1


def test_draft_de_cliente_antigo_em_modelo_de_forca_e_409_e_nao_grava(api):
    api.db.engine_gravado = ENGINE_STRENGTH_V1
    r = api.client.put("/workout-plan-templates/5/draft", json=_corpo(None, _top_e_backoff()))
    assert r.status_code == 409 and r.json()["detail"] == STALE_CLIENT_MESSAGE
    assert api.db.draft is None


def test_draft_que_ecoa_o_motor_em_modelo_de_forca_passa(api):
    api.db.engine_gravado = ENGINE_STRENGTH_V1
    r = api.client.put("/workout-plan-templates/5/draft", json=_corpo(ENGINE_STRENGTH_V1, _top_e_backoff()))
    assert r.status_code == 200, r.text
    assert api.db.draft is not None


@pytest.mark.parametrize("gravado", [None, ENGINE_STANDARD])
def test_draft_de_modelo_padrao_sem_motor_passa(api, gravado):
    api.db.engine_gravado = gravado
    assert api.client.put("/workout-plan-templates/5/draft", json=_corpo()).status_code == 200


def test_set_plan_allowed_so_para_o_motor_de_forca():
    assert strength.set_plan_allowed(ENGINE_STRENGTH_V1) is True
    assert strength.set_plan_allowed(ENGINE_STANDARD) is False
    assert strength.set_plan_allowed("lixo") is False


@pytest.mark.parametrize("gravado, ecoou, bloqueia", [
    (ENGINE_STRENGTH_V1, False, True), (b"strength_v1", False, True), (ENGINE_STRENGTH_V1, True, False),
    (ENGINE_STANDARD, False, False), (None, False, False), ("lixo", False, False),
])
def test_stale_client_blocked(gravado, ecoou, bloqueia):
    assert strength.stale_client_blocked(gravado, ecoou) is bloqueia


def test_put_que_omite_o_motor_gravado_padrao_continua_padrao(api):
    for gravado in (None, ENGINE_STANDARD):  # linha antiga sem a coluna = padrao
        api.db.writes.clear()
        api.db.current["training_engine"] = gravado
        assert api.client.put("/workout-plan-templates/5", json=_corpo()).status_code == 200
        assert _update_params(api.db)[10] == ENGINE_STANDARD


def test_put_pode_voltar_ao_motor_padrao_explicitamente_sem_plano(api):
    api.db.current["training_engine"] = ENGINE_STRENGTH_V1
    assert api.client.put("/workout-plan-templates/5", json=_corpo(ENGINE_STANDARD)).status_code == 200
    assert _update_params(api.db)[10] == ENGINE_STANDARD


def test_put_motor_desconhecido_e_422(api):
    assert api.client.put("/workout-plan-templates/5", json=_corpo("turbo")).status_code == 422
    assert api.db.writes == []


def test_put_plano_invalido_em_modelo_de_forca_e_422(api):
    r = api.client.put("/workout-plan-templates/5", json=_corpo(ENGINE_STRENGTH_V1, [_serie(reps_min=9, reps_max=3)]))
    assert r.status_code == 422 and api.db.writes == []


def test_post_com_set_plan_e_motor_padrao_e_422(api):
    r = api.client.post("/workout-plan-templates", json=_corpo(None, _top_e_backoff()))
    assert r.status_code == 422 and "set_plan" in r.json()["detail"]
    assert api.db.writes == []


def test_post_com_strength_v1_e_aceito(api):
    r = api.client.post("/workout-plan-templates", json=_corpo(ENGINE_STRENGTH_V1, _top_e_backoff()))
    assert r.status_code == 200, r.text
    (sql, params), = api.db.writes
    assert sql.startswith("INSERT INTO workout_plan_templates") and "training_engine" in sql
    assert ENGINE_STRENGTH_V1 in params
    assert api.versions[0]["training_engine"] == ENGINE_STRENGTH_V1


def test_post_sem_motor_grava_o_padrao(api):
    assert api.client.post("/workout-plan-templates", json=_corpo()).status_code == 200
    (_, params), = api.db.writes
    assert ENGINE_STANDARD in params and ENGINE_STRENGTH_V1 not in params


def test_duplicar_copia_o_motor_e_o_set_plan(api):
    plano = sp.normalize_set_plan(_top_e_backoff())
    original = {
        "id": 5, "name": "Forca A", "description": None, "template_type": "abc", "training_type_id": 1,
        "volume_mode": "equipment_series", "grid_rows": None, "grid_cols": None,
        "volume_counting_mode": "equipment_series", "training_goal": "hypertrophy",
        "training_engine": ENGINE_STRENGTH_V1, "methodology_intent": None,
        "slots": [{"sequence": 1, "name": "Dia 1", "slot_type": "normal", "items": [
            {"item_order": 1, "item_kind": "equipment", "mapping_id": 7100, "equipment_id": 9001,
             "sets_count": 3, "reps_target": "3-5", "set_plan": plano}]}],
    }
    api.monkeypatch.setattr(wpt, "_get_template", lambda *a, **k: copy.deepcopy(original))
    r = api.client.post("/workout-plan-templates/5/duplicate")
    assert r.status_code == 200, r.text
    (_, params), = api.db.writes
    assert ENGINE_STRENGTH_V1 in params
    (estrutural,) = api.versions
    assert estrutural["training_engine"] == ENGINE_STRENGTH_V1
    assert estrutural["slots"][0].items[0].set_plan == plano


def test_duplicar_modelo_padrao_copia_o_padrao(api):
    original = {
        "id": 5, "name": "A", "description": None, "template_type": "abc", "training_type_id": 1,
        "volume_mode": "equipment_series", "volume_counting_mode": "equipment_series", "methodology_intent": None,
        "slots": [],
    }  # linha antiga: sem a chave do motor
    api.monkeypatch.setattr(wpt, "_get_template", lambda *a, **k: copy.deepcopy(original))
    assert api.client.post("/workout-plan-templates/5/duplicate").status_code == 200
    (_, params), = api.db.writes
    assert ENGINE_STANDARD in params and ENGINE_STRENGTH_V1 not in params


def test_leituras_do_modelo_trazem_o_motor():
    for fn in (wpt._read_template, wpt._list_templates):
        assert "t.training_engine" in inspect.getsource(fn)


# ---------------------------------------------------------------------------
# Rascunho: round-trip dos dois campos
# ---------------------------------------------------------------------------


def test_rascunho_faz_round_trip_do_motor_e_do_set_plan(api):
    r = api.client.put("/workout-plan-templates/5/draft", json=_corpo(ENGINE_STRENGTH_V1, _top_e_backoff()))
    assert r.status_code == 200, r.text
    gravado = json.loads(api.db.draft["payload"])
    assert gravado["training_engine"] == ENGINE_STRENGTH_V1
    assert gravado["slots"][0]["items"][0]["set_plan"] == sp.normalize_set_plan(_top_e_backoff())
    lido = api.client.get("/workout-plan-templates/5/draft").json()["payload"]
    assert lido["training_engine"] == ENGINE_STRENGTH_V1
    assert lido["slots"][0]["items"][0]["set_plan"][0]["type"] == "top_set"


def test_rascunho_sem_os_campos_novos_nao_os_grava(api):
    assert api.client.put("/workout-plan-templates/5/draft", json=_corpo()).status_code == 200
    gravado = json.loads(api.db.draft["payload"])
    assert "training_engine" not in gravado and "set_plan" not in gravado["slots"][0]["items"][0]


# ---------------------------------------------------------------------------
# Forma canonica / versoes
# ---------------------------------------------------------------------------


def _vigente_e_payload_antigo():
    payload = _payload(slots=[_slot(1), _slot(2, [_item(mapping_id=7101), _item(item_order=2, prioritize=True)])])
    return payload


def test_modelo_sem_os_campos_novos_tem_a_forma_de_antes_e_nao_abre_versao():
    payload = _vigente_e_payload_antigo()
    assert tv.canonical_slots(payload["slots"]) == _canonico_antes_da_093(payload["slots"])
    base = (2, "equipment_series", "abc", 2, 4, tv.counting_mode_of(payload))
    assert tv.canonical_header(payload) == base
    # padrao explicito, NULL, vazio e linha sem a coluna: tudo igual
    for variante in (dict(payload, training_engine=ENGINE_STANDARD), dict(payload, training_engine=None)):
        assert tv.canonical_header(variante) == base
    com_vazio = [dict(s, items=[dict(i, set_plan=[], set_plan_json=None) for i in s["items"]]) for s in payload["slots"]]
    assert tv.canonical_slots(com_vazio) == tv.canonical_slots(payload["slots"])
    assert tv.canonical_header(tv.row_to_version(_version_row())) == tv.canonical_header(
        tv.row_to_version(_version_row(training_engine=ENGINE_STANDARD))
    )
    for engine in (payload.get("training_engine"), ENGINE_STANDARD):
        cur = FakeCur(vigente=_version_row(), slots=payload["slots"])
        assert tv.write_structural_version(cur, 7, dict(payload, training_engine=engine), None, actor=1) is None
        assert cur.writes() == []


def test_strength_v1_entra_no_cabecalho_e_abre_versao_e_grava_o_motor():
    payload = _payload()
    base = tv.canonical_header(payload)
    forte = tv.canonical_header(dict(payload, training_engine=ENGINE_STRENGTH_V1))
    assert forte == base + (("training_engine", ENGINE_STRENGTH_V1),)
    cur = FakeCur(vigente=_version_row(), slots=payload["slots"])
    assert tv.write_structural_version(cur, 7, dict(payload, training_engine=ENGINE_STRENGTH_V1), None, actor=1) is not None
    (params,) = cur.params_of("INSERT INTO workout_plan_template_versions")
    assert params[-1] == ENGINE_STRENGTH_V1
    # voltar ao padrao tambem e mudanca estrutural
    cur2 = FakeCur(vigente=_version_row(training_engine=ENGINE_STRENGTH_V1), slots=payload["slots"])
    assert tv.write_structural_version(cur2, 7, payload, None, actor=1) is not None
    (p2,) = cur2.params_of("INSERT INTO workout_plan_template_versions")
    assert p2[-1] == ENGINE_STANDARD


def test_versao_lida_expoe_o_motor_pela_leitura_tolerante():
    assert tv.row_to_version(_version_row()).training_engine == ENGINE_STANDARD
    assert tv.row_to_version(_version_row(training_engine=b"strength_v1")).training_engine == ENGINE_STRENGTH_V1
    assert tv.row_to_version(_version_row(training_engine="lixo")).training_engine == ENGINE_STANDARD


def test_mudar_so_o_set_plan_abre_versao_nova_e_grava_a_coluna():
    vigente_slots = _payload()["slots"]
    cabecalho = {"training_engine": ENGINE_STRENGTH_V1}
    novo = _payload(slots=[_slot(1, [_item(set_plan=_top_e_backoff())]), vigente_slots[1]], **cabecalho)
    assert tv.canonical_slots(novo["slots"]) != tv.canonical_slots(vigente_slots)
    cur = FakeCur(vigente=_version_row(training_engine=ENGINE_STRENGTH_V1), slots=vigente_slots)
    assert tv.write_structural_version(cur, 7, novo, None, actor=1) is not None
    itens = [dict(zip(tv.ITEM_FIELDS, p[1:])) for p in cur.params_of("INSERT INTO workout_plan_template_slot_items")]
    assert itens[0]["set_plan_json"] == sp.normalize_set_plan(_top_e_backoff())
    assert itens[1]["set_plan_json"] is None


def test_mesmo_set_plan_em_outra_ordem_de_chaves_nao_abre_versao():
    canonico = sp.normalize_set_plan(_top_e_backoff())
    gravado = _item(set_plan_json=json.dumps(canonico))  # como o banco devolve (JSON em texto)
    embaralhado = [dict(reversed(list(s.items()))) for s in _top_e_backoff()]
    payload = _payload(slots=[_slot(1, [_item(set_plan=embaralhado)]), _slot(2, [_item(mapping_id=7101)])],
                       training_engine=ENGINE_STRENGTH_V1)
    gravados = [_slot(1, [gravado]), _slot(2, [_item(mapping_id=7101)])]
    cur = FakeCur(vigente=_version_row(training_engine=ENGINE_STRENGTH_V1), slots=gravados)
    assert tv.write_structural_version(cur, 7, payload, None, actor=1) is None
    assert cur.writes() == []


def test_set_plan_ruim_gravado_no_banco_le_como_vazio_sem_quebrar():
    for cru in ("{nao e json", "", "[]", "null", json.dumps([{"type": "x"}]), b"\xff\xfe"):
        assert tv._set_plan_of({"set_plan_json": cru}) == []


def test_revert_copia_o_motor():
    assert "training_engine\nFROM" in tv.REVERT_INSERT_SQL
    assert tv.INSERT_VERSION_SQL.count("%s") == 16


# ---------------------------------------------------------------------------
# Gerar ficha
# ---------------------------------------------------------------------------


def _gerar(monkeypatch, template):
    monkeypatch.setattr(pgc, "resolve_template_and_slot", lambda *a, **k: (template, {"sequence": 1, "items": []}))
    return pgc._dispatch_plan_generation(WorkoutPlanGenerateIn(template_id=5), user_id=1)


def test_gerar_ficha_de_modelo_de_forca_fora_do_modo_b_e_422_com_a_mensagem(monkeypatch):
    for volume_mode in ("percent_budget", None):
        with pytest.raises(HTTPException) as exc:
            _gerar(monkeypatch, {"id": 5, "volume_mode": volume_mode, "training_engine": ENGINE_STRENGTH_V1})
        assert exc.value.status_code == 422
        assert exc.value.detail == pgc.STRENGTH_ENGINE_NEEDS_EQUIPMENT_SERIES_MESSAGE


def test_gerar_ficha_de_modelo_de_forca_no_modo_b_segue_para_o_modo_b(monkeypatch):
    from app.generation import mode_b

    monkeypatch.setattr(mode_b, "generate_plan_draft_from_equipment_template", lambda **kw: {"draft": True})
    out = _gerar(monkeypatch, {"id": 5, "volume_mode": "equipment_series", "training_engine": ENGINE_STRENGTH_V1})
    assert out == {"draft": True}


@pytest.mark.parametrize("engine", [ENGINE_STANDARD, None, "lixo", b"standard"])
def test_motor_padrao_ou_ausente_segue_para_o_modo_b(monkeypatch, engine):
    from app.generation import mode_b

    chamado = {}
    monkeypatch.setattr(mode_b, "generate_plan_draft_from_equipment_template",
                        lambda **kw: chamado.setdefault("ok", {"draft": True}))
    out = _gerar(monkeypatch, {"id": 5, "volume_mode": "equipment_series", "training_engine": engine})
    assert out == {"draft": True} and chamado


# ---------------------------------------------------------------------------
# Migracao 138 (db falso)
# ---------------------------------------------------------------------------


def _m138():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "db" / "migrations" / "138_motor_forca_fronteira.py"
    spec = importlib.util.spec_from_file_location("m138", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _MigDB:
    def __init__(self, m, colunas=(), tabelas=None, override=None):
        self.m = m
        self.tabelas = tabelas if tabelas is not None else {t for t, *_ in m.COLUMNS}
        self.colunas = {(t, c): {"TABLE_NAME": t, "COLUMN_NAME": c, "COLUMN_TYPE": ty, "IS_NULLABLE": n}
                        for t, c, ty, n, _ in m.COLUMNS if (t, c) in set(colunas)}
        for k, v in (override or {}).items():
            self.colunas[k].update(v)
        self.executed: list[str] = []

    def query(self, sql, params=None):
        if "information_schema.TABLES" in sql:
            return [{"TABLE_NAME": t} for t in self.tabelas]
        return list(self.colunas.values())

    def execute(self, sql, params=None):
        self.executed.append(sql)


def test_m138_ddl_com_valores_em_minusculas():
    m = _m138()
    db = _MigDB(m)
    stmts = [s for s, _ in m.plan(db)]
    assert len(stmts) == 3
    juntos = " ".join(stmts)
    assert "'strength_v1'" in juntos and "'standard'" in juntos
    assert "STRENGTH_V1" not in juntos and "'STANDARD'" not in juntos
    m.up(db)
    assert db.executed == stmts


def test_m138_colunas_corretas_nao_geram_nada():
    m = _m138()
    db = _MigDB(m, colunas=[(t, c) for t, c, *_ in m.COLUMNS])
    # o ENUM que o MySQL devolve bate com o DDL gerado
    assert m.ENGINE_DDL.lower() == m.ENGINE_TYPE.lower()
    assert m.plan(db) == []
    m.up(db)
    assert db.executed == []


def test_m138_tipo_divergente_levanta_antes_de_qualquer_statement():
    m = _m138()
    todas = [(t, c) for t, c, *_ in m.COLUMNS]
    db = _MigDB(m, colunas=todas, override={todas[0]: {"COLUMN_TYPE": "enum('standard','outro')"}})
    with pytest.raises(m.MotorForcaFronteiraError):
        m.up(db)
    assert db.executed == []
    db2 = _MigDB(m, colunas=todas, override={todas[2]: {"IS_NULLABLE": "NO"}})
    with pytest.raises(m.MotorForcaFronteiraError):
        m.plan(db2)


def test_m138_tabela_ausente_levanta():
    m = _m138()
    with pytest.raises(m.MotorForcaFronteiraError):
        m.plan(_MigDB(m, tabelas=set()))


def test_m138_dry_run_com_tabela_ausente_planeja_o_add_sem_levantar():
    m = _m138()
    db = _MigDB(m, tabelas=set())
    db.dry_run = True
    stmts = [s for s, _ in m.plan(db)]
    assert len(stmts) == 3 and all("ADD COLUMN" in s for s in stmts)


def test_m138_down_so_dropa_colunas_existentes():
    m = _m138()
    todas = [(t, c) for t, c, *_ in m.COLUMNS]
    db = _MigDB(m, colunas=todas[:2])
    m.down(db)
    assert db.executed == [f"ALTER TABLE {t} DROP COLUMN {c}" for t, c in todas[:2]]
    vazio = _MigDB(m)
    m.down(vazio)
    assert vazio.executed == []
