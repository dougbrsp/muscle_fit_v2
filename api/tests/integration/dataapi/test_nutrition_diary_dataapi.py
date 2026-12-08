"""Diário de refeições (L4, migrações 082/083) contra MySQL real, nos DOIS
backends (PyMySQL de dev e shim da RDS Data API de produção).

O que este arquivo prova (o SQL das rotas só tinha rodado contra o banco em
memória dos testes unitários):

- 082 e 083 aplicadas pelo schema da suíte convergem: `plan()` devolve 0
  statements lendo o `information_schema` REAL; as FKs são só
  `meals -> users` e `meal_items -> meals` (CASCADE de verdade);
- refeição com as linhas REAIS da TACO (seed da 081): os nutrientes gravados
  por item são os do motor (DECIMAL arredondado pela coluna), com o snapshot
  JSON e a hora (TIME) voltando certos; o iogurte sabor abacaxi (450, todo NULL
  na TACO) grava NULL, nunca 0, e o coco verde (591) deixa a energia do total
  incompleta (NULL ≠ 0). A inferência de macro ausente (óleos) saiu daqui: a
  migração 137 grava 0 nos óleos e sais, e ela fica nos testes unitários do
  `meal_math`;
- preview não grava; `GET /nutrition/days/{date}` materializa a meta de hoje e
  a segunda leitura não regrava; o dia que congelou SEM meta é gravado UMA vez
  (`INSERT ... ON DUPLICATE KEY UPDATE id = id`) com `target_backfilled`;
- água e fome (`nutrition_days`, upsert), a kcal do treino com a proveniência
  da coluna (`manual`) e a estimativa MET, a semana (7 dias) e a edição que
  reusa o snapshot; apagar a refeição leva os itens pela FK;
- IDOR: outro aluno recebe 403;
- o payload é idêntico nos dois backends.
"""

from __future__ import annotations

import datetime as _dt
import json
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import migrate as m
from app import nutrition_days, nutrition_meals, nutrition_plans  # noqa: F401 - use_backend troca o backend de módulos já importados
from app.body_measurements_schema import reset_body_measurements_table_cache
from app.domain.nutrition import daily_target as dt
from app.domain.nutrition import meal_math as mm
from app.nutrition_schema import reset_nutrition_tables_cache
from app.security import Identity, get_current_identity
from tests.support.dataapi_backend import BACKENDS, use_backend
from tests.support.relogio_usuario import hoje_do_usuario

HOJE = hoje_do_usuario()
MIGRACOES = ("082_meals.py", "083_nutrition_days.py")
TABELAS = ("meal_items", "meals", "nutrition_days", "nutrition_daily_targets", "nutrition_plans", "body_composition",
           "activities", "intervals_activities", "intervals_sync_runs")
USUARIOS = ("admin_diario", "aluno_diario", "outro_diario")
# Linhas da TACO 4ª ed. (seed da 081) pelo `source_id` (o id muda ao recarregar).
# 450 e 591 seguem todo NULL depois da 137 (que zera só óleos e sais); a 084 preenche 457 e 458, não eles.
TACO_ARROZ, TACO_IOGURTE_ABACAXI, TACO_COCO_VERDE = "3", "450", "591"


def _modulo(nome: str) -> dict:
    return m.load_python_migration(m.DEFAULT_MIGRATIONS_DIR / nome).__globals__


def _limpar(raw) -> None:
    with raw.cursor() as cur:
        cur.execute("SET FOREIGN_KEY_CHECKS = 0")
        for tabela in TABELAS:
            cur.execute(f"TRUNCATE TABLE {tabela}")
        cur.execute("SET FOREIGN_KEY_CHECKS = 1")
    raw.commit()


@pytest.fixture
def usuarios(raw, conceder_grupo):
    reset_nutrition_tables_cache()
    reset_body_measurements_table_cache()
    _limpar(raw)
    ids = {}
    with raw.cursor() as cur:
        cur.execute(f"DELETE FROM users WHERE username IN ({', '.join(['%s'] * len(USUARIOS))})", USUARIOS)
        cur.execute("INSERT INTO users (username, password_hash, role) VALUES ('admin_diario', 'x', 'admin')")
        ids["admin"] = cur.lastrowid
        conceder_grupo(cur, ids["admin"], "admin")
        for nome in USUARIOS[1:]:
            cur.execute(
                "INSERT INTO users (username, password_hash, role, sex, birth_date, height_cm, activity_level) "
                "VALUES (%s, 'x', 'regular', 'male', '1990-01-01', 180.0, 'moderate')",
                (nome,),
            )
            ids[nome.split("_")[0]] = cur.lastrowid
            conceder_grupo(cur, ids[nome.split("_")[0]], "regular")
    raw.commit()
    yield ids
    _limpar(raw)
    with raw.cursor() as cur:
        cur.execute(f"DELETE FROM users WHERE username IN ({', '.join(['%s'] * len(USUARIOS))})", USUARIOS)
    raw.commit()


def _taco(raw) -> dict[str, int]:
    with raw.cursor() as cur:
        cur.execute(
            "SELECT id, source_id FROM food_items WHERE source = 'taco' AND source_id IN (%s, %s, %s)",
            (TACO_ARROZ, TACO_IOGURTE_ABACAXI, TACO_COCO_VERDE),
        )
        return {linha["source_id"]: int(linha["id"]) for linha in cur.fetchall()}


def _client(user_id: int, role: str) -> TestClient:
    app = FastAPI()
    for modulo in (nutrition_plans, nutrition_meals, nutrition_days):
        app.include_router(modulo.router)
    app.dependency_overrides[get_current_identity] = lambda: Identity(user_id=user_id, role=role, source="session")
    return TestClient(app, raise_server_exceptions=False)


def _publicar_plano_desde(raw, admin: TestClient, aluno: int, inicio: _dt.date) -> None:
    plano = admin.post("/nutrition/plans", json={"user_id": aluno, "strategy": "maintenance"}).json()
    assert admin.post(f"/nutrition/plans/{plano['id']}/publish", json={"expected_current_id": None}).status_code == 200
    with raw.cursor() as cur:
        # Plano vigente desde antes (o motor decide a vigência pelo `effective_from`).
        cur.execute("UPDATE nutrition_plans SET effective_from = %s WHERE id = %s", (inicio, plano["id"]))
        cur.execute("DELETE FROM nutrition_daily_targets WHERE user_id = %s", (aluno,))
    raw.commit()


def _sem_volateis(valor):
    if isinstance(valor, dict):
        return {k: _sem_volateis(v) for k, v in valor.items()
                if k not in ("id", "user_id", "food_id", "plan_id", "created_at", "updated_at", "computed_at")}
    if isinstance(valor, list):
        return [_sem_volateis(v) for v in valor]
    return valor


def test_082_e_083_convergem_no_schema_real_com_as_fks_do_desenho(raw):
    for nome in MIGRACOES:
        assert _modulo(nome)["plan"](m.MigrationDB(raw)) == [], nome
    with raw.cursor() as cur:
        cur.execute(
            "SELECT TABLE_NAME, REFERENCED_TABLE_NAME, DELETE_RULE FROM information_schema.REFERENTIAL_CONSTRAINTS "
            "WHERE CONSTRAINT_SCHEMA = DATABASE() AND TABLE_NAME IN ('meals', 'meal_items', 'nutrition_days') "
            "ORDER BY TABLE_NAME"
        )
        fks = {(linha["TABLE_NAME"], linha["REFERENCED_TABLE_NAME"], linha["DELETE_RULE"]) for linha in cur.fetchall()}
    assert fks == {("meal_items", "meals", "CASCADE"), ("meals", "users", "CASCADE"), ("nutrition_days", "users", "CASCADE")}


def test_fluxo_do_diario_identico_nos_dois_backends(usuarios, raw, monkeypatch, fake_rds, mysql_schema):
    resultados = {}
    passado = HOJE - _dt.timedelta(days=5)
    for backend in BACKENDS:
        use_backend(backend, monkeypatch, fake_rds, mysql_schema)
        _limpar(raw)
        taco = _taco(raw)
        with raw.cursor() as cur:
            cur.execute(
                "INSERT INTO body_composition (user_id, local_date, weight_kg, source) VALUES (%s, %s, 80.0, 'manual')",
                (usuarios["aluno"], HOJE - _dt.timedelta(days=20)),
            )
            cur.execute(
                "INSERT INTO activities (user_id, local_date, name, session_status, duration_seconds, calories_kcal, "
                "calories_source) VALUES (%s, %s, 'Treino A', 'done', 3600, 410.00, 'manual')",
                (usuarios["aluno"], HOJE),
            )
        raw.commit()
        admin = _client(usuarios["admin"], "admin")
        aluno = _client(usuarios["aluno"], "regular")
        _publicar_plano_desde(raw, admin, usuarios["aluno"], HOJE - _dt.timedelta(days=10))

        corpo = {
            "local_date": HOJE.isoformat(), "meal_slot": "lunch", "eaten_at": "12:30",
            "items": [{"food_id": taco[TACO_ARROZ], "quantity": 150, "unit": "g"},
                      {"food_id": taco[TACO_IOGURTE_ABACAXI], "quantity": 100, "unit": "g"}],
        }
        preview = aluno.post("/nutrition/meals/preview", json=corpo)
        assert preview.status_code == 200, (backend, preview.text)
        with raw.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS n FROM meals")
            assert cur.fetchone()["n"] == 0, backend  # preview não grava

        criada = aluno.post("/nutrition/meals", json=corpo)
        assert criada.status_code == 201, (backend, criada.text)
        refeicao = criada.json()
        assert refeicao["eaten_at"] == "12:30"
        iogurte = refeicao["items"][1]
        assert iogurte["nutrients"]["protein_g"] is None and iogurte["nutrients"]["sodium_mg"] is None
        # Arroz conhece os 6 campos; o iogurte nenhum: o total marca os 6 como incompletos.
        assert set(refeicao["totals"]["incomplete_fields"]) == set(mm.NUTRIENT_FIELDS)
        with raw.cursor() as cur:
            cur.execute(
                "SELECT energy_kcal, protein_g, sodium_mg, amount, catalog_snapshot_json, limitations_json "
                "FROM meal_items WHERE meal_id = %s ORDER BY position",
                (refeicao["id"],),
            )
            itens = cur.fetchall()
        arroz_motor = mm.item_nutrition(
            mm.nutrients_from_values(json.loads(itens[0]["catalog_snapshot_json"])["food"]["per_100"]),
            mm.resolve_amount(150, "g", "g"),
        )
        assert itens[0]["energy_kcal"] == Decimal(str(round(arroz_motor.nutrients.energy_kcal, 2)))  # = motor
        assert itens[1]["protein_g"] is None and itens[1]["sodium_mg"] is None  # NULL, nunca 0
        assert "nutrient_unknown:protein_g" in json.loads(itens[1]["limitations_json"])

        # Coco verde (todo NULL): energia do total incompleta (soma do que se conhece + campo marcado); só com arroz não.
        so_arroz = aluno.post("/nutrition/meals/preview", json={**corpo, "items": corpo["items"][:1]}).json()
        assert "energy_kcal" not in so_arroz["totals"]["incomplete_fields"]
        com_coco = aluno.post("/nutrition/meals/preview", json={**corpo, "items": [
            *corpo["items"][:1], {"food_id": taco[TACO_COCO_VERDE], "quantity": 100, "unit": "g"}]}).json()
        assert "energy_kcal" in com_coco["totals"]["incomplete_fields"]

        primeiro = aluno.get(f"/nutrition/days/{HOJE.isoformat()}")
        assert primeiro.status_code == 200, (backend, primeiro.text)
        dia = primeiro.json()
        assert dia["target"]["local_date"] == HOJE.isoformat() and isinstance(dia["target"]["kcal"], float)
        assert dia["training"]["sessions"][0]["calories_source"] == "manual"
        # Lote F (D1): composição relida do `inputs_json.tdee` gravado (JSON_EXTRACT real) e sem Intervals nada de atividades.
        explicacao = dia["energy_detail"]
        assert explicacao["activities"] is None and explicacao["energy"] is None
        assert explicacao["breakdown"]["parts"], backend
        assert sum(p["kcal"] for p in explicacao["breakdown"]["parts"]) == pytest.approx(
            explicacao["breakdown"]["total_kcal"], abs=1.0)
        assert dia["training"]["comparison"]["reported"]["kcal"] == 410.0
        assert dia["training"]["comparison"]["estimated"]["kcal"] == pytest.approx(294.0)
        with raw.cursor() as cur:
            cur.execute("SELECT local_date, computed_at FROM nutrition_daily_targets ORDER BY local_date")
            antes = cur.fetchall()
        assert aluno.get(f"/nutrition/days/{HOJE.isoformat()}").json() == dia
        with raw.cursor() as cur:
            cur.execute("SELECT local_date, computed_at FROM nutrition_daily_targets ORDER BY local_date")
            assert cur.fetchall() == antes  # nada regravado na segunda leitura

        # Lote F (E1 + D1): atividade do Intervals no dia passado + duas execuções registradas do sync (a regra exata vale a
        # partir do dia da primeira; a segunda termina depois do fim do dia, com folga): o dia sai confirmado pelo registro.
        with raw.cursor() as cur:
            cur.execute(
                "INSERT INTO intervals_activities (user_id, external_id, activity_date, start_time, name, sport_type, "
                "moving_time_seconds, elapsed_time_seconds, calories_kcal, raw_json) "
                "VALUES (%s, 'lote-f-1', %s, %s, 'Corrida', 'Run', 1800, 1800, 300, CAST('{}' AS JSON))",
                (usuarios["aluno"], passado, _dt.datetime.combine(passado, _dt.time(7, 0))),
            )
            for fim in (_dt.datetime.combine(passado, _dt.time(12, 0)),
                        _dt.datetime.combine(passado + _dt.timedelta(days=2), _dt.time(12, 0))):
                cur.execute(
                    "INSERT INTO intervals_sync_runs (user_id, started_at, finished_at, window_start, window_end, status, "
                    "activities_count, source) VALUES (%s, %s, %s, %s, %s, 'ok', 1, 'scheduled')",
                    (usuarios["aluno"], fim - _dt.timedelta(minutes=1), fim, passado - _dt.timedelta(days=30), HOJE),
                )
        raw.commit()

        # Dia que congelou sem meta: gravado UMA vez, marcado pelo motor.
        retro = aluno.get(f"/nutrition/days/{passado.isoformat()}").json()
        atividades = retro["energy_detail"]["activities"]
        assert atividades["confirmed"] is True and atividades["confirmation_source"] == "sync_run", backend
        assert atividades["counted_activities"] == 1 and atividades["activities"][0]["kind"] != "strength"
        assert retro["energy_detail"]["breakdown"]["parts"], backend
        assert retro["target_action"] == "backfill" and retro["target"]["backfilled"] is True
        with raw.cursor() as cur:
            cur.execute(
                "SELECT computed_at, limitations_json, inputs_json FROM nutrition_daily_targets "
                "WHERE user_id = %s AND local_date = %s",
                (usuarios["aluno"], passado),
            )
            gravada = cur.fetchone()
        assert dt.LIMIT_TARGET_BACKFILLED in json.loads(gravada["limitations_json"])
        assert json.loads(gravada["inputs_json"])["materialization"]["kind"] == dt.BACKFILL_KIND
        de_novo = aluno.get(f"/nutrition/days/{passado.isoformat()}").json()
        assert de_novo["target_action"] == "read" and de_novo["target"]["kcal"] == retro["target"]["kcal"]

        # Anotação do dia.
        anotado = aluno.put(f"/nutrition/days/{HOJE.isoformat()}", json={"notes": "primeira"})
        assert anotado.status_code == 200 and anotado.json()["day_log"]["notes"] == "primeira"
        assert aluno.put(f"/nutrition/days/{HOJE.isoformat()}", json={"notes": "segunda"}).status_code == 200

        semana = aluno.get(f"/nutrition/weeks?start={HOJE.isoformat()}")
        assert semana.status_code == 200 and len(semana.json()["days"]) == 7, backend

        # Edição: o item mantido reusa o snapshot; apagar leva os itens (FK real).
        editada = aluno.put(f"/nutrition/meals/{refeicao['id']}", json={**corpo, "meal_slot": "dinner", "items": [
            {"id": refeicao["items"][0]["id"], "food_id": taco[TACO_ARROZ], "quantity": 300, "unit": "g"}]})
        assert editada.status_code == 200, (backend, editada.text)
        assert editada.json()["items"][0]["nutrients"]["energy_kcal"] == pytest.approx(
            2 * refeicao["items"][0]["nutrients"]["energy_kcal"], abs=0.02)

        intruso = _client(usuarios["outro"], "regular")
        assert intruso.delete(f"/nutrition/meals/{refeicao['id']}").status_code == 403
        assert intruso.get(f"/nutrition/days/{HOJE.isoformat()}?user_id={usuarios['aluno']}").status_code == 403

        final = aluno.get(f"/nutrition/days/{HOJE.isoformat()}").json()
        assert aluno.delete(f"/nutrition/meals/{refeicao['id']}").status_code == 200
        with raw.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS n FROM meal_items")
            assert cur.fetchone()["n"] == 0, backend

        resultados[backend] = _sem_volateis({"dia": final, "semana": semana.json(), "retro": retro})
    assert resultados["pymysql"] == resultados["data-api"]


def test_prioridade_do_dia_lida_pelo_alias_json_nos_dois_backends(usuarios, raw, monkeypatch, fake_rds, mysql_schema):
    """#272: `JSON_EXTRACT(inputs_json, '$.nutrition_priority')` devolve o código gravado pelo motor e a API entrega o
    rótulo/explicação oficiais; dia de ciclo com compensação: alto prioriza carboidrato, baixo prioriza gordura."""
    dias = {"0": "high", "1": "low", "2": "high", "3": "low", "4": "high", "5": "low", "6": "low"}
    esperado = {"high": "carb", "low": "fat"}
    for backend in BACKENDS:
        use_backend(backend, monkeypatch, fake_rds, mysql_schema)
        _limpar(raw)
        with raw.cursor() as cur:
            cur.execute(
                "INSERT INTO body_composition (user_id, local_date, weight_kg, source) VALUES (%s, %s, 80.0, 'manual')",
                (usuarios["aluno"], HOJE - _dt.timedelta(days=20)),
            )
        raw.commit()
        admin = _client(usuarios["admin"], "admin")
        aluno = _client(usuarios["aluno"], "regular")
        plano = admin.post("/nutrition/plans", json={
            "user_id": usuarios["aluno"], "strategy": "maintenance", "cycle_days": dias,
            "carb_cycle_policy": "fat_compensation",
        })
        assert plano.status_code in (200, 201), (backend, plano.text)
        assert admin.post(f"/nutrition/plans/{plano.json()['id']}/publish", json={"expected_current_id": None}).status_code == 200
        with raw.cursor() as cur:
            cur.execute("UPDATE nutrition_plans SET effective_from = %s WHERE id = %s",
                        (HOJE - _dt.timedelta(days=10), plano.json()["id"]))
            cur.execute("DELETE FROM nutrition_daily_targets WHERE user_id = %s", (usuarios["aluno"],))
        raw.commit()

        resposta = aluno.get(f"/nutrition/days/{HOJE.isoformat()}")
        assert resposta.status_code == 200, (backend, resposta.text)
        alvo = resposta.json()["target"]
        codigo = esperado[dias[str(HOJE.weekday())]]
        assert alvo["nutrition_priority"] == codigo, backend
        assert alvo["nutrition_priority_label"] == {"carb": "Priorizar carboidrato", "fat": "Priorizar gordura"}[codigo], backend
        assert alvo["nutrition_priority_explanation"], backend
        # Dia gravado ANTES da entrega (sem a chave no `inputs_json`): os três campos nulos, sem estourar.
        with raw.cursor() as cur:
            cur.execute(
                "UPDATE nutrition_daily_targets SET inputs_json = JSON_REMOVE(inputs_json, '$.nutrition_priority') "
                "WHERE user_id = %s AND local_date = %s", (usuarios["aluno"], HOJE))
        raw.commit()
        antigo = aluno.get(f"/nutrition/days/{HOJE.isoformat()}").json()["target"]
        assert antigo["nutrition_priority"] is None and antigo["nutrition_priority_label"] is None, backend
