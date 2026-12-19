"""Carga e tempo do plano por serie do motor de forca (#508, entrega 2).

Python puro. So CONSOME os donos: Epley/RIR (`domain/e1rm`), arredondamento ao
passo (`progression_engine.round_to_equipment_step`) e tempo
(`periodization/time_estimate`). Nenhuma formula ou constante nova.
Entrada: o formato canonico de `set_plan.normalize_set_plan`.

Cluster (#508 E6): uma carga so por serie, igual em todos os blocos, por este mesmo caminho;
o RPE x reps usa as reps TOTAIS da serie (`reps_max`), leitura conservadora (carga de serie continua).

Serie ancora: a primeira `top_set`; sem ela, na piramide, a serie de maior carga
(`load_kg`, senao `load_pct`; empate = a primeira). Sem nenhuma das duas, nao ha ancora.

Progressao da ancora (#508, entrega 5a): a ancora em % da PROPRIA ancora (ex.: top set
100% `anchor`) sai do e1RM atual pela regra RPE x reps da propria serie (`_from_rpe`),
arredondada ao passo; o `load_pct` dela nao entra. Sem e1RM (ou sem RPE), fica `None`.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Optional, Sequence

from ...periodization.time_estimate import REST_WHEN_UNDEFINED_SECONDS, reps_execution_seconds
from ..e1rm import epley_multiplier, rir_from_rpe
from ..progression_engine import LoadIncrement, round_to_equipment_step
from .set_plan import BASIS_ANCHOR, BASIS_E1RM, TYPE_PYRAMID, TYPE_TOP_SET


def anchor_index(set_plan: Sequence[dict[str, Any]]) -> Optional[int]:
    """Indice (0-based) da serie ancora, ou `None`."""
    for i, s in enumerate(set_plan):
        if s.get("type") == TYPE_TOP_SET:
            return i
    pyramid = [(i, s) for i, s in enumerate(set_plan) if s.get("type") == TYPE_PYRAMID]
    if not pyramid:
        return None
    return max(pyramid, key=lambda p: (p[1].get("load_kg") or p[1].get("load_pct") or 0, -p[0]))[0]


def _round(value: float, increment: LoadIncrement) -> Optional[Decimal]:
    rounded = round_to_equipment_step(value, increment.step_kg)
    return None if rounded is None else Decimal(str(rounded))


def _from_rpe(s: dict[str, Any], e1rm: Optional[Decimal]) -> Optional[float]:
    """Carga SEM arredondar pela regra RPE x reps (topo da faixa) sobre o e1RM; `None` sem RPE/e1RM."""
    rpe, reps = s.get("rpe"), s.get("reps_max")
    if rpe is not None and reps and e1rm is not None:
        return float(e1rm) / epley_multiplier(reps, rir_from_rpe(rpe))
    return None


def from_executed_anchor(s: dict[str, Any], anchor_kg: Optional[Decimal]) -> bool:
    """A carga da serie sai de `anchor_kg` em `resolve_set_loads` (% da ancora, sem carga absoluta)?
    Com a ancora EXECUTADA, a serie ja nasce da carga real (ex.: ja reduzida no deload)."""
    return anchor_kg is not None and s.get("load_kg") is None and s.get("load_pct") is not None and s.get("load_basis") == BASIS_ANCHOR


def _from_reference(s: dict[str, Any], anchor: Optional[Decimal], e1rm: Optional[Decimal]) -> Optional[float]:
    """Carga SEM arredondar por pct/RPE; `None` sem referencia."""
    pct, basis = s.get("load_pct"), s.get("load_basis")
    if pct is not None:
        base = anchor if basis == BASIS_ANCHOR else e1rm if basis == BASIS_E1RM else None
        return None if base is None else float(pct) / 100.0 * float(base)
    return _from_rpe(s, e1rm)


def resolve_set_loads(
    set_plan: Sequence[dict[str, Any]],
    *,
    anchor_kg: Optional[Decimal] = None,
    e1rm_kg: Optional[Decimal] = None,
    increment: LoadIncrement,
) -> list[Optional[Decimal]]:
    """kg prescrito de cada serie, na ordem do plano (`None` = sem referencia).

    `load_kg` vale como absoluto (sem arredondar); % e RPE saem arredondados ao
    passo de `increment`. A serie ancora recebe o proprio `anchor_kg`; sem ele, a
    ancora sai das demais regras (em % de si mesma: RPE x reps sobre `e1rm_kg`) e as
    series `anchor` partem dela."""
    idx = anchor_index(set_plan)
    anchor = Decimal(str(anchor_kg)) if anchor_kg is not None else None
    e1rm = Decimal(str(e1rm_kg)) if e1rm_kg is not None else None
    out: list[Optional[Decimal]] = [None] * len(set_plan)
    if idx is not None:
        a = set_plan[idx]
        if anchor is not None:
            out[idx] = anchor
        elif a.get("load_kg") is not None:
            out[idx] = Decimal(str(a["load_kg"]))
            anchor = out[idx]
        else:
            # Ancora em % de si mesma nao tem referencia: sai do e1RM pelo RPE x reps dela.
            ref = _from_rpe(a, e1rm) if a.get("load_basis") == BASIS_ANCHOR else _from_reference(a, None, e1rm)
            out[idx] = None if ref is None else _round(ref, increment)
            anchor = out[idx]
    for i, s in enumerate(set_plan):
        if i == idx:
            continue
        if s.get("load_kg") is not None:
            out[i] = Decimal(str(s["load_kg"]))
            continue
        ref = _from_reference(s, anchor, e1rm)
        out[i] = None if ref is None else _round(ref, increment)
    return out


def estimate_set_plan_seconds(set_plan: Sequence[dict[str, Any]], *, peak_contraction_seconds: Any = None) -> int:
    """Soma, por serie, execucao do topo da faixa de reps + descanso da serie
    (`rest_seconds`; ausente = `REST_WHEN_UNDEFINED_SECONDS`, como a estimativa
    do Modelo). O `tempo` (cadencia) e texto livre e o dono do tempo nao tem regra
    para ele: nao entra na conta. Cluster (#508 E6): execucao das reps de cada bloco
    (o total, `reps_max`) + `(blocks - 1) x intra_rest_seconds` + descanso da serie."""
    return sum(
        reps_execution_seconds(s["reps_max"], peak_contraction_seconds)
        + _cluster_intra_rest_seconds(s.get("cluster"))
        + int(s.get("rest_seconds", REST_WHEN_UNDEFINED_SECONDS))
        for s in set_plan
    )


def _cluster_intra_rest_seconds(cluster: Optional[dict[str, Any]]) -> int:
    """Descanso entre os blocos do cluster (0 sem cluster)."""
    return 0 if not cluster else (int(cluster["blocks"]) - 1) * int(cluster["intra_rest_seconds"])
