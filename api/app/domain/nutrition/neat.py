"""Gasto de passos (NEAT) do modo `neat_steps` do plano nutricional (#591, ADR 0084). Dono do coeficiente kcal/passo, da
faixa do número informado, da origem dos passos do dia (dia ou média de 7 dias) e dos tipos de atividade que geram passos.
O modo em si (o gasto do dia) é de `energy_expenditure`. Python puro, sem I/O."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Final, Optional

from ...intervals_activity_kind import STEP_PATTERNS, normalize_text
from ..steps import STEPS_AVG_WINDOW_DAYS, StepsForDay, avg7, daily_max, steps_for_day  # noqa: F401 - reexporta a janela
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

_STEP_TERMS: Final[frozenset[str]] = frozenset(normalize_text(p) for p in STEP_PATTERNS)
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


def _day_wins(registered: Optional[int], media: Optional[int]) -> bool:
    return registered is not None and (media is None or registered >= media)


def resolve_steps(steps_by_day: Any, day: date, today: date) -> StepsInput:
    """Passos que o gasto do dia usa (#591 fase 2). Registro e média vêm do dono `domain/steps` (`steps_for_day`, `avg7`);
    aqui só a política do dia: passado = registrado, ou a média dos 7 dias anteriores; futuro = média dos 7 dias até hoje;
    HOJE (dia aberto, o total ainda cresce) = o MAIOR entre o registrado e a média dos 7 dias anteriores. Sem registro
    nenhum, `NO_STEPS` (o modo não publica). `steps_by_day` = {data: passos}; passos <= 0 não contam como registro."""
    linhas = [{"local_date": d, "steps": int(p)} for d, p in (steps_by_day or {}).items() if positive_number(p) is not None]
    if day > today:
        base = dict(daily_max(linhas))
        media = avg7(base, today).value
        ultimo = max((d for d in base if d <= today), default=None)
        return NO_STEPS if media is None else StepsInput(float(media), STEPS_SOURCE_AVG7, ultimo)
    do_dia = steps_for_day(linhas, day)
    if day == today:
        base = daily_max(linhas)
        media = avg7(base, day - timedelta(days=1)).value
        registrado = base[day][0] if day in base else None
        if _day_wins(registrado, media):
            return StepsInput(float(registrado), STEPS_SOURCE_DAY, do_dia.last_date)
        do_dia = StepsForDay(media, STEPS_SOURCE_AVG7 if media is not None else None, do_dia.last_date)
    if do_dia.steps is None:
        return NO_STEPS
    return StepsInput(float(do_dia.steps), do_dia.source, do_dia.last_date if do_dia.source == STEPS_SOURCE_AVG7 else None)


_WORD_RE = re.compile(r"[A-Z]?[a-z0-9]+|[A-Z]+(?![a-z])")  # palavras e partes de CamelCase (TrailRun)


def _word_matches(word: str, term: str) -> bool:
    """Palavra normalizada x termo. Termo curto (<4, `run`): igual, plural com `s` ou sufixo (`Longrun`); nunca prefixo
    (`Runway`). Termo longo: prefixo do radical (sem o `a` final: `Corridinha`, `Caminhadas`, `Walks`) ou sufixo."""
    if len(term) < 4:
        return word in (term, term + "s") or word.endswith(term)
    return word.startswith(term[:-1] if term.endswith("a") else term) or word.endswith(term)


def generates_steps(*texts: Any) -> bool:
    """A atividade (tipo e/ou nome) gera passos? Casa por palavra (normalizada, com CamelCase separado) ou pelo texto
    inteiro (`Virtual Run`); prefixo/sufixo cobre plurais e compostos (como o classificador do Intervals, que usa
    substring), mas 'Brunch', 'Prune' e 'Runway' não são corrida."""
    for texto in texts:
        bruto = str(texto or "")
        palavras = [normalize_text(w) for w in _WORD_RE.findall(bruto)] + [normalize_text(bruto)]
        if any(_word_matches(w, t) for w in palavras for t in _STEP_TERMS):
            return True
    return False


# Passos reais da sessão (#603): o Intervals grava a cadência média POR PERNA (`average_cadence`), então passos = cadência ×
# CADENCE_LEGS × minutos em movimento. Sem cadência, estimativa por modalidade (cadência total, passos/min) e marca de estimado.
CADENCE_LEGS: Final[int] = 2
DEFAULT_WALK_STEPS_PER_MIN: Final[float] = 110.0
DEFAULT_RUN_STEPS_PER_MIN: Final[float] = 170.0
_RUN_TERMS: Final[frozenset[str]] = frozenset(normalize_text(p) for p in ("run", "running", "corrida", "virtualrun"))


def _matches_terms(terms: frozenset[str], *texts: Any) -> bool:
    for texto in texts:
        bruto = str(texto or "")
        palavras = [normalize_text(w) for w in _WORD_RE.findall(bruto)] + [normalize_text(bruto)]
        if any(_word_matches(w, t) for w in palavras for t in terms):
            return True
    return False


@dataclass(frozen=True)
class StepSession:
    """Cardio que gera passos no modo NEAT (#603): passos da sessão (e se estimados), líquido, crédito de passos e extra."""

    steps: float
    estimated: bool
    net_kcal: float
    credit_kcal: float
    extra_kcal: float


def step_session(
    sport_type: Any, label: Any, average_cadence: Any, minutes: Any, net_kcal: Any, kcal_per_step: Any
) -> Optional[StepSession]:
    """Extra da sessão que gera passos = `min(líquido, max(0, líquido − passos × kcal/passo))`; `None` se a atividade não
    gera passos, sem minutos ou sem líquido (quem chama conta a atividade como está). Sem coeficiente o crédito é 0."""
    duracao, liquido = positive_number(minutes), positive_number(net_kcal)
    if duracao is None or liquido is None or not generates_steps(sport_type, label):
        return None
    cadencia = positive_number(average_cadence)
    if cadencia is not None:
        passos, estimado = cadencia * CADENCE_LEGS * duracao, False
    else:
        corrida = _matches_terms(_RUN_TERMS, sport_type, label)
        passos, estimado = (DEFAULT_RUN_STEPS_PER_MIN if corrida else DEFAULT_WALK_STEPS_PER_MIN) * duracao, True
    credito = neat_kcal(passos, kcal_per_step) or 0.0
    return StepSession(passos, estimado, liquido, credito, min(liquido, max(0.0, liquido - credito)))


def neat_kcal(steps: Any, kcal_per_step: Any) -> Optional[float]:
    passos, coef = positive_number(steps), positive_number(kcal_per_step)
    return None if passos is None or coef is None else passos * coef
