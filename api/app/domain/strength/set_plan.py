"""Plano por serie do item do Modelo com motor de forca (#508, entrega 1).

Dono do FORMATO e dos limites; sem regra de progressao (entrega 5). Python puro.

Cada serie: `type`, carga relativa (`load_pct` + `load_basis`) OU `load_kg`
(nunca os dois, e uma das duas), `reps_min`/`reps_max`, e opcionais `rpe`,
`rest_seconds`, `tempo`, `note`. A forma canonica so traz as chaves preenchidas,
em ordem fixa.
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Optional

TYPE_WARMUP = "warmup"
TYPE_TOP_SET = "top_set"
TYPE_BACK_OFF = "back_off"
TYPE_PYRAMID = "pyramid"
SET_TYPES = (TYPE_WARMUP, TYPE_TOP_SET, TYPE_BACK_OFF, TYPE_PYRAMID)

BASIS_ANCHOR = "anchor"
BASIS_E1RM = "e1rm"
LOAD_BASES = (BASIS_ANCHOR, BASIS_E1RM)

MAX_SETS = 12
LOAD_PCT_MIN = 10.0
LOAD_PCT_MAX = 150.0
LOAD_KG_MAX = 1000.0
REPS_MIN = 1
REPS_MAX = 30
REST_SECONDS_MIN = 0
TEMPO_MAX_LEN = 16
NOTE_MAX_LEN = 200

# Ordem das chaves na forma canonica.
FIELDS = (
    "type", "load_pct", "load_basis", "load_kg", "reps_min", "reps_max", "rpe", "rest_seconds", "tempo", "note",
)


def _fail(n: int, msg: str) -> None:
    raise ValueError(f"serie {n}: {msg}")


def _num(n: int, name: str, value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        _fail(n, f"{name} deve ser um numero.")
    return float(value)


def _int(n: int, name: str, value: Any, lo: int, hi: int) -> int:
    v = _num(n, name, value)
    if v != int(v) or not lo <= v <= hi:
        _fail(n, f"{name} deve ser um inteiro entre {lo} e {hi}.")
    return int(v)


def _text(n: int, name: str, value: Any, max_len: int) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str):
        _fail(n, f"{name} deve ser texto.")
    value = value.strip()
    if len(value) > max_len:
        _fail(n, f"{name} aceita no maximo {max_len} caracteres.")
    return value or None


def _normalize_set(n: int, raw: Any) -> dict[str, Any]:
    # Import tardio: `models` importa este modulo (ciclo); tetos do dono, sem redeclarar.
    from ...models import REST_SECONDS_FIELD_MAX
    from ..training_history import rpe_target_scale

    if not isinstance(raw, Mapping):
        _fail(n, "formato invalido.")
    unknown = set(raw) - set(FIELDS)
    if unknown:
        _fail(n, f"campos desconhecidos: {', '.join(sorted(unknown))}.")
    kind = raw.get("type")
    if kind not in SET_TYPES:
        _fail(n, f"type deve ser um de {', '.join(SET_TYPES)}.")
    out: dict[str, Any] = {"type": kind}

    pct, basis, kg = raw.get("load_pct"), raw.get("load_basis"), raw.get("load_kg")
    if kg is not None and (pct is not None or basis is not None):
        _fail(n, "informe a carga em % (load_pct + load_basis) ou em kg (load_kg), nunca os dois.")
    if kg is None:
        if pct is None or basis is None:
            _fail(n, "informe load_pct com load_basis, ou load_kg.")
        if basis not in LOAD_BASES:
            _fail(n, f"load_basis deve ser um de {', '.join(LOAD_BASES)}.")
        p = _num(n, "load_pct", pct)
        if not LOAD_PCT_MIN <= p <= LOAD_PCT_MAX:
            _fail(n, f"load_pct deve ficar entre {LOAD_PCT_MIN:g} e {LOAD_PCT_MAX:g}.")
        out["load_pct"], out["load_basis"] = p, basis
    else:
        k = _num(n, "load_kg", kg)
        if not 0 < k <= LOAD_KG_MAX:
            _fail(n, f"load_kg deve ficar entre 0 (exclusivo) e {LOAD_KG_MAX:g}.")
        out["load_kg"] = k

    lo = _int(n, "reps_min", raw.get("reps_min"), REPS_MIN, REPS_MAX)
    hi = _int(n, "reps_max", raw.get("reps_max"), REPS_MIN, REPS_MAX)
    if lo > hi:
        _fail(n, "reps_min nao pode ser maior que reps_max.")
    out["reps_min"], out["reps_max"] = lo, hi

    if raw.get("rpe") is not None:
        r = _num(n, "rpe", raw["rpe"])
        # Escala do dono (`training_history.rpe_target_scale`): sem redeclarar limites/passo.
        lo_rpe, hi_rpe, step = (float(x) for x in rpe_target_scale())
        if not lo_rpe <= r <= hi_rpe or (r / step) != int(r / step):
            _fail(n, f"rpe deve ficar entre {lo_rpe:g} e {hi_rpe:g}, de {step:g} em {step:g}.")
        out["rpe"] = r
    if raw.get("rest_seconds") is not None:
        out["rest_seconds"] = _int(n, "rest_seconds", raw["rest_seconds"], REST_SECONDS_MIN, REST_SECONDS_FIELD_MAX)
    for name, limit in (("tempo", TEMPO_MAX_LEN), ("note", NOTE_MAX_LEN)):
        text = _text(n, name, raw.get(name), limit)
        if text is not None:
            out[name] = text
    return {k: out[k] for k in FIELDS if k in out}


def normalize_set_plan(plan: Any) -> list[dict[str, Any]]:
    """Valida e devolve a forma canonica; `ValueError` com mensagem clara.
    `None`/lista vazia = `[]` (sem plano)."""
    if plan is None:
        return []
    if not isinstance(plan, (list, tuple)):
        raise ValueError("set_plan deve ser uma lista de series.")
    if len(plan) > MAX_SETS:
        raise ValueError(f"set_plan aceita no maximo {MAX_SETS} series.")
    return [_normalize_set(i, s) for i, s in enumerate(plan, start=1)]
