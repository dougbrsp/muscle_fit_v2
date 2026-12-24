"""#643 E2a: a carga da divergência contra um MySQL real. O que só o banco prova: as leituras do serviço (planos,
entradas e histórico) rodam no schema migrado, a ingestão e a pesagem caem no dia certo, nenhuma meta é gravada e o
check-in grava o bloco."""

from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timedelta

import pytest

from app import nutrition_checkins as ck
from app import nutrition_expenditure_check as ec
from app.db import transaction
from app.domain.nutrition import expenditure_check as check_mod
from tests.support.muscle_groups_mapped import raw_connection

HOJE = date(2026, 3, 30)
DIAS = [HOJE - timedelta(days=i) for i in range(28, 0, -1)]


def _insert(cur, tabela: str, **valores) -> int:
    colunas = ", ".join(valores)
    marcas = ", ".join(["%s"] * len(valores))
    cur.execute(f"INSERT INTO {tabela} ({colunas}) VALUES ({marcas})", tuple(valores.values()))
    return cur.lastrowid


@pytest.fixture
def aluno(mysql_schema):
    with raw_connection(mysql_schema) as conn, conn.cursor() as cur:
        user_id = _insert(cur, "users", username=f"div-643-{uuid.uuid4().hex[:12]}", password_hash="x", role="regular",
                          sex="male", birth_date=date(1990, 1, 1), height_cm=180)
        _insert(cur, "nutrition_plans", user_id=user_id, status="published", strategy="maintenance", bmr_formula="auto",
                activity_level="moderate", training_kcal_mode="explicit_training", protein_g_per_kg=2,
                fat_kcal_share=0.25, engine_version="nutrition-v1", effective_from=DIAS[0],
                published_at=datetime(2026, 3, 1))
        for i, dia in enumerate(DIAS):  # oscila em torno de 80 kg e 2.000 kcal: sem variação a margem é zero
            _insert(cur, "body_composition", user_id=user_id, local_date=dia, weight_kg=(80, 80.2, 79.8)[i % 3],
                    body_fat_percent=20, source=f"t643-{user_id}")
            _insert(cur, "meals", user_id=user_id, local_date=dia, meal_slot="lunch", source="manual", item_count=1,
                    energy_kcal=(2000, 2100, 1900)[i % 3], carbohydrates_g=250, protein_g=100, total_fat_g=50,
                    engine_version="nutrition-v1")
    yield user_id
    with raw_connection(mysql_schema) as conn, conn.cursor() as cur:
        for tabela in ("nutrition_checkins", "nutrition_daily_targets", "meals", "body_composition", "nutrition_plans"):
            cur.execute(f"DELETE FROM {tabela} WHERE user_id = %s", (user_id,))
        cur.execute("DELETE FROM users WHERE id = %s", (user_id,))


def test_calcula_as_duas_janelas_sem_gravar_meta_e_o_checkin_grava_o_bloco(aluno):
    with transaction() as conn, conn.cursor() as cur:
        lido = ec.load_check(cur, aluno, HOJE, release_locks=conn.commit)  # commit no meio da carga, como na rota
        cur.execute("SELECT COUNT(*) AS n FROM nutrition_daily_targets WHERE user_id = %s", (aluno,))
        metas = cur.fetchone()["n"]
    assert lido.applicable and lido.check is not None and metas == 0
    janelas = lido.check.data()["windows"]
    for janela in janelas:
        assert janela["status"] != "insufficient_data", janela
        assert janela["implied_kcal"] == pytest.approx(2000, abs=150)

    with transaction() as conn:
        linha = ck.ensure_checkin(conn, aluno, HOJE)["row"]
    entradas = linha["inputs_json"]
    gravado = (json.loads(entradas) if isinstance(entradas, (str, bytes)) else entradas)["expenditure_check"]
    assert gravado["version"] == check_mod.EXPENDITURE_CHECK_VERSION and gravado["generated_on"] == HOJE.isoformat()
    assert gravado["windows"] == janelas
