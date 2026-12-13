"""Rotacao POR CICLO das alternativas de exercicio por posicao do slot (issues #356, #510).

DONO da regra: cada posicao (card) de um slot de Modelo por equipamento aceita
ate `MAX_OPTIONS` opcoes de exercicio (a opcao 1 e o par `mapping_id` /
`equipment_id` do proprio item; as opcoes 2 e 3 vem em `alternatives`); cada
ficha gerada usa UMA, em rotacao pela ordem cadastrada, uma opcao por CICLO
(`next_cycle`: a sequencia dos dias do Modelo recomeca = ciclo seguinte). A
ficha antiga so tem `generation_audit.rotation.week`, lida como o ciclo.

Python puro: sem banco, sem FastAPI, sem relogio. O historico chega por parametro.
A geracao pode receber o ciclo escolhido (`week_option_index`, `offered_weeks`,
`week_reference`, `cycle_length`).

Quem consome: `mode_b.py` (leitura do historico, escolha da opcao e auditoria; rota
`GET /workout-plan-templates/{id}/rotation-weeks`), `freeze_mode_b.py`,
`plan_goal_stamp.py` e `engine_service.py` (reconhecer a linha da ficha como
uma das opcoes da posicao). Nenhum deles reimplementa indice, ordem ou formato.
"""
from __future__ import annotations

import json
from typing import Any, Mapping, Optional

from ..domain.set_measures import normalize_measure

MAX_OPTIONS = 3  # opcoes por posicao (a do item + ate 2 alternativas)
FIRST_CYCLE = 1  # ciclo da primeira ficha do Modelo
# #483/#510: teto do ciclo escolhido na geracao (nome legado `WEEK`); largo, nao e o tamanho do ciclo.
MAX_ROTATION_WEEK = 2000
NO_ROTATION_CYCLE = 1  # ciclo de um Modelo sem posicao com alternativas
ROTATION_SOURCE_AUTO = "auto"  # ciclo calculado pelo historico de fichas
ROTATION_SOURCE_USER = "user"  # ciclo escolhido pelo usuario na geracao

# Auditoria: chave propria do `generation_audit` (nao entra em `substitutions[]`).
KIND_ALTERNATIVE_ROTATION = "ALTERNATIVE_ROTATION"
REASON_WEEKLY_ROTATION = "WEEKLY_ROTATION"  # a prevista do ciclo foi usada
REASON_OPTION_UNAVAILABLE_IN_GYM = "OPTION_UNAVAILABLE_IN_GYM"  # prevista fora da academia
REASON_OPTION_TAKEN_IN_SLOT = "OPTION_TAKEN_IN_SLOT"  # prevista ja usada em outra posicao

# Rotulos em portugues dos motivos (a tela so os le, via `export_for_frontend`).
REASON_LABELS = {
    REASON_WEEKLY_ROTATION: "Rotação do ciclo",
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


def normalize_cycle(cycle: int, length: int) -> int:
    """#510: ciclo dentro da faixa 1..`length`: ((c - 1) mod N) + 1. N <= 1 da 1."""
    return (int(cycle) - 1) % length + 1 if length > 1 else FIRST_CYCLE


def week_option_index(week: int, n_options: int) -> int:
    """Indice 0-based da opcao no ciclo `week`: (ciclo - 1) modulo N; ciclo
    <= 0 cai por modulo (nao negativo). N <= 1 sempre da 0. (Nome legado: `week`
    e o numero do ciclo; o regex da guarda `rotacao_alternativas_fora_do_dono` o usa.)"""
    return (week - 1) % n_options if n_options > 1 else 0


def next_cycle(history: Any, position: int, length: int) -> int:
    """#510: ciclo da ficha do dia de posicao `position` (ordinal 1..n dos slots
    do Modelo por `sequence`) em um Modelo de `length` ciclos. `history`:
    `(posicao, ciclo | None)` das fichas salvas, em ordem de id; os ciclos sao
    normalizados a 1..length. O ciclo atual C e o da ultima ficha com ciclo (sem
    nenhuma, ciclo 1). Avanca para C+1 (depois de `length`, volta ao 1) se a
    sequencia FINAL de fichas consecutivas com ciclo C tem um dia de posicao
    MAIOR que `position` (a sequencia dos dias recomecou); uma volta anterior com
    o mesmo numero nao conta. Pular um dia nao atrasa; refazer o mesmo dia fica."""
    entries = [(int(pos), normalize_cycle(cycle, length)) for pos, cycle in history if cycle is not None]
    if not entries:
        return FIRST_CYCLE
    current = entries[-1][1]
    tail = []
    for pos, cycle in reversed(entries):
        if cycle != current:
            break
        tail.append(pos)
    return current % length + 1 if length > 1 and any(pos > position for pos in tail) else current


def cycle_length(counts: Any) -> int:
    """Ciclos do Modelo (#510): o MAIOR numero de opcoes de uma posicao (2 e 3
    opcoes -> 3; a de 2 volta a opcao 1 no ciclo 3). Sem posicao com
    alternativas: `NO_ROTATION_CYCLE`."""
    return max((int(n) for n in counts if int(n) > 1), default=NO_ROTATION_CYCLE)


def cycle_position(cycle: int, length: int) -> int:
    """Posicao 1-based do ciclo na repeticao de `length` ciclos."""
    return week_option_index(cycle, length) + 1


def offered_weeks(default_cycle: int, length: int) -> dict[str, Any]:
    """Seletor de ciclo da geracao (#483/#510): os ciclos 1..`length` e o padrao
    (o do gerador, normalizado). A chave `week` e o numero do CICLO (nome legado,
    por compatibilidade com clientes antigos) e `cycle_position` e o proprio
    ciclo. Sem rotacao (`length` <= 1): lista vazia."""
    default = normalize_cycle(max(int(default_cycle), FIRST_CYCLE), length)
    weeks = []
    if length > NO_ROTATION_CYCLE:
        weeks = [{"week": c, "cycle_position": c} for c in range(FIRST_CYCLE, length + 1)]
    return {
        "has_rotation": length > NO_ROTATION_CYCLE,
        "default_week": default,
        "cycle_length": length,
        "weeks": weeks,
    }


AUDIT_ROTATION_SUBPATH = "$.rotation"  # subcaminho da rotacao dentro do `generation_audit`
AUDIT_CYCLE_KEY = "cycle"
AUDIT_LEGACY_WEEK_KEY = "week"  # fichas antigas: so `week`, lido como o ciclo
FALLBACK_POSITION = 1  # slot gerado fora dos slots do Modelo: trata como o 1o dia


def slot_positions(sequences: Any) -> dict[int, int]:
    """`sequence` do slot -> posicao ordinal 1..n (ordenada por `sequence`)."""
    return {seq: i + 1 for i, seq in enumerate(sorted(int(s) for s in sequences))}


def slot_position(positions: Mapping[int, int], sequence: Any) -> int:
    """Posicao do slot gerado; ausente do Modelo cai em `FALLBACK_POSITION`."""
    return positions.get(int(sequence), FALLBACK_POSITION)


def history_from_rows(rows: Any, positions: Mapping[int, int]) -> list[tuple[int, Optional[int]]]:
    """Linhas `(template_slot_sequence, ciclo_texto)` -> historico de `next_cycle`.
    `sequence` que nao existe mais no Modelo e ignorada; ciclo nao numerico
    (ausente, `"null"` do JSON) vira `None`."""
    history: list[tuple[int, Optional[int]]] = []
    for sequence, raw_cycle in rows:
        position = positions.get(sequence)
        if position is None:
            continue
        try:
            cycle: Optional[int] = int(raw_cycle)
        except (TypeError, ValueError):
            cycle = None
        history.append((position, cycle))
    return history


def week_reference(cycle: int, chosen_cycle: Optional[int], length: int) -> dict[str, Any]:
    """`generation_audit.rotation` da ficha: ciclo aplicado e se veio do calculo
    (`auto`) ou da escolha do usuario (`user`), sempre normalizado a 1..`length`.
    `week` repete `cycle` (legado: fichas e clientes antigos leem `week`)."""
    applied = int(cycle) if chosen_cycle is None else int(chosen_cycle)
    if not FIRST_CYCLE <= applied <= MAX_ROTATION_WEEK:
        raise ValueError(f"Ciclo da rotação fora do intervalo ({FIRST_CYCLE} a {MAX_ROTATION_WEEK}).")
    applied = normalize_cycle(applied, length)
    return {
        AUDIT_LEGACY_WEEK_KEY: applied,
        AUDIT_CYCLE_KEY: applied,
        "source": ROTATION_SOURCE_AUTO if chosen_cycle is None else ROTATION_SOURCE_USER,
    }


def export_for_frontend() -> dict[str, Any]:
    """Espelho gerado para a tela: limite de opcoes, opcao (1-based) de cada
    ciclo 1..MAX_OPTIONS para N opcoes (chaves de N como texto, por ser JSON) e
    rotulos dos motivos."""
    return {
        "kind": KIND_ALTERNATIVE_ROTATION,
        "max_options": MAX_OPTIONS,
        "option_by_week": {
            str(n): [week_option_index(c, n) + 1 for c in range(FIRST_CYCLE, MAX_OPTIONS + FIRST_CYCLE)]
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
