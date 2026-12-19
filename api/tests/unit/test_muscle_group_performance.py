"""Volume x Desempenho por grupo muscular em `/dashboard/progressao` (2026-10-02).

Cenario sintetico baseado em caso real (28 dias): o Modelo novo cortou as series por exercicio de
~3-4,5 para ~2 e a tonelagem caiu, enquanto o e1RM do mesmo exercicio subia.
A tela dizia "REGREDINDO" em 10 grupos. Agora volume e desempenho sao duas
leituras separadas e queda de volume nunca e "regredindo".

Datas fixas via `comparison_windows` - nenhum `date.today()`.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date

from app import analytics
from app.intelligence.dashboard.comparability import GROUP_MIN_COMPARABLE_WEIGHT
from app.intelligence.dashboard.metrics_registry import GROUP_E1RM_OUTLIER_CHANGE_PCT
from app.intelligence.muscle_group_performance import (
    LOW_ACTIVATION,
    NO_COMPARABLE_EXERCISE,
    OUTLIER_CHANGE,
    PERFORMANCE_BASIS,
    build_group_performance,
)
from app.intelligence.muscle_group_progression import (
    VOLUME_DOWN,
    VOLUME_STABLE,
    VOLUME_UP,
    build_group_progression,
    classify_change,
    comparison_windows,
)

QUAD = 4


def _e1rm_row(period, best, *, exercise_id=22, equipment_id=50, convention="total", group=QUAD, weight=1.0, name="Hack"):
    return {
        "period": period,
        "exercise_id": exercise_id,
        "exercise_name": name,
        "equipment_id": equipment_id,
        "load_convention": convention,
        "muscle_group_id": group,
        "stimulus_weight": weight,
        "best_e1rm_kg": best,
    }


def _tonnage_rows(current_avg, previous_avg, sessions=4, group=QUAD):
    return [
        {"period": "current", "muscle_group_id": group, "muscle_group_name": "Quadriceps",
         "tonnage_kg": current_avg * sessions, "sets_count": 2 * sessions, "sessions_count": sessions},
        {"period": "previous", "muscle_group_id": group, "muscle_group_name": "Quadriceps",
         "tonnage_kg": previous_avg * sessions, "sets_count": 4 * sessions, "sessions_count": sessions},
    ]


def _status_inputs(*specs, group=QUAD):
    """`specs`: `(exercise_id, status, stimulus_weight)` -> argumentos de
    `exercise_items`/`group_weights` de `build_group_performance`."""
    items = [{"exercise_id": ex, "status": status} for ex, status, _w in specs]
    weights = {group: {ex: weight for ex, _status, weight in specs}}
    return {"exercise_items": items, "group_weights": weights}


def test_volume_cai_e_status_vem_dos_exercicios():
    """O caso que motivou a mudanca de 2026-10-02: metade das series (tonelagem
    -40%), carga maior (e1RM 160 -> 180, +12,5%). Volume menor, nunca REGREDINDO.
    Desde 2026-11-01 o STATUS vem do dono (exercicio PROGRESSING); o e1RM e so informativo."""
    performance = build_group_performance(
        [_e1rm_row("previous", 160.0), _e1rm_row("current", 180.0)],
        **_status_inputs((22, "PROGRESSING", 1.0)),
    )
    (item,) = build_group_progression(_tonnage_rows(2400.0, 4000.0), None, performance)

    assert item["volume_status"] == VOLUME_DOWN
    assert item["change_pct"] == -40.0
    assert item["performance_status"] == "PROGREDINDO"
    assert item["performance_change_pct"] == 12.5
    assert item["performance_exercises_compared"] == 1
    assert item["progression_counts"]["progressing"] == 1
    (exercise,) = item["performance_exercises"]
    assert exercise["previous_e1rm_kg"] == 160.0 and exercise["current_e1rm_kg"] == 180.0
    # O campo deprecado `classification` saiu (#188): so `volume_status`.
    assert "classification" not in item


def test_e1rm_sobe_mas_o_dono_diz_estavel_o_status_segue_o_dono():
    """Nenhuma banda de e1RM gera status: +12,5% no e1RM, exercicio STABLE no dono."""
    performance = build_group_performance(
        [_e1rm_row("previous", 160.0), _e1rm_row("current", 180.0)],
        **_status_inputs((22, "STABLE", 1.0)),
    )
    assert performance[QUAD]["performance_status"] == "ESTAVEL"
    assert performance[QUAD]["performance_change_pct"] == 12.5


def test_sem_status_dos_exercicios_nao_ha_status():
    """Sem `exercise_items` o e1RM sozinho NAO classifica."""
    performance = build_group_performance([_e1rm_row("previous", 160.0), _e1rm_row("current", 200.0)])
    assert performance[QUAD]["performance_status"] == "DADOS_INSUFICIENTES"
    assert performance[QUAD]["performance_insufficient_reason"] == NO_COMPARABLE_EXERCISE
    assert performance[QUAD]["performance_change_pct"] == 25.0


def test_sem_exercicio_em_comum_nao_ha_leitura_de_e1rm():
    """Exercicio trocado entre as janelas: nao ha o que comparar no e1RM."""
    performance = build_group_performance(
        [_e1rm_row("previous", 160.0, exercise_id=22), _e1rm_row("current", 200.0, exercise_id=60)]
    )
    assert performance == {}
    (item,) = build_group_progression(_tonnage_rows(1000.0, 1000.0), None, performance)
    assert item["volume_status"] == VOLUME_STABLE
    assert item["performance_status"] == "DADOS_INSUFICIENTES"
    assert item["performance_change_pct"] is None
    assert item["performance_exercises"] == []


def test_troca_de_maquina_nao_compara():
    performance = build_group_performance(
        [_e1rm_row("previous", 160.0, equipment_id=50), _e1rm_row("current", 120.0, equipment_id=18)]
    )
    assert performance == {}


def test_assistido_e_peso_corporal_nao_tem_e1rm():
    rows = []
    for convention in ("assisted", "bodyweight"):
        rows += [_e1rm_row("previous", 50.0, convention=convention), _e1rm_row("current", 80.0, convention=convention)]
    assert build_group_performance(rows) == {}


def test_convencao_ausente_e_total_sao_a_mesma_chave():
    # Sem cadastro em `equipment_exercises` (None) = `total` (D12).
    performance = build_group_performance(
        [_e1rm_row("previous", 100.0, convention=None), _e1rm_row("current", 110.0, convention="total")]
    )
    assert performance[QUAD]["performance_change_pct"] == 10.0


def test_equipamento_ausente_so_compara_quando_todas_as_exposicoes_estao_sem():
    so_sem = build_group_performance(
        [_e1rm_row("previous", 100.0, equipment_id=None), _e1rm_row("current", 110.0, equipment_id=None)]
    )
    assert so_sem[QUAD]["performance_change_pct"] == 10.0

    misto = build_group_performance(
        [
            _e1rm_row("previous", 100.0, equipment_id=None),
            _e1rm_row("current", 110.0, equipment_id=None),
            _e1rm_row("current", 90.0, equipment_id=50),
        ]
    )
    assert misto == {}


def test_media_ponderada_do_e1rm_e_informativa():
    """Extensora (100% quadriceps) +4%, agachamento (50%) +10%:
    (4x1 + 10x0,5) / 1,5 = 6,0% - so a metrica informativa; o status e do dono."""
    rows = [
        _e1rm_row("previous", 100.0, exercise_id=20, name="Extensora"),
        _e1rm_row("current", 104.0, exercise_id=20, name="Extensora"),
        _e1rm_row("previous", 100.0, exercise_id=58, weight=0.5, name="Agachamento"),
        _e1rm_row("current", 110.0, exercise_id=58, weight=0.5, name="Agachamento"),
    ]
    group = build_group_performance(rows)[QUAD]
    assert group["performance_change_pct"] == 6.0
    assert [e["exercise_name"] for e in group["performance_exercises"]] == ["Extensora", "Agachamento"]


# ---------------------------------------------------------------------------
# Agregacao do status do grupo (dono: `comparability.aggregate_group_progression`)
# ---------------------------------------------------------------------------

DORSAL = 12
ADUTORES = 17


def test_constantes_documentadas():
    assert GROUP_E1RM_OUTLIER_CHANGE_PCT == 50.0
    assert GROUP_MIN_COMPARABLE_WEIGHT == 0.5


def test_agregacao_vence_o_balde_de_maior_peso():
    """Progredindo 1,0 contra regredindo 0,5 e estavel 0,25 -> PROGREDINDO."""
    group = build_group_performance(
        [],
        **_status_inputs((1, "PROGRESSING", 1.0), (2, "REGRESSING", 0.5), (3, "STABLE", 0.25)),
    )[QUAD]
    assert group["performance_status"] == "PROGREDINDO"
    assert group["progression_counts"]["comparable_total"] == 3
    assert group["performance_activation_sum"] == 1.75

    regride = build_group_performance(
        [], **_status_inputs((1, "PROGRESSING", 0.25), (2, "REGRESSING", 1.0))
    )[QUAD]
    assert regride["performance_status"] == "REGREDINDO"


def test_plato_conta_como_estavel_no_grupo_e_aparece_na_contagem():
    group = build_group_performance(
        [], **_status_inputs((1, "PLATEAU_SUSPECTED", 1.0), (2, "PROGRESSING", 0.5))
    )[QUAD]
    assert group["performance_status"] == "ESTAVEL"
    assert group["progression_counts"]["plateau_suspected"] == 1


def test_empate_no_topo_e_estavel():
    group = build_group_performance(
        [], **_status_inputs((1, "PROGRESSING", 0.5), (2, "REGRESSING", 0.5))
    )[QUAD]
    assert group["performance_status"] == "ESTAVEL"


def test_nao_comparavel_e_dados_insuficientes_ficam_fora_do_peso():
    group = build_group_performance(
        [],
        **_status_inputs((1, "NOT_COMPARABLE", 1.0), (2, "INSUFFICIENT_DATA", 1.0), (3, "REGRESSING", 0.6)),
    )[QUAD]
    assert group["performance_status"] == "REGREDINDO"
    assert group["performance_activation_sum"] == 0.6
    counts = group["progression_counts"]
    assert (counts["not_comparable"], counts["insufficient_data"], counts["comparable_total"]) == (1, 1, 1)

    nenhum = build_group_performance(
        [], **_status_inputs((1, "NOT_COMPARABLE", 1.0), (2, "INSUFFICIENT_DATA", 1.0))
    )[QUAD]
    assert nenhum["performance_status"] == "DADOS_INSUFICIENTES"
    assert nenhum["performance_insufficient_reason"] == NO_COMPARABLE_EXERCISE


def test_peso_comparavel_0_2_e_dados_insuficientes():
    """Adutores: um unico exercicio comparavel com 20% de ativacao."""
    group = build_group_performance(
        [], **_status_inputs((1, "PROGRESSING", 0.2), group=ADUTORES)
    )[ADUTORES]
    assert group["performance_status"] == "DADOS_INSUFICIENTES"
    assert group["performance_insufficient_reason"] == LOW_ACTIVATION
    assert group["performance_activation_sum"] == 0.2


def test_peso_comparavel_0_5_exato_classifica():
    """0,2 + 0,3 = 0,49999... em ponto flutuante: o limiar ainda classifica."""
    group = build_group_performance(
        [], **_status_inputs((1, "PROGRESSING", 0.2), (2, "PROGRESSING", 0.3), group=ADUTORES)
    )[ADUTORES]
    assert group["performance_activation_sum"] == 0.5
    assert group["performance_status"] == "PROGREDINDO"
    assert group["performance_insufficient_reason"] is None


def test_atipico_sai_so_da_media_informativa_nao_do_status():
    """Remada articulada 45 -> 100 kg (+122%): fora da media do e1RM (marcada
    para conferir), mas o STATUS do grupo continua sendo o do dono (aqui o
    exercicio e REGRESSING no dono, com peso maior)."""
    rows = [
        _e1rm_row("previous", 100.0, exercise_id=30, group=DORSAL, name="Puxada"),
        _e1rm_row("current", 106.0, exercise_id=30, group=DORSAL, name="Puxada"),
        _e1rm_row("previous", 45.0, exercise_id=31, group=DORSAL, name="Remada articulada"),
        _e1rm_row("current", 100.0, exercise_id=31, group=DORSAL, name="Remada articulada"),
    ]
    group = build_group_performance(
        rows, **_status_inputs((30, "PROGRESSING", 1.0), (31, "REGRESSING", 1.0), (32, "REGRESSING", 0.5), group=DORSAL)
    )[DORSAL]
    assert group["performance_change_pct"] == 6.0
    assert group["performance_status"] == "REGREDINDO"
    assert group["performance_exercises_compared"] == 1
    assert group["performance_exercises_excluded"] == 1
    usado, atipico = group["performance_exercises"]
    assert (usado["exercise_name"], usado["outlier"], usado["excluded_reason"]) == ("Puxada", False, None)
    assert (atipico["exercise_name"], atipico["outlier"], atipico["excluded_reason"]) == (
        "Remada articulada",
        True,
        OUTLIER_CHANGE,
    )
    assert atipico["change_pct"] == 122.2


def test_limite_do_atipico_e_estrito_nos_dois_sentidos():
    exato = build_group_performance([_e1rm_row("previous", 100.0), _e1rm_row("current", 150.0)])[QUAD]
    assert exato["performance_exercises_excluded"] == 0
    assert exato["performance_change_pct"] == 50.0

    queda = build_group_performance([_e1rm_row("previous", 100.0), _e1rm_row("current", 49.0)])[QUAD]
    assert queda["performance_exercises_excluded"] == 1
    assert queda["performance_change_pct"] is None


def test_todos_atipicos_sem_media_mas_status_do_dono():
    rows = [
        _e1rm_row("previous", 40.0, exercise_id=31, group=DORSAL, name="Remada articulada"),
        _e1rm_row("current", 100.0, exercise_id=31, group=DORSAL, name="Remada articulada"),
    ]
    group = build_group_performance(rows, **_status_inputs((31, "PROGRESSING", 1.0), group=DORSAL))[DORSAL]
    assert group["performance_change_pct"] is None
    assert group["performance_exercises_compared"] == 0
    assert group["performance_exercises_excluded"] == 1
    assert group["performance_status"] == "PROGREDINDO"
    assert all(e["outlier"] for e in group["performance_exercises"])

    # O merge no painel mantem a leitura (nao cai no `insufficient()` vazio).
    (item,) = build_group_progression(_tonnage_rows(1000.0, 1000.0, group=DORSAL), None, {DORSAL: group})
    assert item["performance_status"] == "PROGREDINDO"
    assert len(item["performance_exercises"]) == 1


def test_grupo_sem_leitura_explica_o_motivo():
    (item,) = build_group_progression(_tonnage_rows(1000.0, 1000.0), None, {})
    assert item["performance_insufficient_reason"] == NO_COMPARABLE_EXERCISE
    assert item["performance_exercises_excluded"] == 0
    assert item["progression_counts"]["comparable_total"] == 0


def test_volume_status_neutro():
    assert classify_change(4400, 4000, 4, 4)["volume_status"] == VOLUME_UP
    assert classify_change(4000, 4000, 4, 4)["volume_status"] == VOLUME_STABLE
    assert classify_change(3600, 4000, 4, 4)["volume_status"] == VOLUME_DOWN
    assert classify_change(0, 800, 0, 4)["volume_status"] == "DADOS_INSUFICIENTES"
    assert classify_change(500, 0, 2, 0)["volume_status"] == "NOVO"
    assert classify_change(0, 0, 0, 0)["volume_status"] == "SEM_DADOS"


# ---------------------------------------------------------------------------
# A consulta REAL num SQLite em memoria (mesma tecnica de
# test_muscle_group_progression.py): prova o que entra no e1RM.
# ---------------------------------------------------------------------------

_SCHEMA = """
CREATE TABLE activities (id INTEGER PRIMARY KEY, user_id INTEGER, local_date TEXT, deload_source TEXT,
                         started_at TEXT, ended_at TEXT, created_at TEXT);
CREATE TABLE workout_plan_exercises (id INTEGER PRIMARY KEY, mapping_id INTEGER);
CREATE TABLE exercise_progression_resets (id INTEGER PRIMARY KEY, user_id INTEGER, canonical_exercise_id INTEGER,
                                          reset_at TEXT);
CREATE TABLE exercises (id INTEGER PRIMARY KEY, activity_id INTEGER, mapping_id INTEGER,
                        original_name TEXT, equipment_id INTEGER, workout_plan_exercise_id INTEGER,
                        form_practice INTEGER NOT NULL DEFAULT 0);
CREATE TABLE exercise_sets (id INTEGER PRIMARY KEY, is_cluster INTEGER NOT NULL DEFAULT 0, exercise_id INTEGER, set_number INTEGER,
                            set_type TEXT, reps INTEGER, weight_kg REAL, rpe REAL,
                            measure TEXT NOT NULL DEFAULT 'reps', duration_seconds INTEGER,
                            reps_pending INTEGER NOT NULL DEFAULT 0);
CREATE TABLE exercise_legacy_id_map (old_exercise_id INTEGER, canonical_exercise_id INTEGER);
CREATE TABLE gym_equipment (id INTEGER PRIMARY KEY, gym_id INTEGER NOT NULL, mapping_id INTEGER NOT NULL,
                            equipment_id INTEGER NOT NULL, is_active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE equipment (id INTEGER PRIMARY KEY, name TEXT NOT NULL, equipment_type_id INTEGER,
                        is_active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE equipment_types (id INTEGER PRIMARY KEY, code TEXT NOT NULL, name TEXT NOT NULL);
CREATE TABLE equipment_exercises (equipment_id INTEGER, exercise_id INTEGER, load_convention TEXT,
                                  is_active INTEGER);
CREATE TABLE exercise_muscle_contributions (exercise_id INTEGER, muscle_group_id INTEGER,
                                            stimulus_weight REAL, is_active INTEGER);
CREATE TABLE muscle_groups (id INTEGER PRIMARY KEY, name TEXT);
"""


def _run_real_query(sets_by_session, windows, *, user_id=1, gym_equipment_id=7, form_practice_dates=()):
    """`sets_by_session`: {local_date: [(set_type, reps, weight_kg), ...]} -
    Hack squat (exercicio 22: 100% quadriceps, 50% gluteos) na maquina 50."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA)
    conn.execute("INSERT INTO equipment_types (id, code, name) VALUES (1, 'MACHINE', 'Maquina')")
    conn.execute("INSERT INTO equipment_types (id, code, name) VALUES (2, 'BARBELL', 'Barra')")
    conn.execute("INSERT INTO equipment (id, name, equipment_type_id) VALUES (50, 'Hack machine', 1)")
    conn.execute("INSERT INTO equipment (id, name, equipment_type_id) VALUES (18, 'Barra livre', 2)")
    # (id por academia, academia, mapping, equipamento canonico): 7 e 9 = a mesma
    # maquina 50 nas academias 1 e 2; 8 e 10 = a mesma barra 18 nas academias 1 e 2.
    for row in ((7, 1, 22, 50), (8, 1, 22, 18), (9, 2, 22, 50), (10, 2, 22, 18)):
        conn.execute("INSERT INTO gym_equipment (id, gym_id, mapping_id, equipment_id) VALUES (?, ?, ?, ?)", row)
    conn.execute("INSERT INTO equipment_exercises VALUES (50, 22, 'total', 1)")
    conn.execute("INSERT INTO exercise_muscle_contributions VALUES (22, 4, 1.0, 1)")
    conn.execute("INSERT INTO exercise_muscle_contributions VALUES (22, 9, 0.5, 1)")
    set_id = 0
    for activity_id, (local_date, sets) in enumerate(sorted(sets_by_session.items()), start=1):
        equipment = gym_equipment_id(local_date) if callable(gym_equipment_id) else gym_equipment_id
        conn.execute("INSERT INTO activities (id, user_id, local_date) VALUES (?, ?, ?)", (activity_id, user_id, local_date.isoformat()))
        conn.execute(
            "INSERT INTO exercises (id, activity_id, mapping_id, original_name, equipment_id, form_practice) "
            "VALUES (?, ?, 22, 'Hack squat', ?, ?)",
            (activity_id, activity_id, equipment, 1 if local_date in form_practice_dates else 0),
        )
        for number, serie in enumerate(sets, start=1):
            # (set_type, reps, weight) ou (set_type, reps, weight, rpe). Sem RPE
            # explicito vale RPE 10 (RIR 0): o Epley+RIR fica igual ao Epley.
            set_type, reps, weight = serie[:3]
            rpe = serie[3] if len(serie) > 3 else 10.0
            # 5º elemento: reps_pending (Modo Intensivo, 092).
            pending = serie[4] if len(serie) > 4 else 0
            set_id += 1
            conn.execute(
                "INSERT INTO exercise_sets (id, exercise_id, set_number, set_type, reps, weight_kg, rpe, reps_pending) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (set_id, activity_id, number, set_type, reps, weight, rpe, pending),
            )

    def fake_fetch_all(sql, params=None):
        sqlite_params = tuple(p.isoformat() if isinstance(p, date) else p for p in (params or ()))
        return [dict(r) for r in conn.execute(re.sub(r"%s", "?", sql), sqlite_params).fetchall()]

    original = analytics._fetch_all
    analytics._fetch_all = fake_fetch_all
    try:
        return analytics._fetch_group_e1rm_rows(user_id, windows, "eqex.load_convention")
    finally:
        analytics._fetch_all = original
        conn.close()


def test_query_real_epley_so_series_de_trabalho():
    """Melhor e1RM = Epley da melhor serie de TRABALHO. Aquecimento, ajuste,
    mini-blocos de rest-pause, drop e backoff ficam de fora (um mini-bloco de
    5 reps na carga da serie nao mede forca maxima)."""
    windows = comparison_windows(date(2026, 10, 2), 7)
    previous = [("working", 10, 120.0)] * 3  # Epley 160
    current = [
        ("warmup", 15, 140.0),  # Epley 210: ficaria acima, mas e aquecimento
        ("feeler", 8, 150.0),
        ("working", 8, 150.0),  # Epley 190
        ("rest_pause", 5, 150.0),
        ("drop_set", 20, 160.0),
        ("backoff", 15, 150.0),
        ("working", 0, 200.0),  # sem reps: nao entra
    ]
    rows = _run_real_query({date(2026, 9, 22): previous, date(2026, 9, 29): current}, windows)
    by_key = {(r["period"], r["muscle_group_id"]): r for r in rows}
    assert by_key[("previous", 4)]["best_e1rm_kg"] == 160.0
    assert by_key[("current", 4)]["best_e1rm_kg"] == 190.0
    assert by_key[("current", 9)]["stimulus_weight"] == 0.5
    assert {r["load_convention"] for r in rows} == {"total"}
    assert {r["equipment_id"] for r in rows} == {50}  # equipamento canonico, nao o id da academia

    performance = build_group_performance(rows)
    assert performance[4]["performance_change_pct"] == 18.8
    assert performance[9]["performance_change_pct"] == 18.8


def test_query_real_aprimoramento_de_tecnica_fica_fora_do_e1rm():
    """#196 (ADR 0017): a execucao marcada, mesmo com e1RM maior, nao entra; sem a marca entra."""
    windows = comparison_windows(date(2026, 10, 2), 7)
    sessoes = {date(2026, 9, 22): [("working", 10, 120.0)], date(2026, 9, 29): [("working", 10, 200.0)]}
    marcada = _run_real_query(sessoes, windows, form_practice_dates={date(2026, 9, 29)})
    assert {r["period"] for r in marcada} == {"previous"}
    normal = _run_real_query(sessoes, windows)
    assert {r["period"] for r in normal} == {"previous", "current"}


def test_query_real_troca_de_maquina_vira_dados_insuficientes():
    windows = comparison_windows(date(2026, 10, 2), 7)
    rows = _run_real_query(
        {date(2026, 9, 22): [("working", 10, 120.0)], date(2026, 9, 29): [("working", 10, 80.0)]},
        windows,
        gym_equipment_id=lambda d: 7 if d < date(2026, 9, 26) else 8,
    )
    assert {r["equipment_id"] for r in rows} == {50, 18}
    assert build_group_performance(rows) == {}


def test_query_sem_null_no_group_by_antes_da_045():
    captured = {}

    def fake_fetch_all(sql, params=None):
        captured["sql"], captured["params"] = sql, params
        return []

    windows = comparison_windows(date(2026, 9, 30), 28)
    original = analytics._fetch_all
    analytics._fetch_all = fake_fetch_all
    try:
        analytics._fetch_group_e1rm_rows(7, windows, "NULL")
    finally:
        analytics._fetch_all = original
    janela = (7, date(2026, 8, 6), date(2026, 9, 30))
    assert captured["params"] == (date(2026, 9, 3), *janela, *janela)
    assert "NULL AS load_convention" in captured["sql"]
    group_by = captured["sql"].split("GROUP BY", 1)[1].split("UNION ALL", 1)[0]
    assert "NULL" not in group_by
    assert "CURDATE" not in captured["sql"]
    # M76 Lote 3a: a formula nao mora mais no SQL - so colunas cruas.
    assert "/ 30" not in captured["sql"] and "10 - es.rpe" not in captured["sql"]


def test_endpoint_devolve_as_duas_dimensoes(monkeypatch):
    windows_today = date(2026, 10, 2)
    monkeypatch.setattr(analytics, "_user_today", lambda user_id: windows_today)
    monkeypatch.setattr(analytics, "_group_phases", lambda user_id, *_: {})
    # M58: a rota detecta a convencao UMA vez e passa as duas leituras.
    monkeypatch.setattr(analytics, "_load_convention_expr", lambda: "eqex.load_convention")
    monkeypatch.setattr(
        analytics,
        "_fetch_group_tonnage_rows",
        lambda user_id, windows, lc=None: _tonnage_rows(2400.0, 4000.0) if lc == "eqex.load_convention" else [],
    )
    monkeypatch.setattr(
        analytics,
        "_fetch_group_e1rm_rows",
        lambda user_id, windows, lc=None: [_e1rm_row("previous", 160.0), _e1rm_row("current", 180.0)]
        if lc == "eqex.load_convention"
        else [],
    )

    monkeypatch.setattr(
        analytics, "_exercise_progression_items", lambda user_id, windows, goal, tz=None: ([{"exercise_id": 22, "status": "PROGRESSING"}], False)
    )
    monkeypatch.setattr(analytics, "_fetch_exercise_group_weights", lambda user_id, windows: {QUAD: {22: 1.0}})

    class _Identity:
        user_id = 1

    payload = analytics.dashboard_progression_by_muscle_group(
        days=28, date_from=None, date_to=None, window=None, goal="hypertrophy", identity=_Identity()
    )
    assert payload["exercise_progression"]["counts"]["progressing"] == 1
    assert payload["exercise_progression"]["window_days"] == 28
    assert payload["performance_basis"] == PERFORMANCE_BASIS
    assert payload["stable_band_pct"] == 5.0
    (item,) = payload["items"]
    assert (item["volume_status"], item["performance_status"]) == (VOLUME_DOWN, "PROGREDINDO")


# ---------------------------------------------------------------------------
# 2026-10-06 (decisao do usuario, meio-termo): Epley+RIR quando ha RPE,
# RIR 0 sem RPE (series sem RPE continuam contando) e teto de 12 reps.
# ---------------------------------------------------------------------------


def test_query_real_paridade_com_estimated_1rm_com_e_sem_rpe():
    from app.intelligence.muscle_recovery_service import MuscleRecoveryService

    windows = comparison_windows(date(2026, 10, 2), 7)
    rows = _run_real_query(
        {
            date(2026, 9, 22): [("working", 10, 100.0, 8.0)],  # com RPE: RIR 2
            date(2026, 9, 29): [("working", 8, 110.0, None)],  # sem RPE: RIR 0
        },
        windows,
    )
    by_key = {(r["period"], r["muscle_group_id"]): r for r in rows}
    # com RPE: identico a `estimated_1rm`
    assert round(by_key[("previous", 4)]["best_e1rm_kg"], 6) == round(
        MuscleRecoveryService.estimated_1rm(100.0, 10, 8.0), 6
    )
    # sem RPE: RIR 0 = `estimated_1rm` com RPE 10 (Epley puro)
    assert round(by_key[("current", 4)]["best_e1rm_kg"], 6) == round(
        MuscleRecoveryService.estimated_1rm(110.0, 8, 10.0), 6
    )


def test_query_real_serie_sem_rpe_conta_e_acima_de_12_reps_nao():
    windows = comparison_windows(date(2026, 10, 2), 7)
    rows = _run_real_query(
        {
            date(2026, 9, 22): [("working", 10, 100.0, 10.0)],
            date(2026, 9, 29): [
                ("working", 15, 150.0, 10.0),  # Epley 225, mas 15 reps: nao confiavel
                ("working", 10, 120.0, None),  # sem RPE: RIR 0 -> 160, conta
                ("working", 12, 100.0, 10.0),  # 140
            ],
        },
        windows,
    )
    by_key = {(r["period"], r["muscle_group_id"]): r for r in rows}
    assert by_key[("current", 4)]["best_e1rm_kg"] == 160.0


def test_query_real_sem_serie_ate_12_reps_na_janela_nao_compara():
    windows = comparison_windows(date(2026, 10, 2), 7)
    rows = _run_real_query(
        {
            date(2026, 9, 22): [("working", 10, 100.0, 10.0)],
            date(2026, 9, 29): [("working", 15, 120.0, 9.0), ("working", 13, 120.0, None)],
        },
        windows,
    )
    assert {r["period"] for r in rows} == {"previous"}
    assert build_group_performance(rows) == {}


# ---------------------------------------------------------------------------
# M76 Lote 3a: e1RM calculado em Python pelo dono (`domain/e1rm`), politica
# RIR_ZERO; o SQL so traz colunas cruas, em UMA consulta.
# ---------------------------------------------------------------------------


def test_query_real_usa_o_dono_com_rir_zero():
    from app.domain.e1rm import MissingRpePolicy, reliable_e1rm

    windows = comparison_windows(date(2026, 10, 2), 7)
    rows = _run_real_query(
        {
            date(2026, 9, 22): [("working", 10, 100.0, 8.0), ("working", 10, 100.0, 9.0)],
            date(2026, 9, 29): [("working", 8, 110.0, None), ("working", 12, 100.0, 10.0)],
        },
        windows,
    )
    by_key = {(r["period"], r["muscle_group_id"]): r for r in rows}
    assert by_key[("previous", 4)]["best_e1rm_kg"] == reliable_e1rm(100.0, 10, 8.0)
    assert by_key[("current", 4)]["best_e1rm_kg"] == max(
        reliable_e1rm(110.0, 8, None, missing_rpe=MissingRpePolicy.RIR_ZERO), reliable_e1rm(100.0, 12, 10.0)
    )
    # uma linha por (janela, grupo): os grupos vem da parte `contribution`
    assert sorted((r["period"], r["muscle_group_id"], r["stimulus_weight"]) for r in rows) == [
        ("current", 4, 1.0),
        ("current", 9, 0.5),
        ("previous", 4, 1.0),
        ("previous", 9, 0.5),
    ]


def test_uma_consulta_so():
    chamadas = []

    def fake_fetch_all(sql, params=None):
        chamadas.append(sql)
        return []

    original = analytics._fetch_all
    analytics._fetch_all = fake_fetch_all
    try:
        assert analytics._fetch_group_e1rm_rows(7, comparison_windows(date(2026, 9, 30), 28), "NULL") == []
    finally:
        analytics._fetch_all = original
    assert len(chamadas) == 1


def test_query_real_serie_pendente_nao_entra_no_e1rm():
    """Modo Intensivo (092): série com reps pendentes (reps NULL) não vira
    e1RM até a confirmação - aqui com reps preenchidas de propósito, para
    provar que quem exclui é o predicado `reps_pending` (não o `reps > 0`)."""
    windows = comparison_windows(date(2026, 10, 2), 7)
    base = {
        date(2026, 9, 22): [("working", 10, 100.0, 8.0)],
        date(2026, 9, 29): [("working", 10, 100.0, 8.0)],
    }
    com_pendente = {
        date(2026, 9, 22): [("working", 10, 100.0, 8.0)],
        date(2026, 9, 29): [("working", 10, 100.0, 8.0), ("working", 10, 200.0, None, 1)],
    }
    assert _run_real_query(com_pendente, windows) == _run_real_query(base, windows)


def test_query_real_mesma_maquina_em_duas_academias_nao_pareia():
    """Maquina (tipo MACHINE): a academia entra na chave do dono; a mesma
    maquina 50 na academia 1 (anterior) e na 2 (atual) nao se compara."""
    windows = comparison_windows(date(2026, 10, 2), 7)
    sessions = {date(2026, 9, 22): [("working", 10, 120.0)], date(2026, 9, 29): [("working", 8, 150.0)]}
    rows = _run_real_query(sessions, windows, gym_equipment_id=lambda d: 7 if d == date(2026, 9, 22) else 9)
    assert {(r["period"], r["gym_id"], r["equipment_type_code"]) for r in rows} == {
        ("previous", 1, "MACHINE"),
        ("current", 2, "MACHINE"),
    }
    assert build_group_performance(rows) == {}


def test_query_real_peso_livre_em_duas_academias_pareia():
    """Peso livre (BARBELL): a academia nao entra na chave; a mesma barra 18
    nas academias 1 e 2 se compara (Epley 160 -> 190 = +18,8%)."""
    windows = comparison_windows(date(2026, 10, 2), 7)
    sessions = {date(2026, 9, 22): [("working", 10, 120.0)], date(2026, 9, 29): [("working", 8, 150.0)]}
    rows = _run_real_query(sessions, windows, gym_equipment_id=lambda d: 8 if d == date(2026, 9, 22) else 10)
    assert {r["gym_id"] for r in rows} == {1, 2}
    performance = build_group_performance(rows)
    assert performance[4]["performance_change_pct"] == 18.8
    [item] = performance[4]["performance_exercises"]
    assert item["equipment_id"] == 18
    assert "gym_id" not in item and "muscle_group_id" not in item
