"""Materialização das metas diárias de nutrição (plano §5 E2 e §8.1; Lote L2b).

`ensure_daily_targets(conn, user_id, window)` é idempotente:

1. lê os planos PUBLICADOS do aluno (vigente e substituídos) com `FOR SHARE`
   dentro da transação (uma publicação concorrente espera este cálculo terminar,
   ou este espera a publicação: nunca se regrava uma meta com o plano antigo) e
   decide o plano de cada dia pelo motor (`domain/nutrition/plan.plan_in_force`);
2. pergunta ao motor quais dias da janela escrever
   (`daily_target.days_to_materialize`: nunca dia congelado; meta nova só até
   `window.create_until`);
3. lê as séries cruas do aluno — perfil (`users`), bioimpedância
   (`body_composition`), fita (`body_measurements`: pescoço, cintura, quadril) —
   e as sessões CONCLUÍDAS (`activities`, `session_status = 'done'`);
4. para cada dia: sujeito (`SubjectSeries.readings_on` → `resolve_subject`),
   contexto (`day_context_for`), parâmetros (`PlanSettings.plan_params`) e
   `compute_daily_target`; grava em lote (`executemany`) só o que mudou (plano,
   versão do motor ou o hash das entradas);
5. devolve as linhas da janela (inclusive as congeladas, intactas).

Diário (L4, risco R8): `ensure_diary_targets(conn, user_id, days)` pergunta ao
motor o que fazer com a meta de cada dia lido (`daily_target.diary_target_action`):
materializa os não congelados pelo fluxo acima (`diary_window`), só lê os
congelados com meta e grava UMA vez (`INSERT ... ON DUPLICATE KEY UPDATE id = id`,
nunca sobrescreve) a meta do dia que congelou sem meta, marcada pelo motor
(`backfill_limitations`, `backfill_marker`). Sem plano em vigor no dia, nada.

Regra dos motores (`docs/motores/FONTES_DA_VERDADE.md` §3.7 e §47): este módulo
não calcula nada de nutrição. Escolha de leitura, %G, TMB, kcal do treino,
congelamento, janelas e vigência são do motor; aqui só há SQL, a cópia dos
campos do `DailyTarget` para as colunas e uma comparação de igualdade (hash das
entradas) para não regravar o que não mudou. Sem plano publicado, nada é
materializado.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Callable, Iterable, Optional, Sequence

from .body_measurements_schema import has_body_measurements_table
from .domain.calories_source import CALORIES_SOURCE_MANUAL, resolve_calories_source
from .domain.nutrition import ENGINE_VERSION, compute_daily_target
from .domain.nutrition import neat as neat_mod
from .domain.nutrition import phases as phases_mod
from .domain.nutrition import strength_energy
from .domain.nutrition import weekly_balance as weekly_balance_mod
from .domain.session_status import SESSION_STATUS_DONE
from .domain.nutrition import labels as nutrition_labels
from .domain.nutrition.activity_energy import ActivityCorrection, activity_duration_seconds
from .domain.nutrition.carb_cycling import DEFAULT_CARB_CYCLE_POLICY, DayPriority, stored_cycle_days
from .domain.nutrition.energy_expenditure import (
    NO_EXTRA_ACTIVITY_KCAL as NO_EXTRA_ACTIVITY,
    ExtraActivity,
    TdeeBasis,
    activity_total_kcal,
    extra_activity_kcal,
    has_counted_strength,
    neat_input_for,
    intervals_in_sync,
)
from .domain.nutrition.body_composition import resolved_fat_mass_kg
from .domain.nutrition.daily_target import (
    maintenance_phase_applies,
    DailyTarget,
    DayContext,
    PlannedTraining,
    SessionFacts,
    TargetAction,
    TargetWindow,
    backfill_limitations,
    backfill_marker,
    day_context_for,
    days_to_materialize,
    history_forecast_applied,
    diary_target_action,
    diary_window,
    is_target_frozen,
    session_kcal_of,
    was_backfilled,
)
from .domain.nutrition.plan import (
    ERR_INVALID_CODE,
    FIELD_CARB_CYCLE_POLICY,
    MANUAL_TRAINING_MODE_KEY,
    PROJECTION_TRAINING_WINDOW_DAYS,
    PlanSettings,
    PublishedPlanRef,
    build_plan_settings,
    plan_in_force,
    training_kcal_of_day,
    training_weekdays_from_template,
)
from .domain.nutrition.weekly_budget import target_macros, week_days
from .domain.nutrition.strategy import Strategy
from .domain.steps import daily_max
from .domain.nutrition.subject import NAVY_SITE_FIELDS, Reading, ResolvedSubject, SubjectSeries, resolve_subject
from .intelligence.dashboard.time_windows import user_today_for
from .intervals_activity_kind import classify
from .nutrition_adjustments import load_corrections
from .nutrition_energy_service import (
    APP_SESSIONS_SQL,
    EnergyHistory,
    WeightReading,
    _as_datetime,
    corrections_of,
    energy_key,
    load_history,
)
from .nutrition_phase_periods import load_phase_periods
from .nutrition_planned_training import ModelSlots, load_planned_training, load_sheet_variants, load_template_slots
from .steps import load_daily_steps
from .nutrition_schema import CARDIO_FORECAST_DISMISSALS_TABLE, has_cardio_forecast_dismissals_table
from .set_types import sql_set_confirmed
from .nutrition_schema import _has_column, _has_tables, has_plan_energy_columns, has_plan_policy_column, has_plan_refeed_column

logger = logging.getLogger(__name__)

PLANS_TABLE = "nutrition_plans"
STEPS_TABLE = "daily_steps"
TARGETS_TABLE = "nutrition_daily_targets"
PUBLISHED = "published"

# Colunas do plano que viram `PlanSettings` (nomes da 078).
PLAN_SETTINGS_COLUMNS = (
    "strategy, advanced, bmr_formula, activity_level, training_kcal_mode, goal_body_fat_percent, goal_weight_kg, "
    "weekly_rate_share, surplus_share, protein_g_per_kg, fat_kcal_share, carb_min_g_per_kg, meals_per_day, "
    "macro_priority, manual_targets_json, carb_cycling_json, maintenance_kcal_adjust, diet_break_pattern, "
    "energy_params_json, carb_cycle_policy, refeed_weekdays, activity_factor, kcal_per_step, "
    "weekly_balance, weekly_balance_floor_kcal, weekly_balance_cap_kcal"
)
# Sem a migração 146 (#598) as colunas do equilíbrio semanal não existem: leitura SEM elas (chave desligada).
PLAN_SETTINGS_COLUMNS_WITHOUT_BALANCE = PLAN_SETTINGS_COLUMNS.replace(
    ", weekly_balance, weekly_balance_floor_kcal, weekly_balance_cap_kcal", ""
)
PLAN_WEEKLY_BALANCE_COLUMN = "weekly_balance"
# Sem a migração 143 a coluna do fator informado não existe: a leitura usa a lista SEM ela (fator pela escala, como antes).
# Sem a migração 145 (#591) a coluna do kcal/passo não existe: leitura SEM ela (coeficiente padrão).
PLAN_SETTINGS_COLUMNS_WITHOUT_STEP = PLAN_SETTINGS_COLUMNS_WITHOUT_BALANCE.replace(", kcal_per_step", "")
PLAN_KCAL_PER_STEP_COLUMN = "kcal_per_step"
PLAN_SETTINGS_COLUMNS_WITHOUT_FACTOR = PLAN_SETTINGS_COLUMNS_WITHOUT_STEP.replace(", activity_factor", "")
PLAN_ACTIVITY_FACTOR_COLUMN = "activity_factor"
# Sem a migração 128 a coluna dos dias de refeed não existe: a leitura usa a lista SEM ela (sem refeed por padrão).
PLAN_SETTINGS_COLUMNS_WITHOUT_REFEED = PLAN_SETTINGS_COLUMNS_WITHOUT_FACTOR.replace(", refeed_weekdays", "")
# Sem a migração 123 a coluna da política não existe (nem a da 128, posterior): a leitura usa a lista SEM elas.
PLAN_SETTINGS_COLUMNS_WITHOUT_POLICY = PLAN_SETTINGS_COLUMNS_WITHOUT_REFEED.replace(", carb_cycle_policy", "")
# Sem a migração 106 a coluna `energy_params_json` não existe: a leitura dos planos publicados usa a lista SEM ela (planos
# legados seguem funcionando como antes); as rotas de PLANO é que respondem 503 `nutrition_plan_migration_pending`.
PLAN_SETTINGS_COLUMNS_WITHOUT_ENERGY = PLAN_SETTINGS_COLUMNS_WITHOUT_POLICY.replace(", energy_params_json", "")

# `FOR SHARE`: dentro da transação, a leitura dos planos espera uma publicação em
# andamento (que tem os planos travados para escrita) e trava a publicação
# seguinte até este cálculo terminar.
_PUBLISHED_PLANS_SQL = (
    f"SELECT id, effective_from, published_at, {PLAN_SETTINGS_COLUMNS} FROM {PLANS_TABLE} "
    "WHERE user_id = %s AND status = %s AND effective_from IS NOT NULL FOR SHARE"
)

_PUBLISHED_PLANS_WITHOUT_BALANCE_SQL = (
    f"SELECT id, effective_from, published_at, {PLAN_SETTINGS_COLUMNS_WITHOUT_BALANCE} FROM {PLANS_TABLE} "
    "WHERE user_id = %s AND status = %s AND effective_from IS NOT NULL FOR SHARE"
)

_PUBLISHED_PLANS_WITHOUT_STEP_SQL = (
    f"SELECT id, effective_from, published_at, {PLAN_SETTINGS_COLUMNS_WITHOUT_STEP} FROM {PLANS_TABLE} "
    "WHERE user_id = %s AND status = %s AND effective_from IS NOT NULL FOR SHARE"
)

_PUBLISHED_PLANS_WITHOUT_FACTOR_SQL = (
    f"SELECT id, effective_from, published_at, {PLAN_SETTINGS_COLUMNS_WITHOUT_FACTOR} FROM {PLANS_TABLE} "
    "WHERE user_id = %s AND status = %s AND effective_from IS NOT NULL FOR SHARE"
)

_PUBLISHED_PLANS_WITHOUT_REFEED_SQL = (
    f"SELECT id, effective_from, published_at, {PLAN_SETTINGS_COLUMNS_WITHOUT_REFEED} FROM {PLANS_TABLE} "
    "WHERE user_id = %s AND status = %s AND effective_from IS NOT NULL FOR SHARE"
)

_PUBLISHED_PLANS_WITHOUT_POLICY_SQL = (
    f"SELECT id, effective_from, published_at, {PLAN_SETTINGS_COLUMNS_WITHOUT_POLICY} FROM {PLANS_TABLE} "
    "WHERE user_id = %s AND status = %s AND effective_from IS NOT NULL FOR SHARE"
)

_PUBLISHED_PLANS_WITHOUT_ENERGY_SQL = (
    f"SELECT id, effective_from, published_at, {PLAN_SETTINGS_COLUMNS_WITHOUT_ENERGY} FROM {PLANS_TABLE} "
    "WHERE user_id = %s AND status = %s AND effective_from IS NOT NULL FOR SHARE"
)

_STORED_KCAL_SQL = f"SELECT local_date, kcal_target, inputs_json FROM {TARGETS_TABLE} WHERE user_id = %s AND local_date >= %s AND local_date < %s"

_TARGET_COLUMNS = (
    "local_date, plan_id, day_kind, is_training_day, training_known, phase_kind, kcal_target, protein_g, carbs_g, "
    "fat_g, fiber_g, water_ml, bmr_kcal, bmr_formula, tdee_kcal, training_kcal, training_kcal_nature, "
    "limitations_json, inputs_hash, engine_version, computed_at"
)
# O que o motor gravou em `inputs_json` e a tela precisa (cardio/caminhada somados e como o gasto foi montado): extraído
# no banco, sem trazer o JSON inteiro. `target_row_public` lê só estes aliases.
_TARGET_JSON_COLUMNS = (
    "JSON_EXTRACT(inputs_json, '$.extra_activity') AS extra_activity_json, "
    "JSON_EXTRACT(inputs_json, '$.tdee_basis') AS tdee_basis_json, "
    "JSON_EXTRACT(inputs_json, '$.energy') AS energy_json, "
    "JSON_EXTRACT(inputs_json, '$.carb_cycle_policy') AS carb_cycle_policy_json, "
    "JSON_EXTRACT(inputs_json, '$.nutrition_priority') AS nutrition_priority_json, "
    "JSON_EXTRACT(inputs_json, '$.planned_training_kcal') AS planned_training_kcal_json"
)
_TARGETS_SQL = (
    f"SELECT {_TARGET_COLUMNS}, {_TARGET_JSON_COLUMNS} FROM {TARGETS_TABLE} "
    "WHERE user_id = %s AND local_date BETWEEN %s AND %s ORDER BY local_date"
)
# Gasto gravado pelo motor na meta do dia (`inputs_json.tdee`): a composição do dia relê isto, nada se recalcula.
# #622: na MESMA consulta, o gasto previsto pelo histórico (#598, `day_context.tdee_override_kcal`) e o marcador da previsão.
_STORED_WEIGHT_SQL = (
    f"SELECT JSON_EXTRACT(inputs_json, '$.subject.weight_kg') AS weight_json FROM {TARGETS_TABLE} "
    "WHERE user_id = %s AND local_date = %s"
)
_STORED_TDEE_SQL = (
    "SELECT JSON_EXTRACT(inputs_json, '$.tdee') AS tdee_json, "
    "JSON_EXTRACT(inputs_json, '$.day_context.tdee_override_kcal') AS tdee_override_json, "
    f"JSON_EXTRACT(inputs_json, '$.forecast') AS forecast_json FROM {TARGETS_TABLE} "
    "WHERE user_id = %s AND local_date = %s"
)
_LAST_TARGET_DATE_SQL = f"SELECT MAX(local_date) AS ultimo FROM {TARGETS_TABLE} WHERE user_id = %s"

UPSERT_COLUMNS = (
    "user_id", "local_date", "plan_id", "day_kind", "is_training_day", "training_known", "phase_kind",
    "kcal_target", "protein_g", "carbs_g", "fat_g", "fiber_g", "bmr_kcal", "bmr_formula", "tdee_kcal",
    "training_kcal", "training_kcal_nature", "inputs_json", "limitations_json", "inputs_hash", "engine_version",
)
_UPDATE_ON_DUPLICATE = ", ".join(f"{c} = VALUES({c})" for c in UPSERT_COLUMNS if c not in ("user_id", "local_date"))
_UPSERT_SQL = (
    f"INSERT INTO {TARGETS_TABLE} ({', '.join(UPSERT_COLUMNS)}) "
    f"VALUES ({', '.join(['%s'] * len(UPSERT_COLUMNS))}) "
    f"ON DUPLICATE KEY UPDATE {_UPDATE_ON_DUPLICATE}, computed_at = CURRENT_TIMESTAMP"
)
# Meta retroativa do diário (dia congelado sem meta): grava UMA vez; se outra
# requisição gravou no meio, a primeira fica (no-op no UNIQUE).
_INSERT_ONCE_SQL = (
    f"INSERT INTO {TARGETS_TABLE} ({', '.join(UPSERT_COLUMNS)}) "
    f"VALUES ({', '.join(['%s'] * len(UPSERT_COLUMNS))}) "
    "ON DUPLICATE KEY UPDATE id = id"
)

_PROFILE_SQL = "SELECT sex, birth_date, height_cm, activity_level FROM users WHERE id = %s"

# Histórico inteiro até o fim da janela: a escolha "por grandeza" (a leitura
# VÁLIDA mais recente de cada uma) é do motor e pode precisar de uma bioimpedância
# antiga quando as pesagens recentes só têm peso. Uma linha por dia e por local.
_COMPOSITION_SQL = (
    "SELECT local_date, measured_at, weigh_context, weight_kg, body_fat_percent, fat_free_mass_kg, bmr_kcal FROM body_composition "
    "WHERE user_id = %s AND local_date <= %s "
    "AND (weight_kg IS NOT NULL OR body_fat_percent IS NOT NULL OR fat_free_mass_kg IS NOT NULL OR bmr_kcal IS NOT NULL) "
    "ORDER BY local_date, id"
)

_SITE_PLACEHOLDERS = ", ".join(["%s"] * len(NAVY_SITE_FIELDS))
_SITES_SQL = (
    "SELECT site, local_date, value_cm FROM body_measurements "
    f"WHERE user_id = %s AND site IN ({_SITE_PLACEHOLDERS}) AND local_date <= %s ORDER BY local_date, id"
)

# Sessão CONCLUÍDA: a mesma condição na materialização (contexto do dia) e na
# lista de sessões do diário (`nutrition_days`), para a lista bater com a kcal usada.
DONE_SESSION_STATUS = SESSION_STATUS_DONE  # reexportado: `nutrition_days` importa daqui
# `intervals_activity_id`: a atividade do Intervals vinculada à sessão (no máximo uma: `activity_intervals_link` é único
# por `activity_id`), para a correção manual dela valer na kcal da sessão.
_SESSIONS_SQL = APP_SESSIONS_SQL  # o mesmo texto serve ao provisório do gasto adaptativo (#364): um critério só
# #643, só plano NEAT: os fatos do modelo de força (dono `strength_energy`). A primeira SUBSTITUI `_SESSIONS_SQL` (mesmo
# critério de sessão concluída, com id, origem da kcal e relógio vinculado); a segunda traz as séries CONFIRMADAS.
NEAT_SESSIONS_SQL = (
    "SELECT a.id, a.local_date, a.calories_kcal, a.calories_source, a.duration_seconds, a.started_at, "
    "l.intervals_activity_id, l.calories_kcal AS intervals_calories_kcal, ia.elapsed_time_seconds, ia.moving_time_seconds "
    "FROM activities a "
    "LEFT JOIN activity_intervals_link l ON l.activity_id = a.id AND l.user_id = a.user_id "
    "LEFT JOIN intervals_activities ia ON ia.id = l.intervals_activity_id AND ia.user_id = a.user_id "
    f"WHERE a.user_id = %s AND a.session_status = '{DONE_SESSION_STATUS}' AND a.local_date BETWEEN %s AND %s "
    "ORDER BY a.local_date, a.id"
)
# shortcut: sem paginação; a janela NEAT mais larga (com o equilíbrio semanal) chega a 9 semanas, com cerca de 1,6 mil
# séries medidas em produção em 23/12/2026, e o teto de 1 MiB da Data API é estimado em cerca de 5 mil; paginar perto dele.
NEAT_SETS_SQL = (
    "SELECT e.activity_id, es.reps, es.duration_seconds, es.measure, es.reps_left, es.reps_right, ec.movement "
    "FROM activities a "
    "JOIN exercises e ON e.activity_id = a.id "
    f"JOIN exercise_sets es ON es.exercise_id = e.id AND {sql_set_confirmed('es.reps_pending')} "
    "LEFT JOIN exercise_legacy_id_map elm ON elm.old_exercise_id = e.mapping_id "
    "LEFT JOIN exercise_catalog ec ON ec.id = COALESCE(elm.canonical_exercise_id, e.mapping_id) "
    f"WHERE a.user_id = %s AND a.session_status = '{DONE_SESSION_STATUS}' AND a.local_date BETWEEN %s AND %s "
    "ORDER BY e.activity_id, es.id"
)


# Atividades do Intervals do dia que NÃO são o treino de `activities` (sem vínculo `activity_intervals_link`: a
# vinculada já é a sessão do app e soma pela sessão). NENHUM tipo filtra: toda atividade sem vínculo é entregue (a classe
# de `intervals_activity_kind` só rotula a atividade para a tela). Quem decide o que soma (kcal, desconto do repouso,
# duplicata, teto) é `energy_expenditure.extra_activity_kcal`. Sem LIKE de classificação aqui.
EXTRA_ACTIVITIES_SQL = (
    "SELECT ia.id, ia.external_id, ia.start_time, ia.activity_date, ia.sport_type, ia.name, ia.calories_kcal, "
    "ia.elapsed_time_seconds, ia.moving_time_seconds, "
    # #603: cadência média por perna (JSON do Intervals), para os passos da sessão no modo NEAT; NULL/"null" -> sem cadência.
    "JSON_UNQUOTE(JSON_EXTRACT(ia.raw_json, '$.average_cadence')) AS average_cadence "
    "FROM intervals_activities ia "
    "LEFT JOIN activity_intervals_link l ON l.intervals_activity_id = ia.id AND l.user_id = ia.user_id "
    "WHERE ia.user_id = %s AND ia.activity_date BETWEEN %s AND %s AND l.id IS NULL "
    "ORDER BY ia.activity_date, ia.id"
)


# Conexão e frescor da sincronização do Intervals (modo automático): conectado = athlete id e chave gravados (a chave
# nunca sai daqui, só se existe). A PROVA de que o job rodou é só o `synced_at` das ATIVIDADES: o job (e o botão
# "Sincronizar") regrava `synced_at = CURRENT_TIMESTAMP` de TODA atividade da janela a cada execução bem-sucedida,
# com a chave válida; o wellness NÃO prova (edição manual e refresh só de wellness também o tocam, mesmo com a chave
# revogada). Sem atividade na janela do job não há prova: o resultado é fallback (na dúvida, nunca "em dia"). Idade em
# MINUTOS no relógio do banco; quem decide "em dia" é `energy_expenditure.intervals_in_sync`.
INTERVALS_CONNECTION_SQL = "SELECT intervals_athlete_id, intervals_api_key_encrypted FROM users WHERE id = %s"
INTERVALS_SYNC_AGE_SQL = (
    "SELECT TIMESTAMPDIFF(MINUTE, MAX(synced_at), CURRENT_TIMESTAMP) AS minutes_since_sync "
    "FROM intervals_activities WHERE user_id = %s"
)


def _float(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _as_date(value: Any) -> Optional[date]:
    if value is None or isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _json_value(value: Any) -> Any:
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8")
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return None
    return value


# ---------------------------------------------------------------------------
# Plano do aluno
# ---------------------------------------------------------------------------


# Planos cujo aviso de política inválida já foi emitido neste processo (evita um log por leitura).
_PLANS_WITH_INVALID_POLICY_LOGGED: set[Any] = set()
# Teto do conjunto (processo longo): acima dele, para de acrescentar e de avisar.
MAX_INVALID_POLICY_LOGGED_PLANS = 1000


def has_plan_activity_factor_column(cursor: Any) -> bool:
    """A coluna do fator informado (143) existe NESTE schema? Mesmo probe com cache só do positivo de `nutrition_schema`.
    shortcut: o helper público mora em `nutrition_schema.py` (fora do escopo da #587); mover para lá quando for editado."""
    return _has_column(cursor, PLANS_TABLE, PLAN_ACTIVITY_FACTOR_COLUMN)


def has_plan_weekly_balance_column(cursor: Any) -> bool:
    """As colunas do equilíbrio semanal (146, #598) existem NESTE schema? Mesmo probe com cache só do positivo."""
    return _has_column(cursor, PLANS_TABLE, PLAN_WEEKLY_BALANCE_COLUMN)


def has_plan_kcal_per_step_column(cursor: Any) -> bool:
    """A coluna do kcal/passo (145, #591) existe NESTE schema? Mesmo probe com cache só do positivo."""
    return _has_column(cursor, PLANS_TABLE, PLAN_KCAL_PER_STEP_COLUMN)


def load_steps_by_day(cur: Any, user_id: int, date_from: date, date_to: date) -> dict[date, int]:
    """Passos por dia (#591 fase 2): linhas de `daily_steps` no período, o maior valor do dia pelo dono `domain/steps`
    (`daily_max`). Schema sem a tabela (anterior à #590) = sem passos."""
    if not _has_tables(cur, (STEPS_TABLE,)):
        return {}
    return {d: v[0] for d, v in daily_max(load_daily_steps(cur, user_id, date_from, date_to)).items()}


def steps_input_for_day(steps_by_day: dict[date, int], day: date, today: date) -> neat_mod.StepsInput:
    """Passos do dia no plano NEAT. Regra no dono `neat.resolve_steps` (sobre `domain/steps`)."""
    return neat_mod.resolve_steps(steps_by_day, day, today)


def settings_from_row(row: dict[str, Any]) -> PlanSettings:
    """`PlanSettings` de uma linha de `nutrition_plans`. Linha gravada já passou
    pela validação; se a faixa do motor mudar depois, o orquestrador avisa
    (`param_out_of_range`) em vez de recusar o plano publicado."""
    manual = _json_value(row.get("manual_targets_json"))
    modo_manual = None
    if isinstance(manual, dict):  # o modo mora junto das gramas no JSON (sem coluna nova)
        manual = dict(manual)
        modo_manual = manual.pop(MANUAL_TRAINING_MODE_KEY, None)
    dias_ciclo = stored_cycle_days(_json_value(row.get("carb_cycling_json")))
    # Só a coluna (123); nula = política padrão (o `build_plan_settings` trata None). A chave `policy` antiga é ignorada.
    politica_ciclo = row.get("carb_cycle_policy")
    validacao = build_plan_settings(
        strategy=row.get("strategy"),
        advanced=bool(int(row.get("advanced") or 0)),
        protein_g_per_kg=_float(row.get("protein_g_per_kg")),
        fat_kcal_share=_float(row.get("fat_kcal_share")),
        weekly_rate_share=_float(row.get("weekly_rate_share")),
        surplus_share=_float(row.get("surplus_share")),
        carb_min_g_per_kg=_float(row.get("carb_min_g_per_kg")),
        bmr_formula=row.get("bmr_formula"),
        tdee_mode=row.get("training_kcal_mode"),
        activity_level=row.get("activity_level"),
        meals_per_day=int(row["meals_per_day"]) if row.get("meals_per_day") is not None else None,
        goal_body_fat_percent=_float(row.get("goal_body_fat_percent")),
        goal_weight_kg=_float(row.get("goal_weight_kg")),
        macro_priority=row.get("macro_priority"),
        manual_targets=manual,
        manual_training_mode=modo_manual,
        cycle_days=dias_ciclo,
        maintenance_kcal_adjust=int(row["maintenance_kcal_adjust"]) if row.get("maintenance_kcal_adjust") else None,
        energy_params=_json_value(row.get("energy_params_json")),
        cycle_policy=politica_ciclo,
        # #385 L93c2: padrão de fases; coluna ausente (sem a 128) = sem refeed. Valor inválido gravado = padrão (só avisa).
        break_protocol=row.get("diet_break_pattern"),
        refeed_weekdays=row.get("refeed_weekdays"),
        # #587: coluna 143 (Decimal/str pela Data API); ausente ou NULL = fator pela escala, como antes.
        activity_factor=_float(row.get("activity_factor")),
        # #591: coluna 145; ausente ou NULL = coeficiente padrão derivado de peso e altura.
        kcal_per_step=_float(row.get("kcal_per_step")),
        # #598: colunas 146; ausentes ou 0 = desligado (todo plano antigo).
        weekly_balance=bool(int(row.get("weekly_balance") or 0)),
        weekly_balance_floor_kcal=row.get("weekly_balance_floor_kcal"),
        weekly_balance_cap_kcal=row.get("weekly_balance_cap_kcal"),
    )
    if validacao.settings is None:  # pragma: no cover - estratégia gravada sempre veio do motor
        raise ValueError(f"plano {row.get('id')} com estratégia desconhecida: {row.get('strategy')!r}")
    if f"{ERR_INVALID_CODE}:{FIELD_CARB_CYCLE_POLICY}" in validacao.errors:  # lida como a padrão; só ids no log
        plano_id = row.get("id")
        if (
            plano_id not in _PLANS_WITH_INVALID_POLICY_LOGGED  # uma vez por plano por processo
            and len(_PLANS_WITH_INVALID_POLICY_LOGGED) < MAX_INVALID_POLICY_LOGGED_PLANS
        ):
            _PLANS_WITH_INVALID_POLICY_LOGGED.add(plano_id)
            logger.warning(
                "nutrition.plan_carb_cycle_policy_invalid plan_id=%s user_id=%s", plano_id, row.get("user_id")
            )
    return validacao.settings


@dataclass(frozen=True)
class PublishedPlans:
    refs: tuple[PublishedPlanRef, ...]
    settings: dict[int, PlanSettings]

    def for_day(self, day: date) -> Optional[tuple[int, PlanSettings]]:
        """Plano em vigor no dia, pelo motor (`plan_in_force`)."""
        ref = plan_in_force(self.refs, day)
        return None if ref is None else (ref.plan_id, self.settings[ref.plan_id])

    def with_draft(self, plan_id: int, settings: PlanSettings, effective_from: date) -> "PublishedPlans":
        """Estes planos mais o rascunho como se publicado agora em `effective_from` (#385 L93c2: prévia e publicação veem o
        padrão de fases do rascunho a partir daí). `published_at` máximo: vence o publicado no mesmo dia, como a publicação."""
        ref = PublishedPlanRef(int(plan_id), effective_from, datetime.max)
        return PublishedPlans((*self.refs, ref), {**self.settings, int(plan_id): settings})


def load_published_plans(cur: Any, user_id: int) -> PublishedPlans:
    # `has_plan_energy_columns` tem cache SÓ do positivo: depois da 106 não custa SELECT; antes dela checa a cada leitura.
    if not has_plan_energy_columns(cur):
        sql = _PUBLISHED_PLANS_WITHOUT_ENERGY_SQL
    else:  # sem a 123 a política é a padrão; mesma regra de cache só do positivo
        if has_plan_refeed_column(cur):
            if has_plan_activity_factor_column(cur):
                if not has_plan_kcal_per_step_column(cur):
                    sql = _PUBLISHED_PLANS_WITHOUT_STEP_SQL
                else:
                    sql = _PUBLISHED_PLANS_SQL if has_plan_weekly_balance_column(cur) else _PUBLISHED_PLANS_WITHOUT_BALANCE_SQL
            else:
                sql = _PUBLISHED_PLANS_WITHOUT_FACTOR_SQL
        else:
            sql = _PUBLISHED_PLANS_WITHOUT_REFEED_SQL if has_plan_policy_column(cur) else _PUBLISHED_PLANS_WITHOUT_POLICY_SQL
    cur.execute(sql, (int(user_id), PUBLISHED))
    refs: list[PublishedPlanRef] = []
    settings: dict[int, PlanSettings] = {}
    for row in cur.fetchall() or []:
        plano_id = int(row["id"])
        inicio = _as_date(row.get("effective_from"))
        if inicio is None:
            continue
        refs.append(PublishedPlanRef(plan_id=plano_id, effective_from=inicio, published_at=row.get("published_at")))
        settings[plano_id] = settings_from_row({**row, "user_id": int(user_id)})
    return PublishedPlans(refs=tuple(refs), settings=settings)


# ---------------------------------------------------------------------------
# Leituras do aluno (só SQL; quem escolhe é `subject.SubjectSeries.readings_on`)
# ---------------------------------------------------------------------------


@dataclass
class UserInputs:
    """Séries cruas do aluno (motor) e as sessões concluídas por dia."""

    series: SubjectSeries = field(default_factory=SubjectSeries)
    sessions: dict[date, list[SessionFacts]] = field(default_factory=dict)
    extra_activities: dict[date, list[ExtraActivity]] = field(default_factory=dict)
    # Intervals conectado e sincronizado (decisão do motor, lida UMA vez por carga); só vale no modo automático.
    intervals_in_sync: bool = False
    # False = o Intervals NÃO foi consultado nesta carga (nenhum plano automático em jogo): os modos clássicos não pagam
    # as consultas novas.
    intervals_loaded: bool = False
    # As atividades do Intervals (extras) foram lidas nesta carga: há plano em jogo que as soma (explícito ou automático).
    # Separado de `intervals_loaded` (conexão e frescor da sincronização, só do automático).
    extras_loaded: bool = False
    # Plano ADAPTATIVO em jogo (Lote C): o histórico processado por `watch_calorie_mode` (uma leitura e um `replay` por
    # carga). Vazio nos planos legados, que não pagam nenhuma consulta nova.
    energy: dict[tuple[str, str], EnergyHistory] = field(default_factory=dict)
    # Modos cuja leitura do histórico FALHOU nesta carga (sem entrada em `energy`): a meta do dia desse modo não pode ser
    # regravada com a estimativa inicial por causa de uma falha transitória (`ensure_daily_targets`).
    energy_failed: frozenset[tuple[str, str]] = frozenset()
    # Entradas da fase do dia (#385 L93c2): o MESMO objeto vai à meta (`compute_day`) e ao histórico (`load_history`).
    # None = sem fase (nenhum plano em jogo de cutting ou adaptativo: os demais não pagam as consultas novas).
    phase_inputs: Optional[phases_mod.PhaseInputs] = None
    # Retrato do treino previsto de HOJE (#385 L95a, migração 129); None = sem retrato (meta e hash como antes).
    planned_training: Optional[PlannedTraining] = None
    # #591: passos por dia (só com plano NEAT em jogo; vazio = sem registro).
    steps: dict[date, int] = field(default_factory=dict)
    # #598: equilíbrio semanal. `balance_loaded` = a janela cobre a semana inteira e `stored_kcal` traz as metas já gravadas
    # dos dias ANTERIORES a hoje na semana (sem elas o dia passado fica no alvo bruto).
    balance_loaded: bool = False
    stored_kcal: dict[date, float] = field(default_factory=dict)  # alvo PRÉ-ciclo gravado (a base do dia fixo, #598)
    # #598: Modelo ativo para prever os treinos futuros. None = sem dia da semana em todos os slots (sem previsão).
    model_weekdays: Optional[frozenset[int]] = None
    model_minutes: dict[int, float] = field(default_factory=dict)  # minutos planejados por dia da semana (0 = segunda)
    model_failed: bool = False  # a LEITURA do Modelo levantou (diferente de "Modelo sem dias")
    # #698: o Modelo sem os slots de cardio predominante (None = não há); quem decide se vale é `weekly_balance.forecast_model`.
    strength_model: Optional[weekly_balance_mod.ForecastModel] = None
    # #673: minutos das fichas não executadas do Modelo, por data (só com dia de fase de manutenção de hoje em diante).
    sheet_minutes: dict[date, float] = field(default_factory=dict)
    # #643: plano NEAT em jogo: `sessions` traz séries, relógio e kcal manual; `strength_density` é a densidade das sessões
    # recentes para o treino previsto (dono `strength_energy.recent_density`).
    strength_loaded: bool = False
    strength_density: Optional[float] = None
    # #606: plano NEAT com hoje na janela: as 4 semanas da previsão do cardio foram lidas (sem isso, nenhuma previsão) e os
    # dias em que o usuário dispensou a previsão.
    cardio_history_loaded: bool = False
    cardio_forecast_dismissed: frozenset[date] = frozenset()
    # Cache da distribuição por (segunda, hoje, plano): os 7 dias brutos e o `distribute()` rodam UMA vez por semana.
    # init=False: `replace(inputs, ...)` não herda o cache de outras entradas.
    week_cache: dict[Any, Any] = field(default_factory=dict, init=False, repr=False, compare=False)

    def covers(self, plans: Iterable[PlanSettings]) -> bool:
        """As entradas têm o histórico (ou a falha registrada) de TODO modo adaptativo dos `plans`?"""
        return all(energy_key(p) in self.energy or energy_key(p) in self.energy_failed for p in plans if p.is_adaptive)


def _decimal_free(row: dict[str, Any]) -> dict[str, Any]:
    return {k: (float(v) if isinstance(v, Decimal) else v) for k, v in row.items()}


def _series(rows: Iterable[dict[str, Any]], column: str) -> tuple[Reading, ...]:
    return tuple(
        Reading(_float(row.get(column)), _as_date(row.get("local_date")))
        for row in rows
        if row.get(column) is not None
    )


def needs_phase_inputs(plans: Iterable[PlanSettings]) -> bool:
    """A fase do dia só muda o cutting (resolvedor) e o estimador (adaptativo); os demais planos não pagam as consultas."""
    return any(p.is_adaptive or p.strategy == Strategy.CUTTING for p in plans)


def load_phase_inputs(cur: Any, user_id: int, published: Optional[PublishedPlans] = None) -> phases_mod.PhaseInputs:
    """Entradas da fase do dia do usuário: planos publicados (reusa `published` se o chamador já os leu) com o padrão de
    cada um e os períodos com data (`load_phase_periods`). Quem decide a fase é o dono (`phases.phase_kind_for`)."""
    planos = published if published is not None else load_published_plans(cur, user_id)
    return phases_mod.PhaseInputs(
        planos.refs, {pid: s.phase_pattern() for pid, s in planos.settings.items()}, load_phase_periods(cur, user_id)
    )


def _no_correction(_activity_id: Any) -> Optional[ActivityCorrection]:
    return None


def correction_lookup(cur: Any, user_id: int) -> Callable[[Any], Optional[ActivityCorrection]]:
    """Correções manuais do aluno (Lote G), por id da atividade do Intervals. 1 SELECT, mais a sonda de schema do
    `load_corrections`."""
    correcoes = {c.activity_id: c for c in corrections_of(load_corrections(cur, int(user_id)))}
    return lambda activity_id: None if activity_id is None else correcoes.get(str(activity_id))


def load_sessions(
    cur: Any, user_id: int, date_from: date, date_to: date, *, strength_facts: bool = False,
    correction_of: Callable[[Any], Optional[ActivityCorrection]] = _no_correction,
) -> dict[date, list[SessionFacts]]:
    """Sessões concluídas por dia. `strength_facts` (plano NEAT, #643): +1 SELECT com as séries (só havendo sessão)."""
    params = (int(user_id), date_from, date_to)
    cur.execute(NEAT_SESSIONS_SQL if strength_facts else _SESSIONS_SQL, params)
    linhas = list(cur.fetchall() or [])
    series: dict[Any, list[strength_energy.StrengthSet]] = {}
    if strength_facts and linhas:
        cur.execute(NEAT_SETS_SQL, params)
        for serie in cur.fetchall() or []:
            series.setdefault(serie.get("activity_id"), []).append(strength_energy.StrengthSet(
                reps=serie.get("reps"), duration_seconds=serie.get("duration_seconds"), movement=serie.get("movement"),
                measure=serie.get("measure"), reps_left=serie.get("reps_left"), reps_right=serie.get("reps_right"),
            ))
    sessoes: dict[date, list[SessionFacts]] = {}
    for row in linhas:
        dia = _as_date(row.get("local_date"))
        if dia is None:
            continue
        origem = resolve_calories_source(
            calories_kcal=row.get("calories_kcal"), stored_source=row.get("calories_source"),
            intervals_calories_kcal=row.get("intervals_calories_kcal"),
        )
        sessoes.setdefault(dia, []).append(SessionFacts(
            calories_kcal=_float(row.get("calories_kcal")), duration_seconds=row.get("duration_seconds"),
            start=_as_datetime(row.get("started_at")), correction=correction_of(row.get("intervals_activity_id")),
            sets=tuple(series.get(row.get("id"), ())),
            watch_duration_seconds=activity_duration_seconds(row.get("elapsed_time_seconds"), row.get("moving_time_seconds")),
            manual_kcal=origem == CALORIES_SOURCE_MANUAL,
        ))
    return sessoes


def load_user_inputs(
    cur: Any, user_id: int, date_from: date, date_to: date, today: date, plans: Iterable[PlanSettings] = (),
    published: Optional[PublishedPlans] = None,
) -> UserInputs:
    """Perfil e séries cruas até `date_to` e as sessões concluídas de
    `[date_from, min(date_to, hoje)]`. `published` = planos publicados já lidos pelo chamador (poupa 1 SELECT)."""
    uid = int(user_id)
    plans = list(plans)
    equilibrio = any(plano.weekly_balance_active for plano in plans)
    inicio_semana = date_from
    if equilibrio:  # #598: a distribuição lê a semana inteira (seg-dom) do dia pedido e as semanas anteriores (previsão)
        inicio_semana = week_days(date_from)[0]
        date_from = inicio_semana - timedelta(weeks=weekly_balance_mod.WEEKLY_BALANCE_HISTORY_WEEKS)
        date_to = max(date_to, week_days(date_to)[-1])
    # #606: previsão do cardio de hoje no NEAT: as mesmas leituras (sessões, extras, passos) cobrem as 4 semanas anteriores.
    previsao_cardio = date_from <= today <= date_to and any(plano.is_neat for plano in plans)
    if previsao_cardio:
        date_from = min(date_from, today - timedelta(weeks=neat_mod.CARDIO_FORECAST_HISTORY_WEEKS))
    # #643: o treino previsto (hoje, ou os dias a vir do #598) usa a densidade das sessões recentes, só no NEAT.
    neat = any(plano.is_neat for plano in plans)
    if neat and date_to >= today and (date_from <= today or equilibrio):
        date_from = min(date_from, strength_energy.recent_density_start(today))
    cur.execute(_PROFILE_SQL, (uid,))
    perfil = _decimal_free(cur.fetchone() or {})

    cur.execute(_COMPOSITION_SQL, (uid, date_to))
    composicao = list(cur.fetchall() or [])

    locais: dict[str, tuple[Reading, ...]] = {}
    if has_body_measurements_table(cur):
        cur.execute(_SITES_SQL, (uid, *NAVY_SITE_FIELDS, date_to))
        medidas = list(cur.fetchall() or [])
        for site in NAVY_SITE_FIELDS:
            locais[site] = _series((m for m in medidas if str(m.get("site")) == site), "value_cm")

    series = SubjectSeries(
        sex=perfil.get("sex"),
        birth_date=_as_date(perfil.get("birth_date")),
        height_cm=perfil.get("height_cm"),
        activity_level=perfil.get("activity_level"),
        weight=tuple(
            WeightReading(_float(r.get("weight_kg")), _as_date(r.get("local_date")), r.get("measured_at"), r.get("weigh_context"))
            for r in composicao
            if r.get("weight_kg") is not None
        ),
        bioimpedance_body_fat=_series(composicao, "body_fat_percent"),
        bioimpedance_ffm=_series(composicao, "fat_free_mass_kg"),
        scale_bmr=_series(composicao, "bmr_kcal"),
        sites=locais,
    )

    # Atividades do Intervals só quando algum plano em jogo soma extras (explícito/automático); conexão e frescor só no automático (o embutido não
    # fazem nenhum SELECT novo). `plans` = as configurações que vão usar estas entradas.
    planos = list(plans)
    com_intervals = any(plano.is_auto_intervals for plano in planos)
    com_extras = any(plano.sums_extra_activities for plano in planos)
    fim_sessoes = min(date_to, today)
    # Correções manuais do usuário (Lote G, mesmo carregador da sombra), por id da atividade do Intervals; quem as aplica
    # é o motor (`extra_activity_kcal` e a kcal da sessão vinculada). Só nos modos que somam a kcal do Intervals.
    _correcao = correction_lookup(cur, uid) if com_extras and fim_sessoes >= date_from else _no_correction

    sessoes = (
        load_sessions(cur, uid, date_from, fim_sessoes, strength_facts=neat, correction_of=_correcao)
        if fim_sessoes >= date_from else {}
    )
    densidade = None
    if neat:
        densidade = strength_energy.recent_density(
            {dia: [session_kcal_of(fatos) for fatos in do_dia] for dia, do_dia in sessoes.items()}, today
        )
    extras: dict[date, list[ExtraActivity]] = {}
    if com_extras and fim_sessoes >= date_from:
        cur.execute(EXTRA_ACTIVITIES_SQL, (uid, date_from, fim_sessoes))
        for row in cur.fetchall() or []:
            dia = _as_date(row.get("activity_date"))
            if dia is not None:
                extras.setdefault(dia, []).append(
                    ExtraActivity(
                        kind=classify(row.get("sport_type"), row.get("name")),
                        calories_kcal=_float(row.get("calories_kcal")),
                        label=row.get("name") or row.get("sport_type"),
                        duration_seconds=activity_duration_seconds(row.get("elapsed_time_seconds"), row.get("moving_time_seconds")),
                        start=_as_datetime(row.get("start_time")),
                        external_id=None if row.get("external_id") is None else str(row.get("external_id")),
                        activity_id=None if row.get("id") is None else str(row.get("id")),
                        correction=_correcao(row.get("id")),
                        sport_type=row.get("sport_type"),
                        average_cadence=_float(row.get("average_cadence")),
                        moving_seconds=row.get("moving_time_seconds"),
                    )
                )
    em_dia = False
    if com_intervals:
        cur.execute(INTERVALS_CONNECTION_SQL, (uid,))
        conexao = cur.fetchone() or {}
        conectado = bool(conexao.get("intervals_athlete_id")) and bool(conexao.get("intervals_api_key_encrypted"))
        idade = None
        if conectado:
            cur.execute(INTERVALS_SYNC_AGE_SQL, (uid,))
            idade = (cur.fetchone() or {}).get("minutes_since_sync")
        em_dia = intervals_in_sync(conectado, idade)
    fases = load_phase_inputs(cur, uid, published) if needs_phase_inputs(planos) else None
    # Treino previsto de hoje (#385 L95a): 1 a 2 SELECTs só quando hoje está na janela e algum plano em jogo o usa (explícito,
    # automático ou adaptativo); quem decide se vale no dia é o motor (`day_context_for`).
    previsto = None
    if date_from <= today <= date_to and any(p.sums_extra_activities or p.is_adaptive for p in planos):
        previsto = load_planned_training(cur, uid, today)
        if previsto is not None:
            previsto = replace(previsto, density=densidade)
    guardadas: dict[date, float] = {}
    if equilibrio and inicio_semana < today:
        cur.execute(_STORED_KCAL_SQL, (uid, inicio_semana, min(today, week_days(inicio_semana)[-1] + timedelta(days=1))))
        for row in cur.fetchall() or []:
            dia = _as_date(row.get("local_date"))
            guardado = ((_json_value(row.get("inputs_json")) or {}).get("kcal_target") or {}).get("kcal")  # PRÉ-ciclo
            kcal = _float(guardado if guardado is not None else row.get("kcal_target"))
            if dia is not None and kcal is not None:
                guardadas[dia] = kcal
    dias_modelo, minutos_modelo, modelo_falhou, modelo = (
        _model_weekdays(user_id) if equilibrio else (None, {}, False, None)
    )
    fichas: dict[date, float] = {}
    fichas_forca: dict[date, float] = {}
    if modelo is not None:  # #673: a ficha só é lida quando há dia de fase de manutenção de hoje ao fim da janela
        de_fase = [
            dia for dia in (today + timedelta(days=i) for i in range((date_to - today).days + 1))
            if any(
                plano.weekly_balance_active
                and maintenance_phase_applies(phases_mod.phase_kind_for(dia, fases), plano.strategy)
                for plano in planos
            )
        ]
        if de_fase:
            fichas, fichas_forca = load_sheet_variants(
                cur, uid, de_fase[0], de_fase[-1], modelo, modelo.sheet_slots, modelo.strength_sheet_slots
            )
    forca: Optional[weekly_balance_mod.ForecastModel] = None
    if modelo is not None and modelo.has_cardio_slot:
        forca = weekly_balance_mod.ForecastModel(
            *_weekdays_minutes(modelo.forecast_slots), fichas_forca
        )
    dispensas: frozenset[date] = frozenset()
    if previsao_cardio and has_cardio_forecast_dismissals_table(cur):  # sem a 147: nenhuma dispensa
        cur.execute(CARDIO_FORECAST_DISMISSALS_SQL, (uid, today))
        dispensas = frozenset(d for d in (_as_date(r.get("local_date")) for r in cur.fetchall() or []) if d is not None)
    return UserInputs(
        cardio_history_loaded=previsao_cardio,
        cardio_forecast_dismissed=dispensas,
        balance_loaded=equilibrio,
        stored_kcal=guardadas,
        model_weekdays=dias_modelo,
        model_minutes=minutos_modelo,
        model_failed=modelo_falhou,
        strength_model=forca,
        sheet_minutes=fichas,
        planned_training=previsto,
        strength_loaded=neat,
        strength_density=densidade,
        series=series,
        sessions=sessoes,
        extra_activities=extras,
        intervals_in_sync=em_dia,
        intervals_loaded=com_intervals,
        extras_loaded=com_extras,
        phase_inputs=fases,
        steps=(
            load_steps_by_day(cur, uid, min(date_from, today) - timedelta(days=neat_mod.STEPS_AVG_WINDOW_DAYS), fim_sessoes)
            if any(plano.is_neat for plano in planos) else {}
        ),
        **_load_energy(cur, uid, today, series, planos, fases, previsto),
    )


def _model_weekdays(user_id: int) -> tuple[Optional[frozenset[int]], dict[int, float], bool, Optional[ModelSlots]]:
    """(dias da semana de treino do Modelo ativo, minutos por dia, leitura falhou, slots para a ficha do #673), pelos donos
    (`plan.training_weekdays_from_template`, `weekly_balance.planned_minutes_by_weekday`). Sem Modelo ou sem dia da semana em
    todos os slots: (None, {}, False) = sem previsão; leitura que levantou: (None, {}, True), sinal próprio. O Modelo sem
    dia da semana ainda serve à ficha."""
    try:
        slots = load_template_slots(int(user_id))
    except Exception:  # noqa: BLE001 - isolamento deliberado: a meta nunca devolve 500 por causa da leitura do Modelo
        logger.warning("nutrition.model_slots_failed user_id=%s", user_id, exc_info=True)
        return None, {}, True, None
    modelo = slots if isinstance(slots, ModelSlots) else None
    return (*_weekdays_minutes(slots), False, modelo)


def _weekdays_minutes(slots: Optional[list]) -> tuple[Optional[frozenset[int]], dict[int, float]]:
    dias = None if slots is None else training_weekdays_from_template(slots)
    if dias is None:
        return None, {}
    return frozenset(dias), dict(enumerate(weekly_balance_mod.planned_minutes_by_weekday(slots or [])))


def _load_energy(
    cur: Any, user_id: int, today: date, series: SubjectSeries, plans: Iterable[PlanSettings],
    phase_inputs: Optional[phases_mod.PhaseInputs] = None, planned_training: Optional[PlannedTraining] = None,
) -> dict[str, Any]:
    """Histórico do gasto adaptativo, UMA vez por (`watch_calorie_mode`, fórmula da TMB) dos planos adaptativos em jogo (gate como
    `is_auto_intervals`: sem plano adaptativo, nenhuma consulta). Devolve `energy` (modo -> histórico) e `energy_failed`
    (modos cuja leitura ou `replay` falhou: NÃO derrubam o cálculo; o log traz só o tipo da exceção). Dia de plano de um modo
    que falhou sai com a estimativa inicial, SEM sobrescrever meta já gravada (`ensure_daily_targets`)."""
    chaves = list(dict.fromkeys(energy_key(p) for p in plans if p.is_adaptive))
    historicos: dict[tuple[str, str], EnergyHistory] = {}
    falhas: set[tuple[str, str]] = set()
    for chave in chaves:
        try:
            historicos[chave] = load_history(
                cur, user_id, today, series, chave[0], bmr_formula=chave[1], phase_inputs=phase_inputs,
                planned_training=planned_training,
            )
        except Exception as erro:  # noqa: BLE001 - isolamento deliberado: a meta nunca devolve 500 por causa do histórico
            logger.warning("nutrition.adaptive_history_failed error=%s", type(erro).__name__)
            falhas.add(chave)
    return {"energy": historicos, "energy_failed": frozenset(falhas)}


# ---------------------------------------------------------------------------
# Um dia
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DayComputation:
    day: date
    target: DailyTarget
    subject: ResolvedSubject
    context: DayContext
    settings: PlanSettings
    weekly_balance: Optional[dict[str, Any]] = None  # #598: bloco pronto da semana (`weekly_balance.WeekDistribution.to_dict`)
    forecast: Optional[weekly_balance_mod.Forecast] = None  # #622: previsão aplicada (fora do hash; `inputs_json.forecast`)


def without_day_phase(inputs: UserInputs) -> UserInputs:
    """As mesmas entradas SEM a fase do dia (#385 L93c2): checagens de plano e sugestões julgam os PARÂMETROS do plano no
    dia comum da estratégia, não o refeed/diet break de hoje. O histórico do estimador segue com a fase (é o passado real)."""
    return replace(inputs, phase_inputs=None)


CARDIO_FORECAST_DISMISSALS_SQL = f"SELECT local_date FROM {CARDIO_FORECAST_DISMISSALS_TABLE} WHERE user_id = %s AND local_date = %s"


def _cardio_forecast_kcal(inputs: UserInputs, settings: PlanSettings, day: date, today: date, sujeito: Any) -> Optional[float]:
    """#606: extra de cardio previsto do dia (regra do dono `neat`). O histórico são os mesmos dias da semana das 4 semanas
    anteriores (metas memoizadas em `week_cache`, as mesmas do #598), com o extra de cada sessão que gera passos refeito com
    o kcal/passo VIGENTE (decisão 3). Fora do NEAT, de hoje ou com dispensa: None."""
    if not (settings.is_neat and inputs.cardio_history_loaded) or not neat_mod.cardio_forecast_applies(
        day, today, day in inputs.cardio_forecast_dismissed
    ):
        return None
    coef = neat_input_for(
        sujeito.subject.weight_kg, sujeito.subject.height_cm, settings.plan_params(sujeito.ffm_age_days).kcal_per_step, None
    ).kcal_per_step
    return neat_mod.cardio_forecast_kcal([
        neat_mod.cardio_forecast_day_extra(compute_day_raw(inputs, settings, anterior, today).target.extra_activity.lines, coef)
        for anterior in neat_mod.cardio_forecast_history_dates(day)
    ])


def imported_counted_from_extras(extras: Iterable[ExtraActivity], credit_step_activities: bool = False) -> int:
    """Atividades importadas que CONTAM no dia nos modos que não leem o histórico adaptativo (explícito/automático). O dono
    da normalização, dos tetos, das exclusões do usuário e da desduplicação é `activity_energy` (via
    `energy_expenditure.extra_activity_kcal`); aqui só se lê o resultado, SEM depender da sincronização em dia (o diário
    conta a atividade importada do mesmo jeito). No plano NEAT (`credit_step_activities`, #603) as que geram passos contam (entram pelo extra), como na
    meta. Modo embutido não carrega extras nem previsto: o previsto nunca vale ali."""
    itens = tuple(extras)
    return sum(1 for linha in (extra_activity_kcal(itens, credit_step_activities=credit_step_activities).lines if itens else ()) if linha.excluded_reason is None)


def _sums_extras(inputs: UserInputs, settings: PlanSettings) -> bool:
    """O dia soma as atividades importadas? Modo que as soma e, no automático, com o Intervals em dia."""
    return settings.sums_extra_activities and (not settings.is_auto_intervals or inputs.intervals_in_sync)


def _forecast_comp(
    inputs: UserInputs, settings: PlanSettings, comp: DayComputation, today: date
) -> DayComputation:
    """Dia a vir (ou hoje ainda sem treino) com treino previsto pelo Modelo: o gasto vem da previsão do dono
    (`weekly_balance.forecast_expenditure`). Sem Modelo com dias, ou dia já realizado, devolve o dia como está. No dia de
    fase de manutenção a previsão dá lugar à da ficha do dia (`weekly_balance.maintenance_forecast`, #673), salvo se
    vale que haverá treino (`phases.effective_training_expected`, #695)."""
    dia = comp.day
    base = weekly_balance_mod.ForecastModel(inputs.model_weekdays, inputs.model_minutes, inputs.sheet_minutes)
    modelo = weekly_balance_mod.forecast_model(base, inputs.strength_model, _sums_extras(inputs, settings))
    dias_modelo = modelo.weekdays
    treina = dias_modelo is not None and dia.weekday() in dias_modelo
    previsao = None
    if dias_modelo is not None and weekly_balance_mod.needs_forecast(
        dia, today, comp.context.is_training_day, treina, comp.context.planned_training is not None
    ):
        historico = []
        dia_de_cardio = weekly_balance_mod.cardio_weekday(dia.weekday(), base, modelo)
        for anterior in weekly_balance_mod.history_dates(dia):
            c = compute_day_raw(inputs, settings, anterior, today)
            treinou = weekly_balance_mod.strength_day(
                c.context.is_training_day, c.target.training_kcal.kcal, c.target.extra_activity.lines, dia_de_cardio
            )
            historico.append((anterior, treinou, c.target.tdee.kcal))
        previsao = weekly_balance_mod.forecast_expenditure(
            treina, historico, today, settings.is_adaptive, modelo.minutes.get(dia.weekday(), 0.0)
        )
    esperado = phases_mod.effective_training_expected(dia, inputs.phase_inputs)
    ficha = modelo.sheet_minutes.get(dia, 0.0)
    if maintenance_phase_applies(comp.context.phase_kind, settings.strategy) and weekly_balance_mod.maintenance_rule_applies(
        esperado, treina, ficha, settings.is_adaptive
    ):
        pendente = weekly_balance_mod.forecast_pending(
            dia, today, comp.context.is_training_day, has_counted_strength(comp.target.extra_activity.lines)
        )
        previsao = weekly_balance_mod.maintenance_forecast(
            previsao, comp.forecast is not None, pendente, comp.context.planned_training is not None,
            ficha, settings.is_adaptive, weekly_balance_mod.phase_off_reason(comp.context.phase_kind.value, esperado),
        )
    if previsao is None:
        return comp
    contexto = comp.context
    if previsao.source == weekly_balance_mod.FORECAST_HISTORY:
        contexto = replace(contexto, tdee_override_kcal=previsao.tdee_kcal)
    elif previsao.source in (weekly_balance_mod.FORECAST_PLANNED, weekly_balance_mod.FORECAST_SHEET):
        # o previsto do motor pelos minutos do slot ("Vou treinar hoje")
        contexto = replace(contexto, planned_training=PlannedTraining(
            previsao.planned_minutes, weekly_balance_mod.FORECAST_PLANNED_TRAINING_SOURCE, inputs.strength_density
        ))
    if contexto is comp.context:
        return replace(comp, forecast=previsao) if previsao.phase_off else comp
    meta = compute_daily_target(comp.subject.subject, settings.plan_params(comp.subject.ffm_age_days), contexto, scale_bmr=comp.subject.scale_bmr_kcal)
    return replace(comp, target=meta, context=contexto, forecast=previsao)


def _week_distribution(
    inputs: UserInputs, settings: PlanSettings, day: date, today: date
) -> Optional[tuple[
    weekly_balance_mod.WeekDistribution, dict[date, DayContext], dict[date, Any], dict[date, Optional[weekly_balance_mod.Forecast]]
]]:
    """Distribuição da semana de `day` (uma vez por semana, plano e hoje: cache em `inputs.week_cache`) e o contexto de
    cada dia (com a previsão e a `Forecast` aplicada, #622). None = algum dia sem gasto ou meta calculável: a semana não fecha."""
    chave = (week_days(day)[0], today, repr(settings))
    if chave in inputs.week_cache:
        return inputs.week_cache[chave]
    entradas: list[weekly_balance_mod.DayInput] = []
    contextos: dict[date, DayContext] = {}
    comps: dict[date, DayComputation] = {}
    previsoes: dict[date, Optional[weekly_balance_mod.Forecast]] = {}
    resultado = None
    for d in week_days(day):
        c = _forecast_comp(inputs, settings, compute_day_raw(inputs, settings, d, today), today)
        t = c.target
        if t.kcal_target.kcal is None or t.tdee.kcal is None:
            entradas = []
            break
        piso, teto = weekly_balance_mod.day_limits(
            settings.strategy, t.tdee.kcal, t.bmr.kcal, settings.weekly_balance_floor_kcal, settings.weekly_balance_cap_kcal
        )
        # #623: a fase do dia (decidida pelo dono da meta) vai ao equilíbrio, com o alvo que o dia teria SEM ela.
        de_fase = maintenance_phase_applies(c.context.phase_kind, settings.strategy)
        sem_fase = compute_daily_target(
            c.subject.subject, settings.plan_params(c.subject.ffm_age_days), replace(c.context, phase_kind=None),
            scale_bmr=c.subject.scale_bmr_kcal,
        ).kcal_target.kcal if de_fase else None
        entradas.append(weekly_balance_mod.DayInput(
            d, t.tdee.kcal, t.kcal_target.kcal, piso, teto, inputs.stored_kcal.get(d, t.kcal_target.kcal) if d < today else None,
            phase_fixed=de_fase, unphased_kcal=sem_fase,
        ))
        contextos[d] = c.context
        comps[d] = c
        previsoes[d] = c.forecast
    if entradas:
        distribuicao = weekly_balance_mod.distribute(entradas)
        if inputs.model_weekdays is None and any(d >= today for d in week_days(day)):
            sem_previsao = weekly_balance_mod.LIMIT_WEEKLY_BALANCE_FORECAST_UNAVAILABLE if inputs.model_failed else weekly_balance_mod.LIMIT_WEEKLY_BALANCE_NO_FORECAST
            distribuicao = replace(distribuicao, limitations=(*distribuicao.limitations, sem_previsao))
        metas: dict[date, Any] = {}
        for d, c in comps.items():  # a meta FINAL de cada dia (ciclo e tetos por cima), uma vez por semana
            contextos[d] = replace(contextos[d], kcal_override=distribuicao.kcal_for(d))
            metas[d] = compute_daily_target(
                c.subject.subject, settings.plan_params(c.subject.ffm_age_days), contextos[d], scale_bmr=c.subject.scale_bmr_kcal
            )
        referencia = comps[week_days(day)[-1]].subject.subject  # peso e massa gorda de referência da semana (o domingo)
        distribuicao = weekly_balance_mod.with_deficit_breakdown(
            distribuicao, [metas[d].macros.kcal for d in week_days(day)], referencia.weight_kg, resolved_fat_mass_kg(referencia),
            weekly_balance_mod.configured_weekly_rate(settings.strategy_params()),
        )
        resultado = (distribuicao, contextos, metas, previsoes)
    inputs.week_cache[chave] = resultado
    return resultado


def compute_day(
    inputs: UserInputs, settings: PlanSettings, day: date, today: date, *, raw: bool = False,
) -> DayComputation:
    """Meta de UM dia. Com o equilíbrio semanal ligado (#598) o alvo vem da distribuição da semana (dono:
    `weekly_balance`); `raw=True` (ou entradas sem a semana) devolve o dia isolado, como sempre."""
    comp = compute_day_raw(inputs, settings, day, today)
    if raw or not settings.weekly_balance_active or not inputs.balance_loaded:
        return comp
    semana = _week_distribution(inputs, settings, day, today)
    if semana is None:  # dia sem gasto ou meta calculável: o dia volta isolado, avisando
        return replace(comp, weekly_balance={
            "limitations": nutrition_labels.limitation_items((weekly_balance_mod.LIMIT_WEEKLY_BALANCE_UNAVAILABLE,))
        })
    distribuicao, contextos, metas, previsoes = semana
    contexto, meta = contextos[day], metas[day]
    bloco = distribuicao.to_dict()
    bloco["limitations"] = nutrition_labels.limitation_items(distribuicao.limitations)
    bloco["mean_expenditure_label"] = nutrition_labels.WEEKLY_BALANCE_MEAN_EXPENDITURE_LABEL
    return replace(comp, target=meta, context=contexto, weekly_balance=bloco, forecast=previsoes[day])


def compute_day_raw(
    inputs: UserInputs, settings: PlanSettings, day: date, today: date,
) -> DayComputation:
    """Meta de UM dia pelo motor, memoizada por (dia, hoje, plano) em `inputs.week_cache` (entradas imutáveis: o resultado é
    idêntico; a previsão do equilíbrio relê os mesmos dias das semanas anteriores)."""
    chave = ("raw", day, today, repr(settings))
    if chave not in inputs.week_cache:
        inputs.week_cache[chave] = _compute_day_raw(inputs, settings, day, today)
    return inputs.week_cache[chave]


def _compute_day_raw(
    inputs: UserInputs, settings: PlanSettings, day: date, today: date,
) -> DayComputation:
    """Meta de UM dia pelo motor (sem gravar). A fase do dia (#385 L93c2) é do dono `phases.phase_kind_for` sobre
    `inputs.phase_inputs`, o MESMO objeto do histórico (None = dia comum, como antes)."""
    sujeito = resolve_subject(inputs.series.readings_on(day), day, settings.subject_activity_level)
    # Só o plano automático leva os extras e o estado da sincronização ao contexto (os modos clássicos ficam como
    # sempre, hash inclusive). Sem sincronização os extras não valem e nem entram no contexto.
    automatico = settings.is_auto_intervals
    extras = ()
    if _sums_extras(inputs, settings):
        extras = inputs.extra_activities.get(day, ())
    estimativa = None
    historico_indisponivel = False
    historico = None
    if settings.is_adaptive:  # a estimativa do dia vem do `replay` do histórico (dono: `adaptive_energy.estimate_for_day`)
        chave = energy_key(settings)
        historico = inputs.energy.get(chave)
        if historico is not None:
            estimativa = historico.estimate_for_day(day, today)
        elif chave in inputs.energy_failed:
            # A leitura do histórico falhou: o motor usa a estimativa inicial MARCADA (`history_unavailable`); o dia que já
            # tem meta gravada nem chega aqui. O serviço só passa o sinal (nenhuma TMB aqui).
            historico_indisponivel = True
    importadas = (
        historico.counted_imported_on(day) if settings.is_adaptive and historico is not None
        else imported_counted_from_extras(inputs.extra_activities.get(day, ()), settings.is_neat)
    )  # fato único do previsto (ADR 0059): a MESMA contagem do diário (`DayActivity.counted`)
    contexto = day_context_for(
        day, today, inputs.sessions.get(day, ()), extras,
        intervals_in_sync=inputs.intervals_in_sync if automatico else None, energy_estimate=estimativa,
        energy_history_unavailable=historico_indisponivel,
        phase_kind=phases_mod.phase_kind_for(day, inputs.phase_inputs),
        planned_training=inputs.planned_training,
        imported_activities_today=importadas,
        steps=steps_input_for_day(inputs.steps, day, today) if settings.is_neat else None,
    )
    previsao_cardio = _cardio_forecast_kcal(inputs, settings, day, today, sujeito)
    desligado = None  # #673: cardio previsto que a fase de manutenção tirou do dia
    esperado = phases_mod.effective_training_expected(day, inputs.phase_inputs)
    if previsao_cardio is not None:
        de_fase = maintenance_phase_applies(
            contexto.phase_kind, settings.strategy
        ) and weekly_balance_mod.cardio_forecast_off_in_phase(esperado)
        if neat_mod.cardio_forecast_applies(day, today, False, de_fase):
            contexto = replace(contexto, cardio_forecast_kcal=previsao_cardio)
        else:
            desligado = previsao_cardio
    meta = compute_daily_target(
        sujeito.subject, settings.plan_params(sujeito.ffm_age_days), contexto, scale_bmr=sujeito.scale_bmr_kcal
    )
    previsao = None
    if desligado is not None and neat_mod.reconciled_cardio_forecast(desligado, meta.extra_activity.lines) is not None:
        previsao = weekly_balance_mod.cardio_off_forecast(
            weekly_balance_mod.phase_off_reason(contexto.phase_kind.value, esperado), settings.weekly_balance_active
        )
    return DayComputation(day=day, target=meta, subject=sujeito, context=contexto, settings=settings, forecast=previsao)


def past_training_window(
    inputs: UserInputs, settings: PlanSettings, today: date
) -> tuple[list[Optional[float]], list[bool]]:
    """(gasto de atividade, dia de treino?) de cada um dos `PROJECTION_TRAINING_WINDOW_DAYS` dias antes de hoje. O
    segundo vem da EXISTÊNCIA da sessão (`DayContext.is_training_day`), não da kcal: uma sessão curta que fica líquida 0
    continua sendo dia de treino."""
    inicio = today - timedelta(days=PROJECTION_TRAINING_WINDOW_DAYS)
    kcal: list[Optional[float]] = []
    dias_de_treino: list[bool] = []
    for dia in (inicio + timedelta(days=i) for i in range(PROJECTION_TRAINING_WINDOW_DAYS)):
        comp = compute_day(inputs, settings, dia, today, raw=True)
        treino = training_kcal_of_day(comp.context.is_training_day, comp.target.training_kcal.kcal)
        kcal.append(activity_total_kcal(treino, comp.target.extra_activity.kcal))
        dias_de_treino.append(comp.context.is_training_day)
    return kcal, dias_de_treino


def past_training_kcal(inputs: UserInputs, settings: PlanSettings, today: date) -> list[Optional[float]]:
    """Gasto de atividade dos `PROJECTION_TRAINING_WINDOW_DAYS` dias ANTES de hoje (kcal do treino MAIS o cardio e as
    caminhadas do Intervals, `energy_expenditure.activity_total_kcal`; 0 em dia sem treino; `None` em dia de treino sem kcal e sem duração ou peso), com a kcal já resolvida pelo motor
    (informada > MET), para o TDEE estável da projeção (`plan.projection_tdee`). As entradas precisam cobrir a
    janela. Usada pela prévia do plano e pelo dashboard de nutrição, que projetam com o MESMO TDEE."""
    return past_training_window(inputs, settings, today)[0]


def inputs_fingerprint(plan_id: int, comp: DayComputation) -> str:
    """Hash das ENTRADAS do cálculo de um dia (só para comparar igualdade e não
    regravar o que não mudou; nenhuma regra mora aqui)."""
    entradas = {
        "plan_id": int(plan_id),
        "engine_version": ENGINE_VERSION,
        "subject": comp.subject.to_dict(),
        "plan": comp.settings.fingerprint_dict(),
        "day_context": comp.context.to_dict(),
    }
    # #695: "não vou treinar" não muda a conta; entra no hash só para o motivo gravado acompanhar a resposta.
    if comp.forecast is not None and weekly_balance_mod.is_declined_reason(comp.forecast.phase_off):
        entradas["training_declined"] = True
    if neat_mod.cardio_forecast_replaced_without_steps(comp.context.cardio_forecast_kcal, comp.target.extra_activity.lines):
        entradas["cardio_forecast_replaced"] = True  # #698
    texto = json.dumps(entradas, sort_keys=True, ensure_ascii=False, default=str, separators=(",", ":"))
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def priority_public(valor: Any) -> dict[str, Optional[str]]:
    """Código da prioridade do dia (#272) com rótulo e explicação do vocabulário oficial. Ausente (dia congelado antes da
    entrega) ou código desconhecido: os três nulos. `unavailable` leva o código sem texto."""
    codigo = _json_value(valor)
    if codigo is None and isinstance(valor, str):
        codigo = valor  # texto cru (sem aspas JSON)
    try:
        prioridade = DayPriority(codigo)
    except ValueError:
        return {"nutrition_priority": None, "nutrition_priority_label": None, "nutrition_priority_explanation": None}
    return {
        "nutrition_priority": prioridade.value,
        "nutrition_priority_label": nutrition_labels.DAY_PRIORITY_LABELS.get(prioridade),
        "nutrition_priority_explanation": nutrition_labels.DAY_PRIORITY_EXPLANATIONS.get(prioridade),
    }


def day_public(comp: DayComputation, today: date) -> dict[str, Any]:
    """Um dia calculado (preview), no mesmo formato da linha materializada."""
    meta = comp.target
    return {
        "local_date": comp.day.isoformat(),
        "plan_id": None,
        "day_kind": meta.day_kind.value,
        "carb_cycle_policy": meta.carb_cycle_policy.value,
        **priority_public(meta.nutrition_priority),
        "is_training_day": comp.context.is_training_day,
        "training_known": comp.context.training_known,
        "phase_kind": meta.phase_kind.value if meta.phase_kind else None,
        "kcal": meta.macros.kcal,
        "protein_g": meta.macros.protein_g,
        "carbs_g": meta.macros.carb_g,
        "fat_g": meta.macros.fat_g,
        "fiber_g": meta.macros.fiber_g,
        "water_ml": None,
        "bmr_kcal": meta.bmr.kcal,
        "bmr_formula": meta.bmr.formula.value,
        "tdee_kcal": meta.tdee.kcal,
        "training_kcal": meta.training_kcal.kcal,
        "training_kcal_nature": meta.training_kcal.kcal_nature.value if meta.training_kcal.kcal_nature else None,
        "extra_activity": meta.extra_activity.to_dict(),
        "tdee_basis": meta.tdee_basis.value,
        "energy": meta.energy,
        # Treino previsto (#385 L95a): a parcela que a meta somou; a chave só existe quando há previsto.
        **({"planned_training_kcal": meta.planned_training_kcal} if meta.planned_training_applied else {}),
        "limitations": nutrition_labels.limitation_items(meta.limitations),
        "engine_version": meta.engine_version,
        "computed_at": None,
        "frozen": is_target_frozen(comp.day, today),
        **({"weekly_balance": getattr(comp, "weekly_balance")} if getattr(comp, "weekly_balance", None) is not None else {}),
    }


def target_row_public(row: dict[str, Any], today: date) -> dict[str, Any]:
    """Linha de `nutrition_daily_targets` para a API (Decimal -> float, NULL fica
    None). `training_known` é a decisão do motor GRAVADA no cálculo; `frozen` é
    a regra do motor sobre o dia."""
    dia = _as_date(row.get("local_date"))
    limitacoes = _json_value(row.get("limitations_json")) or []
    computado = row.get("computed_at")
    return {
        "local_date": dia.isoformat() if dia else None,
        "plan_id": int(row["plan_id"]) if row.get("plan_id") is not None else None,
        "day_kind": row.get("day_kind"),
        # Gravada pelo motor em `inputs_json` só fora do padrão: dia antigo/sem a chave = padrão.
        "carb_cycle_policy": _json_value(row.get("carb_cycle_policy_json")) or DEFAULT_CARB_CYCLE_POLICY.value,
        **priority_public(row.get("nutrition_priority_json")),
        "is_training_day": bool(int(row.get("is_training_day") or 0)),
        "training_known": bool(int(row.get("training_known") or 0)),
        "phase_kind": row.get("phase_kind"),
        "kcal": _float(row.get("kcal_target")),
        "protein_g": _float(row.get("protein_g")),
        "carbs_g": _float(row.get("carbs_g")),
        "fat_g": _float(row.get("fat_g")),
        "fiber_g": _float(row.get("fiber_g")),
        "water_ml": _float(row.get("water_ml")),
        "bmr_kcal": _float(row.get("bmr_kcal")),
        "bmr_formula": row.get("bmr_formula"),
        "tdee_kcal": _float(row.get("tdee_kcal")),
        "training_kcal": _float(row.get("training_kcal")),
        # Cardio/caminhada somados ao gasto (modo automático): o dicionário que o motor gravou em `inputs_json`.
        "extra_activity": _json_value(row.get("extra_activity_json")) or NO_EXTRA_ACTIVITY.to_dict(),
        "tdee_basis": _json_value(row.get("tdee_basis_json")) or TdeeBasis.CLASSIC.value,
        # Retrato público da estimativa adaptativa do dia (gravado pelo motor em `inputs_json.energy`); `None` nos legados.
        "energy": _json_value(row.get("energy_json")),
        # Treino previsto (#385 L95a): a parcela que o motor somou (gravada em `inputs_json`); SQL NULL = sem previsto
        # (chave ausente), JSON `null` = previsto que a meta não somou.
        **(
            {"planned_training_kcal": _json_value(row["planned_training_kcal_json"])}
            if row.get("planned_training_kcal_json") is not None else {}
        ),
        "training_kcal_nature": row.get("training_kcal_nature"),
        "limitations": nutrition_labels.limitation_items(limitacoes),
        "engine_version": row.get("engine_version"),
        "computed_at": computado.isoformat() if hasattr(computado, "isoformat") else computado,
        "frozen": dia is not None and is_target_frozen(dia, today),
        "backfilled": was_backfilled(limitacoes),
    }


def _upsert_params(
    user_id: int, plan_id: int, comp: DayComputation, fingerprint: str, *, backfilled_on: Optional[date] = None
) -> tuple[Any, ...]:
    meta = comp.target
    entradas = {
        **meta.to_dict(),
        "subject": comp.subject.to_dict(),
        "plan": comp.settings.to_dict(),
        "day_context": comp.context.to_dict(),
    }
    previsao = comp.forecast
    marcador = (
        previsao.marker() if previsao is not None and (comp.context.is_history_forecast or previsao.phase_off) else None
    )
    if marcador is not None:  # #622: fora do hash (`inputs_fingerprint`): só a tela do dia lê
        entradas["forecast"] = marcador
    limitacoes = meta.limitations
    if backfilled_on is not None:
        entradas["materialization"] = backfill_marker(backfilled_on)
        limitacoes = backfill_limitations(meta)
    natureza = meta.training_kcal.kcal_nature
    valores = {
        "user_id": int(user_id),
        "local_date": comp.day,
        "plan_id": int(plan_id),
        "day_kind": meta.day_kind.value,
        "is_training_day": 1 if comp.context.is_training_day else 0,
        "training_known": 1 if comp.context.training_known else 0,
        "phase_kind": meta.phase_kind.value if meta.phase_kind else None,
        "kcal_target": meta.macros.kcal,
        "protein_g": meta.macros.protein_g,
        "carbs_g": meta.macros.carb_g,
        "fat_g": meta.macros.fat_g,
        "fiber_g": meta.macros.fiber_g,
        "bmr_kcal": meta.bmr.kcal,
        "bmr_formula": meta.bmr.formula.value,
        "tdee_kcal": meta.tdee.kcal,
        "training_kcal": meta.training_kcal.kcal,
        "training_kcal_nature": natureza.value if natureza else None,
        "inputs_json": entradas,
        "limitations_json": list(limitacoes),
        "inputs_hash": fingerprint,
        "engine_version": meta.engine_version,
    }
    return tuple(valores[coluna] for coluna in UPSERT_COLUMNS)


def _history_failed(entradas: "UserInputs", settings: PlanSettings) -> bool:
    """O histórico da chave deste dia adaptativo falhou nesta carga?"""
    return settings.is_adaptive and energy_key(settings) in entradas.energy_failed


def _history_failed_and_stored(
    entradas: "UserInputs", settings: PlanSettings, plan_id: int, existente: Optional[dict[str, Any]]
) -> bool:
    """O histórico falhou E o dia já tem meta gravada DO MESMO PLANO? Então não se regrava (a estimativa inicial a
    degradaria). Meta de OUTRO plano (acabou de publicar o adaptativo ou republicou com outros parâmetros) é regravada
    com a estimativa inicial marcada: nenhuma meta não congelada pode ficar com o plano antigo."""
    return (
        _history_failed(entradas, settings)
        and existente is not None
        and existente.get("plan_id") is not None
        and int(existente["plan_id"]) == int(plan_id)
    )


def _unchanged(existing: Optional[dict[str, Any]], plan_id: int, fingerprint: str) -> bool:
    return (
        existing is not None
        and existing.get("plan_id") is not None
        and int(existing["plan_id"]) == int(plan_id)
        and existing.get("engine_version") == ENGINE_VERSION
        and existing.get("inputs_hash") == fingerprint
    )


# ---------------------------------------------------------------------------
# Materialização
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StoredEnergy:
    """O que o motor gravou na meta do dia para a composição do gasto (`None` = sem meta ou sem o campo)."""

    tdee: Optional[dict[str, Any]] = None  # `TdeeResult.to_dict()`
    tdee_override_kcal: Optional[float] = None  # #598: gasto previsto pelo histórico (`day_context`)
    forecast: Optional[dict[str, Any]] = None  # #622: `weekly_balance.Forecast.marker()`; linha antiga não tem

    @property
    def is_history_forecast(self) -> bool:
        return history_forecast_applied(self.tdee_override_kcal)


def read_stored_energy(cur: Any, user_id: int, day: date) -> StoredEnergy:
    """`tdee`, `tdee_override_kcal` e marcador da previsão gravados na meta do dia. 1 SELECT."""
    cur.execute(_STORED_TDEE_SQL, (int(user_id), day))
    linha = cur.fetchone() or {}
    tdee, previsao = _json_value(linha.get("tdee_json")), _json_value(linha.get("forecast_json"))
    override = _json_value(linha.get("tdee_override_json"))
    return StoredEnergy(
        tdee=tdee if isinstance(tdee, dict) else None,
        tdee_override_kcal=float(override) if isinstance(override, (int, float)) and not isinstance(override, bool) else None,
        forecast=previsao if isinstance(previsao, dict) else None,
    )


def read_stored_tdee(cur: Any, user_id: int, day: date) -> Optional[dict[str, Any]]:
    """O `tdee` que o motor gravou na meta do dia (`TdeeResult.to_dict()`), ou `None` sem meta/sem o campo. 1 SELECT."""
    return read_stored_energy(cur, user_id, day).tdee


def read_stored_weight(cur: Any, user_id: int, day: date) -> Optional[float]:
    """Peso com que a meta do dia foi calculada (`inputs_json.subject.weight_kg`). 1 SELECT."""
    cur.execute(_STORED_WEIGHT_SQL, (int(user_id), day))
    return _float(_json_value((cur.fetchone() or {}).get("weight_json")))


def history_key_for_day(cur: Any, user_id: int, day: date) -> Optional[tuple[str, str]]:
    """(`watch_calorie_mode`, fórmula da TMB) do plano que VALE no dia (motor: `plan_in_force`), a MESMA chave do histórico
    da meta (`energy_key`); plano não adaptativo usa o modo padrão do dono. `None` sem plano em vigor. 1 SELECT."""
    em_vigor = load_published_plans(cur, user_id).for_day(day)
    if em_vigor is None:
        return None
    return energy_key(em_vigor[1])


def last_target_date(cur: Any, user_id: int) -> Optional[date]:
    cur.execute(_LAST_TARGET_DATE_SQL, (int(user_id),))
    row = cur.fetchone() or {}
    return _as_date(row.get("ultimo"))


def read_targets(cur: Any, user_id: int, date_from: date, date_to: date) -> list[dict[str, Any]]:
    cur.execute(_TARGETS_SQL, (int(user_id), date_from, date_to))
    return list(cur.fetchall() or [])


def target_of(row: Optional[dict[str, Any]]):
    """Meta gravada (linha pública ou crua de `read_targets`, onde a kcal é `kcal_target`) como `MacroTargets`."""
    if row is None:
        return None
    kcal = row["kcal"] if "kcal" in row else row.get("kcal_target")
    return target_macros(kcal, row.get("protein_g"), row.get("carbs_g"), row.get("fat_g"), row.get("fiber_g"))


def ensure_daily_targets(
    conn: Any,
    user_id: int,
    window: TargetWindow,
    *,
    today: Optional[date] = None,
    inputs: Optional[UserInputs] = None,
) -> list[dict[str, Any]]:
    """Materializa a `window` (janela do motor) e devolve as linhas dela na forma
    pública. Idempotente: com os mesmos dados nada é regravado (hash das
    entradas); dia congelado nunca é escrito; meta nova só até
    `window.create_until`; só dias com plano publicado em vigor.

    `today` (dia civil do aluno) e `inputs` (séries já carregadas até o fim da
    janela) existem para o chamador não repetir consultas."""
    hoje = today if today is not None else user_today_for(conn, user_id)
    with conn.cursor() as cur:
        planos = load_published_plans(cur, user_id)
        existentes = {_as_date(r.get("local_date")): r for r in read_targets(cur, user_id, window.date_from, window.date_to)}
        dias = [
            (dia, *em_vigor)
            for dia in days_to_materialize(window, hoje, existentes)
            if (em_vigor := planos.for_day(dia)) is not None
        ]
        lote: list[tuple[Any, ...]] = []
        if dias:
            planos_dos_dias = [settings for _, _, settings in dias]
            entradas = inputs
            # Entradas trazidas de fora podem ter sido carregadas só com o plano NOVO; se algum dia a gravar usa o plano
            # automático (ex.: ontem era automático e hoje é clássico) e o Intervals não foi lido, recarrega: senão
            # esse dia seria regravado no fallback.
            # O mesmo vale para o ADAPTATIVO: se algum dia a gravar é de um plano adaptativo (ou de outro `watch_calorie_mode`)
            # cujo histórico as entradas não trazem, recarrega; nenhum caminho grava meta adaptativa sem o histórico do modo certo.
            if (
                entradas is None
                or (any(p.is_auto_intervals for p in planos_dos_dias) and not entradas.intervals_loaded)
                or (any(p.sums_extra_activities for p in planos_dos_dias) and not entradas.extras_loaded)
                or not entradas.covers(planos_dos_dias)
                or (any(p.weekly_balance_active for p in planos_dos_dias) and not entradas.balance_loaded)
                or (needs_phase_inputs(planos_dos_dias) and entradas.phase_inputs is None)
                or (any(p.is_neat for p in planos_dos_dias) and not entradas.strength_loaded)
            ):
                entradas = load_user_inputs(cur, user_id, dias[0][0], dias[-1][0], hoje, planos_dos_dias, planos)
            for dia, plano_id, settings in dias:
                if _history_failed_and_stored(entradas, settings, plano_id, existentes.get(dia)):
                    continue  # falha transitória do histórico: mantém a meta gravada (a estimativa inicial a degradaria)
                # #598: dia congelado nem chega aqui (`days_to_materialize`); o passado em aberto recalcula sobre o PRÉ-ciclo gravado.
                comp = compute_day(entradas, settings, dia, hoje)
                impressao = inputs_fingerprint(plano_id, comp)
                if not _unchanged(existentes.get(dia), plano_id, impressao):
                    lote.append(_upsert_params(user_id, plano_id, comp, impressao))
        if lote:
            # Data API: BatchExecuteStatement na MESMA transação (db_dataapi.Cursor.executemany).
            cur.executemany(_UPSERT_SQL, lote)
        linhas = read_targets(cur, user_id, window.date_from, window.date_to) if lote else list(existentes.values())
    return [target_row_public(linha, hoje) for linha in sorted(linhas, key=lambda r: _as_date(r.get("local_date")) or date.min)]


@dataclass(frozen=True)
class DiaryTargets:
    """Metas públicas dos dias lidos pelo diário e a decisão do motor por dia."""

    rows: dict[date, Optional[dict[str, Any]]]
    actions: dict[date, TargetAction]


def _backfill_frozen_days(cur: Any, user_id: int, days: Sequence[date], today: date) -> int:
    """Grava UMA vez a meta de cada dia congelado sem meta que tem plano em
    vigor (dados disponíveis hoje; marca do motor). Devolve quantas tentou."""
    planos = load_published_plans(cur, user_id)
    dias = [(dia, *em_vigor) for dia in sorted(days) if (em_vigor := planos.for_day(dia)) is not None]
    if not dias:
        return 0
    entradas = load_user_inputs(cur, user_id, dias[0][0], dias[-1][0], today, [settings for _, _, settings in dias], planos)
    lote = []
    for dia, plano_id, settings in dias:
        if _history_failed(entradas, settings):
            continue  # gravaria PARA SEMPRE a estimativa inicial (`id = id`); a próxima leitura tenta de novo
        comp = compute_day(entradas, settings, dia, today)
        lote.append(_upsert_params(user_id, plano_id, comp, inputs_fingerprint(plano_id, comp), backfilled_on=today))
    if lote:
        cur.executemany(_INSERT_ONCE_SQL, lote)
    return len(lote)


def ensure_diary_targets(conn: Any, user_id: int, days: Sequence[date], *, today: date) -> DiaryTargets:
    """Metas dos dias que o diário lê, pela decisão do motor
    (`diary_target_action`): materializa os não congelados (`diary_window`),
    lê os congelados com meta e grava uma vez a meta do congelado sem meta.
    Um dia sem plano em vigor fica sem meta (`None`)."""
    dias = sorted(set(days))
    if not dias:
        return DiaryTargets(rows={}, actions={})
    with conn.cursor() as cur:
        existentes = {_as_date(r.get("local_date")) for r in read_targets(cur, user_id, dias[0], dias[-1])}
    acoes = {dia: diary_target_action(dia, today, dia in existentes) for dia in dias}
    janela = diary_window((dia for dia, acao in acoes.items() if acao == TargetAction.MATERIALIZE), today)
    if janela is not None:
        ensure_daily_targets(conn, user_id, janela, today=today)
    retroativos = [dia for dia, acao in acoes.items() if acao == TargetAction.BACKFILL]
    with conn.cursor() as cur:
        if retroativos:
            _backfill_frozen_days(cur, user_id, retroativos, today)
        linhas = read_targets(cur, user_id, dias[0], dias[-1])
    por_dia = {_as_date(linha.get("local_date")): target_row_public(linha, today) for linha in linhas}
    return DiaryTargets(rows={dia: por_dia.get(dia) for dia in dias}, actions=acoes)


def week_rows(rows: Iterable[dict[str, Any]], days: Sequence[date]) -> list[Optional[dict[str, Any]]]:
    """Linhas públicas alinhadas aos dias pedidos (None onde não há meta)."""
    por_dia = {linha["local_date"]: linha for linha in rows}
    return [por_dia.get(dia.isoformat()) for dia in days]


__all__ = [
    "DayComputation",
    "DiaryTargets",
    "PublishedPlans",
    "UPSERT_COLUMNS",
    "UserInputs",
    "compute_day",
    "day_public",
    "history_key_for_day",
    "ensure_daily_targets",
    "read_stored_energy",
    "read_stored_tdee",
    "ensure_diary_targets",
    "inputs_fingerprint",
    "past_training_kcal",
    "past_training_window",
    "last_target_date",
    "load_published_plans",
    "load_user_inputs",
    "read_targets",
    "settings_from_row",
    "target_of",
    "target_row_public",
    "week_rows",
]
