"""Gasto de passos (NEAT) do modo `neat_steps` do plano nutricional (#591, ADR 0084). Dono do coeficiente kcal/passo, da
faixa do número informado, da origem dos passos do dia (dia ou média de 7 dias) e dos tipos de atividade que geram passos.
O modo em si (o gasto do dia) é de `energy_expenditure`. Python puro, sem I/O."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Any, Final, Optional

from ...intervals_activity_kind import STEP_PATTERNS, normalize_text
from ..steps import STEPS_AVG_WINDOW_DAYS
from .anthropometrics import positive_number

# Coeficiente padrão (decisão do usuário, 19/12): 0,5 kcal por kg por km × peso × passada, passada ≈ 0,415 × altura.
# 80 kg e 1,78 m dão ≈ 0,0295 kcal/passo. É o custo LÍQUIDO da caminhada, acima do repouso (o bruto fica em torno de
# 0,8 a 1,0 kcal/kg/km): a TMB já entra inteira no gasto do modo NEAT, e um coeficiente bruto contaria o repouso duas
# vezes. O número informado no plano também é lido como líquido (`NEAT_COEFFICIENT_NATURE`).
NEAT_KCAL_PER_KG_PER_KM: Final[float] = 0.5
# Natureza da energia de cada parcela da composição do modo NEAT (#591): `net` = acima do repouso (soma direto com a
# TMB); `gross` = total com o repouso dentro (a fonte informou bruto e o motor desconta TMB/1440 × minutos).
ENERGY_NATURE_NET: Final[str] = "net"
ENERGY_NATURE_GROSS: Final[str] = "gross"
NEAT_COEFFICIENT_NATURE: Final[str] = ENERGY_NATURE_NET
STRIDE_HEIGHT_RATIO: Final[float] = 0.415
CM_PER_M: Final[float] = 100.0
M_PER_KM: Final[float] = 1000.0

# Faixa do número informado (coluna DECIMAL(5,4)): de 0,0050 (≈ 30 kg e 1,20 m) a 0,1000 (bem acima de 150 kg e 2,10 m).
KCAL_PER_STEP_MIN: Final[float] = 0.0050
KCAL_PER_STEP_MAX: Final[float] = 0.1000
KCAL_PER_STEP_STEP: Final[float] = 0.0001
KCAL_PER_STEP_DECIMALS: Final[int] = 4
KCAL_PER_STEP_SOURCE_INFORMED: Final[str] = "informed"
KCAL_PER_STEP_SOURCE_DEFAULT: Final[str] = "default"
KCAL_PER_STEP_ERROR_MESSAGE: Final[str] = (
    f"kcal por passo deve ser um número entre {KCAL_PER_STEP_MIN:.4f} e {KCAL_PER_STEP_MAX:.4f}".replace(".", ",")
    + ", com no máximo quatro casas decimais."
)

# Origem dos passos usados no dia.
STEPS_SOURCE_DAY: Final[str] = "day"
STEPS_SOURCE_AVG7: Final[str] = "avg7"
# `STEPS_AVG_WINDOW_DAYS`: dono é `domain/steps.py` (#590), reexportado aqui para os consumidores do NEAT.

# Atividades do Intervals que GERAM passos (caminhada, corrida, trilha, esteira; lista em `intervals_activity_kind.STEP_PATTERNS`): no modo NEAT já entram pelos passos e
# não somam como cardio (nada conta duas vezes). Comparação pela forma normalizada de `intervals_activity_kind`.

def default_kcal_per_step(weight_kg: Any, height_cm: Any) -> Optional[float]:
    """kcal/passo padrão = 0,5 × peso_kg × (0,415 × altura_m) / 1000, arredondado a 4 casas; `None` sem peso ou altura."""
    peso, altura = positive_number(weight_kg), positive_number(height_cm)
    if peso is None or altura is None:
        return None
    passada_km = STRIDE_HEIGHT_RATIO * altura / CM_PER_M / M_PER_KM
    return round(NEAT_KCAL_PER_KG_PER_KM * peso * passada_km, KCAL_PER_STEP_DECIMALS)


def kcal_per_step_input(value: Any) -> Optional[float]:
    """Número informado -> coeficiente válido (4 casas) ou `None`: bool, não finito, fora da faixa ou com mais casas que o
    passo (recusado, não arredondado: a coluna DECIMAL(5,4) arredondaria calada)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        if not math.isfinite(value):
            return None
        passos = round(value / KCAL_PER_STEP_STEP)
        if abs(passos * KCAL_PER_STEP_STEP - value) > 1e-9:
            return None
    except (OverflowError, ValueError):
        return None
    coef = round(passos * KCAL_PER_STEP_STEP, KCAL_PER_STEP_DECIMALS)
    return coef if KCAL_PER_STEP_MIN <= coef <= KCAL_PER_STEP_MAX else None


@dataclass(frozen=True)
class StepsInput:
    """Passos que o motor usa no dia: `steps` (None = nenhum registro), origem (`day`|`avg7`|None) e a data do último
    registro (na média de 7 dias)."""

    steps: Optional[float] = None
    source: Optional[str] = None
    last_date: Optional[date] = None

    def to_dict(self) -> dict[str, Any]:
        return {"steps": self.steps, "source": self.source, "last_date": None if self.last_date is None else self.last_date.isoformat()}


NO_STEPS: Final[StepsInput] = StepsInput()


def resolve_steps(day_steps: Any, recent: Any = ()) -> StepsInput:
    """Passos do dia; sem eles, a média dos registros dos `STEPS_AVG_WINDOW_DAYS` dias antes (`recent` = pares
    (data, passos)), marcando `avg7` e a data do último; sem nenhum registro, `NO_STEPS` (o modo não publica)."""
    do_dia = positive_number(day_steps)
    if do_dia is not None:
        return StepsInput(do_dia, STEPS_SOURCE_DAY)
    validos = sorted((d, float(p)) for d, p in recent or () if positive_number(p) is not None)[-STEPS_AVG_WINDOW_DAYS:]
    if not validos:
        return NO_STEPS
    return StepsInput(sum(p for _, p in validos) / len(validos), STEPS_SOURCE_AVG7, validos[-1][0])


def generates_steps(*texts: Any) -> bool:
    """A atividade (tipo e/ou nome) gera passos?"""
    texto = normalize_text(" ".join(str(t or "") for t in texts))
    return any(normalize_text(p) in texto for p in STEP_PATTERNS)


def neat_kcal(steps: Any, kcal_per_step: Any) -> Optional[float]:
    passos, coef = positive_number(steps), positive_number(kcal_per_step)
    return None if passos is None or coef is None else passos * coef
