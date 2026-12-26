"""#673: leitura da ficha do dia (`nutrition_planned_training.load_sheet_minutes`) contra MySQL real, nos DOIS backends
(PyMySQL de dev e shim da RDS Data API de produção): só ficha NÃO executada, do próprio usuário e do Modelo ativo, com os
minutos do slot de treino da ficha. Os unitários só cobrem a regra com cursor de memória."""

from __future__ import annotations

import datetime as _dt

from app import db
from app import nutrition_planned_training as planned
from app import template_assignments  # noqa: F401 - importado no topo (use_backend troca o backend de modulos ja importados)
from app import workout_plan_templates_engine  # noqa: F401 - importado no topo (use_backend troca o backend de modulos ja importados)
from tests.support.template_versions import versao_v1

INICIO = _dt.date(2026, 12, 24)
FIM = INICIO + _dt.timedelta(days=3)


def test_le_so_as_fichas_nao_executadas_do_usuario_e_do_modelo_ativo(raw, db_backend, monkeypatch):
    # Os slots não têm itens: o tempo do slot é fixo (`template_slots_of` importa a estimativa na chamada).
    monkeypatch.setattr("app.periodization.time_estimate.estimate_slot_time", lambda items: {"total_seconds": 3600})
    with raw.cursor() as cur:
        cur.execute("SET FOREIGN_KEY_CHECKS = 0")
        for tabela in ("workout_plans", "workout_plan_template_assignments", "users"):
            cur.execute(f"TRUNCATE TABLE {tabela}")
        cur.execute("SET FOREIGN_KEY_CHECKS = 1")
        ids = []
        for nome in ("aluno_673", "outro_673"):
            cur.execute("INSERT INTO users (username, password_hash, role) VALUES (%s, 'x', 'regular')", (nome,))
            ids.append(cur.lastrowid)
        aluno, outro = ids
        modelos = []
        for nome in ("Ativo 673", "Antigo 673"):
            cur.execute(
                "INSERT INTO workout_plan_templates (name, template_type, is_active, created_by_user_id) "
                "VALUES (%s, 'abc', 1, %s)",
                (nome, aluno),
            )
            modelos.append(cur.lastrowid)
        ativo, antigo = modelos
        versao = versao_v1(cur, ativo)
        cur.execute(
            "INSERT INTO workout_plan_template_slots (version_id, template_id, sequence, name, weekday, slot_type) "
            "VALUES (%s, %s, 2, 'B', 5, 'normal')",
            (versao, ativo),
        )
        cur.execute(
            "INSERT INTO workout_plan_template_slots (version_id, template_id, sequence, name, weekday, slot_type) "
            "VALUES (%s, %s, 3, 'Descanso', 6, 'descanso')",
            (versao, ativo),
        )
        cur.execute(
            "INSERT INTO workout_plan_template_assignments (template_id, user_id, assigned_by_user_id) VALUES (%s, %s, %s)",
            (ativo, aluno, aluno),
        )
        fichas = [
            (aluno, 0, "planned", ativo, 2),
            (aluno, 0, "planned", ativo, 3),  # descanso criado depois: não conta nem esconde o treino
            (aluno, 1, "done", ativo, 2),  # executada
            (aluno, 2, "planned", antigo, 2),  # outro Modelo
            (aluno, 2, "planned", None, None),  # sem Modelo
            (outro, 3, "planned", ativo, 2),  # outro usuário
        ]
        for user_id, dias, status, template_id, sequencia in fichas:
            cur.execute(
                "INSERT INTO workout_plans (user_id, plan_date, name, status, template_id, template_slot_sequence) "
                "VALUES (%s, %s, 'Ficha 673', %s, %s, %s)",
                (user_id, INICIO + _dt.timedelta(days=dias), status, template_id, sequencia),
            )
    raw.commit()

    modelo = planned.load_template_slots(aluno)
    assert modelo is not None and modelo.template_id == ativo, db_backend
    assert modelo.sheet_slots == [(2, True, 60.0), (3, False, 60.0)], db_backend
    with db.transaction() as conn:
        with conn.cursor() as cur:
            assert planned.load_sheet_minutes(cur, aluno, INICIO, FIM, modelo) == {INICIO: 60.0}, db_backend
