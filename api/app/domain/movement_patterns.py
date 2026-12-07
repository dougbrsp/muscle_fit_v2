"""Padrão de movimento canônico do exercício (issue #460, ADR 0062).

Dono único da taxonomia do campo `exercise_catalog.movement` ("Movimento"),
que guarda o RÓTULO canônico (ex.: "Empurrar horizontal"); a migração 136
padronizou o catálogo. A API valida e normaliza por `normalize_movement`
(aceita rótulo ou código, devolve o rótulo); o FE lê o bloco
`movement_patterns` de `motor-constants.generated.json` (`export_for_frontend`),
nunca uma lista escrita à mão. Os consumidores de texto (motor de redundância,
prompts) leem o rótulo como sempre leram o campo.
"""

from __future__ import annotations

from typing import Any

# (código, rótulo pt-BR), na ordem de exibição.
MOVEMENT_PATTERNS: tuple[tuple[str, str], ...] = (
    ("empurrar_horizontal", "Empurrar horizontal"),
    ("empurrar_vertical", "Empurrar vertical"),
    ("puxar_horizontal", "Puxar horizontal"),
    ("puxar_vertical", "Puxar vertical"),
    ("agachar", "Agachar"),
    ("dobradica_quadril", "Dobradiça de quadril"),
    ("avanco_unilateral", "Avanço / unilateral"),
    ("extensao_joelho", "Extensão de joelho"),
    ("flexao_joelho", "Flexão de joelho"),
    ("abducao_aducao_quadril", "Abdução/adução de quadril"),
    ("flexao_quadril", "Flexão de quadril"),
    ("panturrilha", "Panturrilha"),
    ("dorsiflexao", "Dorsiflexão"),
    ("flexao_cotovelo", "Flexão de cotovelo"),
    ("extensao_cotovelo", "Extensão de cotovelo"),
    ("elevacao_ombro", "Elevação de ombro"),
    ("rotacao_ombro", "Rotação de ombro"),
    ("aducao_horizontal", "Adução horizontal"),
    ("tronco_core", "Tronco / core"),
    ("punho_antebraco", "Punho / antebraço"),
)

MOVEMENT_PATTERN_CODES: tuple[str, ...] = tuple(code for code, _ in MOVEMENT_PATTERNS)
MOVEMENT_PATTERN_LABELS: dict[str, str] = dict(MOVEMENT_PATTERNS)
# Rótulo do movimento vazio (NULL) nas telas e no filtro; o FE lê do espelho.
UNCLASSIFIED_LABEL = "Sem classificação"
_CODE_BY_LABEL: dict[str, str] = {text: code for code, text in MOVEMENT_PATTERNS}
_CODE_BY_FOLDED_LABEL: dict[str, str] = {text.casefold(): code for code, text in MOVEMENT_PATTERNS}


def is_valid(code: Any) -> bool:
    return isinstance(code, str) and code in MOVEMENT_PATTERN_LABELS


def normalize(value: Any) -> str | None:
    """Código canônico (sem espaços nas pontas, minúsculo) ou None quando o
    valor não é string ou não está na taxonomia. Quem precisa distinguir
    vazio de inválido (a API) testa o vazio antes."""
    if not isinstance(value, str):
        return None
    code = value.strip().lower()
    return code if code in MOVEMENT_PATTERN_LABELS else None


def label(code: str) -> str:
    return MOVEMENT_PATTERN_LABELS[code]


def is_valid_label(value: Any) -> bool:
    """Rótulo canônico exato (o que `exercise_catalog.movement` guarda)."""
    return isinstance(value, str) and value in _CODE_BY_LABEL


def code_for_label(value: Any) -> str | None:
    return _CODE_BY_LABEL.get(value) if isinstance(value, str) else None


def normalize_movement(value: Any) -> str | None:
    """Rótulo canônico para um rótulo (sem diferenciar maiúsculas nem espaços
    nas pontas) ou um código; None quando não é string ou está fora da
    taxonomia. Quem precisa distinguir vazio de inválido (a API) testa o vazio
    antes."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    code = _CODE_BY_FOLDED_LABEL.get(text.casefold()) or normalize(text)
    return MOVEMENT_PATTERN_LABELS[code] if code else None


def export_for_frontend() -> list[dict[str, str]]:
    """Bloco `movement_patterns` de `motor-constants.generated.json`."""
    return [{"code": code, "label": text} for code, text in MOVEMENT_PATTERNS]


__all__ = [
    "MOVEMENT_PATTERNS",
    "MOVEMENT_PATTERN_CODES",
    "MOVEMENT_PATTERN_LABELS",
    "UNCLASSIFIED_LABEL",
    "code_for_label",
    "export_for_frontend",
    "is_valid",
    "is_valid_label",
    "label",
    "normalize",
    "normalize_movement",
]
