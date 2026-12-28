"""150 - passa o historico do "Stiff no Smith" para o "Stiff com barra olimpica" (issue #689).

Autorizacao: decisoes do mantenedor nos comentarios da issue #689 (27 e
28/12/2026).

Por que: o usuario sempre fez o stiff com barra olimpica, mas registrou no
exercicio 42 ("Stiff no Smith", aparelho 23). O exercicio certo (145, aparelho
34) so foi criado em 27/12.

O que NAO muda: carga, repeticoes, RPE, tipo de serie e data (`exercise_sets`
nao e tocada); o 42 continua ativo, com card, descricao, contribuicoes,
vinculos de academia e perfil de resistencia (que descreve o trilho); o teto de
RPE da barra reta (`equipment.max_safe_rpe`); o teto de carga do usuario
(`user_equipment_load_ceilings`: e do aparelho e a decisao seria dele; se
houver teto no par 42/23, o log so avisa quantos); textos historicos (resumos,
relatorios, importacoes, `prescription_json`, `raw_payload`, as sugestoes em
texto livre de `substitution_options`, que podem citar o 42 pelo nome) e
`source_row_hash`, que so e uma chave unica da linha (a reimportacao acha o
treino pelo `external_id`).

O que muda, para o 42 de qualquer usuario:
- `exercises` e `workout_plan_exercises`: exercicio, vinculo de equipamento (o
  da MESMA academia com 145/34) e a copia do nome antigo;
- itens de Modelo (todas as versoes, inclusive `alternatives_json`) e rascunhos;
- `progression_tracks`: a trilha do 42 passa para o par novo. Se ja existir
  trilha do 145 na mesma chave (treino no 145 antes desta migracao), a do 42
  fica, mesmo sendo mais antiga: e ela que tem a carga, a calibracao e o estado
  de todo o historico; a do 145 nasceu do zero. As decisoes da removida passam
  para a que fica (o DELETE as apagaria em cascata). Nenhum valor e recalculado
  aqui: o log pede o replay (`db-migrations.yml`, `replay-dry-run` e depois
  `replay`, que recalculam TODOS os usuarios), que e quem faz a trilha
  refletir o historico unido. Sem conflito de trilha o replay nao e
  necessario: medido no DEV com copia de producao, a progressao recalculada
  do zero sai identica antes e depois desta migracao (296 trilhas, 19
  grupos, contexto de fadiga de 993 execucoes);
- os reinicios de progressao do 42 (`exercise_progression_resets`) passam
  para o 145, senao o historico anterior a eles voltaria a contar. A tabela
  nao tem chave unica: se o 145 ja tiver reinicio, ficam os dois e vale o
  mais recente;
- a nota de estrelas do usuario passa do par 42/23 para o 145/34; se ele ja
  avaliou o novo, essa nota fica e a antiga sai (o 42 fica sem nota);
- o par 145/34 ganha teto de RPE proprio 10, se ainda nao tiver nenhum (libera
  tambem as tecnicas da barra que exigem falha);
- apelidos genericos, o nome AMAZFIT e as palavras-chave correspondentes.

Guardas: os dois exercicios com os nomes esperados, o 145 ativo, os dois
aparelhos com os nomes esperados e os dois pares em `equipment_exercises`.
Senao, nada muda (so nasce a tabela de backup, vazia). Atencao: o runner
registra a migracao como aplicada mesmo assim (e o que for pulado abaixo nao
volta a ser lido numa nova execucao).

Pulados, ficando como estao (o log diz quantos e por que): linha cuja academia
nao tem o vinculo 145/34, ou cujo vinculo/aparelho nao e o 42/23 (nunca deixar
o 145 num vinculo de outro exercicio), e alvo de tecnica em
`progression_group_states` que cite o 42.

So avisados no log, sem migrar: linhas de treino e de ficha gravadas com um
id legado que canoniza para o 42 (`exercise_legacy_id_map`).

Estado esperado (medido na issue): todas as academias dos treinos tem o vinculo
145/34; uma linha de treino sem equipamento (continua sem).

Backup: `data_migration_689_backup` (o repositorio e publico, entao os valores
antigos ficam no banco, nao aqui). `row_id` e o `id` da linha (`template_id`
nos rascunhos; `user_id` nas notas, que nao tem `id` e das quais so uma por
usuario muda). `new_values` NULL = linha apagada. A copia e gravada antes de
cada mudanca; como so se escolhe linha no estado antigo, uma reexecucao depois
de falha no meio termina o que faltou. `down` restaura so o que ainda esta como
a migracao deixou e nao colide com linha criada depois; apos um replay as
trilhas sao outras, entao e preciso rodar o replay de novo. O `down` avisa no
log quantas linhas do backup, por tabela, nao voltaram (conferido por leitura:
o `rowcount` conta linha encontrada, nao linha alterada).

Data API: um statement por chamada, parametros `%s`, nenhuma literal com ':';
modulo autocontido.
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from collections import Counter

logger = logging.getLogger("fitness.migrate")

OLD_ID, OLD_NAME = 42, "Stiff no Smith"
NEW_ID, NEW_NAME = 145, "Stiff com barra olímpica"
OLD_EQ, OLD_EQ_NAME = 23, "Smith Machine vertical"
NEW_EQ, NEW_EQ_NAME = 34, "Barra reta"
# Copias antigas dos nomes; texto diferente disto foi escrito por alguem e fica.
OLD_EXERCISE_NAMES = ("Stiff no Smith", "Stiff na Smith Machine")
OLD_EQUIPMENT_NAMES = ("Smith Machine vertical", "Vertical Smith Machine")
GENERIC_ALIASES = ("stiff", "rdl", "romanian deadlift", "levantamento romeno")
AMAZFIT_NAME = "Dumbell Romanian Deadlift"
NEW_PAIR_MAX_RPE = 10

BACKUP = "data_migration_689_backup"
DRAFTS = "workout_plan_template_drafts"
ITEMS = "workout_plan_template_slot_items"
PAIRS = "equipment_exercises"
PREFERENCES = "user_equipment_exercise_preferences"
# Coluna que identifica a linha; nas demais tabelas e `id`.
KEY_COLUMNS = {DRAFTS: "template_id", PREFERENCES: "user_id"}
JSON_COLUMNS = ("payload", "alternatives_json")
PIN_UPDATED_AT = ("progression_tracks", "exercise_external_mappings", "exercise_catalog", PAIRS, PREFERENCES)
TRACK_KEY = ("user_id", "fatigue_context", "training_goal", "gym_context_id")
# Colunas que o `down` tambem confere: treino posterior na trilha impede voltar.
TRACK_SENTINELS = ("last_executed_at", "working_load_kg")

CREATE_BACKUP_SQL = (
    "CREATE TABLE IF NOT EXISTS data_migration_689_backup ("
    "table_name VARCHAR(64) NOT NULL, row_id BIGINT NOT NULL, "
    "old_values JSON NOT NULL, new_values JSON NULL, "
    "created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP, "
    "PRIMARY KEY (table_name, row_id)"
    ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci"
)
BACKUP_SQL = (
    "INSERT INTO data_migration_689_backup (table_name, row_id, old_values, new_values) "
    "VALUES (%s, %s, %s, %s) "
    "ON DUPLICATE KEY UPDATE old_values = VALUES(old_values), new_values = VALUES(new_values)"
)

_LINK_JOINS = (
    "LEFT JOIN gym_equipment g ON g.id = x.{col} "
    "LEFT JOIN gym_equipment t ON t.gym_id = g.gym_id AND t.mapping_id = %s AND t.equipment_id = %s "
)
_LINK_COLUMNS = "g.mapping_id AS link_mapping_id, g.equipment_id AS link_equipment_id, t.id AS target_link_id"
EXERCISES_SQL = (
    f"SELECT x.id, x.mapping_id, x.equipment_id, x.original_name, {_LINK_COLUMNS} FROM exercises x "
    + _LINK_JOINS.format(col="equipment_id")
    + "WHERE x.mapping_id = %s ORDER BY x.id"
)
PLAN_EXERCISES_SQL = (
    "SELECT x.id, x.mapping_id, x.preferred_equipment_id, x.exercise_name, x.equipment_name, "
    f"{_LINK_COLUMNS} FROM workout_plan_exercises x "
    + _LINK_JOINS.format(col="preferred_equipment_id")
    + "WHERE x.mapping_id = %s ORDER BY x.id"
)
ITEMS_SQL = (
    "SELECT id, mapping_id, equipment_id, alternatives_json FROM workout_plan_template_slot_items "
    "WHERE mapping_id = %s OR JSON_CONTAINS("
    f"COALESCE(JSON_EXTRACT(alternatives_json, '$**.mapping_id'), JSON_ARRAY()), '{OLD_ID}') ORDER BY id"
)
DRAFT_IDS_SQL = (
    "SELECT template_id FROM workout_plan_template_drafts WHERE JSON_CONTAINS("
    f"COALESCE(JSON_EXTRACT(payload, '$**.mapping_id'), JSON_ARRAY()), '{OLD_ID}') ORDER BY template_id"
)
DRAFT_SQL = "SELECT payload FROM workout_plan_template_drafts WHERE template_id = %s"
TRACKS_SQL = "SELECT * FROM progression_tracks WHERE exercise_id = %s ORDER BY id"
DECISIONS_SQL = "SELECT id, track_id FROM progression_decisions WHERE track_id = %s ORDER BY id"
RESETS_SQL = "SELECT id, canonical_exercise_id FROM exercise_progression_resets WHERE canonical_exercise_id = %s"
LOAD_CEILINGS_SQL = "SELECT COUNT(*) AS n FROM user_equipment_load_ceilings WHERE equipment_exercise_id = %s"
LEGACY_EXERCISES_SQL, LEGACY_PLAN_EXERCISES_SQL = (
    f"SELECT COUNT(*) AS n FROM {table} x JOIN exercise_legacy_id_map l ON l.old_exercise_id = x.mapping_id "
    "WHERE l.canonical_exercise_id = %s AND l.old_exercise_id <> %s"
    for table in ("exercises", "workout_plan_exercises")
)
DELETE_TRACK_SQL = (
    "DELETE FROM progression_tracks WHERE id = %s AND exercise_id = %s AND equipment_id = %s "
    "AND NOT EXISTS (SELECT 1 FROM progression_decisions d WHERE d.track_id = progression_tracks.id)"
)
GROUP_STATES_SQL = (
    "SELECT COUNT(*) AS n FROM progression_group_states WHERE technique_target_exercise_id = %s "
    "OR JSON_EXTRACT(pending_payload, '$.track_key[0]') = %s"
)
CATALOG_SQL = "SELECT id, name, is_active, keywords FROM exercise_catalog WHERE id IN (%s, %s)"
EQUIPMENT_SQL = "SELECT id, name FROM equipment WHERE id IN (%s, %s)"
PAIRS_SQL = (
    "SELECT id, exercise_id, equipment_id, max_safe_rpe_override FROM equipment_exercises "
    "WHERE exercise_id IN (%s, %s)"
)
PREFERENCES_SQL = (
    "SELECT * FROM user_equipment_exercise_preferences WHERE equipment_exercise_id IN (%s, %s) "
    "ORDER BY user_id, equipment_exercise_id"
)
DELETE_PREFERENCE_SQL = (
    "DELETE FROM user_equipment_exercise_preferences WHERE user_id = %s AND equipment_exercise_id = %s"
)
ALIASES_SQL = "SELECT * FROM exercise_aliases WHERE exercise_id IN (%s, %s) ORDER BY id"
EXTERNAL_SQL = (
    "SELECT * FROM exercise_external_mappings WHERE exercise_id IN (%s, %s) AND provider = 'AMAZFIT' ORDER BY id"
)


def _dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _rows(db, sql, params=None) -> list[dict]:
    """Leitura com os mesmos tipos nos dois backends (datas e decimais como texto)."""
    return json.loads(_dumps(list(db.query(sql, params))))


def _fold(value) -> str:
    """Comparacao sem caixa nem acento, como a collation `ai_ci` das chaves unicas."""
    text = unicodedata.normalize("NFKD", str(value or "")).casefold().strip()
    return "".join(c for c in text if not unicodedata.combining(c))


def _ph(column: str) -> str:
    return "CAST(%s AS JSON)" if column in JSON_COLUMNS else "%s"


def _update(table: str, row_id, values: dict, expected: dict, verb: str = "UPDATE") -> tuple[str, tuple]:
    """UPDATE de `values` so onde a linha ainda tem `expected`."""
    key = KEY_COLUMNS.get(table, "id")
    sets = [f"{c} = {_ph(c)}" for c in values]
    if table in PIN_UPDATED_AT:
        sets.append("updated_at = updated_at")
    where = [f"{key} = %s"] + [f"{c} <=> {_ph(c)}" for c in expected]
    sql = f"{verb} {table} SET {', '.join(sets)} WHERE {' AND '.join(where)}"
    return sql, (*values.values(), row_id, *expected.values())


def _change(table: str, row_id, row: dict, changes: dict, sentinels=()) -> list[tuple[str, tuple]]:
    """Backup e UPDATE de uma linha."""
    old = {c: row[c] for c in changes}
    new = {**{c: row[c] for c in sentinels}, **changes}
    return [
        (BACKUP_SQL, (table, row_id, _dumps(old), _dumps(new))),
        _update(table, row_id, changes, old),
    ]


def _delete(table: str, row: dict, sql: str, params: tuple) -> list[tuple[str, tuple]]:
    """Backup da linha inteira e DELETE."""
    return [(BACKUP_SQL, (table, row[KEY_COLUMNS.get(table, "id")], _dumps(row), None)), (sql, params)]


def _guarded_pairs(db, catalog: dict) -> tuple[dict, dict] | None:
    """(par antigo, par novo) de `equipment_exercises`; None se algo diverge."""
    old, new = catalog.get(OLD_ID), catalog.get(NEW_ID)
    if not old or not new or (old["name"], new["name"]) != (OLD_NAME, NEW_NAME) or not new["is_active"]:
        return None
    equipment = {r["id"]: r["name"] for r in _rows(db, EQUIPMENT_SQL, (OLD_EQ, NEW_EQ))}
    if equipment != {OLD_EQ: OLD_EQ_NAME, NEW_EQ: NEW_EQ_NAME}:
        return None
    pairs = {(r["exercise_id"], r["equipment_id"]): r for r in _rows(db, PAIRS_SQL, (OLD_ID, NEW_ID))}
    old_pair, new_pair = pairs.get((OLD_ID, OLD_EQ)), pairs.get((NEW_ID, NEW_EQ))
    return (old_pair, new_pair) if old_pair and new_pair else None


def _target_link(row: dict, column: str, skipped: list, table: str):
    """(migra?, vinculo novo). Sem equipamento continua sem."""
    if row[column] is None:
        return True, None
    if (row["link_mapping_id"], row["link_equipment_id"]) != (OLD_ID, OLD_EQ):
        skipped.append(f"{table}: vinculo de equipamento que nao e o do 42 no Smith")
    elif row["target_link_id"] is None:
        skipped.append(f"{table}: academia sem vinculo do 145 com a barra")
    else:
        return True, row["target_link_id"]
    return False, None


def _history(db, skipped: list) -> list[tuple[str, tuple]]:
    params = (NEW_ID, NEW_EQ, OLD_ID)
    out = []
    for row in _rows(db, EXERCISES_SQL, params):
        ok, link = _target_link(row, "equipment_id", skipped, "exercises")
        if not ok:
            continue
        changes = {"mapping_id": NEW_ID, "equipment_id": link}
        if row["original_name"] in OLD_EXERCISE_NAMES:
            changes["original_name"] = NEW_NAME
        out += _change("exercises", row["id"], row, changes)
    for row in _rows(db, PLAN_EXERCISES_SQL, params):
        ok, link = _target_link(row, "preferred_equipment_id", skipped, "workout_plan_exercises")
        if not ok:
            continue
        changes = {"mapping_id": NEW_ID, "preferred_equipment_id": link}
        if row["exercise_name"] in OLD_EXERCISE_NAMES:
            changes["exercise_name"] = NEW_NAME
        if row["equipment_name"] is not None and (link is not None or row["equipment_name"] in OLD_EQUIPMENT_NAMES):
            changes["equipment_name"] = NEW_EQ_NAME
        out += _change("workout_plan_exercises", row["id"], row, changes)
    return out


def _swap(node, skipped: list, table: str) -> bool:
    """Troca 42/23 por 145/34 em qualquer nivel de um JSON de Modelo."""
    changed = False
    if isinstance(node, dict):
        if node.get("mapping_id") == OLD_ID:
            if node.get("equipment_id") in (OLD_EQ, None):
                node["mapping_id"] = NEW_ID
                if node.get("equipment_id") == OLD_EQ:
                    node["equipment_id"] = NEW_EQ
                changed = True
            else:
                skipped.append(f"{table}: item do 42 com outro aparelho")
        children = node.values()
    elif isinstance(node, list):
        children = node
    else:
        return False
    for child in children:
        changed = _swap(child, skipped, table) or changed
    return changed


def _templates(db, skipped: list) -> list[tuple[str, tuple]]:
    out = []
    for row in _rows(db, ITEMS_SQL, (OLD_ID,)):
        raw = row["alternatives_json"]
        alternatives = json.loads(raw) if raw else None
        item = {"mapping_id": row["mapping_id"], "equipment_id": row["equipment_id"]}
        _swap(item, skipped, ITEMS)
        changes = {c: v for c, v in item.items() if v != row[c]}
        if _swap(alternatives, skipped, ITEMS):
            changes["alternatives_json"] = _dumps(alternatives)
        if changes:
            out += _change(ITEMS, row["id"], row, changes)
    for found in _rows(db, DRAFT_IDS_SQL):
        template_id = found["template_id"]
        raw = _rows(db, DRAFT_SQL, (template_id,))[0]["payload"]
        payload = json.loads(raw)
        if _swap(payload, skipped, DRAFTS):
            out += _change(DRAFTS, template_id, {"payload": raw}, {"payload": _dumps(payload)})
    return out


def _tracks(db, skipped: list) -> list[tuple[str, tuple]]:
    rivals = {
        tuple(r[c] for c in TRACK_KEY): r
        for r in _rows(db, TRACKS_SQL, (NEW_ID,))
        if r["equipment_id"] == NEW_EQ
    }
    out = []
    for old in _rows(db, TRACKS_SQL, (OLD_ID,)):
        if old["equipment_id"] != OLD_EQ:
            skipped.append("progression_tracks: trilha do 42 com outro aparelho")
            continue
        rival = rivals.get(tuple(old[c] for c in TRACK_KEY))
        if rival is not None:
            for decision in _rows(db, DECISIONS_SQL, (rival["id"],)):
                out += _change("progression_decisions", decision["id"], decision, {"track_id": old["id"]})
            out += _delete("progression_tracks", rival, DELETE_TRACK_SQL, (rival["id"], NEW_ID, NEW_EQ))
            logger.warning(
                "migracao 150 user_id=%s tinha trilha nos dois pares, rodar o replay (recalcula todos)", old["user_id"]
            )
        out += _change(
            "progression_tracks", old["id"], old, {"exercise_id": NEW_ID, "equipment_id": NEW_EQ}, TRACK_SENTINELS
        )
    states = _rows(db, GROUP_STATES_SQL, (OLD_ID, OLD_ID))[0]["n"]
    skipped += ["progression_group_states: alvo que cita o 42"] * int(states)
    return out


def _preferences(db, old_pair: int, new_pair: int) -> list[tuple[str, tuple]]:
    """Nota do usuario: vai para o par novo; se ele ja avaliou o novo, so sai do antigo."""
    rows = _rows(db, PREFERENCES_SQL, (old_pair, new_pair))
    rated = {r["user_id"] for r in rows if r["equipment_exercise_id"] == new_pair}
    out = []
    for row in rows:
        if row["equipment_exercise_id"] != old_pair:
            continue
        if row["user_id"] in rated:
            out += _delete(PREFERENCES, row, DELETE_PREFERENCE_SQL, (row["user_id"], old_pair))
        else:
            out += _change(PREFERENCES, row["user_id"], row, {"equipment_exercise_id": new_pair}, ("stars",))
    return out


def _pair_ceiling(pair: dict, skipped: list) -> list[tuple[str, tuple]]:
    current = pair["max_safe_rpe_override"]
    if current is None:
        return _change(PAIRS, pair["id"], pair, {"max_safe_rpe_override": NEW_PAIR_MAX_RPE})
    if current != NEW_PAIR_MAX_RPE:
        skipped.append("equipment_exercises: o par novo ja tinha outro teto de RPE")
    return []


def _move_names(db, table: str, column: str, sql: str, wanted: tuple) -> list[tuple[str, tuple]]:
    """Apelido/nome externo do 42 vai para o 145; repetido la, so sai do 42."""
    rows = _rows(db, sql, (OLD_ID, NEW_ID))
    taken = {_fold(r[column]) for r in rows if r["exercise_id"] == NEW_ID}
    wanted = {_fold(w) for w in wanted}
    out = []
    for row in rows:
        if row["exercise_id"] != OLD_ID or _fold(row[column]) not in wanted:
            continue
        if _fold(row[column]) in taken:
            out += _delete(table, row, f"DELETE FROM {table} WHERE id = %s AND exercise_id = %s", (row["id"], OLD_ID))
        else:
            out += _change(table, row["id"], row, {"exercise_id": NEW_ID})
    return out


def _keywords(catalog: dict) -> list[tuple[str, tuple]]:
    """`keywords` entra no casamento de nomes (chave fraca) e na busca do catalogo."""

    def split(value):
        return [p.strip() for p in re.split(r"[,;/|]+", value or "") if p.strip()]

    generic = {_fold(g) for g in GENERIC_ALIASES}
    old, new = split(catalog[OLD_ID]["keywords"]), split(catalog[NEW_ID]["keywords"])
    moved = [k for k in old if _fold(k) in generic]
    if not moved:
        return []
    out = []
    have = {_fold(k) for k in new}
    added = [k for k in moved if _fold(k) not in have]
    # O 145 primeiro: se falhar entre os dois, o 42 ainda diz o que mover.
    if added:
        out += _change("exercise_catalog", NEW_ID, catalog[NEW_ID], {"keywords": ", ".join(new + added)})
    kept = ", ".join(k for k in old if _fold(k) not in generic) or None
    return out + _change("exercise_catalog", OLD_ID, catalog[OLD_ID], {"keywords": kept})


def _resets(db) -> list[tuple[str, tuple]]:
    out = []
    for row in _rows(db, RESETS_SQL, (OLD_ID,)):
        out += _change("exercise_progression_resets", row["id"], row, {"canonical_exercise_id": NEW_ID})
    return out


def _warnings(db, old_pair: int) -> list[str]:
    """O que fica como esta e so vai para o log, uma entrada por linha."""
    out = []
    for reason, sql, params in (
        ("user_equipment_load_ceilings: teto de carga no par 42/23", LOAD_CEILINGS_SQL, (old_pair,)),
        ("exercises: id legado que canoniza para o 42", LEGACY_EXERCISES_SQL, (OLD_ID, OLD_ID)),
        ("workout_plan_exercises: id legado que canoniza para o 42", LEGACY_PLAN_EXERCISES_SQL, (OLD_ID, OLD_ID)),
    ):
        out += [reason] * int(_rows(db, sql, params)[0]["n"])
    return out


def _build(db) -> tuple[list, list]:
    """(statements, motivos das linhas puladas). Somente leitura."""
    catalog = {r["id"]: r for r in _rows(db, CATALOG_SQL, (OLD_ID, NEW_ID))}
    pairs = _guarded_pairs(db, catalog)
    if pairs is None:
        return [], ["guardas: catalogo ou equipamentos fora do esperado"]
    old_pair, new_pair = pairs
    skipped: list[str] = []
    out = _history(db, skipped) + _templates(db, skipped) + _tracks(db, skipped)
    out += _move_names(db, "exercise_aliases", "alias", ALIASES_SQL, GENERIC_ALIASES)
    out += _move_names(db, "exercise_external_mappings", "external_name", EXTERNAL_SQL, (AMAZFIT_NAME,))
    out += _keywords(catalog)
    out += _preferences(db, old_pair["id"], new_pair["id"]) + _pair_ceiling(new_pair, skipped)
    out += _resets(db)
    skipped += _warnings(db, old_pair["id"])
    return ([(CREATE_BACKUP_SQL, ())] + out if out else []), skipped


def plan(db) -> list[tuple[str, tuple]]:
    """Somente leitura."""
    return _build(db)[0]


def _backup(db):
    """(tabela, row_id, valores antigos, valores novos ou None se a linha foi apagada)."""
    if not db.table_exists(BACKUP):
        return
    for key in _rows(db, f"SELECT table_name, row_id FROM {BACKUP} ORDER BY table_name, row_id"):
        table, row_id = key["table_name"], key["row_id"]
        # Uma linha por leitura: rascunhos podem passar do limite de 1 MB da Data API.
        saved = _rows(
            db, f"SELECT old_values, new_values FROM {BACKUP} WHERE table_name = %s AND row_id = %s", (table, row_id)
        )[0]
        new = saved["new_values"]
        yield table, row_id, json.loads(saved["old_values"]), None if new is None else json.loads(new)


def plan_down(db) -> list[tuple[str, tuple]]:
    """Le o backup: volta colunas, recria as apagadas e devolve as decisoes, nesta ordem."""
    updates, inserts, decisions = [], [], []
    for table, row_id, old, new in _backup(db):
        if new is None:
            columns = ", ".join(old)
            marks = ", ".join(["%s"] * len(old))
            inserts.append((f"INSERT IGNORE INTO {table} ({columns}) VALUES ({marks})", tuple(old.values())))
            continue
        if table == "progression_decisions":
            decisions.append((
                "UPDATE progression_decisions SET track_id = %s WHERE id = %s AND track_id <=> %s "
                "AND EXISTS (SELECT 1 FROM progression_tracks WHERE id = %s)",
                (old["track_id"], row_id, new["track_id"], old["track_id"]),
            ))
        else:
            # IGNORE: linha nova no lugar antigo (ex.: trilha ou nota do 42 criada depois) nao derruba o resto.
            updates.append(_update(table, row_id, old, new, "UPDATE IGNORE"))
    return updates + inserts + decisions


def _unrestored(db) -> Counter:
    """Linhas do backup que, apos o `down`, nao estao como antes. Somente leitura."""
    missing = Counter()
    for table, row_id, old, new in _backup(db):
        key = KEY_COLUMNS.get(table, "id")
        if new is None:
            # nota apagada: `user_id` nao e unico, entao confere a linha toda
            expected = old if table == PREFERENCES else {key: old[key]}
        else:
            expected = {key: row_id, **new, **old}
        where = " AND ".join(f"{c} <=> {_ph(c)}" for c in expected)
        if not _rows(db, f"SELECT COUNT(*) AS n FROM {table} WHERE {where}", tuple(expected.values()))[0]["n"]:
            missing[table] += 1
    return missing


def up(db):
    statements, skipped = _build(db)
    # A tabela nasce em todo banco: o `prod_to_dev` esvazia no DEV cada tabela que a producao tem.
    if not statements and not db.table_exists(BACKUP):
        db.execute(CREATE_BACKUP_SQL, ())
    for sql, params in statements:
        db.execute(sql, params)
    changed = Counter(params[0] for sql, params in statements if sql == BACKUP_SQL)
    logger.info("migracao 150 linhas por tabela=%s", dict(changed))
    for reason, count in Counter(skipped).items():
        logger.warning("migracao 150 pulou %d linha(s), %s", count, reason)


def down(db):
    for sql, params in plan_down(db):
        db.execute(sql, params)
    if getattr(db, "dry_run", False):  # nada foi executado: a conferencia acusaria tudo
        return
    for table, count in _unrestored(db).items():
        logger.warning("migracao 150 down nao restaurou %d linha(s) de %s", count, table)
