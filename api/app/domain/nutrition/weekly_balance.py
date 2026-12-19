"""Equilíbrio semanal do plano alimentar (issue #598, ADR 0085). DONO ÚNICO da regra: distribuição da meta da semana pelos
dias, faixas do piso e do teto. Python puro; telas, SQL e prompts só consomem o bloco pronto (`WeekDistribution.to_dict`).

Regra: alvo semanal W = soma dos alvos que o motor daria a cada dia (gasto do dia − ajuste do objetivo). Dia FIXO (já
passou, ou cortado pelo piso/teto) fica no valor dele; os LIVRES dividem o restante R = W − fixos:
    alvo(dia) = R / n_livres + `WEEKLY_BALANCE_SPREAD_SHARE` × (gasto do dia − gasto médio dos livres)
O corte do piso/teto vira dia fixo e a conta repete até estabilizar (a soma sempre fecha em W). Sem dia livre e com sobra,
o motor não quebra: devolve `LIMIT_WEEKLY_BALANCE_INFEASIBLE`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Final, Optional, Sequence

from . import energy_expenditure as ee
from . import strategy as strategy_mod
from .daily_target import PLANNED_TRAINING_SOURCES
from .energy_density import DAYS_PER_WEEK

# Quanto da diferença (gasto do dia − gasto médio) vira diferença de alvo (decisão do usuário, 2026-12-19).
WEEKLY_BALANCE_SPREAD_SHARE: Final[float] = 0.5
# Faixas do piso e do teto diários configuráveis (kcal). Teto >= piso.
WEEKLY_BALANCE_FLOOR_RANGE_KCAL: Final[tuple[int, int]] = (1000, 4000)
WEEKLY_BALANCE_CAP_RANGE_KCAL: Final[tuple[int, int]] = (1200, 8000)
# Modos com gasto variável por dia (o fator com exercício incluído é fixo e ignora a chave).
WEEKLY_BALANCE_TDEE_MODES: Final[frozenset[ee.TdeeMode]] = frozenset(
    {ee.TdeeMode.EXPLICIT_TRAINING, ee.TdeeMode.AUTO_INTERVALS, ee.TdeeMode.NEAT_STEPS, ee.TdeeMode.ADAPTIVE_BALANCE}
)
WEEKLY_BALANCE_DEFAULT_FOR_NEW_DRAFT: Final[bool] = True  # rascunho novo liga; publicado e coluna ausente = desligado
# Treinos futuros (decisão do usuário, 2026-12-19): o gasto de um dia a vir é a média do gasto real do MESMO dia da semana nas
# últimas semanas (treino com treino, descanso com descanso); esta é a janela, em semanas.
WEEKLY_BALANCE_HISTORY_WEEKS: Final[int] = 4
_MAX_PASSES: Final[int] = DAYS_PER_WEEK + 1
FORECAST_HISTORY: Final[str] = "history"  # média dos dias correspondentes
FORECAST_PLANNED: Final[str] = "planned"  # treino sem histórico: previsto do motor pelos minutos do slot
FORECAST_BASE: Final[str] = "base"  # descanso (ou adaptativo) sem histórico: gasto base do dia
FORECAST_PLANNED_TRAINING_SOURCE: Final[str] = PLANNED_TRAINING_SOURCES[0]  # origem do treino previsto pelos minutos do slot

LIMIT_WEEKLY_BALANCE_INFEASIBLE: Final[str] = "weekly_balance_infeasible"
LIMIT_WEEKLY_BALANCE_INCOMPLETE_WEEK: Final[str] = "weekly_balance_incomplete_week"
LIMIT_WEEKLY_BALANCE_NO_FORECAST: Final[str] = "weekly_balance_no_forecast"  # Modelo sem dia da semana: sem previsão dos futuros
LIMIT_WEEKLY_BALANCE_FORECAST_UNAVAILABLE: Final[str] = "weekly_balance_forecast_unavailable"  # leitura do Modelo falhou
LIMIT_WEEKLY_BALANCE_UNAVAILABLE: Final[str] = "weekly_balance_unavailable"  # dia sem gasto: volta isolado
ERR_WEEKLY_BALANCE_FLOOR_OUT_OF_RANGE: Final[str] = "param_out_of_range:weekly_balance_floor_kcal"
ERR_WEEKLY_BALANCE_CAP_OUT_OF_RANGE: Final[str] = "param_out_of_range:weekly_balance_cap_kcal"
ERR_WEEKLY_BALANCE_CAP_BELOW_FLOOR: Final[str] = "weekly_balance_cap_below_floor"
FIELD_WEEKLY_BALANCE: Final[str] = "weekly_balance"
FIELD_WEEKLY_BALANCE_FLOOR: Final[str] = "weekly_balance_floor_kcal"
FIELD_WEEKLY_BALANCE_CAP: Final[str] = "weekly_balance_cap_kcal"


def applies(tdee_mode: Any, enabled: bool, manual_macros: bool = False) -> bool:
    """A chave vale? Só nos modos de gasto variável e sem gramas manuais (a kcal delas vem das gramas)."""
    return bool(enabled) and not manual_macros and tdee_mode in WEEKLY_BALANCE_TDEE_MODES


def _in_range(value: Any, faixa: tuple[int, int]) -> Optional[int]:
    try:
        numero = int(value)
    except (TypeError, ValueError):
        return None
    return numero if faixa[0] <= numero <= faixa[1] and float(value) == numero else None


def validate_limits(floor_kcal: Any, cap_kcal: Any) -> tuple[Optional[int], Optional[int], tuple[str, ...]]:
    """(piso, teto, erros). None = não informado (piso: TMB; teto: sem teto)."""
    erros: list[str] = []
    piso = None if floor_kcal is None else _in_range(floor_kcal, WEEKLY_BALANCE_FLOOR_RANGE_KCAL)
    teto = None if cap_kcal is None else _in_range(cap_kcal, WEEKLY_BALANCE_CAP_RANGE_KCAL)
    if floor_kcal is not None and piso is None:
        erros.append(ERR_WEEKLY_BALANCE_FLOOR_OUT_OF_RANGE)
    if cap_kcal is not None and teto is None:
        erros.append(ERR_WEEKLY_BALANCE_CAP_OUT_OF_RANGE)
    if piso is not None and teto is not None and teto < piso:
        erros.append(ERR_WEEKLY_BALANCE_CAP_BELOW_FLOOR)
    return piso, teto, tuple(erros)


def effective_floor(user_floor_kcal: Optional[float], bmr_kcal: Optional[float], safety_floor_kcal: Optional[float]) -> Optional[float]:
    """Piso do dia: o configurado (ou a TMB) e nunca abaixo do piso de segurança da estratégia."""
    base = user_floor_kcal if user_floor_kcal is not None else bmr_kcal
    candidatos = [v for v in (base, safety_floor_kcal) if v is not None]
    return max(candidatos) if candidatos else None


def day_limits(
    strategy: Any, tdee_kcal: float, bmr_kcal: Optional[float], user_floor_kcal: Optional[float], user_cap_kcal: Optional[float]
) -> tuple[Optional[float], Optional[float]]:
    """(piso, teto) de kcal do dia na distribuição: o piso configurado (ou a TMB), o de segurança do cutting e o mínimo
    diário da estratégia (o MAIOR); o teto, o menor entre o configurado e o da estratégia (bulking)."""
    seguranca = strategy_mod.cutting_safety_floor_kcal(strategy, bmr_kcal)
    minimo, maximo = strategy_mod.daily_kcal_limits(strategy, tdee_kcal)
    pisos = [v for v in (effective_floor(user_floor_kcal, bmr_kcal, seguranca), minimo) if v is not None]
    tetos = [v for v in (user_cap_kcal, maximo) if v is not None]
    return (max(pisos) if pisos else None), (min(tetos) if tetos else None)


def history_dates(day: date) -> tuple[date, ...]:
    """Os mesmos dias da semana das `WEEKLY_BALANCE_HISTORY_WEEKS` semanas anteriores."""
    return tuple(day - timedelta(weeks=i) for i in range(1, WEEKLY_BALANCE_HISTORY_WEEKS + 1))


def needs_forecast(day: date, today: date, trained: bool, model_trains: bool, has_planned_snapshot: bool) -> bool:
    """O gasto do dia é previsto? Dia futuro; ou hoje ainda sem treino (nem retrato do previsto) em dia de treino do Modelo.
    Passado e treino já realizado usam o gasto real."""
    return day > today or (day == today and not trained and model_trains and not has_planned_snapshot)


def planned_minutes_by_weekday(slots: Sequence[tuple[Optional[int], bool, float]]) -> tuple[float, ...]:
    """Minutos planejados por dia da semana (índice 0 = segunda) dos slots `(weekday 1 = seg … 7 = dom | None, é_treino,
    minutos)`; descanso e slot sem dia = 0. Fonte única da soma (também usada na proposta do ciclo, `plan`)."""
    carga = [0.0] * DAYS_PER_WEEK
    for dia, treino, minutos in slots:
        if treino and dia is not None:
            carga[int(dia) - 1] += max(0.0, float(minutos or 0.0))
    return tuple(carga)


@dataclass(frozen=True)
class Forecast:
    source: str
    tdee_kcal: Optional[float] = None  # só na fonte `history`
    planned_minutes: Optional[float] = None  # só na fonte `planned`


def forecast_expenditure(
    model_trains: bool,
    history: Sequence[tuple[date, bool, Optional[float]]],
    today: date,
    is_adaptive: bool = False,
    planned_minutes: float = 0.0,
) -> Forecast:
    """Previsão do gasto de um dia: `history` = (data, treinou?, gasto real) dos dias correspondentes; só entram datas
    ANTERIORES a hoje. Média dos que têm o mesmo tipo do dia do Modelo; sem nenhum, o treino de plano NÃO adaptativo com
    minutos no slot cai no previsto do motor (`planned`) e o resto no gasto base (o adaptativo traz o previsto na estimativa)."""
    iguais = [kcal for dia, treinou, kcal in history if dia < today and treinou == model_trains and kcal is not None]
    if iguais:
        return Forecast(FORECAST_HISTORY, tdee_kcal=sum(iguais) / len(iguais))
    if model_trains and not is_adaptive and planned_minutes > 0:
        return Forecast(FORECAST_PLANNED, planned_minutes=planned_minutes)
    return Forecast(FORECAST_BASE)


@dataclass(frozen=True)
class DayInput:
    day: date
    expenditure_kcal: float
    raw_kcal: float  # alvo que o motor daria ao dia isolado
    min_kcal: Optional[float] = None  # piso efetivo do dia (já com TMB e segurança)
    max_kcal: Optional[float] = None  # teto do dia (o do plano, e o da estratégia no bulking)
    fixed_kcal: Optional[float] = None  # dia que já passou: fica neste valor


@dataclass(frozen=True)
class DayResult:
    day: date
    expenditure_kcal: float
    kcal: float
    floor_applied: bool = False
    cap_applied: bool = False
    fixed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "local_date": self.day.isoformat(), "tdee_kcal": round(self.expenditure_kcal), "kcal": round(self.kcal),
            "floor_applied": self.floor_applied, "cap_applied": self.cap_applied, "fixed": self.fixed,
        }


@dataclass(frozen=True)
class WeekDistribution:
    weekly_target_kcal: float
    mean_target_kcal: float
    mean_expenditure_kcal: float
    floor_kcal: Optional[float]
    cap_kcal: Optional[float]
    days: tuple[DayResult, ...]
    limitations: tuple[str, ...] = field(default=())

    def kcal_for(self, day: date) -> Optional[float]:
        return next((d.kcal for d in self.days if d.day == day), None)

    def to_dict(self) -> dict[str, Any]:
        """Bloco pronto da prévia e da meta (o front só exibe)."""
        return {
            "weekly_target_kcal": round(self.weekly_target_kcal),
            "mean_target_kcal": round(self.mean_target_kcal),
            "mean_expenditure_kcal": round(self.mean_expenditure_kcal),
            "floor_kcal": None if self.floor_kcal is None else round(self.floor_kcal),
            "cap_kcal": None if self.cap_kcal is None else round(self.cap_kcal),
            "days": [d.to_dict() for d in self.days],
            "limitations": list(self.limitations),
        }


def distribute(days: Sequence[DayInput], share: float = WEEKLY_BALANCE_SPREAD_SHARE) -> WeekDistribution:
    """Distribui a semana (ver o docstring do módulo). As kcal saem inteiras e a soma fecha em W: o resíduo do
    arredondamento vai ao livre de maior gasto."""
    # Semana toda já passada (sem livres): o alvo é o que foi gravado, sem descasamento a explicar.
    semanal = float(sum(d.fixed_kcal if d.fixed_kcal is not None else d.raw_kcal for d in days)) if days and all(d.fixed_kcal is not None for d in days) else float(sum(d.raw_kcal for d in days))
    fixos: dict[date, float] = {d.day: float(d.fixed_kcal) for d in days if d.fixed_kcal is not None}
    pisos: set[date] = set()
    tetos: set[date] = set()
    limitacoes: list[str] = []
    if len(days) != DAYS_PER_WEEK:
        limitacoes.append(LIMIT_WEEKLY_BALANCE_INCOMPLETE_WEEK)
    livres = [d for d in days if d.day not in fixos]
    alvos: dict[date, float] = {}
    for _ in range(_MAX_PASSES):
        livres = [d for d in days if d.day not in fixos]
        if not livres:
            break
        resto = semanal - sum(fixos.values())
        gasto_medio = sum(d.expenditure_kcal for d in livres) / len(livres)
        alvos = {d.day: resto / len(livres) + share * (d.expenditure_kcal - gasto_medio) for d in livres}
        cortou = False
        for d in livres:
            if d.min_kcal is not None and alvos[d.day] < d.min_kcal:
                fixos[d.day], cortou = float(d.min_kcal), True
                pisos.add(d.day)
            elif d.max_kcal is not None and alvos[d.day] > d.max_kcal:
                fixos[d.day], cortou = float(d.max_kcal), True
                tetos.add(d.day)
        if not cortou:
            break
    else:  # pragma: no cover - cada volta fixa >= 1 dia; não chega aqui
        livres = [d for d in days if d.day not in fixos]
    livres = [d for d in days if d.day not in fixos]
    if not livres:
        if (pisos or tetos) and abs(semanal - sum(fixos.values())) >= 1.0:  # só o corte por piso/teto é inviável
            limitacoes.append(LIMIT_WEEKLY_BALANCE_INFEASIBLE)
    else:
        inteiros = {d.day: float(round(alvos[d.day])) for d in livres}
        sobra = semanal - sum(fixos.values()) - sum(inteiros.values())
        ajuste = float(round(sobra))
        # O resíduo vai ao livre de maior gasto QUE TEM FOLGA no piso e no teto.
        folgados = [
            d for d in livres
            if (d.min_kcal is None or inteiros[d.day] + ajuste >= d.min_kcal) and (d.max_kcal is None or inteiros[d.day] + ajuste <= d.max_kcal)
        ]
        maior = max(folgados or livres, key=lambda d: d.expenditure_kcal)
        if folgados:  # sem folga em nenhum, o resíduo (<= 0,5 kcal por dia livre) fica de fora: a soma fecha nessa tolerância
            inteiros[maior.day] += ajuste
        alvos = inteiros
    resultado = tuple(
        DayResult(
            d.day, d.expenditure_kcal, fixos[d.day] if d.day in fixos else alvos[d.day],
            floor_applied=d.day in pisos, cap_applied=d.day in tetos, fixed=d.fixed_kcal is not None,
        )
        for d in days
    )
    em_aberto = [d for d in days if d.fixed_kcal is None] or list(days)  # gasto médio dos dias em aberto
    pisos_v = [d.min_kcal for d in days if d.min_kcal is not None]
    tetos_v = [d.max_kcal for d in days if d.max_kcal is not None]
    return WeekDistribution(
        weekly_target_kcal=semanal,
        mean_target_kcal=semanal / len(days) if days else 0.0,
        mean_expenditure_kcal=sum(d.expenditure_kcal for d in em_aberto) / len(em_aberto) if em_aberto else 0.0,
        floor_kcal=max(pisos_v) if pisos_v else None,
        cap_kcal=min(tetos_v) if tetos_v else None,
        days=resultado,
        limitations=tuple(limitacoes),
    )
