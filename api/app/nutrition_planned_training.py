"""Treino previsto de hoje na nutrição (#385 L95a, migração 129): o retrato gravado no toque "Vou treinar hoje" e no
início do treino no app.

Este módulo só lê/grava o retrato e o resolve com os DONOS: Modelo vigente (`template_assignments`), slot do treino mais
próximo (`workout_plan_templates_engine.resolve_upcoming_slot`, a mesma regra do "próximo treino" do dashboard), minutos
(`periodization.time_estimate.estimate_slot_time`). O retrato guarda só slot e minutos (a coluna `kcal` da 129 fica
reservada e sempre NULL): quem decide se o previsto vale no dia e quanto ele soma à meta é o motor (`daily_target`,
`adaptive_energy`), e a kcal exibida é a que a meta somou (`DailyTarget.planned_training_kcal`, fonte única).

Sem a 129 (ordem de deploy): a leitura devolve None; as escritas devolvem 503 citando a migração.
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any, Mapping, Optional

from fastapi import HTTPException

from .domain.nutrition import daily_target as dt
from .domain.nutrition import labels as nutrition_labels
from .domain.nutrition.weekly_balance import sheet_minutes_by_date, strength_slot
from .nutrition_schema import tables_sql

logger = logging.getLogger(__name__)

TABLE = "nutrition_planned_training"
MIGRATION = "129_nutrition_planned_training.py"
ERR_TABLE_MISSING = "nutrition_planned_training_table_missing"
SOURCE_BUTTON, SOURCE_SESSION_START = dt.PLANNED_TRAINING_SOURCES

SLOT_MAX_LEN = 120  # tamanho da coluna `slot`

_COLUMNS = "user_id, local_date, slot, template_id, minutes, source, created_at, cancelled_at"
ACTIVE_SQL = f"SELECT {_COLUMNS} FROM {TABLE} WHERE user_id = %s AND local_date = %s AND cancelled_at IS NULL"
# Um retrato por dia (UNIQUE): marcar de novo regrava e reativa o cancelado. Sem `kcal` (reservada, sempre NULL).
UPSERT_SQL = (
    f"INSERT INTO {TABLE} (user_id, local_date, slot, template_id, minutes, source) "
    "VALUES (%s, %s, %s, %s, %s, %s) "
    "ON DUPLICATE KEY UPDATE slot = VALUES(slot), template_id = VALUES(template_id), minutes = VALUES(minutes), "
    "source = VALUES(source), cancelled_at = NULL"
)
CANCEL_SQL = f"UPDATE {TABLE} SET cancelled_at = CURRENT_TIMESTAMP WHERE user_id = %s AND local_date = %s AND cancelled_at IS NULL"
# #673: fichas ainda não executadas do período (qual conta: `weekly_balance.sheet_minutes_by_date`).
SHEETS_SQL = (
    "SELECT id, plan_date, template_id, template_slot_sequence FROM workout_plans "
    "WHERE user_id = %s AND status = %s AND plan_date BETWEEN %s AND %s"
)

_table_present = False  # cache só do positivo: a tabela não some depois da 129; antes dela, cada chamada relê


def has_table(cur: Any) -> bool:
    global _table_present
    if not _table_present:
        cur.execute(tables_sql(1), (TABLE,))
        _table_present = int((cur.fetchone() or {}).get("n") or 0) >= 1
    return _table_present


def reset_table_cache() -> None:
    """Esquece a detecção (só para testes que simulam a 129 ausente)."""
    global _table_present
    _table_present = False


def require_table(cur: Any) -> None:
    if not has_table(cur):
        raise HTTPException(
            status_code=503,
            detail={"error": ERR_TABLE_MISSING, "migration": MIGRATION,
                    "message": f"O treino previsto exige a migração {MIGRATION}."},
        )


def _float(value: Any) -> Optional[float]:
    return None if value is None else float(value)


def read_active(cur: Any, user_id: int, day: date) -> Optional[dict[str, Any]]:
    """Retrato ativo do dia (público) ou None. Sem a 129: None."""
    if not has_table(cur):
        return None
    cur.execute(ACTIVE_SQL, (int(user_id), day))
    row = cur.fetchone()
    if not row:
        return None
    return {
        "local_date": day.isoformat(),
        "slot": row.get("slot"),
        "template_id": row.get("template_id"),
        "minutes": _float(row.get("minutes")),
        "source": row.get("source"),
        "created_at": row.get("created_at"),
    }


def load_planned_training(cur: Any, user_id: int, day: date) -> Optional[dt.PlannedTraining]:
    """Entrada do motor: o retrato ativo do dia como `PlannedTraining`, ou None (sem retrato ou sem a 129)."""
    row = read_active(cur, user_id, day)
    if row is None or not row["minutes"]:
        return None
    return dt.PlannedTraining(minutes=row["minutes"], source=str(row["source"]))


def template_slots_of(template: Mapping[str, Any]) -> list[tuple[Optional[int], bool, float]]:
    """Slots do Modelo como `(dia da semana 1=seg…7=dom | None, é treino, minutos)`: a entrada de
    `plan.training_weekdays_from_template` e `plan.propose_cycle_from_template` (fonte única da leitura dos slots)."""
    from .intelligence.methodology_volume import is_training_slot_type
    from .periodization.time_estimate import estimate_slot_time

    return [
        (
            int(slot["weekday"]) if slot.get("weekday") is not None else None,
            is_training_slot_type(slot.get("slot_type")),
            estimate_slot_time(slot.get("items") or [])["total_seconds"] / dt.SECONDS_PER_MINUTE,
        )
        for slot in (template.get("slots") or [])
    ]


def _strength_of(slot: Mapping[str, Any], is_training: bool) -> tuple[bool, float]:
    """#698: (gera previsão de força?, segundos de força do slot), pelo dono `weekly_balance.strength_slot`."""
    from .periodization.time_estimate import estimate_slot_time

    tempo = estimate_slot_time(slot.get("items") or [])
    return strength_slot(is_training, tempo["total_seconds"], tempo.get("breakdown", {}).get("cardio", 0.0))


class ModelSlots(list):
    """`template_slots_of` do Modelo ativo, com o id do Modelo, os slots `(sequência, é treino, minutos)` da ficha do dia
    (#673) e a variante sem o "é treino" dos de cardio predominante (#698): `forecast_slots` e `strength_sheet_slots`."""

    def __init__(self, template: Mapping[str, Any], template_id: int) -> None:
        super().__init__(template_slots_of(template))
        self.template_id = int(template_id)
        slots = template.get("slots") or []
        self.forecast_slots = [
            (dia, _strength_of(slot, treino)[0], minutos) for slot, (dia, treino, minutos) in zip(slots, self)
        ]
        self.has_cardio_slot = any(antes[1] and not depois[1] for antes, depois in zip(self, self.forecast_slots))
        self.sheet_slots, self.strength_sheet_slots = (
            [(slot.get("sequence"), treino, minutos) for slot, (_, treino, minutos) in zip(slots, lista)]
            for lista in (self, self.forecast_slots)
        )


def load_sheet_variants(
    cur: Any, user_id: int, date_from: date, date_to: date, model: ModelSlots, *variants: list
) -> list[dict[date, float]]:
    """#673: lê UMA vez as fichas não executadas (`workout_plans.plan_date`) e devolve, por conjunto de slots pedido, os
    minutos por data do dono (`weekly_balance.sheet_minutes_by_date`). Falha de leitura: aviso no log e nenhuma ficha."""
    from .workout_plan_edit_rules import PLANNED_PLAN_STATUS

    try:
        cur.execute(SHEETS_SQL, (int(user_id), PLANNED_PLAN_STATUS, date_from, date_to))
        fichas = cur.fetchall() or []
        return [sheet_minutes_by_date(fichas, model.template_id, slots) for slots in variants]
    except Exception:  # noqa: BLE001 - isolamento deliberado: a meta nunca cai por causa da leitura da ficha
        logger.warning("nutrition.day_sheets_failed user_id=%s", user_id, exc_info=True)
        return [{} for _ in variants]


def load_sheet_minutes(cur: Any, user_id: int, date_from: date, date_to: date, model: ModelSlots) -> dict[date, float]:
    """`load_sheet_variants` só com os slots de sempre (`model.sheet_slots`)."""
    return load_sheet_variants(cur, user_id, date_from, date_to, model, model.sheet_slots)[0]


def load_template_slots(user_id: int) -> Optional[list[tuple[Optional[int], bool, float]]]:
    """Slots do Modelo ativo do aluno (equilíbrio semanal, #598; `ModelSlots`); None = sem Modelo atribuído."""
    from .template_assignments import resolve_active_template_id
    from .workout_plan_templates_engine import get_template_if_assigned

    template_id = resolve_active_template_id(user_id)
    template = get_template_if_assigned(template_id, user_id) if template_id is not None else None
    return None if template is None else ModelSlots(template, template_id)


class PlannedTrainingUnavailable(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _resolve_slot(user_id: int) -> tuple[Optional[int], Optional[Mapping[str, Any]]]:
    """(Modelo vigente, slot do treino mais próximo) pelos donos; cada um abre a própria transação. Isolado para os testes."""
    from .template_assignments import resolve_active_template_id
    from .workout_plan_templates_engine import get_template_if_assigned, resolve_upcoming_slot

    template_id = resolve_active_template_id(user_id)
    template = get_template_if_assigned(template_id, user_id) if template_id is not None else None
    if template is None:
        return None, None
    return template_id, resolve_upcoming_slot(template, user_id)


def _slot_label(slot: Mapping[str, Any]) -> str:
    nome = slot.get("name") or slot.get("sequence")
    return str(nome if nome is not None else nutrition_labels.PLANNED_TRAINING_SLOT_FALLBACK_LABEL)[:SLOT_MAX_LEN]


def resolve_suggestion(cur: Any, user_id: int, day: date) -> dict[str, Any]:
    """O previsto de hoje pelos donos: {slot, template_id, minutes} (sem kcal: a exibida é a que a meta somou). Sem Modelo
    ativo ou com tempo zero levanta `PlannedTrainingUnavailable` com o código (nenhum default inventado). Slot de cardio
    predominante (#698): só os minutos de força."""
    template_id, slot = _resolve_slot(user_id)
    if template_id is None or not slot:
        raise PlannedTrainingUnavailable(dt.ERR_PLANNED_TRAINING_NO_TEMPLATE)
    segundos = _strength_of(slot, True)[1]
    if not segundos:
        raise PlannedTrainingUnavailable(dt.ERR_PLANNED_TRAINING_NO_ESTIMATE)
    return {
        "slot": _slot_label(slot),
        "template_id": template_id,
        "minutes": segundos / dt.SECONDS_PER_MINUTE,
    }


def suggestion_public(cur: Any, user_id: int, day: date) -> dict[str, Any]:
    """Rótulo do botão ("Treino X, ~N min") antes do toque, ou o código e o rótulo de por que não há previsto."""
    try:
        return {"available": True, **resolve_suggestion(cur, user_id, day)}
    except PlannedTrainingUnavailable as erro:
        return {"available": False, "error": erro.code, "message": nutrition_labels.limitation_label(erro.code)}


def day_public(
    cur: Any, user_id: int, day: date, today: date, has_completed_session: bool
) -> tuple[Optional[dict[str, Any]], Optional[dict[str, Any]]]:
    """(previsto que vale, oferta do botão) para o bloco `training` do diário. Só hoje, sem sessão concluída
    (`adaptive_energy.planned_training_applies`) e com a 129; fora disso `(None, None)`. A oferta só existe sem retrato
    ativo; sua falha nunca derruba o diário."""
    from .domain.nutrition.adaptive_energy import planned_training_applies

    if not planned_training_applies(day, today, has_completed_session) or not has_table(cur):
        return None, None
    ativo = read_active(cur, user_id, day)
    if ativo is not None:
        return ativo, None
    try:
        return None, suggestion_public(cur, user_id, day)
    except Exception as erro:  # noqa: BLE001 - seção aditiva: o diário não cai por causa dela
        logger.warning("nutrition.planned_training_offer_failed error=%s", type(erro).__name__)
        return None, None


def record(cur: Any, user_id: int, day: date, suggestion: Mapping[str, Any], source: str) -> None:
    cur.execute(
        UPSERT_SQL,
        (int(user_id), day, suggestion["slot"], suggestion["template_id"], suggestion["minutes"], source),
    )


def cancel(cur: Any, user_id: int, day: date) -> None:
    cur.execute(CANCEL_SQL, (int(user_id), day))


def record_on_session_start(user_id: int, local_date: date) -> None:
    """Início do treino no app = confirmação automática do previsto de HOJE (só se ainda não houver retrato ativo). NUNCA
    levanta: o início do treino não pode cair por causa da nutrição (só log de aviso com o tipo da exceção)."""
    try:
        from .db import transaction
        from .intelligence.dashboard.time_windows import user_today_for

        with transaction() as conn:
            if user_today_for(conn, user_id) != local_date:
                return
            with conn.cursor() as cur:
                if not has_table(cur) or read_active(cur, user_id, local_date) is not None:
                    return
                record(cur, user_id, local_date, resolve_suggestion(cur, user_id, local_date), SOURCE_SESSION_START)
    except PlannedTrainingUnavailable:
        return
    except Exception as erro:  # noqa: BLE001 - isolamento deliberado: o início do treino nunca cai por isto
        logger.warning("nutrition.planned_training_session_start_failed error=%s", type(erro).__name__)


__all__ = [
    "ModelSlots", "PlannedTrainingUnavailable", "cancel", "has_table", "load_planned_training", "load_sheet_minutes",
    "load_sheet_variants", "read_active", "record",
    "record_on_session_start", "require_table", "reset_table_cache", "resolve_suggestion", "suggestion_public",
]
