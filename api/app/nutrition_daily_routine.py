"""Rotina diária de nutrição (#643 E2b): o que a Lambda `musclefit-intervals-sync` faz depois do sync.

Só orquestração. Quais passos cada execução faz, o dia a fechar, a janela das metas e quem entra são do motor
(`domain/nutrition/daily_routine`, §99 do mapa `docs/motores/FONTES_DA_VERDADE.md`); fechar, recalcular e gerar o
check-in são dos donos que as rotas já usam. O passo do Intervals fica no handler (`intervals_sync.sync_users`).

Uma conexão por unidade de trabalho (a elegibilidade e cada passo): na Data API a transação só abre no construtor da
conexão, e depois de `commit`/`rollback` ela grava em autocommit. Um commit por passo: a falha de um passo não desfaz os
anteriores nem impede os outros usuários, mas encerra os passos seguintes daquele usuário (regra de `daily_routine`), e a
repetição é idempotente. `dry_run` executa e dá rollback em cada passo (um passo não enxerga o que o anterior faria).
Log só com id do usuário, passo e TIPO do erro, nunca a mensagem da exceção.
"""

from __future__ import annotations

import time
from contextlib import contextmanager, suppress
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any, Callable, Iterator, Optional, Sequence

from . import nutrition_adjustments as adjustments
from . import nutrition_checkins as checkins
from . import nutrition_targets_service as targets
from .domain.nutrition.adaptive_energy import CLOSE_SOURCE_AUTO
from .domain.nutrition.daily_routine import (
    RoutineRun,
    RoutineStep,
    day_to_close,
    is_eligible,
    routine_target_window,
    steps_for,
)
from .intelligence.dashboard.time_windows import user_today_for
from .nutrition_schema import PLANS_TABLE, has_nutrition_tables
from .observability import log_event

EVENT_STARTED = "nutrition_routine.started"
EVENT_STEP_FAILED = "nutrition_routine.step_failed"
EVENT_FINISHED = "nutrition_routine.finished"

# "Passo" das falhas antes dos passos do motor (conexão, fuso, leitura dos planos).
STEP_ELIGIBILITY = "eligibility"

# Candidatos: conta ativa com algum plano publicado; a vigência é do motor (`is_eligible`).
CANDIDATES_SQL = (
    f"SELECT DISTINCT u.id AS id FROM users u JOIN {PLANS_TABLE} p ON p.user_id = u.id "
    "WHERE u.is_active = 1 AND p.status = %s ORDER BY u.id"
)


@dataclass(frozen=True)
class RoutineFailure:
    user_id: int
    step: str
    reason_code: str


@dataclass
class RoutineReport:
    run: str
    dry_run: bool
    users_eligible: int = 0
    steps_done: dict[str, int] = field(default_factory=dict)  # passo -> usuários em que houve trabalho
    checkins_created: int = 0
    failures: list[RoutineFailure] = field(default_factory=list)
    duration_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _default_conn_factory() -> Any:
    from .db import get_conn

    return get_conn()


def _close_day(conn: Any, user_id: int, today: date) -> bool:
    with conn.cursor() as cur:
        adjustments.close_day(cur, user_id, day_to_close(today), source=CLOSE_SOURCE_AUTO)
    return True


def _recompute_targets(conn: Any, user_id: int, today: date) -> bool:
    with conn.cursor() as cur:
        ultimo = targets.last_target_date(cur, user_id)
    janela = routine_target_window(today, ultimo)
    if janela is None:
        return False
    targets.ensure_daily_targets(conn, user_id, janela, today=today)
    return True


def _weekly_checkin(conn: Any, user_id: int, today: date) -> bool:
    with conn.cursor() as cur:
        if not checkins.tables_ready(cur):
            return False
    return checkins.ensure_checkin(conn, user_id, today)["created"]


_STEPS: dict[RoutineStep, Callable[[Any, int, date], bool]] = {
    RoutineStep.CLOSE_DAY: _close_day,
    RoutineStep.RECOMPUTE_TARGETS: _recompute_targets,
    RoutineStep.WEEKLY_CHECKIN: _weekly_checkin,
}


@contextmanager
def _unit_of_work(factory: Callable[[], Any], *, commit: bool) -> Iterator[Any]:
    """Conexão própria, encerrada uma única vez. Na falha, o `close` descarta a transação (nos dois backends)."""
    conn = factory()
    try:
        yield conn
        if commit:
            conn.commit()
        else:
            conn.rollback()
    finally:
        with suppress(Exception):  # não troca o erro do passo pelo erro do `close`
            conn.close()


def _fail(report: RoutineReport, user_id: int, step: str, exc: BaseException) -> None:
    failure = RoutineFailure(user_id=user_id, step=step, reason_code=type(exc).__name__)
    report.failures.append(failure)
    log_event(EVENT_STEP_FAILED, user_id=user_id, step=step, reason_code=failure.reason_code)


def _candidates(factory: Callable[[], Any], user_ids: Optional[Sequence[int]]) -> list[int]:
    conn = factory()
    try:
        with conn.cursor() as cur:
            if not has_nutrition_tables(cur):
                return []
            cur.execute(CANDIDATES_SQL, (targets.PUBLISHED,))
            ids = [int(row["id"]) for row in cur.fetchall() or []]
    finally:
        with suppress(Exception):  # a lista já foi lida (ou o erro da leitura é o que vale)
            conn.close()
    if user_ids:
        pedidos = {int(value) for value in user_ids}
        ids = [value for value in ids if value in pedidos]
    return ids


def _run_user(
    factory: Callable[[], Any], user_id: int, steps: Sequence[RoutineStep], today_for: Callable[[Any, int], date],
    report: RoutineReport,
) -> None:
    try:
        with _unit_of_work(factory, commit=False) as conn:  # só leitura: o rollback solta o FOR SHARE dos planos
            hoje = today_for(conn, user_id)
            with conn.cursor() as cur:
                elegivel = is_eligible(targets.load_published_plans(cur, user_id).refs, hoje)
    except Exception as exc:  # noqa: BLE001
        _fail(report, user_id, STEP_ELIGIBILITY, exc)
        return
    if not elegivel:
        return
    report.users_eligible += 1
    for step in steps:
        try:
            with _unit_of_work(factory, commit=not report.dry_run) as conn:
                feito = _STEPS[step](conn, user_id, hoje)
        except Exception as exc:  # noqa: BLE001 - os outros usuários seguem
            _fail(report, user_id, step.value, exc)
            return
        if feito:  # já depois do commit (no `dry_run`, do rollback)
            report.steps_done[step.value] = report.steps_done.get(step.value, 0) + 1
            report.checkins_created += int(step is RoutineStep.WEEKLY_CHECKIN)


def run_routine(
    run: RoutineRun | str,
    *,
    user_ids: Optional[Sequence[int]] = None,
    dry_run: bool = False,
    conn_factory: Optional[Callable[[], Any]] = None,
    today_for: Callable[[Any, int], date] = user_today_for,
) -> RoutineReport:
    """Passos da execução `run` (menos o sync) para cada usuário elegível. Só levanta se a lista não puder ser lida."""
    inicio = time.monotonic()
    factory = conn_factory or _default_conn_factory
    report = RoutineReport(run=RoutineRun(run).value, dry_run=dry_run)
    steps = [step for step in steps_for(run) if step in _STEPS]
    candidatos = _candidates(factory, user_ids)
    log_event(EVENT_STARTED, run=report.run, users_candidates=len(candidatos), dry_run=dry_run)

    for user_id in candidatos:
        _run_user(factory, user_id, steps, today_for, report)

    report.duration_ms = int((time.monotonic() - inicio) * 1000)
    log_event(
        EVENT_FINISHED, run=report.run, dry_run=dry_run, users_eligible=report.users_eligible,
        checkins_created=report.checkins_created, failures=len(report.failures), duration_ms=report.duration_ms,
        **{f"step_{step}": total for step, total in report.steps_done.items()},
    )
    return report
