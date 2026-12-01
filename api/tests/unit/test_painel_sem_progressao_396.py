"""Painel "sem progressao" (#396): `comparability.progression_stall` e a
montagem do contrato em `exposure_service.build_progression_stall`. Puro, sem banco."""

from dataclasses import replace
from datetime import date, timedelta

from app.intelligence.dashboard import comparability as c
from app.intelligence.dashboard.contracts import ProgressionStallResponse
from app.intelligence.dashboard.exposure_service import build_progression_stall

TODAY = date(2026, 12, 1)
FREE = c.build_key(1, 10, "total")
OTHER_EQUIPMENT = c.build_key(1, 11, "total")


def ex(load, reps, key=FREE):
    """Exposicao com varias series na mesma carga (`reps` = lista)."""
    sets = tuple(c.WorkingSet(reps=r, weight_kg=load) for r in reps)
    return c.ExposureSummary(key=key, total_reps=sum(reps), best_load_kg=load, sets=sets)


def stall(pairs, today=TODAY):
    return c.progression_stall([e for e, _ in pairs], [d for _, d in pairs], today)


def ago(days):
    return TODAY - timedelta(days=days)


def test_exemplo_a_b_c_da_issue_e_ordem():
    # A progrediu na ultima exposicao; B ha 10 dias + 2 sem avanco; C ha 20 dias + 5.
    a = stall([(ex(40, [10]), ago(7)), (ex(40, [12]), ago(1))])
    b = stall([(ex(40, [10]), ago(15)), (ex(40, [12]), ago(10)), (ex(40, [12]), ago(6)), (ex(40, [12]), ago(2))])
    cc = stall(
        [(ex(40, [10]), ago(30)), (ex(40, [12]), ago(20))] + [(ex(40, [12]), ago(d)) for d in (16, 12, 8, 4, 1)]
    )
    assert (a.exposures_without_progress, a.days_since_progression) == (0, 1)
    assert (b.exposures_without_progress, b.days_since_progression) == (2, 10)
    assert (cc.exposures_without_progress, cc.days_since_progression) == (5, 20)
    assert a.status == b.status == cc.status == c.STALL_WITH_PROGRESSION
    stalls = {1: (a, "A"), 2: (b, "B"), 3: (cc, "C")}
    for order in (c.STALL_ORDER_EXPOSURES, c.STALL_ORDER_DAYS):
        assert sorted(stalls, key=lambda i: c.stall_sort_key(order, *stalls[i], i)) == [1, 2, 3]


def test_ordenacao_alternativa_e_desempate_por_nome():
    p = c.ProgressionStall(c.STALL_WITH_PROGRESSION, [], None, days_since_progression=5, exposures_without_progress=3)
    q = c.ProgressionStall(c.STALL_WITH_PROGRESSION, [], None, days_since_progression=30, exposures_without_progress=1)
    assert c.stall_sort_key(c.STALL_ORDER_EXPOSURES, q, "Q", 2) < c.stall_sort_key(c.STALL_ORDER_EXPOSURES, p, "P", 1)
    assert c.stall_sort_key(c.STALL_ORDER_DAYS, p, "P", 1) < c.stall_sort_key(c.STALL_ORDER_DAYS, q, "Q", 2)
    assert c.stall_sort_key(c.STALL_ORDER_DAYS, p, "b", 2) > c.stall_sort_key(c.STALL_ORDER_DAYS, p, "A", 3)


def test_varias_series_numa_sessao_contam_uma_exposicao():
    r = stall([(ex(40, [10, 10, 10]), ago(14)), (ex(40, [12, 12, 12]), ago(7)), (ex(40, [12, 12, 12, 12]), ago(1))])
    assert r.exposures_without_progress == 1
    assert r.change["kind"] == c.CHANGE_REPS
    assert r.change["reps"] == {"previous": 30, "current": 36}


def test_queda_e_volta_zera_o_contador_par_a_par():
    # 40x12, 40x10, 40x12: o terceiro treino e progresso (par a par, decisao do gate).
    r = stall([(ex(40, [12]), ago(14)), (ex(40, [10]), ago(7)), (ex(40, [12]), ago(1))])
    assert r.status == c.STALL_WITH_PROGRESSION
    assert (r.exposures_without_progress, r.days_since_progression) == (0, 1)


def test_carga_no_ultimo_avanco():
    # carga sobe com as reps dentro da faixa prescrita (regra do motor)
    faixa = dict(prescribed_reps_min=8, prescribed_reps_max=12)
    r = stall([(replace(ex(40, [10]), **faixa), ago(7)), (replace(ex(45, [10]), **faixa), ago(1))])
    assert r.change["kind"] == c.CHANGE_LOAD
    assert r.change["load"] == {"previous": 40, "current": 45}


def test_troca_de_contexto_nao_gera_progresso_ficticio():
    # progresso no aparelho 10; depois so UMA exposicao no aparelho 11 (carga maior).
    r = stall([(ex(40, [10]), ago(14)), (ex(40, [12]), ago(7)), (ex(80, [12], OTHER_EQUIPMENT), ago(1))])
    assert r.status == c.STALL_INSUFFICIENT
    assert c.REASON_KEY_CHANGED in r.reasons
    assert r.last_progression_date is None and r.exposures_without_progress is None
    assert r.context == OTHER_EQUIPMENT and r.days_since_last_execution == 1


def test_conta_so_o_contexto_mais_recente():
    antigo = [(ex(40, [10]), ago(40)), (ex(40, [14]), ago(35))]  # progresso no aparelho antigo
    novo = [(ex(50, [10], OTHER_EQUIPMENT), ago(20)), (ex(50, [10], OTHER_EQUIPMENT), ago(10))]
    r = stall(antigo + novo)
    assert r.status == c.STALL_NO_PROGRESSION
    assert r.last_progression_date is None
    assert (r.exposures_without_progress, r.exposures_evaluated, r.first_date) == (1, 2, ago(20))


def test_maquina_em_calibracao_da_dados_insuficientes():
    def gym(eq):
        return c.build_key(1, eq, "total", gym_id=5)

    hist = [(ex(40, [10], gym(10)), ago(21)), (ex(60, [10], gym(11)), ago(14)), (ex(60, [12], gym(11)), ago(1))]
    assert c.in_equipment_calibration([e for e, _ in hist])  # premissa: a mesma regra do veredito
    r = stall(hist)
    assert r.status == c.STALL_INSUFFICIENT
    assert r.reasons == [c.REASON_EQUIPMENT_CALIBRATING]


def test_calibracao_do_painel_usa_a_mesma_janela_do_veredito():
    def gym(g):
        return c.build_key(1, 10, "total", gym_id=g)

    # 2 exposicoes antigas na academia 5, 7 de outra academia (puladas), a ultima na 5.
    hist = [(ex(40, [10], gym(5)), ago(60)), (ex(40, [10], gym(5)), ago(50))]
    hist += [(ex(40, [10], gym(6)), ago(30 - i)) for i in range(7)] + [(ex(40, [10], gym(5)), ago(1))]
    exposures = [e for e, _ in hist]
    assert not c.in_equipment_calibration(exposures)  # historico inteiro: 3 sessoes, nao calibra
    assert c.in_equipment_calibration(exposures[-c.VERDICT_LOOKBACK_EXPOSURES :])  # janela do veredito: calibra
    r = stall(hist)
    assert r.status == c.STALL_INSUFFICIENT and r.reasons == [c.REASON_EQUIPMENT_CALIBRATING]


def test_historico_sem_nenhuma_progressao():
    r = stall([(ex(40, [10]), ago(30)), (ex(40, [10]), ago(20)), (ex(40, [10]), ago(10))])
    assert r.status == c.STALL_NO_PROGRESSION
    assert r.last_progression_date is None and r.days_since_progression is None and r.change is None
    assert (r.exposures_without_progress, r.first_date, r.exposures_evaluated) == (2, ago(30), 3)


def test_sem_historico_e_uma_exposicao_so():
    assert stall([]).status == c.STALL_INSUFFICIENT
    r = stall([(ex(40, [10]), ago(3))])
    assert r.status == c.STALL_INSUFFICIENT and c.REASON_NOT_ENOUGH_EXPOSURES in r.reasons


def test_trinta_dias_sem_treinar_nao_viram_trinta_exposicoes():
    r = stall([(ex(40, [10]), ago(60)), (ex(40, [12]), ago(40)), (ex(40, [12]), ago(30))])
    assert r.exposures_without_progress == 1
    assert r.days_since_progression == 40
    assert r.days_since_last_execution == 30


def test_percorre_alem_da_janela_de_8():
    # progresso na 1a transicao e 10 exposicoes sem avanco depois: a janela do veredito (8) nao a esconde.
    hist = [(ex(40, [10]), ago(100)), (ex(40, [12]), ago(90))] + [(ex(40, [12]), ago(80 - 5 * i)) for i in range(10)]
    r = stall(hist)
    assert r.status == c.STALL_WITH_PROGRESSION
    assert r.exposures_without_progress == 10 and r.days_since_progression == 90


def _entry(exercise_id, name, pairs):
    return {
        "exercise_id": exercise_id,
        "name": name,
        "_exposures": [
            {
                "local_date": d.isoformat(),
                "_key": e.key,
                "total_reps": e.total_reps,
                "best_load_kg": e.best_load_kg,
                "avg_rpe": None,
                "e1rm": None,
                "_e1rm_reps": None,
                "_prescribed_reps_min": None,
                "_prescribed_reps_max": None,
                "has_non_rep_sets": False,
                "sets": [{"reps": s.reps, "weight_kg": s.weight_kg, "rpe": None} for s in e.sets],
            }
            for e, d in pairs
        ],
    }


def test_contrato_e_ordenacoes_prontas():
    batch = [
        _entry(3, "C", [(ex(40, [10]), ago(30)), (ex(40, [12]), ago(20))] + [(ex(40, [12]), ago(d)) for d in (16, 12, 8, 4, 1)]),
        _entry(1, "A", [(ex(40, [10]), ago(7)), (ex(40, [12]), ago(1))]),
        _entry(9, "Z sem base", [(ex(40, [10]), ago(2))]),
        _entry(2, "B", [(ex(40, [10]), ago(15)), (ex(40, [12]), ago(10)), (ex(40, [12]), ago(6)), (ex(40, [12]), ago(2))]),
    ]
    out = build_progression_stall(batch, today=TODAY, timezone_name="America/Sao_Paulo", per_exercise_limit=30)
    resp = ProgressionStallResponse.model_validate(out)
    assert resp.ranked_order.exposures == [1, 2, 3] and resp.ranked_order.days == [1, 2, 3]
    assert resp.insufficient_order == [9]
    assert [i.exercise_id for i in resp.items] == [1, 2, 3, 9]
    assert not resp.limitations and not resp.items[0].coverage.limited
    cheio = build_progression_stall(batch, today=TODAY, timezone_name="UTC", per_exercise_limit=2)
    assert cheio["items"][0]["coverage"]["limited"] and cheio["limitations"]


def _rows(row_id, activity_id, day, reps, load=40):
    return [
        {"exercise_row_id": row_id, "activity_id": activity_id, "local_date": day, "started_at": None,
         "equipment_id": 10, "load_convention": "total", "set_number": n + 1, "reps": r, "weight_kg": load}
        for n, r in enumerate(reps)
    ]


def test_duas_passagens_na_mesma_sessao_contam_uma_exposicao():
    from app.intelligence.dashboard.exposure_service import assemble_exposures, build_exposures

    rows = (
        _rows(1, 100, "2026-11-01", [10]) + _rows(2, 101, "2026-11-10", [12])
        + _rows(3, 102, "2026-11-20", [12]) + _rows(4, 102, "2026-11-20", [12])  # 2 passagens, mesma sessao
    )
    exposures = assemble_exposures(build_exposures(rows), 1)
    assert len(exposures) == 4
    out = build_progression_stall(
        [{"exercise_id": 1, "name": "X", "_exposures": exposures}],
        today=TODAY, timezone_name="UTC", per_exercise_limit=30,
    )
    item = out["items"][0]
    assert item["exposures_without_progress"] == 1
    assert item["coverage"]["exposures_evaluated"] == 3


def _passes(*specs):
    """Exposicoes montadas pelo dono: `specs` = (row_id, activity_id, dia, reps, carga, rpe)."""
    from app.intelligence.dashboard.exposure_service import assemble_exposures, build_exposures

    rows = []
    for row_id, act, day, reps, load, rpe in specs:
        rows += [{**r, "rpe": rpe} for r in _rows(row_id, act, day, reps, load)]
    return assemble_exposures(build_exposures(rows), 1)


def test_merge_same_session_recalcula_agregados_e_soma_series():
    from app.intelligence.dashboard.exposure_service import merge_same_session

    a, b = _passes((1, 100, "2026-11-20", [10, 10], 40, 7), (2, 100, "2026-11-20", [12], 45, 9))
    [m] = merge_same_session([a, b])
    [oraculo] = _passes((1, 100, "2026-11-20", [10, 10], 40, 7), (1, 100, "2026-11-20", [12], 45, 9))
    assert len(m["sets"]) == 3 == len(a["sets"]) + len(b["sets"])
    for campo in ("total_reps", "best_load_kg", "avg_rpe", "e1rm", "_e1rm_reps", "tonnage", "_high_rpe_sets"):
        assert m[campo] == oraculo[campo], campo
    assert (m["total_reps"], m["best_load_kg"]) == (32, 45)
    # sessoes diferentes ou chave diferente nao se fundem
    c, d = _passes((3, 101, "2026-11-21", [10], 40, 7), (4, 102, "2026-11-22", [10], 40, 7))
    assert len(merge_same_session([c, d])) == 2


def test_today_anterior_a_data_nao_gera_dias_negativos():
    r = stall([(ex(40, [10]), TODAY + timedelta(days=3)), (ex(40, [12]), TODAY + timedelta(days=5))])
    assert r.days_since_last_execution == 0 and r.days_since_progression == 0


def test_exposicao_sem_data_local_nao_vira_500_e_declara_limitacao():
    entry = _entry(1, "A", [(ex(40, [10]), ago(7)), (ex(40, [12]), ago(1))])
    entry["_exposures"].append({**entry["_exposures"][0], "local_date": None})
    out = build_progression_stall([entry], today=TODAY, timezone_name="UTC", per_exercise_limit=30)
    assert out["items"][0]["status"] == c.STALL_WITH_PROGRESSION
    assert out["items"][0]["coverage"]["limited"] and out["limitations"]


def test_status_misto_na_ordenacao_com_base_antes_de_sem_base_e_progressao_antes_de_sem_progressao():
    batch = [
        _entry(1, "Sem base", [(ex(40, [10]), ago(2))]),
        _entry(2, "Parado", [(ex(40, [10]), ago(30)), (ex(40, [10]), ago(10))]),
        _entry(3, "Progrediu", [(ex(40, [10]), ago(9)), (ex(40, [12]), ago(1))]),
    ]
    out = build_progression_stall(batch, today=TODAY, timezone_name="UTC", per_exercise_limit=30)
    assert out["ranked_order"]["exposures"] == [3, 2] and out["ranked_order"]["days"] == [3, 2]
    assert out["insufficient_order"] == [1]
    assert [i["exercise_id"] for i in out["items"]] == [3, 2, 1]


def test_omitidos_ficam_listados_e_limitations_nao_vazia():
    batch = [_entry(1, "A", [(ex(40, [10]), ago(7)), (ex(40, [12]), ago(1))])]
    out = build_progression_stall(
        batch, today=TODAY, timezone_name="UTC", per_exercise_limit=30, omitted=[{"exercise_id": 7, "name": "Velho"}]
    )
    assert out["truncated"] and out["omitted"] == [{"exercise_id": 7, "name": "Velho"}] and out["limitations"]
    resp = ProgressionStallResponse.model_validate(out)
    assert resp.omitted[0].exercise_id == 7


def test_coverage_limited_usa_passagens_antes_do_merge():
    exposures = _passes((1, 100, "2026-11-01", [10], 40, None), (2, 101, "2026-11-10", [12], 40, None),
                        (3, 102, "2026-11-20", [12], 40, None), (4, 102, "2026-11-20", [12], 40, None))
    out = build_progression_stall([{"exercise_id": 1, "name": "X", "_exposures": exposures}],
                                  today=TODAY, timezone_name="UTC", per_exercise_limit=4)
    assert out["items"][0]["coverage"]["limited"]  # 4 passagens lidas = teto, mesmo com 3 apos o merge


class _Cursor:
    def __init__(self, script, log):
        self.script, self.log = script, log

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=()):
        self.log.append((sql, params))
        self.last = sql

    def fetchall(self):
        return self.script(self.last)


class _Conn:
    def __init__(self, script):
        self.script, self.log = script, []

    def cursor(self):
        return _Cursor(self.script, self.log)


def test_painel_le_em_blocos_por_exercicio_e_lista_os_que_nao_vieram(monkeypatch):
    from app.intelligence.dashboard import exposure_service as es

    monkeypatch.setattr(es, "load_convention_select_expr", lambda cursor: "'total'")
    monkeypatch.setattr(es, "load_fatigue_contexts", lambda *a, **k: None)
    monkeypatch.setattr(es, "STALL_EXERCISES_PER_QUERY", 2)
    monkeypatch.setattr(es, "MAX_STALL_EXERCISES", 4)
    listados = [{"canonical_exercise_id": i, "exercise_name": f"E{i}"} for i in (1, 2, 3, 4, 5)]

    def script(sql):
        if "GROUP BY" in sql:
            return listados
        return []  # os blocos nao trazem linhas: 1-4 viram omitidos tambem

    conn = _Conn(script)
    out = es.get_progression_stall(conn, user_id=1, today=TODAY, timezone_name="UTC")
    blocos = [(sql, p) for sql, p in conn.log if "cand.canonical_exercise_id IN (" in sql]
    assert len(blocos) == 2 and blocos[0][0].count("IN (%s, %s)") == 1
    assert blocos[0][1][4:6] == (1, 2) and blocos[1][1][4:6] == (3, 4)
    assert blocos[0][1][-1] == es.MAX_EXPOSURES * 2  # teto por exercicio x exercicios do bloco
    assert [o["exercise_id"] for o in out["omitted"]] == [5, 1, 2, 3, 4] and out["truncated"] and out["limitations"]


def _stub(monkeypatch, es):
    monkeypatch.setattr(es, "load_convention_select_expr", lambda cursor: "'total'")
    monkeypatch.setattr(es, "load_fatigue_contexts", lambda *a, **k: None)
    monkeypatch.setattr(es, "STALL_EXERCISES_PER_QUERY", 2)


def test_orcamento_de_tempo_estourado_manda_o_resto_para_omitted(monkeypatch):
    from app.intelligence.dashboard import exposure_service as es

    _stub(monkeypatch, es)
    # Relogio por consulta: so a 1a leitura de bloco passa do orcamento; independe do n. de chamadas a monotonic.
    conn_ref = {}
    monkeypatch.setattr(es.time, "monotonic", lambda: 100.0 if len(conn_ref["c"].log) > 1 else 0.0)
    listados = [{"canonical_exercise_id": i, "exercise_name": f"E{i}"} for i in (1, 2, 3, 4)]
    conn = conn_ref["c"] = _Conn(lambda sql: listados if "GROUP BY" in sql else [])
    out = es.get_progression_stall(conn, user_id=1, today=TODAY, timezone_name="UTC")
    assert len([1 for sql, _ in conn.log if "cand.canonical_exercise_id IN (" in sql]) == 1
    assert [o["exercise_id"] for o in out["omitted"]] == [1, 2, 3, 4] and out["truncated"]
    assert any("Tempo de leitura" in x for x in out["limitations"])


def test_bloco_que_falha_vai_para_omitted_e_o_laco_segue(monkeypatch):
    from app.intelligence.dashboard import exposure_service as es

    _stub(monkeypatch, es)
    listados = [{"canonical_exercise_id": i, "exercise_name": f"E{i}"} for i in (1, 2, 3, 4)]
    chamadas = []

    def script(sql):
        if "GROUP BY" in sql:
            return listados
        chamadas.append(1)
        if len(chamadas) == 1:
            raise RuntimeError("Response size is too large")
        return []

    out = es.get_progression_stall(_Conn(script), user_id=1, today=TODAY, timezone_name="UTC")
    assert len(chamadas) == 2  # o segundo bloco foi lido apos a falha do primeiro
    assert [o["exercise_id"] for o in out["omitted"]] == [1, 2, 3, 4]
    assert any("falhou" in x for x in out["limitations"])


def test_ancora_do_sql_existe_e_placeholders_batem_com_params():
    from app.intelligence.dashboard import exposure_service as es

    assert es._BATCH_SELECTION_SQL.count(es._STALL_ID_FILTER_ANCHOR) == 1
    # params do bloco: owner, goal, inicio, today, *ids, MAX_EXPOSURES, teto
    assert es._stall_chunk_sql("'total'", 3).count("%s") == 4 + 3 + 2
    monkey_sql = es._BATCH_SELECTION_SQL
    es._BATCH_SELECTION_SQL = monkey_sql.replace(es._STALL_ID_FILTER_ANCHOR, "")
    try:
        import pytest

        with pytest.raises(RuntimeError):
            es._stall_chunk_sql("'total'", 1)
    finally:
        es._BATCH_SELECTION_SQL = monkey_sql


def test_linhas_reais_do_bloco_saem_em_items_e_nao_em_omitted(monkeypatch):
    from app.intelligence.dashboard import exposure_service as es

    _stub(monkeypatch, es)
    listados = [{"canonical_exercise_id": 1, "exercise_name": "Supino"}]
    linhas = [
        {**r, "canonical_exercise_id": 1, "exercise_name": "Supino", "training_goal": "hypertrophy"}
        for r in _rows(1, 100, "2026-11-10", [10]) + _rows(2, 101, "2026-11-20", [12])
    ]
    conn = _Conn(lambda sql: listados if "GROUP BY" in sql else linhas)
    out = es.get_progression_stall(conn, user_id=1, today=TODAY, timezone_name="UTC")
    assert [i["exercise_id"] for i in out["items"]] == [1] and out["omitted"] == []
    assert out["items"][0]["status"] == c.STALL_WITH_PROGRESSION


def test_falha_da_listagem_propaga_e_nao_vira_omitted(monkeypatch):
    import pytest

    from app.intelligence.dashboard import exposure_service as es

    _stub(monkeypatch, es)

    def script(sql):
        raise RuntimeError("Aurora fora")

    with pytest.raises(RuntimeError, match="Aurora fora"):
        es.get_progression_stall(_Conn(script), user_id=1, today=TODAY, timezone_name="UTC")


def test_falha_da_fadiga_propaga_e_nao_vira_omitted(monkeypatch):
    import pytest

    from app.intelligence.dashboard import exposure_service as es

    _stub(monkeypatch, es)

    def boom(*a, **k):
        raise RuntimeError("fadiga fora")

    monkeypatch.setattr(es, "load_fatigue_contexts", boom)
    listados = [{"canonical_exercise_id": 1, "exercise_name": "Supino"}]
    with pytest.raises(RuntimeError, match="fadiga fora"):
        es.get_progression_stall(
            _Conn(lambda sql: listados if "GROUP BY" in sql else []), user_id=1, today=TODAY, timezone_name="UTC"
        )
