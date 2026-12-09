"""137 - `NA` ("não aplicável") da TACO vale 0 nos óleos, azeites e sais (ADR 0066, 2026-12-08).

O seed da TACO 4ª ed. (081, congelada) grava NULL nas células `NA`. NULL é
"não informado", e o motor da receita (`domain/nutrition/recipe.py`) não calcula
o por 100 g de campo que algum ingrediente não informa: a receita com azeite só
tinha energia e gordura, e a refeição com ela ficava incompleta ("≥" sem
gráfico). Por decisão do usuário (2026-12-08), nos óleos, azeites e sais da
TACO o `NA` passa a valer 0, porque o alimento de fato não tem o nutriente:

- óleos e azeites (`OILS_IDS`): proteína, carboidrato, fibra e sódio;
- sal dietético e sal grosso (`SALTS_IDS`): energia, proteína, carboidrato,
  gordura total e fibra.

Ficam NULL, sem tocar: açúcares e gorduras saturada e trans (a TACO não tem o
dado, e a saturada do óleo NÃO é 0), o iogurte sabor abacaxi (450) e a
aguardente (472). O que a TACO mediu (energia e gordura dos óleos, sódio dos
sais) não está nas listas.

Sem proveniência por campo (`field_sources_json`): ela registra valor vindo de
OUTRA fonte (fonte, id, citação, licença; `catalog.FieldSource`), e o 0 aqui é a
leitura da própria legenda da TACO, não outra fonte. A linha continua 100% TACO.

Itens já gravados no diário e versões de receita congelam os nutrientes: nada
aqui reescreve `meal_items`, `meals` nem `food_recipe_versions`. Só entradas e
versões NOVAS usam o 0 (o usuário salva a receita de novo e reabre a refeição).

--- Fluxo -----------------------------------------------------------------

`plan(db)` só LÊ (`information_schema` + as linhas da TACO das listas); `up(db)`
executa 1 `UPDATE ... SET <campo> = 0 WHERE source = 'taco' AND source_id IN
(...) AND <campo> IS NULL` por (grupo, campo) que ainda tem alguma linha NULL:
num banco com a 081, 4 (óleos) + 5 (sais) = 9 statements. Reexecução -> 0. Campo
já preenchido nunca é sobrescrito (o `IS NULL` está no WHERE). `food_items` ou
linha ausente: DRY-RUN planeja tudo; execução real -> erro.

`down`/`plan_down`: 1 `UPDATE ... SET <campo> = NULL WHERE ... AND <campo> = 0`
por (grupo, campo) com alguma linha em 0. É seguro sem marcador: a 081 grava
NULL exatamente nessas células (teste de plano confere), a TACO é somente
leitura no app (`catalog.READ_ONLY_SOURCES`) e nenhuma outra migração escreve
esses campos; então um 0 ali só pode ter vindo desta migração.

Interação com a 081 (congelada): depois desta migração o `plan` da 081 enxerga
como divergentes também os blocos destes itens (251-300 e 501-550). O runner
nunca reexecuta migração aplicada.

Data API: um statement por chamada; ids como parâmetro; módulo autocontido.
"""

from __future__ import annotations

import logging

logger = logging.getLogger("fitness.migrate")

TABLE = "food_items"
SOURCE = "taco"

# Azeite de dendê, azeite de oliva extra virgem e óleos de babaçu, canola,
# girassol, milho, pequi e soja (TACO 259, 260, 267-272).
OILS_IDS = ("259", "260", "267", "268", "269", "270", "271", "272")
OILS_NA_FIELDS = ("protein_g", "carbohydrates_g", "fiber_g", "sodium_mg")
# Sal dietético e sal grosso (TACO 516, 517).
SALTS_IDS = ("516", "517")
SALTS_NA_FIELDS = ("energy_kcal", "protein_g", "carbohydrates_g", "total_fat_g", "fiber_g")

GROUPS = ((OILS_IDS, OILS_NA_FIELDS), (SALTS_IDS, SALTS_NA_FIELDS))


class TacoNaZeroError(Exception):
    """Estado incompatível; nenhum statement desta execução foi aplicado."""


def _fail(message: str) -> None:
    raise TacoNaZeroError(f"137: {message}. Nenhum statement executado.")


def _text(value) -> str:
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8")
    return "" if value is None else str(value)


def all_ids() -> tuple[str, ...]:
    return tuple(sid for ids, _ in GROUPS for sid in ids)


def all_fields() -> tuple[str, ...]:
    campos: list[str] = []
    for _, fields in GROUPS:
        campos += [c for c in fields if c not in campos]
    return tuple(campos)


def _where(ids: tuple[str, ...]) -> str:
    return f"WHERE source = %s AND source_id IN ({', '.join(['%s'] * len(ids))})"


def zero_statement(ids: tuple[str, ...], field: str) -> tuple[str, tuple]:
    return f"UPDATE {TABLE} SET {field} = 0 {_where(ids)} AND {field} IS NULL", (SOURCE, *ids)


def revert_statement(ids: tuple[str, ...], field: str) -> tuple[str, tuple]:
    return f"UPDATE {TABLE} SET {field} = NULL {_where(ids)} AND {field} = 0", (SOURCE, *ids)


def _table_columns(db) -> set[str] | None:
    """Colunas de `food_items`; None se a tabela não existe."""
    if not db.query(
        "SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s",
        (TABLE,),
    ):
        return None
    return {
        _text(row["COLUMN_NAME"])
        for row in db.query(
            "SELECT COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s",
            (TABLE,),
        )
    }


def _read_rows(db) -> dict[str, dict]:
    ids = all_ids()
    linhas = db.query(f"SELECT source_id, {', '.join(all_fields())} FROM {TABLE} {_where(ids)}", (SOURCE, *ids))
    return {_text(linha["source_id"]): linha for linha in linhas}


def plan(db) -> list[tuple[str, tuple | None]]:
    """Somente leitura. Devolve [(sql, params)] a executar, na ordem."""
    dry_run = bool(getattr(db, "dry_run", False))
    todos = [zero_statement(ids, campo) for ids, campos in GROUPS for campo in campos]
    colunas = _table_columns(db)
    if colunas is None:
        if dry_run:
            return todos
        _fail(f"tabela {TABLE} nao existe (a 080 cria)")
    faltando = [c for c in all_fields() if c not in colunas]
    if faltando:
        _fail(f"{TABLE} sem as colunas {faltando}")
    linhas = _read_rows(db)
    ausentes = [sid for sid in all_ids() if sid not in linhas]
    if ausentes:
        if dry_run:
            return todos
        _fail(f"linhas {SOURCE} {ausentes} ausentes (a 081 grava a TACO)")
    statements = [
        zero_statement(ids, campo)
        for ids, campos in GROUPS
        for campo in campos
        if any(linhas[sid].get(campo) is None for sid in ids)
    ]
    logger.info("137: %d statement(s) para zerar o NA de oleos e sais da TACO", len(statements))
    return statements


def plan_down(db) -> list[tuple[str, tuple | None]]:
    """Inverso de `plan`: NULL onde a célula está em 0 (só esta migração grava 0 ali)."""
    colunas = _table_columns(db)
    if colunas is None or any(c not in colunas for c in all_fields()):
        return []
    linhas = _read_rows(db)
    return [
        revert_statement(ids, campo)
        for ids, campos in GROUPS
        for campo in campos
        if any(sid in linhas and linhas[sid].get(campo) is not None and float(linhas[sid][campo]) == 0 for sid in ids)
    ]


def up(db):
    for sql, params in plan(db):
        db.execute(sql, params)


def down(db):
    for sql, params in plan_down(db):
        db.execute(sql, params)
