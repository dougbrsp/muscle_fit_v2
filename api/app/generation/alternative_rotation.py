"""Rotacao SEMANAL das alternativas de exercicio por posicao do slot (issue #356).

DONO da regra: cada posicao (card) de um slot de Modelo por equipamento aceita
ate `MAX_OPTIONS` opcoes de exercicio (a opcao 1 e o par `mapping_id` /
`equipment_id` do proprio item; as opcoes 2 e 3 vem em `alternatives`); cada
ficha gerada usa UMA, em rotacao pela ordem cadastrada, uma opcao por semana
(segunda a domingo). Semana 1 = a da primeira ficha salva do usuario com o
Modelo (sem ficha, a semana da propria geracao).

Python puro: sem banco, sem FastAPI, sem relogio (datas chegam por parametro).
Issue #483: a geracao pode receber a semana escolhida (`week_option_index`,
`offered_weeks`, `week_reference`, `cycle_length`); a base nao muda.

Quem consome: `mode_b.py` (escolha da opcao e auditoria; base e dia da ficha
para a rota `GET /workout-plan-templates/{id}/rotation-weeks`), `freeze_mode_b.py`,
`plan_goal_stamp.py` e `engine_service.py` (reconhecer a linha da ficha como
uma das opcoes da posicao). Nenhum deles reimplementa indice, ordem ou formato.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from math import lcm
from typing import Any, Mapping, Optional

from ..domain.set_measures import normalize_measure

MAX_OPTIONS = 3  # opcoes por posicao (a do item + ate 2 alternativas)
DAYS_PER_WEEK = 7
# #483: teto da semana escolhida na geracao. A semana cresce com o tempo desde a
# primeira ficha (semana 105 = 2 anos), entao o teto e largo (~38 anos); nao e o ciclo.
MAX_ROTATION_WEEK = 2000
NO_ROTATION_CYCLE = 1  # ciclo de um Modelo sem posicao com alternativas
ROTATION_SOURCE_AUTO = "auto"  # semana calculada pela data da ficha
ROTATION_SOURCE_USER = "user"  # semana escolhida pelo usuario na geracao

# Auditoria: chave propria do `generation_audit` (nao entra em `substitutions[]`).
KIND_ALTERNATIVE_ROTATION = "ALTERNATIVE_ROTATION"
REASON_WEEKLY_ROTATION = "WEEKLY_ROTATION"  # a prevista da semana foi usada
REASON_OPTION_UNAVAILABLE_IN_GYM = "OPTION_UNAVAILABLE_IN_GYM"  # prevista fora da academia
REASON_OPTION_TAKEN_IN_SLOT = "OPTION_TAKEN_IN_SLOT"  # prevista ja usada em outra posicao

# Rotulos em portugues dos motivos (a tela so os le, via `export_for_frontend`).
REASON_LABELS = {
    REASON_WEEKLY_ROTATION: "Rotação da semana",
    REASON_OPTION_UNAVAILABLE_IN_GYM: "Opção prevista indisponível na academia",
    REASON_OPTION_TAKEN_IN_SLOT: "Opção prevista já usada em outra posição",
}

Pair = tuple[int, int]  # (mapping_id, equipment_id)

# #507: parametros proprios que cada alternativa (opcoes 2 e 3) pode trazer alem
# do par; ausente/nulo herda do item. A opcao 1 sao as colunas do item. O
# motor de progressao nao muda: as reps seguem vindo dele.
OPTION_PARAM_FIELDS = ("sets_count", "rpe_target", "rest_seconds", "measure", "time_window_seconds")
# Subconjunto que o planejado do dashboard le da opcao casada (series e RPE).
PLANNED_PARAM_FIELDS = ("sets_count", "rpe_target")
# Minimo de series de uma opcao com `sets_count` proprio (o mesmo do item de equipamento).
OPTION_SETS_MIN = 1


def week_monday(day: date | datetime) -> date:
    """Segunda-feira da semana (segunda a domingo) de `day`."""
    d = day.date() if isinstance(day, datetime) else day
    return d - timedelta(days=d.weekday())


def rotation_week(base_day: Optional[date | datetime], plan_day: date | datetime) -> int:
    """Numero da semana da rotacao (1 na semana da base). Sem base (`None`) a
    data da ficha e a base. Data anterior a base: numero <= 0 (sem erro)."""
    base = plan_day if base_day is None else base_day
    return (week_monday(plan_day) - week_monday(base)).days // DAYS_PER_WEEK + 1


def week_option_index(week: int, n_options: int) -> int:
    """Indice 0-based da opcao na semana `week`: (semana - 1) modulo N; semana
    <= 0 cai por modulo (nao negativo). N <= 1 sempre da 0."""
    return (week - 1) % n_options if n_options > 1 else 0


def option_index(base_day: Optional[date | datetime], plan_day: date | datetime, n_options: int) -> tuple[int, int]:
    """`(indice 0-based da opcao da semana, numero da semana da rotacao)`."""
    week = rotation_week(base_day, plan_day)
    return week_option_index(week, n_options), week


def cycle_length(counts: Any) -> int:
    """Semanas ate a rotacao inteira se repetir: mmc do numero de opcoes de cada
    posicao (2 e 3 opcoes -> 6). Sem posicao com alternativas: `NO_ROTATION_CYCLE`."""
    rotating = [int(n) for n in counts if int(n) > 1]
    return lcm(*rotating) if rotating else NO_ROTATION_CYCLE


def cycle_position(week: int, length: int) -> int:
    """Posicao 1-based da semana no ciclo de `length` semanas."""
    return week_option_index(week, length) + 1


def rotation_week_monday(base_day: Optional[date | datetime], plan_day: date | datetime, week: int) -> date:
    """Segunda-feira da semana `week` da rotacao (base `None`: a data da ficha)."""
    base = plan_day if base_day is None else base_day
    try:
        return week_monday(base) + timedelta(weeks=week - 1)
    except OverflowError as exc:  # data perto de 9999 + semana alta
        raise ValueError("Semana da rotação fora do intervalo de datas suportado.") from exc


def _sunday(monday: date) -> date:
    try:
        return monday + timedelta(days=DAYS_PER_WEEK - 1)
    except OverflowError as exc:  # segunda em 9999-12-27 ou depois
        raise ValueError("Semana da rotação fora do intervalo de datas suportado.") from exc


def first_offered_week(week: int, length: int) -> int:
    """Semana >= 1 com a mesma posicao no ciclo que `week` (data anterior a base
    da semana <= 0, que o seletor nao aceita; as opcoes de cada posicao sao as mesmas)."""
    return cycle_position(week, length) if week < 1 else week


def offered_weeks(base_day: Optional[date | datetime], plan_day: date | datetime, length: int) -> dict[str, Any]:
    """Seletor de semana da geracao (#483): a semana padrao (a do gerador para
    `plan_day`) e `length` semanas consecutivas a partir dela, com segunda,
    domingo e posicao no ciclo. Sem rotacao (`length` <= 1): lista vazia."""
    default = first_offered_week(rotation_week(base_day, plan_day), max(length, NO_ROTATION_CYCLE))
    weeks = []
    if length > NO_ROTATION_CYCLE:
        for week in range(default, min(default + length, MAX_ROTATION_WEEK + 1)):
            monday = rotation_week_monday(base_day, plan_day, week)
            weeks.append(
                {
                    "week": week,
                    "monday": monday.isoformat(),
                    "sunday": _sunday(monday).isoformat(),
                    "cycle_position": cycle_position(week, length),
                }
            )
    return {
        "has_rotation": length > NO_ROTATION_CYCLE,
        "default_week": default,
        "cycle_length": length,
        "weeks": weeks,
    }


def week_reference(
    base_day: Optional[date | datetime], plan_day: date | datetime, chosen_week: Optional[int]
) -> dict[str, Any]:
    """`generation_audit.rotation` da ficha: semana aplicada, a segunda dela e se
    veio da data (`auto`) ou da escolha do usuario (`user`)."""
    week = rotation_week(base_day, plan_day) if chosen_week is None else int(chosen_week)
    return {
        "week": week,
        "monday": rotation_week_monday(base_day, plan_day, week).isoformat(),
        "source": ROTATION_SOURCE_AUTO if chosen_week is None else ROTATION_SOURCE_USER,
    }


def export_for_frontend() -> dict[str, Any]:
    """Espelho gerado para a tela: limite de opcoes, opcao (1-based) de cada
    semana 1..MAX_OPTIONS para N opcoes (chaves de N como texto, por ser JSON) e
    rotulos dos motivos. A semana 1 e a propria segunda-feira-base."""
    base = date(2026, 1, 5)  # segunda-feira; so a diferenca de semanas importa
    return {
        "kind": KIND_ALTERNATIVE_ROTATION,
        "max_options": MAX_OPTIONS,
        "option_by_week": {
            str(n): [
                option_index(base, base + timedelta(weeks=w), n)[0] + 1 for w in range(MAX_OPTIONS)
            ]
            for n in range(1, MAX_OPTIONS + 1)
        },
        "reason_labels": dict(REASON_LABELS),
        "option_param_fields": list(OPTION_PARAM_FIELDS),
    }


def _get(obj: Any, key: str) -> Any:
    return obj.get(key) if isinstance(obj, Mapping) else getattr(obj, key, None)


def _int_pair(entry: Any) -> Optional[Pair]:
    try:
        m, e = _get(entry, "mapping_id"), _get(entry, "equipment_id")
        return (int(m), int(e)) if m is not None and e is not None else None
    except (TypeError, ValueError, OverflowError):  # OverflowError: `Infinity` do JSON vira float inf
        return None


def _raw_alternatives(item: Any) -> list:
    value = _get(item, "alternatives")
    if value is None:
        value = _get(item, "alternatives_json")
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8", errors="replace")
    if isinstance(value, str):
        try:
            value = json.loads(value) if value.strip() else None
        except ValueError:
            return []
    return list(value) if isinstance(value, (list, tuple)) else []


def item_options(item: Any) -> list[Pair]:
    """Opcoes da posicao em ordem: opcao 1 (par do item) e depois as
    alternativas (formato da fase A: lista de `{mapping_id, equipment_id}`).
    Item sem par fixo ("o motor escolhe o exercicio") nao tem opcoes: `[]`.
    Alternativa corrompida (JSON ruim, entrada sem os dois ids) e ignorada
    por inteiro; nunca levanta. Limitado a `MAX_OPTIONS`."""
    first = _int_pair(item)
    if first is None:
        return []
    options = [first]
    for entry in _raw_alternatives(item):
        pair = _int_pair(entry)
        if pair is None:
            return [first]
        options.append(pair)
    return options[:MAX_OPTIONS]


def entry_params(entry: Any) -> dict[str, Any]:
    """Parametros proprios preenchidos de UMA alternativa (dict ou objeto);
    chave ausente ou nula = herda do item, e nao entra."""
    return {f: v for f in OPTION_PARAM_FIELDS if (v := _get(entry, f)) is not None}


def effective_param(item: Any, k: int, field: str) -> Any:
    """Valor efetivo de `field` na opcao `k` (0-based): o proprio da opcao ou, se
    ausente/nulo, o do item (heranca)."""
    return effective_item(item, k).get(field)


def option_params(item: Any, k: int) -> dict[str, Any]:
    """Parametros proprios da opcao `k` (0-based, como `item_options`). A opcao 1
    (k=0) sao as colunas do item: `{}`. Opcao inexistente ou lista de
    alternativas corrompida: `{}`."""
    if k < 1 or k >= len(item_options(item)):
        return {}
    return entry_params(_raw_alternatives(item)[k - 1])


def effective_item(item: Any, k: int) -> dict[str, Any]:
    """Item (dict) com o par e os parametros da opcao `k` (0-based). A opcao 1
    e o proprio item. Sem parametros na opcao, so o par muda."""
    out = dict(item) if isinstance(item, Mapping) else dict(item.model_dump())
    options = item_options(item)
    if k < 1 or k >= len(options):
        return out
    out["mapping_id"], out["equipment_id"] = options[k]
    params = option_params(item, k)
    out.update(params)
    # Medida diferente da do item: o alvo de tempo do item nao vale para ela.
    if "measure" in params and normalize_measure(params["measure"]) != normalize_measure(_get(item, "measure")):
        out["duration_seconds_target"] = None
        out["time_window_seconds"] = params.get("time_window_seconds")
    return out


def template_cycle_length(template: Any) -> int:
    """`cycle_length` do Modelo inteiro: todas as posicoes de equipamento de
    todos os slots (os mesmos itens que a geracao do Modo B gira)."""
    counts = [
        len(item_options(item))
        for slot in (_get(template, "slots") or [])
        for item in (_get(slot, "items") or [])
        if _get(item, "item_kind") == "equipment"
    ]
    return cycle_length(counts)


def circular_order(n_options: int, start: int) -> list[int]:
    """Indices 0-based a tentar a partir de `start`, em ordem circular
    (N=3, start=1 -> [1, 2, 0])."""
    return [(start + i) % n_options for i in range(n_options)] if n_options > 0 else []


def find_option(item: Any, mapping_id: int, equipment_id: Optional[int] = None) -> Optional[tuple[int, bool]]:
    """Reconhece um par numa posicao: `(indice 0-based, equipamento_bate)` ou
    `None` se o exercicio nao e opcao nenhuma. Com `equipment_id` omitido o
    equipamento conta como batendo. Exercicio bate e equipamento nao:
    `(k, False)` = "e a opcao k com outro equipamento" (troca de equipamento
    na ficha). Prefere a opcao que bate os dois; senao a primeira que bate o
    exercicio."""
    loose: Optional[int] = None
    for k, (m, e) in enumerate(item_options(item)):
        if m != mapping_id:
            continue
        if equipment_id is None or e == equipment_id:
            return k, True
        if loose is None:
            loose = k
    return (loose, False) if loose is not None else None


def build_rotation_audit(
    *,
    sequence: Any,
    options: list[Pair],
    predicted_index: int,
    chosen_index: int,
    rotation_week_number: int,
    reason: str = REASON_WEEKLY_ROTATION,
) -> dict[str, Any]:
    """Registro JSON da rotacao de uma posicao (indices 0-based na entrada,
    1-based na saida, para exibicao: "Opcao 2 de 3")."""
    p, c = options[predicted_index], options[chosen_index]
    return {
        "kind": KIND_ALTERNATIVE_ROTATION,
        "sequence": sequence,
        "predicted_option": predicted_index + 1,
        "chosen_option": chosen_index + 1,
        "options_count": len(options),
        "rotation_week": rotation_week_number,
        "predicted": {"mapping_id": p[0], "equipment_id": p[1]},
        "chosen": {"mapping_id": c[0], "equipment_id": c[1]},
        "reason": reason,
    }
