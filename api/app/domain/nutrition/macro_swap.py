"""Transbordo entre macros no dia (#472): o excesso de um macro sobre a meta-base reduz a meta
exibida dos macros que ainda estão abaixo da meta-base, só para o dia mostrado no diário.

Regras (dono único, §3.7 do mapa; decisões do usuário de 08/12/2026):
- equivalências: 1 g de gordura = 2,25 g de carboidrato = 2,25 g de proteína; 1 g de carboidrato =
  0,44 g de gordura = 1 g de proteína; 1 g de proteína = 1 g de carboidrato = 0,44 g de gordura;
- cada destino só absorve até o seu ESPAÇO: meta-base − consumo (consumo completo e menor que a base),
  menos o que excessos processados antes já tiraram dele;
- o que o destino não comporta transborda para o próximo de `OVERFLOW_ORDER`: a sobra, em gramas do
  macro de origem, vezes a taxa do próximo destino; sem espaço em nenhum, a sobra é assumida;
- excessos processados na ordem de `EXCESS_PROCESSING_ORDER` (gordura, carboidrato, proteína);
- excesso medido SEMPRE contra a meta-base; a meta ajustada nunca fica abaixo do consumo nem de zero;
  sem arredondamento (só a tela arredonda);
- ingestão ausente ou incompleta, ou meta-base ausente: o macro não gera excesso nem recebe redução;
- vigência: só dias a partir de `MACRO_SWAP_EFFECTIVE_FROM` ("o passado não altera").

Não grava nada: não muda plano, meta calórica, `DailyTarget`, hash nem `ENGINE_VERSION`."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from typing import Any, Final, Mapping, Optional

from .macros import MacroTargets
from .meal_math import CARB_FIELD, FAT_FIELD, PROTEIN_FIELD, NutritionTotals

FAT: Final[str] = "fat_g"
CARBS: Final[str] = "carbs_g"
PROTEIN: Final[str] = "protein_g"

# Gramas retiradas da meta de destino por grama do macro de origem acima da meta-base.
FAT_EXCESS_CARB_REDUCTION_G: Final[float] = 2.25
FAT_EXCESS_PROTEIN_REDUCTION_G: Final[float] = 2.25
CARB_EXCESS_FAT_REDUCTION_G: Final[float] = 0.44
CARB_EXCESS_PROTEIN_REDUCTION_G: Final[float] = 1.0
PROTEIN_EXCESS_CARB_REDUCTION_G: Final[float] = 1.0
PROTEIN_EXCESS_FAT_REDUCTION_G: Final[float] = 0.44

# Tolerância de ponto flutuante: excesso, espaço, absorvido ou sobra até este valor (em g) contam como zero.
MACRO_SWAP_EPSILON_G: Final[float] = 1e-9

# Primeiro dia com o transbordo; dias anteriores mostram a meta-base. Pode ser movida para o dia da promoção.
MACRO_SWAP_EFFECTIVE_FROM: Final[date] = date(2026, 12, 8)

# Ordem em que os excessos são processados: o espaço consumido por um não fica para os seguintes.
EXCESS_PROCESSING_ORDER: Final[tuple[str, ...]] = (FAT, CARBS, PROTEIN)

# Origem do excesso -> destinos em ordem de prioridade, com o fator de redução de cada um.
OVERFLOW_ORDER: Final[Mapping[str, tuple[tuple[str, float], ...]]] = {
    FAT: ((CARBS, FAT_EXCESS_CARB_REDUCTION_G), (PROTEIN, FAT_EXCESS_PROTEIN_REDUCTION_G)),
    CARBS: ((FAT, CARB_EXCESS_FAT_REDUCTION_G), (PROTEIN, CARB_EXCESS_PROTEIN_REDUCTION_G)),
    PROTEIN: ((CARBS, PROTEIN_EXCESS_CARB_REDUCTION_G), (FAT, PROTEIN_EXCESS_FAT_REDUCTION_G)),
}


@dataclass(frozen=True)
class AdjustedTarget:
    base: Optional[float]
    adjusted: Optional[float]
    is_adjusted: bool

    def to_dict(self) -> dict[str, Any]:
        return {"base": self.base, "adjusted": self.adjusted, "is_adjusted": self.is_adjusted}


@dataclass(frozen=True)
class MacroSwap:
    fat_g: AdjustedTarget
    carbs_g: AdjustedTarget
    protein_g: AdjustedTarget

    def to_dict(self) -> dict[str, Any]:
        return {FAT: self.fat_g.to_dict(), CARBS: self.carbs_g.to_dict(), PROTEIN: self.protein_g.to_dict()}


def _reduce(base: Optional[float], reduction: float) -> AdjustedTarget:
    if base is None:
        return AdjustedTarget(base=None, adjusted=None, is_adjusted=False)
    ajustada = max(base - reduction, 0.0)
    return AdjustedTarget(base=base, adjusted=ajustada, is_adjusted=(base - ajustada) > MACRO_SWAP_EPSILON_G)


def transfers(
    bases: Mapping[str, Optional[float]], intakes: Mapping[str, Optional[float]]
) -> list[tuple[str, str, float]]:
    """Reduções na ordem em que acontecem: `(origem, destino, gramas tiradas da meta do destino)`.
    Ingestão `None` = ausente ou incompleta; meta-base `None` = sem meta: o macro não participa."""

    def _comparavel(macro: str) -> bool:
        return bases.get(macro) is not None and intakes.get(macro) is not None

    espaco = {
        macro: bases[macro] - intakes[macro] if _comparavel(macro) and bases[macro] - intakes[macro] > MACRO_SWAP_EPSILON_G else 0.0
        for macro in EXCESS_PROCESSING_ORDER
    }
    reducoes: list[tuple[str, str, float]] = []
    for origem in EXCESS_PROCESSING_ORDER:
        if not _comparavel(origem) or intakes[origem] - bases[origem] <= MACRO_SWAP_EPSILON_G:
            continue
        sobra = intakes[origem] - bases[origem]  # gramas do macro de origem ainda não absorvidas
        for destino, fator in OVERFLOW_ORDER[origem]:
            pedida = sobra * fator
            absorvida = min(pedida, espaco[destino])
            if absorvida > MACRO_SWAP_EPSILON_G:
                reducoes.append((origem, destino, absorvida))
                espaco[destino] -= absorvida
                # Multiplicar (e não subtrair absorvida/fator) zera a sobra exatamente quando o destino comporta tudo.
                sobra *= 1 - absorvida / pedida
            if sobra <= MACRO_SWAP_EPSILON_G:
                break
        # sobra > 0 aqui: nenhum destino comporta; as calorias extras ficam assumidas.
    return reducoes


def adjust_targets(
    bases: Mapping[str, Optional[float]], intakes: Mapping[str, Optional[float]]
) -> MacroSwap:
    """Metas ajustadas dos três macros (chaves `fat_g`, `carbs_g`, `protein_g`)."""
    reducao = {FAT: 0.0, CARBS: 0.0, PROTEIN: 0.0}
    for _origem, destino, gramas in transfers(bases, intakes):
        reducao[destino] += gramas
    return MacroSwap(**{macro: _reduce(bases.get(macro), reducao[macro]) for macro in reducao})


def adjust_day_targets(
    target: Optional[MacroTargets], totals: Optional[NutritionTotals], local_date: date
) -> tuple[Optional[MacroTargets], Optional[MacroSwap]]:
    """Meta do dia com gordura, carboidratos e proteína ajustados (para o saldo) e o bloco do ajuste.
    Sem meta -> `(None, None)`. Só ingestão completa de cada campo conta. Dia anterior a
    `MACRO_SWAP_EFFECTIVE_FROM`: meta-base, sem ajuste."""
    if target is None:
        return None, None

    def _completa(campo: str) -> Optional[float]:
        return totals.nutrients.get(campo) if totals is not None and totals.is_complete(campo) else None

    bases = {FAT: target.fat_g, CARBS: target.carb_g, PROTEIN: target.protein_g}
    vigente = local_date >= MACRO_SWAP_EFFECTIVE_FROM
    # Fora da vigência, sem ingestão: nenhum macro participa e a ajustada sai igual à base.
    troca = adjust_targets(
        bases,
        {FAT: _completa(FAT_FIELD), CARBS: _completa(CARB_FIELD), PROTEIN: _completa(PROTEIN_FIELD)} if vigente else {},
    )
    ajustada = replace(
        target, fat_g=troca.fat_g.adjusted, carb_g=troca.carbs_g.adjusted, protein_g=troca.protein_g.adjusted
    )
    return ajustada, troca
