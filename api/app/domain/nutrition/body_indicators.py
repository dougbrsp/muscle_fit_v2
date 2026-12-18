"""Indicadores derivados das medidas por fita (#572): séries de RCQ
(cintura/quadril) e de %G pela Marinha dos EUA, com valor atual, variações e
sinal de variação brusca.

Dono único (mapa `docs/motores/FONTES_DA_VERDADE.md`, linha "Indicadores
corporais"; guarda `indicadores_corporais` em
`api/tests/unit/test_guarda_fontes_da_verdade.py`). As fórmulas são de
`body_composition` (`waist_to_hip`, `navy_body_fat`); aqui só a montagem.

- Pareamento por data: um ponto só existe na data em que TODAS as medidas
  necessárias foram registradas no mesmo dia (RCQ: cintura e quadril; Marinha:
  pescoço e cintura, e quadril para mulher). Sem interpolação.
- Variações do valor mais recente: contra a leitura anterior da série e contra
  a média das até `ROLLING_MEAN_PREVIOUS` leituras anteriores.
- Variação brusca: alguma circunferência usada no ponto variou
  >= `ABRUPT_CHANGE_CM` contra a leitura anterior DO MESMO LOCAL (pareada ou
  não), com intervalo <= `ABRUPT_MAX_GAP_DAYS`. O ponto continua na série.
- Arredondamento: o motor devolve os valores já arredondados para exibição
  (RCQ `WAIST_HIP_DECIMALS`, %G `BODY_FAT_DECIMALS`) e calcula as variações a
  partir dos valores arredondados, para a conta da tela fechar com o que ela
  mostra. A tela só formata.
- %G fora de `BODY_FAT_RANGE_VALID` é descartado (regra do dono
  `body_composition.body_fat_is_valid`): a data vira lacuna.
- Histórico antes da janela (`display_from`): os pontos exibidos são só os de
  `local_date >= display_from`, mas a leitura anterior, a média das anteriores
  e a variação brusca consideram também as leituras anteriores à janela que o
  chamador carregar (até `HISTORY_READINGS_BEFORE_WINDOW` linhas).
- Circunferência <= 0 ou não numérica é descartada (`positive_number`).
- Medida repetida no mesmo dia e local: vence a última na ordem recebida (a de
  `body_service.measurement_points`: data, id). A tabela tem UNIQUE
  (user_id, local_date, site), então na prática não há repetição.

Módulo PURO: sem banco, sem FastAPI, sem I/O.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Final, Iterable, Optional

from ..body_measurement_sites import HIP_SITE, NECK_SITE, WAIST_SITE
from .anthropometrics import Sex, height_is_valid, normalize_sex, positive_number
from .body_composition import (
    NAVY_TYPICAL_ERROR_PP_MAX,
    NAVY_TYPICAL_ERROR_PP_MIN,
    body_fat_is_valid,
    navy_body_fat,
    waist_to_hip,
)

ROLLING_MEAN_PREVIOUS: Final[int] = 4
ABRUPT_CHANGE_CM: Final[float] = 2.0
ABRUPT_MAX_GAP_DAYS: Final[int] = 3
# Casas da diferença entre medidas antes de comparar com o limiar (a fita tem 1 casa).
ABRUPT_CHANGE_DECIMALS: Final[int] = 1

# Leituras de pescoço/cintura/quadril anteriores à janela que o consumidor
# carrega: 3 locais × (ROLLING_MEAN_PREVIOUS + 1) datas × folga 4 para datas sem
# par e para a leitura anterior do mesmo local (variação brusca).
# shortcut: limite por linhas não garante 4 datas pareadas se houver muitas
# leituras soltas intercaladas; trocar por busca de datas distintas se ocorrer.
HISTORY_READINGS_BEFORE_WINDOW: Final[int] = 60

WAIST_HIP_DECIMALS: Final[int] = 3
BODY_FAT_DECIMALS: Final[int] = 1

MISSING_HEIGHT: Final[str] = "missing_height"
MISSING_SEX: Final[str] = "missing_sex"
NO_PAIRED_DATES: Final[str] = "no_paired_dates"
# Há ponto pareado só antes de `display_from`: nada a exibir na janela.
NO_POINTS_IN_WINDOW: Final[str] = "no_points_in_window"

Reading = tuple[date, str, float]


def _by_site(readings: Iterable[Reading]) -> dict[str, dict[date, float]]:
    """{local: {data: cm}}; repetição no mesmo dia e local -> a última vence."""
    out: dict[str, dict[date, float]] = {}
    for day, site, cm in readings:
        valor = positive_number(cm)
        if valor is not None:
            out.setdefault(site, {})[day] = valor
    return out


def _abrupt_sites(sites_used: tuple[str, ...], day: date, by_site: dict[str, dict[date, float]]) -> list[str]:
    flagged: list[str] = []
    for site in sites_used:
        series = by_site[site]
        before = [d for d in series if d < day]
        if not before:
            continue
        previous_day = max(before)
        change = round(abs(series[day] - series[previous_day]), ABRUPT_CHANGE_DECIMALS)
        if change >= ABRUPT_CHANGE_CM and (day - previous_day).days <= ABRUPT_MAX_GAP_DAYS:
            flagged.append(site)
    return flagged


def _series(
    all_points: list[dict[str, Any]], decimals: int, missing_reason: Optional[str], display_from: Optional[date] = None
) -> dict[str, Any]:
    """`all_points` em ordem de data, com o histórico; exibe só `>= display_from`."""
    points = [p for p in all_points if display_from is None or p["local_date"] >= display_from]
    if not points and missing_reason is None:
        missing_reason = NO_POINTS_IN_WINDOW if all_points else NO_PAIRED_DATES
    latest = points[-1] if points else None
    before = all_points[: all_points.index(latest)] if latest else []
    previous = before[-1] if before else None
    window = [p["value"] for p in before[-ROLLING_MEAN_PREVIOUS:]]
    mean_previous = round(sum(window) / len(window), decimals) if window else None
    return {
        "decimals": decimals,
        "missing_reason": missing_reason,
        "points": points,
        "latest": {"local_date": latest["local_date"], "value": latest["value"]} if latest else None,
        "previous": {"local_date": previous["local_date"], "value": previous["value"]} if previous else None,
        "delta_previous": round(latest["value"] - previous["value"], decimals) if previous else None,
        "mean_previous": mean_previous,
        "mean_previous_count": len(window),
        "delta_mean": round(latest["value"] - mean_previous, decimals) if mean_previous is not None else None,
    }


def _point(day: date, value: float, decimals: int, sites_used: tuple[str, ...], by_site) -> dict[str, Any]:
    flagged = _abrupt_sites(sites_used, day, by_site)
    return {"local_date": day, "value": round(value, decimals), "abrupt": bool(flagged), "abrupt_sites": flagged}


def waist_hip_series(readings: Iterable[Reading], *, display_from: Optional[date] = None) -> dict[str, Any]:
    """Série de RCQ: um ponto por data com cintura e quadril."""
    by_site = _by_site(readings)
    waist, hip = by_site.get(WAIST_SITE, {}), by_site.get(HIP_SITE, {})
    sites = (WAIST_SITE, HIP_SITE)
    points = []
    for day in sorted(waist.keys() & hip.keys()):
        value = waist_to_hip(waist[day], hip[day])
        if value is not None:
            points.append(_point(day, value, WAIST_HIP_DECIMALS, sites, by_site))
    return _series(points, WAIST_HIP_DECIMALS, None, display_from)


def navy_body_fat_series(
    readings: Iterable[Reading], *, height_cm: Any, sex: Any, display_from: Optional[date] = None
) -> dict[str, Any]:
    """Série de %G Marinha: um ponto por data com pescoço e cintura (e quadril
    para mulher). Sem altura válida ou sem sexo masculino/feminino -> série
    vazia com o motivo."""
    sexo = normalize_sex(sex)
    if not height_is_valid(height_cm):
        return _series([], BODY_FAT_DECIMALS, MISSING_HEIGHT)
    if sexo not in (Sex.MALE, Sex.FEMALE):
        return _series([], BODY_FAT_DECIMALS, MISSING_SEX)
    by_site = _by_site(readings)
    sites = (NECK_SITE, WAIST_SITE) + ((HIP_SITE,) if sexo == Sex.FEMALE else ())
    days = set.intersection(*(set(by_site.get(site, {})) for site in sites))
    points = []
    for day in sorted(days):
        hip = by_site[HIP_SITE][day] if sexo == Sex.FEMALE else None
        value = navy_body_fat(sexo, height_cm, by_site[NECK_SITE][day], by_site[WAIST_SITE][day], hip)
        if value is not None and body_fat_is_valid(value):
            points.append(_point(day, value, BODY_FAT_DECIMALS, sites, by_site))
    return _series(points, BODY_FAT_DECIMALS, None, display_from)


def body_indicators(
    readings: Iterable[Reading], *, height_cm: Any, sex: Any, display_from: Optional[date] = None
) -> dict[str, Any]:
    """As duas séries e os parâmetros que a tela cita (sem número escrito no front).
    `readings` pode trazer histórico anterior a `display_from` (ver docstring do módulo)."""
    readings = list(readings)
    return {
        "waist_hip": waist_hip_series(readings, display_from=display_from),
        "navy_body_fat": navy_body_fat_series(readings, height_cm=height_cm, sex=sex, display_from=display_from),
        "rolling_mean_previous": ROLLING_MEAN_PREVIOUS,
        "abrupt_change_cm": ABRUPT_CHANGE_CM,
        "abrupt_max_gap_days": ABRUPT_MAX_GAP_DAYS,
        "navy_typical_error_pp_min": NAVY_TYPICAL_ERROR_PP_MIN,
        "navy_typical_error_pp_max": NAVY_TYPICAL_ERROR_PP_MAX,
    }


__all__ = [
    "ABRUPT_CHANGE_CM",
    "ABRUPT_MAX_GAP_DAYS",
    "BODY_FAT_DECIMALS",
    "HISTORY_READINGS_BEFORE_WINDOW",
    "MISSING_HEIGHT",
    "MISSING_SEX",
    "NO_PAIRED_DATES",
    "NO_POINTS_IN_WINDOW",
    "ROLLING_MEAN_PREVIOUS",
    "WAIST_HIP_DECIMALS",
    "body_indicators",
    "navy_body_fat_series",
    "waist_hip_series",
]
