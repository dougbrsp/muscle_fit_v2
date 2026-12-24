"""Divergência entre o gasto estimado e o indicado pela balança (#643 E2a). Vive na api-core (`{proxy+}`).

- `GET /nutrition/expenditure-check?user_id=`  o quadro calculado agora (só leitura: nada é materializado nem gravado)

Regra dos motores: a conta, o status, a margem e os textos são de `domain/nutrition/expenditure_check` (e `labels`);
aqui só se leem as linhas e chama-se o dono
(quem alinha por dia e decide o que vale é ele). `load_check` é a mesma carga do snapshot do check-in.
"""

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import date
from typing import Any, Callable, NamedTuple, Optional

from fastapi import APIRouter, Depends, Query, Request

from .access import require_permission
from .access.deps import permissions_for_request
from .db import get_conn
from .db_helpers import connect_or_503
from .domain.nutrition import expenditure_check as check_mod
from .domain.nutrition import labels as nutrition_labels
from .domain.nutrition.adaptive_energy import confidence_level
from .domain.nutrition.energy_expenditure import TdeeMode
from .domain.nutrition.plan import plan_in_force
from .intelligence.dashboard.time_windows import user_today_for
from .nutrition_access import fetch_target_user, resolve_target_user
from .nutrition_energy_service import load_history
from .nutrition_schema import require_diary_tables, require_nutrition_tables
from .nutrition_targets_service import PublishedPlans, compute_day_raw, load_published_plans, load_user_inputs
from .security import Identity

router = APIRouter(prefix="/nutrition", tags=["nutrition"])
logger = logging.getLogger(__name__)


class CheckLoad(NamedTuple):
    """`applicable` falso = sem plano ou plano adaptativo (o quadro não aparece); aplicável sem `check` = falha."""

    applicable: bool
    check: Optional[check_mod.ExpenditureCheck] = None
    tdee_mode: Optional[TdeeMode] = None


def load_check(
    cur: Any, user_id: int, today: date, published: Optional[PublishedPlans] = None,
    release_locks: Callable[[], None] = lambda: None,
) -> CheckLoad:
    """Só leitura e nunca levanta (log só com o tipo da exceção). `published` = planos já lidos (poupa 1 SELECT).
    `release_locks` (só a rota): encerra a transação logo após ler os planos, para o `FOR SHARE` não durar a carga toda."""
    try:
        planos = published if published is not None else load_published_plans(cur, user_id)
        release_locks()
        ref = plan_in_force(planos.refs, today)
        settings = None if ref is None else planos.settings[ref.plan_id]
        if not check_mod.applies(settings):
            return CheckLoad(False)
        # o gasto BRUTO do dia não usa o equilíbrio semanal: sem ele não se leem as semanas extras, as metas nem o Modelo
        settings = replace(settings, weekly_balance=False)
        dias = check_mod.closed_days(today)
        entradas = load_user_inputs(cur, user_id, dias[0], today, today, [settings], planos)
        estado = load_history(cur, user_id, today, entradas.series).state_today
        lidos = {} if estado is None else {w.day: w for w in estado.window}
        estimados = {dia: compute_day_raw(entradas, settings, dia, today).target.tdee.kcal for dia in dias}
        linhas = check_mod.check_days(dias, lidos, estimados, settings.tdee_mode, entradas.intervals_in_sync)
        base = check_mod.ShadowBase() if estado is None else check_mod.ShadowBase(
            kcal=estado.base_kcal,
            confidence_level=confidence_level(estado.confidence).value,
            last_update_day=estado.last_update_day,
            algorithm_version=estado.algorithm_version,
        )
        massa_gorda = None if estado is None else estado.fat_mass_kg
        return CheckLoad(True, check_mod.check_expenditure(linhas, massa_gorda, base), settings.tdee_mode)
    except Exception as erro:  # noqa: BLE001 - isolamento deliberado: o quadro nunca derruba quem chama
        logger.warning("nutrition.expenditure_check_failed error=%s", type(erro).__name__)
        return CheckLoad(True)


def _connect():
    return connect_or_503(get_conn)


def _today_for(conn: Any, user_id: int) -> date:
    """Dia civil do ALUNO (fuso do perfil). Isolado para os testes congelarem."""
    return user_today_for(conn, user_id)


@router.get("/expenditure-check")
def get_expenditure_check(
    request: Request,
    user_id: Optional[int] = Query(default=None),
    identity: Identity = Depends(require_permission("nutricao.plano", "ver")),
):
    aluno = resolve_target_user(identity, permissions_for_request(request, identity), "nutricao.plano", "ver", user_id)
    with _connect() as conn:
        with conn.cursor() as cur:
            require_nutrition_tables(cur)
            require_diary_tables(cur)
            usuario = fetch_target_user(cur, aluno)
        hoje = _today_for(conn, aluno)
        with conn.cursor() as cur:
            lido = load_check(cur, aluno, hoje, release_locks=conn.commit)
    falhou = lido.applicable and lido.check is None
    return {
        "user": usuario,
        "today": hoje.isoformat(),
        "applicable": lido.applicable,
        "check": None if lido.check is None else lido.check.to_dict(),
        "unavailable_label": (
            nutrition_labels.adaptive_unavailable_label(nutrition_labels.ADAPTIVE_UNAVAILABLE_ERROR) if falhou else None
        ),
    }


__all__ = ["CheckLoad", "load_check", "router"]
