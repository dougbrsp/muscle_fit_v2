"""Divergência entre o gasto ESTIMADO pelo modo do plano e o IMPLÍCITO pela ingestão e pela balança (#643 E2a).

Dono único. SÓ LEITURA: nada daqui muda meta, plano ou o estimador adaptativo.

Por janela (`CHECK_WINDOWS_DAYS`, as N últimas posições da série):
    implícito   = `adaptive_tdee.observed_tdee` (conta e limiares são de lá)
    estimado    = média do gasto estimado (mesma fração mínima de dias da ingestão)
    divergência = estimado − implícito
    margem 95%  = z × raiz((EP_inclinação × densidade)² + EP_ingestão²)

O resíduo do peso é autocorrelacionado, e o erro-padrão do OLS simples fica otimista. `EP_inclinação` é a variância
exata do coeficiente do OLS sob AR(1): s² × Σij (xi−x̄)(xj−x̄) r^|xi−xj| / Sxx², com s² = SSR/(n−2) e r = autocorrelação
de defasagem 1 dos resíduos (pares de dias seguidos). Janela curta subestima r: o piso
`RESIDUAL_AUTOCORRELATION_FLOOR` é premissa de desenho, sem fonte bibliográfica; o r usado fica entre ele e
`MAX_RESIDUAL_AUTOCORRELATION`.

A janela parte do último degrau de patamar do peso (`weight_trend.assess_window(...).segment_start`; o ponto do degrau
entra), para o salto não virar inclinação: peso, ingestão e estimado são do mesmo período, como em `adaptive_energy._evaluate_window`.
`used_days` diz quantos dias sobraram; a precisão da leitura e o texto saem dele.

Sem dados não há número: a janela sai com `INSUFFICIENT_DATA` e os motivos (inclusive margem que arredonda para zero).
Quais pesagens, refeições e dias de estimado valem é decidido aqui (`applies`, `closed_days`, `check_days`); o serviço
só lê e chama. Textos pt-BR em `labels`.
Módulo PURO: sem banco, sem I/O.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from datetime import date, timedelta
from enum import Enum
from typing import Any, Final, Mapping, Optional, Sequence

from . import strength_energy
from .adaptive_energy import DayStatus, WindowDay
from .adaptive_tdee import (
    LIMIT_TOO_FEW_WEIGHTS,
    MIN_LOGGED_DAYS_SHARE,
    MIN_WINDOW_DAYS,
    PREFERRED_WINDOW_DAYS,
    observed_tdee,
)
from .anthropometrics import non_negative_number, positive_number
from .energy_density import tissue_energy_density
from .energy_expenditure import TdeeMode
from .weight_trend import SLOPE_SE_MIN_READINGS, TrendPoint, assess_window

EXPENDITURE_CHECK_VERSION: Final[str] = "expenditure-check-v1"
CHECK_WINDOWS_DAYS: Final[tuple[int, int]] = (MIN_WINDOW_DAYS, PREFERRED_WINDOW_DAYS)
CHECK_MARGIN_Z: Final[float] = 1.96  # 95%
MAX_RESIDUAL_AUTOCORRELATION: Final[float] = 0.9
RESIDUAL_AUTOCORRELATION_FLOOR: Final[float] = 0.5

LIMIT_TOO_FEW_ESTIMATED_DAYS: Final[str] = "too_few_estimated_days"
LIMIT_WINDOW_NOT_FILLED: Final[str] = "window_not_filled"  # menos dias fechados do que a janela pede
LIMIT_NO_VARIATION: Final[str] = "no_variation_for_margin"  # margem 0: qualquer diferença passaria dela


class CheckStatus(str, Enum):
    INSUFFICIENT_DATA = "insufficient_data"
    WITHIN_MARGIN = "within_margin"
    ESTIMATE_ABOVE = "estimate_above"
    ESTIMATE_BELOW = "estimate_below"


@dataclass(frozen=True)
class CheckDay:
    """Um dia FECHADO; None = desconhecido. `estimated_kcal`: gasto do dia pelo plano vigente; `intake_kcal`: só de dia
    COMPLETE; `weight_kg`: None também em dia com `adaptive_energy.WindowDay.phase_excluded`; `level_shift`: a pesagem
    do dia abre um patamar novo."""

    day: date
    estimated_kcal: Optional[float] = None
    intake_kcal: Optional[float] = None
    weight_kg: Optional[float] = None
    level_shift: bool = False


def applies(settings_or_mode: Any) -> bool:
    """O quadro aparece? `settings_or_mode`: `PlanSettings`, `TdeeMode` ou None (sem plano)."""
    modo = getattr(settings_or_mode, "tdee_mode", settings_or_mode)
    return modo is not None and TdeeMode(modo) != TdeeMode.ADAPTIVE_BALANCE


def closed_days(today: date) -> tuple[date, ...]:
    """Os dias fechados da maior janela, em ordem, terminando em ontem."""
    return tuple(today - timedelta(days=i) for i in range(max(CHECK_WINDOWS_DAYS), 0, -1))


def check_days(
    days: Sequence[date],
    window_by_day: Mapping[date, WindowDay],
    estimated_by_day: Mapping[date, Optional[float]],
    tdee_mode: TdeeMode,
    intervals_in_sync: bool,
) -> list[CheckDay]:
    """Um `CheckDay` por data de `days` (leitura que falta = desconhecido). No automático fora de sincronia o estimado
    dos dias passados sairia do fallback do perfil: fica desconhecido."""
    confiavel = TdeeMode(tdee_mode) != TdeeMode.AUTO_INTERVALS or intervals_in_sync
    montados = []
    for dia in days:
        lido = window_by_day.get(dia)
        pesou = lido is not None and lido.weight.used and not lido.phase_excluded
        montados.append(
            CheckDay(
                day=dia,
                estimated_kcal=estimated_by_day.get(dia) if confiavel else None,
                intake_kcal=lido.intake_kcal if lido is not None and lido.status == DayStatus.COMPLETE else None,
                weight_kg=lido.weight.measured_kg if pesou else None,
                level_shift=pesou and lido.weight.level_shift,
            )
        )
    return montados


@dataclass(frozen=True)
class ShadowBase:
    """Base do estimador adaptativo, exibida só como referência (`confidence_level` = valor de `ConfidenceLevel`)."""

    kcal: Optional[float] = None
    confidence_level: Optional[str] = None
    last_update_day: Optional[date] = None
    algorithm_version: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "kcal": None if self.kcal is None else round(self.kcal),
            "confidence_level": self.confidence_level,
            "last_update_day": None if self.last_update_day is None else self.last_update_day.isoformat(),
            "algorithm_version": self.algorithm_version,
        }


@dataclass(frozen=True)
class CheckWindow:
    """kcal/dia inteiras; todas None com `INSUFFICIENT_DATA`. O status sai dos valores sem arredondar.
    `used_days`: dias que entraram na conta (menos que `window_days` = corte no degrau; 0 = janela não preenchida)."""

    window_days: int
    status: CheckStatus
    used_days: int
    estimated_kcal: Optional[int] = None
    implied_kcal: Optional[int] = None
    divergence_kcal: Optional[int] = None
    margin_kcal: Optional[int] = None
    limitations: tuple[str, ...] = ()

    @property
    def imprecise(self) -> bool:
        return self.used_days < PREFERRED_WINDOW_DAYS

    def to_dict(self) -> dict[str, Any]:
        return {
            "window_days": self.window_days,
            "used_days": self.used_days,
            "status": self.status.value,
            "estimated_kcal": self.estimated_kcal,
            "implied_kcal": self.implied_kcal,
            "divergence_kcal": self.divergence_kcal,
            "margin_kcal": self.margin_kcal,
            "imprecise": self.imprecise,
            "limitations": list(self.limitations),
        }


@dataclass(frozen=True)
class ExpenditureCheck:
    windows: tuple[CheckWindow, ...]
    shadow_base: ShadowBase

    def data(self) -> dict[str, Any]:
        """Números e códigos, sem texto (o que o snapshot grava)."""
        return {"windows": [w.to_dict() for w in self.windows], "shadow_base": self.shadow_base.to_dict()}

    def to_dict(self) -> dict[str, Any]:
        return _with_texts(self.data())


def residual_autocorrelation(xs: Sequence[float], residuals: Sequence[float]) -> float:
    """Defasagem 1 (só pares de dias seguidos), entre o piso e o teto; sem pares vale o piso."""
    por_dia = dict(zip(xs, residuals))
    pares = [e * por_dia[x + 1] for x, e in por_dia.items() if x + 1 in por_dia]
    variancia = sum(e * e for e in residuals) / len(residuals)
    r = sum(pares) / len(pares) / variancia if pares and variancia > 0 else 0.0
    return min(max(r, RESIDUAL_AUTOCORRELATION_FLOOR), MAX_RESIDUAL_AUTOCORRELATION)


def ar1_slope_standard_error(xs: Sequence[float], residuals: Sequence[float], r: float) -> float:
    """Erro-padrão da inclinação do OLS com erros AR(1) de autocorrelação `r` (r = 0: o OLS simples). Exige n > 2 e
    dias distintos."""
    media = sum(xs) / len(xs)
    desvios = [(x, x - media) for x in xs]
    sxx = sum(d * d for _, d in desvios)
    s2 = sum(e * e for e in residuals) / (len(xs) - 2)
    soma = sum(di * dj * r ** abs(xi - xj) for xi, di in desvios for xj, dj in desvios)
    return math.sqrt(s2 * soma) / sxx


def weight_slope_standard_error(weight_kg: Sequence[Optional[float]], slope: float) -> Optional[float]:
    """Erro-padrão AR(1) (kg/dia) da inclinação `slope` das pesagens (um item por dia, None = sem); None com pesagens de
    menos para medi-lo. Usado pela margem do quadro e pela do check-in semanal (#696)."""
    pontos = [(float(i), kg) for i, kg in enumerate(map(positive_number, weight_kg)) if kg is not None]
    if len(pontos) < SLOPE_SE_MIN_READINGS:
        return None
    xs = [x for x, _ in pontos]
    media_x = sum(xs) / len(xs)
    media_y = sum(kg for _, kg in pontos) / len(pontos)
    residuos = [kg - media_y - slope * (x - media_x) for x, kg in pontos]
    return ar1_slope_standard_error(xs, residuos, residual_autocorrelation(xs, residuos))


def _margin(
    weight_kg: Sequence[Optional[float]], intake_kcal: Sequence[Optional[float]], slope: float, density: float
) -> Optional[float]:
    """Margem de 95% do gasto implícito; None com pesagens de menos para medir a precisão da inclinação."""
    ep_inclinacao = weight_slope_standard_error(weight_kg, slope)
    if ep_inclinacao is None:
        return None
    consumos = [v for v in map(non_negative_number, intake_kcal) if v is not None]
    ep_ingestao = statistics.stdev(consumos) / math.sqrt(len(consumos))
    return CHECK_MARGIN_Z * math.hypot(ep_inclinacao * density, ep_ingestao)


def _window(days: Sequence[CheckDay], size: int, fat_mass_kg: Any) -> CheckWindow:
    if len(days) < size:
        return CheckWindow(size, CheckStatus.INSUFFICIENT_DATA, 0, limitations=(LIMIT_WINDOW_NOT_FILLED,))
    janela = days[-size:]
    # Só o corte de segmento do dono interessa aqui; o histórico (0) só afetaria as flags de suficiência.
    pontos = [TrendPoint(d.day, d.weight_kg, None, level_shift=d.level_shift) for d in janela]
    janela = janela[assess_window(pontos, 0).segment_start:]
    ingestao = [d.intake_kcal for d in janela]
    pesos = [d.weight_kg for d in janela]
    observado = observed_tdee(ingestao, pesos, fat_mass_kg)
    limitacoes = list(observado.limitations)
    estimados = [v for v in (positive_number(d.estimated_kcal) for d in janela) if v is not None]
    estimado = sum(estimados) / len(estimados) if len(estimados) / len(janela) >= MIN_LOGGED_DAYS_SHARE else None
    if estimado is None:
        limitacoes.append(LIMIT_TOO_FEW_ESTIMATED_DAYS)
    margem = None
    if observado.computable:
        margem = _margin(pesos, ingestao, observado.weight_trend.slope_kg_per_day, tissue_energy_density(fat_mass_kg))
        if margem is None:
            limitacoes.append(LIMIT_TOO_FEW_WEIGHTS)
        elif round(margem) == 0:  # o que a tela mostraria como "± 0" (cobre o resíduo de ponto flutuante)
            limitacoes.append(LIMIT_NO_VARIATION)
            margem = None
    if estimado is None or margem is None:
        return CheckWindow(size, CheckStatus.INSUFFICIENT_DATA, len(janela), limitations=tuple(limitacoes))
    diferenca = estimado - observado.kcal
    if abs(diferenca) <= margem:
        status = CheckStatus.WITHIN_MARGIN
    else:
        status = CheckStatus.ESTIMATE_ABOVE if diferenca > 0 else CheckStatus.ESTIMATE_BELOW
    return CheckWindow(size, status, len(janela), round(estimado), round(observado.kcal), round(diferenca), round(margem))


def check_expenditure(days: Sequence[CheckDay], fat_mass_kg: Any, shadow_base: ShadowBase = ShadowBase()) -> ExpenditureCheck:
    """`days`: um item por dia fechado, em ordem e sem buracos (dia sem registro vem com None), terminando em ontem."""
    dias = tuple(days)
    if any(depois.day - antes.day != timedelta(days=1) for antes, depois in zip(dias, dias[1:])):
        raise ValueError("check_days_not_consecutive")
    return ExpenditureCheck(tuple(_window(dias, size, fat_mass_kg) for size in CHECK_WINDOWS_DAYS), shadow_base)


def _with_texts(data: Mapping[str, Any]) -> dict[str, Any]:
    from . import labels  # tardio: `labels` importa este módulo

    return {
        "windows": [labels.expenditure_check_window(w) for w in data.get("windows") or ()],
        "shadow_base": labels.expenditure_check_shadow_base(data.get("shadow_base") or {}),
    }


def snapshot(check: ExpenditureCheck, generated_on: date, tdee_mode: TdeeMode) -> dict[str, Any]:
    """O que o check-in grava: números e códigos, JSON puro."""
    modo = TdeeMode(tdee_mode)
    return {
        "version": EXPENDITURE_CHECK_VERSION,
        "generated_on": generated_on.isoformat(),
        "tdee_mode": modo.value,
        "strength_model_version": strength_energy.STRENGTH_MODEL_VERSION if modo == TdeeMode.NEAT_STEPS else None,
        **check.data(),
    }


def snapshot_public(data: Mapping[str, Any]) -> dict[str, Any]:
    """Snapshot gravado -> bloco público com os textos (tolera campo ausente); é o valor daquela data."""
    from . import labels  # tardio: `labels` importa este módulo

    return {
        **{chave: data.get(chave) for chave in ("version", "generated_on", "tdee_mode", "strength_model_version")},
        **_with_texts(data),
        "recorded_label": labels.expenditure_check_recorded_label(data.get("generated_on")),
    }


__all__ = [
    "CHECK_MARGIN_Z",
    "CHECK_WINDOWS_DAYS",
    "EXPENDITURE_CHECK_VERSION",
    "LIMIT_NO_VARIATION",
    "LIMIT_TOO_FEW_ESTIMATED_DAYS",
    "LIMIT_WINDOW_NOT_FILLED",
    "MAX_RESIDUAL_AUTOCORRELATION",
    "RESIDUAL_AUTOCORRELATION_FLOOR",
    "CheckDay",
    "CheckStatus",
    "CheckWindow",
    "ExpenditureCheck",
    "ShadowBase",
    "applies",
    "ar1_slope_standard_error",
    "check_days",
    "check_expenditure",
    "closed_days",
    "residual_autocorrelation",
    "snapshot",
    "snapshot_public",
    "weight_slope_standard_error",
]
