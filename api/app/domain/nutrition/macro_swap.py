"""Troca entre gordura e carboidratos no dia (#472): o excesso de um macro sobre a
meta-base reduz a meta exibida do outro, só para o dia mostrado no diário.

Regras (dono único, §3.7 do mapa):
- o excesso é medido SEMPRE contra a meta-base (nunca contra a ajustada): sem cascata;
- os dois excessos são avaliados de forma independente;
- a meta ajustada nunca fica abaixo de zero; sem arredondamento (só a tela arredonda);
- ingestão ausente ou incompleta, ou meta-base ausente, não gera ajuste;
- a proteína não entra.

Não grava nada: não muda plano, meta calórica, `DailyTarget`, hash nem `ENGINE_VERSION`."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Final, Optional

from .macros import MacroTargets
from .meal_math import CARB_FIELD, FAT_FIELD, NutritionTotals

# Gramas de carboidrato retiradas da meta por grama de gordura acima da meta-base.
FAT_EXCESS_CARB_REDUCTION_G: Final[float] = 2.25
# Gramas de gordura retiradas da meta por grama de carboidrato acima da meta-base.
CARB_EXCESS_FAT_REDUCTION_G: Final[float] = 0.44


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

    def to_dict(self) -> dict[str, Any]:
        return {"fat_g": self.fat_g.to_dict(), "carbs_g": self.carbs_g.to_dict()}


def _excess(base: Optional[float], intake: Optional[float]) -> float:
    if base is None or intake is None:
        return 0.0
    return max(intake - base, 0.0)


def _reduce(base: Optional[float], reduction: float) -> AdjustedTarget:
    if base is None:
        return AdjustedTarget(base=None, adjusted=None, is_adjusted=False)
    ajustada = max(base - reduction, 0.0)
    return AdjustedTarget(base=base, adjusted=ajustada, is_adjusted=ajustada != base)


def adjust_targets(
    fat_base: Optional[float],
    carbs_base: Optional[float],
    fat_intake: Optional[float],
    carbs_intake: Optional[float],
) -> MacroSwap:
    """Metas ajustadas de gordura e carboidratos. Ingestão `None` = ausente ou incompleta (sem ajuste)."""
    return MacroSwap(
        fat_g=_reduce(fat_base, _excess(carbs_base, carbs_intake) * CARB_EXCESS_FAT_REDUCTION_G),
        carbs_g=_reduce(carbs_base, _excess(fat_base, fat_intake) * FAT_EXCESS_CARB_REDUCTION_G),
    )


def adjust_day_targets(
    target: Optional[MacroTargets], totals: Optional[NutritionTotals]
) -> tuple[Optional[MacroTargets], Optional[MacroSwap]]:
    """Meta do dia com gordura e carboidratos ajustados (para o saldo) e o bloco do ajuste.
    Sem meta -> `(None, None)`. Só ingestão completa de cada campo conta."""
    if target is None:
        return None, None

    def _completa(campo: str) -> Optional[float]:
        return totals.nutrients.get(campo) if totals is not None and totals.is_complete(campo) else None

    troca = adjust_targets(target.fat_g, target.carb_g, _completa(FAT_FIELD), _completa(CARB_FIELD))
    return replace(target, fat_g=troca.fat_g.adjusted, carb_g=troca.carbs_g.adjusted), troca
