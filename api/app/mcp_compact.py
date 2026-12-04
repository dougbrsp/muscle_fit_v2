"""Formato compacto sem perda das respostas de leitura do MCP (#431).

So muda a FORMA do JSON: nao calcula, nao soma, nao arredonda, nao reordena e nao
funde registros (regra dos motores: o valor vem pronto da rota). `expand(compact(x))`
devolve `x` byte a byte quando serializado (mesmas chaves, mesma ordem, mesmos tipos).

Lista com 2+ objetos de chaves identicas (mesma ordem) vira tabela:
    {"$cols": [...], "$const": {...}, "$rows": [[...], ...]}
- cada linha de `$rows` e um registro, na ordem original; os valores seguem `$cols`;
- coluna com o mesmo valor em todos os registros vai uma vez em `$const` e sai das linhas
  (contexto repetido por item, centralizado);
- coluna `{"nome": {"$cols": ..., "$const": ...}}` e um objeto aninhado de chaves
  identicas, codificado como sub-linha (array) na celula; `null` = objeto nulo.
Nulos ficam como `null` (omitir a chave nao seria reversivel sem esquema).
"""

from __future__ import annotations

import json
from typing import Any

COLS, ROWS, CONST = "$cols", "$rows", "$const"

COMPACT_NOTE = (
    'Formato compacto: lista de objetos com as mesmas chaves vem como {"$cols":[...],"$rows":[[...]]}; cada linha '
    'é um registro, com os valores na ordem de $cols. Chave em "$const" tem o mesmo valor em todos os registros e '
    'não aparece nas linhas. Coluna {"nome":{"$cols":...}} é um objeto aninhado codificado como linha (null = '
    "objeto nulo)."
)
COMPACT_HINT = "Listas podem vir no formato compacto $cols/$const/$rows; veja as instruções do servidor."


def _canon(value: Any) -> str:
    # 1, 1.0 e True sao valores distintos aqui (o == do Python os confunde).
    return json.dumps(value, ensure_ascii=False, default=str)


def _has_reserved_key(value: Any) -> bool:
    if isinstance(value, dict):
        return any(str(k).startswith("$") or _has_reserved_key(v) for k, v in value.items())
    if isinstance(value, list):
        return any(_has_reserved_key(v) for v in value)
    return False


def _uniform_keys(items: list[Any]) -> bool:
    if not items or not all(isinstance(i, dict) for i in items):
        return False
    keys = list(items[0])
    return bool(keys) and all(list(i) == keys for i in items)


def _table(items: list[dict[str, Any]]) -> tuple[dict[str, Any], list[list[Any]]]:
    cols: list[Any] = []
    const: dict[str, Any] = {}
    columns: list[list[Any]] = []
    for key in items[0]:
        values = [i[key] for i in items]
        first = _canon(values[0])
        if all(_canon(v) == first for v in values[1:]):
            cols.append(key)
            const[key] = _compact(values[0])
            continue
        nested = [v for v in values if v is not None]
        if _uniform_keys(nested):
            spec, sub_rows = _table(nested)
            it = iter(sub_rows)
            columns.append([None if v is None else next(it) for v in values])
            cols.append({key: spec})
        else:
            columns.append([_compact(v) for v in values])
            cols.append(key)
    spec: dict[str, Any] = {COLS: cols}
    if const:
        spec[CONST] = const
    rows = [list(r) for r in zip(*columns)] if columns else [[] for _ in items]
    return spec, rows


def _compact(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _compact(v) for k, v in value.items()}
    if isinstance(value, list):
        if len(value) >= 2 and _uniform_keys(value):
            spec, rows = _table(value)
            return {**spec, ROWS: rows}
        return [_compact(v) for v in value]
    return value


def compact(value: Any) -> Any:
    """Forma compacta de `value`; sem mudanca se algum dado ja usa chave com '$' (evita ambiguidade)."""
    return value if _has_reserved_key(value) else _compact(value)


def _row(spec: dict[str, Any], row: list[Any]) -> dict[str, Any]:
    const = spec.get(CONST, {})
    cells = iter(row)
    out: dict[str, Any] = {}
    for col in spec[COLS]:
        if isinstance(col, dict):
            ((key, sub),) = col.items()
            cell = next(cells)
            out[key] = None if cell is None else _row(sub, cell)
        elif col in const:
            out[col] = expand(const[col])
        else:
            out[col] = expand(next(cells))
    return out


def expand(value: Any) -> Any:
    """Inverso de `compact`."""
    if isinstance(value, dict):
        if COLS in value and ROWS in value:
            return [_row(value, r) for r in value[ROWS]]
        return {k: expand(v) for k, v in value.items()}
    if isinstance(value, list):
        return [expand(v) for v in value]
    return value
