"""Gasto energético adaptativo com estado (modo "sombra" no Lote A).

Dono único do estimador adaptativo (mapa `docs/motores/FONTES_DA_VERDADE.md`
§3.7; guarda `api/tests/unit/test_guarda_fontes_da_verdade.py`). Spec §7 e
§9–§13 e §18 em `.omc/research/NUTRICAO-spec-2026-11-05.md`; plano em
`.omc/plans/nutricao-adaptativo-2026-11-05.md`.

Forma de "fold": `step(estado_anterior, entrada_do_dia) -> estado` e
`replay(entradas) -> lista de estados`. A sombra (recalculada em memória) e o
estado persistido (lote futuro) usam a MESMA função, logo dão o mesmo
resultado. O estado carrega a janela de `WINDOW_DAYS` dias e a EMA do peso.

Regras (todas as constantes abaixo são nomeadas; nada é escrito na conta):

- Status do dia: COMPLETE / PARTIAL / MISSING (`classify_day`). Só `LOGGED`
  vira COMPLETE, e apenas se a ingestão for >= `COMPLETE_MIN_INTAKE_BMR_SHARE`
  da TMB (decisão D3 do plano). Dia PARCIAL nunca entra na média de ingestão.
  `OUT_OF_PLAN` e `OPEN_TODAY` contam como MISSING (a sombra não classifica o
  que o dashboard não classifica).
  Fechamento manual (Lote G, "Fechei o dia"): COMPLEMENTA a regra. Dia fechado com registro e energia conhecida é
  COMPLETE sem exigir a fração da TMB; `completeness_source` diz a origem (`intake_rule` ou `manual_close`).
- Janela válida (spec §10): >= `MIN_COMPLETE_DAYS_IN_WINDOW` COMPLETE em `WINDOW_DAYS`,
  peso suficiente (`weight_trend.assess_window`), inclinação plausível
  (`MAX_PLAUSIBLE_WEEKLY_CHANGE_KG`), densidade calculável (massa gorda
  conhecida) e gasto observado dentro de `OBSERVED_BMR_SHARE_RANGE` da TMB.
  Janela inválida: mantém o adaptativo anterior, limita a confiança a
  `SUSPENDED_CONFIDENCE_CAP` (e nunca acima da anterior) e lista o que falta
  (`suspension_reasons`, com o que se tem e o que se precisa).
- Gasto observado = média de ingestão dos dias COMPLETE da janela − inclinação
  (kg/dia) × densidade do dono `energy_density.tissue_energy_density`.
- Suavização (spec §11): `EXPENDITURE_ALPHA` e passo máximo
  `EXPENDITURE_MAX_STEP_KCAL` em relação ao valor anterior. SEMENTE: a primeira
  atualização válida adota o observado bruto (sem suavizar), porque a
  transição bootstrap -> adaptativo é feita pela confiança (spec §12) e semear
  com o bootstrap faria a confiança misturar dois valores quase iguais.
- Confiança (spec §12): clamp((dias_válidos − `CONFIDENCE_FLOOR_DAYS`) /
  `CONFIDENCE_RAMP_DAYS`, 0, 1), com dias_válidos = dias COMPLETE na janela.
  Sem adaptativo ainda, a confiança é 0 e a base é o bootstrap médio.
  base = lerp(bootstrap médio da janela, adaptativo, confiança).
- Bootstrap do dia (spec §7): TMB × fator sedentário (dono:
  `anthropometrics.NON_EXERCISE_ACTIVITY_FACTORS`) + kcal ativas do dia. Dia sem
  atividade confirmada usa a média das atividades confirmadas recentes da
  janela (nunca "zero por ausência"); sem nenhuma, só o fator e a flag.
- Ajuste diário (spec §13): ajuste = clamp((hoje − média da janela) ×
  `ACTIVITY_ADJUSTMENT_COEFFICIENT`, `MIN`, `MAX`). Descanso CONFIRMADO entra
  como zero; dia não confirmado fica fora da média e, se for hoje, o ajuste
  é 0 com a flag `activity_pending`. Para a META do dia (`estimate_for_day`), hoje e o dia anterior não confirmado
  (até `ACTIVITY_PROVISIONAL_MAX_AGE_DAYS`) usam o ajuste PROVISÓRIO: mesma fórmula, piso
  `ACTIVITY_PROVISIONAL_ADJUSTMENT_MIN_KCAL`, com a atividade importada e o treino lançado só no app (#364).
- Déficit e meta de consumo NÃO são calculados aqui (strategy.py/daily_target.py).

Defaults de desenho, SEM fonte bibliográfica (a confirmar pelo usuário):
`COMPLETE_MIN_INTAKE_BMR_SHARE`, `MAX_PLAUSIBLE_WEEKLY_CHANGE_KG`,
`OBSERVED_BMR_SHARE_RANGE`, `SUSPENDED_CONFIDENCE_CAP`. Da spec:
`WINDOW_DAYS`, `MIN_COMPLETE_DAYS_IN_WINDOW`, `EXPENDITURE_*`, `CONFIDENCE_*`,
`ACTIVITY_ADJUSTMENT_*`.

Módulo PURO: sem banco, sem FastAPI, sem I/O. Importa `DayState` de
`dashboard.py`: `dashboard.py` NÃO pode importar este módulo (ciclo).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from enum import Enum
from typing import Any, Final, Iterable, Mapping, Optional, Sequence

from .activity_energy import ROUNDING_DIGITS_PUBLIC
from .anthropometrics import NON_EXERCISE_ACTIVITY_FACTORS, ActivityLevel, non_negative_number, positive_number
from .dashboard import DayState
from .energy_density import DAYS_PER_WEEK, tissue_energy_density
from .weight_trend import (
    MIN_HISTORY_DAYS,
    MIN_WEIGHINS_PER_WEEK,
    TREND_WINDOW_DAYS,
    TrendPoint,
    TrendState,
    WeightWindow,
    assess_window,
    history_days_of,
    trend_step,
)

ALGORITHM_VERSION: Final[str] = "adaptive-v2"

# Spec §10–§13.
WINDOW_DAYS: Final[int] = TREND_WINDOW_DAYS
MIN_COMPLETE_DAYS_IN_WINDOW: Final[int] = 14
EXPENDITURE_ALPHA: Final[float] = 0.20
EXPENDITURE_MAX_STEP_KCAL: Final[float] = 75.0
CONFIDENCE_FLOOR_DAYS: Final[int] = 7
CONFIDENCE_RAMP_DAYS: Final[int] = 14
ACTIVITY_ADJUSTMENT_COEFFICIENT: Final[float] = 0.60
ACTIVITY_ADJUSTMENT_MIN_KCAL: Final[float] = -250.0
ACTIVITY_ADJUSTMENT_MAX_KCAL: Final[float] = 300.0
# Ajuste PROVISÓRIO (#364): piso 0 (dia incompleto não reduz a meta) e idade máxima, em dias, do dia não confirmado.
ACTIVITY_PROVISIONAL_ADJUSTMENT_MIN_KCAL: Final[float] = 0.0
ACTIVITY_PROVISIONAL_MAX_AGE_DAYS: Final[int] = 1
# Estado do ajuste no retrato do dia (#364).
ADJUSTMENT_STATE_PROVISIONAL: Final[str] = "provisional"
ADJUSTMENT_STATE_CONFIRMED: Final[str] = "confirmed"
ADJUSTMENT_STATE_NO_DATA: Final[str] = "no_data"
BOOTSTRAP_ACTIVITY_FACTOR: Final[float] = NON_EXERCISE_ACTIVITY_FACTORS[ActivityLevel.SEDENTARY]

# Defaults de desenho (a confirmar). Dia fechado abaixo de 70% da TMB é quase
# sempre refeição faltando; o piso do plano é 1,0 x TMB, então quem segue o plano
# fica acima. Variação plausível: 1,5 kg/semana é o teto de qualquer protocolo
# razoável. Gasto observado: Katch tem erro de ~10%, daí o piso de 90% da TMB.
COMPLETE_MIN_INTAKE_BMR_SHARE: Final[float] = 0.70
MAX_PLAUSIBLE_WEEKLY_CHANGE_KG: Final[float] = 1.5
OBSERVED_BMR_SHARE_RANGE: Final[tuple[float, float]] = (0.9, 3.0)
SUSPENDED_CONFIDENCE_CAP: Final[float] = 0.5

# Forma pública (API/tela, que não arredondam nem classificam). kcal seguem o padrão do pacote
# (`activity_energy.ROUNDING_DIGITS_PUBLIC`). Limiares do nível de confiança: default de desenho a confirmar
# (14 dias completos dão 0,50 = médio; a partir de 19 dias completos, alto).
CONFIDENCE_PUBLIC_DECIMALS: Final[int] = 2
WEIGHT_KG_PUBLIC_DECIMALS: Final[int] = 2
SLOPE_KG_PER_DAY_PUBLIC_DECIMALS: Final[int] = 4
CONFIDENCE_MEDIUM_FROM: Final[float] = 0.40
CONFIDENCE_HIGH_FROM: Final[float] = 0.80
# Horizonte de histórico que a sombra reprocessa a cada leitura (default de desenho a confirmar): ~4 meias-vidas
# da EMA do peso (28 d) + a janela de 21 d já passam de 49 d; 90 d deixam o erro de aquecimento abaixo de 1% e dão
# ~40 atualizações suavizadas para o adaptativo convergir sem o limite de passo.
REPLAY_HISTORY_DAYS: Final[int] = 90

# Retrato do dia para a META (modo `adaptive_balance`): kcal arredondadas em `ROUNDING_DIGITS_PUBLIC`, e a soma
# base + ajuste = gasto estimado usa os valores JÁ arredondados (o que a meta consome é o que o retrato mostra).
FLAG_DAY_IN_PROGRESS = "day_in_progress"
# A leitura do histórico FALHOU: a estimativa gravada/mostrada é só a inicial por fórmula (nunca regrava meta existente).
FLAG_HISTORY_UNAVAILABLE = "history_unavailable"

FLAG_ACTIVITY_PENDING = "activity_pending"
FLAG_BOOTSTRAP_ACTIVITY_UNKNOWN = "bootstrap_activity_unknown"
FLAG_BMR_MISSING = "bmr_missing"
FLAG_PARTIAL_DAYS_EXCLUDED = "partial_days_excluded"
FLAG_UPDATE_SUSPENDED = "update_suspended"
FLAG_ADAPTIVE_UNAVAILABLE = "adaptive_unavailable"
FLAG_ADJUSTMENT_CLAMPED = "activity_adjustment_clamped"
FLAG_UPDATE_CLAMPED = "adaptive_update_clamped"

# Origem da completude do dia (Lote G; rótulos em `labels.py`, grupo `completeness_source`): a regra da ingestão
# (>= `COMPLETE_MIN_INTAKE_BMR_SHARE` da TMB) ou o fechamento manual do dia ("Fechei o dia"). Dia não completo = None.
COMPLETENESS_SOURCE_INTAKE_RULE: Final[str] = "intake_rule"
COMPLETENESS_SOURCE_MANUAL_CLOSE: Final[str] = "manual_close"

# Base do gasto no resumo do relatório (Lote G): com gasto adaptativo aprendido ou só a estimativa inicial por fórmula.
REPORT_BASIS_ADAPTIVE: Final[str] = "adaptive"
REPORT_BASIS_BOOTSTRAP: Final[str] = "bootstrap"

REASON_COMPLETE_DAYS_BELOW_MIN = "complete_days_below_min"
REASON_WEIGHT_HISTORY_SHORT = "weight_history_short"
REASON_WEIGHINS_BELOW_MIN = "weighins_below_min"
REASON_SLOPE_UNAVAILABLE = "weight_slope_unavailable"
REASON_SLOPE_IMPLAUSIBLE = "weight_slope_implausible"
REASON_FAT_MASS_MISSING = "fat_mass_missing"
REASON_OBSERVED_IMPLAUSIBLE = "observed_tdee_implausible"

# Motivos que são CONTAGEM (a tela mostra "have de need unit"); os demais não têm número para exibir.
REASON_COUNT_UNITS: Final[Mapping[str, str]] = {
    REASON_COMPLETE_DAYS_BELOW_MIN: "days",
    REASON_WEIGHT_HISTORY_SHORT: "days",
    REASON_WEIGHINS_BELOW_MIN: "per_week",
}


class ConfidenceLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


def confidence_level(confidence: float) -> ConfidenceLevel:
    if confidence >= CONFIDENCE_HIGH_FROM:
        return ConfidenceLevel.HIGH
    if confidence >= CONFIDENCE_MEDIUM_FROM:
        return ConfidenceLevel.MEDIUM
    return ConfidenceLevel.LOW


def _pub(value: Optional[float], digits: int) -> Optional[float]:
    return None if value is None else round(float(value), digits)


class DayStatus(str, Enum):
    COMPLETE = "complete"
    PARTIAL = "partial"
    MISSING = "missing"


@dataclass(frozen=True)
class DayInput:
    """Entrada de um dia local.

    `activity_confirmed` True = a sincronização cobre o dia (kcal ativas valem;
    0/None = descanso confirmado); False/None = não confirmado (dia fora da
    média, ajuste pendente). kcal inválida com dia confirmado -> não confirmado.
    """

    day: date
    day_state: DayState
    intake_kcal: Optional[float] = None
    bmr_kcal: Optional[float] = None
    weights_kg: tuple[float, ...] = ()
    fat_mass_kg: Optional[float] = None
    active_kcal: Optional[float] = None
    activity_confirmed: Optional[bool] = None
    manually_closed: bool = False  # "Fechei o dia" (migração 108): o dia fechado conta como completo


@dataclass(frozen=True)
class WindowDay:
    day: date
    status: DayStatus
    intake_kcal: Optional[float]
    active_kcal: Optional[float]
    bootstrap_kcal: Optional[float]
    weight: TrendPoint
    completeness_source: Optional[str] = None  # `COMPLETENESS_SOURCE_*`; None = dia não completo


@dataclass(frozen=True)
class Shortfall:
    """O que falta para a janela atualizar: `have` do que existe, `need` do que se exige."""

    code: str
    have: float
    need: float

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "have": self.have, "need": self.need}

    def to_public_dict(self) -> dict[str, Any]:
        """Forma para a tela: `have`/`need`/`unit` só nos motivos de CONTAGEM (`REASON_COUNT_UNITS`); nos demais
        (sim/não e faixa plausível) saem `null`, porque "0 de 1" ou "4.900 de 4.800" enganam."""
        unidade = REASON_COUNT_UNITS.get(self.code)
        if unidade is None:
            return {"code": self.code, "have": None, "need": None, "unit": None}
        return {
            "code": self.code,
            "have": round(self.have, WEIGHT_KG_PUBLIC_DECIMALS),
            "need": round(self.need, WEIGHT_KG_PUBLIC_DECIMALS),
            "unit": unidade,
        }


@dataclass(frozen=True)
class AdaptiveEnergyState:
    """Estado do dia (retrato no espírito do `DailyEnergySnapshot`, spec §18)."""

    day: date
    window: tuple[WindowDay, ...]
    trend: TrendState
    bmr_kcal: Optional[float]
    fat_mass_kg: Optional[float]
    bootstrap_today_kcal: Optional[float]
    bootstrap_mean_kcal: Optional[float]
    observed_kcal: Optional[float]
    adaptive_kcal: Optional[float]
    last_update_day: Optional[date]
    base_kcal: Optional[float]
    confidence: float
    valid_days: int
    window_days: int
    activity_today_kcal: Optional[float]
    activity_average_kcal: Optional[float]
    activity_adjustment_kcal: float
    estimated_today_kcal: Optional[float]
    weight: WeightWindow
    flags: tuple[str, ...] = ()
    suspension_reasons: tuple[Shortfall, ...] = ()
    algorithm_version: str = ALGORITHM_VERSION

    @property
    def complete_days(self) -> int:
        """Dias COMPLETE da janela (o mesmo número de `valid_days`)."""
        return sum(1 for w in self.window if w.status is DayStatus.COMPLETE)

    @property
    def manually_closed_days(self) -> int:
        """Dias da janela que contam como completos POR causa do fechamento manual."""
        return sum(1 for w in self.window if w.completeness_source == COMPLETENESS_SOURCE_MANUAL_CLOSE)

    def to_dict(self) -> dict[str, Any]:
        return {
            "date": self.day.isoformat(),
            "bmr": self.bmr_kcal,
            "bootstrap_tdee": self.bootstrap_today_kcal,
            "bootstrap_mean_tdee": self.bootstrap_mean_kcal,
            "observed_tdee": self.observed_kcal,
            "adaptive_tdee": self.adaptive_kcal,
            "base_tdee": self.base_kcal,
            "activity_calories_today": self.activity_today_kcal,
            "average_activity_calories": self.activity_average_kcal,
            "activity_adjustment": self.activity_adjustment_kcal,
            "estimated_tdee_today": self.estimated_today_kcal,
            "confidence": self.confidence,
            "valid_days": self.valid_days,
            "window_days": self.window_days,
            "last_update_date": self.last_update_day.isoformat() if self.last_update_day else None,
            "trend_weight_kg": self.trend.trend_kg,
            "weight_slope_kg_per_day": self.weight.slope_kg_per_day,
            "suspension_reasons": [r.to_dict() for r in self.suspension_reasons],
            "algorithm_version": self.algorithm_version,
            "data_quality_flags": list(self.flags),
        }

    def to_public_dict(self) -> dict[str, Any]:
        """Forma para API/tela: kcal em `ROUNDING_DIGITS_PUBLIC`, confiança com 2 casas + `confidence_level`,
        inclinação por dia e por semana. Mesmas chaves de `to_dict` mais `confidence_level` e
        `weight_slope_kg_per_week`."""
        d = self.to_dict()
        for chave in (
            "bmr",
            "bootstrap_tdee",
            "bootstrap_mean_tdee",
            "observed_tdee",
            "adaptive_tdee",
            "base_tdee",
            "activity_calories_today",
            "average_activity_calories",
            "activity_adjustment",
            "estimated_tdee_today",
        ):
            d[chave] = _pub(d[chave], ROUNDING_DIGITS_PUBLIC)
        inclinacao = self.weight.slope_kg_per_day
        d["confidence"] = round(self.confidence, CONFIDENCE_PUBLIC_DECIMALS)
        d["confidence_level"] = confidence_level(self.confidence).value
        d["trend_weight_kg"] = _pub(d["trend_weight_kg"], WEIGHT_KG_PUBLIC_DECIMALS)
        d["weight_slope_kg_per_day"] = _pub(inclinacao, SLOPE_KG_PER_DAY_PUBLIC_DECIMALS)
        d["weight_slope_kg_per_week"] = _pub(None if inclinacao is None else inclinacao * DAYS_PER_WEEK, WEIGHT_KG_PUBLIC_DECIMALS)
        d["suspension_reasons"] = [r.to_public_dict() for r in self.suspension_reasons]
        return d


def resolve_day_bmr(recorded_bmr_kcal: Any, fallback_bmr_kcal: Any, default_bmr_kcal: Any = None) -> Optional[float]:
    """TMB do dia no histórico e na estimativa inicial (regra ÚNICA, decisão de desenho): a gravada na meta do dia, se
    válida (> 0); senão a da fórmula do PLANO em jogo (`fallback`); senão a da fórmula PADRÃO (`default`, para dia sem
    plano); senão `None`. O serviço só entrega os valores calculados (`bmr.bmr` com `plan.history_bmr_formula`)."""
    for candidata in (recorded_bmr_kcal, fallback_bmr_kcal, default_bmr_kcal):
        valida = positive_number(candidata)
        if valida is not None:
            return valida
    return None


def latest_bmr(bmrs: Iterable[Any]) -> Optional[float]:
    """TMB mais recente (decisão de desenho): a ÚLTIMA válida (> 0) na ordem dada (cronológica); `None` sem nenhuma.
    É a TMB usada no desconto do repouso das atividades brutas."""
    ultima: Optional[float] = None
    for valor in bmrs:
        valida = positive_number(valor)
        if valida is not None:
            ultima = valida
    return ultima


def shadow_day_state(
    day: date, today: date, has_record: bool, is_complete: bool, manually_closed: bool = False
) -> DayState:
    """Estado do dia para a sombra, INDEPENDENTE de haver plano: hoje/futuro = `OPEN_TODAY` (MISSING);
    registro completo (energia + 3 macros, `weekly_budget.intake_macros`) = `LOGGED`; registro sem
    completude = `INCOMPLETE`; sem registro = `NO_RECORD`.

    Fechamento manual (Lote G): dia PASSADO fechado com registro vale `LOGGED` mesmo sem as 3 macros (a energia é o
    que o gasto adaptativo usa); sem registro, fechar não inventa ingestão: `NO_RECORD`. Fechar HOJE não muda nada
    para o próprio dia (continua `OPEN_TODAY`, a meta de hoje não se move): o fechamento passa a valer quando o dia
    vira passado, isto é, a partir de amanhã."""
    if day >= today:
        return DayState.OPEN_TODAY
    if not has_record:
        return DayState.NO_RECORD
    return DayState.LOGGED if (is_complete or manually_closed) else DayState.INCOMPLETE


def classify_day_with_source(
    day_state: DayState, intake_kcal: Any, bmr_kcal: Any, manually_closed: bool = False
) -> tuple[DayStatus, Optional[str]]:
    """Status do dia e origem da completude (`COMPLETENESS_SOURCE_*`; None se não é COMPLETE).

    Sem fechamento: COMPLETE só para dia LOGGED com ingestão >= fração da TMB (decisão D3), origem `intake_rule`.
    Fechamento manual (Lote G): dia com registro (LOGGED ou INCOMPLETE) e ingestão de energia conhecida é COMPLETE
    sem exigir a fração da TMB, origem `manual_close` (vale também quando a regra já o completaria: a origem diz o que
    o usuário fez, e reabrir o dia volta à regra). Sem ingestão conhecida, o fechamento não completa o dia."""
    ingestao = non_negative_number(intake_kcal)
    if manually_closed and day_state in (DayState.LOGGED, DayState.INCOMPLETE) and ingestao is not None:
        return DayStatus.COMPLETE, COMPLETENESS_SOURCE_MANUAL_CLOSE
    if day_state is DayState.INCOMPLETE:
        return DayStatus.PARTIAL, None
    if day_state is not DayState.LOGGED:
        return DayStatus.MISSING, None
    tmb = positive_number(bmr_kcal)
    if ingestao is None or tmb is None or ingestao < COMPLETE_MIN_INTAKE_BMR_SHARE * tmb:
        return DayStatus.PARTIAL, None
    return DayStatus.COMPLETE, COMPLETENESS_SOURCE_INTAKE_RULE


def classify_day(day_state: DayState, intake_kcal: Any, bmr_kcal: Any, manually_closed: bool = False) -> DayStatus:
    """COMPLETE só para dia LOGGED com ingestão >= fração da TMB (decisão D3), ou dia fechado à mão (Lote G).
    Ver `classify_day_with_source`."""
    return classify_day_with_source(day_state, intake_kcal, bmr_kcal, manually_closed)[0]


def _mean(values: Sequence[float]) -> Optional[float]:
    return sum(values) / len(values) if values else None


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _confirmed_activity(entry: DayInput) -> Optional[float]:
    """kcal ativas do dia se confirmado e válido; None se não confirmado."""
    if entry.activity_confirmed is not True:
        return None
    if entry.active_kcal is None:
        return 0.0
    return non_negative_number(entry.active_kcal)


def _empty_input(day: date) -> DayInput:
    return DayInput(day=day, day_state=DayState.NO_RECORD)


def step(prev: Optional[AdaptiveEnergyState], entry: DayInput) -> AdaptiveEnergyState:
    """Avança o estado um dia. Dias pulados entre o anterior e `entry` viram MISSING."""
    if prev is not None:
        if entry.day <= prev.day:
            raise ValueError("step exige dia posterior ao do estado anterior")
        dia = prev.day + timedelta(days=1)
        while dia < entry.day:
            prev = _advance(prev, _empty_input(dia))
            dia += timedelta(days=1)
    return _advance(prev, entry)


def replay(entries: Iterable[DayInput], initial: Optional[AdaptiveEnergyState] = None) -> list[AdaptiveEnergyState]:
    """Dobra as entradas (ordenadas por dia) a partir de `initial`; um estado por entrada."""
    estados: list[AdaptiveEnergyState] = []
    atual = initial
    for entrada in sorted(entries, key=lambda e: e.day):
        atual = step(atual, entrada)
        estados.append(atual)
    return estados


def _advance(prev: Optional[AdaptiveEnergyState], entry: DayInput) -> AdaptiveEnergyState:
    janela_anterior = prev.window if prev else ()
    tmb = positive_number(entry.bmr_kcal) or (prev.bmr_kcal if prev else None)
    massa_gorda = non_negative_number(entry.fat_mass_kg)
    if massa_gorda is None and prev is not None:
        massa_gorda = prev.fat_mass_kg
    estado_peso, ponto = trend_step(prev.trend if prev else TrendState(), entry.day, entry.weights_kg)
    status, origem_completude = classify_day_with_source(entry.day_state, entry.intake_kcal, tmb, entry.manually_closed)
    ativas = _confirmed_activity(entry)
    flags: list[str] = []

    esperada = _mean([w.active_kcal for w in janela_anterior if w.active_kcal is not None])
    bootstrap: Optional[float] = None
    if tmb is None:
        flags.append(FLAG_BMR_MISSING)
    else:
        bootstrap = tmb * BOOTSTRAP_ACTIVITY_FACTOR
        usada = ativas if ativas is not None else esperada
        if usada is None:
            flags.append(FLAG_BOOTSTRAP_ACTIVITY_UNKNOWN)
        else:
            bootstrap += usada

    ingestao = non_negative_number(entry.intake_kcal) if status is DayStatus.COMPLETE else None
    novo = WindowDay(entry.day, status, ingestao, ativas, bootstrap, ponto, origem_completude)
    janela = (tuple(janela_anterior) + (novo,))[-WINDOW_DAYS:]

    completos = [w for w in janela if w.status is DayStatus.COMPLETE]
    dias_validos = len(completos)
    if any(w.status is DayStatus.PARTIAL for w in janela):
        flags.append(FLAG_PARTIAL_DAYS_EXCLUDED)
    peso = assess_window([w.weight for w in janela], history_days_of(estado_peso, entry.day))
    flags.extend(peso.flags)

    # Janela: observado e validação.
    motivos: list[Shortfall] = []
    if dias_validos < MIN_COMPLETE_DAYS_IN_WINDOW:
        motivos.append(Shortfall(REASON_COMPLETE_DAYS_BELOW_MIN, dias_validos, MIN_COMPLETE_DAYS_IN_WINDOW))
    por_peso = False
    if peso.history_days < MIN_HISTORY_DAYS:
        motivos.append(Shortfall(REASON_WEIGHT_HISTORY_SHORT, peso.history_days, MIN_HISTORY_DAYS))
        por_peso = True
    if peso.weighins_per_week < MIN_WEIGHINS_PER_WEEK:
        motivos.append(Shortfall(REASON_WEIGHINS_BELOW_MIN, peso.weighins_per_week, MIN_WEIGHINS_PER_WEEK))
        por_peso = True
    inclinacao = peso.slope_kg_per_day
    if inclinacao is None and not por_peso:
        motivos.append(Shortfall(REASON_SLOPE_UNAVAILABLE, 0, 1))
    limite_dia = MAX_PLAUSIBLE_WEEKLY_CHANGE_KG / DAYS_PER_WEEK
    if inclinacao is not None and abs(inclinacao) > limite_dia:
        motivos.append(Shortfall(REASON_SLOPE_IMPLAUSIBLE, abs(inclinacao) * DAYS_PER_WEEK, MAX_PLAUSIBLE_WEEKLY_CHANGE_KG))
    densidade = tissue_energy_density(massa_gorda)
    if densidade is None:
        motivos.append(Shortfall(REASON_FAT_MASS_MISSING, 0, 1))
    media_ingestao = _mean([w.intake_kcal for w in completos if w.intake_kcal is not None])
    observado: Optional[float] = None
    if media_ingestao is not None and inclinacao is not None and densidade is not None:
        observado = media_ingestao - inclinacao * densidade
        if tmb is not None:
            minimo, maximo = OBSERVED_BMR_SHARE_RANGE
            if observado < minimo * tmb or observado > maximo * tmb:
                violado = minimo * tmb if observado < minimo * tmb else maximo * tmb
                motivos.append(Shortfall(REASON_OBSERVED_IMPLAUSIBLE, observado, violado))

    observado_anterior = prev.observed_kcal if prev else None
    adaptativo_anterior = prev.adaptive_kcal if prev else None
    ultima_atualizacao = prev.last_update_day if prev else None
    adaptativo = adaptativo_anterior
    obs_guardado = observado_anterior
    if not motivos and observado is not None:
        obs_guardado = observado
        ultima_atualizacao = entry.day
        if adaptativo_anterior is None:
            adaptativo = observado
        else:
            suave = EXPENDITURE_ALPHA * observado + (1.0 - EXPENDITURE_ALPHA) * adaptativo_anterior
            adaptativo = _clamp(
                suave,
                adaptativo_anterior - EXPENDITURE_MAX_STEP_KCAL,
                adaptativo_anterior + EXPENDITURE_MAX_STEP_KCAL,
            )
            if adaptativo != suave:
                flags.append(FLAG_UPDATE_CLAMPED)
    else:
        flags.append(FLAG_UPDATE_SUSPENDED)

    # Confiança e base.
    media_bootstrap = _mean([w.bootstrap_kcal for w in janela if w.bootstrap_kcal is not None])
    if adaptativo is None:
        confianca = 0.0
        flags.append(FLAG_ADAPTIVE_UNAVAILABLE)
    else:
        confianca = _clamp((dias_validos - CONFIDENCE_FLOOR_DAYS) / CONFIDENCE_RAMP_DAYS, 0.0, 1.0)
        if motivos:
            confianca = min(confianca, SUSPENDED_CONFIDENCE_CAP, prev.confidence if prev else confianca)
    if adaptativo is None:
        base = media_bootstrap
    elif media_bootstrap is None:
        base = adaptativo
    else:
        base = media_bootstrap + (adaptativo - media_bootstrap) * confianca

    # Ajuste diário.
    media_atividade = _mean([w.active_kcal for w in janela if w.active_kcal is not None])
    ajuste = 0.0
    if ativas is None:
        flags.append(FLAG_ACTIVITY_PENDING)
    elif base is not None and media_atividade is not None:
        bruto = (ativas - media_atividade) * ACTIVITY_ADJUSTMENT_COEFFICIENT
        ajuste = _clamp(bruto, ACTIVITY_ADJUSTMENT_MIN_KCAL, ACTIVITY_ADJUSTMENT_MAX_KCAL)
        if ajuste != bruto:
            flags.append(FLAG_ADJUSTMENT_CLAMPED)
    estimado = base + ajuste if base is not None else None

    return AdaptiveEnergyState(
        day=entry.day,
        window=janela,
        trend=estado_peso,
        bmr_kcal=tmb,
        fat_mass_kg=massa_gorda,
        bootstrap_today_kcal=bootstrap,
        bootstrap_mean_kcal=media_bootstrap,
        observed_kcal=obs_guardado,
        adaptive_kcal=adaptativo,
        last_update_day=ultima_atualizacao,
        base_kcal=base,
        confidence=confianca,
        valid_days=dias_validos,
        window_days=len(janela),
        activity_today_kcal=ativas,
        activity_average_kcal=media_atividade,
        activity_adjustment_kcal=ajuste,
        estimated_today_kcal=estimado,
        weight=peso,
        flags=tuple(dict.fromkeys(flags)),
        suspension_reasons=tuple(motivos),
    )


@dataclass(frozen=True)
class DayEnergyEstimate:
    """Gasto estimado de UM dia, pronto para a meta (`daily_target`, modo `adaptive_balance`) e para a tela.

    `estimated_kcal` = `base_kcal` + `adjustment_kcal` (todos em `ROUNDING_DIGITS_PUBLIC`). `bootstrap` = sem gasto
    adaptativo ainda (confiança 0; base = estimativa inicial por fórmula). `day_open` = hoje ou dia futuro: o ajuste
    pela atividade NUNCA é aplicado (spec §13); passados sem atividade confirmada ficam com `activity_pending`.
    `snapshot` é o retrato público do estado (`to_public_dict`) já com o ajuste que valeu para o dia."""

    day: date
    estimated_kcal: float
    base_kcal: float
    adjustment_kcal: float
    confidence: float
    confidence_level: str
    bootstrap: bool
    activity_pending: bool
    day_open: bool
    algorithm_version: str
    snapshot: Mapping[str, Any]
    history_unavailable: bool = False
    adjustment_state: Optional[str] = None  # `ADJUSTMENT_STATE_*`; None = o chamador não informou provisório (#364)
    provisional_activity_kcal: Optional[float] = None

    def to_dict(self) -> dict[str, Any]:
        """O que entra no hash das entradas do dia (`DayContext.to_dict`): o necessário para reproduzir a meta."""
        dados: dict[str, Any] = {
            "day": self.day.isoformat(),
            "estimated_kcal": self.estimated_kcal,
            "base_kcal": self.base_kcal,
            "adjustment_kcal": self.adjustment_kcal,
            "confidence": self.confidence,
            "bootstrap": self.bootstrap,
            "algorithm_version": self.algorithm_version,
        }
        if self.history_unavailable:
            dados["history_unavailable"] = True
        if self.adjustment_state == ADJUSTMENT_STATE_PROVISIONAL:  # só aí o hash ganha campos (#364)
            dados["adjustment_state"] = self.adjustment_state
            dados["provisional_activity_kcal"] = self.provisional_activity_kcal
        return dados

    def snapshot_dict(self) -> dict[str, Any]:
        """Retrato público do dia, gravado em `inputs_json.energy` e mostrado no cartão."""
        return dict(self.snapshot)


def _round_kcal(value: float) -> float:
    return round(float(value), ROUNDING_DIGITS_PUBLIC)


def _estimate_from(
    day: date, base_raw: float, adjustment_raw: float, confidence: float, bootstrap: bool, pending: bool, open_day: bool,
    snapshot: dict[str, Any], history_unavailable: bool = False,
    adjustment_state: Optional[str] = None, provisional_kcal: Optional[float] = None,
) -> DayEnergyEstimate:
    base = _round_kcal(base_raw)
    ajuste = _round_kcal(adjustment_raw)
    estimado = _round_kcal(base + ajuste)
    nivel = confidence_level(confidence).value
    snapshot = {
        **snapshot,
        "date": day.isoformat(),
        "base_tdee": base,
        "activity_adjustment": ajuste,
        "estimated_tdee_today": estimado,
        "confidence": round(confidence, CONFIDENCE_PUBLIC_DECIMALS),
        "confidence_level": nivel,
    }
    return DayEnergyEstimate(
        day=day,
        estimated_kcal=estimado,
        base_kcal=base,
        adjustment_kcal=ajuste,
        confidence=round(confidence, CONFIDENCE_PUBLIC_DECIMALS),
        confidence_level=nivel,
        bootstrap=bootstrap,
        activity_pending=pending,
        day_open=open_day,
        algorithm_version=ALGORITHM_VERSION,
        snapshot=snapshot,
        history_unavailable=history_unavailable,
        adjustment_state=adjustment_state,
        provisional_activity_kcal=None if provisional_kcal is None else _round_kcal(provisional_kcal),
    )


@dataclass(frozen=True)
class ProvisionalActivity:
    """Atividade provisória do dia (#364), por origem: `imported_kcal` (Intervals, já normalizada e deduplicada por
    `activity_energy`) e `app_only_kcal` (treino concluído no app sem atividade correspondente; entra SÓ aqui)."""

    imported_kcal: float = 0.0
    app_only_kcal: float = 0.0
    # Sessões do app que entraram em `app_only_kcal` e quantas por estimativa (MET): só exibição (natureza das kcal).
    app_only_sessions: int = 0
    app_only_estimated_sessions: int = 0

    @property
    def total_kcal(self) -> float:
        return (non_negative_number(self.imported_kcal) or 0.0) + (non_negative_number(self.app_only_kcal) or 0.0)


def _provisional_adjustment(estado: AdaptiveEnergyState, prov: Optional[ProvisionalActivity]) -> Optional[tuple[float, bool]]:
    """(ajuste, limitado) pela MESMA fórmula do confirmado, com piso `ACTIVITY_PROVISIONAL_ADJUSTMENT_MIN_KCAL`.
    `None` sem atividade computada ou sem média histórica (ajuste 0, estado `no_data`)."""
    if prov is None or prov.total_kcal <= 0.0 or estado.activity_average_kcal is None:
        return None
    bruto = (prov.total_kcal - estado.activity_average_kcal) * ACTIVITY_ADJUSTMENT_COEFFICIENT
    ajuste = _clamp(bruto, ACTIVITY_PROVISIONAL_ADJUSTMENT_MIN_KCAL, ACTIVITY_ADJUSTMENT_MAX_KCAL)
    # No provisório só o TETO gera a flag; levar ao piso zero é a regra do dia incompleto, não limite da faixa.
    return ajuste, bruto > ACTIVITY_ADJUSTMENT_MAX_KCAL


def in_provisional_window(day: date, today: date) -> bool:
    """O dia (hoje ou até `ACTIVITY_PROVISIONAL_MAX_AGE_DAYS` atrás) ainda pode receber o ajuste provisório, se não
    estiver confirmado. Única regra de idade: `estimate_for_day` e o payload dos dias usam esta função."""
    return day <= today and (today - day).days <= ACTIVITY_PROVISIONAL_MAX_AGE_DAYS


def estimate_for_day(
    states: Sequence[AdaptiveEnergyState],
    day: date,
    today: date,
    provisional: Optional[Mapping[date, ProvisionalActivity]] = None,
) -> Optional[DayEnergyEstimate]:
    """Gasto estimado de `day` a partir dos estados do `replay` (um por dia, em ordem).

    - Dia PASSADO (`day < today`): o estado DAQUELE dia (a janela que terminava nele), com o ajuste pela atividade
      que valeu (0 + `activity_pending` se o dia não foi confirmado). Sem estado para o dia: `None`.
    - Hoje e dia futuro: a BASE do estado mais recente até hoje, flag `day_in_progress`; ajuste 0 (`day_open`),
      exceto o provisório de hoje (abaixo).
    - Sem base (sem TMB): `None` (a meta já não é calculável sem TMB).
    - `provisional` (#364, por data; `None` = comportamento anterior, retrato sem campos novos): hoje e o dia anterior
      não confirmado (até `ACTIVITY_PROVISIONAL_MAX_AGE_DAYS`) usam o ajuste provisório (mesma fórmula, piso
      `ACTIVITY_PROVISIONAL_ADJUSTMENT_MIN_KCAL`, teto atual) contra a média dos dias CONFIRMADOS; sem atividade ou sem
      média, 0 (`no_data`); nesse caso o retrato ainda informa a atividade do dia (só exibição, fora do hash).
      Dia confirmado usa o ajuste confirmado (`ADJUSTMENT_STATE_CONFIRMED`). Nada disso toca o `replay`/calibração."""
    por_dia = {estado.day: estado for estado in states}
    aberto = day >= today
    if aberto:
        candidatos = [d for d in por_dia if d <= today]
        if not candidatos:
            return None
        estado = por_dia[max(candidatos)]
    else:
        estado = por_dia.get(day)
        if estado is None:
            return None
    if estado.base_kcal is None:
        return None
    retrato = estado.to_public_dict()
    retrato["state_date"] = estado.day.isoformat()
    flags = list(retrato["data_quality_flags"])
    nao_confirmado = aberto or FLAG_ACTIVITY_PENDING in flags
    prov = provisional.get(day) if provisional is not None else None
    elegivel = nao_confirmado and in_provisional_window(day, today)
    calculo = _provisional_adjustment(estado, prov) if elegivel else None
    if aberto:
        ajuste = 0.0
        if FLAG_DAY_IN_PROGRESS not in flags:
            flags.append(FLAG_DAY_IN_PROGRESS)
        flags = [f for f in flags if f != FLAG_ACTIVITY_PENDING]
        pendente = False
    else:
        ajuste = estado.activity_adjustment_kcal
        pendente = FLAG_ACTIVITY_PENDING in flags
    situacao: Optional[str] = None
    provisorio_kcal: Optional[float] = None
    if provisional is not None:
        situacao = ADJUSTMENT_STATE_NO_DATA if nao_confirmado else ADJUSTMENT_STATE_CONFIRMED
        if calculo is not None:
            ajuste, limitado = calculo
            situacao, provisorio_kcal, pendente = ADJUSTMENT_STATE_PROVISIONAL, prov.total_kcal, False
            flags = [f for f in flags if f != FLAG_ACTIVITY_PENDING]
            if limitado:
                flags.append(FLAG_ADJUSTMENT_CLAMPED)
        retrato["activity_adjustment_state"] = situacao
        retrato["provisional_activity_calories"] = None if provisorio_kcal is None else _round_kcal(provisorio_kcal)
        # Só exibição: a atividade do dia aparece também em `no_data` (ajuste 0); nada disto entra no hash (`to_dict`).
        mostrar = elegivel and prov is not None and prov.total_kcal > 0.0
        if mostrar and provisorio_kcal is None:
            retrato["provisional_activity_calories"] = _round_kcal(prov.total_kcal)
        retrato["provisional_imported_calories"] = _round_kcal(prov.imported_kcal) if mostrar else None
        retrato["provisional_app_only_calories"] = _round_kcal(prov.app_only_kcal) if mostrar else None
        retrato["provisional_app_only_sessions"] = prov.app_only_sessions if mostrar else None
        retrato["provisional_app_only_estimated_sessions"] = prov.app_only_estimated_sessions if mostrar else None
    retrato["data_quality_flags"] = list(dict.fromkeys(flags))
    return _estimate_from(
        day, estado.base_kcal, ajuste, estado.confidence, estado.adaptive_kcal is None, pendente, aberto, retrato,
        adjustment_state=situacao, provisional_kcal=provisorio_kcal,
    )


def bootstrap_only_estimate(day: date, bmr_kcal: Any, history_unavailable: bool = False) -> Optional[DayEnergyEstimate]:
    """Estimativa inicial SEM histórico (plano adaptativo recém-publicado, prévia do rascunho, referências do
    check-in): TMB × fator sedentário (`BOOTSTRAP_ACTIVITY_FACTOR`), sem atividade nem ajuste, confiança 0. `None`
    sem TMB. `history_unavailable=True` marca que a leitura do histórico falhou (flag `history_unavailable`)."""
    tmb = positive_number(bmr_kcal)
    if tmb is None:
        return None
    retrato: dict[str, Any] = {
        "bmr": _round_kcal(tmb),
        "bootstrap_tdee": _round_kcal(tmb * BOOTSTRAP_ACTIVITY_FACTOR),
        "observed_tdee": None,
        "adaptive_tdee": None,
        "valid_days": 0,
        "window_days": 0,
        "last_update_date": None,
        "algorithm_version": ALGORITHM_VERSION,
        "data_quality_flags": [FLAG_ADAPTIVE_UNAVAILABLE, *([FLAG_HISTORY_UNAVAILABLE] if history_unavailable else [])],
        "suspension_reasons": [],
    }
    return _estimate_from(
        day, tmb * BOOTSTRAP_ACTIVITY_FACTOR, 0.0, 0.0, True, False, False, retrato, history_unavailable=history_unavailable
    )
