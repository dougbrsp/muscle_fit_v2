"""Testes de scripts/prod_to_dev.py (cópia de produção -> DEV), sem AWS e sem banco.

O script fica fora de `api/` (não é importado pelo app nem entra em imagem);
aqui ele é carregado pelo caminho para rodar no job `backend unit` do CI.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "prod_to_dev.py"
_spec = importlib.util.spec_from_file_location("prod_to_dev", _SCRIPT)
p2d = importlib.util.module_from_spec(_spec)
sys.modules["prod_to_dev"] = p2d
_spec.loader.exec_module(p2d)

UID = 1
OTHER = 2


# ---------------------------------------------------------------------------
# Dublês
# ---------------------------------------------------------------------------


def _table(name, cols, pk=("id",), nullable=(), generated=(), unique=()):
    return p2d.TableSchema(
        name,
        [p2d.Column(c, c in nullable, c in generated) for c in cols],
        list(pk),
        list(unique),
    )


def _schema():
    t = [
        _table("users", ["id", "username", "password_hash", "full_name", "email", "role", "is_active",
                         "intervals_api_key_encrypted", "failed_login_attempts", "locked_until"],
               nullable=("full_name", "email", "intervals_api_key_encrypted", "locked_until")),
        _table("gyms", ["id", "owner_user_id", "name"], nullable=("owner_user_id",)),
        _table("training_types", ["id", "name", "created_by_user_id"]),
        _table("activities", ["id", "user_id", "gym_id", "import_id", "workout_plan_id"],
               nullable=("gym_id", "import_id", "workout_plan_id")),
        _table("exercises", ["id", "activity_id", "name"]),
        _table("exercise_sets", ["id", "exercise_id", "reps"]),
        _table("imports", ["id", "payload_hash"]),
        _table("devices", ["id", "user_id", "token_hash"]),
        _table("user_sessions", ["id", "user_id", "token_hash"]),
        _table("workout_plans", ["id", "user_id", "template_id"], nullable=("template_id",)),
        _table("workout_plan_template_assignments",
               ["id", "template_id", "user_id", "assigned_by_user_id", "unassigned_by_user_id", "active_user_id"],
               nullable=("unassigned_by_user_id", "active_user_id"), generated=("active_user_id",)),
        _table("workout_plan_templates", ["id", "name", "created_by_user_id", "generation_log_id"],
               nullable=("generation_log_id",)),
        _table("workout_plan_template_slots", ["id", "template_id", "name"]),
        _table("schema_migration_files", ["filename", "checksum"], pk=("filename",)),
    ]
    fks = [
        ("gyms", "owner_user_id", "users", "id"),
        ("training_types", "created_by_user_id", "users", "id"),
        ("activities", "user_id", "users", "id"),
        ("activities", "gym_id", "gyms", "id"),
        ("activities", "import_id", "imports", "id"),
        ("activities", "workout_plan_id", "workout_plans", "id"),
        ("exercises", "activity_id", "activities", "id"),
        ("exercise_sets", "exercise_id", "exercises", "id"),
        ("workout_plans", "user_id", "users", "id"),
        ("workout_plans", "template_id", "workout_plan_templates", "id"),
        ("workout_plan_template_assignments", "template_id", "workout_plan_templates", "id"),
        ("workout_plan_template_assignments", "user_id", "users", "id"),
        ("workout_plan_template_assignments", "assigned_by_user_id", "users", "id"),
        ("workout_plan_templates", "created_by_user_id", "users", "id"),
        ("workout_plan_template_slots", "template_id", "workout_plan_templates", "id"),
    ]
    return p2d.Schema({x.name: x for x in t}, fks)


def _prod_data():
    return {
        "users": [
            {"id": UID, "username": "dono", "password_hash": "$2b$12$dono", "full_name": "Dono", "email": "dono@x",
             "role": "admin", "is_active": 1, "intervals_api_key_encrypted": "cifrado", "failed_login_attempts": 3,
             "locked_until": "2026-10-07 10:00:00"},
            {"id": OTHER, "username": "terceiro", "password_hash": "$2b$12$terceiro", "full_name": "Terceiro",
             "email": "terceiro@x", "role": "regular", "is_active": 1, "intervals_api_key_encrypted": None,
             "failed_login_attempts": 0, "locked_until": None},
        ],
        "gyms": [{"id": 10, "owner_user_id": OTHER, "name": "Academia"}, {"id": 11, "owner_user_id": UID, "name": "Minha"}],
        "training_types": [{"id": 5, "name": "Hipertrofia", "created_by_user_id": OTHER}],
        "imports": [{"id": 70, "payload_hash": "a"}, {"id": 71, "payload_hash": "b"}],
        "activities": [
            {"id": 100, "user_id": UID, "gym_id": 10, "import_id": 70, "workout_plan_id": 300},
            {"id": 101, "user_id": OTHER, "gym_id": 10, "import_id": 71, "workout_plan_id": 301},
        ],
        "exercises": [{"id": 200, "activity_id": 100, "name": "Supino"}, {"id": 201, "activity_id": 101, "name": "Remada"}],
        "exercise_sets": [{"id": 900, "exercise_id": 200, "reps": 10}, {"id": 901, "exercise_id": 201, "reps": 8}],
        "devices": [{"id": 1, "user_id": UID, "token_hash": "f" * 64}, {"id": 2, "user_id": OTHER, "token_hash": "e" * 64}],
        "user_sessions": [{"id": 1, "user_id": UID, "token_hash": "s" * 64}],
        "workout_plans": [{"id": 300, "user_id": UID, "template_id": 400}, {"id": 301, "user_id": OTHER, "template_id": 402}],
        "workout_plan_template_assignments": [
            {"id": 1, "template_id": 400, "user_id": UID, "assigned_by_user_id": OTHER, "unassigned_by_user_id": OTHER},
            {"id": 2, "template_id": 402, "user_id": OTHER, "assigned_by_user_id": UID, "unassigned_by_user_id": None},
        ],
        "workout_plan_templates": [
            {"id": 400, "name": "Modelo do admin atribuído", "created_by_user_id": OTHER, "generation_log_id": 77},
            {"id": 401, "name": "Modelo criado pelo dono", "created_by_user_id": UID, "generation_log_id": None},
            {"id": 402, "name": "Modelo de terceiro", "created_by_user_id": OTHER, "generation_log_id": None},
        ],
        "workout_plan_template_slots": [
            {"id": 1, "template_id": 400, "name": "A"},
            {"id": 2, "template_id": 401, "name": "B"},
            {"id": 3, "template_id": 402, "name": "C"},
        ],
    }


class FakeReader:
    """Mesma interface de `DataApiReader.fetch`, sobre tabelas em memória."""

    def __init__(self, data):
        self.data = data
        self.calls = []

    def fetch(self, table, column=None, values=None, *, include_null=False):
        self.calls.append((table.name, column))
        rows = self.data.get(table.name, [])
        if column is not None:
            wanted = set(values or [])
            rows = [r for r in rows if r.get(column) in wanted or (include_null and r.get(column) is None)]
        cols = table.insertable_columns
        return [{c: r.get(c) for c in cols} for r in rows]


def _prepared():
    schema = _schema()
    return schema, *p2d.prepare(FakeReader(_prod_data()), schema, UID)


# ---------------------------------------------------------------------------
# Classificação
# ---------------------------------------------------------------------------


def test_tabela_de_producao_sem_classificacao_aborta():
    with pytest.raises(p2d.AbortError, match="tabela_nova"):
        p2d.check_classification(["users", "activities", "tabela_nova"])


def test_nenhuma_tabela_classificada_duas_vezes():
    kinds = p2d.classified_tables()
    assert kinds["users"] == "user"
    assert kinds["user_sessions"] == "excluded"
    assert kinds["schema_migration_files"] == "untouched"


_CLASSIFICACAO_ESPERADA = {
    # 20 tabelas de produção que estavam sem classificação (migrações 073 a 110)
    "activity_energy_corrections": "user",
    "ai_usage_log": "excluded",
    "deload_periods": "user",
    "exercise_card_references": "global",
    "food_items": "mixed",
    "food_portions": "mixed",
    "intervals_athlete_hr_zones": "user",
    "meal_items": "user_child",
    "meals": "user",
    "muscle_volume_class_mode_ranges": "global",
    "muscle_volume_class_weekly_targets": "global",
    "next_set_load_rule_sets": "global",
    "nutrition_checkin_settings": "user",
    "nutrition_checkins": "user",
    "nutrition_daily_targets": "user",
    "nutrition_day_closures": "user",
    "nutrition_days": "user",
    "nutrition_plans": "user",
    "user_equipment_load_ceilings": "user",
    "user_favorite_foods": "user",
    # RBAC da migração 111 (PR #120), ainda ausente em produção
    "access_groups": "global",
    "access_group_grants": "global",
    "user_access_groups": "user",
    "trainer_students": "excluded",
    "access_audit_log": "excluded",
    # #421 (migração 134): reinício da progressão, dado do usuário
    "exercise_progression_resets": "user",
    # #606 (migração 147): dispensa da previsão do cardio do NEAT, dado do usuário
    "nutrition_cardio_forecast_dismissals": "user",
}


@pytest.mark.parametrize("table, kind", sorted(_CLASSIFICACAO_ESPERADA.items()))
def test_tabelas_novas_em_exatamente_uma_categoria(table, kind):
    assert p2d.classified_tables()[table] == kind  # classified_tables aborta se houver duplicidade


_CREATE_TABLE = re.compile(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?`?(\{?\w+\}?)`?\s*\(", re.IGNORECASE)


# Criadas por uma migração e removidas por outra (não existem em produção, nem no DEV migrado).
_REMOVIDAS_POR_MIGRACAO = frozenset({"user_equipment_preferences"})  # 034 cria, 035 a substitui


def _tabelas_criadas_pelas_migracoes():
    """Nomes em `CREATE TABLE <nome>|{CONSTANTE} (` das migrações; `{CONSTANTE}` é resolvida
    pela atribuição `CONSTANTE = "nome"` do mesmo arquivo. Nome que não resolve vira erro."""
    criadas, nao_resolvidas = set(), []
    for path in sorted(p2d.MIGRATIONS_DIR.iterdir()):
        if not re.match(r"^\d{3}_.+\.(sql|py)$", path.name):
            continue
        text = path.read_text(encoding="utf-8")
        consts = dict(re.findall(r'^(\w+)\s*=\s*"(\w+)"', text, re.MULTILINE))
        for name in _CREATE_TABLE.findall(text):
            if name.startswith("{"):
                resolved = consts.get(name[1:-1])
                if resolved is None:
                    nao_resolvidas.append(f"{path.name}: {name}")
                    continue
                name = resolved
            criadas.add(name)
    return criadas, nao_resolvidas


def test_toda_tabela_criada_pelas_migracoes_esta_classificada():
    """Guarda: migração nova que cria tabela sem classificá-la aqui quebra o CI, em vez de
    só abortar a cópia na hora em que o usuário precisa dela. Derivação estática (regex nos
    DDLs das migrações); as tabelas das migrações ainda não mescladas entram pela lista
    explícita acima."""
    criadas, nao_resolvidas = _tabelas_criadas_pelas_migracoes()
    assert not nao_resolvidas, f"nome de tabela não resolvido (use CONSTANTE = \"nome\"): {nao_resolvidas}"
    assert len(criadas) > 60  # a derivação achou as tabelas (e não zero por regex quebrada)
    assert {"food_items", "nutrition_plans", "user_equipment_load_ceilings"} <= criadas
    sem_classificacao = sorted(criadas - set(p2d.classified_tables()) - _REMOVIDAS_POR_MIGRACAO)
    assert not sem_classificacao, f"tabelas das migrações sem classificação em scripts/prod_to_dev.py: {sem_classificacao}"


# ---------------------------------------------------------------------------
# Filtro por usuário e fechamento de FKs
# ---------------------------------------------------------------------------


def test_so_linhas_do_usuario_nas_tabelas_com_dono_e_nos_filhos():
    _, snap, _ = _prepared()
    assert [r["id"] for r in snap["activities"]] == [100]
    assert [r["id"] for r in snap["exercises"]] == [200]
    assert [r["id"] for r in snap["exercise_sets"]] == [900]
    assert [r["id"] for r in snap["workout_plans"]] == [300]
    assert [r["id"] for r in snap["workout_plan_template_assignments"]] == [1]
    assert [r["id"] for r in snap["devices"]] == [1]


def test_globais_inteiras_e_referenciadas_so_o_que_o_usuario_usa():
    _, snap, _ = _prepared()
    assert {r["id"] for r in snap["gyms"]} == {10, 11}
    assert [r["id"] for r in snap["imports"]] == [70]


def test_modelos_criados_pelo_usuario_ou_que_ele_usa_e_nunca_os_de_terceiros():
    _, snap, _ = _prepared()
    assert {r["id"] for r in snap["workout_plan_templates"]} == {400, 401}
    assert {r["id"] for r in snap["workout_plan_template_slots"]} == {1, 2}


def test_referencia_soft_orfa_vira_null():
    _, snap, report = _prepared()
    modelo = next(r for r in snap["workout_plan_templates"] if r["id"] == 400)
    assert modelo["generation_log_id"] is None  # log 77 é de outro usuário: não veio
    assert report.nulled["workout_plan_templates.generation_log_id"] == 1


def test_fechamento_derruba_orfa_nao_anulavel_em_cascata():
    schema = _schema()
    snap = {
        "activities": [{"id": 100, "user_id": UID, "gym_id": None, "import_id": None, "workout_plan_id": None}],
        "exercises": [{"id": 200, "activity_id": 999, "name": "x"}],  # pai ausente, coluna NOT NULL
        "exercise_sets": [{"id": 900, "exercise_id": 200, "reps": 1}],  # órfã depois que 200 cai
    }
    report = p2d.Report()
    p2d.close_references(snap, schema, report)
    assert snap["exercises"] == [] and snap["exercise_sets"] == []
    assert report.dropped == {"exercises (órfã de activities)": 1, "exercise_sets (órfã de exercises)": 1}


# ---------------------------------------------------------------------------
# Outros usuários e colunas sensíveis
# ---------------------------------------------------------------------------


def test_nenhum_dado_de_terceiro_e_placeholder_anonimizado():
    _, snap, report = _prepared()
    users = {r["id"]: r for r in snap["users"]}
    assert set(users) == {UID, p2d.PLACEHOLDER_USER_ID}
    placeholder = users[p2d.PLACEHOLDER_USER_ID]
    assert placeholder["email"] is None and placeholder["is_active"] == 0
    assert placeholder["password_hash"] == "!"
    assert next(g for g in snap["gyms"] if g["id"] == 10)["owner_user_id"] is None  # anulável -> NULL
    assert snap["training_types"][0]["created_by_user_id"] == p2d.PLACEHOLDER_USER_ID  # NOT NULL
    atribuicao = snap["workout_plan_template_assignments"][0]
    assert atribuicao["assigned_by_user_id"] == p2d.PLACEHOLDER_USER_ID
    assert atribuicao["unassigned_by_user_id"] is None
    assert report.user_refs_placeholder["training_types.created_by_user_id"] == 1
    texto = repr(snap)
    assert "terceiro" not in texto.lower().replace("modelo de terceiro", "")


def test_limpeza_de_credenciais_mantem_so_o_hash_de_senha_do_usuario():
    _, snap, report = _prepared()
    dono = next(r for r in snap["users"] if r["id"] == UID)
    assert dono["password_hash"] == "$2b$12$dono"
    assert dono["intervals_api_key_encrypted"] is None
    assert dono["failed_login_attempts"] == 0 and dono["locked_until"] is None
    assert snap["devices"][0]["token_hash"] != "f" * 64
    assert re.fullmatch(r"[0-9a-f]{64}", snap["devices"][0]["token_hash"])
    assert "user_sessions" not in snap
    assert report.cleaned["devices.token_hash"] == 1


def test_verificacao_final_recusa_id_de_terceiro_que_escapou():
    schema = _schema()
    snap = {"users": [{"id": UID}], "gyms": [{"id": 1, "owner_user_id": OTHER, "name": "x"}]}
    with pytest.raises(p2d.AbortError, match="gyms.owner_user_id"):
        p2d.verify_snapshot(snap, schema, UID)


def test_usuario_inexistente_aborta():
    with pytest.raises(p2d.AbortError, match="não existe"):
        p2d.prepare(FakeReader({"users": []}), _schema(), UID)


# ---------------------------------------------------------------------------
# Tabela mista (alimentos) e RBAC
# ---------------------------------------------------------------------------


def _schema_nutricao():
    base = _schema()
    extra = [
        _table("food_items", ["id", "name", "owner_user_id", "created_by"], nullable=("owner_user_id", "created_by")),
        _table("food_portions", ["id", "food_id", "label", "owner_user_id"], nullable=("owner_user_id",)),
        _table("meals", ["id", "user_id", "created_by"], nullable=("created_by",)),
        _table("meal_items", ["id", "meal_id", "food_id", "portion_id"], nullable=("food_id", "portion_id")),
        _table("user_favorite_foods", ["id", "user_id", "food_id", "default_portion_id"], nullable=("default_portion_id",)),
    ]
    fks = [
        ("food_items", "owner_user_id", "users", "id"),
        ("food_portions", "owner_user_id", "users", "id"),
        ("meals", "user_id", "users", "id"),
        ("meal_items", "meal_id", "meals", "id"),
        ("user_favorite_foods", "user_id", "users", "id"),
    ]
    return p2d.Schema({**base.tables, **{x.name: x for x in extra}}, base.foreign_keys + fks)


def _dados_nutricao():
    data = _prod_data()
    data.update({
        "food_items": [
            {"id": 1, "name": "Arroz (público)", "owner_user_id": None, "created_by": OTHER},
            {"id": 2, "name": "Meu alimento", "owner_user_id": UID, "created_by": UID},
            {"id": 3, "name": "Alimento privado de terceiro", "owner_user_id": OTHER, "created_by": OTHER},
        ],
        "food_portions": [
            {"id": 10, "food_id": 1, "label": "colher", "owner_user_id": None},
            {"id": 11, "food_id": 2, "label": "minha porção", "owner_user_id": UID},
            {"id": 12, "food_id": 3, "label": "porção do terceiro", "owner_user_id": OTHER},
            {"id": 13, "food_id": 3, "label": "porção pública sobre alimento privado", "owner_user_id": None},
        ],
        "meals": [{"id": 50, "user_id": UID, "created_by": OTHER}, {"id": 51, "user_id": OTHER, "created_by": OTHER}],
        "meal_items": [
            {"id": 1, "meal_id": 50, "food_id": 1, "portion_id": 10},
            {"id": 2, "meal_id": 50, "food_id": 3, "portion_id": 12},  # não deveria existir; fecha em NULL
            {"id": 3, "meal_id": 51, "food_id": 3, "portion_id": 12},
        ],
        "user_favorite_foods": [
            {"id": 1, "user_id": UID, "food_id": 2, "default_portion_id": 11},
            {"id": 2, "user_id": UID, "food_id": 3, "default_portion_id": None},  # aponta p/ privado de terceiro
        ],
    })
    return data


def test_tabela_mista_copia_publicos_e_do_usuario_nunca_privados_de_terceiros():
    reader = FakeReader(_dados_nutricao())
    schema = _schema_nutricao()
    snap, report = p2d.prepare(reader, schema, UID)
    assert {r["id"] for r in snap["food_items"]} == {1, 2}
    # porção 12 (dono terceiro) fora; 13 (pública) aponta para alimento privado de terceiro: derrubada
    assert {r["id"] for r in snap["food_portions"]} == {10, 11}
    assert {r["id"] for r in snap["meals"]} == {50}
    assert {r["id"]: (r["food_id"], r["portion_id"]) for r in snap["meal_items"]} == {1: (1, 10), 2: (None, None)}
    assert {r["id"] for r in snap["user_favorite_foods"]} == {1}  # favorito de alimento privado alheio cai
    # nenhum ponteiro sobrevivente para alimento fora da cópia
    food_ids = {r["id"] for r in snap["food_items"]}
    for table, col in (("food_portions", "food_id"), ("meal_items", "food_id"), ("user_favorite_foods", "food_id")):
        assert all(r[col] is None or r[col] in food_ids for r in snap[table])
    assert all(r["owner_user_id"] in (None, UID) for r in snap["food_items"] + snap["food_portions"])
    # o criador (outro usuário) de alimento público foi anulado
    assert next(r for r in snap["food_items"] if r["id"] == 1)["created_by"] is None
    assert ("food_items", "owner_user_id") in set(p2d.MIXED_OWNER_TABLES)


def test_receitas_so_do_usuario_versao_e_ingrediente_de_outros_nao_entram():
    base = _schema_nutricao()
    extra = [
        _table("food_recipe_versions", ["id", "food_id", "instructions", "created_by"]),
        _table("food_recipe_ingredients", ["id", "version_id", "food_id"]),
    ]
    schema = p2d.Schema(
        {**base.tables, **{x.name: x for x in extra}},
        base.foreign_keys
        + [("food_recipe_versions", "created_by", "users", "id"), ("food_recipe_ingredients", "version_id", "food_recipe_versions", "id")],
    )
    data = _dados_nutricao()
    data["food_recipe_versions"] = [
        {"id": 1, "food_id": 2, "instructions": "minha", "created_by": UID},
        {"id": 2, "food_id": 3, "instructions": "privada de terceiro", "created_by": OTHER},
        {"id": 3, "food_id": 1, "instructions": "receita pública", "created_by": OTHER},
    ]
    data["food_recipe_ingredients"] = [
        {"id": 1, "version_id": 1, "food_id": 1},
        {"id": 2, "version_id": 1, "food_id": 3},  # ingrediente privado de terceiro: linha cai
        {"id": 3, "version_id": 2, "food_id": 1},
        {"id": 4, "version_id": 3, "food_id": 1},
    ]
    snap, _ = p2d.prepare(FakeReader(data), schema, UID)
    assert {r["id"] for r in snap["food_recipe_versions"]} == {1}
    assert {r["id"] for r in snap["food_recipe_ingredients"]} == {1}
    assert p2d.classified_tables()["food_recipe_versions"] == "user_child"


def test_perfis_de_resistencia_sao_globais_e_autoria_de_outro_usuario_e_anulada():
    base = _schema_nutricao()
    extra = [
        _table("equipment_exercises", ["id", "equipment_id", "exercise_id"]),
        _table("equipment_exercise_resistance_profiles", ["id", "equipment_exercise_id", "created_by", "reviewed_by"],
               nullable=("created_by", "reviewed_by")),
        _table("equipment_exercise_resistance_profile_history", ["id", "profile_id", "actor_user_id"],
               nullable=("actor_user_id",)),
    ]
    schema = p2d.Schema(
        {**base.tables, **{x.name: x for x in extra}},
        base.foreign_keys + [
            ("equipment_exercise_resistance_profiles", "equipment_exercise_id", "equipment_exercises", "id"),
            ("equipment_exercise_resistance_profiles", "created_by", "users", "id"),
            ("equipment_exercise_resistance_profiles", "reviewed_by", "users", "id"),
            ("equipment_exercise_resistance_profile_history", "profile_id", "equipment_exercise_resistance_profiles", "id"),
            ("equipment_exercise_resistance_profile_history", "actor_user_id", "users", "id"),
        ],
    )
    data = _dados_nutricao()
    data["equipment_exercises"] = [{"id": 1, "equipment_id": 1, "exercise_id": 1}]
    data["equipment_exercise_resistance_profiles"] = [
        {"id": 1, "equipment_exercise_id": 1, "created_by": OTHER, "reviewed_by": UID}]
    data["equipment_exercise_resistance_profile_history"] = [{"id": 1, "profile_id": 1, "actor_user_id": OTHER}]
    snap, _ = p2d.prepare(FakeReader(data), schema, UID)
    assert p2d.classified_tables()["equipment_exercise_resistance_profiles"] == "global"
    assert p2d.classified_tables()["equipment_exercise_resistance_profile_history"] == "global"
    perfil = snap["equipment_exercise_resistance_profiles"][0]
    assert (perfil["created_by"], perfil["reviewed_by"]) == (None, UID)
    assert snap["equipment_exercise_resistance_profile_history"][0]["actor_user_id"] is None


def test_verificacao_final_recusa_linha_privada_de_terceiro_em_tabela_mista():
    schema = _schema_nutricao()
    snap = {"users": [{"id": UID}], "food_items": [{"id": 3, "name": "x", "owner_user_id": UID + 5, "created_by": None}]}
    with pytest.raises(p2d.AbortError, match="food_items"):
        p2d.verify_snapshot(snap, schema, UID)


def test_verificacao_final_recusa_ponteiro_para_alimento_nao_copiado():
    schema = _schema_nutricao()
    snap = {
        "users": [{"id": UID}],
        "food_items": [{"id": 1, "name": "x", "owner_user_id": None, "created_by": None}],
        "meal_items": [{"id": 1, "meal_id": 50, "food_id": 3, "portion_id": None}],
    }
    with pytest.raises(p2d.AbortError, match="meal_items.food_id"):
        p2d.verify_snapshot(snap, schema, UID)


def test_leitura_da_tabela_mista_usa_owner_null_ou_usuario_e_so_select():
    api = FakeDataApi([])
    reader = p2d.DataApiReader(api, "arn:c", "arn:s", "musclefit")
    reader.fetch(_T, "owner_user_id", [UID], include_null=True)
    assert "(`owner_user_id` IN (1) OR `owner_user_id` IS NULL)" in api.sqls[0]


def _schema_rbac(com_tabelas=True):
    schema = _schema()
    if not com_tabelas:
        return schema
    extra = [
        # Fiel ao DDL da migração 111 (api/db/migrations/111_access_groups_rbac.py).
        _table("access_groups", ["id", "group_key", "name", "description", "is_system", "created_at", "updated_at"],
               nullable=("description",)),
        _table("access_group_grants", ["id", "group_id", "resource", "action", "scope"]),
        # SEM PK: só UNIQUE (user_id, group_id), ambas NOT NULL.
        _table("user_access_groups", ["user_id", "group_id", "created_at", "created_by_user_id"], pk=(),
               nullable=("created_by_user_id",), unique=("user_id", "group_id")),
        _table("trainer_students",
               ["id", "trainer_user_id", "student_user_id", "status", "created_by_user_id", "created_at", "ended_at",
                "active_flag"],
               nullable=("created_by_user_id", "ended_at", "active_flag"), generated=("active_flag",)),
        _table("access_audit_log",
               ["id", "actor_user_id", "action", "target_type", "target_id", "detalhe", "created_at"],
               nullable=("actor_user_id", "target_id", "detalhe")),
    ]
    fks = [
        ("access_group_grants", "group_id", "access_groups", "id"),
        ("user_access_groups", "user_id", "users", "id"),
        ("user_access_groups", "group_id", "access_groups", "id"),
        ("trainer_students", "trainer_user_id", "users", "id"),
        ("trainer_students", "student_user_id", "users", "id"),
    ]
    return p2d.Schema({**schema.tables, **{x.name: x for x in extra}}, schema.foreign_keys + fks)


def _dados_rbac(grupos_do_usuario=True):
    data = _prod_data()
    data.update({
        "access_groups": [{"id": 1, "group_key": "admin", "name": "Admin"}, {"id": 2, "group_key": "aluno", "name": "Aluno"}],
        "access_group_grants": [{"id": 1, "group_id": 1, "resource": "*"}, {"id": 2, "group_id": 2, "resource": "treino"}],
        "user_access_groups": [{"user_id": OTHER, "group_id": 2, "created_by_user_id": UID}]
        + ([{"user_id": UID, "group_id": 1, "created_by_user_id": OTHER}] if grupos_do_usuario else []),
        "trainer_students": [{"id": 1, "trainer_user_id": UID, "student_user_id": OTHER}],
        "access_audit_log": [{"id": 1, "actor_user_id": OTHER, "action": "grant"}],
    })
    return data


def test_rbac_usuario_copiado_fica_com_grupo_e_terceiros_nao_entram():
    schema = _schema_rbac()
    snap, _ = p2d.prepare(FakeReader(_dados_rbac()), schema, UID)
    assert {r["id"] for r in snap["access_groups"]} == {1, 2}
    assert len(snap["access_group_grants"]) == 2
    assert [(r["user_id"], r["group_id"]) for r in snap["user_access_groups"]] == [(UID, 1)]
    assert snap["user_access_groups"][0]["created_by_user_id"] is None  # quem concedeu era outro usuário
    assert "trainer_students" not in snap and "access_audit_log" not in snap
    stmts = p2d.render_sql(snap, schema)
    assert "DELETE FROM `trainer_students`" in stmts and "DELETE FROM `access_audit_log`" in stmts
    assert not any(s.startswith("INSERT INTO `trainer_students`") for s in stmts)


def test_rbac_usuario_sem_grupo_em_producao_aborta_em_vez_de_ficar_sem_grupo_no_dev():
    with pytest.raises(p2d.AbortError, match="sem grupo de acesso"):
        p2d.prepare(FakeReader(_dados_rbac(grupos_do_usuario=False)), _schema_rbac(), UID)


def test_rbac_grupo_orfao_nao_conta_como_grupo():
    data = _dados_rbac()
    data["user_access_groups"] = [{"user_id": UID, "group_id": 99, "created_by_user_id": None}]  # sem FK real: cai no fechamento
    with pytest.raises(p2d.AbortError, match="sem grupo de acesso"):
        p2d.prepare(FakeReader(data), _schema_rbac(), UID)


def test_rbac_ausente_em_producao_nao_aborta():
    snap, _ = p2d.prepare(FakeReader(_prod_data()), _schema_rbac(com_tabelas=False), UID)
    assert "user_access_groups" not in snap and "access_groups" not in snap


def test_rbac_schema_do_teste_bate_com_o_ddl_da_migracao_111():
    mig = (Path(__file__).resolve().parents[2] / "db" / "migrations" / "111_access_groups_rbac.py").read_text(
        encoding="utf-8"
    )
    ddl = re.search(r"CREATE TABLE IF NOT EXISTS \{T_MEMBERS\} \((.*?)\n\) \{_TAIL\}", mig, re.S).group(1)
    assert "PRIMARY KEY" not in ddl and "UNIQUE KEY uq_uag_user_group (user_id, group_id)" in ddl
    uag = _schema_rbac().tables["user_access_groups"]
    assert uag.primary_key == [] and uag.order_key == ["user_id", "group_id"]
    for col in uag.columns:
        assert re.search(rf"\b{col.name} \w+.*{'NULL' if col.nullable else 'NOT NULL'}", ddl)


def test_escolha_da_chave_unica_so_aceita_not_null_e_e_deterministica():
    cols = [p2d.Column("a", False), p2d.Column("b", False), p2d.Column("n", True), p2d.Column("g", False, True)]
    idx = {
        "uq_b": [(1, "b", False)],
        "uq_ab": [(1, "a", False), (2, "b", False)],
        "uq_a": [(1, "a", False)],
        "uq_nulavel": [(1, "n", False)],
        "uq_gerada": [(1, "g", False)],
        "uq_prefixo": [(1, "a", True)],
    }
    assert p2d.choose_unique_key(cols, idx) == ["a"]  # menos colunas; empate pelo nome do índice
    assert p2d.choose_unique_key(cols, {"uq_nulavel": [(1, "n", False)], "uq_ab": [(2, "b", False), (1, "a", False)]}) == ["a", "b"]
    assert p2d.choose_unique_key(cols, {"uq_nulavel": [(1, "n", False)]}) == []


def test_load_schema_descobre_a_chave_unica_da_tabela_sem_pk():
    class Q:
        def query(self, sql):
            if "information_schema.TABLES" in sql:
                return [{"TABLE_NAME": "m"}, {"TABLE_NAME": "p"}]
            if "information_schema.COLUMNS" in sql:
                return [{"TABLE_NAME": t, "COLUMN_NAME": c, "IS_NULLABLE": "NO", "EXTRA": ""}
                        for t, c in (("m", "u"), ("m", "g"), ("p", "id"))]
            if "CONSTRAINT_NAME = 'PRIMARY'" in sql:
                return [{"TABLE_NAME": "p", "COLUMN_NAME": "id"}]
            if "information_schema.STATISTICS" in sql:
                return [{"TABLE_NAME": "m", "INDEX_NAME": "uq", "SEQ_IN_INDEX": 1, "COLUMN_NAME": "u", "SUB_PART": None},
                        {"TABLE_NAME": "m", "INDEX_NAME": "uq", "SEQ_IN_INDEX": 2, "COLUMN_NAME": "g", "SUB_PART": None}]
            return []

    schema = p2d.load_schema(Q())
    assert schema.tables["m"].primary_key == [] and schema.tables["m"].order_key == ["u", "g"]
    assert schema.tables["p"].order_key == ["id"]


# ---------------------------------------------------------------------------
# SQL gerado
# ---------------------------------------------------------------------------


def test_sql_limpa_tabelas_classificadas_preserva_migracoes_e_omite_colunas_geradas():
    schema, snap, _ = _prepared()
    stmts = p2d.render_sql(snap, schema)
    assert "DELETE FROM `user_sessions`" in stmts
    assert "DELETE FROM `activities`" in stmts
    assert not any("schema_migration_files" in s for s in stmts)
    insert = next(s for s in stmts if s.startswith("INSERT INTO `workout_plan_template_assignments`"))
    assert "active_user_id" not in insert
    assert stmts[2] == "SET FOREIGN_KEY_CHECKS = 0" and stmts[-1] == "SET FOREIGN_KEY_CHECKS = 1"


def test_sql_literal_preserva_tipos_e_escapa():
    from decimal import Decimal

    assert p2d.sql_literal(None) == "NULL"
    assert p2d.sql_literal(True) == "1"
    assert p2d.sql_literal(42) == "42"
    assert p2d.sql_literal(Decimal("12.50")) == "12.50"
    assert p2d.sql_literal(b"\x00\xff") == "X'00ff'"
    assert p2d.sql_literal("d'água\n\\") == "'d\\'água\\n\\\\'"
    assert p2d.sql_literal('{"a": 1}') == "'{\"a\": 1}'"


# ---------------------------------------------------------------------------
# Trava de destino
# ---------------------------------------------------------------------------

_DOTENV = {"MYSQL_DATABASE": "fitness", "DB_BACKEND": "pymysql", "MYSQL_ROOT_PASSWORD": "x"}


def _dest(host="127.0.0.1", database="fitness"):
    return p2d.Destination(host=host, port=3306, user="root", password="x", database=database)


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "mysql", "::1"])
def test_destino_local_aceito(host):
    p2d.validate_destination(_dest(host), _DOTENV, {})


@pytest.mark.parametrize(
    "dest, dotenv, environ, motivo",
    [
        (_dest("musclefit-db.cluster-abc.sa-east-1.rds.amazonaws.com"), _DOTENV, {}, "AWS"),
        (_dest("10.0.0.5"), _DOTENV, {}, "não é o MySQL local"),
        (_dest("arn:aws:rds:sa-east-1:1:cluster:musclefit-db"), _DOTENV, {}, "AWS"),
        (_dest(), _DOTENV, {"DB_BACKEND": "dataapi"}, "DB_BACKEND=dataapi"),
        (_dest(), {**_DOTENV, "DB_BACKEND": "dataapi"}, {}, "DB_BACKEND=dataapi"),
        (_dest(database="musclefit"), _DOTENV, {}, "não é o do .env"),
        (_dest(database="mysql"), {**_DOTENV, "MYSQL_DATABASE": "mysql"}, {}, "sistema"),
        (_dest(), {}, {}, "MYSQL_DATABASE"),
    ],
)
def test_destino_remoto_ou_de_producao_recusado(dest, dotenv, environ, motivo):
    with pytest.raises(p2d.AbortError, match=motivo):
        p2d.validate_destination(dest, dotenv, environ)


# ---------------------------------------------------------------------------
# Data API: só leitura, paginação e limite de 1 MB
# ---------------------------------------------------------------------------


class _AwsError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.response = {"Error": {"Code": code, "Message": message}}


class FakeDataApi:
    """Responde `SELECT ... WHERE id > N ... LIMIT M` sobre `rows`; acima de
    `max_rows` por resposta simula o limite de 1 MB."""

    def __init__(self, rows, max_rows=None, resuming=0):
        self.rows = rows
        self.max_rows = max_rows
        self.resuming = resuming
        self.sqls = []

    def execute_statement(self, **kw):
        sql = kw["sql"]
        self.sqls.append(sql)
        if self.resuming:
            self.resuming -= 1
            raise _AwsError("DatabaseResumingException", "Aurora DB instance is resuming after being auto-paused")
        after = re.search(r"`id` > (\d+)", sql)
        limit = int(re.search(r"LIMIT (\d+)", sql).group(1))
        rows = [r for r in self.rows if not after or r["id"] > int(after.group(1))][:limit]
        if self.max_rows is not None and len(rows) > self.max_rows:
            raise _AwsError("UnsupportedResultException", "The result exceeds the size limit 1 MB.")
        return {
            "columnMetadata": [{"label": "id"}, {"label": "peso"}, {"label": "ativo"}, {"label": "obs"}],
            "records": [
                [{"longValue": r["id"]}, {"stringValue": r["peso"]}, {"booleanValue": True}, {"isNull": True}]
                for r in rows
            ],
        }


_T = _table("t", ["id", "peso", "ativo", "obs"], nullable=("obs",))


def test_paginacao_por_pk_le_tudo_sem_repetir():
    api = FakeDataApi([{"id": i, "peso": f"{i}.50"} for i in range(1, 26)])
    reader = p2d.DataApiReader(api, "arn:c", "arn:s", "musclefit", page_size=10)
    rows = reader.fetch(_T)
    assert [r["id"] for r in rows] == list(range(1, 26))
    assert rows[0] == {"id": 1, "peso": "1.50", "ativo": 1, "obs": None}  # DECIMAL como texto exato
    assert len(api.sqls) == 3 and "`id` > 20" in api.sqls[-1]


class FakeDataApiComposta:
    """Responde `ORDER BY a, b LIMIT n OFFSET k` sobre linhas fora de ordem."""

    def __init__(self, rows):
        self.rows = rows
        self.sqls = []

    def execute_statement(self, **kw):
        sql = kw["sql"]
        self.sqls.append(sql)
        assert "ORDER BY `user_id`, `group_id`" in sql
        limit = int(re.search(r"LIMIT (\d+)", sql).group(1))
        offset = int((re.search(r"OFFSET (\d+)", sql) or [0, 0])[1])
        rows = sorted(self.rows, key=lambda r: (r["user_id"], r["group_id"]))[offset : offset + limit]
        return {
            "columnMetadata": [{"label": "user_id"}, {"label": "group_id"}],
            "records": [[{"longValue": r["user_id"]}, {"longValue": r["group_id"]}] for r in rows],
        }


def test_paginacao_de_tabela_sem_pk_usa_a_chave_unica_sem_repetir_nem_perder():
    table = _table("m", ["user_id", "group_id"], pk=(), unique=("user_id", "group_id"))
    pares = [(u, g) for u in (3, 1, 2) for g in (9, 5, 7, 1)]  # 12 linhas, fora de ordem
    api = FakeDataApiComposta([{"user_id": u, "group_id": g} for u, g in pares])
    rows = p2d.DataApiReader(api, "arn:c", "arn:s", "musclefit", page_size=5).fetch(table)
    assert [(r["user_id"], r["group_id"]) for r in rows] == sorted(pares)
    assert len(api.sqls) == 3 and "OFFSET 10" in api.sqls[-1]


def test_tabela_sem_pk_e_sem_chave_unica_not_null_aborta():
    table = _table("sem_chave", ["a", "b"], pk=(), unique=())
    reader = p2d.DataApiReader(FakeDataApi([]), "arn:c", "arn:s", "musclefit")
    with pytest.raises(p2d.AbortError, match="nem chave única com todas as colunas NOT NULL"):
        reader.fetch(table)


def test_resposta_acima_de_1mb_reduz_a_pagina():
    api = FakeDataApi([{"id": i, "peso": "1.00"} for i in range(1, 21)], max_rows=4)
    reader = p2d.DataApiReader(api, "arn:c", "arn:s", "musclefit", page_size=16)
    rows = reader.fetch(_T)
    assert [r["id"] for r in rows] == list(range(1, 21))
    assert any("LIMIT 4" in s for s in api.sqls)


def test_aurora_em_auto_pause_e_aguardada():
    api = FakeDataApi([{"id": 1, "peso": "1.00"}], resuming=2)
    waits = []
    reader = p2d.DataApiReader(api, "arn:c", "arn:s", "musclefit", sleep=waits.append)
    assert len(reader.fetch(_T)) == 1
    assert waits == [5, 5]


def test_filtro_in_por_ids_em_lotes():
    api = FakeDataApi([])
    reader = p2d.DataApiReader(api, "arn:c", "arn:s", "musclefit")
    reader.fetch(_T, "user_id", range(1, 1201))
    assert len(api.sqls) == 3  # 500 + 500 + 200
    assert "`user_id` IN (1, 2," in api.sqls[0]


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM users",
        "UPDATE users SET role='admin'",
        "SELECT 1; DROP TABLE users",
        "CALL proc()",
        "INSERT INTO t VALUES (1)",
        "SELECT * FROM t INTO OUTFILE '/tmp/x'; DELETE FROM t",
    ],
)
def test_producao_so_aceita_select(sql):
    reader = p2d.DataApiReader(FakeDataApi([]), "arn:c", "arn:s", "musclefit")
    with pytest.raises(p2d.AbortError, match="só SELECT"):
        reader.query(sql)


def test_select_com_palavra_proibida_dentro_de_literal_e_aceito():
    p2d.assert_read_only_sql("SELECT * FROM t WHERE nome = 'DELETE; DROP'")


# ---------------------------------------------------------------------------
# Migrações
# ---------------------------------------------------------------------------


def test_migracao_divergente_aborta():
    prod = {"066_a.py": "x", "067_b.py": "y"}
    p2d.compare_migrations(prod, {"066_a.py": "x", "067_b.py": "y"}, "o MySQL local")
    with pytest.raises(p2d.AbortError, match="só em o MySQL local: 060_c.py"):
        p2d.compare_migrations(prod, {"066_a.py": "x", "067_b.py": "y", "060_c.py": "z"}, "o MySQL local")
    with pytest.raises(p2d.AbortError, match="só em o MySQL local: 067_c.py"):
        p2d.compare_migrations(prod, {"066_a.py": "x", "067_b.py": "y", "067_c.py": "z"}, "o MySQL local")
    with pytest.raises(p2d.AbortError, match="só em produção: 067_b.py"):
        p2d.compare_migrations(prod, {"066_a.py": "x", "068_c.py": "z"}, "o MySQL local")
    with pytest.raises(p2d.AbortError, match="checksum diferente: 067_b.py"):
        p2d.compare_migrations(prod, {"066_a.py": "x", "067_b.py": "outro", "068_c.py": "z"}, "o MySQL local")
    with pytest.raises(p2d.AbortError, match="checksum diferente: 067_b.py"):
        p2d.compare_migrations(prod, {"066_a.py": "x", "067_b.py": "outro"}, "o MySQL local")
    with pytest.raises(p2d.AbortError, match="só em produção: 067_b.py"):
        p2d.compare_migrations(prod, {"066_a.py": None}, "o repositório")


def test_dev_a_frente_de_producao_e_aceito_com_aviso(capsys):
    prod = {"066_a.py": "x", "067_b.py": "y"}
    p2d.compare_migrations(prod, {"066_a.py": "x", "067_b.py": "y", "068_c.py": "z", "069_d.sql": "w"}, "o MySQL local")
    out = capsys.readouterr().out
    assert "AVISO" in out and "068_c.py" in out and "069_d.sql" in out


def test_carga_nao_apaga_controle_de_migracoes():
    schema = p2d.Schema(tables={n: object() for n in ("schema_migration_files", "schema_migrations", "users")})
    stmts = p2d.render_sql({}, schema)
    assert not any("schema_migration" in s for s in stmts)


def test_repositorio_tem_as_migracoes_numeradas():
    files = p2d.repo_migration_files()
    assert "001_schema.sql" in files and len(files) >= 67
