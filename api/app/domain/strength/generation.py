"""Geracao da ficha do motor de forca (#508, entrega 4).

Dono do corte por recuperacao, do tipo da serie registrada e da montagem do item de
ficha a partir do item do Modelo. Python puro; so CONSOME `set_plan`, `prescription`
(cargas por serie), `set_types` (vocabulario do registro) e `progression_engine`
(passo do equipamento). Rotas e servicos so chamam `build_strength_item`.

Carga: ancora (RPE x reps dela, entrega 5a) e demais series pelo e1RM do historico (`e1rm_kg`); sem e1RM a carga
prevista de cada serie fica `None` e o usuario digita. O back-off ao vivo (carga sobre o
que foi feito na ancora) e da entrega da sessao: aqui o congelado e a carga PREVISTA.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Mapping, Optional, Sequence

from ... import set_types
from ..progression_engine import LoadIncrement, cap_load_to_ceiling, load_increment, set_effort_target
from ..training_safety import REASON_EQUIPMENT_SAFETY, Clamp
from . import ENGINE_STRENGTH_V1
from .prescription import anchor_index, resolve_set_loads
from .set_plan import (
    TYPE_BACK_OFF,
    TYPE_PYRAMID,
    TYPE_TOP_SET,
    TYPE_WARMUP,
    TYPE_WORK,
    derive_item_fields,
    normalize_set_plan,
)

# Versao gravada em `workout_plan_exercises.engine_version` do snapshot de forca.
# .2 (entrega 5a): a ancora em % de si mesma passa a ter carga (RPE x reps sobre o e1RM).
# E6 (cluster) nao sobe a versao: plano sem cluster gera a mesma saida; o cluster e entrada nova.
ENGINE_VERSION = f"{ENGINE_STRENGTH_V1}.2"

# Tipo da serie do plano -> `exercise_sets.set_type` da serie registrada.
LOGGED_SET_TYPES = {
    TYPE_WARMUP: set_types.WARMUP,
    TYPE_TOP_SET: set_types.WORKING,
    TYPE_WORK: set_types.WORKING,
    TYPE_PYRAMID: set_types.WORKING,
    TYPE_BACK_OFF: set_types.BACKOFF,
}


def logged_set_type(plan_type: str) -> str:
    """`set_type` da serie registrada para o tipo do plano (`ValueError` se desconhecido)."""
    try:
        return LOGGED_SET_TYPES[plan_type]
    except KeyError:
        raise ValueError(f"tipo de serie desconhecido: {plan_type!r}.") from None


def work_sets_count(set_plan: Sequence[dict[str, Any]]) -> int:
    """Series de trabalho (tudo que nao e aquecimento)."""
    return sum(1 for s in set_plan if s["type"] != TYPE_WARMUP)


def cut_set_plan_for_recovery(set_plan: Sequence[dict[str, Any]], allowed_work_sets: Optional[int]) -> list[dict[str, Any]]:
    """Corta series de TRABALHO do fim ate sobrar `allowed_work_sets` (minimo 1).
    Nunca corta aquecimento nem a ancora; `None` ou >= o atual = plano intacto."""
    plan = list(set_plan)
    if allowed_work_sets is None:
        return plan
    keep = max(1, int(allowed_work_sets))
    anchor = anchor_index(plan)
    drop: set[int] = set()
    excess = work_sets_count(plan) - keep
    for i in range(len(plan) - 1, -1, -1):
        if excess <= 0:
            break
        if i != anchor and plan[i]["type"] != TYPE_WARMUP:
            drop.add(i)
            excess -= 1
    return [s for i, s in enumerate(plan) if i not in drop]


def cap_rpe(rpe: Any, ceiling: Any) -> Any:
    """RPE do plano cortado pelo teto de seguranca (o do par, ja composto com a recuperacao);
    sem teto ou sem RPE, como veio. O corte e do dono `progression_engine.set_effort_target`."""
    if rpe is None or ceiling is None:
        return rpe
    capped = set_effort_target(ceiling, rpe)
    return rpe if capped == Decimal(str(rpe)) else float(capped)


def cap_set_plan_rpe(
    set_plan: Sequence[dict[str, Any]], ceiling: Any
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """`set_plan` com o RPE de cada serie cortado pelo teto, e os `safety_clamps` do corte
    (mesmo formato do motor padrao: `Clamp` do `training_safety`)."""
    plan: list[dict[str, Any]] = []
    clamps: list[dict[str, Any]] = []
    for s in set_plan:
        capped = cap_rpe(s.get("rpe"), ceiling)
        if capped != s.get("rpe"):
            clamps.append(Clamp("rpe_target", s["rpe"], capped, REASON_EQUIPMENT_SAFETY).to_dict())
            s = {**s, "rpe": capped}
        plan.append(s)
    return plan, clamps


def increment_for_step(step_kg: Any) -> LoadIncrement:
    """Passo do equipamento (`equipment.load_increment_kg`; `None` = default do motor)."""
    return load_increment(is_compound=True, load_increment_kg=step_kg)


# Reps pre-preenchidas na serie ao vivo: o TOPO da faixa (regra de prescricao, so aqui).
REPS_PREFILL_FIELD = "reps_max"


def reps_prefill(plan_item: Any) -> Any:
    """Reps que o Modo Treino pre-preenche para a serie do plano (`series[].reps_prefill`)."""
    return plan_item[REPS_PREFILL_FIELD]


def _series(plan: Sequence[dict[str, Any]], loads: Sequence[Optional[Decimal]]) -> list[dict[str, Any]]:
    return [
        {
            "type": s["type"],
            "logged_set_type": logged_set_type(s["type"]),
            "reps_min": s["reps_min"],
            "reps_max": s["reps_max"],
            "reps_prefill": reps_prefill(s),
            "rpe": s.get("rpe"),
            "rest_seconds": s.get("rest_seconds"),
            "load_kg": None if load is None else float(load),
            "load_basis": s.get("load_basis"),
            "load_pct": s.get("load_pct"),
            **cluster_field(s),
        }
        for s, load in zip(plan, loads)
    ]


def cluster_field(s: Mapping[str, Any]) -> dict[str, Any]:
    """`{"cluster": ...}` so quando a serie tem cluster (#508 E6): sem cluster, a saida fica identica."""
    return {"cluster": dict(s["cluster"])} if s.get("cluster") else {}


def anchor_load(plan: Sequence[dict[str, Any]], loads: Sequence[Optional[Decimal]]) -> Optional[Decimal]:
    """Carga da ancora; sem ancora (ex.: series iguais), a da primeira serie de trabalho com carga."""
    idx = anchor_index(plan)
    if idx is not None:
        return loads[idx]
    return next((load for s, load in zip(plan, loads) if s["type"] != TYPE_WARMUP and load is not None), None)


def build_strength_item(
    set_plan: Any,
    *,
    allowed_work_sets: Optional[int] = None,
    e1rm_kg: Any = None,
    step_kg: Any = None,
    max_load_kg: Any = None,
    rpe_ceiling: Any = None,
) -> Optional[dict[str, Any]]:
    """Item de ficha de forca a partir do `set_plan` do item do Modelo; `None` sem plano
    de trabalho. Devolve `set_plan` (cortado), `sets_count`/`reps_target`/`rpe_target`/
    `rest_seconds` (de `derive_item_fields`), `load_target_kg` (ancora) e `series` (por
    serie: type, logged_set_type, reps_min/max, rpe, rest_seconds, load_kg previsto,
    load_basis, load_pct) e `safety_clamps` (corte do RPE pelo teto, `rpe_ceiling`). A carga
    prevista nunca passa do teto de carga do par (`max_load_kg`, `cap_load_to_ceiling`)."""
    plan, clamps = cap_set_plan_rpe(
        cut_set_plan_for_recovery(normalize_set_plan(set_plan), allowed_work_sets), rpe_ceiling
    )
    derived = derive_item_fields(plan)
    if derived is None:
        return None
    e1rm = Decimal(str(e1rm_kg)) if e1rm_kg not in (None, "") and float(e1rm_kg) > 0 else None
    loads = [
        cap_load_to_ceiling(load, max_load_kg)
        for load in resolve_set_loads(plan, e1rm_kg=e1rm, increment=increment_for_step(step_kg))
    ]
    anchor = anchor_load(plan, loads)
    return {
        "set_plan": plan,
        **derived,
        "load_target_kg": None if anchor is None else float(anchor),
        "series": _series(plan, loads),
        "safety_clamps": clamps,
    }
