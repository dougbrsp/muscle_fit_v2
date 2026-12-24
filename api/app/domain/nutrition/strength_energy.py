"""MET do treino de força pela densidade da sessão (#643). Dono único; só o modo NEAT usa.

No NEAT a kcal do relógio acompanha quase só a frequência cardíaca: vira referência exibida, e o gasto sai de

    densidade = tempo de execução ponderado ÷ duração da sessão
    MET = PAUSE_MET + k × densidade, limitado a [PAUSE_MET, MET_STRENGTH_VIGOROUS]

- Contam TODAS as séries executadas, inclusive aquecimento e ajuste.
- Tempo da série: por tempo, a duração; senão reps × `EXEC_SECONDS_PER_REP` (dono `periodization/time_estimate`).
  Com lados separados, `reps` é só o pior lado (`domain/set_sides`): o executado é a soma dos lados informados.
- Agachamento, dobradiça de quadril e avanço/unilateral pesam `HEAVY_MOVEMENT_WEIGHT` no tempo.
- k é DERIVADO: a sessão de referência (ponto médio de `REFERENCE_REPS_RANGE`, pausa de
  `REFERENCE_PAUSE_SECONDS`) dá o MET de múltiplos exercícios do Compendium.
- RPE não entra: nos dados reais fica quase sempre entre 9 e 10 e não separa as sessões.
- Sem séries não há densidade: vale o MET de referência (densidade 0 seria outra coisa: só pausa).

PAUSE_MET, a pausa de referência, a faixa de reps e a janela recente são premissas de desenho, sem fonte
bibliográfica. A kcal, o desconto do repouso e a precedência sobre a kcal informada são de `energy_expenditure`.
Módulo PURO: sem banco, sem I/O.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from statistics import median
from typing import Any, Final, Iterable, Mapping, Optional, Sequence

from ..movement_patterns import code_for_label, normalize_movement
from ..set_measures import SetMeasure, normalize_measure
from .activity_energy import SECONDS_PER_MINUTE
from .anthropometrics import positive_number
from .energy_expenditure import (
    MET_STRENGTH_MULTIPLE_EXERCISES,
    MET_STRENGTH_SQUAT_DEADLIFT,
    MET_STRENGTH_VIGOROUS,
)

STRENGTH_MODEL_VERSION: Final[str] = "strength-density-v1"  # código público: gravado na meta e no hash do dia NEAT
PAUSE_MET: Final[float] = 2.0
REFERENCE_REPS_RANGE: Final[tuple[int, int]] = (8, 15)
REFERENCE_PAUSE_SECONDS: Final[int] = 90
RECENT_DENSITY_WINDOW_DAYS: Final[int] = 28  # sessões que entram na densidade mediana do treino previsto
HEAVY_MOVEMENT_CODES: Final[frozenset[str]] = frozenset({"agachar", "dobradica_quadril", "avanco_unilateral"})
HEAVY_MOVEMENT_WEIGHT: Final[float] = (MET_STRENGTH_SQUAT_DEADLIFT - 1.0) / (MET_STRENGTH_MULTIPLE_EXERCISES - 1.0)

DURATION_SOURCE_WATCH: Final[str] = "watch"
DURATION_SOURCE_APP: Final[str] = "app"
DURATION_SOURCE_PLANNED: Final[str] = "planned"
DURATION_SOURCE_MIXED: Final[str] = "mixed"


@dataclass(frozen=True)
class StrengthSet:
    """Uma série EXECUTADA, como está em `exercise_sets`; `movement` = `exercise_catalog.movement` (rótulo)."""

    reps: Any = None
    duration_seconds: Any = None
    movement: Any = None
    measure: Any = None
    reps_left: Any = None
    reps_right: Any = None


@dataclass(frozen=True)
class SessionModel:
    """O que o modelo decidiu de uma sessão; `density`/`execution_seconds` None = sem séries (MET de referência)."""

    met: float
    minutes: float
    duration_source: str
    density: Optional[float] = None
    execution_seconds: Optional[float] = None


def _exec_seconds_per_rep() -> int:
    # Import tardio: o pacote `periodization` carrega banco, IA e o próprio `domain.nutrition` (ciclo de import).
    from ...periodization.time_estimate import EXEC_SECONDS_PER_REP

    return EXEC_SECONDS_PER_REP


def _weighted_set_seconds(item: StrengthSet) -> float:
    if normalize_measure(item.measure) is SetMeasure.DURATION:
        segundos = positive_number(item.duration_seconds) or 0.0
    else:
        lados = [valor for valor in (positive_number(item.reps_left), positive_number(item.reps_right)) if valor]
        reps = sum(lados) if lados else (positive_number(item.reps) or 0.0)
        segundos = reps * _exec_seconds_per_rep()
    pesado = code_for_label(normalize_movement(item.movement)) in HEAVY_MOVEMENT_CODES
    return segundos * HEAVY_MOVEMENT_WEIGHT if pesado else segundos


def execution_seconds(sets: Iterable[StrengthSet]) -> Optional[float]:
    """Tempo de execução ponderado das séries; None sem nenhuma série com tempo."""
    total = sum(_weighted_set_seconds(item) for item in sets)
    return total if total > 0 else None


def met_per_density() -> float:
    """k: faz a sessão de referência dar `MET_STRENGTH_MULTIPLE_EXERCISES`."""
    trabalho = sum(REFERENCE_REPS_RANGE) / 2 * _exec_seconds_per_rep()
    densidade = trabalho / (trabalho + REFERENCE_PAUSE_SECONDS)
    return (MET_STRENGTH_MULTIPLE_EXERCISES - PAUSE_MET) / densidade


def met_for_density(density: Optional[float]) -> float:
    if density is None:
        return MET_STRENGTH_MULTIPLE_EXERCISES
    return min(max(PAUSE_MET + met_per_density() * density, PAUSE_MET), MET_STRENGTH_VIGOROUS)


def _duration(session: Any) -> tuple[Optional[float], str]:
    """Minutos do relógio vinculado; sem eles, os do app (que inflam quando a sessão é esquecida aberta)."""
    relogio = positive_number(session.watch_duration_min)
    if relogio is not None:
        return relogio, DURATION_SOURCE_WATCH
    return positive_number(session.duration_min), DURATION_SOURCE_APP


def session_model(session: Any) -> Optional[SessionModel]:
    """Modelo de uma sessão (`energy_expenditure.SessionKcal`); None sem duração. É o `strength_model` que o motor de
    gasto recebe no modo NEAT."""
    minutos, origem = _duration(session)
    if minutos is None:
        return None
    segundos = execution_seconds(session.sets)
    densidade = None if segundos is None else segundos / (minutos * SECONDS_PER_MINUTE)
    return SessionModel(met_for_density(densidade), minutos, origem, densidade, segundos)


def model_block(
    met: float, minutes: Optional[float], duration_source: str, density: Optional[float] = None,
    watch_kcal: Optional[float] = None,
) -> dict[str, Any]:
    """Bloco do modelo gravado na parcela/linha e mostrado na tela (único construtor)."""
    return {
        "model_version": STRENGTH_MODEL_VERSION, "met": met, "density": density, "minutes": minutes,
        "duration_source": duration_source, "watch_kcal": watch_kcal,
    }


def day_block(models: Sequence[SessionModel], watch_kcals: Iterable[Optional[float]] = ()) -> dict[str, Any]:
    """Modelo do dia (`model_block`) das sessões modeladas (`models` não vazio): MET ponderado pelos minutos, densidade
    só das sessões com séries, kcal do relógio somada."""
    minutos = sum(m.minutes for m in models)
    com_series = [m for m in models if m.execution_seconds is not None]
    origens = {m.duration_source for m in models}
    relogio = [kcal for kcal in watch_kcals if kcal is not None]
    return model_block(
        sum(m.met * m.minutes for m in models) / minutos,
        minutos,
        origens.pop() if len(origens) == 1 else DURATION_SOURCE_MIXED,
        None if not com_series else (
            sum(m.execution_seconds for m in com_series)
            / (sum(m.minutes for m in com_series) * SECONDS_PER_MINUTE)
        ),
        float(sum(relogio)) if relogio else None,
    )


def recent_density_start(today: date) -> date:
    """Primeiro dia da janela de `recent_density` (quem lê o banco começa daqui)."""
    return today - timedelta(days=RECENT_DENSITY_WINDOW_DAYS)


def recent_density(sessions_by_day: Mapping[date, Iterable[Any]], today: date) -> Optional[float]:
    """Densidade mediana das sessões (`SessionKcal`) de `[recent_density_start(today), today)`, para o treino previsto;
    None sem histórico com séries. Os dias fora da janela são ignorados."""
    inicio = recent_density_start(today)
    sessoes = (sessao for dia, do_dia in sessions_by_day.items() if inicio <= dia < today for sessao in do_dia)
    densidades = [modelo.density for modelo in map(session_model, sessoes) if modelo and modelo.density is not None]
    return median(densidades) if densidades else None


def hash_inputs(sessions: Sequence[Any], planned_density: Optional[float] = None) -> dict[str, Any]:
    """O que entra no hash do dia NEAT: a versão (sempre) e o que muda o resultado."""
    sessoes = []
    for sessao in sessions:
        minutos, origem = _duration(sessao)
        sessoes.append({
            "calories_kcal": positive_number(sessao.calories_kcal), "manual_kcal": bool(sessao.manual_kcal),
            "minutes": minutos, "duration_source": origem, "execution_seconds": execution_seconds(sessao.sets),
        })
    dados: dict[str, Any] = {"version": STRENGTH_MODEL_VERSION, "sessions": sessoes}
    if planned_density is not None:
        dados["planned_density"] = planned_density
    return dados


__all__ = [
    "DURATION_SOURCE_APP",
    "DURATION_SOURCE_MIXED",
    "DURATION_SOURCE_PLANNED",
    "DURATION_SOURCE_WATCH",
    "HEAVY_MOVEMENT_CODES",
    "HEAVY_MOVEMENT_WEIGHT",
    "PAUSE_MET",
    "RECENT_DENSITY_WINDOW_DAYS",
    "REFERENCE_PAUSE_SECONDS",
    "REFERENCE_REPS_RANGE",
    "STRENGTH_MODEL_VERSION",
    "SessionModel",
    "StrengthSet",
    "day_block",
    "execution_seconds",
    "hash_inputs",
    "met_for_density",
    "met_per_density",
    "model_block",
    "recent_density",
    "recent_density_start",
    "session_model",
]
