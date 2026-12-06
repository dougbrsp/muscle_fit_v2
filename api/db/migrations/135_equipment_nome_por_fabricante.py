"""135 - `equipment`: unicidade por (nome, fabricante) em vez de so por nome.

`uq_equipment_name` (UNIQUE (name)) nasce no 001 e existe em DEV, CI e na Aurora
(confirmado em producao). Pedido do usuario (2026-12-06): o catalogo global
aceita dois equipamentos com o mesmo nome e fabricantes diferentes.

Novo indice: `uq_equipment_nome_fabricante`, UNIQUE (name, (IFNULL(TRIM(manufacturer), ''))).
NULL, '' e so espacos contam como o mesmo fabricante ("sem fabricante").

Escolha: indice funcional (MySQL 8.0.13+, Aurora MySQL 3 e 8.0) em vez de coluna
gerada STORED. O indice funcional e uma coluna VIRTUAL oculta: nao altera o
formato da tabela (`SELECT *`, `INSERT` sem lista de colunas e o fake DB dos
testes seguem iguais), nao reescreve a tabela e e um unico `ALTER` aceito pela
Data API. Colacao: a da coluna (case-insensitive), como no UNIQUE(name) antigo.
TRIM remove so espacos; o codigo (`app/gyms.py`) normaliza igual (`strip(" ")`).

Fluxo: `plan(db)` so LE (`information_schema.STATISTICS`, mais 1 consulta de
conflito quando o indice novo ainda nao existe e o antigo ja saiu) e devolve os
statements; `up(db)` executa o plano, um statement por chamada (Data API).

- so o antigo (Aurora atual, DEV, CI): 2 statements (CREATE do novo, DROP do
  antigo; nessa ordem, a unicidade nunca fica sem protecao). Sem conflito
  possivel: UNIQUE(name) implica UNIQUE(name, qualquer coisa).
- nenhum dos dois: confere duplicatas (nome, fabricante normalizado); com
  conflito falha sem aplicar nada; sem conflito, 1 statement (CREATE).
- ambos: 1 statement (DROP do antigo). So o novo: 0 (reexecucao).
- falha antes de qualquer statement se a tabela nao existe, nao e InnoDB, ou
  um dos dois indices existe com formato diferente do esperado.

Rollback (manual, so se NAO houver nomes repetidos; com repetidos o UNIQUE(name)
nao pode voltar, e preciso renomear/desativar antes):
    ALTER TABLE equipment ADD UNIQUE KEY uq_equipment_name (name);
    ALTER TABLE equipment DROP INDEX uq_equipment_nome_fabricante;
Sem FK para exercise_catalog. Nenhuma linha e alterada.
"""

from __future__ import annotations

TABLE = "equipment"
OLD_UNIQUE = "uq_equipment_name"
NEW_UNIQUE = "uq_equipment_nome_fabricante"
_EXPR = "(IFNULL(TRIM(manufacturer), ''))"


class EquipmentNomeFabricanteError(Exception):
    """Estado incompativel; nenhum statement desta execucao foi aplicado."""


def _fail(message: str) -> None:
    raise EquipmentNomeFabricanteError(f"135: {message}. Nenhum statement executado.")


def _text(value) -> str:
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8")
    return "" if value is None else str(value)


def _read_indexes(db) -> dict[str, dict]:
    indexes: dict[str, dict] = {}
    for row in db.query(
        "SELECT INDEX_NAME, COLUMN_NAME, EXPRESSION, NON_UNIQUE FROM information_schema.STATISTICS "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN (%s) ORDER BY INDEX_NAME, SEQ_IN_INDEX",
        (TABLE,),
    ):
        entry = indexes.setdefault(_text(row["INDEX_NAME"]), {"columns": [], "unique": int(row["NON_UNIQUE"]) == 0})
        column = row.get("COLUMN_NAME")
        # parte funcional: COLUMN_NAME e NULL e o texto fica em EXPRESSION
        entry["columns"].append(_text(column) if column is not None else "expr:" + _text(row.get("EXPRESSION")).lower())
    return indexes


def _new_shape_ok(entry: dict) -> bool:
    cols = entry["columns"]
    return (
        entry["unique"]
        and len(cols) == 2
        and cols[0] == "name"
        and cols[1].startswith("expr:")
        and "manufacturer" in cols[1]
        and "trim" in cols[1]
    )


def plan(db) -> list[tuple[str, tuple | None]]:
    """Somente leitura. Devolve [(sql, params)] a executar, na ordem."""
    tables = db.query(
        "SELECT TABLE_NAME, ENGINE FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN (%s)",
        (TABLE,),
    )
    if not tables:
        _fail(f"tabela {TABLE} nao existe")
    engine = _text(tables[0]["ENGINE"])
    if engine.lower() != "innodb":
        _fail(f"{TABLE} usa ENGINE={engine}, esperado InnoDB")

    indexes = _read_indexes(db)
    old = indexes.get(OLD_UNIQUE)
    new = indexes.get(NEW_UNIQUE)
    if old is not None and (not old["unique"] or old["columns"] != ["name"]):
        _fail(f"{OLD_UNIQUE} existe como {old}, esperado UNIQUE (name)")
    if new is not None and not _new_shape_ok(new):
        _fail(f"{NEW_UNIQUE} existe como {new}, esperado UNIQUE (name, IFNULL(TRIM(manufacturer), ''))")

    drop_old = (f"ALTER TABLE {TABLE} DROP INDEX {OLD_UNIQUE}", None)
    if new is not None:
        return [drop_old] if old is not None else []

    if old is None:
        # sem UNIQUE(name) nada garante ausencia de conflito: confere antes de criar
        dup = db.query(
            f"SELECT name, IFNULL(TRIM(manufacturer), '') AS fabricante, COUNT(*) AS n FROM {TABLE} "
            "GROUP BY name, IFNULL(TRIM(manufacturer), '') HAVING COUNT(*) > 1 LIMIT 1"
        )
        if dup:
            _fail(f"{TABLE} ja tem (nome, fabricante) repetido, ex.: {dup[0]}; resolva antes de criar {NEW_UNIQUE}")

    create = (f"ALTER TABLE {TABLE} ADD UNIQUE KEY {NEW_UNIQUE} (name, {_EXPR})", None)
    return [create, drop_old] if old is not None else [create]


def up(db):
    for sql, params in plan(db):
        db.execute(sql, params)
