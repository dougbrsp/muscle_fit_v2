"""Macronutrientes: gramas/dia a partir do alvo calórico, proteína por refeição.

Dono único (mapa `docs/motores/FONTES_DA_VERDADE.md` §3.7; guarda
`api/tests/unit/test_guarda_fontes_da_verdade.py`, padrões `kcal_por_grama` e
`faixa_proteina`). Plano: `docs/nutricao/PLANO_NUTRICAO_2026-10-14.md` §3.3 e §7.

- Fatores de Atwater: 4 kcal/g proteína e carboidrato, 9 kcal/g gordura,
  7 kcal/g álcool.
- Fibra: 14 g por 1.000 kcal (referência dietética).
- Proteína por refeição: 0,40–0,55 g/kg; 3–6 refeições/dia.
- Divisão: proteína pela base da estratégia (g/kg de peso corporal em todas as estratégias desde nutrition-v4;
  `FAT_FREE_MASS` só legado), gordura como fração das kcal, carboidrato com o resto.
- Prioridade de macros (N1): `macro_split_for_priority`. BALANCED é o `macro_split`
  de sempre. Os outros presets mantêm a proteína (g/kg do plano) e só mexem na
  fração de gordura DENTRO da faixa da estratégia (Helms 2014 no cutting, 15–30%;
  Iraki 2019 no bulking e ISSN 2017 na manutenção, 20–35%): FIXED_PROTEIN (proteína
  fixa; carboidrato e gordura pelo plano) RESPEITA a `fat_kcal_share` configurada, ou
  seja, dá o mesmo split de BALANCED (o código do enum fica porque há planos persistidos
  com ele); HIGH_CARB põe a gordura no piso da faixa; HIGH_FAT põe a gordura no teto, sem
  deixar o carboidrato abaixo do piso (carbo mínimo do bulking, senão `MIN_CARB_G_PER_KG`).
- Ciclo de carbo: a fração de gordura EFETIVA do dia vale também depois do ciclo (a gordura
  acompanha a kcal final do dia; ver `carb_cycling.apply_cycle_over_base`).
- Gordura em g/kg (#372, `StrategyParams.fat_g_per_kg`): proteína = peso × `protein_g_per_kg`, gordura = peso ×
  `fat_g_per_kg`, carboidrato = (kcal − 4 × proteína − 9 × gordura) ÷ 4. Nesse modo `fat_kcal_share`,
  `carb_min_g_per_kg` e `macro_priority` NÃO participam da conta; no ciclo a gordura fica em gramas (só o carbo
  varia). Proteína + gordura acima da kcal: carboidrato 0, `LIMIT_KCAL_BELOW_PROTEIN_AND_FAT` e o excedente em
  `MacroTargets.protein_fat_excess_kcal` (campos a ajustar: `PROTEIN_FAT_EXCESS_FIELDS`). Precisão completa.

Módulo PURO: sem banco, sem FastAPI, sem I/O.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Final, Optional

from .anthropometrics import non_negative_number, positive_number
from .strategy import (
    DEFAULT_MACRO_PRIORITY,
    MacroPriority,
    ProteinBasis,
    Strategy,
    StrategyParams,
    fat_share_range_for,
)

KCAL_PER_G_PROTEIN: Final[float] = 4.0
KCAL_PER_G_CARB: Final[float] = 4.0
KCAL_PER_G_FAT: Final[float] = 9.0
KCAL_PER_G_ALCOHOL: Final[float] = 7.0

# Tolerância relativa para dizer que kcal declarada == kcal dos macros (Atwater); igual ao padrão de math.isclose.
ATWATER_CLOSE_REL_TOL: Final[float] = 1e-9

FIBER_G_PER_1000_KCAL: Final[float] = 14.0
FIBER_KCAL_REFERENCE: Final[float] = 1000.0

PROTEIN_PER_MEAL_G_PER_KG_RANGE: Final[tuple[float, float]] = (0.40, 0.55)
MEALS_PER_DAY_RANGE: Final[tuple[int, int]] = (3, 6)

# Piso de carboidrato por kg de peso: o mesmo do dia baixo do ciclo de carbo
# (`carb_cycling.MIN_LOW_CARB_G_PER_KG` aponta para cá). Default de desenho.
MIN_CARB_G_PER_KG: Final[float] = 1.0

ERR_INVALID_MACRO_PRIORITY = "invalid_macro_priority"

LIMIT_MISSING_KCAL = "missing_kcal"
LIMIT_MISSING_PROTEIN_BASIS = "missing_protein_basis"
LIMIT_KCAL_BELOW_PROTEIN_AND_FAT = "kcal_below_protein_and_fat"
LIMIT_CARB_BELOW_MIN = "carb_below_min_g_per_kg"

# Gordura em g/kg (#372): os parâmetros do plano que fazem proteína + gordura passar da kcal do dia.
PROTEIN_FAT_EXCESS_FIELDS: Final[tuple[str, ...]] = ("protein_g_per_kg", "fat_g_per_kg")


@dataclass(frozen=True)
class Macros:
    """Energia e macros de um item, refeição ou dia (gramas; kcal pode ser
    declarada ou calculada). `fiber_g` opcional."""

    kcal: float
    protein_g: float
    carb_g: float
    fat_g: float
    fiber_g: Optional[float] = None

    def plus(self, other: "Macros") -> "Macros":
        fibra = None
        if self.fiber_g is not None or other.fiber_g is not None:
            fibra = (self.fiber_g or 0.0) + (other.fiber_g or 0.0)
        return Macros(
            kcal=self.kcal + other.kcal,
            protein_g=self.protein_g + other.protein_g,
            carb_g=self.carb_g + other.carb_g,
            fat_g=self.fat_g + other.fat_g,
            fiber_g=fibra,
        )

    def scaled(self, factor: float) -> "Macros":
        return Macros(
            kcal=self.kcal * factor,
            protein_g=self.protein_g * factor,
            carb_g=self.carb_g * factor,
            fat_g=self.fat_g * factor,
            fiber_g=None if self.fiber_g is None else self.fiber_g * factor,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "kcal": self.kcal,
            "protein_g": self.protein_g,
            "carb_g": self.carb_g,
            "fat_g": self.fat_g,
            "fiber_g": self.fiber_g,
        }


ZERO_MACROS: Final[Macros] = Macros(kcal=0.0, protein_g=0.0, carb_g=0.0, fat_g=0.0, fiber_g=0.0)


def kcal_from_macros(protein_g: Any, carb_g: Any, fat_g: Any, alcohol_g: Any = 0.0) -> Optional[float]:
    """kcal pelos fatores de Atwater. Qualquer grama negativa/inválida -> None."""
    valores = [non_negative_number(v if v is not None else 0.0) for v in (protein_g, carb_g, fat_g, alcohol_g)]
    if any(v is None for v in valores):
        return None
    proteina, carbo, gordura, alcool = valores  # type: ignore[misc]
    return (
        proteina * KCAL_PER_G_PROTEIN + carbo * KCAL_PER_G_CARB + gordura * KCAL_PER_G_FAT + alcool * KCAL_PER_G_ALCOHOL
    )


def carb_remainder_g(kcal: float, protein_g: float, fat_g: float) -> float:
    """Carboidrato pelo restante das kcal depois da proteína e da gordura (Atwater), BRUTO: negativo quando P + G
    passam das kcal; quem chama decide o corte em zero e o aviso. Fonte única desta conta (macro_split e ciclo)."""
    return (kcal - protein_g * KCAL_PER_G_PROTEIN - fat_g * KCAL_PER_G_FAT) / KCAL_PER_G_CARB


def fiber_target_g(kcal: Any) -> Optional[float]:
    energia = positive_number(kcal)
    if energia is None:
        return None
    return FIBER_G_PER_1000_KCAL * energia / FIBER_KCAL_REFERENCE


@dataclass(frozen=True)
class MacroTargets:
    """Metas do dia em gramas (None = não calculável)."""

    kcal: Optional[float]
    protein_g: Optional[float]
    carb_g: Optional[float]
    fat_g: Optional[float]
    fiber_g: Optional[float]
    protein_basis: Optional[ProteinBasis]
    protein_basis_kg: Optional[float]
    protein_g_per_kg: Optional[float]
    limitations: tuple[str, ...] = ()
    # Só no modo gordura em g/kg (#372): kcal de proteína + gordura acima da meta (carboidrato zerado); senão None.
    protein_fat_excess_kcal: Optional[float] = None

    @property
    def computable(self) -> bool:
        return None not in (self.kcal, self.protein_g, self.carb_g, self.fat_g)

    def as_macros(self) -> Optional[Macros]:
        if not self.computable:
            return None
        return Macros(
            kcal=float(self.kcal),  # type: ignore[arg-type]
            protein_g=float(self.protein_g),  # type: ignore[arg-type]
            carb_g=float(self.carb_g),  # type: ignore[arg-type]
            fat_g=float(self.fat_g),  # type: ignore[arg-type]
            fiber_g=self.fiber_g,
        )

    def to_dict(self) -> dict[str, Any]:
        excesso = {} if self.protein_fat_excess_kcal is None else {"protein_fat_excess_kcal": self.protein_fat_excess_kcal}
        return {
            **excesso,
            "kcal": self.kcal,
            "protein_g": self.protein_g,
            "carb_g": self.carb_g,
            "fat_g": self.fat_g,
            "fiber_g": self.fiber_g,
            "protein_basis": self.protein_basis.value if self.protein_basis else None,
            "protein_basis_kg": self.protein_basis_kg,
            "protein_g_per_kg": self.protein_g_per_kg,
            "fat_kcal_share_effective": self.fat_kcal_share_effective,
            "limitations": list(self.limitations),
        }

    @property
    def fat_kcal_share_effective(self) -> Optional[float]:
        """Fração de gordura EFETIVAMENTE aplicada no dia (gordura em kcal ÷ kcal do dia), pronta do motor para a tela
        não recalcular. Difere da `fat_kcal_share` do plano só nos presets HIGH_CARB/HIGH_FAT (e em gramas manuais)."""
        if not self.computable:
            return None
        energia = kcal_from_macros(self.protein_g, self.carb_g, self.fat_g)  # Atwater das gramas: bate com as gramas
        if not energia or energia <= 0:
            return None
        return float(self.fat_g) * KCAL_PER_G_FAT / energia  # type: ignore[arg-type]


def _not_computable(params: StrategyParams, basis_kg: Optional[float], limitations: tuple[str, ...]) -> MacroTargets:
    return MacroTargets(
        kcal=None,
        protein_g=None,
        carb_g=None,
        fat_g=None,
        fiber_g=None,
        protein_basis=params.protein_basis,
        protein_basis_kg=basis_kg,
        protein_g_per_kg=params.protein_g_per_kg,
        limitations=limitations,
    )


def macro_split(kcal: Any, params: StrategyParams, weight_kg: Any = None, ffm_kg: Any = None) -> MacroTargets:
    """Gramas do dia: proteína = g/kg × base; gordura = fração das kcal;
    carboidrato = resto (nunca negativo: se faltar energia, 0 + limitação)."""
    energia = positive_number(kcal)
    base_kg = positive_number(ffm_kg) if params.protein_basis == ProteinBasis.FAT_FREE_MASS else positive_number(weight_kg)
    limitacoes: list[str] = []
    if energia is None:
        limitacoes.append(LIMIT_MISSING_KCAL)
    if base_kg is None:
        limitacoes.append(LIMIT_MISSING_PROTEIN_BASIS)
    if energia is None or base_kg is None:
        return _not_computable(params, base_kg, tuple(limitacoes))

    proteina = params.protein_g_per_kg * base_kg
    peso = positive_number(weight_kg)
    em_g_por_kg = params.fat_g_per_kg is not None
    if em_g_por_kg and peso is None:  # gordura em g/kg sem peso (base de proteína legada por MLG)
        return _not_computable(params, base_kg, (LIMIT_MISSING_PROTEIN_BASIS,))
    gordura = params.fat_g_per_kg * peso if em_g_por_kg else params.fat_kcal_share * energia / KCAL_PER_G_FAT  # type: ignore[operator]
    carbo = carb_remainder_g(energia, proteina, gordura)
    excesso = None
    if carbo < 0:
        excesso = -carbo * KCAL_PER_G_CARB if em_g_por_kg else None  # exato: ×4 desfaz o ÷4 do helper
        carbo = 0.0
        limitacoes.append(LIMIT_KCAL_BELOW_PROTEIN_AND_FAT)
    if (
        not em_g_por_kg
        and params.strategy == Strategy.BULKING
        and params.carb_min_g_per_kg is not None
        and peso is not None
        and carbo < params.carb_min_g_per_kg * peso
    ):
        limitacoes.append(LIMIT_CARB_BELOW_MIN)
    return MacroTargets(
        kcal=energia,
        protein_g=proteina,
        carb_g=carbo,
        fat_g=gordura,
        fiber_g=fiber_target_g(energia),
        protein_basis=params.protein_basis,
        protein_basis_kg=base_kg,
        protein_g_per_kg=params.protein_g_per_kg,
        limitations=tuple(limitacoes),
        protein_fat_excess_kcal=excesso,
    )


def normalize_macro_priority(value: Any) -> Optional[MacroPriority]:
    """`None` -> padrão (BALANCED); código ou enum válido -> o enum; outro -> None."""
    if value is None:
        return DEFAULT_MACRO_PRIORITY
    if isinstance(value, MacroPriority):
        return value
    try:
        return MacroPriority(str(value).strip().lower())
    except ValueError:
        return None


def _fat_cap_by_carb_floor(
    params: StrategyParams, energia: float, proteina_kcal: float, weight_kg: Optional[float]
) -> Optional[float]:
    """Maior fração de gordura que ainda deixa o carboidrato no piso (o `carb_min_g_per_kg` do
    plano, senão `MIN_CARB_G_PER_KG`). Sem peso não há piso: None."""
    if weight_kg is None:
        return None
    carbo_min = params.carb_min_g_per_kg if params.carb_min_g_per_kg is not None else MIN_CARB_G_PER_KG
    return (energia - proteina_kcal - carbo_min * weight_kg * KCAL_PER_G_CARB) / energia


def _fat_share_for_priority(
    params: StrategyParams, priority: MacroPriority, energia: float, base_kg: float, weight_kg: Optional[float]
) -> float:
    piso, teto = fat_share_range_for(params.strategy)
    proteina_kcal = params.protein_g_per_kg * base_kg * KCAL_PER_G_PROTEIN
    if priority == MacroPriority.HIGH_CARB:
        return piso
    if priority == MacroPriority.FIXED_PROTEIN:
        # Proteína fixa pela base e gordura pela fração CONFIGURADA do plano (decisão do usuário):
        # o preset não troca a fração silenciosamente. Igual a BALANCED; se o carbo ficar abaixo do
        # piso, `macro_split` avisa (`carb_below_min_g_per_kg`) em vez de mudar a fração.
        return params.fat_kcal_share
    cap = _fat_cap_by_carb_floor(params, energia, proteina_kcal, weight_kg)
    # HIGH_FAT: teto da faixa, mas o carboidrato não cai abaixo do piso e a gordura nunca
    # fica abaixo da fração do próprio plano (o que o EQUILIBRADO usaria).
    base = params.fat_kcal_share
    if cap is None:
        return max(base, teto)
    return max(base, min(teto, max(base, cap)))


def macro_split_for_priority(
    kcal: Any,
    params: StrategyParams,
    priority: Any = None,
    weight_kg: Any = None,
    ffm_kg: Any = None,
) -> MacroTargets:
    """Gramas do dia pela prioridade de macros. Sem prioridade ou BALANCED é
    exatamente `macro_split`. Prioridade desconhecida -> `ValueError`. Gordura em g/kg (#372): a prioridade não
    participa (é `macro_split`)."""
    prioridade = normalize_macro_priority(priority)
    if prioridade is None:
        raise ValueError(ERR_INVALID_MACRO_PRIORITY)
    energia = positive_number(kcal)
    base_kg = positive_number(ffm_kg) if params.protein_basis == ProteinBasis.FAT_FREE_MASS else positive_number(weight_kg)
    if prioridade == MacroPriority.BALANCED or params.fat_g_per_kg is not None or energia is None or base_kg is None:
        return macro_split(kcal, params, weight_kg, ffm_kg)
    share = _fat_share_for_priority(params, prioridade, energia, base_kg, positive_number(weight_kg))
    return macro_split(kcal, replace(params, fat_kcal_share=share), weight_kg, ffm_kg)


def protein_per_meal(protein_g: Any, meals_per_day: Any) -> Optional[float]:
    """Proteína por refeição dividindo igualmente. Refeições < 1 -> None."""
    proteina = non_negative_number(protein_g)
    refeicoes = positive_number(meals_per_day)
    if proteina is None or refeicoes is None or refeicoes < 1:
        return None
    return proteina / refeicoes


def protein_per_meal_range_g(weight_kg: Any) -> Optional[tuple[float, float]]:
    """Faixa recomendada de proteína por refeição (0,40–0,55 g/kg de peso)."""
    peso = positive_number(weight_kg)
    if peso is None:
        return None
    return (PROTEIN_PER_MEAL_G_PER_KG_RANGE[0] * peso, PROTEIN_PER_MEAL_G_PER_KG_RANGE[1] * peso)


def meals_per_day_is_valid(meals_per_day: Any) -> bool:
    refeicoes = positive_number(meals_per_day)
    return refeicoes is not None and MEALS_PER_DAY_RANGE[0] <= refeicoes <= MEALS_PER_DAY_RANGE[1]


# Tetos diários na meta FINAL (#385 §8): o dia que ainda passou do teto (base do plano diferente da do dia, adaptativo,
# manutenção com ajuste negativo) é corrigido só no carboidrato; a soma da semana deixa de ser a planejada e o dia avisa com
# `LIMIT_WEEKLY_BUDGET_ADJUSTED`.
LIMIT_DAILY_SURPLUS_CAPPED = "daily_surplus_capped"
LIMIT_WEEKLY_BUDGET_ADJUSTED = "weekly_budget_adjusted"


def apply_daily_kcal_limits(
    targets: MacroTargets, kcal_min: Optional[float], kcal_max: Optional[float], fixed_grams: bool = False,
) -> tuple[MacroTargets, tuple[str, ...]]:
    """Meta FINAL do dia dentro de (mínimo, máximo) de `strategy.daily_kcal_limits`, mexendo só no carboidrato (nunca
    negativo); proteína e gordura ficam. Gramas fixas pelo usuário (`fixed_grams`) não mudam: fora do teto = conflito.
    Abaixo do mínimo: carbo sobe (`LIMIT_DAILY_DEFICIT_CAPPED`). Acima do máximo: carbo desce (`LIMIT_DAILY_SURPLUS_CAPPED`);
    com o carbo em zero e ainda acima, conflito. Toda correção muda o total da semana (`LIMIT_WEEKLY_BUDGET_ADJUSTED`),
    com ou sem ciclo."""
    from .carb_cycling import LIMIT_DAILY_LIMIT_CONFLICT  # import local: `carb_cycling` importa este módulo
    from .strategy import LIMIT_DAILY_DEFICIT_CAPPED, above_daily_max, below_daily_min

    energia = kcal_from_macros(targets.protein_g, targets.carb_g, targets.fat_g)
    if not targets.computable or energia is None:
        return targets, ()
    abaixo, acima = below_daily_min(energia, kcal_min), above_daily_max(energia, kcal_max)
    if not abaixo and not acima:
        return targets, ()
    if fixed_grams:
        return targets, (LIMIT_DAILY_LIMIT_CONFLICT,)
    alvo = kcal_min if abaixo else kcal_max
    carbo_bruto = float(targets.carb_g) + (alvo - energia) / KCAL_PER_G_CARB  # type: ignore[arg-type,operator]
    carbo = max(carbo_bruto, 0.0)
    kcal = kcal_from_macros(targets.protein_g, carbo, targets.fat_g)
    codigo = LIMIT_DAILY_DEFICIT_CAPPED if abaixo else LIMIT_DAILY_SURPLUS_CAPPED
    limitacoes = (codigo, LIMIT_WEEKLY_BUDGET_ADJUSTED) + ((LIMIT_DAILY_LIMIT_CONFLICT,) if carbo_bruto < 0 else ())
    return replace(targets, carb_g=carbo, kcal=kcal, fiber_g=fiber_target_g(kcal)), limitacoes
