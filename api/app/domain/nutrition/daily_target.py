"""Orquestrador puro da meta diária: TMB -> kcal do treino -> TDEE -> alvo
calórico -> macros -> ciclo de carbo / fase.

Dono único (mapa `docs/motores/FONTES_DA_VERDADE.md` §3.7). Plano:
`docs/nutricao/PLANO_NUTRICAO_2026-10-14.md` §7 (E2: a api-core materializa
chamando SÓ `compute_daily_target`; a meta de um dia passado fica congelada).

`ENGINE_VERSION` nasce aqui e é reexportada pelo pacote: cada meta/refeição
materializada grava a versão com que foi calculada (E4).

Fases: `DIET_BREAK` e `REFEED` levam o alvo calórico à manutenção (mesma
proteína e gordura do plano; o carbo absorve a diferença). Ciclo de carbo (N2, D5): com
`PlanParams.cycle_kinds` (os 7 tipos de dia que o usuário escolheu) o dia recebe o
multiplicador do seu tipo sobre a BASE do plano (a meta sem o treino do dia), então a
soma semanal do que o ciclo move é zero sem conhecer os outros dias
(`carb_cycling.apply_cycle_over_base`). Prioridade de macros e gramas manuais (N2) também
vêm do `PlanParams`; o padrão é o comportamento anterior.

Materialização (Lote L2b, mapa §47):
- `TARGET_FREEZE_LAG_DAYS` / `is_target_frozen`: a meta de um dia CONGELA
  quando `hoje >= dia + TARGET_FREEZE_LAG_DAYS` (hoje = dia civil no fuso do
  usuário, `time_windows.user_today`). O valor 2 vem do sync do Intervals.icu,
  que preenche a kcal do treino na madrugada do dia SEGUINTE (cron 05:45 BRT,
  `intervals_sync.py`): ontem ainda pode receber a kcal observada e precisa ser
  recalculável; anteontem já não muda mais.
- `day_context_for`: o contexto do dia a partir das sessões CONCLUÍDAS. Até
  hoje, treino e kcal/duração vêm das sessões (`activities.calories_kcal`,
  qualquer que seja a proveniência; dono da proveniência:
  `domain/calories_source.py`). Dia futuro: treino desconhecido
  (`LIMIT_TRAINING_UNKNOWN_FUTURE_DAY`). Treinos planejados pela atribuição de
  Modelo e o ciclo de carbo entram no L8.
- `missing_subject_data`: quais limitações são DADO DO SUJEITO faltando
  (altura, sexo, peso, nascimento, nível de atividade, %G/MLG) quando a meta
  não é calculável; o preview responde 422 com elas.
- Janelas (`TargetWindow`): `publication_window` (de hoje até o maior entre o
  fim da semana e a última meta já materializada: nenhuma meta futura não
  congelada fica com o plano antigo), `recompute_window` (a partir de
  `first_recomputable_day`, o mesmo critério de `is_target_frozen`) e
  `week_window`. Meta EXISTENTE é atualizada em qualquer dia não congelado da
  janela; dia SEM meta só é criado até `create_until`.
  `TARGET_RECOMPUTE_MAX_DAYS` limita só a CRIAÇÃO pedida no recálculo
  (`range_within_cap`), nunca a atualização de metas já existentes.
  `days_to_materialize` aplica as duas regras (congelamento e criação).

Diário (Lote L4, mapa §52; risco R8 do plano): o L2b só materializa quando
alguém publica, recalcula ou abre o plano, e dia congelado nunca é escrito —
um dia podia congelar sem meta. O diário decide por dia (`diary_target_action`):
- dia NÃO congelado: materializa/atualiza pelo fluxo normal (`MATERIALIZE`),
  criando só até o fim da semana atual (`diary_window`); além dela, sem meta,
  não cria (`SKIP`, `target_future_beyond_week`);
- dia congelado COM meta: só lê (`READ`) — o congelamento não muda;
- dia congelado SEM meta: calcula com os dados disponíveis e grava UMA vez
  (`BACKFILL`), marcado com `target_backfilled` nas limitações e
  `materialization` nas entradas (`backfill_marker`). Depois disso é uma meta
  congelada como as outras. Sem job agendado: a visita ao diário (hoje e
  ontem ainda recalculáveis) mantém as metas em dia.

Módulo PURO: sem banco, sem FastAPI, sem I/O, sem relógio (o "hoje" é argumento).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, timedelta
from enum import Enum
from typing import Any, Final, Iterable, Optional, Sequence

from . import bmr as bmr_mod
from . import carb_cycling
from . import energy_density
from . import energy_expenditure as ee
from . import adaptive_energy
from . import macros as macros_mod
from . import manual_targets
from . import neat as neat_mod
from . import strength_energy
from . import strategy as strategy_mod
from .activity_energy import ActivityCorrection
from .anthropometrics import ActivityLevel, Subject, positive_number
from .body_composition import resolved_fat_mass_kg, resolved_ffm_kg
from .phases import MAINTENANCE_KCAL_PHASES, PhaseKind
from .weekly_budget import week_days

# v2: gordura = fração efetiva das kcal FINAIS do dia (fixed_protein respeita a fração; ciclo preserva o %).
# v3 (ADR 0008): o gasto do explícito e do automático sincronizado desconta o repouso da janela do treino
# (`activity_energy.net_of_resting_kcal`) e soma TODA atividade do Intervals sem vínculo (deduplicada e com teto pelo
# dono). A troca de versão faz `nutrition_targets_service._unchanged` regravar as metas NÃO congeladas (D-1, hoje e
# futuras); congeladas ficam como estão.
# v4 (ADR 0009): a proteína do corte passa a g/kg de PESO TOTAL (antes massa livre de gordura), faixa 1,8 a 2,7, padrão 2,6.
ENGINE_VERSION: Final[str] = "nutrition-v9"  # v9: teto diário de déficit 20% e de superávit do bulking na meta FINAL; ciclo reduz a amplitude até caber (#385 §8, L94); v8: gramas manuais + ciclo usam vary_kcal (gordura fixa; aviso) e a manutenção respeita o piso de TMB mesmo com gasto estimado menor (L54); v7: ciclo com compensação de gordura respeita a faixa de fração da estratégia (L53); v6: prioridade nutricional do dia (#272); v5: kcal informada do Intervals entra ativa (ADR 0016)

LIMIT_WEEK_FLAGS_REQUIRED_FOR_CYCLE = "week_training_days_required_for_carb_cycle"
# Dia futuro: o treino ainda não aconteceu e a atribuição de Modelo só entra no
# L8. A meta sai como dia sem treino e avisa (no modo explícito o treino do dia
# entra no TDEE quando acontecer, até o dia congelar).
LIMIT_TRAINING_UNKNOWN_FUTURE_DAY = "training_unknown_future_day"
# Treino previsto de hoje (#385 L95a): a meta já conta o treino marcado ("Vou treinar hoje" ou treino iniciado no app),
# até o realizado entrar; passado o dia sem treino, volta à de descanso.
LIMIT_TRAINING_PLANNED = "training_planned"
# Plano adaptativo com treino previsto, mas sem dias de treino confirmados suficientes no histórico: a meta não sobe.
LIMIT_TRAINING_PLANNED_HISTORY_SHORT = "training_planned_history_short"
# Erros da marcação do treino previsto (rotas de `nutrition_days`): só HOJE; sem Modelo ativo ou slot com tempo estimado
# zero (descanso / sem itens) não há previsto, e nenhum default é inventado.
ERR_PLANNED_TRAINING_NOT_TODAY = "planned_training_not_today"
ERR_PLANNED_TRAINING_NO_TEMPLATE = "planned_training_no_template"
ERR_PLANNED_TRAINING_NO_ESTIMATE = "planned_training_no_estimate"
PLANNED_TRAINING_SOURCES: Final[tuple[str, ...]] = ("button", "session_start")
# Gramas manuais em dia de pausa/refeed: a fase leva a estratégia à manutenção, mas as gramas fixas do usuário não mudam.
LIMIT_MANUAL_TARGETS_IGNORE_PHASE = "manual_targets_ignore_phase"
# Modo percentual (#372): a fase de manutenção (pausa/refeed) trata o percentual como 0; g/kg seguem.
LIMIT_BALANCE_SHARE_IGNORED_PHASE = "balance_share_ignored_phase"
# Gordura em g/kg (#372) + ciclo com compensação pela gordura: a gordura fica fixa em gramas, o ciclo varia as kcal.
LIMIT_FAT_COMPENSATION_IGNORED_FAT_G_PER_KG = "fat_compensation_ignored_fat_g_per_kg"

# Congelamento da meta materializada (E2). 2 dias: o sync do Intervals.icu grava
# a kcal do treino na madrugada do dia seguinte (cron 05:45 BRT), então ONTEM
# ainda é recalculável e ANTEONTEM fica congelado. Default de desenho do L2b
# (Tech Lead, 2026-10-17), amarrado ao horário do cron.
TARGET_FREEZE_LAG_DAYS: Final[int] = 2

# Teto de dias que um RECÁLCULO pode pedir (criar metas novas). Default de
# desenho: um mês cobre o horizonte de prescrição do admin/PT e mantém a chamada
# dentro do orçamento de tempo da Lambda. Não limita a atualização de metas já
# materializadas (ver `TargetWindow`).
TARGET_RECOMPUTE_MAX_DAYS: Final[int] = 31

# Erros das janelas de materialização (estáveis; `labels.limitation_label` rotula).
ERR_DATE_FROM_FROZEN = "date_from_frozen"
ERR_DATE_TO_BEFORE_DATE_FROM = "date_to_before_date_from"
ERR_RANGE_TOO_LONG = "range_too_long"

SECONDS_PER_MINUTE: Final[float] = 60.0


@dataclass(frozen=True)
class PlanParams:
    """Parâmetros do plano publicado para um aluno."""

    strategy_params: strategy_mod.StrategyParams
    bmr_formula: bmr_mod.BmrFormula = bmr_mod.DEFAULT_BMR_FORMULA
    tdee_mode: ee.TdeeMode = ee.DEFAULT_TDEE_MODE
    # Modo automático: nível da rotina fora do exercício (None = `ee.ROUTINE_ACTIVITY_LEVEL_DEFAULT`).
    routine_level: Optional[ActivityLevel] = None
    carb_cycling_enabled: bool = False
    meals_per_day: Optional[int] = None
    ffm_age_days: Optional[int] = None
    # N2: prioridade de macros, gramas manuais (proteína, carboidrato, gordura) e os 7 tipos de
    # dia escolhidos (segunda primeiro). Padrões = comportamento anterior, bit a bit.
    macro_priority: strategy_mod.MacroPriority = strategy_mod.DEFAULT_MACRO_PRIORITY
    manual_macros: Optional[tuple[float, float, float]] = None
    manual_training_mode: manual_targets.ManualTrainingMode = manual_targets.DEFAULT_MANUAL_TRAINING_MODE
    cycle_kinds: Optional[tuple[carb_cycling.DayKind, ...]] = None
    # #242: política do ciclo (só vale com `cycle_kinds`); fora do padrão é a compensação carbo ↔ gordura.
    carb_cycle_policy: carb_cycling.CarbCyclePolicy = carb_cycling.DEFAULT_CARB_CYCLE_POLICY
    # #587: fator de atividade informado como número (None = escala do nível; dono: `energy_expenditure`).
    activity_factor: Optional[float] = None
    # #591: kcal/passo informado no plano NEAT (None = padrão derivado de peso e altura; dono: `neat`).
    kcal_per_step: Optional[float] = None

    def to_dict(self) -> dict[str, Any]:
        dados: dict[str, Any] = {
            "strategy_params": self.strategy_params.to_dict(),
            "bmr_formula": self.bmr_formula.value,
            "tdee_mode": self.tdee_mode.value,
            "carb_cycling_enabled": self.carb_cycling_enabled,
            "meals_per_day": self.meals_per_day,
            "ffm_age_days": self.ffm_age_days,
        }
        if self.routine_level is not None:
            dados["routine_level"] = self.routine_level.value
        if self.activity_factor is not None:  # só presente quando informado: o `inputs_json` legado não muda
            dados["activity_factor"] = self.activity_factor
        if self.kcal_per_step is not None:  # #591: idem
            dados["kcal_per_step"] = self.kcal_per_step
        if self.macro_priority != strategy_mod.DEFAULT_MACRO_PRIORITY:
            dados["macro_priority"] = self.macro_priority.value
        if self.manual_macros is not None:
            dados["manual_macros"] = list(self.manual_macros)
            if self.manual_training_mode != manual_targets.DEFAULT_MANUAL_TRAINING_MODE:
                dados["manual_training_mode"] = self.manual_training_mode.value
        if self.cycle_kinds is not None:
            dados["cycle_kinds"] = [k.value for k in self.cycle_kinds]
            if self.carb_cycle_policy != carb_cycling.DEFAULT_CARB_CYCLE_POLICY:
                dados["carb_cycle_policy"] = self.carb_cycle_policy.value
        return dados


def _sessions_change_the_value(sessions: Sequence[ee.SessionKcal]) -> bool:
    """A soma por sessão dá um valor DIFERENTE do caminho antigo (soma só quando todas têm kcal; senão MET só quando todas
    têm duração)? Só então as sessões entram no hash do dia (o resto mantém as entradas, e o hash, de antes): dia misto
    (informada + sem kcal) e dia sem kcal nenhuma em que alguma sessão não tem duração."""
    informadas = [positive_number(sessao.calories_kcal) is not None for sessao in sessions]
    if all(informadas):
        return False
    if any(informadas):
        return True
    return any(positive_number(sessao.duration_min) is None for sessao in sessions)


def rest_day_context(tdee_mode: "ee.TdeeMode", day: date) -> "DayContext":
    """Contexto de um dia de DESCANSO para as contas de referência (check-in, pisos do ciclo, avisos das gramas): no
    plano automático vale a rotina (`intervals_in_sync=True`), como `ee.rest_tdee`, e não o fallback com exercício."""
    return DayContext(day=day, intervals_in_sync=True if tdee_mode == ee.TdeeMode.AUTO_INTERVALS else None)


@dataclass(frozen=True)
class PlannedTraining:
    """Treino previsto de hoje (#385 L95a), do retrato gravado: minutos estimados pelo dono do tempo do slot e a origem
    (`button` | `session_start`). A kcal da meta sai daqui pelo dono do gasto (MET × minutos), nunca de fora."""

    minutes: float
    source: str
    # #643, só no NEAT: densidade mediana das sessões recentes (`strength_energy.recent_density`); None = MET de
    # referência. Fora do `to_dict` (o NEAT a leva no hash pelo bloco `strength_model` do dia).
    density: Optional[float] = None

    def to_dict(self) -> dict[str, Any]:
        return {"minutes": self.minutes, "source": self.source}


def history_forecast_applied(tdee_override_kcal: Optional[float]) -> bool:
    """#622: há gasto previsto pelo histórico (`DayContext.tdee_override_kcal`, também o valor lido da meta gravada)."""
    return tdee_override_kcal is not None


@dataclass(frozen=True)
class DayContext:
    """O que o dia tem: treino (kcal informada / duração / tipo), fase e a
    semana de treino (7 flags, segunda primeiro) para o ciclo de carbo."""

    day: date
    is_training_day: bool = False
    training_kcal_reported: Optional[float] = None
    training_duration_min: Optional[float] = None
    session_kind: Optional[ee.SessionKind] = None
    phase_kind: Optional[PhaseKind] = None
    week_training_days: Optional[tuple[bool, ...]] = None
    # False = dia futuro: ainda não se sabe se haverá treino (vira limitação).
    training_known: bool = True
    # Atividades do Intervals que não são o treino de `activities` (cardio, caminhada...). Não mudam
    # `is_training_day` nem a regra de MET; só somam ao gasto (`ee.extra_activity_kcal`).
    extra_activities: tuple[ee.ExtraActivity, ...] = ()
    # Só no modo automático: Intervals conectado e sincronizado (`ee.intervals_in_sync`); None = não se aplica.
    intervals_in_sync: Optional[bool] = None
    # Sessões do dia (kcal e minutos de cada uma): o motor soma POR SESSÃO (`ee.resolve_sessions_kcal`). Vazio = o
    # contexto veio só com `training_kcal_reported`/`training_duration_min` (caminho antigo).
    training_sessions: tuple[ee.SessionKcal, ...] = ()
    # Só no plano `adaptive_balance`: a estimativa de gasto do dia, montada pelo motor a partir do `replay`
    # (`adaptive_energy.estimate_for_day`). Sem ela o plano adaptativo usa a estimativa inicial por fórmula.
    energy_estimate: Optional[adaptive_energy.DayEnergyEstimate] = None
    # A leitura do histórico do plano adaptativo FALHOU: sem `energy_estimate`, a meta usa a estimativa inicial marcada
    # com `history_unavailable` (o serviço não conhece a TMB). Só entra no `to_dict`/hash quando verdadeiro.
    energy_history_unavailable: bool = False
    # Treino previsto (#385 L95a): só hoje e sem sessão concluída (`adaptive_energy.planned_training_applies`). Só entra
    # no `to_dict`/hash quando existe.
    planned_training: Optional[PlannedTraining] = None
    # #591: só no plano NEAT: passos do dia (ou média de 7 dias) para o motor; None = não se aplica (fora do hash).
    steps: Optional[neat_mod.StepsInput] = None
    # #598: alvo kcal do dia já distribuído pela semana (dono: `weekly_balance`); substitui `alvo.kcal` antes do split de macros.
    # Só entra no to_dict/hash quando informado (o hash do dia muda se o gasto de OUTRO dia mudar a distribuição).
    kcal_override: Optional[float] = None
    # #598: gasto PREVISTO de um dia a vir (média dos mesmos dias da semana, dono `weekly_balance.forecast_expenditure`);
    # substitui o gasto do dia. Só no hash quando informado.
    tdee_override_kcal: Optional[float] = None
    # #606: só no plano NEAT e só HOJE: extra de cardio com passos previsto (`neat.cardio_forecast_kcal`, já sem a dispensa
    # do dia); o motor o descarta se houver sessão real importada. Só no hash quando informado.
    cardio_forecast_kcal: Optional[float] = None
    # #643: o dia NEAT leva no hash a versão e os fatos do modelo de força. Quem liga é `day_context_for` (plano NEAT =
    # `steps` informado); fora dele o `to_dict` é o de antes.
    strength_model: bool = False

    @property
    def is_history_forecast(self) -> bool:
        """#622: o dia é previsto pelo histórico (#598): único predicado, usado por quem rotula a previsão."""
        return history_forecast_applied(self.tdee_override_kcal)

    def to_dict(self) -> dict[str, Any]:
        extras = {"extra_activities": [item.to_dict() for item in self.extra_activities]} if self.extra_activities else {}
        # Só estes dias entram no hash (os demais mantêm as entradas de antes): soma por sessão diferente da antiga ou
        # sessão com correção manual da atividade vinculada (corrigir/desfazer recalcula a meta).
        if _sessions_change_the_value(self.training_sessions) or any(s.correction for s in self.training_sessions):
            extras["training_sessions"] = [sessao.to_dict() for sessao in self.training_sessions]
        if self.intervals_in_sync is not None:
            extras["intervals_in_sync"] = self.intervals_in_sync
        if self.energy_estimate is not None:  # só o plano adaptativo: os hashes dos planos legados não mudam
            extras["energy_estimate"] = self.energy_estimate.to_dict()
        if self.energy_history_unavailable:
            extras["energy_history_unavailable"] = True
        if self.planned_training is not None:
            extras["planned_training"] = self.planned_training.to_dict()
        if self.steps is not None:
            extras["steps"] = self.steps.to_dict()
        if self.strength_model:
            extras["strength_model"] = strength_energy.hash_inputs(
                self.training_sessions, None if self.planned_training is None else self.planned_training.density
            )
        if self.kcal_override is not None:
            extras["kcal_override"] = self.kcal_override
        if self.tdee_override_kcal is not None:
            extras["tdee_override_kcal"] = self.tdee_override_kcal
        if self.cardio_forecast_kcal is not None:
            extras["cardio_forecast_kcal"] = self.cardio_forecast_kcal
        return {
            **extras,
            "day": self.day.isoformat(),
            "is_training_day": self.is_training_day,
            "training_known": self.training_known,
            "training_kcal_reported": self.training_kcal_reported,
            "training_duration_min": self.training_duration_min,
            "session_kind": self.session_kind.value if self.session_kind else None,
            "phase_kind": self.phase_kind.value if self.phase_kind else None,
            "week_training_days": list(self.week_training_days) if self.week_training_days is not None else None,
        }


@dataclass(frozen=True)
class DailyTarget:
    """Meta do dia, com cada etapa e as limitações agregadas."""

    day: date
    engine_version: str
    subject: Subject
    bmr: bmr_mod.BmrResult
    scale_comparison: Optional[bmr_mod.ScaleComparison]
    training_kcal: ee.TrainingKcal
    tdee: ee.TdeeResult
    kcal_target: strategy_mod.KcalTarget
    macros: macros_mod.MacroTargets
    day_kind: carb_cycling.DayKind
    phase_kind: Optional[PhaseKind]
    protein_per_meal_g: Optional[float]
    limitations: tuple[str, ...] = ()
    # Cardio/caminhada do Intervals somados ao gasto do dia (já dentro de `tdee.kcal`).
    extra_activity: ee.ExtraActivityKcal = ee.NO_EXTRA_ACTIVITY_KCAL
    # Como o gasto do dia foi montado: clássico, automático em dia ou automático em fallback (tela diz a verdade).
    tdee_basis: ee.TdeeBasis = ee.TdeeBasis.CLASSIC
    # Só no plano adaptativo: retrato público da estimativa do dia (`DayEnergyEstimate.snapshot_dict`), gravado em
    # `inputs_json.energy`. Nos demais modos fica `None` e NÃO entra no `to_dict`.
    energy: Optional[dict[str, Any]] = None
    # #242: política do ciclo aplicada no dia; só entra no `to_dict` quando NÃO é o padrão (saídas legadas intactas).
    carb_cycle_policy: carb_cycling.CarbCyclePolicy = carb_cycling.DEFAULT_CARB_CYCLE_POLICY
    # #272: prioridade nutricional do dia (dono: `carb_cycling.day_priority`); SAÍDA, nunca entra no hash das entradas.
    nutrition_priority: Optional[carb_cycling.DayPriority] = None
    # Treino previsto (#385 L95a): a parcela que a meta SOMOU por ele (fonte única da kcal exibida). Explícito = kcal do
    # treino previsto; adaptativo = `planned_adjustment_kcal` da estimativa (None com histórico curto ou se o provisório
    # venceu); None quando o modo não soma. Só entra no `to_dict` quando há previsto (`planned_training_applied`).
    planned_training_applied: bool = False
    planned_training_kcal: Optional[float] = None

    @property
    def computable(self) -> bool:
        return self.macros.computable

    @property
    def kcal_delta(self) -> Optional[float]:
        """Diferença REAL entre a meta do dia e o gasto total (negativa = déficit): já com gramas manuais,
        ciclo e prioridade. `kcal_target.delta_kcal` é só o da estratégia, antes de tudo isso."""
        if self.macros.kcal is None or self.tdee.kcal is None:
            return None
        return float(self.macros.kcal) - float(self.tdee.kcal)

    def to_dict(self) -> dict[str, Any]:
        energia = {"energy": self.energy} if self.energy is not None else {}
        politica = (
            {} if self.carb_cycle_policy == carb_cycling.DEFAULT_CARB_CYCLE_POLICY
            else {"carb_cycle_policy": self.carb_cycle_policy.value}
        )
        prioridade = {"nutrition_priority": self.nutrition_priority.value} if self.nutrition_priority is not None else {}
        previsto = {"planned_training_kcal": self.planned_training_kcal} if self.planned_training_applied else {}
        return {
            **energia,
            **politica,
            **prioridade,
            **previsto,
            "day": self.day.isoformat(),
            "engine_version": self.engine_version,
            "subject": self.subject.to_dict(),
            "bmr": self.bmr.to_dict(),
            "scale_comparison": self.scale_comparison.to_dict() if self.scale_comparison else None,
            "training_kcal": self.training_kcal.to_dict(),
            "extra_activity": self.extra_activity.to_dict(),
            "tdee_basis": self.tdee_basis.value,
            "tdee": self.tdee.to_dict(),
            "kcal_target": self.kcal_target.to_dict(),
            "macros": self.macros.to_dict(),
            "day_kind": self.day_kind.value,
            "phase_kind": self.phase_kind.value if self.phase_kind else None,
            "protein_per_meal_g": self.protein_per_meal_g,
            "limitations": list(self.limitations),
        }


def _unique(*groups: tuple[str, ...]) -> tuple[str, ...]:
    vistos: list[str] = []
    for grupo in groups:
        for item in grupo:
            if item not in vistos:
                vistos.append(item)
    return tuple(vistos)


def manual_adds_training(plan_params: "PlanParams") -> bool:
    """As gramas manuais somam o treino do dia em carboidrato: modo `ADD_TRAINING` com o gasto do treino à parte
    (com o treino já no fator do gasto não há treino para somar)."""
    return (
        plan_params.manual_macros is not None
        and plan_params.manual_training_mode == manual_targets.ManualTrainingMode.ADD_TRAINING
        and plan_params.tdee_mode in ee.TDEE_MODES_WITH_EXTRA_ACTIVITIES
    )


def _manual_targets(
    plan_params: PlanParams,
    params: strategy_mod.StrategyParams,
    subject: Subject,
    ffm_kg: Optional[float],
    target_kcal: Optional[float],
    bmr_kcal: Optional[float],
) -> tuple[macros_mod.MacroTargets, tuple[str, ...]]:
    """Metas do dia a partir das gramas manuais do plano, com os avisos do motor
    (`manual_targets.check_manual_targets`) como limitações."""
    proteina, carbo, gordura = plan_params.manual_macros or (0.0, 0.0, 0.0)
    checagem = manual_targets.check_manual_targets(
        proteina, carbo, gordura, params, subject.weight_kg, ffm_kg, target_kcal, bmr_kcal
    )
    kcal = macros_mod.kcal_from_macros(proteina, carbo, gordura)
    base_kg = ffm_kg if params.protein_basis == strategy_mod.ProteinBasis.FAT_FREE_MASS else subject.weight_kg
    metas = macros_mod.MacroTargets(
        kcal=kcal,
        protein_g=proteina,
        carb_g=carbo,
        fat_g=gordura,
        fiber_g=macros_mod.fiber_target_g(kcal),
        protein_basis=params.protein_basis,
        protein_basis_kg=base_kg,
        protein_g_per_kg=proteina / base_kg if base_kg else None,
        limitations=(),
    )
    avisos: list[str] = []
    for campo in checagem.fields:
        avisos.extend(campo.codes)
    avisos.extend(checagem.limitations)
    return metas, _unique(tuple(avisos))


def _cycle_base(
    plan_params: PlanParams,
    params: strategy_mod.StrategyParams,
    subject: Subject,
    ffm_kg: Optional[float],
    day_macros: macros_mod.MacroTargets,
    bmr_kcal: Optional[float],
    mode: ee.TdeeMode,
    level: Optional[ActivityLevel],
    informed_factor: Optional[float] = None,
    neat_input: Optional[ee.NeatInput] = None,
) -> macros_mod.MacroTargets:
    """Meta de base do plano para o ciclo: a do dia sem o treino explícito. Com gramas
    manuais ou gasto embutido no fator, a base é a própria meta do dia. `mode` e `level` são os EFETIVOS do dia."""
    if plan_params.manual_macros is not None or mode not in ee.TDEE_MODES_TRAINING_APART:
        return day_macros
    gasto_base = ee.tdee(bmr_kcal, level, mode, 0.0, informed_factor=informed_factor, neat_input=neat_input)
    alvo_base = strategy_mod.kcal_target(params, gasto_base.kcal, bmr_kcal, subject.weight_kg, resolved_fat_mass_kg(subject))
    return macros_mod.macro_split_for_priority(
        alvo_base.kcal, params, plan_params.macro_priority, subject.weight_kg, ffm_kg
    )



def maintenance_phase_applies(phase_kind: Optional[PhaseKind], strategy: Any) -> bool:
    """O dia de fase vira manutenção (refeed/diet break num plano que não é de manutenção)? Fonte única: a meta do dia e o
    equilíbrio semanal (#623: dia de fase fixo, fora da redistribuição)."""
    return phase_kind is not None and phase_kind in MAINTENANCE_KCAL_PHASES and strategy != strategy_mod.Strategy.MAINTENANCE

def compute_daily_target(
    subject: Subject,
    plan_params: PlanParams,
    day_context: DayContext,
    scale_bmr: Any = None,
) -> DailyTarget:
    """Encadeia os motores para UM dia. Nunca levanta por dado faltante: o que
    não dá para calcular vira None + código em `limitations`."""
    tmb = bmr_mod.bmr(subject, plan_params.bmr_formula, plan_params.ffm_age_days)
    comparacao = bmr_mod.compare_with_scale(tmb.kcal, scale_bmr) if scale_bmr is not None else None

    # Modo e nível que valem NESTE dia: nos clássicos os do plano; no automático, rotina (sincronizado) ou fator
    # com exercício do perfil (sem sincronização), este último ignora treino e extras como o embutido.
    modo_efetivo, nivel_efetivo = ee.effective_tdee_basis(
        plan_params.tdee_mode, subject.activity_level, plan_params.routine_level, day_context.intervals_in_sync
    )
    fator_informado = ee.informed_factor_for_day(plan_params.tdee_mode, plan_params.activity_factor, modo_efetivo)
    eh_neat = plan_params.tdee_mode == ee.TdeeMode.NEAT_STEPS
    entrada_neat = (
        ee.neat_input_for(subject.weight_kg, subject.height_cm, plan_params.kcal_per_step, day_context.steps) if eh_neat else None
    )
    treino_a_parte = modo_efetivo in ee.TDEE_MODES_TRAINING_APART
    # O desconto do repouso da sessão só vale onde a kcal do treino entra no gasto: explícito e automático sincronizado.
    # No embutido (treino no fator), no fallback do automático e no adaptativo a kcal do treino fica BRUTA, como antes.
    tmb_do_desconto = tmb.kcal if (
        treino_a_parte and plan_params.tdee_mode != ee.TdeeMode.ADAPTIVE_BALANCE
    ) else None
    dia_de_treino = day_context.is_training_day or day_context.training_kcal_reported is not None
    # Fato único com o estimador (`adaptive_energy.planned_training_applies`): sessão do app concluída OU atividade importada
    # que conta (ADR 0059) substitui o previsto; `day_context_for` já o anulou no segundo caso. O tipo de dia do ciclo
    # (`is_training_day`) segue só pela sessão do app.
    planejado = None if day_context.is_training_day else day_context.planned_training
    modelo_forca = strength_energy.session_model if eh_neat else None  # #643: força pela densidade só no NEAT
    if dia_de_treino:
        if day_context.training_sessions:
            treino = ee.resolve_sessions_kcal(
                day_context.training_sessions, subject.weight_kg, ee.met_for_session(day_context.session_kind),
                tmb_do_desconto, strength_model=modelo_forca,
            )
        else:
            treino = ee.resolve_training_kcal(
                reported_kcal=day_context.training_kcal_reported,
                weight_kg=subject.weight_kg,
                duration_min=day_context.training_duration_min,
                met=ee.met_for_session(day_context.session_kind),
                bmr_kcal=tmb_do_desconto,
            )
    elif planejado is not None:
        # Treino previsto (#385 L95a): entra INTEIRO como gasto estimado (MET × minutos, líquido do repouso como a sessão
        # real), sem virar dia de treino (o ciclo de carbo e as flags da semana não mudam).
        met_previsto = strength_energy.met_for_density(planejado.density) if eh_neat else ee.met_for_session(None)
        treino = ee.resolve_training_kcal(
            weight_kg=subject.weight_kg, duration_min=planejado.minutes, met=met_previsto,
            bmr_kcal=tmb_do_desconto,
        )
        if eh_neat and treino.kcal is not None:
            treino = replace(treino, strength_model=strength_energy.model_block(
                met_previsto, planejado.minutes, strength_energy.DURATION_SOURCE_PLANNED, planejado.density,
            ))
    else:
        treino = ee.NO_TRAINING_KCAL
    # Dia de treino sem kcal nem duração: o TDEE sai sem o treino e a limitação
    # precisa aparecer (no modo embutido o treino já está no fator; em dia de
    # descanso não há o que avisar).
    com_treino = dia_de_treino or planejado is not None
    limitacoes_treino = treino.limitations if com_treino and treino_a_parte else ()
    parcela_prevista: Optional[float] = None  # o que a meta soma pelo previsto (só onde a kcal do treino entra no gasto)
    if planejado is not None and treino_a_parte:
        limitacoes_treino = (*limitacoes_treino, LIMIT_TRAINING_PLANNED)
        parcela_prevista = treino.kcal
    if not day_context.training_known:
        limitacoes_treino = (*limitacoes_treino, LIMIT_TRAINING_UNKNOWN_FUTURE_DAY)

    # Atividades extras (cardio, caminhada do Intervals) somam no explícito e no automático sincronizado (o embutido já
    # as tem no fator; o fallback do automático ignora) e nunca em dia futuro. Dia só de cardio: o gasto as inclui, mas
    # `is_training_day` e o tipo de dia do ciclo não mudam.
    soma_extras = (
        plan_params.tdee_mode in ee.TDEE_MODES_WITH_EXTRA_ACTIVITIES
        and treino_a_parte
        and day_context.training_known
    )
    extra = (
        ee.extra_activity_kcal(
            day_context.extra_activities, tmb.kcal, sessions=day_context.training_sessions, credit_step_activities=eh_neat,
            kcal_per_step=entrada_neat.kcal_per_step if entrada_neat is not None else None,
            strength_weight_kg=subject.weight_kg if eh_neat else None,
        )
        if soma_extras else ee.NO_EXTRA_ACTIVITY_KCAL
    )
    limitacoes_treino = (*limitacoes_treino, *extra.limitations)
    # #606: extra de cardio previsto de hoje (NEAT). Sessão real com passos no dia o substitui; o gasto previsto do #598
    # (`tdee_override_kcal`) já traz o cardio do histórico, então ali ele também não entra.
    previsao_cardio = None
    if eh_neat and soma_extras and day_context.tdee_override_kcal is None:
        previsao_cardio = neat_mod.reconciled_cardio_forecast(day_context.cardio_forecast_kcal, extra.lines)
    atividade_kcal = (treino.kcal or 0.0) + extra.kcal + (previsao_cardio or 0.0)
    estimativa: Optional[adaptive_energy.DayEnergyEstimate] = None
    if plan_params.tdee_mode == ee.TdeeMode.ADAPTIVE_BALANCE:
        # O gasto vem da estimativa pronta do dia (ou da inicial por fórmula, sem histórico); TODO o resto da meta
        # (déficit, teto, piso, macros, ciclo, refeições) segue igual: só o `gasto` que entra em `kcal_target` troca.
        modo_efetivo, nivel_efetivo = ee.TdeeMode.ADAPTIVE_BALANCE, None
        limitacoes_treino = (LIMIT_TRAINING_UNKNOWN_FUTURE_DAY,) if not day_context.training_known else ()
        estimativa = day_context.energy_estimate or adaptive_energy.bootstrap_only_estimate(
            day_context.day, tmb.kcal, history_unavailable=day_context.energy_history_unavailable
        )
        if planejado is not None:  # a parcela do previsto já está na estimativa (dono: `adaptive_energy`)
            # Curto só quando o dono avisou (ou sem estimativa): o previsto que perdeu para o provisório não é histórico curto.
            curto = day_context.energy_estimate is None or day_context.energy_estimate.planned_history_short
            parcela_prevista = None if day_context.energy_estimate is None else day_context.energy_estimate.planned_adjustment_kcal
            # Só avisa que o gasto conta o treino marcado quando ele somou de fato (ou o histórico curto tem aviso próprio).
            limitacoes_treino = (
                *limitacoes_treino, *((LIMIT_TRAINING_PLANNED,) if parcela_prevista is not None or curto else ()),
                *((LIMIT_TRAINING_PLANNED_HISTORY_SHORT,) if curto else ()),
            )
        gasto = ee.adaptive_tdee_result(estimativa, tmb.kcal)
    else:
        gasto = ee.tdee(
            tmb.kcal, nivel_efetivo, modo_efetivo, atividade_kcal, informed_factor=fator_informado, neat_input=entrada_neat
        )
        if gasto.neat is not None:  # #591: natureza (líquida/bruta) e repouso descontado de cada parcela somada
            gasto = replace(gasto, neat=replace(
                gasto.neat, activity_parcels=ee.neat_activity_parcels(treino if com_treino else None, extra, previsao_cardio),
                cardio_forecast_kcal=previsao_cardio, strength_model_version=strength_energy.STRENGTH_MODEL_VERSION,
            ))

    if day_context.tdee_override_kcal is not None and gasto.kcal is not None:
        gasto = replace(gasto, kcal=day_context.tdee_override_kcal)  # #598: gasto previsto do dia futuro
    params = plan_params.strategy_params
    limitacoes_fase: tuple[str, ...] = ()
    fase = day_context.phase_kind
    if maintenance_phase_applies(fase, params.strategy):
        limitacoes_fase = (LIMIT_BALANCE_SHARE_IGNORED_PHASE,) if params.balance_share is not None else ()
        params = params.as_maintenance()
    massa_gorda = resolved_fat_mass_kg(subject)
    alvo = strategy_mod.kcal_target(params, gasto.kcal, tmb.kcal, subject.weight_kg, massa_gorda)
    if day_context.kcal_override is not None and alvo.kcal is not None and gasto.kcal is not None:
        # #598: a distribuição semanal manda no alvo do dia; o ciclo e os tetos diários seguem por cima.
        # #623: o ritmo segue o delta real do dia (o dia sem ritmo, como o de fase, continua sem).
        delta_real = day_context.kcal_override - gasto.kcal
        ritmo = None if alvo.rate_applied is None else energy_density.weekly_rate_share_for_daily_kcal(
            -delta_real, subject.weight_kg, massa_gorda
        )
        alvo = replace(alvo, kcal=day_context.kcal_override, delta_kcal=delta_real, rate_applied=ritmo)

    mlg = resolved_ffm_kg(subject)
    limitacoes_manual: tuple[str, ...] = ()
    metas_repouso: Optional[macros_mod.MacroTargets] = None
    if plan_params.manual_macros is not None:
        # Gramas manuais (D6): o usuário fixou proteína, carboidrato e gordura; a kcal é a de Atwater das gramas. No
        # modo `FIXED` não acompanha o treino do dia; no `ADD_TRAINING` as gramas valem para o dia sem treino e o gasto do
        # treino do dia soma em carboidrato (4 kcal/g). Os avisos do motor viram limitações.
        soma_treino = manual_adds_training(plan_params) and treino_a_parte
        alvo_ref = alvo.kcal
        if soma_treino:  # a referência dos avisos de energia é a meta do dia SEM o treino
            gasto_repouso = ee.tdee(
                tmb.kcal, nivel_efetivo, modo_efetivo, 0.0, informed_factor=fator_informado, neat_input=entrada_neat
            )
            alvo_ref = strategy_mod.kcal_target(params, gasto_repouso.kcal, tmb.kcal, subject.weight_kg, massa_gorda).kcal
        metas, limitacoes_manual = _manual_targets(plan_params, params, subject, mlg, alvo_ref, tmb.kcal)
        metas_repouso = metas
        if soma_treino and atividade_kcal:
            carbo = float(metas.carb_g) + float(atividade_kcal) / macros_mod.KCAL_PER_G_CARB  # type: ignore[arg-type]
            energia = macros_mod.kcal_from_macros(metas.protein_g, carbo, metas.fat_g)
            metas = replace(metas, carb_g=carbo, kcal=energia, fiber_g=macros_mod.fiber_target_g(energia))
        if fase is not None and fase in MAINTENANCE_KCAL_PHASES:
            limitacoes_manual = _unique(limitacoes_manual, (LIMIT_MANUAL_TARGETS_IGNORE_PHASE,))
    else:
        metas = macros_mod.macro_split_for_priority(
            alvo.kcal, params, plan_params.macro_priority, subject.weight_kg, mlg
        )

    metas_pre_ciclo = metas
    # Tetos diários (#385 §8, `strategy.daily_kcal_limits`): os do dia valem na meta final; os da base (gasto SEM o treino
    # explícito, a mesma base de `_cycle_base`) decidem a amplitude do ciclo da semana.
    limites_dia = strategy_mod.daily_kcal_limits(params.strategy, gasto.kcal)
    gasto_base = ee.tdee(
        tmb.kcal, nivel_efetivo, modo_efetivo, 0.0, informed_factor=fator_informado, neat_input=entrada_neat
    ).kcal if treino_a_parte else gasto.kcal
    limites_base = strategy_mod.daily_kcal_limits(params.strategy, gasto_base)
    tipo_dia = carb_cycling.DayKind.NORMAL
    politica_aplicada = carb_cycling.DEFAULT_CARB_CYCLE_POLICY
    limitacoes_ciclo: tuple[str, ...] = ()
    if plan_params.cycle_kinds is not None:
        # Dias escolhidos (D5): o ciclo se aplica dia a dia sobre a BASE do plano (a meta do dia
        # sem o treino dele), então a média semanal se preserva sem conhecer os outros dias.
        tipo_dia = plan_params.cycle_kinds[day_context.day.weekday()]
        base = metas_repouso if metas_repouso is not None else _cycle_base(plan_params, params, subject, mlg, metas, tmb.kcal, modo_efetivo, nivel_efetivo, fator_informado, entrada_neat)
        # Sem gramas manuais a gordura segue a fração efetiva da meta do dia sobre a kcal FINAL (com o ciclo);
        # com gramas manuais (D6) ela fica em gramas, como o usuário fixou.
        # Gramas manuais: a gordura fica fixa, então a compensação pela gordura não se aplica (vary_kcal + aviso).
        # Gordura em g/kg (#372): também fica em gramas (proteína e gordura fixas; só o carbo varia), com aviso próprio.
        politica_pedida = plan_params.carb_cycle_policy
        gordura_fixa = plan_params.manual_macros is not None or params.fat_g_per_kg is not None
        manual_ignora = gordura_fixa and politica_pedida == carb_cycling.CarbCyclePolicy.FAT_COMPENSATION
        if manual_ignora:
            politica_pedida = carb_cycling.CarbCyclePolicy.VARY_KCAL
        metas, limitacoes_ciclo = carb_cycling.apply_cycle_over_base(
            metas, base, tipo_dia, plan_params.cycle_kinds, subject.weight_kg,
            keep_fat_share=not gordura_fixa,
            policy=politica_pedida,
            fat_share_range=strategy_mod.fat_share_range_for(params.strategy),
            kcal_limits=limites_base,
        )
        # Compensação inviável: o dia saiu SEM ciclo, então a política aplicada é a padrão (a limitação explica).
        inviavel = {
            carb_cycling.LIMIT_FAT_COMPENSATION_INFEASIBLE,
            carb_cycling.LIMIT_FAT_COMPENSATION_TARGET_NOT_CLOSED,
            carb_cycling.LIMIT_FAT_COMPENSATION_CYCLE_SKIPPED,
        }
        if not inviavel.intersection(limitacoes_ciclo):
            politica_aplicada = politica_pedida
        if manual_ignora:
            aviso = (
                carb_cycling.LIMIT_FAT_COMPENSATION_IGNORED_MANUAL if plan_params.manual_macros is not None
                else LIMIT_FAT_COMPENSATION_IGNORED_FAT_G_PER_KG
            )
            limitacoes_ciclo = _unique(limitacoes_ciclo, (aviso,))
    elif plan_params.carb_cycling_enabled:
        if day_context.week_training_days is None:
            limitacoes_ciclo = (LIMIT_WEEK_FLAGS_REQUIRED_FOR_CYCLE,)
        else:
            tipos = carb_cycling.day_kinds_for_week(day_context.week_training_days)
            tipo_dia = tipos[day_context.day.weekday()]
            metas, limitacoes_ciclo = carb_cycling.apply_cycle(
                metas, tipo_dia, tipos, subject.weight_kg, kcal_limits=limites_dia
            )
    # O fator do ciclo só preserva a média da semana com a mesma base em todos os dias; no adaptativo (e no ciclo antigo
    # por semana com treino somado, que usa a meta do próprio dia) a base muda por dia, então a redução muda o total da
    # semana: avisa.
    # NEAT: os passos mudam a base de um dia para o outro, como no adaptativo.
    base_varia = modo_efetivo in ee.TDEE_MODES_BASE_VARIES_DAILY or (
        plan_params.cycle_kinds is None and modo_efetivo == ee.TdeeMode.EXPLICIT_TRAINING
    )
    if base_varia and carb_cycling.LIMIT_CYCLE_AMPLITUDE_REDUCED in limitacoes_ciclo:
        limitacoes_ciclo = _unique(limitacoes_ciclo, (macros_mod.LIMIT_WEEKLY_BUDGET_ADJUSTED,))
    metas, limitacoes_teto = macros_mod.apply_daily_kcal_limits(
        metas, *limites_dia, fixed_grams=plan_params.manual_macros is not None
    )
    limitacoes_ciclo = _unique(limitacoes_ciclo, limitacoes_teto)

    # #272: o dono compara a meta antes e depois do ciclo; sem ciclo ativo o dia é "normal" (ou indisponível).
    prioridade = carb_cycling.day_priority(tipo_dia, metas_pre_ciclo, metas)
    por_refeicao = macros_mod.protein_per_meal(metas.protein_g, plan_params.meals_per_day)

    return DailyTarget(
        day=day_context.day,
        engine_version=ENGINE_VERSION,
        subject=subject,
        bmr=tmb,
        scale_comparison=comparacao,
        training_kcal=treino,
        tdee=gasto,
        kcal_target=alvo,
        macros=metas,
        day_kind=tipo_dia,
        carb_cycle_policy=politica_aplicada,
        nutrition_priority=prioridade,
        phase_kind=fase,
        protein_per_meal_g=por_refeicao,
        extra_activity=extra,
        tdee_basis=ee.tdee_basis_of(
            plan_params.tdee_mode, day_context.intervals_in_sync, None if estimativa is None else estimativa.bootstrap
        ),
        energy=estimativa.snapshot_dict() if estimativa is not None else None,
        planned_training_applied=planejado is not None,
        planned_training_kcal=parcela_prevista,
        limitations=_unique(
            tmb.limitations,
            limitacoes_treino,
            gasto.limitations,
            alvo.limitations,
            metas.limitations,
            limitacoes_manual,
            limitacoes_fase,
            limitacoes_ciclo,
            # Faixas do plano PUBLICADO: na pausa/refeed a proteína do cutting
            # segue valendo e não é "fora da faixa" da manutenção.
            plan_params.strategy_params.out_of_range(),
        ),
    )


# ---------------------------------------------------------------------------
# Materialização (L2b): congelamento, contexto do dia e dado faltante
# ---------------------------------------------------------------------------


def is_target_frozen(day: date, today: date) -> bool:
    """A meta de `day` já não muda: `today >= day + TARGET_FREEZE_LAG_DAYS`.
    `today` é o dia civil do USUÁRIO (fuso do perfil), nunca o do servidor."""
    return today >= day + timedelta(days=TARGET_FREEZE_LAG_DAYS)


# Atividade tardia (#385 L95b, decisão do usuário de 30/11): abaixo disso a diferença entre o extra que a atividade de
# HOJE daria e o que a meta congelada somou é ruído (arredondamento da kcal por atividade e do desconto do repouso,
# reprocessamento da kcal pelo Intervals ao ressincronizar), não uma atividade que chegou depois. Default de desenho.
LATE_ACTIVITY_MIN_KCAL: Final[float] = 20.0


def late_activity_kcal(
    day: date, today: date, stored_extra_kcal: Any, activities: Sequence[ee.ExtraActivity], bmr_kcal: Any,
    sessions: Sequence[SessionFacts] = (), credit_step_activities: bool = False, kcal_per_step: Any = None,
    weight_kg: Any = None, strength_model_version: Optional[str] = None,
) -> Optional[float]:
    """kcal de atividade que chegou DEPOIS do congelamento e NÃO entrou na meta (a meta não reabre). Recalcula o extra
    pelo MESMO cálculo e base da meta (`ee.extra_activity_kcal` com a TMB gravada do dia e as sessões dele: líquido do
    repouso, duplicatas e correções) e devolve (atual − gravado) quando ≥ `LATE_ACTIVITY_MIN_KCAL`; None se o dia não
    congelou ou a diferença é ruído/negativa. Só para meta que somou extras (quem chama confere o modo gravado).
    `credit_step_activities`/`kcal_per_step` (plano NEAT, #603): como na meta, a caminhada/corrida entra pelo extra.
    `strength_model_version` (#643, `ee.stored_strength_model_version` da meta gravada) + `weight_kg`: a força sem vínculo é
    recalculada pelo MET como o dia foi gravado; sem a versão vale a kcal informada."""
    if not is_target_frozen(day, today):
        return None
    return _late_difference(stored_extra_kcal, ee.extra_activity_kcal(
        activities, bmr_kcal, sessions=sessions, credit_step_activities=credit_step_activities, kcal_per_step=kcal_per_step,
        strength_weight_kg=weight_kg if strength_model_version else None).kcal)


def late_adaptive_activity_kcal(
    day: date, today: date, stored_energy: Any, estimate: Optional[adaptive_energy.DayEnergyEstimate],
) -> Optional[float]:
    """Plano adaptativo: a atividade entra pelo ajuste do dia (`adaptive_energy`: (atividade − média) × coeficiente, com
    clamp). Devolve (ajuste que o dono dá HOJE ao dia, `estimate.adjustment_kcal` do mesmo `estimate_for_day` da meta −
    ajuste gravado no retrato `inputs_json.energy.activity_adjustment`) quando ≥ `LATE_ACTIVITY_MIN_KCAL`; None se o dia
    não congelou, falta o retrato gravado ou a estimativa atual, ou a diferença é ruído/negativa."""
    if not is_target_frozen(day, today) or estimate is None or not isinstance(stored_energy, dict):
        return None
    # A média de atividade do ajuste usa a janela de `WINDOW_DAYS` dias; o replay de hoje começa no início do horizonte
    # (`REPLAY_HISTORY_DAYS`). Dia cuja janela não cabe no horizonte tem média truncada: diferença espúria, sem aviso.
    if (today - day).days > adaptive_energy.REPLAY_HISTORY_DAYS - adaptive_energy.WINDOW_DAYS:
        return None
    gravado = stored_energy.get("activity_adjustment")
    return None if gravado is None else _late_difference(gravado, estimate.adjustment_kcal)


def _late_difference(stored_kcal: Any, current_kcal: float) -> Optional[float]:
    diferenca = float(current_kcal) - float(stored_kcal or 0.0)
    return diferenca if diferenca >= LATE_ACTIVITY_MIN_KCAL else None


def first_recomputable_day(today: date) -> date:
    """Primeiro dia ainda NÃO congelado (o mesmo critério de `is_target_frozen`)."""
    return today - timedelta(days=TARGET_FREEZE_LAG_DAYS - 1)


def days_in_range(date_from: date, date_to: date) -> int:
    """Quantos dias tem `[date_from, date_to]` (inclusive); 0 se invertido."""
    return max((date_to - date_from).days + 1, 0)


def range_within_cap(date_from: date, date_to: date) -> bool:
    """O intervalo pedido cabe no teto de criação do recálculo."""
    return date_from <= date_to and days_in_range(date_from, date_to) <= TARGET_RECOMPUTE_MAX_DAYS


@dataclass(frozen=True)
class TargetWindow:
    """Dias que uma chamada pode (re)calcular. Meta EXISTENTE é atualizada em
    qualquer dia não congelado de `[date_from, date_to]`; dia SEM meta só é
    criado até `create_until`."""

    date_from: date
    date_to: date
    create_until: date

    def days(self) -> tuple[date, ...]:
        return tuple(self.date_from + timedelta(days=i) for i in range(days_in_range(self.date_from, self.date_to)))

    def to_dict(self) -> dict[str, Any]:
        return {
            "date_from": self.date_from.isoformat(),
            "date_to": self.date_to.isoformat(),
            "create_until": self.create_until.isoformat(),
        }


def phase_period_target_window(starts_on: date, ends_on: date, today: date) -> Optional[TargetWindow]:
    """Metas a regravar ao criar/cancelar um período de fase (#385 L93c2): só os dias do PRÓPRIO período, de
    max(início, `first_recomputable_day`) até o fim; nenhum dia novo é criado (`create_until` antes do início). O
    assentamento após o período só muda as pesagens do estimador, não a meta. Período todo congelado: None."""
    inicio = max(starts_on, first_recomputable_day(today))
    if ends_on < inicio:
        return None
    return TargetWindow(inicio, ends_on, inicio - timedelta(days=1))


@dataclass(frozen=True)
class WindowResult:
    """Janela pedida ou o código do erro (nunca os dois)."""

    window: Optional[TargetWindow] = None
    error: Optional[str] = None


def week_window(today: date) -> TargetWindow:
    """A semana de `today` (segunda a domingo, `weekly_budget.week_days`)."""
    dias = week_days(today)
    return TargetWindow(date_from=dias[0], date_to=dias[-1], create_until=dias[-1])


def publication_window(today: date, last_target_date: Optional[date]) -> TargetWindow:
    """Janela de uma publicação (o plano vale a partir de `today`): cria as
    metas até o fim da semana e ATUALIZA todas as já materializadas de hoje em
    diante, até a última — nenhuma meta futura não congelada fica com o plano
    antigo. O teto do recálculo não se aplica aqui (só atualiza o que existe)."""
    fim_da_semana = week_days(today)[-1]
    fim = max(fim_da_semana, last_target_date) if last_target_date is not None else fim_da_semana
    return TargetWindow(date_from=today, date_to=fim, create_until=fim_da_semana)


def recompute_window(date_from: date, date_to: Optional[date], today: date) -> WindowResult:
    """Janela do recálculo pedido pelo admin/PT. Começa no máximo em
    `first_recomputable_day` (dia congelado não muda); sem `date_to`, vai até o
    fim da semana de `date_from`; o intervalo inteiro cabe no teto de criação."""
    if date_from < first_recomputable_day(today):
        return WindowResult(error=ERR_DATE_FROM_FROZEN)
    fim = date_to if date_to is not None else week_days(date_from)[-1]
    if fim < date_from:
        return WindowResult(error=ERR_DATE_TO_BEFORE_DATE_FROM)
    if not range_within_cap(date_from, fim):
        return WindowResult(error=ERR_RANGE_TOO_LONG)
    return WindowResult(window=TargetWindow(date_from=date_from, date_to=fim, create_until=fim))


def days_to_materialize(window: TargetWindow, today: date, existing_days: Any) -> tuple[date, ...]:
    """Dias da janela que a materialização escreve: nunca um dia congelado; com
    meta existente, sempre; sem meta, só até `window.create_until`."""
    existentes = set(existing_days or ())
    return tuple(
        dia
        for dia in window.days()
        if not is_target_frozen(dia, today) and (dia in existentes or dia <= window.create_until)
    )


@dataclass(frozen=True)
class SessionFacts:
    """Uma sessão de treino CONCLUÍDA do dia, como a api-core a lê:
    `activities.calories_kcal` (qualquer proveniência) e a duração em segundos."""

    calories_kcal: Any = None
    duration_seconds: Any = None
    # Horário de início (`activities.started_at`, local naive): deduplica a sessão contra as atividades do Intervals.
    start: Optional[datetime] = None
    # Correção manual da atividade do Intervals vinculada (`activity_intervals_link`): ver `ee.SessionKcal.correction`.
    correction: Optional[ActivityCorrection] = None
    # #643, só o modo NEAT lê: séries executadas, duração da atividade vinculada do relógio e se a kcal foi digitada à
    # mão (`calories_source.resolve_calories_source` == manual, resolvido por quem lê o banco).
    sets: tuple[strength_energy.StrengthSet, ...] = ()
    watch_duration_seconds: Any = None
    manual_kcal: bool = False

    def to_dict(self) -> dict[str, Any]:
        dados: dict[str, Any] = {
            "calories_kcal": positive_number(self.calories_kcal),
            "duration_seconds": positive_number(self.duration_seconds),
        }
        if self.start is not None:
            dados["start"] = self.start.isoformat()
        if self.correction is not None:
            dados["correction"] = self.correction.to_dict()
        if self.sets:
            dados["sets"] = [asdict(serie) for serie in self.sets]
        if positive_number(self.watch_duration_seconds) is not None:
            dados["watch_duration_seconds"] = positive_number(self.watch_duration_seconds)
        if self.manual_kcal:
            dados["manual_kcal"] = True
        return dados


def _minutes(seconds: Any) -> Optional[float]:
    valor = positive_number(seconds)
    return None if valor is None else valor / SECONDS_PER_MINUTE


def session_kcal_of(facts: SessionFacts) -> ee.SessionKcal:
    """`SessionFacts` -> a sessão do motor de gasto (também a entrada de `strength_energy.recent_density`)."""
    return ee.SessionKcal(
        calories_kcal=facts.calories_kcal,
        duration_min=_minutes(facts.duration_seconds),
        start=facts.start,
        correction=facts.correction,
        sets=tuple(facts.sets),
        watch_duration_min=_minutes(facts.watch_duration_seconds),
        manual_kcal=facts.manual_kcal,
    )


def _sum_if_all(values: Sequence[Optional[float]]) -> Optional[float]:
    if not values or any(valor is None for valor in values):
        return None
    return float(sum(valor for valor in values if valor is not None))


def day_context_for(
    day: date,
    today: date,
    sessions: Sequence[SessionFacts] = (),
    extra_activities: Sequence[ee.ExtraActivity] = (),
    intervals_in_sync: Optional[bool] = None,
    energy_estimate: Optional[adaptive_energy.DayEnergyEstimate] = None,
    energy_history_unavailable: bool = False,
    phase_kind: Optional[PhaseKind] = None,
    planned_training: Optional[PlannedTraining] = None,
    imported_activities_today: int = 0,
    steps: Optional[neat_mod.StepsInput] = None,
) -> DayContext:
    """Contexto do dia para a materialização. `planned_training` (#385 L95a): o retrato de hoje; só entra no contexto
    quando `adaptive_energy.planned_training_applies` (hoje e sem treino realizado: sessão concluída ou atividade importada
    do Intervals que conta, ADR 0059). `imported_activities_today` = a contagem ÚNICA das que contam no dia, feita pelo dono
    (`activity_energy`) e entregue pelo serviço em TODOS os modos (aqui nada é recontado); nunca muda `is_training_day`. `energy_estimate` só vale no plano adaptativo (o serviço a monta com
    `adaptive_energy.estimate_for_day` e passa aqui; fica fora do `to_dict`/hash dos demais).

    - Dia FUTURO (`day > today`): treino desconhecido -> dia sem treino com
      `training_known=False` (limitação `LIMIT_TRAINING_UNKNOWN_FUTURE_DAY`).
    - Até hoje: há treino quando há sessão concluída no dia. A kcal do dia é somada POR SESSÃO
      (`energy_expenditure.resolve_sessions_kcal`): informada onde houver e MET só da duração das sessões sem kcal
      (dia misto = parcialmente estimado). Os campos `training_kcal_reported`/`training_duration_min` seguem com a
      regra antiga (soma só quando TODAS têm) para quem ainda os lê.
    - `extra_activities` (cardio, caminhada do Intervals): vão no contexto sem mexer em `is_training_day` nem na
      kcal/duração do treino; só somam ao gasto (`compute_daily_target`). Dia futuro não as tem.
    - `phase_kind` (#385 L93c1): a fase do dia resolvida pelo dono `phases.phase_kind_for_day` (refeed/diet break);
      vale também no dia futuro. Em `MAINTENANCE_KCAL_PHASES` o dia vai para a manutenção (`compute_daily_target`);
      com o ciclo de carbo ligado, o refeed é só um dia em manutenção (nenhuma regra extra de carbo aqui).
    """
    if day > today:
        return DayContext(
            day=day, is_training_day=False, training_known=False, intervals_in_sync=intervals_in_sync,
            energy_estimate=energy_estimate, energy_history_unavailable=energy_history_unavailable,
            phase_kind=phase_kind, steps=steps, strength_model=steps is not None,
        )
    extras = tuple(extra_activities)
    if not sessions:
        previsto = (
            planned_training
            if adaptive_energy.planned_training_applies(day, today, False, imported_activities_today) else None
        )
        return DayContext(
            day=day, extra_activities=extras, intervals_in_sync=intervals_in_sync, energy_estimate=energy_estimate,
            energy_history_unavailable=energy_history_unavailable, phase_kind=phase_kind, planned_training=previsto,
            steps=steps, strength_model=steps is not None,
        )
    kcal = _sum_if_all([positive_number(sessao.calories_kcal) for sessao in sessions])
    segundos = _sum_if_all([positive_number(sessao.duration_seconds) for sessao in sessions])
    por_sessao = tuple(session_kcal_of(sessao) for sessao in sessions)
    return DayContext(
        day=day,
        is_training_day=True,
        training_sessions=por_sessao,
        training_kcal_reported=kcal,
        training_duration_min=None if segundos is None else segundos / SECONDS_PER_MINUTE,
        extra_activities=extras,
        intervals_in_sync=intervals_in_sync,
        energy_estimate=energy_estimate,
        energy_history_unavailable=energy_history_unavailable,
        phase_kind=phase_kind,
        steps=steps,
        strength_model=steps is not None,
    )


# Limitações que são DADO DO SUJEITO faltando (o que o admin/PT ou o aluno
# precisam preencher). As derivadas (`missing_bmr`, `missing_tdee`,
# `missing_kcal`) ficam de fora: são consequência destas.
SUBJECT_DATA_LIMITATIONS: Final[tuple[str, ...]] = (
    bmr_mod.LIMIT_MISSING_SEX,
    bmr_mod.LIMIT_SEX_OTHER_REQUIRES_FFM,
    bmr_mod.LIMIT_MISSING_HEIGHT,
    bmr_mod.LIMIT_MISSING_WEIGHT,
    bmr_mod.LIMIT_MISSING_AGE,
    bmr_mod.LIMIT_MISSING_FFM,
    ee.LIMIT_MISSING_ACTIVITY_LEVEL,
    strategy_mod.LIMIT_MISSING_FAT_MASS,
    macros_mod.LIMIT_MISSING_PROTEIN_BASIS,
)


def missing_subject_data(target: DailyTarget) -> tuple[str, ...]:
    """Dados do sujeito que impedem a meta (vazio quando a meta é calculável).
    Meta não calculável sem nenhum código desta lista devolve as limitações
    todas: o 422 nunca sai sem motivo."""
    if target.computable:
        return ()
    faltas = tuple(codigo for codigo in SUBJECT_DATA_LIMITATIONS if codigo in target.limitations)
    return faltas or target.limitations


# ---------------------------------------------------------------------------
# Diário (L4): meta do dia lido pelo diário, inclusive o dia que congelou sem meta
# ---------------------------------------------------------------------------

LIMIT_TARGET_BACKFILLED = "target_backfilled"
LIMIT_TARGET_FUTURE_BEYOND_WEEK = "target_future_beyond_week"
BACKFILL_KIND: Final[str] = "backfill_after_freeze"


class TargetAction(str, Enum):
    """O que o diário faz com a meta de um dia (`diary_target_action`)."""

    READ = "read"  # congelada e gravada: só lê
    MATERIALIZE = "materialize"  # não congelada: fluxo normal (cria/atualiza)
    BACKFILL = "backfill"  # congelada SEM meta: calcula e grava uma vez
    SKIP = "skip"  # futura além da semana atual, sem meta: não cria


def diary_target_action(day: date, today: date, has_target: bool) -> TargetAction:
    """Decisão por dia (R8). `today` é o dia civil do ALUNO."""
    if is_target_frozen(day, today):
        return TargetAction.READ if has_target else TargetAction.BACKFILL
    if has_target or day <= week_days(today)[-1]:
        return TargetAction.MATERIALIZE
    return TargetAction.SKIP


def diary_window(days: Iterable[date], today: date) -> Optional[TargetWindow]:
    """Janela de materialização dos dias `MATERIALIZE` do diário: atualiza as
    metas existentes e cria só até o fim da semana atual (como `week_window`)."""
    dias = sorted(set(days))
    if not dias:
        return None
    fim_da_semana = week_days(today)[-1]
    return TargetWindow(date_from=dias[0], date_to=dias[-1], create_until=min(dias[-1], fim_da_semana))


def diary_target_notice(action: TargetAction) -> tuple[str, ...]:
    """Aviso do diário quando a meta do dia não é criada (dia além da semana)."""
    return (LIMIT_TARGET_FUTURE_BEYOND_WEEK,) if action == TargetAction.SKIP else ()


def backfill_limitations(target: DailyTarget) -> tuple[str, ...]:
    """Limitações gravadas numa meta calculada depois do congelamento."""
    return _unique(target.limitations, (LIMIT_TARGET_BACKFILLED,))


def backfill_marker(today: date) -> dict[str, Any]:
    """Marca da meta retroativa nas entradas gravadas (`inputs_json.materialization`)."""
    return {"kind": BACKFILL_KIND, "computed_on": today.isoformat()}


def was_backfilled(limitations: Any) -> bool:
    return LIMIT_TARGET_BACKFILLED in tuple(limitations or ())


# --- Faixa do balanço planejado com a incerteza do gasto (#547, adaptive-v5.2) --------------------------------------
# Balanço = gasto do dia − meta (POSITIVO = déficit; o oposto de `DailyTarget.kcal_delta`). Com o gasto ± a incerteza
# do gasto observado (`observed_uncertainty_kcal`, aproximação de 1 EP), a faixa diz se o sentido do plano se sustenta.
# Folga X = `strategy.MAINT_TOLERANCE_SHARE` × gasto do dia: a MESMA banda de manutenção do dono `strategy`
# (`maintenance_band`), sem constante nova. Sentido do dia: o da estratégia, exceto em `MAINTENANCE_KCAL_PHASES`
# (refeed/diet break), em que a meta do dia é de manutenção. Manutenção (plano ou fase): o status é sempre `ok`
# (nunca `crosses` nem `near_maintenance`); a faixa segue devolvida para exibição.
BALANCE_RANGE_OK: Final[str] = "ok"
BALANCE_RANGE_NEAR_MAINTENANCE: Final[str] = "near_maintenance"
BALANCE_RANGE_CROSSES: Final[str] = "crosses"


@dataclass(frozen=True)
class BalanceRange:
    """Faixa de (gasto − meta) com o gasto ± incerteza; `direction` = sentido efetivo do dia."""

    low_kcal: float
    high_kcal: float
    status: str
    direction: strategy_mod.Strategy
    tolerance_kcal: float

    def to_dict(self) -> dict[str, Any]:
        digitos = adaptive_energy.ROUNDING_DIGITS_PUBLIC
        return {
            "low_kcal": round(self.low_kcal, digitos),
            "high_kcal": round(self.high_kcal, digitos),
            "status": self.status,
            "direction": self.direction.value,
            "tolerance_kcal": round(self.tolerance_kcal, digitos),
        }


def target_balance_range(
    kcal_target: Any, tdee_kcal: Any, uncertainty_kcal: Any, strategy: Any, phase_kind: Any = None
) -> Optional[BalanceRange]:
    """Faixa do balanço planejado do dia. `None` sem meta, sem gasto ou sem incerteza (plano não adaptativo)."""
    meta, gasto = positive_number(kcal_target), positive_number(tdee_kcal)
    try:
        incerteza = None if uncertainty_kcal is None else float(uncertainty_kcal)
        sentido = strategy_mod.Strategy(strategy)
        fase = None if phase_kind is None else PhaseKind(phase_kind)
    except (TypeError, ValueError):
        return None
    if meta is None or gasto is None or incerteza is None or not incerteza >= 0.0:
        return None
    if fase in MAINTENANCE_KCAL_PHASES:
        sentido = strategy_mod.Strategy.MAINTENANCE
    baixo, alto = gasto - incerteza - meta, gasto + incerteza - meta
    folga = strategy_mod.MAINT_TOLERANCE_SHARE * gasto
    if sentido == strategy_mod.Strategy.CUTTING:
        desfavoravel = baixo  # déficit: a ponta de menor déficit é a que pode virar superávit
    elif sentido == strategy_mod.Strategy.BULKING:
        desfavoravel = -alto  # superávit: o balanço é negativo; a ponta de menor superávit pode virar déficit
    else:  # manutenção: a faixa é só exibida; nunca avisa (decisão do usuário: aviso dispararia na maioria dos dias)
        return BalanceRange(baixo, alto, BALANCE_RANGE_OK, sentido, folga)
    if desfavoravel < 0.0:
        status = BALANCE_RANGE_CROSSES
    elif desfavoravel < folga:
        status = BALANCE_RANGE_NEAR_MAINTENANCE
    else:
        status = BALANCE_RANGE_OK
    return BalanceRange(baixo, alto, status, sentido, folga)
