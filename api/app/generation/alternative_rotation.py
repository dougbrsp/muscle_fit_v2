"""Rotacao SEMANAL das alternativas de exercicio por posicao do slot (issue #356).

DONO da regra: cada posicao (card) de um slot de Modelo por equipamento aceita
ate `MAX_OPTIONS` opcoes de exercicio (a opcao 1 e o par `mapping_id` /
`equipment_id` do proprio item; as opcoes 2 e 3 vem em `alternatives`); cada
ficha gerada usa UMA, em rotacao pela ordem cadastrada, uma opcao por semana
(segunda a domingo). Semana 1 = a da primeira ficha salva do usuario com o
Modelo (sem ficha, a semana da propria geracao).

Python puro: sem banco, sem FastAPI, sem relogio (datas chegam por parametro).
Quem consome: `mode_b.py` (escolha da opcao e auditoria), `freeze_mode_b.py`,
`plan_goal_stamp.py` e `engine_service.py` (reconhecer a linha da ficha como
uma das opcoes da posicao). Nenhum deles reimplementa indice, ordem ou formato.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any, Mapping, Optional

MAX_OPTIONS = 3  # opcoes por posicao (a do item + ate 2 alternativas)
DAYS_PER_WEEK = 7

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


def week_monday(day: date | datetime) -> date:
    """Segunda-feira da semana (segunda a domingo) de `day`."""
    d = day.date() if isinstance(day, datetime) else day
    return d - timedelta(days=d.weekday())


def rotation_week(base_day: Optional[date | datetime], plan_day: date | datetime) -> int:
    """Numero da semana da rotacao (1 na semana da base). Sem base (`None`) a
    data da ficha e a base. Data anterior a base: numero <= 0 (sem erro)."""
    base = plan_day if base_day is None else base_day
    return (week_monday(plan_day) - week_monday(base)).days // DAYS_PER_WEEK + 1


def option_index(base_day: Optional[date | datetime], plan_day: date | datetime, n_options: int) -> tuple[int, int]:
    """`(indice 0-based da opcao da semana, numero da semana da rotacao)`.
    Indice = (semana - 1) modulo N; data anterior a base cai por modulo (nao
    negativo). N <= 1 sempre da 0."""
    week = rotation_week(base_day, plan_day)
    return ((week - 1) % n_options if n_options > 1 else 0), week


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
