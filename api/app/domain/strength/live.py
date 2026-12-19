"""Sessao ao vivo do motor de forca (#508, entrega 4): a PROXIMA serie do plano.

Dono da regra "back-off ao vivo": a serie ancora do plano (`anchor_index`) vale pela carga
EXECUTADA (nao pela prevista) e as series `load_basis=anchor` partem dela, arredondadas ao
passo do equipamento (mesmo `LoadIncrement` da geracao). Progressao (entrega 5a): a carga
prevista e recalculada a cada requisicao com o e1RM ATUAL do par (`e1rm_kg`, lido pela rota);
sem e1RM (ou leitura falha) vale a carga congelada na ficha. Python puro; so CONSOME `prescription`, `generation`,
`set_plan` e `deload` (plano e carga da sessao de deload, #508 E5b). `workout_sessions.py` so chama `next_planned_set` / `next_set_load_from_plan`.

A i-esima serie registrada (tipos do vocabulario do registro que o PLANO usa,
`generation.LOGGED_SET_TYPES`) corresponde ao i-esimo item do plano; series de outros tipos
(laboral, tecnica) nao contam. Teto de carga do par, teto de RPE e dor valem como no motor padrao.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from decimal import Decimal
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence

from ...date_helpers import to_date
from ...set_types import WARMUP, WORKING
from ..deload import deload_kept_set_indices, deload_load_kg, deload_session_plan, deload_set_plan
from ..next_set_load import REASON_RULE_MATCHED, NextSetLoad, SetFacts, derived_direction, pain_next_set_load
from ..progression_engine import HOLD, cap_load_to_ceiling
from .generation import cap_rpe, cap_set_plan_rpe, cluster_field, increment_for_step, logged_set_type, reps_prefill
from .prescription import anchor_index, from_executed_anchor, resolve_set_loads
from .set_plan import SET_TYPE_LABELS, normalize_set_plan

@dataclass(frozen=True)
class PlannedNextSetLoad(NextSetLoad):
    """`NextSetLoad` com a POSICAO da proxima serie no plano (`plan_index`, 0-based): o
    cliente nao conta series, so le o indice pronto."""

    plan_index: Optional[int] = None
    # Cluster da serie (#508 E6): so entra no payload quando a serie tem, para a tela guiar os blocos.
    cluster: Optional[dict[str, Any]] = None

    def to_dict(self) -> dict[str, Any]:
        return {**super().to_dict(), "plan_index": self.plan_index, **({"cluster": self.cluster} if self.cluster else {})}


def e1rm_window_end(local_date: Any, started_at: Any) -> Optional[date]:
    """Ultimo dia da janela do e1RM ATUAL da sessao: a vespera do dia da sessao (`local_date`, fuso
    do usuario; sem ele, a data de `started_at`). A carga recalcula no INICIO da sessao, entao as
    series da propria sessao nao mexem no e1RM. Aceita `date`, `datetime` ou string ISO; sem data
    legivel -> `None` (a rota cai na carga congelada). Limite: duas sessoes no mesmo dia nao se enxergam."""
    day = to_date(local_date) or to_date(started_at)
    return None if day is None else day - timedelta(days=1)


def _decimal(value: Any) -> Optional[Decimal]:
    if value in (None, ""):
        return None
    d = Decimal(str(value))
    return d if d > 0 else None


def _json(value: Any) -> Any:
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8", errors="replace")
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return None
    return value


def session_plan(set_plan: Sequence[dict[str, Any]], deload: bool = False) -> list[dict[str, Any]]:
    """Plano como a sessao o executa: o de deload (dono `deload.deload_set_plan`) ou o proprio."""
    return deload_set_plan(set_plan) if deload else list(set_plan)


def read_plan(set_plan_json: Any, prescription_json: Any = None) -> tuple[list[dict[str, Any]], list[Optional[float]]]:
    """`set_plan` canonico (`[]` se ausente/invalido) e as cargas PREVISTAS congeladas por serie
    (`prescription_json.series[].load_kg`, `None` onde faltam)."""
    try:
        plan = normalize_set_plan(_json(set_plan_json))
    except ValueError:
        return [], []
    presc = _json(prescription_json)
    series = presc.get("series") if isinstance(presc, Mapping) else None
    frozen = [(s or {}).get("load_kg") if isinstance(s, Mapping) else None for s in (series or [])]
    return plan, [*frozen, *[None] * (len(plan) - len(frozen))][: len(plan)]


def next_planned_set(
    set_plan: Sequence[dict[str, Any]],
    recorded: Sequence[Mapping[str, Any]],
    *,
    frozen_loads: Sequence[Any] = (),
    e1rm_kg: Any = None,
    step_kg: Any = None,
    max_load_kg: Any = None,
    rpe_ceiling: Any = None,
    deload: bool = False,
) -> Optional[dict[str, Any]]:
    """Proxima serie do plano. `recorded` = series ja registradas do exercicio na sessao, em
    ordem (`weight_kg`, `set_type`). Devolve `index`, `type`, `logged_set_type`, `reps_min`,
    `reps_max`, `rpe`, `rest_seconds`, `load_kg` (float ou `None` sem referencia),
    `anchor_executed_kg` (carga real da ancora, ou `None`) e `cluster` (so se a serie tem; a serie
    com cluster e 1 posicao do plano, registrada numa linha com as reps totais); `None` com o plano concluido.
    A carga nunca passa de `max_load_kg` (teto do par); o RPE do plano e cortado pelo teto de
    RPE (`rpe_ceiling`) ANTES da carga, como na geracao (a ancora pelo RPE x reps usa o RPE cortado).
    Deload (#508 E5b): o plano de deload (series cortadas, RPE do deload); a carga e a prevista do
    plano normal, no teto do par e depois no fator do deload (a ordem da ficha), exceto a que sai da
    ancora executada (ja reduzida; predicado do dono `prescription.from_executed_anchor`)."""
    load_plan = cap_set_plan_rpe(set_plan, rpe_ceiling)[0]
    frozen = [*frozen_loads, *[None] * (len(load_plan) - len(frozen_loads))]
    if deload:
        kept = deload_kept_set_indices(load_plan)
        load_plan, frozen = [load_plan[i] for i in kept], [frozen[i] for i in kept]
    plan = deload_session_plan(load_plan) if deload else load_plan
    idx, matched = _align(recorded, plan)
    if not plan or idx >= len(plan):
        return None
    a_idx = anchor_index(plan)
    anchor = _decimal(matched[a_idx].get("weight_kg")) if a_idx in matched else None
    e1rm = _decimal(e1rm_kg)
    increment = increment_for_step(step_kg)
    load = resolve_set_loads(load_plan, anchor_kg=anchor, e1rm_kg=e1rm, increment=increment)[idx]
    if load is None:
        load = _decimal(frozen[idx])
    # Teto ANTES do fator, como a ficha (`services`: series no teto, depois `deload_series`).
    load = cap_load_to_ceiling(load, max_load_kg)
    if deload and not from_executed_anchor(load_plan[idx], anchor):
        load = _decimal(deload_load_kg(load, increment.step_kg))
    s = plan[idx]
    return {
        "index": idx,
        "type": s["type"],
        "logged_set_type": logged_set_type(s["type"]),
        "reps_min": s["reps_min"],
        "reps_max": s["reps_max"],
        "reps_prefill": reps_prefill(s),
        "rpe": s.get("rpe"),
        "rest_seconds": s.get("rest_seconds"),
        "load_kg": None if load is None else float(load),
        "anchor_executed_kg": None if anchor is None else float(anchor),
        **cluster_field(s),
    }


def recorded_through(rows: Sequence[Mapping[str, Any]], current: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """Series que contam para a proxima do plano apos `current`: as de `set_number` menor
    e a propria `current` (edicao de serie que nao e a ultima nao ve as posteriores)."""
    n = current["set_number"]
    return sorted([*(r for r in rows if r["set_number"] < n), current], key=lambda r: r["set_number"])


def planned_rpe_for_set(
    set_plan: Sequence[dict[str, Any]],
    rows: Sequence[Mapping[str, Any]],
    set_number: int,
    *,
    ceiling: Any = None,
    deload: bool = False,
) -> Optional[float]:
    """RPE planejado da serie `set_number`: o da posicao dela entre as registradas anteriores,
    cortado pelo teto de seguranca (`ceiling`); `None` sem plano ou sem RPE na posicao. Deload: o do plano de deload."""
    set_plan = session_plan(set_plan, deload)
    position = plan_position([r for r in rows if r["set_number"] < set_number], set_plan)
    rpe = set_plan[position].get("rpe") if 0 <= position < len(set_plan) else None
    return cap_rpe(rpe, ceiling)


def cluster_set_numbers(
    set_plan: Sequence[dict[str, Any]], rows: Sequence[Mapping[str, Any]], *, deload: bool = False
) -> set[Any]:
    """#508 E6: `set_number` das series registradas (`rows`, confirmadas, em qualquer ordem) que
    ocupam uma posicao do plano da SESSAO (`session_plan`, ja com o deload) com `cluster`. Mesma
    contagem de posicao do Modo Treino (`_align`): so a serie casada com o item (tipo igual) conta;
    aquecimento, tipo que nao casa, serie alem do plano e item sem plano ficam fora."""
    plan = session_plan(set_plan, deload)
    if not plan:
        return set()
    _, matched = _align(sorted(rows, key=lambda r: r["set_number"]), plan)
    return {r["set_number"] for i, r in matched.items() if plan[i].get("cluster") and r.get("set_type") != WARMUP}


def next_set_load_from_plan(
    set_plan: Sequence[dict[str, Any]],
    recorded: Sequence[Mapping[str, Any]],
    *,
    executed_kg: Any,
    step_kg: Any,
    frozen_loads: Sequence[Any] = (),
    e1rm_kg: Any = None,
    max_load_kg: Any = None,
    rpe_ceiling: Any = None,
    set_type: Any = None,
    reps: Any = None,
    joint_pain: Any = None,
    muscle_pain: Any = None,
    load_convention: Any = None,
    deload: bool = False,
) -> Optional[PlannedNextSetLoad]:
    """`NextSetLoad` (formato do Modo Treino) da proxima serie do plano, com `plan_index`;
    `None` com o plano concluido. `direction` pela comparacao com `executed_kg` (a serie
    recem-registrada). Dor na serie de trabalho recem-registrada: a mesma regra do motor padrao
    (dono `next_set_load`: reduzir um passo), antes do plano."""
    nxt = next_planned_set(
        set_plan, recorded, frozen_loads=frozen_loads, e1rm_kg=e1rm_kg, step_kg=step_kg, max_load_kg=max_load_kg,
        rpe_ceiling=rpe_ceiling, deload=deload,
    )
    if nxt is None:
        return None
    planned_rpe = cap_rpe(nxt["rpe"], rpe_ceiling)
    step = increment_for_step(step_kg)
    executed = _decimal(executed_kg) or Decimal(0)
    load = nxt["load_kg"]
    pain = (
        pain_next_set_load(
            SetFacts(
                set_type=set_type,
                reps=reps,
                weight_kg=executed_kg,
                step_kg=step.step_kg,
                load_convention=load_convention,
                joint_pain=joint_pain,
                muscle_pain=muscle_pain,
            )
        )
        if set_type == WORKING
        else None
    )
    if pain is not None:
        # Dor: o menor entre a carga de dor (executada - um passo) e a do plano, no teto do par.
        if pain.load_kg is not None and load is not None:
            load = min(pain.load_kg, load)
        elif pain.load_kg is not None:
            load = pain.load_kg
        capped = cap_load_to_ceiling(None if load is None else Decimal(str(load)), max_load_kg)
        load = None if capped is None else float(capped)
        return PlannedNextSetLoad(
            **{**pain.__dict__, "load_kg": load, "direction": derived_direction(load, executed), "planned_rpe": planned_rpe},
            plan_index=nxt["index"],
            cluster=nxt.get("cluster"),
        )
    return PlannedNextSetLoad(
        plan_index=nxt["index"],
        cluster=nxt.get("cluster"),
        direction=derived_direction(load, executed) if load is not None else HOLD,
        load_kg=load,
        reason=REASON_RULE_MATCHED,
        executed_kg=float(executed),
        step_kg=float(step.step_kg),
        planned_rpe=planned_rpe,
        rule_text=f"Série {nxt['index'] + 1} do plano: {SET_TYPE_LABELS[nxt['type']]}",
    )


def next_load_after_confirmed(
    set_plan: Sequence[dict[str, Any]],
    confirmed: Sequence[Mapping[str, Any]],
    *,
    frozen_loads: Sequence[Any] = (),
    e1rm_kg: Any = None,
    step_kg: Any = None,
    max_load_kg: Any = None,
    rpe_ceiling: Any = None,
    load_convention: Any = None,
    deload: bool = False,
) -> Optional[PlannedNextSetLoad]:
    """Releitura da sessao (GET): a mesma proxima serie do POST (`next_set_load_from_plan`), tendo
    como serie recem-registrada a ULTIMA confirmada (carga, tipo, reps e dor dela). Sem serie
    confirmada: a primeira do plano."""
    last = confirmed[-1] if confirmed else {}
    return next_set_load_from_plan(
        set_plan,
        confirmed,
        executed_kg=last.get("weight_kg"),
        step_kg=step_kg,
        frozen_loads=frozen_loads,
        e1rm_kg=e1rm_kg,
        max_load_kg=max_load_kg,
        rpe_ceiling=rpe_ceiling,
        set_type=last.get("set_type"),
        reps=last.get("reps"),
        joint_pain=last.get("joint_pain"),
        muscle_pain=last.get("muscle_pain"),
        load_convention=load_convention,
        deload=deload,
    )


def _align(recorded: Sequence[Mapping[str, Any]], set_plan: Sequence[Mapping[str, Any]]) -> tuple[int, dict[int, Mapping[str, Any]]]:
    """Alinha, em ordem, as series registradas ao plano (UNICA contagem de posicao). Para cada
    registrada de tipo usado pelo plano: se ela nao e aquecimento, os itens de aquecimento
    pendentes do plano ficam pulados (usuario pulou o aquecimento); depois ela consome o item
    atual. Tipo que nao casa com o item atual (ex.: back-off antes da top set) AINDA consome o
    item (mantem a contagem antiga), mas nao vira a ancora: so o casamento exato entra no mapa.
    Tipo que o plano nao usa nao conta. Devolve (ponteiro final, {indice do plano: serie casada})."""
    types = [logged_set_type(s["type"]) for s in set_plan]
    used, ptr, matched = set(types), 0, {}
    for r in recorded:
        t = r.get("set_type")
        if t not in used:
            continue
        if t == WARMUP and ptr < len(types) and types[ptr] != WARMUP:
            continue  # aquecimento extra alem dos do plano: nao consome a serie de trabalho
        while t != WARMUP and ptr < len(types) and types[ptr] == WARMUP:
            ptr += 1
        if ptr >= len(types):
            break
        if types[ptr] == t:
            matched[ptr] = r
        ptr += 1
    return ptr, matched


def plan_position(recorded: Sequence[Mapping[str, Any]], set_plan: Sequence[Mapping[str, Any]]) -> int:
    """Posicao (0-based) da proxima serie no plano: ver `_align`."""
    return _align(recorded, set_plan)[0]
