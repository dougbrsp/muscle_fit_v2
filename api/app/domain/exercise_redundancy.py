"""Redundância entre dois exercícios+equipamento (issue #288, lote 45). Dono único da comparação.

Telas, SQL, prompts e RAG só consomem `compare`/`to_dict`; nenhuma regra mora fora daqui. Python puro, sem I/O,
sem escore opaco: o nível sai de regras auditáveis e cada decisão devolve motivos, componentes e limitações.
Reutiliza (não recalcula): perfil de resistência de `resistance_profile` e contribuição muscular no formato do
`muscle_contribution_resolver` (`[{muscle_group_id, role, ...}]`; aqui já reduzida a grupo -> papel).

Regras, em ordem (a primeira que casa decide):
1. mesmo `exercise_id` e mesmo `equipment_id` (inclusive os dois nulos) -> `near_duplicate`, sempre.
2. sem contribuição muscular, sem grupo primário ou sem `biomechanical_pattern` em um dos lados -> `unknown`
   (dado insuficiente nunca vira `low`).
3. nenhum grupo primário em comum -> `low` (compartilhar só músculo secundário, ou nenhum, não é redundância;
   o motivo diz qual).
4. mesmo grupo primário mas padrão biomecânico ou articulação principal diferentes -> `low`.
5. mesmo grupo primário + padrão + articulação:
   - sem perfil de resistência CONFIÁVEL (`resistance_profile.is_reliable`, revisado/verificado) nos DOIS lados
     -> no máximo `low` (decisão do usuário, 24/11/2026): perfil sugerido, ausente ou inválido nunca eleva;
   - com perfis confiáveis nos dois: `high` se todos os componentes da assinatura são conhecidos e iguais e
     movimento, posição, trajetória e lateralidade do exercício não divergem; senão `moderate`.
   `moderate`/`high` só existem com perfis confiáveis nos dois lados.
Ordem dos níveis (`LEVEL_ORDER`, `level_rank`, `at_least`) e piso de exibição (`DISPLAY_MIN_LEVEL`) moram aqui:
rota e tela não decidem ordem nem piso.
Exibição (#519, aditivo): `display_level` separa dado faltante de baixa de verdade. `insufficient` ("Sem dados
suficientes") vale para `unknown` e para o `low` da regra 5 (motivo `no_reliable_profile`); o `low` das regras 3 e 4 segue
`low`. `cycle_similarity` compara as opções de cada ciclo da rotação (ciclo -> opção via `alternative_rotation`).
Confiança: perfis confiáveis nos dois lados -> a menor confiança entre eles; caso contrário `low`.
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Any, Final, Iterable, Mapping, Optional

from ..generation.alternative_rotation import week_option_index
from . import resistance_profile as rp

REDUNDANCY_VERSION: Final = "redundancy-v1"

UNKNOWN: Final = "unknown"
LOW: Final = "low"
MODERATE: Final = "moderate"
HIGH: Final = "high"
NEAR_DUPLICATE: Final = "near_duplicate"
LEVELS: Final[dict[str, str]] = {
    UNKNOWN: "Desconhecida",
    LOW: "Baixa",
    MODERATE: "Moderada",
    HIGH: "Alta",
    NEAR_DUPLICATE: "Quase duplicado",
}

# Do menos ao mais redundante.
LEVEL_ORDER: Final = (UNKNOWN, LOW, MODERATE, HIGH, NEAR_DUPLICATE)
DISPLAY_MIN_LEVEL: Final = MODERATE  # piso padrão de exibição do aviso


INSUFFICIENT: Final = "insufficient"
# Vocabulário de exibição (não altera LEVELS/LEVEL_ORDER): do menos ao mais parecido.
DISPLAY_LEVELS: Final[dict[str, str]] = {INSUFFICIENT: "Sem dados suficientes", **{k: v for k, v in LEVELS.items() if k != UNKNOWN}}
DISPLAY_LEVEL_ORDER: Final = (INSUFFICIENT, LOW, MODERATE, HIGH, NEAR_DUPLICATE)


def level_rank(level: str) -> int:
    return LEVEL_ORDER.index(level)


def at_least(level: str, min_level: str) -> bool:
    return level_rank(level) >= level_rank(min_level)


# Nível a partir do qual a geração penaliza o candidato. HIGH exige a mesma assinatura de resistência confiável (par
# revisado), então não pune só por dado ausente nem por complementaridade; NEAR_DUPLICATE já entra por ser mais alto.
GENERATION_PENALTY_MIN_LEVEL: Final = HIGH


ROLE_PRIMARY: Final = "primary"

REASONS: Final[dict[str, str]] = {
    "same_exercise_equipment": "Mesmo exercício no mesmo equipamento",
    "no_contribution": "Sem contribuição muscular cadastrada",
    "no_primary_group": "Sem grupo muscular primário",
    "no_pattern": "Sem padrão biomecânico",
    "no_shared_muscle": "Não compartilham músculo",
    "shared_secondary_only": "Compartilham só músculo secundário",
    "different_primary_group": "Grupos primários diferentes",
    "different_pattern": "Padrão biomecânico diferente",
    "different_joint": "Articulação principal diferente",
    "same_primary_pattern_joint": "Mesmo grupo primário, padrão e articulação",
    "same_resistance_signature": "Mesma assinatura de resistência confiável",
    "resistance_differs": "Perfil de resistência diferente (complementar)",
    "exercise_traits_differ": "Movimento, posição, trajetória ou lateralidade diferentes",
    "no_reliable_profile": "Sem perfil de resistência revisado em um dos lados",
    "profile_suggested_ignored": "Perfil apenas sugerido não conta para o nível",
    "profile_incomplete": "Perfil de resistência com componentes desconhecidos",
}

_PATTERN: Final = "biomechanical_pattern"
_JOINT: Final = "primary_joint"
_CORE_LABELS: Final[dict[str, str]] = {_PATTERN: "Padrão biomecânico", _JOINT: "Articulação principal"}
_TRAIT_LABELS: Final[dict[str, str]] = {
    "movement": "Movimento",
    "body_position": "Posição do corpo",
    "trajectory": "Trajetória",
    "unilateral": "Lateralidade (unilateral)",
}
_RESISTANCE_LABELS: Final[dict[str, str]] = {
    "source": "Resistência: fonte",
    "mechanism": "Resistência: mecanismo",
    "trajectory": "Resistência: trajetória",
    "profile": "Resistência: perfil",
    "line": "Resistência: linha",
}
_CONFIDENCE_ORDER: Final = ("low", "medium", "high")
_LIMITED_CONFIDENCE: Final = "low"
_NO_DATA: Final = "Sem dado: "


@dataclass(frozen=True)
class Candidate:
    exercise_id: Optional[int] = None
    equipment_id: Optional[int] = None
    contributions: Mapping[Any, str] = field(default_factory=dict)  # grupo -> papel
    biomechanical_pattern: Optional[str] = None
    primary_joint: Optional[str] = None
    movement: Optional[str] = None
    body_position: Optional[str] = None
    trajectory: Optional[str] = None
    unilateral: Optional[bool] = None
    resistance: Optional[Mapping[str, Any]] = None  # componentes + status do par, ou None


@dataclass(frozen=True)
class RedundancyResult:
    level: str
    confidence: str
    reasons: tuple[str, ...]
    matching: tuple[str, ...]
    diverging: tuple[str, ...]
    limitations: tuple[str, ...]
    version: str = REDUNDANCY_VERSION


_CANDIDATE_FIELDS: Final = frozenset(f.name for f in fields(Candidate))


def _cand(x: Candidate | Mapping[str, Any]) -> Candidate:
    if isinstance(x, Candidate):
        return x
    return Candidate(**{k: v for k, v in x.items() if k in _CANDIDATE_FIELDS})


def _primary_groups(c: Candidate) -> frozenset:
    return frozenset(g for g, role in c.contributions.items() if str(role).lower() == ROLE_PRIMARY)


def _profile(c: Candidate) -> Optional[rp.ValidatedProfile]:
    if c.resistance is None:
        return None
    try:
        return rp.validate_profile(c.resistance)
    except rp.ResistanceProfileError:
        return None  # perfil inválido não é evidência


def _res(level, confidence, reasons, matching=(), diverging=(), limitations=()) -> RedundancyResult:
    return RedundancyResult(level, confidence, tuple(reasons), tuple(matching), tuple(diverging), tuple(limitations))


def _blank(v: Any) -> bool:
    return v is None or v == ""


def compare(a: Candidate | Mapping[str, Any], b: Candidate | Mapping[str, Any]) -> RedundancyResult:
    a, b = _cand(a), _cand(b)

    if a.exercise_id is not None and (a.exercise_id, a.equipment_id) == (b.exercise_id, b.equipment_id):
        return _res(NEAR_DUPLICATE, "high", ["same_exercise_equipment"])

    pa, pb = _primary_groups(a), _primary_groups(b)
    missing = []
    if not a.contributions or not b.contributions:
        missing.append("no_contribution")
    elif not pa or not pb:
        missing.append("no_primary_group")
    if _blank(a.biomechanical_pattern) or _blank(b.biomechanical_pattern):
        missing.append("no_pattern")
    if missing:
        return _res(UNKNOWN, _LIMITED_CONFIDENCE, missing, limitations=missing)

    if not (pa & pb):
        shared_any = set(a.contributions) & set(b.contributions)
        reason = "shared_secondary_only" if shared_any else "no_shared_muscle"
        return _res(LOW, "medium", [reason, "different_primary_group"])

    matching: list[str] = ["Grupo muscular primário"]
    diverging: list[str] = []
    limitations: list[str] = []
    for key, label in _CORE_LABELS.items():
        va, vb = getattr(a, key), getattr(b, key)
        if _blank(va) or _blank(vb):
            limitations.append(_NO_DATA + label)
        elif va == vb:
            matching.append(label)
        else:
            diverging.append(label)
    if diverging:
        reason = "different_pattern" if _CORE_LABELS[_PATTERN] in diverging else "different_joint"
        return _res(LOW, "medium", [reason], matching, diverging, limitations)

    traits_differ = False
    for key, label in _TRAIT_LABELS.items():
        va, vb = getattr(a, key), getattr(b, key)
        if _blank(va) or _blank(vb):
            limitations.append(_NO_DATA + label)
        elif va == vb:
            matching.append(label)
        else:
            diverging.append(label)
            traits_differ = True

    reasons = ["same_primary_pattern_joint"]
    prof_a, prof_b = _profile(a), _profile(b)
    reliable = all(p is not None and rp.is_reliable(p.status) and not rp.is_unknown(p) for p in (prof_a, prof_b))
    if not reliable:
        reasons.append("no_reliable_profile")
        if any(p is not None and p.status == rp.STATUS_SUGGESTED for p in (prof_a, prof_b)):
            reasons.append("profile_suggested_ignored")
        if traits_differ:
            reasons.append("exercise_traits_differ")
        limitations.append(REASONS["no_reliable_profile"])
        return _res(LOW, _LIMITED_CONFIDENCE, reasons, matching, diverging, limitations)

    incomplete = resistance_differs = False
    for comp, label in _RESISTANCE_LABELS.items():
        va, vb = getattr(prof_a, comp), getattr(prof_b, comp)
        if rp.UNKNOWN in (va, vb):
            incomplete = True
            limitations.append(_NO_DATA + label)
        elif va == vb:
            matching.append(label)
        else:
            diverging.append(label)
            resistance_differs = True
    confidence = min((prof_a.confidence, prof_b.confidence), key=_CONFIDENCE_ORDER.index)

    if resistance_differs:
        reasons.append("resistance_differs")
    if traits_differ:
        reasons.append("exercise_traits_differ")
    if incomplete:
        reasons.append("profile_incomplete")
    if resistance_differs or traits_differ or incomplete:
        return _res(MODERATE, confidence, reasons, matching, diverging, limitations)
    reasons.append("same_resistance_signature")
    return _res(HIGH, confidence, reasons, matching, diverging, limitations)


def max_level_against(
    candidate: Candidate | Mapping[str, Any], chosen: Iterable[Candidate | Mapping[str, Any]]
) -> Optional[tuple[str, Candidate | Mapping[str, Any], RedundancyResult]]:
    """O mais redundante de `chosen` contra `candidate`: (nível, outro, resultado); None se `chosen` vazio.
    Empate: vence o primeiro da lista."""
    best = None
    for other in chosen:
        result = compare(candidate, other)
        if best is None or level_rank(result.level) > level_rank(best[2].level):
            best = (result.level, other, result)
    return best


def option_profile_to_dict(c: Candidate) -> dict[str, Any]:
    """Perfil de resistência do par para exibição, com rótulos do dono dos perfis. Sem perfil (ou inválido, que não é
    evidência): `registered=False` e nenhum componente; componente `unknown` vem `known=False`, sem inferência."""
    p = _profile(c)
    if p is None:
        return {"registered": False, "status": None, "status_label": None, "confidence": None,
                "confidence_label": None, "reliable": False, "components": []}
    vocab = rp.export_vocabulary()
    return {
        "registered": True,
        "status": p.status, "status_label": rp.REVIEW_STATUSES[p.status],
        "confidence": p.confidence, "confidence_label": rp.CONFIDENCES[p.confidence],
        "reliable": rp.is_reliable(p.status),
        "components": [
            {"key": k, "label": label, "code": getattr(p, k), "value_label": vocab[k][getattr(p, k)],
             "known": getattr(p, k) != rp.UNKNOWN}
            for k, label in _RESISTANCE_LABELS.items()
        ],
    }


def option_to_dict(index: int, mapping_id: int, equipment_id: Optional[int], c: Optional[Candidate]) -> dict[str, Any]:
    """Dados de uma opção da prévia. `in_catalog=False` (fora do catálogo): sem perfil nem contribuições, desconhecido."""
    cand = c or Candidate()
    return {
        "index": index, "mapping_id": mapping_id, "equipment_id": equipment_id, "in_catalog": c is not None,
        "resistance": option_profile_to_dict(cand),
        # papel como veio do resolvedor (sem peso: o dono não o expõe aqui); grupo por id, o nome é da tela do catálogo
        "contributions": [{"muscle_group_id": g, "role": str(r).lower()} for g, r in cand.contributions.items()],
    }


def to_dict(r: RedundancyResult) -> dict[str, Any]:
    return {
        "version": r.version,
        "level": r.level,
        "level_label": LEVELS[r.level],
        "confidence": r.confidence,
        "reasons": [{"code": c, "label": REASONS.get(c, c)} for c in r.reasons],
        "matching": list(r.matching),
        "diverging": list(r.diverging),
        "limitations": [REASONS.get(x, x) for x in r.limitations],
    }


def display_level(r: RedundancyResult) -> str:
    """Nível de exibição: dado faltante (`unknown` ou `low` por `no_reliable_profile`) vira `insufficient`."""
    if r.level == UNKNOWN or (r.level == LOW and "no_reliable_profile" in r.reasons):
        return INSUFFICIENT
    return r.level


def cycle_similarity(items: Iterable[Iterable[Optional[Candidate]]], cycle_length: int) -> dict[str, Any]:
    """Semelhança entre os ciclos da rotação. `items`: por posição do dia, as opções em ordem (None = fora do
    catálogo, comparado como desconhecido). Item com menos de 2 opções fica fora (não rotaciona).
    Devolve `items` (cada ciclo 2..N contra o ciclo 1) e `pairs` (Ci x Cj, i<j: contagem por nível de exibição)."""
    n = max(int(cycle_length), 1)
    opts_by_item = [list(o) for o in items]
    kept = [(k, o) for k, o in enumerate(opts_by_item) if len(o) > 1]

    def cmp(o: list, i: int, j: int) -> RedundancyResult:
        a, b = (o[week_option_index(c, len(o))] or Candidate() for c in (i, j))
        return compare(a, b)

    out_items = []
    for k, o in kept:
        comps = []
        for c in range(2, n + 1):
            r = cmp(o, 1, c)
            d = display_level(r)
            comps.append({
                "cycle": c, "option_index": week_option_index(c, len(o)),
                "display_level": d, "display_label": DISPLAY_LEVELS[d], **to_dict(r),
            })
        out_items.append({"item_index": k, "base_option_index": week_option_index(1, len(o)), "comparisons": comps})
    pairs = []
    for i in range(1, n + 1):
        for j in range(i + 1, n + 1):
            counts = dict.fromkeys(DISPLAY_LEVEL_ORDER, 0)
            for _, o in kept:
                counts[display_level(cmp(o, i, j))] += 1
            pairs.append({"cycle_a": i, "cycle_b": j, "counts": counts})
    return {
        "version": REDUNDANCY_VERSION, "cycle_length": n,
        "display_levels": [{"level": k, "label": DISPLAY_LEVELS[k]} for k in DISPLAY_LEVEL_ORDER],
        "items": out_items, "pairs": pairs,
    }
