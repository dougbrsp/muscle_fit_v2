"""Plano por serie do item do Modelo com motor de forca (#508, entrega 1).

Dono do FORMATO e dos limites; sem regra de progressao (entrega 5). Python puro.

Cada serie: `type`, carga relativa (`load_pct` + `load_basis`) OU `load_kg`
(nunca os dois, e uma das duas), `reps_min`/`reps_max`, e opcionais `rpe`,
`rest_seconds`, `tempo`, `note` e `cluster` (#508 E6). A forma canonica so traz as
chaves preenchidas, em ordem fixa.

Cluster (#508 E6): `cluster = {blocks, reps_per_block, intra_rest_seconds}` divide a serie
em blocos com descanso curto entre eles. O `type` vale como sempre (ancora, carga, tipo
registrado); a serie e registrada numa linha com as reps TOTAIS e conta como 1 serie de
trabalho. Na forma canonica `reps_min = reps_max = blocks x reps_per_block` (o dono deriva;
reps enviadas pelo cliente sao substituidas). O RPE-alvo vale para o ultimo bloco.
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Optional

from ..prescription_limits import REST_SECONDS_FIELD_MAX, REST_SECONDS_FIELD_MIN
from ..training_history import compose_rpe_target, rpe_target_scale

TYPE_WARMUP = "warmup"
TYPE_TOP_SET = "top_set"
TYPE_BACK_OFF = "back_off"
TYPE_PYRAMID = "pyramid"
TYPE_WORK = "work"  # serie de trabalho neutra (ex.: "Series iguais")
SET_TYPES = (TYPE_WARMUP, TYPE_TOP_SET, TYPE_BACK_OFF, TYPE_PYRAMID, TYPE_WORK)

BASIS_ANCHOR = "anchor"
BASIS_E1RM = "e1rm"
LOAD_BASES = (BASIS_ANCHOR, BASIS_E1RM)

MAX_SETS = 12
LOAD_PCT_MIN = 10.0
LOAD_PCT_MAX = 150.0
LOAD_KG_MIN = 0.5  # piso da carga absoluta (kg); 0 nao e carga
LOAD_KG_MAX = 1000.0
REPS_MIN = 1
REPS_MAX = 30
REST_SECONDS_MIN = REST_SECONDS_FIELD_MIN
REST_SECONDS_MAX = REST_SECONDS_FIELD_MAX
TEMPO_MAX_LEN = 16
NOTE_MAX_LEN = 200
# Cluster (#508 E6, default de desenho revisavel): 2 a 6 blocos de 1 a 5 reps (total <= REPS_MAX),
# 5 a 60 s de descanso entre blocos.
CLUSTER_BLOCKS_MIN = 2
CLUSTER_BLOCKS_MAX = 6
CLUSTER_REPS_PER_BLOCK_MIN = 1
CLUSTER_REPS_PER_BLOCK_MAX = 5
CLUSTER_INTRA_REST_SECONDS_MIN = 5
CLUSTER_INTRA_REST_SECONDS_MAX = 60
CLUSTER_FIELDS = ("blocks", "reps_per_block", "intra_rest_seconds")

# Ordem das chaves na forma canonica.
FIELDS = (
    "type", "load_pct", "load_basis", "load_kg", "reps_min", "reps_max", "rpe", "rest_seconds", "tempo", "note", "cluster",
)


SET_TYPE_LABELS = {
    TYPE_WARMUP: "Aquecimento",
    TYPE_TOP_SET: "Top set",
    TYPE_BACK_OFF: "Back-off",
    TYPE_PYRAMID: "Pirâmide",
    TYPE_WORK: "Trabalho",
}
LOAD_BASIS_LABELS = {BASIS_ANCHOR: "Âncora", BASIS_E1RM: "e1RM"}


def derive_item_fields(plan: Any) -> Optional[dict[str, Any]]:
    """Campos de nivel de item derivados do `set_plan` (#508, entrega 3), so das
    series de TRABALHO (sem `warmup`); `None` se nao ha plano ou so ha aquecimento.

    - `sets_count`: numero de series de trabalho.
    - `reps_target`: `"n"` se todas iguais, senao `"menor reps_min-maior reps_max"`
      (pirâmide 8..2 -> `"2-8"`): a faixa cobre o plano inteiro.
    - `rpe_target`: rampa por serie (`"7-8-9"`, dono `compose_rpe_target`) so se TODA
      serie de trabalho tem `rpe`; senao `None` (rampa parcial mentiria).
    - `rest_seconds`: o primeiro nao nulo entre as series de trabalho (`None` se nenhuma tem).
    """
    work = [s for s in normalize_set_plan(plan) if s["type"] != TYPE_WARMUP]
    if not work:
        return None
    lo, hi = min(s["reps_min"] for s in work), max(s["reps_max"] for s in work)
    rpes = [s.get("rpe") for s in work]
    return {
        "sets_count": len(work),
        "reps_target": str(lo) if lo == hi else f"{lo}-{hi}",
        "rpe_target": compose_rpe_target(rpes) if all(r is not None for r in rpes) else None,
        "rest_seconds": next((s["rest_seconds"] for s in work if s.get("rest_seconds") is not None), None),
    }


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


def cluster_total_reps(cluster: Mapping[str, Any]) -> int:
    """Reps totais da serie com cluster (as registradas numa linha)."""
    return int(cluster["blocks"]) * int(cluster["reps_per_block"])


def _normalize_cluster(n: int, raw: Any) -> dict[str, int]:
    if not isinstance(raw, Mapping) or set(raw) != set(CLUSTER_FIELDS):
        _fail(n, f"cluster deve ter exatamente {', '.join(CLUSTER_FIELDS)}.")
    out = {
        "blocks": _int(n, "cluster.blocks", raw["blocks"], CLUSTER_BLOCKS_MIN, CLUSTER_BLOCKS_MAX),
        "reps_per_block": _int(
            n, "cluster.reps_per_block", raw["reps_per_block"], CLUSTER_REPS_PER_BLOCK_MIN, CLUSTER_REPS_PER_BLOCK_MAX
        ),
        "intra_rest_seconds": _int(
            n, "cluster.intra_rest_seconds", raw["intra_rest_seconds"],
            CLUSTER_INTRA_REST_SECONDS_MIN, CLUSTER_INTRA_REST_SECONDS_MAX,
        ),
    }
    if cluster_total_reps(out) > REPS_MAX:
        _fail(n, f"cluster passa de {REPS_MAX} reps no total.")
    return out


def _normalize_set(n: int, raw: Any) -> dict[str, Any]:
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
        if not LOAD_KG_MIN <= k <= LOAD_KG_MAX:
            _fail(n, f"load_kg deve ficar entre {LOAD_KG_MIN:g} e {LOAD_KG_MAX:g}.")
        out["load_kg"] = k

    if raw.get("cluster") is not None:
        out["cluster"] = _normalize_cluster(n, raw["cluster"])
        lo = hi = cluster_total_reps(out["cluster"])  # reps do cliente substituidas pelo total
    else:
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
