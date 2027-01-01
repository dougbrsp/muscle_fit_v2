"""Calendário de fases: bulking / cutting / manutenção, pausas de dieta e refeeds.

Dono único (mapa `docs/motores/FONTES_DA_VERDADE.md` §3.7; guarda
`api/tests/unit/test_guarda_fontes_da_verdade.py`, padrão `pausa_dieta`).
Plano: `docs/nutricao/PLANO_NUTRICAO_2026-10-14.md` §3.3, §3.4 e §7.

- MATADOR (Byrne 2018): 2 semanas de déficit / 2 semanas de manutenção.
- ICECAP (Peos 2021): 3 semanas de déficit / 1 semana de manutenção.
- Refeed de carboidrato (Campbell 2020): 2 dias por semana, na manutenção.
- Cutting contínuo acima de `MAX_CUT_WEEKS_WITHOUT_BREAK` semanas vira AVISO
  no calendário proposto (o admin/PT decide a pausa).
- Parada sugerida por % de gordura (decisão D-C, default editável no plano):
  bulking até H 15% / M 25%; cutting até H 10% / M 18%. `Sex.OTHER` sem default.
- Projeção até o alvo (N1): `project_goal`. O ritmo é % do peso por semana,
  composto (o peso muda, o ritmo em kg também): semanas = ln(alvo/atual) /
  ln(1 ∓ ritmo). Para alvo de %G, o peso final supõe a MLG atual constante
  (`target_weight_for_body_fat`). No cutting esse é o MAIOR peso que cumpre o alvo: se a MLG
  cair, o peso final real é MENOR (100 kg a 25% com alvo de 15%: 88,2 kg com MLG constante,
  84,7 kg se a MLG cair para 72 kg). No bulking é o MENOR peso que cumpre o alvo: se a MLG
  crescer, o real é maior. Nos dois casos falta mais peso a mudar do que o calculado, então o
  prazo é OTIMISTA (limite inferior; o real tende a ser maior). O resultado carrega
  `is_minimum_estimate` (só quando projetado) e o motivo `projection_lean_mass_constant`.
  Sem dado não há número: devolve o motivo.

O motor PROPÕE o calendário; admin/PT publica (decisão D4). Tudo em datas
civis; a data de início é argumento (sem relógio).

Módulo PURO: sem banco, sem FastAPI, sem I/O.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import Enum
from typing import Any, Final, Mapping, Optional, Sequence

from .anthropometrics import WEIGHT_KG_RANGE, Sex, positive_number
from .body_composition import PERCENT, body_fat_is_valid, ffm_kg, target_weight_for_body_fat
from .energy_density import DAYS_PER_WEEK
from .strategy import Strategy, StrategyParams, weekly_rate_share_for, weekly_rate_share_range_for

MATADOR_ON_WEEKS: Final[int] = 2
MATADOR_OFF_WEEKS: Final[int] = 2
ICECAP_ON_WEEKS: Final[int] = 3
ICECAP_OFF_WEEKS: Final[int] = 1
REFEED_DAYS_PER_WEEK_DEFAULT: Final[int] = 2
MAX_CUT_WEEKS_WITHOUT_BREAK: Final[int] = 8

# Decisão D-C: % de gordura em que o motor sugere parar (default editável).
BULK_STOP_BODY_FAT_PERCENT: Final[Mapping[Sex, float]] = {Sex.MALE: 15.0, Sex.FEMALE: 25.0}
CUT_STOP_BODY_FAT_PERCENT: Final[Mapping[Sex, float]] = {Sex.MALE: 10.0, Sex.FEMALE: 18.0}

# Projeção: tolerâncias para dizer "no alvo" (default de desenho): 0,1 kg é a resolução
# de uma balança doméstica; 0,5 ponto percentual é a ordem do erro de bioimpedância. Em cutting e bulking a folga
# de %G só vale além da meta: antes dela ainda há caminho, e o alvo segue projetado (#750).
PROJECTION_WEIGHT_TOLERANCE_KG: Final[float] = 0.1
PROJECTION_BODY_FAT_TOLERANCE_PERCENT: Final[float] = 0.5
# Horizonte máximo da projeção: 10 anos (default de desenho); além disso o prazo não é informação útil.
PROJECTION_MAX_WEEKS: Final[float] = 520.0

REASON_MISSING_WEIGHT = "projection_missing_weight"
REASON_MISSING_BODY_FAT = "projection_missing_body_fat"
REASON_MISSING_TARGET = "projection_missing_target"
REASON_TWO_TARGETS = "projection_two_targets"
REASON_INVALID_TARGET = "projection_invalid_target"
REASON_MISSING_RATE = "projection_missing_rate"
REASON_MISSING_START = "projection_missing_start"
REASON_START_WRONG_SIDE = "projection_start_on_wrong_side"
REASON_MISSING_TARGET_WEIGHT = "projection_missing_target_weight"
REASON_BEYOND_HORIZON = "projection_beyond_horizon"
REASON_LEAN_MASS_CONSTANT = "projection_lean_mass_constant"
REASON_TREND_PAST_TARGET_WEIGHT = "projection_trend_past_target_weight"
REASON_RATE_OUTSIDE_RANGE = "projection_rate_outside_range"
REASON_TARGET_AGAINST_STRATEGY = "projection_target_against_strategy"
REASON_TARGET_MOVES_WITHOUT_STRATEGY = "projection_maintenance_with_distant_target"

WARN_EXCEEDS_MAX_CUT_WEEKS = "exceeds_max_cut_weeks_without_break"
LIMIT_WEEKS_NOT_POSITIVE = "weeks_must_be_positive"


class PhaseKind(str, Enum):
    CUTTING = "cutting"
    BULKING = "bulking"
    MAINTENANCE = "maintenance"
    DIET_BREAK = "diet_break"
    REFEED = "refeed"


class GoalKind(str, Enum):
    WEIGHT = "weight"
    BODY_FAT = "body_fat"


class ProjectionStatus(str, Enum):
    PROJECTED = "projected"
    GOAL_REACHED = "goal_reached"
    INCOHERENT = "incoherent_with_strategy"
    INSUFFICIENT_DATA = "insufficient_data"


class BreakProtocol(str, Enum):
    NONE = "none"
    MATADOR = "matador"
    ICECAP = "icecap"


BREAK_PROTOCOL_WEEKS: Final[Mapping[BreakProtocol, tuple[int, int]]] = {
    BreakProtocol.MATADOR: (MATADOR_ON_WEEKS, MATADOR_OFF_WEEKS),
    BreakProtocol.ICECAP: (ICECAP_ON_WEEKS, ICECAP_OFF_WEEKS),
}

PHASE_FOR_STRATEGY: Final[Mapping[Strategy, PhaseKind]] = {
    Strategy.CUTTING: PhaseKind.CUTTING,
    Strategy.BULKING: PhaseKind.BULKING,
    Strategy.MAINTENANCE: PhaseKind.MAINTENANCE,
}

# Fases em que o alvo calórico do dia é o de manutenção.
MAINTENANCE_KCAL_PHASES: Final[frozenset[PhaseKind]] = frozenset(
    {PhaseKind.MAINTENANCE, PhaseKind.DIET_BREAK, PhaseKind.REFEED}
)


@dataclass(frozen=True)
class PhaseBlock:
    """Bloco contínuo de dias de uma fase (`end` inclusivo)."""

    kind: PhaseKind
    start: date
    end: date
    index: int

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    def contains(self, day: date) -> bool:
        return self.start <= day <= self.end

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind.value,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "index": self.index,
            "days": self.days,
        }


@dataclass(frozen=True)
class PhaseCalendar:
    blocks: tuple[PhaseBlock, ...]
    protocol: BreakProtocol
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "blocks": [b.to_dict() for b in self.blocks],
            "protocol": self.protocol.value,
            "warnings": list(self.warnings),
        }


def _block(kind: PhaseKind, start: date, weeks: int, index: int) -> PhaseBlock:
    return PhaseBlock(kind=kind, start=start, end=start + timedelta(days=weeks * DAYS_PER_WEEK - 1), index=index)


def propose_calendar(
    strategy: Strategy, start_date: date, weeks: int, protocol: BreakProtocol = BreakProtocol.NONE
) -> PhaseCalendar:
    """Blocos semanais a partir de `start_date`. Só o cutting alterna com
    pausas (MATADOR/ICECAP); bulking e manutenção são um bloco só."""
    if weeks <= 0:
        raise ValueError(LIMIT_WEEKS_NOT_POSITIVE)
    fase = PHASE_FOR_STRATEGY[strategy]
    if strategy != Strategy.CUTTING or protocol == BreakProtocol.NONE:
        bloco = _block(fase, start_date, weeks, 0)
        avisos: tuple[str, ...] = ()
        if strategy == Strategy.CUTTING and weeks > MAX_CUT_WEEKS_WITHOUT_BREAK:
            avisos = (WARN_EXCEEDS_MAX_CUT_WEEKS,)
        return PhaseCalendar(blocks=(bloco,), protocol=BreakProtocol.NONE, warnings=avisos)

    on_weeks, off_weeks = BREAK_PROTOCOL_WEEKS[protocol]
    blocos: list[PhaseBlock] = []
    restante = weeks
    inicio = start_date
    indice = 0
    em_deficit = True
    while restante > 0:
        duracao = min(on_weeks if em_deficit else off_weeks, restante)
        blocos.append(_block(PhaseKind.CUTTING if em_deficit else PhaseKind.DIET_BREAK, inicio, duracao, indice))
        inicio = inicio + timedelta(days=duracao * DAYS_PER_WEEK)
        restante -= duracao
        indice += 1
        em_deficit = not em_deficit
    return PhaseCalendar(blocks=tuple(blocos), protocol=protocol)


def phase_for_date(blocks: Sequence[PhaseBlock], day: date) -> Optional[PhaseBlock]:
    for bloco in blocks:
        if bloco.contains(day):
            return bloco
    return None


def refeed_dates(blocks: Sequence[PhaseBlock], weekdays: Sequence[int]) -> tuple[date, ...]:
    """Dias de refeed: dentro dos blocos de CUTTING, os dias da semana pedidos
    (0 = segunda … 6 = domingo; tipicamente `REFEED_DAYS_PER_WEEK_DEFAULT` dias)."""
    escolhidos = {int(d) for d in weekdays}
    datas: list[date] = []
    for bloco in blocks:
        if bloco.kind != PhaseKind.CUTTING:
            continue
        dia = bloco.start
        while dia <= bloco.end:
            if dia.weekday() in escolhidos:
                datas.append(dia)
            dia += timedelta(days=1)
    return tuple(datas)


# Fases que um período com data (ou o padrão do plano) pode impor a um dia (#385 L93c1). Decisão do usuário: refeed e
# diet break por PADRÃO no plano e por PERÍODOS com data; o período com data prevalece sobre o padrão.
DAY_PHASE_KINDS: Final[frozenset[PhaseKind]] = frozenset({PhaseKind.REFEED, PhaseKind.DIET_BREAK})


# Teto de dias de refeed por semana no padrão do plano (#385 L93c2; default de desenho = o típico do protocolo).
MAX_REFEED_WEEKDAYS: Final[int] = REFEED_DAYS_PER_WEEK_DEFAULT
# Separador da coluna `nutrition_plans.refeed_weekdays` (128), ex.: "5,6".
REFEED_WEEKDAYS_SEPARATOR: Final[str] = ","
ERR_REFEED_WEEKDAY_INVALID = "refeed_weekday_invalid"
ERR_REFEED_WEEKDAY_REPEATED = "refeed_weekday_repeated"
ERR_REFEED_WEEKDAYS_TOO_MANY = "refeed_weekdays_too_many"


def parse_refeed_weekdays(raw: Any) -> tuple[tuple[int, ...], Optional[str]]:
    """Dias de refeed do payload (lista) ou da coluna (texto "5,6"): `None`/vazio = nenhum. Devolve os dias ORDENADOS
    (mesmo texto e mesmo hash para "6,5" e "5,6") e o código de erro (dia fora de 0..6 ou não inteiro, repetido,
    mais de `MAX_REFEED_WEEKDAYS`); com erro, os dias voltam vazios."""
    if raw is None:
        return (), None
    if isinstance(raw, str):
        partes: Sequence[Any] = [p.strip() for p in raw.split(REFEED_WEEKDAYS_SEPARATOR) if p.strip()]
        try:
            itens: list[Any] = [int(p) for p in partes]
        except ValueError:
            return (), ERR_REFEED_WEEKDAY_INVALID
    elif isinstance(raw, (list, tuple)):
        itens = list(raw)
    else:
        return (), ERR_REFEED_WEEKDAY_INVALID
    if any(isinstance(d, bool) or not isinstance(d, int) or not 0 <= d < DAYS_PER_WEEK for d in itens):
        return (), ERR_REFEED_WEEKDAY_INVALID
    if len(set(itens)) != len(itens):
        return (), ERR_REFEED_WEEKDAY_REPEATED
    if len(itens) > MAX_REFEED_WEEKDAYS:
        return (), ERR_REFEED_WEEKDAYS_TOO_MANY
    return tuple(sorted(itens)), None


def format_refeed_weekdays(weekdays: Sequence[int]) -> Optional[str]:
    """Texto gravado na coluna `refeed_weekdays` (NULL sem dias)."""
    return REFEED_WEEKDAYS_SEPARATOR.join(str(d) for d in weekdays) or None


@dataclass(frozen=True)
class PhasePattern:
    """Padrão do plano: protocolo de diet break (só alterna no cutting, `propose_calendar`) e dias da semana de refeed
    (0 = segunda … 6 = domingo; só nos blocos de CUTTING, `refeed_dates`)."""

    strategy: Strategy
    protocol: BreakProtocol = BreakProtocol.NONE
    refeed_weekdays: tuple[int, ...] = ()


@dataclass(frozen=True)
class PhasePeriod:
    """Período com data (`start`/`end` inclusivos) de refeed ou diet break."""

    kind: PhaseKind
    start: date
    end: date
    training_expected: Optional[bool] = None  # #695: resposta a "vai treinar nesses dias?" (None = não informado)


def period_is_over(period: PhasePeriod, today: date, cancelled: bool = False) -> bool:
    """Encerrado = cancelado ou terminou antes de `today` (o dia do fim ainda conta como ativo). Dono da regra (#595)."""
    return bool(cancelled) or period.end < today


# Duração máxima (dias, inclusivos) de um período com data (#385 L93c2; defaults de desenho: refeed curto, diet break
# de até 4 semanas).
MAX_REFEED_PERIOD_DAYS: Final[int] = 3
MAX_DIET_BREAK_PERIOD_DAYS: Final[int] = 28
MAX_PERIOD_DAYS: Final[Mapping[PhaseKind, int]] = {
    PhaseKind.REFEED: MAX_REFEED_PERIOD_DAYS,
    PhaseKind.DIET_BREAK: MAX_DIET_BREAK_PERIOD_DAYS,
}
ERR_PHASE_PERIOD_KIND_INVALID = "phase_period_kind_invalid"
ERR_PHASE_PERIOD_END_BEFORE_START = "phase_period_end_before_start"
ERR_REFEED_PERIOD_TOO_LONG = "refeed_period_too_long"
ERR_DIET_BREAK_PERIOD_TOO_LONG = "diet_break_period_too_long"
ERR_PHASE_PERIOD_OVERLAP = "phase_period_overlap"
_ERR_TOO_LONG: Final[Mapping[PhaseKind, str]] = {
    PhaseKind.REFEED: ERR_REFEED_PERIOD_TOO_LONG,
    PhaseKind.DIET_BREAK: ERR_DIET_BREAK_PERIOD_TOO_LONG,
}


def validate_phase_period(kind: Any, starts_on: date, ends_on: date) -> tuple[Optional[PhasePeriod], Optional[str]]:
    """Período com data pedido: tipo em `DAY_PHASE_KINDS`, fim >= início e duração (inclusiva) até `MAX_PERIOD_DAYS`
    do tipo. Devolve o período ou o código de erro (rótulo em `labels.LIMITATION_LABELS`)."""
    try:
        fase = PhaseKind(kind)
    except ValueError:
        return None, ERR_PHASE_PERIOD_KIND_INVALID
    if fase not in DAY_PHASE_KINDS:
        return None, ERR_PHASE_PERIOD_KIND_INVALID
    if ends_on < starts_on:
        return None, ERR_PHASE_PERIOD_END_BEFORE_START
    if (ends_on - starts_on).days + 1 > MAX_PERIOD_DAYS[fase]:
        return None, _ERR_TOO_LONG[fase]
    return PhasePeriod(fase, starts_on, ends_on), None


def periods_overlap(a: PhasePeriod, b: PhasePeriod) -> bool:
    """Dois períodos (datas inclusivas) dividem ao menos um dia, qualquer que seja o tipo."""
    return a.start <= b.end and b.start <= a.end


def period_for_day(day: date, periods: Sequence[PhasePeriod]) -> Optional[PhasePeriod]:
    """O período com data que decide a fase do dia: o primeiro da sequência que o contém."""
    return next((p for p in periods if p.kind in DAY_PHASE_KINDS and p.start <= day <= p.end), None)


def phase_kind_for_day(
    day: date,
    pattern: Optional[PhasePattern] = None,
    anchor: Optional[date] = None,
    periods: Sequence[PhasePeriod] = (),
) -> Optional[PhaseKind]:
    """Fase especial do dia (REFEED / DIET_BREAK) ou None (dia comum da estratégia do plano). Regra ÚNICA consumida
    pela meta (`daily_target.day_context_for`) e pelo estimador (`adaptive_energy.DayInput.phase_kind`).

    - Período com data que contém o dia vence o padrão (o primeiro da sequência, se houver sobreposição).
    - Padrão: calendário de `propose_calendar` a partir de `anchor` (início da sequência de planos publicados com a
      mesma estratégia e o mesmo protocolo; republicar o plano NÃO reinicia o protocolo). Bloco de DIET_BREAK -> DIET_BREAK; dia de refeed
      dentro de bloco de CUTTING -> REFEED. Dia antes da âncora ou sem âncora -> None.
    - Dia de cutting comum devolve None (a estratégia do plano já o define; o contexto do dia não muda)."""
    periodo = period_for_day(day, periods)
    if periodo is not None:
        return periodo.kind
    if pattern is None or anchor is None or day < anchor:
        return None
    semanas = (day - anchor).days // DAYS_PER_WEEK + 1
    bloco = phase_for_date(propose_calendar(pattern.strategy, anchor, semanas, pattern.protocol).blocks, day)
    if bloco is None:
        return None
    if bloco.kind == PhaseKind.DIET_BREAK:
        return PhaseKind.DIET_BREAK
    if day in refeed_dates((bloco,), pattern.refeed_weekdays):
        return PhaseKind.REFEED
    return None


@dataclass(frozen=True)
class PhaseInputs:
    """Entradas da fase do dia de UM usuário (#385 L93c2): os planos publicados (`plan.PublishedPlanRef`), o padrão de
    cada um por `plan_id` e os períodos com data. O MESMO objeto vai à meta e ao estimador (nunca divergem)."""

    plans: tuple[Any, ...] = ()
    patterns: Mapping[int, PhasePattern] = field(default_factory=dict)
    periods: tuple[PhasePeriod, ...] = ()


def _sequence_key(patterns: Mapping[int, PhasePattern], plan_id: int) -> Optional[tuple[Strategy, BreakProtocol]]:
    padrao = patterns.get(plan_id)
    return None if padrao is None else (padrao.strategy, padrao.protocol)


def strategy_anchor(refs: Sequence[Any], patterns: Mapping[int, PhasePattern], day: date) -> Optional[date]:
    """Início da sequência contínua de planos com a mesma estratégia E o mesmo protocolo (`PhasePattern.protocol`) do
    plano vigente em `day` (vigência pelo dono `plan.plan_in_force`): republicar ou aceitar check-in com o mesmo padrão
    NÃO reinicia o protocolo; padrão novo ou trocado reinicia na `effective_from` desse plano. Sem plano vigente: None.
    Só conta quem de fato vigorou (o substituído no mesmo `effective_from` não quebra a sequência)."""
    from .plan import plan_in_force  # local: plan.py importa este módulo no topo (ciclo)

    vigente = plan_in_force(refs, day)
    if vigente is None:
        return None
    chave = _sequence_key(patterns, vigente.plan_id)
    ancora = vigente.effective_from
    inicios = sorted({r.effective_from for r in refs if r.effective_from < ancora}, reverse=True)
    for inicio in inicios:
        anterior = plan_in_force(refs, inicio)
        if anterior is None or _sequence_key(patterns, anterior.plan_id) != chave:
            break
        ancora = inicio
    return ancora


def phase_kind_for(day: date, inputs: Optional[PhaseInputs]) -> Optional[PhaseKind]:
    """Fase do dia pelas entradas do usuário: padrão do plano VIGENTE no dia, âncora `strategy_anchor` e períodos,
    resolvidos por `phase_kind_for_day`. `inputs` None = sem fase (dia comum)."""
    if inputs is None:
        return None
    from .plan import plan_in_force  # local: ciclo com plan.py

    ref = plan_in_force(inputs.plans, day)
    padrao = None if ref is None else inputs.patterns.get(ref.plan_id)
    ancora = None
    if padrao is not None:
        ancora = strategy_anchor(inputs.plans, inputs.patterns, day)
    return phase_kind_for_day(day, padrao, ancora, inputs.periods)


def training_expected_for(day: date, inputs: Optional[PhaseInputs]) -> Optional[bool]:
    """#695: a resposta do período que decide a fase do dia; fase vinda do padrão do plano = não informado. É a
    resposta CRUA; a conta do dia usa `effective_training_expected`."""
    periodo = None if inputs is None else period_for_day(day, inputs.periods)
    return None if periodo is None else periodo.training_expected


# #695: fases que supõem treino quando não há resposta (pausa de dieta é manutenção, sem corte). O refeed fica na #673.
PHASES_ASSUMING_TRAINING: Final[frozenset[PhaseKind]] = frozenset({PhaseKind.DIET_BREAK})


def effective_training_expected(day: date, inputs: Optional[PhaseInputs]) -> Optional[bool]:
    """#695: o que vale na conta do dia: a resposta do período ou, sem ela, True nas fases de
    `PHASES_ASSUMING_TRAINING` (período ou protocolo do plano)."""
    resposta = training_expected_for(day, inputs)
    if resposta is None and phase_kind_for(day, inputs) in PHASES_ASSUMING_TRAINING:
        return True
    return resposta


def stop_body_fat_default(strategy: Strategy, sex: Optional[Sex]) -> Optional[float]:
    """% de gordura sugerido para encerrar a fase (D-C). Manutenção/OTHER -> None."""
    if sex is None:
        return None
    if strategy == Strategy.BULKING:
        return BULK_STOP_BODY_FAT_PERCENT.get(sex)
    if strategy == Strategy.CUTTING:
        return CUT_STOP_BODY_FAT_PERCENT.get(sex)
    return None


def resolve_stop_body_fat(
    strategy: Strategy, sex: Optional[Sex], plan_goal: Any = None
) -> tuple[Optional[float], bool]:
    """%G de parada efetivo (D-C): o do plano quando definido; senão o default
    do motor para a estratégia e o sexo. Devolve `(valor, veio_do_default)`;
    sem plano nem default (manutenção, sexo OTHER/None) -> `(None, False)`."""
    if plan_goal is not None:
        return float(plan_goal), False
    padrao = stop_body_fat_default(strategy, sex)
    return padrao, padrao is not None


def should_stop(strategy: Strategy, body_fat_percent: Any, stop_at_percent: Any) -> Optional[bool]:
    """Bulking para ao ATINGIR o teto de %G; cutting, ao atingir o piso."""
    if body_fat_percent is None or stop_at_percent is None:
        return None
    atual = float(body_fat_percent)
    limite = float(stop_at_percent)
    if strategy == Strategy.BULKING:
        return atual >= limite
    if strategy == Strategy.CUTTING:
        return atual <= limite
    return None


# ---------------------------------------------------------------------------
# Projeção até o alvo de peso ou de % de gordura (N1)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GoalProjection:
    """Projeção até o alvo. `current`/`target` na unidade do alvo (kg ou %G);
    `target_weight_kg` é o peso em que o alvo se cumpre; `weeks`/`eta_date` só
    com PROJECTED (0 e a data de hoje quando já atingido); `progress_percent`
    precisa do ponto de partida (0..100). `is_minimum_estimate`: alvo de %G com a MLG
    atual suposta constante, então `weeks` é um limite inferior (prazo otimista)."""

    status: ProjectionStatus
    goal_kind: Optional[GoalKind]
    current: Optional[float] = None
    target: Optional[float] = None
    target_weight_kg: Optional[float] = None
    weeks: Optional[float] = None
    eta_date: Optional[date] = None
    progress_percent: Optional[float] = None
    weekly_rate_share: Optional[float] = None
    reasons: tuple[str, ...] = ()
    is_minimum_estimate: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status.value,
            "goal_kind": self.goal_kind.value if self.goal_kind else None,
            "current": self.current,
            "target": self.target,
            "target_weight_kg": self.target_weight_kg,
            "weeks": self.weeks,
            "eta_date": self.eta_date.isoformat() if self.eta_date else None,
            "progress_percent": self.progress_percent,
            "weekly_rate_share": self.weekly_rate_share,
            # Ritmo em % do peso por semana, pronto para a tela.
            "weekly_rate_percent": None if self.weekly_rate_share is None else self.weekly_rate_share * PERCENT,
            "reasons": list(self.reasons),
            "is_minimum_estimate": self.is_minimum_estimate,
        }


def goal_kind_of(goal_weight_kg: Any, goal_body_fat_percent: Any) -> GoalKind:
    """Tipo do alvo: peso quando há `goal_weight_kg`, senão %G (a validação de alvo único fica em `project_goal`)."""
    return GoalKind.WEIGHT if goal_weight_kg is not None else GoalKind.BODY_FAT


def _insufficient(kind: Optional[GoalKind], *reasons: str) -> GoalProjection:
    return GoalProjection(status=ProjectionStatus.INSUFFICIENT_DATA, goal_kind=kind, reasons=tuple(reasons))


def _progress_percent(start: Optional[float], current: float, target: float, wants_loss: bool) -> Optional[float]:
    """Parte do caminho já feita (0..100). Partida do lado errado do alvo (ou igual a ele)
    não define caminho: None."""
    if start is None:
        return None
    lado_certo = start > target if wants_loss else start < target
    if not lado_certo:
        return None
    avancado = (start - current) / (start - target)
    return min(max(avancado, 0.0), 1.0) * PERCENT


def _explicit_rate(value: Any, bounds: Optional[tuple[float, float]]) -> Optional[float]:
    """Ritmo informado: número finito dentro da faixa da estratégia; senão None."""
    ritmo = positive_number(value)
    if ritmo is None or bounds is None or not bounds[0] <= ritmo <= bounds[1]:
        return None
    return ritmo


def project_goal(
    params: StrategyParams,
    current_weight_kg: Any,
    goal_weight_kg: Any = None,
    goal_body_fat_percent: Any = None,
    current_body_fat_percent: Any = None,
    start_weight_kg: Any = None,
    start_body_fat_percent: Any = None,
    weekly_rate_share: Any = None,
    as_of: Optional[date] = None,
    tdee_kcal: Any = None,
    fat_mass_kg: Any = None,
    trend_weight_kg: Any = None,
) -> GoalProjection:
    """Quanto falta, em quanto tempo e quanto do caminho já foi feito.

    Exatamente um alvo (peso ou %G). O ritmo (fração do peso por semana) é o informado em
    `weekly_rate_share`, que precisa estar na faixa da estratégia (senão
    `REASON_MISSING_RATE`), ou o de `strategy.weekly_rate_share_for` (cutting: o do plano;
    bulking: o do superávit do plano quando há `tdee_kcal`, peso e `fat_mass_kg`, senão
    `BULK_WEEKLY_RATE_SHARE_PROJECTION_DEFAULT`, o literal próprio de 0,25%/semana). Manutenção não move o peso: só "atingido" (dentro da tolerância) ou
    incoerente. Em cutting e bulking, a tolerância de %G só conta além da meta (#750). Alvo do lado errado da estratégia é incoerente, salvo se o ponto de partida mostra
    que o alvo já foi ultrapassado no sentido certo. Passa de `PROJECTION_MAX_WEEKS`: sem prazo.

    #542, meta de %G: `trend_weight_kg` é só a partida do prazo e do ritmo. O peso-alvo continua derivado de
    `current_weight_kg` (última pesagem) com o % atual, pois a massa magra pareada não muda; `current`, `target` e
    `progress_percent` seguem em %. Na meta de peso o chamador já passa a tendência como `current_weight_kg`."""
    strategy = params.strategy
    tem_peso, tem_gordura = goal_weight_kg is not None, goal_body_fat_percent is not None
    if tem_peso and tem_gordura:
        return _insufficient(None, REASON_TWO_TARGETS)
    if not tem_peso and not tem_gordura:
        return _insufficient(None, REASON_MISSING_TARGET)
    kind = goal_kind_of(goal_weight_kg, goal_body_fat_percent)
    peso = positive_number(current_weight_kg)
    if peso is None:
        return _insufficient(kind, REASON_MISSING_WEIGHT)

    if kind == GoalKind.WEIGHT:
        alvo = positive_number(goal_weight_kg)
        if alvo is None or not WEIGHT_KG_RANGE[0] <= alvo <= WEIGHT_KG_RANGE[1]:
            return _insufficient(kind, REASON_INVALID_TARGET)
        atual = peso
        partida = positive_number(start_weight_kg)
        tolerancia = PROJECTION_WEIGHT_TOLERANCE_KG
        peso_alvo: Optional[float] = alvo
    else:
        if not body_fat_is_valid(goal_body_fat_percent):
            return _insufficient(kind, REASON_INVALID_TARGET)
        if current_body_fat_percent is None or not body_fat_is_valid(current_body_fat_percent):
            return _insufficient(kind, REASON_MISSING_BODY_FAT)
        alvo = float(goal_body_fat_percent)
        atual = float(current_body_fat_percent)
        partida = float(start_body_fat_percent) if body_fat_is_valid(start_body_fat_percent) else None
        tolerancia = PROJECTION_BODY_FAT_TOLERANCE_PERCENT
        # Ordem: o peso-alvo usa a última pesagem (par do %G atual); só depois `peso` vira a tendência (partida do prazo).
        peso_alvo = target_weight_for_body_fat(ffm_kg(peso, atual), alvo)
        peso = positive_number(trend_weight_kg) or peso

    def _result(status: ProjectionStatus, **extra: Any) -> GoalProjection:
        return GoalProjection(
            status=status,
            goal_kind=kind,
            current=atual,
            target=alvo,
            target_weight_kg=peso_alvo,
            is_minimum_estimate=kind == GoalKind.BODY_FAT and status == ProjectionStatus.PROJECTED,
            **extra,
        )

    def _reached() -> GoalProjection:
        return _result(ProjectionStatus.GOAL_REACHED, weeks=0.0, eta_date=as_of, progress_percent=PERCENT)

    folga = atual - alvo  # > 0: acima do alvo
    quer_perder = strategy == Strategy.CUTTING
    # #750: %G em cutting/bulking ainda por percorrer não é "no alvo", mesmo dentro da tolerância.
    falta_gordura = (
        kind == GoalKind.BODY_FAT and strategy != Strategy.MAINTENANCE and (folga > 0 if quer_perder else folga < 0)
    )
    if abs(folga) <= tolerancia and not falta_gordura:
        return _reached()
    if strategy == Strategy.MAINTENANCE:
        return _result(ProjectionStatus.INCOHERENT, reasons=(REASON_TARGET_MOVES_WITHOUT_STRATEGY,))

    passou = folga < 0 if quer_perder else folga > 0
    if passou:
        partida_no_sentido = partida is not None and (partida > alvo if quer_perder else partida < alvo)
        if partida_no_sentido:
            return _reached()
        return _result(ProjectionStatus.INCOHERENT, reasons=(REASON_TARGET_AGAINST_STRATEGY,))

    if weekly_rate_share is not None:
        ritmo = _explicit_rate(weekly_rate_share, weekly_rate_share_range_for(strategy, params.advanced))
    else:
        ritmo = positive_number(weekly_rate_share_for(params, tdee_kcal, peso, fat_mass_kg))
    if ritmo is None or ritmo >= 1.0:
        return _result(ProjectionStatus.INSUFFICIENT_DATA, reasons=(REASON_MISSING_RATE,))
    if peso_alvo is None:
        return _result(ProjectionStatus.INSUFFICIENT_DATA, reasons=(REASON_MISSING_TARGET_WEIGHT,))
    fator = (1.0 - ritmo) if quer_perder else (1.0 + ritmo)
    passo = math.log(fator)  # 0 quando o ritmo derivado é menor que a resolução do float
    semanas = max(math.log(peso_alvo / peso) / passo, 0.0) if passo != 0.0 else math.inf
    if not math.isfinite(semanas) or semanas > PROJECTION_MAX_WEEKS:
        return _result(ProjectionStatus.INSUFFICIENT_DATA, reasons=(REASON_BEYOND_HORIZON,))
    eta = as_of + timedelta(days=math.ceil(semanas * DAYS_PER_WEEK)) if as_of is not None else None
    progresso = _progress_percent(partida, atual, alvo, quer_perder)
    motivos: list[str] = []
    if partida is None:
        motivos.append(REASON_MISSING_START)
    elif progresso is None:
        motivos.append(REASON_START_WRONG_SIDE)
    faixa_ritmo = weekly_rate_share_range_for(strategy, params.advanced)
    if weekly_rate_share is None and faixa_ritmo is not None and not faixa_ritmo[0] <= ritmo <= faixa_ritmo[1]:
        motivos.append(REASON_RATE_OUTSIDE_RANGE)  # o ritmo do plano é projetado como está; só se avisa
    if kind == GoalKind.BODY_FAT:
        if peso <= peso_alvo if quer_perder else peso >= peso_alvo:
            motivos.append(REASON_TREND_PAST_TARGET_WEIGHT)  # a tendência já cruzou o peso-alvo; `semanas` já é 0
        motivos.append(REASON_LEAN_MASS_CONSTANT)
    return _result(
        ProjectionStatus.PROJECTED,
        weeks=semanas,
        eta_date=eta,
        progress_percent=progresso,
        weekly_rate_share=ritmo,
        reasons=tuple(motivos),
    )


# ---------------------------------------------------------------------------
# Curvas da projeção (#538): peso semana a semana até o alvo, pelo ritmo do plano e pelo ritmo observado
# ---------------------------------------------------------------------------

CURVE_WEIGHT_DECIMALS: Final[int] = 2
CURVE_WEEK_DECIMALS: Final[int] = 2
CURVE_WEEK_EPSILON: Final[float] = 1e-9
CURVE_STATUS_PROJECTED: Final[str] = "projected"
CURVE_STATUS_GOAL_REACHED: Final[str] = "goal_reached"
CURVE_STATUS_UNAVAILABLE: Final[str] = "unavailable"
REASON_CURVE_OBSERVED_RATE_MISSING = "projection_observed_rate_missing"
REASON_CURVE_OBSERVED_RATE_ZERO = "projection_observed_rate_zero"
REASON_CURVE_OBSERVED_RATE_AWAY = "projection_observed_rate_away_from_target"
REASON_CURVE_PLAN_UNAVAILABLE = "projection_plan_curve_unavailable"

# #542: partida pelo peso de tendência (dono do valor: `adaptive_energy` -> `trend_weight_kg`, o mesmo do cartão do gasto adaptativo).
START_SOURCE_TREND: Final[str] = "trend"
START_SOURCE_LAST_WEIGHING: Final[str] = "last_weighing"
CURVE_SOURCE_PLAN_RATE: Final[str] = "plan_rate"
CURVE_SOURCE_PAST_WINDOW: Final[str] = "past_window"
WARN_PLAN_CHANGED_IN_WINDOW: Final[str] = "plan_changed_in_window"
WARN_EXECUTION_DIVERGES: Final[str] = "execution_diverges"
CURVE_SOURCE_SCREEN_PERIOD: Final[str] = "screen_period"
# Defaults de desenho, A CONFIRMAR com o usuário (#542): "recentes" = os últimos `RECENT_INTAKE_DAYS` dias corridos
# fechados (hoje não entra), com no mínimo `MIN_RECENT_INTAKE_DAYS` deles com ingestão completa.
RECENT_INTAKE_DAYS: Final[int] = 7
MIN_RECENT_INTAKE_DAYS: Final[int] = 4
# Default de desenho, A CONFIRMAR com o usuário (#542): a ingestão média dos últimos `RECENT_INTAKE_DAYS` dias completos
# diverge da média da janela quando a diferença absoluta passa de 5% do gasto (~150 kcal em 3.000 kcal).
EXECUTION_DIVERGENCE_SHARE: Final[float] = 0.05


def select_start_weight(
    trend_kg: Any, last_weighing_kg: Any,
) -> tuple[Optional[float], Optional[str]]:
    """Peso de partida da projeção do dashboard: o de tendência do motor adaptativo; sem ele, a última pesagem. Vale
    para os dois tipos de meta (#542); na de %G o peso-alvo sai da última pesagem (ver `project_goal`)."""
    tendencia = positive_number(trend_kg)
    if tendencia is not None:
        return tendencia, START_SOURCE_TREND
    ultima = positive_number(last_weighing_kg)
    return ultima, None if ultima is None else START_SOURCE_LAST_WEIGHING


def _adaptive_state(block: Any) -> Optional[Mapping[str, Any]]:
    """O `state` do bloco `adaptive_energy` só quando o bloco está `available`; senão `None`."""
    if not isinstance(block, Mapping) or block.get("available") is not True:
        return None
    estado = block.get("state")
    return estado if isinstance(estado, Mapping) else None


def _adaptive_window_days(state: Optional[Mapping[str, Any]]) -> Optional[int]:
    dias = None if state is None else state.get("window_days")
    return dias if isinstance(dias, int) and not isinstance(dias, bool) and dias > 0 else None


def select_observed_rate(
    adaptive_energy: Any, screen_weekly_change_kg: Any, screen_window_days: Optional[int],
) -> tuple[Optional[float], Optional[int], str]:
    """Ritmo real da curva `observed` -> (kg por semana, janela em dias, origem). Dono único: a janela do adaptativo
    (`observed_terms.slope_kg_per_week`, senão `weight_slope_kg_per_week` do mesmo estado), com a MESMA janela
    (`window_days`) no rótulo e nos avisos. Sem bloco `available`, janela ou inclinação: o ritmo do período da tela
    (`screen_period`, janela = dias do recorte)."""
    estado = _adaptive_state(adaptive_energy)
    janela = _adaptive_window_days(estado)
    if estado is not None and janela is not None:
        termos = estado.get("observed_terms")
        for inclinacao in (termos.get("slope_kg_per_week") if isinstance(termos, Mapping) else None,
                           estado.get("weight_slope_kg_per_week")):
            if isinstance(inclinacao, (int, float)) and not isinstance(inclinacao, bool) and math.isfinite(inclinacao):
                return float(inclinacao), janela, CURVE_SOURCE_PAST_WINDOW
    return screen_weekly_change_kg, screen_window_days, CURVE_SOURCE_SCREEN_PERIOD


def execution_warnings(
    adaptive_energy: Any, today: date, days: Sequence[date], intakes_kcal: Sequence[Optional[float]],
) -> list[str]:
    """Avisos da curva do ritmo real, sobre a janela do adaptativo (`window_days`, a mesma da inclinação): o plano
    vigente mudou dentro dela (evento em `today - (window_days - 1)` ou depois) e a ingestão dos últimos
    `RECENT_INTAKE_DAYS` dias corridos fechados (com ao menos `MIN_RECENT_INTAKE_DAYS` com dado; `days` alinhado a
    `intakes_kcal`) se afastou da média da janela em mais de `EXECUTION_DIVERGENCE_SHARE` do gasto (`observed_tdee`,
    senão `base_tdee`). Sem bloco `available` ou sem janela, não há janela a comparar: devolve `[]` (o ritmo vem então
    do período da tela, sem aviso)."""
    estado = _adaptive_state(adaptive_energy)
    janela = _adaptive_window_days(estado)
    if estado is None or janela is None:
        return []
    avisos: list[str] = []
    inicio = today - timedelta(days=janela - 1)
    for evento in estado.get("plan_events") or ():
        try:
            if date.fromisoformat(evento["date"]) >= inicio:
                avisos.append(WARN_PLAN_CHANGED_IN_WINDOW)
                break
        except (KeyError, TypeError, ValueError):
            continue
    termos = estado.get("observed_terms")
    media_janela = positive_number(termos.get("intake_mean_kcal") if isinstance(termos, Mapping) else None)
    gasto = positive_number(estado.get("observed_tdee")) or positive_number(estado.get("base_tdee"))
    primeiro = today - timedelta(days=RECENT_INTAKE_DAYS)
    recentes = [kcal for dia, kcal in zip(days, intakes_kcal) if kcal is not None and primeiro <= dia < today]
    if media_janela is not None and gasto is not None and len(recentes) >= MIN_RECENT_INTAKE_DAYS:
        if abs(sum(recentes) / len(recentes) - media_janela) > EXECUTION_DIVERGENCE_SHARE * gasto:
            avisos.append(WARN_EXECUTION_DIVERGES)
    return avisos


def _curve_point(week: float, as_of: Optional[date], weight_kg: float, exact: bool = False) -> dict[str, Any]:
    """Ponto da curva. A data segue a regra do `eta_date` (`ceil(semanas × 7)` dias), então o último ponto bate com ele."""
    return {
        "week": week if exact else round(week, CURVE_WEEK_DECIMALS),
        "date": None if as_of is None else (as_of + timedelta(days=math.ceil(week * DAYS_PER_WEEK))).isoformat(),
        "weight_kg": weight_kg if exact else round(weight_kg, CURVE_WEIGHT_DECIMALS),
    }


def _curve(status: str, points: Sequence[dict[str, Any]] = (), weeks: Optional[float] = None,
           eta: Optional[date] = None, reason: Optional[str] = None, weekly_rate_kg: Optional[float] = None,
           source: Optional[dict[str, Any]] = None, weekly_rate_share: Optional[float] = None) -> dict[str, Any]:
    return {
        "source": source,
        "weekly_rate_share": weekly_rate_share,
        "warnings": [],
        "status": status,
        "reason": reason,
        "weeks": weeks,
        "eta_date": eta.isoformat() if eta else None,
        "weekly_rate_kg": weekly_rate_kg,
        "points": list(points),
    }


def _curve_weeks(weeks: float) -> list[float]:
    """Semanas inteiras de 0 até `weeks`, mais o próprio `weeks` quando fracionário."""
    ks = [float(k) for k in range(int(math.floor(weeks + CURVE_WEEK_EPSILON)) + 1)]
    if weeks - ks[-1] > CURVE_WEEK_EPSILON:
        ks.append(weeks)
    return ks


def _curve_points(weeks: float, as_of: Optional[date], target_kg: float, weight_at: Any) -> list[dict[str, Any]]:
    pontos = [_curve_point(k, as_of, weight_at(k)) for k in _curve_weeks(weeks)[:-1]]
    return [*pontos, _curve_point(weeks, as_of, target_kg, exact=True)]  # o último é o alvo, não o arredondamento


def project_curves(
    projection: GoalProjection, current_weight_kg: Any, observed_weekly_change_kg: Any = None, as_of: Optional[date] = None,
    observed_window_days: Optional[int] = None, observed_warnings: Sequence[str] = (),
    observed_source_kind: str = CURVE_SOURCE_PAST_WINDOW,
) -> dict[str, Any]:
    curvas = _project_curves(projection, current_weight_kg, observed_weekly_change_kg, as_of)
    observada = curvas["observed"]
    observada["source"] = {"kind": observed_source_kind, "window_days": observed_window_days}
    observada["warnings"] = list(observed_warnings)
    return curvas


def _project_curves(
    projection: GoalProjection, current_weight_kg: Any, observed_weekly_change_kg: Any, as_of: Optional[date],
) -> dict[str, Any]:
    """Curvas de peso até o alvo de `projection` (dono do ritmo do plano: `project_goal`). `plan`: o ritmo composto do
    plano (a mesma forma fechada; o último ponto é o alvo e a data é a do `eta_date`). `observed`: linear no ritmo real
    em kg por semana (`observed_weekly_change_kg`, a inclinação do `adaptive_tdee.weight_trend`). Alvo de %G entra pelo
    `target_weight_kg`. `weekly_rate_kg` do plano = a variação da primeira semana (assinada) e `weekly_rate_share` o ritmo
    do `project_goal`; `observed` traz a origem (janela passada de `observed_window_days`) e os `warnings` (#542).
    Sem convergência ou além de `PROJECTION_MAX_WEEKS`: pontos vazios, `weeks`/`eta_date` None e motivo."""
    peso = positive_number(current_weight_kg)
    if projection.status == ProjectionStatus.GOAL_REACHED and peso is not None:
        atingida = _curve(CURVE_STATUS_GOAL_REACHED, [_curve_point(0.0, as_of, peso)], 0.0, as_of)
        return {"plan": atingida, "observed": dict(atingida)}
    motivo_alvo = projection.reasons[0] if projection.reasons else REASON_CURVE_PLAN_UNAVAILABLE
    if peso is None:
        sem_peso = _curve(CURVE_STATUS_UNAVAILABLE, reason=REASON_MISSING_WEIGHT)
        return {"plan": sem_peso, "observed": dict(sem_peso)}
    alvo = projection.target_weight_kg

    ritmo_plano = projection.weekly_rate_share
    if projection.status == ProjectionStatus.PROJECTED and projection.weeks is not None and alvo is not None and ritmo_plano:
        cruzou = REASON_TREND_PAST_TARGET_WEIGHT in projection.reasons
        # o sentido vem da estratégia (%/alvo atual acima do alvo = cutting), não de `alvo < peso`, que a tendência pode inverter
        fator = (1.0 - ritmo_plano) if projection.current > projection.target else (1.0 + ritmo_plano)
        pontos = _curve_points(projection.weeks, as_of, alvo, lambda k: peso * fator**k)
        if cruzou:
            pontos.insert(0, _curve_point(0.0, as_of, peso))  # partida (tendência) e alvo
        plano = _curve(
            CURVE_STATUS_PROJECTED,
            pontos,
            projection.weeks,
            projection.eta_date,
            weekly_rate_kg=peso * (fator - 1.0),
            source={"kind": CURVE_SOURCE_PLAN_RATE},
            weekly_rate_share=ritmo_plano,
        )
    else:
        plano = _curve(CURVE_STATUS_UNAVAILABLE, reason=motivo_alvo)

    if alvo is None:
        return {"plan": plano, "observed": _curve(CURVE_STATUS_UNAVAILABLE, reason=motivo_alvo)}
    ritmo = (
        float(observed_weekly_change_kg)
        if isinstance(observed_weekly_change_kg, (int, float))
        and not isinstance(observed_weekly_change_kg, bool)
        and math.isfinite(observed_weekly_change_kg)
        else None
    )
    if ritmo is None:
        return {"plan": plano, "observed": _curve(CURVE_STATUS_UNAVAILABLE, reason=REASON_CURVE_OBSERVED_RATE_MISSING)}
    falta = alvo - peso
    if REASON_TREND_PAST_TARGET_WEIGHT in projection.reasons:
        motivo = REASON_TREND_PAST_TARGET_WEIGHT
    elif ritmo == 0.0:
        motivo = REASON_CURVE_OBSERVED_RATE_ZERO
    elif ritmo * falta <= 0.0:
        motivo = REASON_CURVE_OBSERVED_RATE_AWAY
    elif abs(falta / ritmo) > PROJECTION_MAX_WEEKS:
        motivo = REASON_BEYOND_HORIZON
    else:
        semanas = abs(falta / ritmo)
        eta = as_of + timedelta(days=math.ceil(semanas * DAYS_PER_WEEK)) if as_of is not None else None
        observada = _curve(
            CURVE_STATUS_PROJECTED,
            _curve_points(semanas, as_of, alvo, lambda k: peso + ritmo * k),
            semanas,
            eta,
            weekly_rate_kg=ritmo,
        )
        return {"plan": plano, "observed": observada}
    return {"plan": plano, "observed": _curve(CURVE_STATUS_UNAVAILABLE, reason=motivo, weekly_rate_kg=ritmo)}
