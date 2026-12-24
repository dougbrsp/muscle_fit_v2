"""Regras da rotina diária de nutrição (#643 E2b; mapa `docs/motores/FONTES_DA_VERDADE.md` §99).

Duas execuções por dia, no horário de São Paulo (o agendamento é da infraestrutura): a noturna (00:01) faz todos os
passos, na ordem de `RoutineStep`; a de recuperação (05:45) só sincroniza o Intervals (é o sync que confirma o dia anterior) e completa o check-in; NÃO
fecha dia, para não refechar o que o usuário reabriu de madrugada, nem recalcula metas. Não cria regra de fechamento, meta, vigência ou check-in: consome os donos
(`adaptive_energy.CLOSE_SOURCE_AUTO`, `daily_target`, `plan.plan_in_force`, `weekly_checkin`).

Módulo PURO: sem banco, sem FastAPI, sem I/O, sem relógio. `today` é o "hoje" do USUÁRIO, resolvido por quem chama
(`intelligence.dashboard.time_windows.user_today`).
"""

from __future__ import annotations

from datetime import date, timedelta
from enum import Enum
from typing import Final, Mapping, Optional, Sequence

from .daily_target import TargetWindow, phase_period_target_window
from .plan import PublishedPlanRef, plan_in_force


class RoutineStep(str, Enum):
    """Passos da rotina; a ordem de declaração é a ordem de execução."""

    SYNC_ACTIVITIES = "sync_activities"  # Intervals, só se o usuário o configurou
    CLOSE_DAY = "close_day"  # fecha o dia anterior, todos os dias, mesmo com pouco registro
    RECOMPUTE_TARGETS = "recompute_targets"
    WEEKLY_CHECKIN = "weekly_checkin"  # só gera se vencido (`weekly_checkin`)


class RoutineRun(str, Enum):
    NIGHTLY = "nightly"
    CATCH_UP = "catch_up"


RUN_STEPS: Final[Mapping[RoutineRun, tuple[RoutineStep, ...]]] = {
    RoutineRun.NIGHTLY: tuple(RoutineStep),
    RoutineRun.CATCH_UP: (RoutineStep.SYNC_ACTIVITIES, RoutineStep.WEEKLY_CHECKIN),
}

# Usada quando o evento não diz qual é a execução: só um `nightly` explícito fecha dia.
DEFAULT_RUN: Final[RoutineRun] = RoutineRun.CATCH_UP


def steps_for(run: RoutineRun | str) -> tuple[RoutineStep, ...]:
    """Passos da execução, em ordem. Código desconhecido é erro (`ValueError`), nunca vira a noturna."""
    return RUN_STEPS[RoutineRun(run)]


def day_to_close(today: date) -> date:
    """Ontem do usuário."""
    return today - timedelta(days=1)


def routine_target_window(today: date, last_target_date: Optional[date]) -> Optional[TargetWindow]:
    """Metas que a rotina recalcula: do primeiro dia não congelado até a última meta gravada. Só ATUALIZA
    (a regra é de `daily_target.phase_period_target_window`); sem meta aberta, `None`."""
    if last_target_date is None:
        return None
    # Sem início próprio (`date.min`): vale o primeiro dia não congelado.
    return phase_period_target_window(date.min, last_target_date, today)


def is_eligible(plans: Sequence[PublishedPlanRef], today: date) -> bool:
    """O usuário entra na rotina quando há plano publicado em vigor hoje."""
    return plan_in_force(plans, today) is not None


__all__ = [
    "DEFAULT_RUN",
    "RUN_STEPS",
    "RoutineRun",
    "RoutineStep",
    "day_to_close",
    "is_eligible",
    "routine_target_window",
    "steps_for",
]
