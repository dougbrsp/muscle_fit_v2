"""Entrypoint da Lambda `musclefit-intervals-sync` (melhoria M2).

Mesma imagem das demais Lambdas sem servidor HTTP (`api/Dockerfile.ai`,
ENTRYPOINT awslambdaric), so trocando o `image_config.command` - o mesmo
padrao de plan-generator/cardio-agent/migrations. Infra em
`infra/lambda_intervals_sync.tf`: o EventBridge dispara esta funcao pelo
agendamento definido la.

Depois do sync, a mesma invocacao roda a rotina diaria de nutricao (#643 E2b,
`app/nutrition_daily_routine`): a execucao `nightly` (00:01) fecha o dia
anterior, recalcula as metas abertas e gera o check-in vencido; a `catch_up`
(05:45) so completa o check-in. Os passos de cada uma sao do motor
(`domain/nutrition/daily_routine`).

Evento (todos os campos opcionais):
    {"days": 30, "user_ids": [1, 2], "dry_run": false, "run": "nightly"}

- `days`   janela em dias (default `INTERVALS_SYNC_DAYS`, ou 30);
- `user_ids` restringe a execucao (troubleshooting); sem o campo, roda para
  TODOS os usuarios com Intervals.icu configurado - e, no sync, so para eles
  (a rotina atende todo usuario ativo com plano em vigor);
- `dry_run` faz todo o trabalho e da rollback (default false; a regra
  agendada nao manda o campo);
- `run`    `nightly` ou `catch_up` (ausente = `catch_up`): so `nightly`
  explicito fecha dia. `user_ids` e `dry_run` valem tambem para a rotina.

Evento nulo vale como `{}`. Evento que nao seja objeto, campo desconhecido, `days` que nao seja
inteiro ou `user_ids` que nao seja lista de inteiros e recusado
antes de qualquer escrita (um `dry_run` digitado errado nao pode gravar).

Falha do Intervals para um usuario NAO falha a invocacao: vai para `failures`
no retorno e para o evento `intervals_sync.user_failed`. A invocacao termina
com FunctionError (a AWS tenta de novo e o alarme de erro da funcao dispara)
se a lista de usuarios nao puder ser lida ou se algum passo da rotina falhar
(`routine.failures`), sempre depois de atender todos os usuarios; os passos
sao idempotentes.
"""

from __future__ import annotations

import json
import logging

# Igual a lambda_plan_generator/lambda_cardio_agent: resolver segredos ANTES
# de importar modulo de negocio (a chave de criptografia dos segredos do
# usuario e lida de SECRET_ENCRYPTION_KEY_SECRET_ARN).
from .secrets_bootstrap import load_secrets

load_secrets()

from . import intervals_sync  # noqa: E402
from .logging_config import configure_logging  # noqa: E402
from .runtime_guard import exigir_data_api_em_lambda  # noqa: E402

logger = logging.getLogger("musclefit.lambda_intervals_sync")


class IntervalsSyncEventError(Exception):
    """Evento malformado - falha explicita, sem adivinhar o que foi pedido."""


_EVENT_KEYS = frozenset({"days", "user_ids", "dry_run", "run"})


def _guard_backend_in_lambda() -> None:
    # Regra anti-vazamento dev/prod (mesma de app/migrate.py): dentro de uma
    # Lambda real o backend TEM que ser o Data API.
    exigir_data_api_em_lambda(IntervalsSyncEventError)


def _user_ids(raw):
    if raw is None:
        return None
    if not isinstance(raw, (list, tuple)) or not raw:
        raise IntervalsSyncEventError(f"user_ids invalido: {raw!r} (esperado lista nao vazia de inteiros)")
    if any(type(value) is not int for value in raw):  # `bool` e subclasse de int; fracao seria truncada
        raise IntervalsSyncEventError(f"user_ids invalido: {raw!r} (esperado lista de inteiros)")
    return list(raw)


def _days(raw):
    if raw is not None and type(raw) is not int:  # sem `bool`, fracao truncada ou texto convertido
        raise IntervalsSyncEventError(f"days invalido: {raw!r} (esperado inteiro)")
    return raw


def _dry_run(raw) -> bool:
    if raw is None:
        return False
    if not isinstance(raw, bool):
        raise IntervalsSyncEventError(f"dry_run invalido: {raw!r} (esperado true ou false)")
    return raw


class DailyRoutineFailed(Exception):
    """Algum passo da rotina falhou (ja registrado em log): a invocacao precisa terminar com erro."""


def _run(raw):
    from .domain.nutrition.daily_routine import DEFAULT_RUN, RoutineRun

    if raw is None:
        return DEFAULT_RUN
    try:
        return RoutineRun(raw)
    except ValueError as exc:
        raise IntervalsSyncEventError(f"run invalido: {raw!r} (esperado nightly ou catch_up)") from exc


def handler(event, context) -> dict:
    configure_logging()
    logging.getLogger().setLevel(logging.INFO)
    _guard_backend_in_lambda()

    payload = {} if event is None else event
    if not isinstance(payload, dict):
        raise IntervalsSyncEventError(f"evento invalido: {event!r} (esperado objeto)")
    unknown = set(payload) - _EVENT_KEYS
    if unknown:
        raise IntervalsSyncEventError(f"campo desconhecido no evento: {', '.join(sorted(map(str, unknown)))}")
    user_ids = _user_ids(payload.get("user_ids"))
    days = _days(payload.get("days"))
    dry_run = _dry_run(payload.get("dry_run"))
    run = _run(payload.get("run"))

    from .domain.nutrition.daily_routine import RoutineStep, steps_for

    result: dict = {}
    sync_error = None
    if RoutineStep.SYNC_ACTIVITIES in steps_for(run):
        try:
            result = intervals_sync.sync_users(user_ids, days=days, dry_run=dry_run).to_dict()
        except intervals_sync.IntervalsSyncError as exc:
            sync_error = exc  # a rotina vale tambem para quem nao tem Intervals: roda e o erro volta no fim
    try:
        # So depois do sync: uma falha ao importar a rotina nao pode derrubar a sincronizacao.
        from . import nutrition_daily_routine

        routine = nutrition_daily_routine.run_routine(run, user_ids=user_ids, dry_run=dry_run)
    except Exception:
        if sync_error is not None:
            raise sync_error
        raise
    result["routine"] = routine.to_dict()
    logger.info("resultado: %s", json.dumps(result, default=str))
    if sync_error is not None:
        raise sync_error
    if routine.failures:
        raise DailyRoutineFailed(f"rotina diaria: {len(routine.failures)} passo(s) falharam")
    return result
