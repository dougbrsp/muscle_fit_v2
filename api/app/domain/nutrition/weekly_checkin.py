"""Check-in semanal da nutrição (reformulação N7, D7 a D10): avalia a semana FECHADA e PROPÕE metas novas.

Dono único (mapa `docs/motores/FONTES_DA_VERDADE.md` §83; guarda
`api/tests/unit/test_guarda_fontes_da_verdade.py`, padrão `checkin_semanal`). Plano:
`.omc/plans/nutricao-reformulacao-2026-11-02.md` §3 (lote N7).

O que o motor faz (tudo Python puro, sem banco, sem relógio, sem I/O):

1. **Semana.** 7 dias da semana de segunda a domingo JÁ FECHADA, dentro de uma janela de `BODY_WINDOW_DAYS` dias
   que termina no domingo (peso, %G e massa muscular olham para trás). A aderência e a ingestão média usam SÓ
   os dias completos (`weekly_budget.weekly_adherence`: meta calculável e refeições de total completo).
2. **Dados suficientes (D9).** Menos de `MIN_COMPLETE_DAYS` dias completos, pesagens insuficientes para a
   tendência (`MIN_WEIGHT_READINGS_FOR_TREND` na janela de `WEIGHT_WINDOW_DAYS`, ao menos
   `MIN_WEIGHT_READINGS_IN_WEEK` dentro da semana, cobrindo `adaptive_tdee.MIN_WEIGHT_SPAN_DAYS`) ou sem massa
   gorda para converter peso em energia = veredito INCONCLUSIVO: as metas ficam como estão e `missing` diz o que
   faltou. Nunca se corta calorias sem dado.
3. **Peso guia (D10).** O ritmo vem da tendência por mínimos quadrados do `adaptive_tdee.weight_trend` (nunca uma
   pesagem isolada) e é comparado com o ritmo ESPERADO pelo saldo planejado da semana (média das metas menos
   a média do gasto dos mesmos dias, na densidade energética de `energy_density`). Banda de "no ritmo":
   `ON_TRACK_TOLERANCE_SHARE` do ritmo esperado, nunca menos que `RATE_NOISE_FLOOR_SHARE` do peso (ruído de
   balança). Manutenção: o peso deve ficar na banda de `strategy.MAINT_TOLERANCE_SHARE` do gasto convertida em
   kg/semana; fora dela o veredito é ACIMA/ABAIXO DA BANDA e o motor SÓ SUGERE revisar o plano (a manutenção não
   tem parâmetro de balanço para ajustar).
4. **Bioimpedância (D10), ESTIMADA e ruidosa.** Só corrige com tendência de 2 ou mais semanas
   (`MIN_BIA_READINGS` leituras cobrindo `MIN_BIA_SPAN_DAYS` dias); uma semana isolada é ignorada (código
   `checkin_bia_short_trend`). No cutting, perda de massa magra acima de `LEAN_LOSS_LIMIT_SHARE_PER_WEEK` da massa
   magra por semana reduz o déficit (e impede cortar mais); no bulking, ganho de gordura acima de
   `BULK_FAT_SHARE_OF_GAIN_LIMIT` do ganho de peso (e acima do piso de ruído) reduz o superávit.
5. **Ajuste.** Corrige `CORRECTION_FRACTION` da diferença, limitado a `MAX_KCAL_STEP_SHARE` do gasto base por semana
   e descartado abaixo de `MIN_KCAL_STEP` (ruído). Respeita as faixas da estratégia (ritmo do cutting, superávit do
   bulking por nível), o teto de déficit e o piso de ingestão (`strategy.CUT_*`), `manual_targets.KCAL_BLOCK_MIN`, a
   TMB e `plan.check_cycle_floors`. Baixa aderência não vira corte: o ajuste só ocorre com a aderência calórica
   da semana dentro da tolerância do `weekly_budget` (D9). Metas novas = o MESMO plano com o parâmetro ajustado
   (`weekly_rate_share` no cutting, `surplus_share` no bulking), então o `macro_split`/`MacroPriority`, o ciclo de
   dias e o modo do treino seguem do plano. Com gramas manuais, a diferença de kcal vai em carboidrato e gordura
   na proporção atual (proteína fixa) e as gramas passam por `check_manual_targets` (bloqueio = não propõe).
6. **Alvo atingido.** Peso-alvo ou %G de parada (`phases.resolve_stop_body_fat`/`should_stop`, mesma regra do
   `plan.goal_summary`) atingidos geram o veredito ALVO ATINGIDO e a sugestão de revisar o plano; sem ajuste.
7. **Plano por passos (#696).** Sem gramas manuais, o ajuste sai do gasto médio da semana (não de um dia sem treino) e
   o efeito é a média das metas dia a dia, com os pisos e o ciclo de cada dia; dia no piso não se move, então o efeito
   pode ser menor que o pedido (abaixo de `MIN_KCAL_STEP` não há proposta). E o desvio do ritmo que não
   passa da margem de 95% da inclinação do peso (`expenditure_check`) sai INCONCLUSIVO, sem ajuste; a correção da
   bioimpedância que alivia não passa por essa margem.

Constantes sem fonte bibliográfica são DEFAULTS DE DESENHO (a confirmar pelo usuário): nenhuma citação inventada.
As faixas, o piso e os tetos vêm dos donos (`strategy`, `manual_targets`, `weekly_budget`, `adaptive_tdee`,
`phases`, `energy_density`).

Módulo PURO: sem banco, sem FastAPI, sem I/O.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from enum import Enum
from typing import Any, Final, Optional, Sequence

from . import bmr as bmr_mod
from . import energy_expenditure as ee
from . import neat
from . import weekly_balance as wbal_mod
from .adaptive_energy import CONFIDENCE_MEDIUM_FROM, AdaptiveEnergyState, DayEnergyEstimate, estimate_for_day
from .adaptive_tdee import MIN_WEIGHT_SPAN_DAYS, PREFERRED_WINDOW_DAYS, AdaptiveTdee, observed_tdee, weight_trend
from .anthropometrics import Subject, positive_number
from .body_composition import fat_mass_kg, resolved_fat_mass_kg
from .daily_target import compute_daily_target, rest_day_context
from .energy_density import DAYS_PER_WEEK, daily_kcal_for_weekly_rate, weekly_kg_for_daily_kcal
from .expenditure_check import CHECK_MARGIN_Z, weight_slope_standard_error
from .macros import KCAL_PER_G_CARB, KCAL_PER_G_FAT, Macros, MacroTargets, kcal_from_macros
from .manual_targets import KCAL_BLOCK_MAX, KCAL_BLOCK_MIN, RangeStatus
from .phases import DAY_PHASE_KINDS, PROJECTION_WEIGHT_TOLERANCE_KG, resolve_stop_body_fat, should_stop
from .plan import (
    CALORIE_BALANCE_KEY,
    CALORIE_BALANCE_SHARE_KEY,
    MANUAL_TRAINING_MODE_KEY,
    ManualMacros,
    PlanSettings,
    PlanValidation,
    build_plan_settings,
    check_cycle_floors,
    check_plan_manual_targets,
    manual_save_errors,
)
from .strategy import (
    CUT_MAX_DEFICIT_SHARE,
    CUT_MIN_INTAKE_BMR_MULTIPLE,
    CUT_TRACKING_WEEKLY_RATE_SHARE_RANGE,
    CUT_WEEKLY_RATE_SHARE_RANGE,
    MAINT_KCAL_ADJUST_RANGE,
    MAINT_TOLERANCE_SHARE,
    Strategy,
    balance_share_max_for,
    kcal_target,
    surplus_range_for,
    weekly_rate_share_for,
    weekly_rate_share_range_for,
)
from .weekly_budget import MIN_LOGGED_DAYS_FOR_WEEK, week_days, weekly_adherence

# --- Janelas e mínimos de dados (D9, D10) -------------------------------------------------------------------------
WEIGHT_WINDOW_DAYS: Final[int] = 14  # a semana fechada e a anterior: a inclinação precisa cobrir `MIN_WEIGHT_SPAN_DAYS`
BODY_WINDOW_DAYS: Final[int] = PREFERRED_WINDOW_DAYS  # peso, %G, massa muscular e TDEE observado: 28 dias até o domingo
MIN_COMPLETE_DAYS: Final[int] = MIN_LOGGED_DAYS_FOR_WEEK  # a "semana válida" do `weekly_budget`
# LEGADO (#541): antes só os dias sob o plano vigente julgavam o ritmo e a troca de plano na semana era inconclusiva.
# Agora todos os dias da semana com meta contam, cada um contra a meta/gasto do plano daquele dia; a constante só rotula
# linhas já gravadas.
MIN_DAYS_UNDER_CURRENT_PLAN: Final[int] = MIN_COMPLETE_DAYS
MIN_WEIGHT_READINGS_FOR_TREND: Final[int] = 3  # default de desenho: nunca uma pesagem isolada
MIN_WEIGHT_READINGS_IN_WEEK: Final[int] = 1
MIN_BIA_READINGS: Final[int] = 3  # default de desenho: tendência, não um ponto
MIN_BIA_SPAN_DAYS: Final[int] = 2 * DAYS_PER_WEEK  # D10: tendência de 2 ou mais semanas
MIN_READINGS_FOR_GOAL: Final[int] = 2  # alvo de peso ou de %G só vale com 2 leituras recentes (bioimpedância é ruidosa)

# --- Veredito e ajuste (todos DEFAULTS DE DESENHO, sem fonte bibliográfica) -----------------------------------------
ON_TRACK_TOLERANCE_SHARE: Final[float] = 0.25  # do ritmo esperado
RATE_NOISE_FLOOR_SHARE: Final[float] = 0.002  # do peso por semana (~0,15 kg a 75 kg): menos que isso é ruído de balança
CORRECTION_FRACTION: Final[float] = 0.5  # corrige metade da diferença por semana
MAX_KCAL_STEP_SHARE: Final[float] = MAINT_TOLERANCE_SHARE  # passo máximo semanal = a banda de manutenção do `strategy` (5% do gasto)
MIN_KCAL_STEP: Final[float] = 50.0  # abaixo disso o ajuste é ruído e não se propõe
BIA_CORRECTION_FRACTION: Final[float] = 0.5  # da fração do passo máximo usada na correção pela bioimpedância
LEAN_LOSS_LIMIT_SHARE_PER_WEEK: Final[float] = 0.0025  # da massa magra por semana (cutting)
BULK_FAT_SHARE_OF_GAIN_LIMIT: Final[float] = 0.5  # parte do ganho de peso que é gordura (bulking)
BULK_FAT_GAIN_NOISE_FLOOR_KG_PER_WEEK: Final[float] = 0.1  # abaixo disso o ganho de gordura é ruído de bioimpedância
RATE_DECIMALS: Final[int] = 4  # `nutrition_plans.weekly_rate_share`/`surplus_share` são DECIMAL(6,4)

# --- Revisão do plano adaptativo (#385 L93d, §6; DEFAULTS DE DESENHO) -----------------------------------------------
# O estimador já corrige o GASTO sozinho; a revisão só mexe no parâmetro do balanço (ritmo, superávit, percentual ou ajuste
# da manutenção) quando o ritmo REAL (inclinação do peso do estimador) fica fora da faixa do objetivo por 2 semanas seguidas
# na mesma direção, com qualidade do estimador ao menos média e sem fase (refeed/diet break) nem evento de plano na semana.
# Uma semana fora da faixa só informa ("aguarda confirmação"); a semana que propõe zera a contagem (uma proposta por vez).
ADAPTIVE_REVIEW_MIN_QUALITY: Final[float] = CONFIDENCE_MEDIUM_FROM  # o nível "médio" da qualidade do `adaptive_energy`

# --- Ciclo de vida da proposta (D7, D8) -----------------------------------------------------------------------------
PROPOSAL_VALIDITY_DAYS: Final[int] = 3  # D7: sem resposta em 3 dias a proposta expira e as metas atuais seguem
DEFAULT_CHECKIN_WEEKDAY: Final[int] = 0  # D8: segunda-feira (0 = segunda, como `date.weekday()`)
CHECKIN_WEEKDAY_RANGE: Final[tuple[int, int]] = (0, 6)
EXPIRY_TIME_OF_DAY: Final[time] = time(23, 59, 59)  # a proposta vale até o fim do último dia (dia civil do aluno)


class CheckinVerdict(str, Enum):
    ON_TRACK = "on_track"
    SLOW = "slow"
    FAST = "fast"
    ABOVE_BAND = "above_band"  # manutenção: o peso subiu além da banda
    BELOW_BAND = "below_band"  # manutenção: o peso caiu além da banda
    INCONCLUSIVE = "inconclusive"
    GOAL_REACHED = "goal_reached"


class CheckinStatus(str, Enum):
    PROPOSED = "proposed"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    EXPIRED = "expired"
    INFORMATIVE = "informative"  # sem mudança de meta a confirmar (no ritmo, inconclusivo, alvo atingido...)


# Códigos estáveis (`labels.limitation_label` rotula). `missing`: o que faltou (D9); `reasons`: por que o motor decidiu.
MISSING_FEW_COMPLETE_DAYS = "checkin_few_complete_days"
MISSING_NO_TARGETS = "checkin_no_targets"
MISSING_FEW_WEIGHINGS = "checkin_few_weighings"
MISSING_NO_WEIGHING_IN_WEEK = "checkin_no_weighing_in_week"
MISSING_WEIGHT_SPAN_SHORT = "checkin_weight_span_short"
MISSING_FAT_MASS = "checkin_missing_fat_mass"
MISSING_SUBJECT = "checkin_missing_subject"
MISSING_PLAN_CHANGED_IN_WEEK = "checkin_plan_changed_in_week"  # LEGADO (#541): não é mais gerado; linhas gravadas o citam
REASON_STRATEGY_CHANGED_IN_WEEK = "checkin_strategy_changed_in_week"  # #541: veredito sai, mas a proposta fica de fora
REASON_ADHERENCE_OFF = "checkin_adherence_off"
REASON_ADJUSTMENT_BELOW_MIN = "checkin_adjustment_below_minimum"
REASON_AT_STRATEGY_LIMIT = "checkin_at_strategy_limit"
REASON_BLOCKED_BY_CYCLE = "checkin_blocked_by_cycle_floor"
REASON_BLOCKED_BY_MANUAL = "checkin_blocked_by_manual_check"
REASON_PROPOSAL_INVALID = "checkin_proposal_invalid"
REASON_CALORIE_BALANCE_NO_PROPOSAL = "calorie_balance_no_auto_proposal"  # legado: linhas gravadas antes da L93d
REASON_BIA_SHORT_TREND = "checkin_bia_short_trend"
REASON_LEAN_LOSS = "checkin_lean_loss"
REASON_FAT_GAIN = "checkin_fat_gain"
REASON_BIA_HOLD = "checkin_bia_hold"
REASON_GOAL_WEIGHT_REACHED = "checkin_goal_weight_reached"
REASON_GOAL_BODY_FAT_REACHED = "checkin_goal_body_fat_reached"
# Plano `adaptive_balance` SEM estado do estimador para a semana (leitura falhou ou sem dados): o check-in só informa.
REASON_ADAPTIVE_INFORMATIVE = "checkin_adaptive_informative"
# Revisão do plano adaptativo (#385 L93d): por que a semana fora da faixa não propôs.
REASON_ADAPTIVE_LOW_QUALITY = "checkin_adaptive_low_quality"
REASON_ADAPTIVE_PHASE_WEEK = "checkin_adaptive_phase_week"  # refeed/diet break (ou washout) na semana
REASON_ADAPTIVE_PLAN_EVENT_WEEK = "checkin_adaptive_plan_event_week"  # troca de estratégia ou de meta na semana
REASON_ADAPTIVE_AWAITING_CONFIRMATION = "checkin_adaptive_awaiting_confirmation"  # 1ª semana fora da faixa
MISSING_ADAPTIVE_RATE = "checkin_adaptive_rate_missing"  # o estimador não tem inclinação do peso na semana
REASON_WITHIN_WEIGHT_MARGIN = "checkin_within_weight_margin"  # #696: desvio dentro da margem de erro do peso (NEAT)

# Por que não há check-in a mostrar (a tela explica em vez de esconder).
NONE_NO_PLAN = "checkin_no_plan"
NONE_PLAN_AFTER_WEEK = "checkin_plan_after_week"
NONE_MIGRATION_PENDING = "migration_pending"  # as tabelas da 103 ainda não existem: a leitura responde 200 sem check-in

# Histórico: itens por página (default de desenho).
HISTORY_LIMIT_DEFAULT: Final[int] = 12
HISTORY_LIMIT_MAX: Final[int] = 52

# Chaves das mudanças propostas (JSON gravado em `nutrition_checkins.proposed_changes_json`).
CHANGE_WEEKLY_RATE_SHARE = "weekly_rate_share"
CHANGE_SURPLUS_SHARE = "surplus_share"
CHANGE_MANUAL_TARGETS = "manual_targets"
CHANGE_MAINTENANCE_KCAL_ADJUST = "maintenance_kcal_adjust"
CHANGE_BALANCE_SHARE = "balance_share"  # modo percentual (#372): a fração do gasto (`calorie_balance.share`)

# O que as metas "antes e depois" da proposta representam.
SCOPE_REST_DAY = "rest_day"  # um dia sem treino (sem ciclo de dias)
SCOPE_CYCLE_AVERAGE = "cycle_average"  # média dos 7 dias do ciclo (cada dia sem treino)
SCOPE_WEEK_AVERAGE = "week_average"  # #696: média dos 7 dias da semana avaliada, cada um com o seu gasto gravado


# ---------------------------------------------------------------------------
# Entradas
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CheckinDay:
    """Um dia da janela: meta materializada, ingestão COMPLETA (None = sem refeição ou incompleta), gasto da
    meta (TDEE) e as leituras do corpo nesse dia (None = sem leitura)."""

    local_date: date
    target: Optional[MacroTargets] = None
    intake: Optional[Macros] = None
    tdee_kcal: Optional[float] = None
    weight_kg: Optional[float] = None
    body_fat_percent: Optional[float] = None
    muscle_mass_kg: Optional[float] = None
    plan_id: Optional[int] = None  # plano da meta gravada nesse dia
    strategy: Optional[Strategy] = None  # estratégia desse plano (#541: detecta troca de estratégia na semana)


@dataclass(frozen=True)
class AdaptiveWeek:
    """O que a revisão do plano adaptativo usa do estimador no domingo da semana (`adaptive_week`)."""

    weekly_rate_kg: Optional[float]  # inclinação do peso de tendência × 7 (None = sem inclinação)
    quality: float  # `AdaptiveEnergyState.confidence` (qualidade 0–1)
    phase_in_week: bool = False  # algum dia da semana é de fase (refeed/diet break) ou washout
    plan_event_in_week: bool = False  # evento de plano (troca de estratégia ou de meta) dentro da semana
    # Gasto do estimador para um dia SEM treino (a base do estado do domingo, sem ajuste de atividade): é com ele que a
    # meta publicada é calculada, então as metas antes/depois e o `delta_kcal` da proposta usam o mesmo gasto.
    energy_estimate: Optional[DayEnergyEstimate] = None
    # O próprio estado do domingo: só para o consumidor gravar a explicação (`labels.adaptive_explanation`); a decisão
    # do check-in não o lê. Fora da igualdade e do repr.
    state: Optional[AdaptiveEnergyState] = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class PreviousCheckin:
    """O check-in da semana ANTERIOR, como gravado (veredito e motivos): confirma o desvio de 2 semanas seguidas."""

    verdict: Optional[str]
    reasons: tuple[str, ...] = ()


def adaptive_week(state: Optional[AdaptiveEnergyState], week_start: date) -> Optional[AdaptiveWeek]:
    """Resumo do estado do estimador no domingo da semana: inclinação, qualidade e se a semana tem dia de fase (ou
    washout) ou evento de plano. Só os dias DA SEMANA contam (a janela do estimador é maior)."""
    if state is None:
        return None
    fim = week_end(week_start)
    inclinacao = state.weight.slope_kg_per_day
    return AdaptiveWeek(
        weekly_rate_kg=None if inclinacao is None else inclinacao * DAYS_PER_WEEK,
        quality=float(state.confidence),
        phase_in_week=any(
            week_start <= w.day <= fim and (w.phase_kind in DAY_PHASE_KINDS or w.phase_excluded) for w in state.window
        ),
        plan_event_in_week=any(week_start <= dia <= fim for dia, _ in state.plan_events),
        # dia "aberto" do próprio estado: a base, sem o ajuste pela atividade (dia de descanso)
        energy_estimate=estimate_for_day([state], state.day, state.day),
        state=state,
    )


@dataclass(frozen=True)
class CheckinInputs:
    """`days` = exatamente `BODY_WINDOW_DAYS` dias seguidos terminando no domingo da semana avaliada (os 7 últimos
    são a semana). `reference_day` = o dia em que as metas novas passam a valer (o dia do check-in)."""

    settings: PlanSettings
    subject: Subject
    days: tuple[CheckinDay, ...]
    reference_day: date
    scale_bmr_kcal: Optional[float] = None
    ffm_age_days: Optional[int] = None
    plan_id: Optional[int] = None  # plano VIGENTE (o que a proposta muda); None = não filtra os dias por plano
    adaptive: Optional[AdaptiveWeek] = None  # plano adaptativo: o estimador na semana (None = só informa, como antes)
    previous: Optional[PreviousCheckin] = None  # o check-in da semana anterior (None = não há)
    # #591: passos do período (média) no plano NEAT; None = sem passos (o gasto fica desconhecido: `neat_steps_missing`).
    steps: Optional[neat.StepsInput] = None

    @property
    def strategy_changed_in_week(self) -> bool:
        """Algum dia da semana com meta foi de plano com estratégia diferente da do plano vigente (#541)."""
        return any(
            dia.target is not None and dia.strategy is not None and dia.strategy != self.settings.strategy
            for dia in self.week_days
        )

    @property
    def week_days(self) -> tuple[CheckinDay, ...]:
        return self.days[-DAYS_PER_WEEK:]

    @property
    def week_start(self) -> date:
        return self.week_days[0].local_date


# ---------------------------------------------------------------------------
# Saídas
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BodyTrend:
    """Tendência de uma grandeza do corpo (kg/semana; None = não calculável) e o que a sustenta."""

    weekly_change: Optional[float]
    readings: int
    span_days: Optional[int]
    mean: Optional[float]

    @property
    def valid_for_bia(self) -> bool:
        return (
            self.weekly_change is not None
            and self.readings >= MIN_BIA_READINGS
            and self.span_days is not None
            and self.span_days >= MIN_BIA_SPAN_DAYS
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "weekly_change": self.weekly_change,
            "readings": self.readings,
            "span_days": self.span_days,
            "mean": self.mean,
            "valid_for_bia": self.valid_for_bia,
        }


@dataclass(frozen=True)
class WeekSummary:
    """O que a tela mostra: a semana contra o alvo. Tudo em valores prontos; a tela não calcula."""

    complete_days: int
    days_with_target: int
    mean_intake_kcal: Optional[float]
    mean_target_kcal: Optional[float]
    mean_tdee_kcal: Optional[float]
    planned_balance_kcal: Optional[float]
    kcal_share: Optional[float]
    protein_share: Optional[float]
    adherence_valid: bool
    kcal_within_tolerance: Optional[bool]
    weight_week_mean_kg: Optional[float]
    weight_previous_week_mean_kg: Optional[float]
    weight_weekly_change_kg: Optional[float]
    weight_weekly_change_share: Optional[float]
    expected_weekly_change_kg: Optional[float]
    maintenance_band_kg: Optional[float]
    body_fat_percent: Optional[float]
    muscle_mass_kg: Optional[float]
    weight_trend: BodyTrend
    lean_trend: BodyTrend
    fat_trend: BodyTrend
    observed_tdee: dict[str, Any]
    # #623: prescrito, das metas e executado (dono: `wbal_mod.week_deficits`). None = check-in antigo.
    deficits: Optional[wbal_mod.WeekDeficits] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            **(self.deficits.to_dict() if self.deficits is not None else {}),
            "complete_days": self.complete_days,
            "days_with_target": self.days_with_target,
            "mean_intake_kcal": self.mean_intake_kcal,
            "mean_target_kcal": self.mean_target_kcal,
            "mean_tdee_kcal": self.mean_tdee_kcal,
            "planned_balance_kcal": self.planned_balance_kcal,
            "kcal_share": self.kcal_share,
            "protein_share": self.protein_share,
            "adherence_valid": self.adherence_valid,
            "kcal_within_tolerance": self.kcal_within_tolerance,
            "weight_week_mean_kg": self.weight_week_mean_kg,
            "weight_previous_week_mean_kg": self.weight_previous_week_mean_kg,
            "weight_weekly_change_kg": self.weight_weekly_change_kg,
            "weight_weekly_change_share": self.weight_weekly_change_share,
            "expected_weekly_change_kg": self.expected_weekly_change_kg,
            "maintenance_band_kg": self.maintenance_band_kg,
            "body_fat_percent": self.body_fat_percent,
            "muscle_mass_kg": self.muscle_mass_kg,
            "weight_trend": self.weight_trend.to_dict(),
            "lean_trend": self.lean_trend.to_dict(),
            "fat_trend": self.fat_trend.to_dict(),
            "observed_tdee": self.observed_tdee,
        }


@dataclass(frozen=True)
class DayMacros:
    kcal: Optional[float]
    protein_g: Optional[float]
    carb_g: Optional[float]
    fat_g: Optional[float]

    def to_dict(self) -> dict[str, Any]:
        return {"kcal": self.kcal, "protein_g": self.protein_g, "carb_g": self.carb_g, "fat_g": self.fat_g}


@dataclass(frozen=True)
class CheckinProposal:
    """Metas novas propostas antes e depois (`scope` diz o que representam), a diferença de energia e as mudanças de
    parâmetro (o que a publicação grava)."""

    before: DayMacros
    after: DayMacros
    delta_kcal: float
    changes: dict[str, Any]
    scope: str = SCOPE_REST_DAY

    def to_dict(self) -> dict[str, Any]:
        return {
            "before": self.before.to_dict(),
            "after": self.after.to_dict(),
            "delta_kcal": self.delta_kcal,
            "changes": self.changes,
            "scope": self.scope,
        }


@dataclass(frozen=True)
class CheckinResult:
    verdict: CheckinVerdict
    summary: WeekSummary
    missing: tuple[str, ...] = ()
    reasons: tuple[str, ...] = ()
    proposal: Optional[CheckinProposal] = None

    @property
    def status(self) -> CheckinStatus:
        """Estado inicial da linha: só há o que confirmar quando existe proposta."""
        return CheckinStatus.PROPOSED if self.proposal is not None else CheckinStatus.INFORMATIVE

    def to_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict.value,
            "summary": self.summary.to_dict(),
            "missing": list(self.missing),
            "reasons": list(self.reasons),
            "proposal": self.proposal.to_dict() if self.proposal else None,
        }


# ---------------------------------------------------------------------------
# Séries do corpo
# ---------------------------------------------------------------------------


def _mean(values: Sequence[float]) -> Optional[float]:
    return sum(values) / len(values) if values else None


def _series(days: Sequence[CheckinDay], pick: Any) -> list[Optional[float]]:
    return [positive_number(pick(dia)) for dia in days]


def body_trend(series: Sequence[Optional[float]]) -> BodyTrend:
    """Inclinação (kg/semana) pelos mínimos quadrados do `adaptive_tdee.weight_trend`, com a média das leituras."""
    tendencia = weight_trend(series)
    leituras = [v for v in series if v is not None]
    por_semana = None if tendencia.slope_kg_per_day is None else tendencia.slope_kg_per_day * DAYS_PER_WEEK
    return BodyTrend(
        weekly_change=por_semana, readings=tendencia.readings, span_days=tendencia.span_days, mean=_mean(leituras)
    )


def _lean_series(days: Sequence[CheckinDay]) -> list[Optional[float]]:
    """Massa magra por dia, de UMA grandeza só por janela (misturar fontes inventaria tendência): a massa muscular da
    bioimpedância se houver qualquer leitura dela na janela (D10); só sem nenhum dia dela, peso × (1 − %G) do mesmo dia."""
    musculo = [positive_number(dia.muscle_mass_kg) for dia in days]
    if any(valor is not None for valor in musculo):
        return musculo
    saida: list[Optional[float]] = []
    for dia in days:
        derivada = None
        if dia.weight_kg is not None and dia.body_fat_percent is not None:
            massa_gorda = fat_mass_kg(dia.weight_kg, dia.body_fat_percent)
            derivada = positive_number(dia.weight_kg - massa_gorda) if massa_gorda is not None else None
        saida.append(derivada)
    return saida


def _fat_series(days: Sequence[CheckinDay]) -> list[Optional[float]]:
    return [
        positive_number(fat_mass_kg(dia.weight_kg, dia.body_fat_percent))
        if dia.weight_kg is not None and dia.body_fat_percent is not None
        else None
        for dia in days
    ]


# ---------------------------------------------------------------------------
# Plano: gasto base, kcal, mudanças
# ---------------------------------------------------------------------------


def _builder_args(settings: PlanSettings) -> dict[str, Any]:
    """Argumentos de `build_plan_settings` que reproduzem `settings` (para validar o plano ajustado pelo MESMO
    caminho da entrada do plano)."""
    manual = settings.manual_macros
    return {
        "strategy": settings.strategy.value,
        "advanced": settings.advanced,
        "protein_g_per_kg": settings.protein_g_per_kg,
        "fat_kcal_share": settings.fat_kcal_share,
        "weekly_rate_share": settings.weekly_rate_share,
        "surplus_share": settings.surplus_share,
        "carb_min_g_per_kg": settings.carb_min_g_per_kg,
        "bmr_formula": settings.bmr_formula.value,
        "tdee_mode": settings.tdee_mode.value,
        "activity_level": settings.activity_level.value if settings.activity_level else None,
        "activity_factor": settings.activity_factor,  # #587: o aceite não perde o fator informado
        "kcal_per_step": settings.kcal_per_step,  # #591: idem para o coeficiente do NEAT
        "meals_per_day": settings.meals_per_day,
        "goal_body_fat_percent": settings.goal_body_fat_percent,
        "goal_weight_kg": settings.goal_weight_kg,
        "macro_priority": settings.macro_priority.value,
        # Gramas e/ou `calorie_balance` (#372) do MESMO JSON gravado; o modo das gramas vai em `manual_training_mode`.
        "manual_targets": {k: v for k, v in (settings.manual_targets_json() or {}).items() if k != MANUAL_TRAINING_MODE_KEY} or None,
        "manual_training_mode": manual.training_mode.value if manual else None,
        "cycle_days": settings.cycle_days,
        "cycle_policy": settings.carb_cycle_policy.value,
        "break_protocol": settings.break_protocol.value,  # #385 L93c2: o aceite não perde o padrão de fases
        "refeed_weekdays": list(settings.refeed_weekdays),
        "maintenance_kcal_adjust": settings.maintenance_kcal_adjust,
        # Só fora do padrão (None = padrão): o modo da kcal do relógio do plano adaptativo não pode voltar a `unknown`.
        "energy_params": None if settings.energy_params.is_default else settings.energy_params.to_dict(),
        # #696: sem isto o aceite do check-in desligava o equilíbrio semanal (#598) do plano publicado.
        "weekly_balance": settings.weekly_balance,
        "weekly_balance_floor_kcal": settings.weekly_balance_floor_kcal,
        "weekly_balance_cap_kcal": settings.weekly_balance_cap_kcal,
    }


def apply_changes(settings: PlanSettings, changes: dict[str, Any]) -> PlanValidation:
    """O plano com as `changes` aplicadas, validado por `plan.build_plan_settings` (mesmas faixas e bloqueios). Um plano
    JÁ publicado pode estar fora de uma faixa que mudou depois (o orquestrador só avisa): esses códigos pré-existentes
    não bloqueiam a proposta; só os que a mudança introduz."""
    base = _builder_args(settings)
    if CHANGE_BALANCE_SHARE in changes:  # a fração mora no JSON `calorie_balance` (com a gordura em g/kg)
        changes = dict(changes)
        fracao = changes.pop(CHANGE_BALANCE_SHARE)
        json_manual = dict(base["manual_targets"] or {})
        json_manual[CALORIE_BALANCE_KEY] = {**(json_manual.get(CALORIE_BALANCE_KEY) or {}), CALORIE_BALANCE_SHARE_KEY: fracao}
        changes["manual_targets"] = json_manual
    existentes = set(build_plan_settings(**base).errors)
    validacao = build_plan_settings(**{**base, **changes})
    novos = tuple(codigo for codigo in validacao.errors if codigo not in existentes)
    return PlanValidation(settings=validacao.settings if not novos else None, errors=novos)


def _base_tdee(settings: PlanSettings, inputs: CheckinInputs, bmr_kcal: Optional[float]) -> ee.TdeeResult:
    """Gasto de um dia SEM treino (a base do plano): é o que o ritmo e o superávit multiplicam. No NEAT soma os passos."""
    subject = inputs.subject
    entrada_neat = (
        ee.neat_input_for(subject.weight_kg, subject.height_cm, settings.kcal_per_step, inputs.steps)
        if settings.tdee_mode == ee.TdeeMode.NEAT_STEPS
        else None
    )
    return ee.rest_tdee(
        bmr_kcal, subject.activity_level, settings.tdee_mode, settings.activity_level,
        informed_factor=settings.activity_factor, neat_input=entrada_neat,
    )


def _adaptive_estimate(settings: PlanSettings, inputs: CheckinInputs) -> Optional[DayEnergyEstimate]:
    """Plano adaptativo com estado do estimador: o gasto do dia sem treino que a meta publicada usa (None = sem estado)."""
    if not settings.is_adaptive or inputs.adaptive is None:
        return None
    return inputs.adaptive.energy_estimate


def _week_spend(settings: PlanSettings, inputs: CheckinInputs) -> tuple[float, ...]:
    """#696: no plano por passos sem gramas manuais, o gasto gravado de cada dia da semana avaliada (dia sem gasto = média
    dos demais). Vazio = vale o gasto de um dia sem treino (`_base_tdee`)."""
    if not settings.is_neat or settings.manual_macros is not None:
        return ()
    gravados = [positive_number(dia.tdee_kcal) for dia in inputs.week_days]
    media = _mean([gasto for gasto in gravados if gasto is not None])
    return () if media is None else tuple(media if gasto is None else gasto for gasto in gravados)


def _macros_of_day(settings: PlanSettings, inputs: CheckinInputs, day: date, tdee_kcal: Optional[float] = None) -> DayMacros:
    contexto = replace(rest_day_context(settings.tdee_mode, day), steps=inputs.steps, tdee_override_kcal=tdee_kcal)
    estimativa = _adaptive_estimate(settings, inputs)
    if estimativa is not None:  # sem ela o adaptativo cairia na estimativa inicial (TMB × fator), longe da meta real
        contexto = replace(contexto, energy_estimate=replace(estimativa, day=day))
    meta = compute_daily_target(
        inputs.subject, settings.plan_params(inputs.ffm_age_days), contexto, scale_bmr=inputs.scale_bmr_kcal
    ).macros
    return DayMacros(kcal=meta.kcal, protein_g=meta.protein_g, carb_g=meta.carb_g, fat_g=meta.fat_g)


def _day_macros(settings: PlanSettings, inputs: CheckinInputs, week_spend: Sequence[float] = ()) -> tuple[DayMacros, str]:
    """Metas de um dia sem treino; com ciclo de dias a média dos 7 dias do ciclo (um dia só mostraria alto OU baixo). Com
    `week_spend` (#696), a média dos 7 dias da semana avaliada, cada um com o seu gasto e o tipo de dia do ciclo."""
    if week_spend:
        dias = [_macros_of_day(settings, inputs, d.local_date, g) for d, g in zip(inputs.week_days, week_spend)]
        escopo = SCOPE_WEEK_AVERAGE
    elif settings.cycle_kinds is None:
        return _macros_of_day(settings, inputs, inputs.reference_day), SCOPE_REST_DAY
    else:
        dias = [_macros_of_day(settings, inputs, dia) for dia in week_days(inputs.reference_day)]
        escopo = SCOPE_CYCLE_AVERAGE

    def media(pick: Any) -> Optional[float]:
        valores = [float(pick(d)) for d in dias if pick(d) is not None]
        return sum(valores) / len(valores) if valores else None

    return (
        DayMacros(
            kcal=media(lambda d: d.kcal),
            protein_g=media(lambda d: d.protein_g),
            carb_g=media(lambda d: d.carb_g),
            fat_g=media(lambda d: d.fat_g),
        ),
        escopo,
    )


def _round_rate(value: float) -> float:
    return round(value, RATE_DECIMALS)


def _kcal_floor(strategy: Strategy, bmr_kcal: Optional[float], tdee_base: float) -> float:
    """Piso da ingestão base: o bloqueio de energia do motor, a TMB (`CUT_MIN_INTAKE_BMR_MULTIPLE`) e, no cutting, o
    teto de déficit diário (vale para toda estratégia: nenhum dia acima de `CUT_MAX_DEFICIT_SHARE`)."""
    piso = KCAL_BLOCK_MIN
    if bmr_kcal is not None:
        piso = max(piso, CUT_MIN_INTAKE_BMR_MULTIPLE * bmr_kcal)
    return max(piso, tdee_base * (1.0 - CUT_MAX_DEFICIT_SHARE))


# ---------------------------------------------------------------------------
# Ajuste de kcal -> parâmetros do plano
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Applied:
    changes: dict[str, Any]
    settings: PlanSettings
    delta_kcal: float


def _round_grams(value: float) -> float:
    return float(round(value))


def _manual_changes(
    inputs: CheckinInputs, delta: float, tdee_ref: float, bmr_kcal: Optional[float], fat_mass: Optional[float]
) -> tuple[Optional[_Applied], tuple[str, ...]]:
    """Gramas manuais: a proteína fica (sem arredondar); a diferença de kcal divide entre carboidrato e gordura na
    proporção atual (a mesma prioridade escolhida pelo usuário). `tdee_ref` é o gasto contra o qual as gramas valem:
    o de um dia sem treino se o modo soma o treino do dia, ou a MÉDIA de gasto da semana no modo fixo (as gramas fixas
    cobrem também os dias de treino). Respeita os mesmos limites de energia da estratégia."""
    settings = inputs.settings
    manual: ManualMacros = settings.manual_macros  # type: ignore[assignment]
    atual = kcal_from_macros(manual.protein_g, manual.carb_g, manual.fat_g)
    if atual is None:
        return None, (REASON_PROPOSAL_INVALID,)
    if settings.strategy == Strategy.CUTTING:
        peso = positive_number(inputs.subject.weight_kg)
        teto = tdee_ref - (daily_kcal_for_weekly_rate(peso * CUT_WEEKLY_RATE_SHARE_RANGE[0], fat_mass) or 0.0) if peso else tdee_ref
        piso = _kcal_floor(settings.strategy, bmr_kcal, tdee_ref)
    elif settings.strategy == Strategy.BULKING:
        faixa = surplus_range_for(settings.advanced)
        piso, teto = tdee_ref * (1.0 + faixa[0]), tdee_ref * (1.0 + faixa[1])
        piso = max(piso, KCAL_BLOCK_MIN)
    else:  # manutenção: o mesmo teto de ajuste do parâmetro da manutenção
        piso = max(tdee_ref + MAINT_KCAL_ADJUST_RANGE[0], _kcal_floor(settings.strategy, bmr_kcal, tdee_ref))
        teto = tdee_ref + MAINT_KCAL_ADJUST_RANGE[1]
    alvo = atual + delta
    # Só limita no sentido do movimento: quem já está fora da faixa por escolha própria não é puxado de volta.
    if delta > 0:
        alvo = min(alvo, max(teto, atual))
    else:
        alvo = max(alvo, min(piso, atual))
    alvo = min(max(alvo, KCAL_BLOCK_MIN), KCAL_BLOCK_MAX)
    efetivo = alvo - atual
    if abs(efetivo) < MIN_KCAL_STEP:
        return None, (REASON_AT_STRATEGY_LIMIT,)
    kcal_carbo = manual.carb_g * KCAL_PER_G_CARB
    kcal_gordura = manual.fat_g * KCAL_PER_G_FAT
    base = kcal_carbo + kcal_gordura
    parte_carbo = kcal_carbo / base if base > 0 else 1.0
    carbo = max(manual.carb_g + efetivo * parte_carbo / KCAL_PER_G_CARB, 0.0)
    gordura = max(manual.fat_g + efetivo * (1.0 - parte_carbo) / KCAL_PER_G_FAT, 0.0)
    novas = {
        "protein_g": manual.protein_g,
        "carb_g": _round_grams(carbo),
        "fat_g": _round_grams(gordura),
    }
    nova_kcal = kcal_from_macros(novas["protein_g"], novas["carb_g"], novas["fat_g"])
    if nova_kcal is None:
        return None, (REASON_PROPOSAL_INVALID,)
    return _Applied({CHANGE_MANUAL_TARGETS: novas}, settings, nova_kcal - atual), ()


def _balance_share_changes(
    inputs: CheckinInputs, delta: float, gasto: float, bmr_kcal: Optional[float]
) -> tuple[Optional[_Applied], tuple[str, ...]]:
    """Modo percentual (#372): o ajuste de kcal vira a fração do gasto (`delta / gasto`), acima de 0 e até o teto da
    estratégia (`balance_share_max_for`); no cutting, nunca abaixo do piso de energia (`_kcal_floor`). Só limita no
    sentido do movimento (quem já está fora por escolha própria não é puxado de volta)."""
    settings = inputs.settings
    direcao = -1.0 if settings.strategy == Strategy.CUTTING else 1.0
    atual = float(settings.calorie_balance.share)  # type: ignore[union-attr]
    teto = float(balance_share_max_for(settings.strategy) or 0.0)
    if settings.strategy == Strategy.CUTTING:
        teto = min(teto, max(1.0 - _kcal_floor(settings.strategy, bmr_kcal, gasto) / gasto, 0.0))
    atual = min(atual, teto) if teto > 0.0 else atual  # o salvo acima do teto efetivo parte do teto (proposta com efeito real)
    novo = atual + direcao * delta / gasto
    if novo > atual:
        novo = min(novo, max(teto, atual))
    novo = _round_rate(novo)
    efetivo = direcao * (novo - atual) * gasto
    if novo <= 0.0 or abs(efetivo) < MIN_KCAL_STEP:
        return None, (REASON_AT_STRATEGY_LIMIT,)
    mudanca = {CHANGE_BALANCE_SHARE: novo}
    validacao = apply_changes(settings, mudanca)
    if not validacao.ok:
        return None, (REASON_PROPOSAL_INVALID,)
    return _Applied(mudanca, validacao.settings, efetivo), ()  # type: ignore[arg-type]


def _parametric_changes(
    inputs: CheckinInputs, delta: float, tdee_base: float, bmr_kcal: Optional[float], fat_mass: Optional[float],
    mean_tdee_kcal: Optional[float] = None,
) -> tuple[Optional[_Applied], tuple[str, ...]]:
    """Sem gramas manuais: o ajuste de kcal vira o parâmetro do plano que gera a meta (ritmo do cutting, superávit do
    bulking, fração do modo percentual ou ajuste da manutenção), dentro da faixa da estratégia. No percentual a fração
    multiplica o gasto do dia: a conversão usa o gasto médio da semana (o adaptativo, no plano adaptativo)."""
    settings = inputs.settings
    if settings.calorie_balance is not None:
        return _balance_share_changes(inputs, delta, positive_number(mean_tdee_kcal) or tdee_base, bmr_kcal)
    peso = positive_number(inputs.subject.weight_kg)
    antes = kcal_target(settings.strategy_params(), tdee_base, bmr_kcal, peso, fat_mass)
    if antes.kcal is None:
        return None, (REASON_PROPOSAL_INVALID,)
    alvo = antes.kcal + delta
    if settings.strategy == Strategy.CUTTING:
        if peso is None:
            return None, (REASON_PROPOSAL_INVALID,)
        alvo = max(alvo, _kcal_floor(settings.strategy, bmr_kcal, tdee_base))
        kg_semana = weekly_kg_for_daily_kcal(tdee_base - alvo, fat_mass)
        if kg_semana is None:
            return None, (REASON_PROPOSAL_INVALID,)
        faixa = CUT_WEEKLY_RATE_SHARE_RANGE
        ritmo = _round_rate(min(max(kg_semana / peso, faixa[0]), faixa[1]))
        mudanca = {CHANGE_WEEKLY_RATE_SHARE: ritmo}
    elif settings.strategy == Strategy.BULKING:
        faixa = surplus_range_for(settings.advanced)
        superavit = _round_rate(min(max((alvo - tdee_base) / tdee_base, faixa[0]), faixa[1]))
        mudanca = {CHANGE_SURPLUS_SHARE: superavit}
    else:
        alvo = max(alvo, _kcal_floor(settings.strategy, bmr_kcal, tdee_base))
        faixa_manutencao = MAINT_KCAL_ADJUST_RANGE
        ajuste = int(round(min(max(alvo - tdee_base, faixa_manutencao[0]), faixa_manutencao[1])))
        mudanca = {CHANGE_MAINTENANCE_KCAL_ADJUST: ajuste}
    validacao = apply_changes(settings, mudanca)
    if not validacao.ok:
        return None, (REASON_PROPOSAL_INVALID,)
    depois = kcal_target(validacao.settings.strategy_params(), tdee_base, bmr_kcal, peso, fat_mass)  # type: ignore[union-attr]
    if depois.kcal is None:
        return None, (REASON_PROPOSAL_INVALID,)
    efetivo = depois.kcal - antes.kcal
    if abs(efetivo) < MIN_KCAL_STEP:
        return None, (REASON_AT_STRATEGY_LIMIT,)
    return _Applied(mudanca, validacao.settings, efetivo), ()  # type: ignore[arg-type]


def _propose(
    inputs: CheckinInputs, delta: float, mean_tdee_kcal: Optional[float] = None
) -> tuple[Optional[CheckinProposal], tuple[str, ...]]:
    """Transforma o ajuste de kcal/dia em metas novas e confere os pisos. `(None, motivos)` = não propõe.

    Com `_week_spend` (#696), o parâmetro sai do gasto médio da semana e o efeito (`delta_kcal`) é a média das metas dia
    a dia, com os pisos e o ciclo de cada dia: dia no piso não se move, então o efeito pode ser menor que o pedido."""
    settings, subject = inputs.settings, inputs.subject
    bmr_kcal = positive_number(bmr_mod.bmr(subject, settings.bmr_formula, inputs.ffm_age_days).kcal)
    base = _base_tdee(settings, inputs, bmr_kcal)
    tdee_base = base.kcal
    if settings.is_adaptive:  # o gasto do plano adaptativo é o do estimador (gravado nas metas), não a estimativa inicial
        estimativa = _adaptive_estimate(settings, inputs)
        gasto = None if estimativa is None else positive_number(estimativa.estimated_kcal)
        tdee_base = gasto or positive_number(mean_tdee_kcal) or tdee_base
        mean_tdee_kcal = tdee_base  # o percentual converte o passo no MESMO gasto das metas antes/depois
    fat_mass = resolved_fat_mass_kg(subject)
    gastos_semana = _week_spend(settings, inputs)
    if tdee_base is None:
        # #591: NEAT sem passos não inventa gasto: devolve a limitação do dono do gasto.
        return None, (ee.LIMIT_NEAT_STEPS_MISSING,) if ee.LIMIT_NEAT_STEPS_MISSING in base.limitations else (REASON_PROPOSAL_INVALID,)
    if settings.manual_macros is not None:
        tdee_ref = tdee_base if settings.manual_adds_training else (positive_number(mean_tdee_kcal) or tdee_base)
        aplicado, motivos = _manual_changes(inputs, delta, tdee_ref, bmr_kcal, fat_mass)
    elif gastos_semana:
        media = sum(gastos_semana) / len(gastos_semana)
        aplicado, motivos = _parametric_changes(inputs, delta, media, bmr_kcal, fat_mass, media)
    else:
        aplicado, motivos = _parametric_changes(inputs, delta, tdee_base, bmr_kcal, fat_mass, mean_tdee_kcal)
    if aplicado is None:
        return None, motivos
    novo = aplicado.settings
    if settings.manual_macros is not None:
        validacao = apply_changes(settings, aplicado.changes)
        if not validacao.ok or validacao.settings is None:
            return None, (REASON_PROPOSAL_INVALID,)
        novo = validacao.settings
        referencia = kcal_target(settings.strategy_params(), tdee_base, bmr_kcal, subject.weight_kg, fat_mass).kcal
        checagem = check_plan_manual_targets(novo, subject, referencia, bmr_kcal)
        if manual_save_errors(checagem, subject) or (checagem is not None and checagem.status == RangeStatus.BLOCKED):
            return None, (REASON_BLOCKED_BY_MANUAL,)
    erros_ciclo, _ = check_cycle_floors(novo, subject, inputs.scale_bmr_kcal, inputs.ffm_age_days)
    if erros_ciclo:
        return None, (REASON_BLOCKED_BY_CYCLE,)
    antes, escopo = _day_macros(settings, inputs, gastos_semana)
    depois, _ = _day_macros(novo, inputs, gastos_semana)
    if depois.kcal is None or antes.kcal is None:
        return None, (REASON_PROPOSAL_INVALID,)
    if gastos_semana and abs(depois.kcal - antes.kcal) < MIN_KCAL_STEP:
        return None, (REASON_ADJUSTMENT_BELOW_MIN,)
    return (
        CheckinProposal(
            before=antes, after=depois, delta_kcal=depois.kcal - antes.kcal, changes=aplicado.changes, scope=escopo
        ),
        (),
    )


# ---------------------------------------------------------------------------
# Veredito
# ---------------------------------------------------------------------------


def _adaptive(days: Sequence[CheckinDay], fat_mass: Optional[float]) -> AdaptiveTdee:
    return observed_tdee(
        [None if dia.intake is None else dia.intake.kcal for dia in days],
        _series(days, lambda dia: dia.weight_kg),
        fat_mass,
    )


def _goal_reasons(inputs: CheckinInputs, weight_week: BodyTrend, bf_recent: list[float]) -> tuple[str, ...]:
    """Alvo atingido (mesma regra do `plan.goal_summary`): peso-alvo pela média das pesagens da semana e %G de parada
    (do plano ou o default do motor) pela média das leituras recentes. Exige `MIN_READINGS_FOR_GOAL` leituras."""
    settings = inputs.settings
    if settings.strategy == Strategy.MAINTENANCE:
        return ()
    motivos: list[str] = []
    semana = [dia.weight_kg for dia in inputs.week_days if dia.weight_kg is not None]
    if settings.goal_weight_kg is not None and len(semana) >= MIN_READINGS_FOR_GOAL:
        media = float(_mean([float(v) for v in semana]))  # type: ignore[arg-type]
        alvo = float(settings.goal_weight_kg)
        passou = media <= alvo + PROJECTION_WEIGHT_TOLERANCE_KG if settings.strategy == Strategy.CUTTING else media >= alvo - PROJECTION_WEIGHT_TOLERANCE_KG
        if passou:
            motivos.append(REASON_GOAL_WEIGHT_REACHED)
    parada, _ = resolve_stop_body_fat(settings.strategy, inputs.subject.sex, settings.goal_body_fat_percent)
    if parada is not None and len(bf_recent) >= MIN_READINGS_FOR_GOAL:
        if should_stop(settings.strategy, _mean(bf_recent), parada):
            motivos.append(REASON_GOAL_BODY_FAT_REACHED)
    return tuple(motivos)


def _summary(
    inputs: CheckinInputs,
    weight: BodyTrend,
    lean: BodyTrend,
    fat: BodyTrend,
    fat_mass: Optional[float],
) -> tuple[WeekSummary, int, list[str]]:
    semana = inputs.week_days
    sob_plano = semana  # #541: todos os dias, cada um contra a meta e o gasto gravados do plano daquele dia
    metas = [dia.target for dia in sob_plano]
    ingestoes = [dia.intake for dia in sob_plano]
    aderencia = weekly_adherence(metas, ingestoes)
    completos = [dia for dia in sob_plano if dia.target is not None and dia.target.computable and dia.intake is not None]
    com_meta = [dia for dia in sob_plano if dia.target is not None and dia.target.computable]
    pares = [(float(dia.target.kcal), float(dia.tdee_kcal)) for dia in com_meta if dia.target.kcal is not None and positive_number(dia.tdee_kcal) is not None]  # type: ignore[union-attr, arg-type]
    media_meta = _mean([a for a, _ in pares])
    media_gasto = _mean([b for _, b in pares])
    saldo = None if media_meta is None or media_gasto is None else media_meta - media_gasto
    peso_semana = _mean([float(d.weight_kg) for d in semana if d.weight_kg is not None])  # type: ignore[arg-type]
    peso_anterior = _mean([float(d.weight_kg) for d in inputs.days[-2 * DAYS_PER_WEEK : -DAYS_PER_WEEK] if d.weight_kg is not None])  # type: ignore[arg-type]
    esperado = weekly_kg_for_daily_kcal(saldo, fat_mass) if saldo is not None else None
    banda = None
    if media_gasto is not None:
        banda = weekly_kg_for_daily_kcal(MAINT_TOLERANCE_SHARE * media_gasto, fat_mass)
    mudanca_peso = weight.weekly_change
    referencia = weight.mean
    parte = None if mudanca_peso is None or not referencia else mudanca_peso / referencia
    gordura = [float(d.body_fat_percent) for d in inputs.days[-WEIGHT_WINDOW_DAYS:] if d.body_fat_percent is not None]  # type: ignore[arg-type]
    musculos = [float(d.muscle_mass_kg) for d in inputs.days[-WEIGHT_WINDOW_DAYS:] if d.muscle_mass_kg is not None]  # type: ignore[arg-type]
    observado = _adaptive(inputs.days, fat_mass)
    resumo = WeekSummary(
        complete_days=len(completos),
        days_with_target=len(com_meta),
        mean_intake_kcal=_mean([float(d.intake.kcal) for d in completos]),  # type: ignore[union-attr]
        mean_target_kcal=media_meta,
        mean_tdee_kcal=media_gasto,
        planned_balance_kcal=saldo,
        kcal_share=aderencia.kcal_share,
        protein_share=aderencia.protein_share,
        adherence_valid=aderencia.valid_week,
        kcal_within_tolerance=aderencia.kcal_within_tolerance,
        weight_week_mean_kg=peso_semana,
        weight_previous_week_mean_kg=peso_anterior,
        weight_weekly_change_kg=mudanca_peso,
        weight_weekly_change_share=parte,
        expected_weekly_change_kg=esperado,
        maintenance_band_kg=banda,
        body_fat_percent=_mean(gordura),
        muscle_mass_kg=_mean(musculos),
        weight_trend=weight,
        lean_trend=lean,
        fat_trend=fat,
        observed_tdee=observado.to_dict(),
        deficits=wbal_mod.week_deficits(
            wbal_mod.configured_weekly_rate(inputs.settings.strategy_params()), inputs.subject.weight_kg, fat_mass,
            [(b, a) for a, b in pares],
            [(float(d.tdee_kcal), float(d.intake.kcal)) for d in completos if positive_number(d.tdee_kcal) is not None and d.intake.kcal is not None],  # type: ignore[arg-type, union-attr]
            MIN_COMPLETE_DAYS,
        ),
    )
    return resumo, len(completos), gordura


def _missing(inputs: CheckinInputs, resumo: WeekSummary, weight: BodyTrend, fat_mass: Optional[float]) -> tuple[str, ...]:
    faltas: list[str] = []
    if resumo.days_with_target == 0:
        faltas.append(MISSING_NO_TARGETS)
    elif resumo.complete_days < MIN_COMPLETE_DAYS:
        faltas.append(MISSING_FEW_COMPLETE_DAYS)

    na_semana = sum(1 for dia in inputs.week_days if dia.weight_kg is not None)
    if weight.readings < MIN_WEIGHT_READINGS_FOR_TREND:
        faltas.append(MISSING_FEW_WEIGHINGS)
    elif na_semana < MIN_WEIGHT_READINGS_IN_WEEK:
        faltas.append(MISSING_NO_WEIGHING_IN_WEEK)
    elif weight.weekly_change is None or (weight.span_days is not None and weight.span_days < MIN_WEIGHT_SPAN_DAYS):
        faltas.append(MISSING_WEIGHT_SPAN_SHORT)
    if fat_mass is None:
        faltas.append(MISSING_FAT_MASS)
    return tuple(faltas)


def _weight_rate_margin(series: Sequence[Optional[float]], weekly_change_kg: float) -> Optional[float]:
    """#696: margem de 95% (kg/semana) da inclinação do peso, a mesma conta do quadro "Gasto estimado × balança"; None =
    pesagens de menos para medi-la."""
    erro = weight_slope_standard_error(series, weekly_change_kg / DAYS_PER_WEEK)
    return None if erro is None else CHECK_MARGIN_Z * erro * DAYS_PER_WEEK


def evaluate_week(inputs: CheckinInputs) -> CheckinResult:
    """Avalia a semana fechada e devolve o veredito, o que faltou, os motivos e, quando há o que mudar, a proposta."""
    janela_peso = inputs.days[-WEIGHT_WINDOW_DAYS:]
    peso = body_trend(_series(janela_peso, lambda d: d.weight_kg))
    magra = body_trend(_lean_series(inputs.days))
    gorda = body_trend(_fat_series(inputs.days))
    peso_longo = body_trend(_series(inputs.days, lambda d: d.weight_kg))
    massa_gorda = resolved_fat_mass_kg(inputs.subject)
    resumo, _, gordura_recente = _summary(inputs, peso, magra, gorda, massa_gorda)

    # Alvo atingido não depende do diário: vale mesmo com a semana inconclusiva.
    atingido = _goal_reasons(inputs, peso, gordura_recente)
    if atingido:
        return CheckinResult(CheckinVerdict.GOAL_REACHED, resumo, reasons=atingido)

    faltas = _missing(inputs, resumo, peso, massa_gorda)
    if inputs.settings.is_adaptive and inputs.adaptive is not None:
        if faltas:
            return CheckinResult(CheckinVerdict.INCONCLUSIVE, resumo, missing=faltas)
        peso_ref = positive_number(peso.mean) or positive_number(inputs.subject.weight_kg)
        return _adaptive_review(inputs, resumo, peso_ref, massa_gorda, _bia_reason(inputs.settings.strategy, magra, gorda, peso_longo))
    if faltas or resumo.expected_weekly_change_kg is None or peso.weekly_change is None:
        return CheckinResult(CheckinVerdict.INCONCLUSIVE, resumo, missing=faltas or (MISSING_SUBJECT,))

    estrategia = inputs.settings.strategy
    real = float(peso.weekly_change)
    esperado = float(resumo.expected_weekly_change_kg)
    ruido = RATE_NOISE_FLOOR_SHARE * float(peso.mean or 0.0)
    folga = max(ON_TRACK_TOLERANCE_SHARE * abs(esperado), ruido)

    motivos: list[str] = []
    corrige = False
    # #541: troca de estratégia na semana. O veredito compara o observado com o esperado da MISTURA dos dias (direção pelo
    # sinal do esperado se o vigente é manutenção); a proposta, que só ajusta o parâmetro da estratégia vigente, fica de fora.
    mista = inputs.strategy_changed_in_week
    if mista:
        motivos.append(REASON_STRATEGY_CHANGED_IN_WEEK)
    if estrategia == Strategy.MAINTENANCE and not mista:
        # Manutenção: a banda de peso decide; fora dela o ajuste (`maintenance_kcal_adjust`) traz o peso de volta ao centro
        # (variação zero), com os mesmos passo máximo, pisos e tetos. Dentro da banda o motor mantém.
        banda = max(float(resumo.maintenance_band_kg or 0.0), ruido)
        if real > banda:
            veredito = CheckinVerdict.ABOVE_BAND
        elif real < -banda:
            veredito = CheckinVerdict.BELOW_BAND
        else:
            veredito = CheckinVerdict.ON_TRACK
        desvio = real
        correcao = daily_kcal_for_weekly_rate(real, massa_gorda)
        ajuste = 0.0 if veredito == CheckinVerdict.ON_TRACK or correcao is None else -CORRECTION_FRACTION * correcao
    else:
        if estrategia == Strategy.MAINTENANCE:
            direcao = -1.0 if esperado < 0 else 1.0
        else:
            direcao = -1.0 if estrategia == Strategy.CUTTING else 1.0
        diferenca = direcao * (real - esperado)  # > 0: andou além do esperado; < 0: ficou aquém
        desvio = diferenca
        if diferenca < -folga:
            veredito = CheckinVerdict.SLOW
        elif diferenca > folga:
            veredito = CheckinVerdict.FAST
        else:
            veredito = CheckinVerdict.ON_TRACK
        # Quanto comer a mais (+) ou a menos (-) por dia para corrigir a diferença, na densidade da massa gorda atual.
        correcao = daily_kcal_for_weekly_rate(real - esperado, massa_gorda)
        ajuste = 0.0 if veredito == CheckinVerdict.ON_TRACK or correcao is None else -CORRECTION_FRACTION * correcao

        if not mista:
            bia = _bia_reason(estrategia, magra, gorda, peso_longo)
            if bia is not None:
                motivos.append(bia)
                corrige = True
            if not corrige and (magra.readings or gorda.readings) and not (magra.valid_for_bia or gorda.valid_for_bia):
                motivos.append(REASON_BIA_SHORT_TREND)

    # #696: só no plano por passos; margem não calculável conta como dentro dela. `veredito` segue o do ritmo medido (a
    # proteção da bioimpedância decide por ele); o que sai é INCONCLUSIVO.
    na_margem = False
    if inputs.settings.is_neat and veredito != CheckinVerdict.ON_TRACK:
        margem = _weight_rate_margin(_series(janela_peso, lambda d: d.weight_kg), real)
        na_margem = margem is None or abs(desvio) <= margem
    def resultado(proposta: Optional[CheckinProposal] = None) -> CheckinResult:
        # Sem proposta, a margem é o primeiro motivo; o texto dela diz "metas mantidas", por isso o alívio fica sem ele.
        lista = [REASON_WITHIN_WEIGHT_MARGIN, *motivos] if na_margem and proposta is None else motivos
        saida = CheckinVerdict.INCONCLUSIVE if na_margem else veredito
        return CheckinResult(saida, resumo, reasons=tuple(dict.fromkeys(lista)), proposal=proposta)

    if mista or (na_margem and not corrige):
        return resultado()

    if inputs.settings.is_adaptive:
        # Sem o estado do estimador (`inputs.adaptive`) não há ritmo real confiável: só informa, sem proposta.
        motivos.append(REASON_ADAPTIVE_INFORMATIVE)
        return resultado()
    # Modo percentual (#372, L93d): a proposta muda a fração (`CHANGE_BALANCE_SHARE`) pelo mesmo caminho abaixo.

    teto_passo = MAX_KCAL_STEP_SHARE * float(resumo.mean_tdee_kcal or 0.0)
    if corrige:
        ajuste = _bia_adjust(estrategia, veredito, 0.0 if na_margem else ajuste, teto_passo)
        if veredito == CheckinVerdict.SLOW:
            motivos.append(REASON_BIA_HOLD)

    # D9: baixa aderência não vira corte. Só ajusta com a aderência calórica válida e dentro da tolerância. Única exceção
    # (com motivo): a correção da bioimpedância que ALIVIA o déficit/superávit quando o desvio da ingestão é justamente
    # a causa (cutting: comeu ABAIXO da meta e perdeu massa magra; bulking: comeu ACIMA e ganhou gordura): aliviar não
    # depende de a pessoa ter seguido o plano, e o contrário (comeu acima e perdeu massa magra) segue travado.
    parte = resumo.kcal_share
    causa_na_ingestao = (
        corrige
        and veredito != CheckinVerdict.SLOW
        and resumo.adherence_valid
        and parte is not None
        and ((estrategia == Strategy.CUTTING and parte < 1.0) or (estrategia == Strategy.BULKING and parte > 1.0))
    )
    aderencia_ok = resumo.adherence_valid and resumo.kcal_within_tolerance is True
    if ajuste != 0.0 and not aderencia_ok and not causa_na_ingestao:
        motivos.append(REASON_ADHERENCE_OFF)
        ajuste = 0.0

    ajuste = max(-teto_passo, min(teto_passo, ajuste))
    if abs(ajuste) < MIN_KCAL_STEP:
        if veredito != CheckinVerdict.ON_TRACK and not {REASON_ADHERENCE_OFF, REASON_BIA_HOLD} & set(motivos):
            motivos.append(REASON_ADJUSTMENT_BELOW_MIN)
        return resultado()

    proposta, bloqueios = _propose(inputs, ajuste, resumo.mean_tdee_kcal)
    motivos.extend(bloqueios)
    return resultado(proposta)


def _bia_reason(strategy: Strategy, lean: BodyTrend, fat: BodyTrend, weight_long: BodyTrend) -> Optional[str]:
    """D10: a bioimpedância só corrige com tendência de 2+ semanas (uma semana isolada é ignorada). Cutting: perda de
    massa magra ≥ `LEAN_LOSS_LIMIT_SHARE_PER_WEEK`; bulking: ganho de gordura acima do limite. None = nada a corrigir."""
    if strategy == Strategy.CUTTING:
        if lean.valid_for_bia and (lean.weekly_change or 0.0) <= -LEAN_LOSS_LIMIT_SHARE_PER_WEEK * float(lean.mean or 0.0):
            return REASON_LEAN_LOSS
    elif strategy == Strategy.BULKING and fat.valid_for_bia and weight_long.valid_for_bia:
        if fat_gain_exceeds_limit(float(fat.weekly_change or 0.0), float(weight_long.weekly_change or 0.0)):
            return REASON_FAT_GAIN
    return None


def _bia_adjust(strategy: Strategy, verdict: CheckinVerdict, adjust: float, max_step: float) -> float:
    """Com correção da bioimpedância o ajuste nunca aumenta o déficit/superávit: lento só segura (0); senão alivia ao
    menos `BIA_CORRECTION_FRACTION` do passo máximo."""
    if verdict == CheckinVerdict.SLOW:
        return 0.0
    passo_bia = BIA_CORRECTION_FRACTION * max_step
    return max(adjust, passo_bia) if strategy == Strategy.CUTTING else min(adjust, -passo_bia)


def _adaptive_target(settings: PlanSettings, weight_kg: float, noise_kg: float) -> tuple[float, float]:
    """Centro e meia-largura (kg/semana, em módulo, no sentido do objetivo) da faixa que julga o ritmo REAL do plano
    adaptativo: o ritmo configurado ± `ON_TRACK_TOLERANCE_SHARE` (cutting por ritmo); a faixa de acompanhamento
    `CUT_TRACKING_WEEKLY_RATE_SHARE_RANGE` (cutting percentual); a faixa de ganho do bulking por nível. Nunca mais
    estreita que o ruído de balança."""
    if settings.strategy == Strategy.CUTTING and settings.calorie_balance is None:
        ritmo = float(weekly_rate_share_for(settings.strategy_params()) or 0.0) * weight_kg
        return ritmo, max(ON_TRACK_TOLERANCE_SHARE * ritmo, noise_kg)
    if settings.strategy == Strategy.CUTTING:
        faixa = CUT_TRACKING_WEEKLY_RATE_SHARE_RANGE
    else:
        faixa = weekly_rate_share_range_for(settings.strategy, settings.advanced) or (0.0, 0.0)
    return (faixa[0] + faixa[1]) / 2.0 * weight_kg, max((faixa[1] - faixa[0]) / 2.0 * weight_kg, noise_kg)


def _adaptive_review(
    inputs: CheckinInputs, resumo: WeekSummary, weight_kg: Optional[float], fat_mass: Optional[float], bia: Optional[str]
) -> CheckinResult:
    """Revisão do plano adaptativo (#385 L93d): o ritmo real é a inclinação do estimador (não a meta menos o gasto
    gravado, que no adaptativo é a própria estimativa); fora da faixa do objetivo, propõe UM passo do parâmetro do
    balanço só depois das travas (qualidade, fase, evento, aderência, 2 semanas seguidas na mesma direção). Com a
    bioimpedância acusando perda de massa magra (cutting) ou ganho de gordura (bulking), `bia`, vale a regra do caminho
    comum (`_bia_adjust`): lento só segura; senão alivia, sem esperar a 2ª semana (a tendência da BIA já tem 2+)."""
    semana: AdaptiveWeek = inputs.adaptive  # type: ignore[assignment]
    settings = inputs.settings
    if semana.weekly_rate_kg is None or weight_kg is None:
        return CheckinResult(CheckinVerdict.INCONCLUSIVE, resumo, missing=(MISSING_ADAPTIVE_RATE,))
    real = float(semana.weekly_rate_kg)
    ruido = RATE_NOISE_FLOOR_SHARE * weight_kg
    if settings.strategy == Strategy.MAINTENANCE:
        direcao, centro = 1.0, 0.0
        folga = max(float(resumo.maintenance_band_kg or 0.0), ruido)
        if real > folga:
            veredito = CheckinVerdict.ABOVE_BAND
        elif real < -folga:
            veredito = CheckinVerdict.BELOW_BAND
        else:
            veredito = CheckinVerdict.ON_TRACK
    else:
        direcao = -1.0 if settings.strategy == Strategy.CUTTING else 1.0
        centro, folga = _adaptive_target(settings, weight_kg, ruido)
        avanco = direcao * real
        if avanco < centro - folga:
            veredito = CheckinVerdict.SLOW
        elif avanco > centro + folga:
            veredito = CheckinVerdict.FAST
        else:
            veredito = CheckinVerdict.ON_TRACK
    resumo = replace(
        resumo, weight_weekly_change_kg=real, weight_weekly_change_share=real / weight_kg,
        expected_weekly_change_kg=direcao * centro,
    )
    if veredito == CheckinVerdict.ON_TRACK and bia is None:
        return CheckinResult(veredito, resumo)
    motivos_bia: tuple[str, ...] = () if bia is None else (bia,)
    if bia is not None and veredito == CheckinVerdict.SLOW:
        return CheckinResult(veredito, resumo, reasons=(bia, REASON_BIA_HOLD))
    motivo: Optional[str] = None
    if semana.quality < ADAPTIVE_REVIEW_MIN_QUALITY:
        motivo = REASON_ADAPTIVE_LOW_QUALITY
    elif semana.phase_in_week:
        motivo = REASON_ADAPTIVE_PHASE_WEEK
    elif semana.plan_event_in_week:
        motivo = REASON_ADAPTIVE_PLAN_EVENT_WEEK
    elif not (resumo.adherence_valid and resumo.kcal_within_tolerance is True):
        motivo = REASON_ADHERENCE_OFF  # D9: baixa aderência não vira corte
    elif bia is None:
        anterior = inputs.previous
        # A semana anterior só conta se ELA ficou "aguardando confirmação" na mesma direção: a semana que propõe (e as
        # travadas) não carregam esse motivo, então a contagem recomeça e o mesmo desvio nunca gera duas propostas seguidas.
        confirmada = (
            anterior is not None
            and anterior.verdict == veredito.value
            and REASON_ADAPTIVE_AWAITING_CONFIRMATION in anterior.reasons
        )
        if not confirmada:
            motivo = REASON_ADAPTIVE_AWAITING_CONFIRMATION
    if motivo is not None:
        return CheckinResult(veredito, resumo, reasons=(*motivos_bia, motivo))
    # UM passo no sentido da correção, entre `MIN_KCAL_STEP` e `MAX_KCAL_STEP_SHARE` do gasto (abaixo do limiar de evento).
    teto_passo = max(MAX_KCAL_STEP_SHARE * float(resumo.mean_tdee_kcal or 0.0), MIN_KCAL_STEP)
    ajuste = 0.0
    if veredito != CheckinVerdict.ON_TRACK:
        correcao = daily_kcal_for_weekly_rate(real - direcao * centro, fat_mass)
        if correcao is None:
            return CheckinResult(veredito, resumo, reasons=(*motivos_bia, REASON_PROPOSAL_INVALID))
        passo = min(max(CORRECTION_FRACTION * abs(correcao), MIN_KCAL_STEP), teto_passo)
        ajuste = -passo if correcao > 0 else passo
    if bia is not None:
        ajuste = max(-teto_passo, min(teto_passo, _bia_adjust(settings.strategy, veredito, ajuste, teto_passo)))
    proposta, bloqueios = _propose(inputs, ajuste, resumo.mean_tdee_kcal)
    return CheckinResult(veredito, resumo, reasons=(*motivos_bia, *bloqueios), proposal=proposta)


def fat_gain_exceeds_limit(fat_gain_kg_week: float, weight_gain_kg_week: float) -> bool:
    """Ganho de gordura acima do limite: mais que o piso de ruído E mais que `BULK_FAT_SHARE_OF_GAIN_LIMIT` do ganho de peso."""
    return (
        weight_gain_kg_week > 0
        and fat_gain_kg_week >= BULK_FAT_GAIN_NOISE_FLOOR_KG_PER_WEEK
        and fat_gain_kg_week > BULK_FAT_SHARE_OF_GAIN_LIMIT * weight_gain_kg_week
    )


# ---------------------------------------------------------------------------
# Calendário do check-in (D8) e validade (D7)
# ---------------------------------------------------------------------------


def checkin_weekday_is_valid(value: Any) -> bool:
    return (
        isinstance(value, int)
        and not isinstance(value, bool)
        and CHECKIN_WEEKDAY_RANGE[0] <= value <= CHECKIN_WEEKDAY_RANGE[1]
    )


def due_day(today: date, weekday: int = DEFAULT_CHECKIN_WEEKDAY) -> date:
    """O dia do check-in mais recente que não passa de `today` (hoje, se hoje é o dia escolhido)."""
    return today - timedelta(days=(today.weekday() - weekday) % DAYS_PER_WEEK)


def trailing_week_dates(due: date) -> tuple[date, ...]:
    """Os 7 dias que terminam na véspera de `due` (mapa de calor, #669): não é a semana segunda a domingo quando o
    check-in é em outro dia."""
    return tuple(due - timedelta(days=DAYS_PER_WEEK - i) for i in range(DAYS_PER_WEEK))


def closed_week_start(due: date) -> date:
    """Segunda-feira da semana FECHADA que o check-in de `due` avalia: a semana anterior à semana de `due`."""
    return due - timedelta(days=due.weekday() + DAYS_PER_WEEK)


def previous_week_start(week_start: date) -> date:
    """Segunda-feira da semana imediatamente anterior a `week_start`."""
    return week_start - timedelta(days=DAYS_PER_WEEK)


def week_end(week_start: date) -> date:
    """Domingo da semana que começa em `week_start`."""
    return week_start + timedelta(days=DAYS_PER_WEEK - 1)


def window_dates(week_start: date) -> tuple[date, ...]:
    """Os `BODY_WINDOW_DAYS` dias que terminam no domingo da semana avaliada."""
    fim = week_end(week_start)
    return tuple(fim - timedelta(days=BODY_WINDOW_DAYS - 1 - i) for i in range(BODY_WINDOW_DAYS))


def proposal_expires_on(created_on: date) -> date:
    """Último dia (inclusive) em que a proposta criada em `created_on` ainda pode ser aceita."""
    return created_on + timedelta(days=PROPOSAL_VALIDITY_DAYS)


def proposal_expires_at(created_on: date) -> datetime:
    """Fim do último dia de validade (só informativo: a expiração é decidida pela data civil, `is_proposal_expired`)."""
    return datetime.combine(proposal_expires_on(created_on), EXPIRY_TIME_OF_DAY)


def should_reuse_latest(latest_week_start: Optional[date], week_start: date) -> bool:
    """Já existe check-in de semana igual ou MAIS NOVA que a que o calendário pede: devolve-o em vez de gerar outro.
    Trocar o dia do check-in nunca faz o app voltar a uma semana mais antiga (nem repete a semana já avaliada)."""
    return latest_week_start is not None and latest_week_start >= week_start


def is_proposal_expired(created_on: date, today: date) -> bool:
    return today > proposal_expires_on(created_on)


def is_card_visible(status: CheckinStatus, generated_on: date, today: date) -> bool:
    """O card do check-in aparece enquanto há o que responder (proposta não expirada) ou, para o check-in sem mudança
    de metas, durante a mesma validade de `PROPOSAL_VALIDITY_DAYS` dias. Aceito, recusado e expirado não aparecem."""
    if status == CheckinStatus.PROPOSED:
        return not is_proposal_expired(generated_on, today)
    if status == CheckinStatus.INFORMATIVE:
        return not is_proposal_expired(generated_on, today)
    return False


__all__ = [
    "HISTORY_LIMIT_DEFAULT",
    "HISTORY_LIMIT_MAX",
    "NONE_NO_PLAN",
    "NONE_PLAN_AFTER_WEEK",
    "is_card_visible",
    "proposal_expires_at",
    "should_reuse_latest",
    "BODY_WINDOW_DAYS",
    "CHANGE_BALANCE_SHARE",
    "CHANGE_MAINTENANCE_KCAL_ADJUST",
    "AdaptiveWeek",
    "PreviousCheckin",
    "adaptive_week",
    "CHANGE_MANUAL_TARGETS",
    "CHANGE_SURPLUS_SHARE",
    "CHANGE_WEEKLY_RATE_SHARE",
    "CheckinDay",
    "CheckinInputs",
    "CheckinProposal",
    "CheckinResult",
    "CheckinStatus",
    "CheckinVerdict",
    "DEFAULT_CHECKIN_WEEKDAY",
    "MIN_COMPLETE_DAYS",
    "PROPOSAL_VALIDITY_DAYS",
    "apply_changes",
    "checkin_weekday_is_valid",
    "closed_week_start",
    "due_day",
    "evaluate_week",
    "is_proposal_expired",
    "proposal_expires_on",
    "window_dates",
]
