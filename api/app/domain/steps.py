"""Dono dos passos diarios (#590): teto, fonte, maior valor do dia e media de 7 dias.

Python puro, sem I/O e sem relogio: `today` entra por parametro. Regras:
- teto plausivel por dia (`STEPS_MAX_PER_DAY`); passos inteiros >= 0;
- fonte curta normalizada (minusculas, `[a-z0-9_.-]`);
- varias fontes no mesmo dia: vale o MAIOR valor, nunca a soma (contam os mesmos passos);
- reenvio do mesmo dia e fonte guarda o maior (o total so cresce ao longo do dia);
- ausencia e ausencia: dia sem registro fica `None`, nunca 0, e nao entra na media;
- media de 7 dias = media dos dias REGISTRADOS na janela de `STEPS_AVG_WINDOW_DAYS` dias
  que termina no dia de referencia (inclusive), arredondada para inteiro (meio para cima).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Iterable, Literal, Mapping, Optional

STEPS_MIN = 0
STEPS_MAX_PER_DAY = 100_000
STEPS_AVG_WINDOW_DAYS = 7
STEPS_SOURCE_MAX_LENGTH = 32
STEPS_PERIOD_MAX_DAYS = 366
STEPS_PERIOD_DEFAULT_DAYS = 30
_SOURCE_RE = re.compile(r"^[a-z0-9_.-]+$")

STEPS_ERROR_RANGE = f"steps deve ser um inteiro entre {STEPS_MIN} e {STEPS_MAX_PER_DAY}."
STEPS_ERROR_SOURCE = (
    f"source deve ter de 1 a {STEPS_SOURCE_MAX_LENGTH} caracteres em a-z, 0-9, '_', '.' ou '-'."
)

SOURCE_DAY = "day"
SOURCE_AVG7 = "avg7"


def validate_steps(value: Any) -> int:
    """Passos do dia ou `ValueError` (inteiro de verdade, `bool` recusado, dentro do teto)."""
    if isinstance(value, bool) or not isinstance(value, int) or not STEPS_MIN <= value <= STEPS_MAX_PER_DAY:
        raise ValueError(STEPS_ERROR_RANGE)
    return value


def normalize_source(value: Any) -> str:
    """Fonte normalizada (strip + minusculas) ou `ValueError`."""
    text = value.strip().lower() if isinstance(value, str) else ""
    if not text or len(text) > STEPS_SOURCE_MAX_LENGTH or not _SOURCE_RE.match(text):
        raise ValueError(STEPS_ERROR_SOURCE)
    return text


def _as_date(value: Any) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])


def daily_max(rows: Iterable[Mapping[str, Any]]) -> dict[date, tuple[int, str]]:
    """Linhas cruas (`local_date`, `steps`, `source`) -> {dia: (maior valor, fonte dele)}."""
    out: dict[date, tuple[int, str]] = {}
    for row in rows:
        if row.get("steps") is None:
            continue
        day, steps = _as_date(row["local_date"]), int(row["steps"])
        if day not in out or steps > out[day][0]:
            out[day] = (steps, str(row.get("source") or ""))
    return out


def _round_half_up(value: float) -> int:
    return int(value + 0.5)


@dataclass(frozen=True)
class Avg7:
    value: Optional[int]  # None = nenhum dia registrado na janela
    days_count: int
    window_start: date
    window_end: date


def avg7(by_day: Mapping[date, tuple[int, str]], end: date) -> Avg7:
    """Media dos dias registrados na janela [end - 6, end]; sem registro -> `value=None`."""
    start = end - timedelta(days=STEPS_AVG_WINDOW_DAYS - 1)
    values = [v[0] for d, v in by_day.items() if start <= d <= end]
    value = _round_half_up(sum(values) / len(values)) if values else None
    return Avg7(value, len(values), start, end)


@dataclass(frozen=True)
class StepsForDay:
    steps: Optional[int]  # None = sem registro no dia e nenhum na janela anterior
    source: Optional[Literal["day", "avg7"]]
    last_date: Optional[date]  # ultimo dia registrado ate `day` (inclusive)


def steps_for_day(rows: Iterable[Mapping[str, Any]], day: date) -> StepsForDay:
    """Passos do dia: o registrado (`source='day'`); sem registro, a media dos 7 dias ANTERIORES
    registrados (`'avg7'`, janela [day - 7, day - 1]); sem nada, `steps=None` e `source=None`."""
    by_day = {d: v for d, v in daily_max(rows).items() if d <= day}
    last = max(by_day) if by_day else None
    if day in by_day:
        return StepsForDay(by_day[day][0], SOURCE_DAY, last)
    media = avg7(by_day, day - timedelta(days=1)).value
    return StepsForDay(media, SOURCE_AVG7 if media is not None else None, last)


def summarize_period(
    rows: Iterable[Mapping[str, Any]], start: date, end: date, *, today: date,
) -> dict[str, Any]:
    """Resposta pronta da leitura por periodo: um item por dia (sem registro = `steps: None`),
    ultimo registro ate `end` (com data e se e hoje) e media de 7 dias terminando em `end`.

    `rows` deve cobrir a janela da media (`end - 6`) e pode trazer o ultimo dia registrado antes dela."""
    by_day = daily_max(rows)
    days = []
    cursor = start
    while cursor <= end:
        hit = by_day.get(cursor)
        days.append({
            "local_date": cursor.isoformat(),
            "steps": hit[0] if hit else None,
            "source": hit[1] if hit else None,
            "registered": hit is not None,
        })
        cursor += timedelta(days=1)
    candidates = {d: v for d, v in by_day.items() if d <= end}
    last_day = max(candidates) if candidates else None
    media = avg7(by_day, end)
    return {
        "date_from": start.isoformat(),
        "date_to": end.isoformat(),
        "days": days,
        "latest": None if last_day is None else {
            "local_date": last_day.isoformat(),
            "steps": candidates[last_day][0],
            "source": candidates[last_day][1],
            "is_today": last_day == today,
            "days_ago": (today - last_day).days,
        },
        "avg_7d": {
            "value": media.value,
            "days_count": media.days_count,
            "window_days": STEPS_AVG_WINDOW_DAYS,
            "window_start": media.window_start.isoformat(),
            "window_end": media.window_end.isoformat(),
        },
        "max_steps_per_day": STEPS_MAX_PER_DAY,
    }
