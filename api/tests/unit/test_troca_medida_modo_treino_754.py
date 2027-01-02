"""#754: o botão "Trocar" do Modo Treino devolve a medida do exercício que
entrou (`item_measure` em `GET /exercises/suggested-progression`). Sem MySQL."""

from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import date

import pytest

from app import services
from app.domain import effective_intensity as ei
from app.domain import prescription_service as svc
from app.domain.deload import DeloadSource
from app.domain.set_measures import SetMeasure, duration_target_from_last_execution
from tests.support.fake_db import CursorFactoryConn, NullContext

USER, NOVO, ORIGINAL, ITEM, SESSAO = 1, 21, 8, 7, 9
REPS, DURATION, MAX_REPS = (m.value for m in (SetMeasure.REPS, SetMeasure.DURATION, SetMeasure.MAX_REPS))
SEGUNDOS = [50, 40]


def _linha(measure=REPS, seconds=None, window=None, frozen=None, exercise_id=ORIGINAL):
    return {
        "item_exercise_id": exercise_id,
        "measure": measure,
        "duration_seconds_target": seconds,
        "time_window_seconds": window,
        "prescription_json": json.dumps(frozen) if frozen else None,
    }


def _medida(measure, seconds=None, window=None):
    return {"measure": measure, "duration_seconds_target": seconds, "time_window_seconds": window}


class _Cursor(NullContext):
    def __init__(self, state):
        self.state = state
        self._last = ""

    def execute(self, sql, params=None):
        self._last = " ".join(sql.split())
        self.state["executed"].append(self._last)
        if "item_exercise_id" in self._last:
            if self.state["fail"]:
                raise RuntimeError("leitura")
            self.state["item_params"] = params

    def fetchone(self):
        if "item_exercise_id" in self._last:
            # (item, dono): a ficha é de USER
            return self.state["line"] if self.state["item_params"] == (ITEM, USER) else None
        if "t.working_load_kg" in self._last:
            return {"working_load_kg": 100.0}
        if "deload_source" in self._last:
            return {"deload_source": self.state["source"]}
        return {"id": NOVO}

    def fetchall(self):
        if "default_measure" in self._last:
            return [{"id": NOVO, "default_measure": self.state["catalog"]}]
        return [{"exercise_id": NOVO, "duration_seconds": s} for s in self.state["history"]]


@pytest.fixture
def rota(monkeypatch):
    state = {"line": _linha(), "catalog": DURATION, "history": SEGUNDOS, "source": None, "fail": False, "executed": []}

    @contextmanager
    def fake_transaction():
        yield CursorFactoryConn(_Cursor, state)

    monkeypatch.setattr(services, "transaction", fake_transaction)
    monkeypatch.setattr(services, "_resolve_canonical_exercise_id", lambda mapping_id, cur: NOVO)
    monkeypatch.setattr(services, "list_exercise_logs", lambda limit, user_id, only_mapping_id: [])
    monkeypatch.setattr(ei, "equipment_id_of_gym_equipment", lambda conn, gym_equipment_id: None)
    state.update(suggestion=None, measures=[])

    def fake_suggest(*args, **kwargs):
        state["measures"].append(kwargs.get("measure"))
        return state["suggestion"]

    monkeypatch.setattr(svc, "suggest_for_pair", fake_suggest)
    return state


def _motor(code="hold", load=40.0, source=svc.LOAD_SOURCE_ENGINE):
    """Sugestão real do motor, com faixa de repetições e carga."""
    return svc.PairSuggestion(
        exercise_id=NOVO,
        equipment_id=3,
        decision={"decision": code, "suggested_reps_min": 8, "suggested_reps_max": 12},
        suggested_load_kg=load,
        load_source=source,
        load_increment_kg=2.5,
        last_execution=svc.LastExecution(date(2026, 12, 20), 3, 40.0, 10, 40.0),
    )


def _sugestao(user_id=USER, item=ITEM, **kwargs):
    return services.suggested_progression_for_mapping(NOVO, user_id=user_id, workout_plan_exercise_id=item, **kwargs)


@pytest.mark.parametrize("historico", [SEGUNDOS, []])
def test_repeticoes_por_tempo(rota, historico):
    rota["history"] = historico
    assert _sugestao()["item_measure"] == _medida(DURATION, duration_target_from_last_execution(historico))


def test_por_tempo_sem_medida_no_catalogo_volta_a_repeticoes(rota):
    rota["catalog"] = None
    rota["line"] = _linha(DURATION, seconds=60)
    assert _sugestao()["item_measure"] == _medida(REPS)


@pytest.mark.parametrize(
    ("linha", "esperado"),
    [
        # congelada com medida vence a linha
        (_linha(REPS, frozen={"measure": DURATION, "duration_seconds_target": 60}), _medida(DURATION, 60)),
        # congelada sem medida (ficha antiga): vale a linha
        (_linha(MAX_REPS, window=30, frozen={"reps_target": "8-12"}), _medida(MAX_REPS, window=30)),
    ],
)
def test_origem_do_item(rota, linha, esperado):
    rota["line"] = linha
    rota["catalog"] = esperado["measure"] if esperado["measure"] == DURATION else None
    assert _sugestao()["item_measure"] == esperado


def test_objetivo_no_pedido_nao_dispensa_a_medida(rota):
    assert "item_measure" in _sugestao(training_goal="hypertrophy")


@pytest.mark.parametrize("linha", [_linha(exercise_id=NOVO), _linha(exercise_id=None)], ids=["mesmo", "sem_exercicio"])
def test_medida_e_a_do_item(rota, linha):
    rota["suggestion"] = _motor()
    base = _sugestao(item=None)
    rota["line"] = linha
    assert _sugestao() == {**base, "item_measure": None}
    assert rota["measures"] == [None, None]


@pytest.mark.parametrize(
    ("linha", "user_id"), [(None, USER), (_linha(), USER + 1)], ids=["item_inexistente", "outro_usuario"]
)
def test_nao_deu_para_saber_sem_a_chave(rota, linha, user_id):
    rota["suggestion"] = _motor()
    base = _sugestao(item=None)
    rota["line"] = linha
    assert _sugestao(user_id=user_id) == base


@pytest.mark.parametrize("pedido", [{"item": None}, {"user_id": None}])
def test_sem_item_ou_usuario_nenhum_select_novo(rota, pedido):
    assert "item_measure" not in _sugestao(**pedido)
    assert not any("workout_plan_exercises" in sql or "default_measure" in sql for sql in rota["executed"])


def test_falha_na_leitura_nao_derruba_a_sugestao(rota, caplog):
    rota["suggestion"] = _motor()
    base = _sugestao(item=None)
    rota["fail"] = True
    assert _sugestao() == base
    assert "set_measures.swapped_item_read_failed" in caplog.text


def test_por_repeticoes_para_repeticoes_mantem_a_resposta(rota):
    rota["suggestion"] = _motor()
    rota["catalog"] = REPS
    base = _sugestao(item=None)
    assert _sugestao() == {**base, "item_measure": _medida(REPS)}
    assert rota["measures"] == [None, None]


@pytest.mark.parametrize("linha", [_linha(MAX_REPS), _linha(frozen={"measure": MAX_REPS})], ids=["linha", "congelada"])
def test_so_aparelho_em_item_por_maximo(rota, linha):
    linha["item_exercise_id"] = NOVO
    rota.update(suggestion=_motor(), line=linha)
    base = _sugestao(item=None)
    assert _sugestao() == {
        **base, "reps_target": "", "suggested_reps": None,
        "progression_note": svc.SERIES_TARGET_NOTE, "item_measure": None,
    }
    assert rota["measures"] == [None, MAX_REPS]
    assert base["suggested_load_kg"] == 40.0


@pytest.mark.parametrize("load", [30.0, None], ids=["keep_timed", "sem_historico"])
def test_so_aparelho_em_item_por_tempo(rota, load):
    source = svc.LOAD_SOURCE_KEEP_TIMED if load else svc.LOAD_SOURCE_ENGINE
    rota.update(suggestion=_motor(load=load or 40.0, source=source), line=_linha(DURATION, 60, exercise_id=NOVO))
    resposta = _sugestao()
    assert resposta["item_measure"] is None
    assert resposta["reps_target"] == "" and resposta["suggested_reps"] is None
    assert resposta["suggested_load_kg"] == load
    assert resposta["progression_note"] == (svc.SERIES_TARGET_NOTE if load else svc.NO_SUGGESTED_LOAD_NOTE)
    assert rota["measures"] == [DURATION]


_SEM_CARGA = {"suggested_load_kg": None, "load_target": "", "load_source": None, "progression": None, "trend": "unknown"}


@pytest.mark.parametrize(
    ("catalogo", "linha"),
    [(DURATION, _linha()), (MAX_REPS, _linha()), (None, _linha(MAX_REPS))],
    ids=["reps_para_tempo", "reps_para_maximo", "maximo_para_sem_medida"],
)
@pytest.mark.parametrize(
    ("code", "load", "nota"),
    [("hold", 40.0, svc.SERIES_TARGET_NOTE), ("hold", None, svc.NO_SUGGESTED_LOAD_NOTE), (svc.SKIP, 40.0, None)],
    ids=["com_carga", "sem_carga", "skip"],
)
def test_fora_de_repeticoes_sem_alvo_e_com_carga(rota, catalogo, linha, code, load, nota):
    rota.update(suggestion=_motor(code, load), catalog=catalogo, line=linha)
    base = _sugestao(item=None)
    resposta = _sugestao()
    medida = resposta.pop("item_measure")["measure"]
    assert medida == (catalogo or MAX_REPS)
    assert base["reps_target"] and base["suggested_reps"]
    esperado = {**base, "reps_target": "", "suggested_reps": None, "progression_note": nota or base["progression_note"]}
    if medida == DURATION:  # #422: sem série por tempo, a carga do motor de repetições não entra
        esperado.update(_SEM_CARGA, progression_note=svc.NO_DIRECT_WORK_NO_LOAD_REASON if nota is None
                        else svc.NO_SUGGESTED_LOAD_NOTE)
    assert resposta == esperado
    assert rota["measures"] == [None, medida]


@pytest.mark.parametrize("load", [30.0, None], ids=["keep_timed", "sem_historico"])
def test_tempo_so_leva_a_carga_da_serie_por_tempo(rota, load):
    source = svc.LOAD_SOURCE_KEEP_TIMED if load else svc.LOAD_SOURCE_ENGINE
    rota["suggestion"] = _motor(load=load or 40.0, source=source)
    resposta = _sugestao()
    assert resposta["suggested_load_kg"] == load
    assert resposta["load_target"] == ("30kg" if load else "")
    assert resposta["load_source"] == (source if load else None)
    assert resposta["progression_note"] == (svc.SERIES_TARGET_NOTE if load else svc.NO_SUGGESTED_LOAD_NOTE)


@pytest.mark.parametrize(
    ("catalogo", "linha", "source", "carga"),
    [
        (DURATION, _linha(), svc.LOAD_SOURCE_KEEP_TIMED, 25.0),  # 60% dos 40 por tempo, nunca dos 100 da trilha
        (DURATION, _linha(), svc.LOAD_SOURCE_ENGINE, None),
        (None, _linha(MAX_REPS), svc.LOAD_SOURCE_ENGINE, 60.0),  # máximo: trilha, como antes
    ],
    ids=["tempo_keep_timed", "tempo_sem_historico", "maximo"],
)
def test_sessao_de_deload(rota, catalogo, linha, source, carga):
    rota.update(suggestion=_motor(source=source), source=DeloadSource.MANUAL.value, catalog=catalogo, line=linha)
    pedido = {"session_id": SESSAO, "gym_equipment_id": 3}  # a trilha (100 kg) só é lida com a máquina
    base = _sugestao(item=None, **pedido)
    assert base["reps_target"] and base["deload"]["reps_target"] and base["suggested_load_kg"] == 60.0
    resposta = _sugestao(**pedido)
    resposta.pop("item_measure")
    assert resposta["reps_target"] == "" and resposta["suggested_reps"] is None
    assert resposta["deload"]["reps_target"] is None
    assert resposta["suggested_load_kg"] == resposta["deload"]["load_kg"] == carga
    assert resposta["load_target"] == ("" if carga is None else f"{carga:g}kg")
    rota.update(catalog=REPS, line=_linha())
    assert _sugestao(**pedido) == {**base, "item_measure": _medida(REPS)}
    # só o aparelho: a medida é a do próprio item
    rota["line"] = _linha(linha["measure"] if catalogo is None else catalogo, exercise_id=NOVO)
    assert _sugestao(**pedido) == {**resposta, "item_measure": None}


def test_carga_por_medida():
    motor, tempo = _motor(), _motor(source=svc.LOAD_SOURCE_KEEP_TIMED)
    assert svc.load_for_measure(motor, DURATION) is None
    assert svc.load_for_measure(tempo, DURATION) == 40.0
    assert svc.load_for_measure(motor, MAX_REPS) == svc.load_for_measure(motor, REPS) == 40.0
    assert svc.load_for_measure(motor, None) == 40.0
