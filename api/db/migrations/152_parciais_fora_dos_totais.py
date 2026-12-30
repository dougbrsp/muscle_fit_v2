"""152 - tira as repeticoes parciais de `exercises.reps_total`/`volume_kg` do historico (issue #701).

Por que: os dois agregados sao gravados. O codigo passou a deixar a aplicacao de
repeticoes parciais fora deles (`services.compute_exercise_stats`, dono
`set_types.counts_in_rep_totals`), mas o historico ficou com o valor antigo, e
"Carga total" no Registro divergiria das outras telas.

O que muda: `reps_total` e `volume_kg` dos exercicios, de qualquer usuario, com ao
menos uma parcial excluida (tipo de aplicacao OU ancora), confirmada e nao
preparatoria. O valor e o que `compute_exercise_stats` daria sobre as linhas
atuais (so parciais: 0 repeticoes e `volume_kg` NULL; sem carga: NULL).

O que NAO muda: as demais colunas de `exercises` (nao ha `updated_at`),
`exercise_sets`, contagem de series, carga, RPE e progressao.

A regra fica congelada aqui; o teste da migracao a compara com a funcao.

Backup: `data_migration_701_backup` (sem FK), so das linhas alteradas; reexecucao
nao o sobrescreve nem altera nada. Para desfazer (sobrescreve tambem o que uma
edicao posterior tenha recalculado):

    UPDATE exercises e JOIN data_migration_701_backup b ON b.exercise_id = e.id
    SET e.reps_total = b.reps_total, e.volume_kg = b.volume_kg

Ordem: rodar DEPOIS de o codigo novo estar no ar. Com `RUN_DB_MIGRATIONS=true`
o `deploy-producao.yml` migra ANTES de atualizar as Lambdas da aplicacao; entao
promover com o gate desligado e depois rodar `db-migrations.yml` (`dry-run` e
`migrate`). Um treino gravado ou editado pelo codigo antigo depois da migracao
volta a somar as parciais, e o runner nao a roda de novo (so uma migracao nova
com esta mesma regra corrige).

Data API: um statement por chamada, parametros `%s`, nenhuma literal com ':';
modulo autocontido.
"""

from __future__ import annotations

import logging
from decimal import Decimal

logger = logging.getLogger("fitness.migrate")

BACKUP = "data_migration_701_backup"
# Vocabulario congelado de `app/set_types` (canonicos e apelidos).
PREPARATORY = frozenset({"warmup", "warm_up", "warm-up", "feeler", "feeler_set", "laboral"})
APPLICATION = frozenset({
    "rest_pause", "restpause", "rest-pause", "rest pause",
    "drop_set", "dropset", "drop-set", "drop set",
    "forced_rep", "forced_reps",
})
# `app/domain/set_measures`: medida fora daqui (inclusive ausente) e repeticoes.
NOT_REP_BASED = frozenset({"duration", "max_reps"})

CREATE_BACKUP_SQL = (
    "CREATE TABLE IF NOT EXISTS data_migration_701_backup ("
    "exercise_id BIGINT NOT NULL PRIMARY KEY, reps_total INT NULL, volume_kg DECIMAL(12,2) NULL, "
    "created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP"
    ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci"
)
BACKUP_SQL = "INSERT IGNORE INTO data_migration_701_backup (exercise_id, reps_total, volume_kg) VALUES (%s, %s, %s)"
UPDATE_SQL = "UPDATE exercises SET reps_total = %s, volume_kg = %s WHERE id = %s"
CANDIDATES_SQL = (
    "SELECT DISTINCT exercise_id FROM exercise_sets "
    "WHERE LOWER(TRIM(technique_code)) = 'partial_reps' ORDER BY exercise_id"
)
SETS_SQL = (
    "SELECT set_type, reps, weight_kg, measure, technique_code, anchor_set_number, reps_pending "
    "FROM exercise_sets WHERE exercise_id = %s ORDER BY set_number"
)
EXERCISE_SQL = "SELECT reps_total, volume_kg FROM exercises WHERE id = %s"


def _text(value) -> str:
    return str(value or "").strip().lower()


def _excluded(row) -> bool:
    """Aplicacao de repeticoes parciais (`set_types.counts_in_rep_totals` negado)."""
    return _text(row["technique_code"]) == "partial_reps" and (
        _text(row["set_type"]) in APPLICATION or row["anchor_set_number"] is not None
    )


def _totals(rows) -> tuple[bool, int | None, Decimal | None]:
    """(e alvo?, reps_total, volume_kg) das linhas de um exercicio."""
    rows = [r for r in rows if not r["reps_pending"] and _text(r["set_type"]) not in PREPARATORY]
    summed = [r for r in rows if not _excluded(r)]
    volumes = [
        Decimal(str(r["reps"])) * Decimal(str(r["weight_kg"]))
        for r in summed
        if r["reps"] is not None and r["weight_kg"] is not None and _text(r["measure"]) not in NOT_REP_BASED
    ]
    reps = sum(r["reps"] or 0 for r in summed) if rows else None
    return len(summed) < len(rows), reps, sum(volumes, Decimal("0")) if volumes else None


def up(db):
    # Em DRY-RUN num banco atrasado as colunas das migracoes anteriores ainda nao existem.
    if getattr(db, "dry_run", False) and not db.column_exists("exercise_sets", "reps_pending"):
        return
    # Nasce em todo banco: o `prod_to_dev` esvazia no DEV cada tabela que a producao tem.
    db.execute(CREATE_BACKUP_SQL, ())
    examined = changed = removed_reps = 0
    removed_kg = Decimal("0")
    for found in list(db.query(CANDIDATES_SQL)):
        exercise_id = found["exercise_id"]
        target, reps, volume = _totals(db.query(SETS_SQL, (exercise_id,)))
        if not target:
            continue
        examined += 1
        old = list(db.query(EXERCISE_SQL, (exercise_id,)))[0]
        old_reps = old["reps_total"]
        old_volume = None if old["volume_kg"] is None else Decimal(str(old["volume_kg"]))
        if (old_reps, old_volume) == (reps, volume):
            continue
        db.execute(BACKUP_SQL, (exercise_id, old_reps, old_volume))
        db.execute(UPDATE_SQL, (reps, volume, exercise_id))
        changed += 1
        removed_reps += (old_reps or 0) - (reps or 0)
        removed_kg += (old_volume or 0) - (volume or 0)
    logger.info(
        "migracao 152 exercicios examinados=%d alterados=%d repeticoes retiradas=%d quilos retirados=%s",
        examined, changed, removed_reps, removed_kg,
    )
