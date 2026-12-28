"""Equilíbrio semanal do plano alimentar (issue #598, ADR 0085). DONO ÚNICO da regra: distribuição da meta da semana pelos
dias, faixas do piso e do teto. Python puro; telas, SQL e prompts só consomem o bloco pronto (`WeekDistribution.to_dict`).

Regra: alvo semanal W = soma dos alvos que o motor daria a cada dia (gasto do dia − ajuste do objetivo); o dia de fase
de manutenção entra com o valor em que ficou fixo (#695). Dia FIXO (já
passou, ou cortado pelo piso/teto) fica no valor dele; os LIVRES dividem o restante R = W − fixos:
    alvo(dia) = R / n_livres + `WEEKLY_BALANCE_SPREAD_SHARE` × (gasto do dia − gasto médio dos livres)
O corte do piso/teto vira dia fixo e a conta repete até estabilizar (a soma sempre fecha em W). Sem dia livre e com sobra,
o motor não quebra: devolve `LIMIT_WEEKLY_BALANCE_INFEASIBLE`.

#623: dia de FASE de manutenção (refeed/diet break, `daily_target.maintenance_phase_applies`) fica fixo no alvo dele (a
manutenção, já limitado pelo piso/teto; dia passado, a meta gravada), fora da redistribuição: os livres repartem
W − fixos, então o refeed fica com déficit 0 e os dias de corte cumprem o prescrito proporcional.
#695: o dia de fase soma em W esse mesmo valor, nunca outro: o que ele não usou (treino previsto que não aconteceu, corte
do piso ou do teto) não passa aos livres, nem para mais nem para menos. Dia comum passado segue a #598: entra em W pelo
alvo recalculado e a diferença para o gravado é absorvida pelos livres. O bloco da semana expõe a decomposição do déficit
(`with_deficit_breakdown`): prescrito − desconto da fase − Δ do ciclo ≈ déficit das metas (o resíduo vem de dia passado
gravado ou de corte por piso/teto). Convenção de sinais: déficit positivo = comer abaixo do gasto; `cycle_delta_kcal` =
kcal que o ciclo de carboidratos somou à semana (positivo = menos déficit).

#673: dia de fase de manutenção, hoje ou a vir, não usa a previsão pelo histórico nem o treino previsto pelo dia da semana
do Modelo; enquanto o treino está por vir (`forecast_pending`) soma a sessão da FICHA do dia, quando há
(`maintenance_forecast`).

#695: o período pode dizer se haverá treino. "Sim" mantém a previsão de um dia comum (a meta segue na manutenção, fixa);
"não" segue a #673. Sem resposta, o que vale é decidido em `phases.effective_training_expected` (a pausa de dieta
vale como "sim"; o refeed segue a #673).

#698: cardio que ocupa a maior parte não é treino de força (`cardio_predominant`): o slot não gera previsão de força
(`strength_slot`) e, no dia da semana que assim deixa de ser de força (`cardio_weekday`), o dia realizado também não entra
na média dos dias de força (`strength_day`: vale a maior
atividade, não a soma do cardio). Só vale onde o cardio importado soma ao gasto (`forecast_model`).
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from typing import Any, Final, Iterable, Mapping, Optional, Sequence

from . import energy_density as density_mod
from . import energy_expenditure as ee
from . import neat as neat_mod
from . import strategy as strategy_mod
from ...intervals_activity_kind import STRENGTH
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
FORECAST_SHEET: Final[str] = "sheet"  # #673: fase de manutenção: previsto do motor pelos minutos do slot da ficha do dia
FORECAST_CARDIO_OFF: Final[str] = "cardio_off"  # #673: plano sem equilíbrio: só o cardio previsto saiu; a ficha não entra
FORECAST_PLANNED_TRAINING_SOURCE: Final[str] = PLANNED_TRAINING_SOURCES[0]  # origem do treino previsto pelos minutos do slot
# #622: tipo do dia previsto (o do Modelo no dia da semana), exposto no detalhe do dia sem mudar `is_training_day`.
FORECAST_DAY_TRAINING: Final[str] = "training"
FORECAST_DAY_REST: Final[str] = "rest"
# #695: sufixo do motivo (`Forecast.phase_off`) quando o usuário informou que não vai treinar (rótulo em `labels`).
PHASE_OFF_DECLINED_SUFFIX: Final[str] = ":declined"

LIMIT_WEEKLY_BALANCE_INFEASIBLE: Final[str] = "weekly_balance_infeasible"
LIMIT_WEEKLY_BALANCE_INCOMPLETE_WEEK: Final[str] = "weekly_balance_incomplete_week"
LIMIT_WEEKLY_BALANCE_NO_FORECAST: Final[str] = "weekly_balance_no_forecast"  # Modelo sem dia da semana: sem previsão dos futuros
LIMIT_WEEKLY_BALANCE_FORECAST_UNAVAILABLE: Final[str] = "weekly_balance_forecast_unavailable"  # leitura do Modelo falhou
LIMIT_WEEKLY_BALANCE_UNAVAILABLE: Final[str] = "weekly_balance_unavailable"  # dia sem gasto: volta isolado
# #623: déficits da semana no check-in (prescrito, das metas e executado).
LIMIT_WEEKLY_DEFICIT_NO_PRESCRIBED: Final[str] = "weekly_deficit_no_prescribed"  # sem ritmo configurado, peso ou massa gorda
LIMIT_WEEKLY_DEFICIT_FEW_COMPLETE_DAYS: Final[str] = "weekly_deficit_few_complete_days"  # executado exige dias completos
LIMIT_WEEKLY_DEFICIT_PARTIAL_WEEK: Final[str] = "weekly_deficit_partial_week"  # média dos dias com dado × 7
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


def forecast_pending(day: date, today: date, trained: bool, strength_imported: bool) -> bool:
    """#673: o treino do dia ainda está por vir (alcance da ficha e do aviso)? Dia a vir, ou hoje sem sessão do app
    concluída (`trained`, o de `needs_forecast`) nem atividade importada de força que conta. Cardio importado soma o próprio
    gasto e não apaga a ficha."""
    return day > today or (day == today and not trained and not strength_imported)


def planned_minutes_by_weekday(slots: Sequence[tuple[Optional[int], bool, float]]) -> tuple[float, ...]:
    """Minutos planejados por dia da semana (índice 0 = segunda) dos slots `(weekday 1 = seg … 7 = dom | None, é_treino,
    minutos)`; descanso e slot sem dia = 0. Fonte única da soma (também usada na proposta do ciclo, `plan`)."""
    carga = [0.0] * DAYS_PER_WEEK
    for dia, treino, minutos in slots:
        if treino and dia is not None:
            carga[int(dia) - 1] += max(0.0, float(minutos or 0.0))
    return tuple(carga)


def cardio_predominant(cardio: float, strength: float) -> bool:
    """#698: o cardio ocupa a maior parte? Mesma unidade nas duas parcelas; empate fica força."""
    return cardio > strength


def strength_slot(is_training: bool, total_seconds: float, cardio_seconds: float) -> tuple[bool, float]:
    """#698: (o slot gera previsão de força?, segundos de força para o retrato do previsto). Slot de força fica inteiro,
    com o cardio; no de cardio predominante não há previsão pelo Modelo nem pela ficha, e o retrato leva só a força."""
    if not cardio_predominant(cardio_seconds, total_seconds - cardio_seconds):
        return is_training, total_seconds
    return False, total_seconds - cardio_seconds


@dataclass(frozen=True)
class ForecastModel:
    """O que a previsão de força lê do Modelo: dias da semana de treino (0 = segunda; None = sem como mapear), minutos
    por dia da semana e minutos da ficha por data."""

    weekdays: Optional[frozenset[int]]
    minutes: Mapping[int, float]
    sheet_minutes: Mapping[date, float]


def forecast_model(model: ForecastModel, strength: Optional[ForecastModel], sums_extras: bool) -> ForecastModel:
    """#698: `strength` = o Modelo sem os slots de cardio predominante (None = não há nenhum). Ele só vale quando o dia soma
    as atividades importadas; nos outros modos o cardio não entra por fora e tirar o slot só tiraria gasto da previsão."""
    return strength if strength is not None and sums_extras else model


def cardio_weekday(weekday: int, model: ForecastModel, used: ForecastModel) -> bool:
    """#698: o dia da semana era de treino no Modelo e deixou de ser por o cardio predominar?"""
    return weekday in (model.weekdays or frozenset()) - (used.weekdays or frozenset())


def _session_kcal(line: Any) -> float:
    """kcal da sessão inteira: na que gera passos, `net_kcal` é só o extra (já sem o crédito dos passos)."""
    return line.net_kcal if line.step_session is None else line.step_session.net_kcal


def strength_day(
    is_training_day: bool, training_kcal: Optional[float], extra_lines: Iterable[Any], is_cardio_weekday: bool
) -> bool:
    """#698: o dia realizado conta como treino de força na média do dia da semana? Só muda no `cardio_weekday`: a sessão
    do app não conta quando a maior sessão de cardio importada que conta gasta mais kcal que a força do dia (sessão do app
    mais força importada). Cardios curtos não somam entre si; empate fica força."""
    if not is_cardio_weekday or not is_training_day or training_kcal is None:
        return is_training_day
    contam = [linha for linha in extra_lines if linha.excluded_reason is None]
    cardio = max((_session_kcal(linha) for linha in contam if neat_mod.is_cardio_activity(linha.item)), default=0.0)
    forca = training_kcal + sum(_session_kcal(linha) for linha in contam if str(linha.item.kind) == STRENGTH)
    return not cardio_predominant(cardio, forca)


def sheet_minutes_by_date(
    rows: Iterable[Mapping[str, Any]], template_id: int, slots: Iterable[tuple[Optional[int], bool, float]]
) -> dict[date, float]:
    """#673: minutos previstos pela ficha, por data. `rows` = fichas lidas (`id`, `plan_date`, `template_id`,
    `template_slot_sequence`); `slots` = os do Modelo ativo, `(sequência, é treino, minutos)`. Conta só a ficha do Modelo
    ativo em slot de TREINO com minutos > 0 (descanso com cardio prescrito não é sessão programada, como em
    `planned_minutes_by_weekday`); entre as que contam na data, vence a de maior id. Ficha que não conta não esconde outra."""
    minutos = {int(seq): previsto for seq, treino, previsto in slots if seq is not None and treino and previsto > 0}
    por_data: dict[date, float] = {}
    for linha in sorted(rows, key=lambda ficha: int(ficha["id"])):
        seq = linha.get("template_slot_sequence")
        if linha.get("template_id") == template_id and seq is not None and int(seq) in minutos:
            por_data[date.fromisoformat(str(linha["plan_date"])[:10])] = minutos[int(seq)]
    return por_data


@dataclass(frozen=True)
class Forecast:
    source: str
    tdee_kcal: Optional[float] = None  # só na fonte `history`
    planned_minutes: Optional[float] = None  # só na fonte `planned`
    sample_size: Optional[int] = None  # #622: dias na média, só na fonte `history`
    day_kind: Optional[str] = None  # #622: `FORECAST_DAY_*` do dia previsto, só na fonte `history`
    phase_off: Optional[str] = None  # #673: fase (`PhaseKind.value`) que desligou uma previsão que teria entrado

    def marker(self) -> Optional[dict[str, Any]]:
        """#622/#673: marcador gravado em `inputs_json.forecast` (fora do hash): na previsão pelo histórico e quando a fase
        desligou uma previsão."""
        if self.phase_off:
            return {"source": self.source, "phase_off": self.phase_off}
        if self.source != FORECAST_HISTORY:
            return None
        return {"source": self.source, "sample_size": self.sample_size, "day_kind": self.day_kind}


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
        return Forecast(
            FORECAST_HISTORY, tdee_kcal=sum(iguais) / len(iguais), sample_size=len(iguais), day_kind=forecast_day_kind(model_trains)
        )
    if model_trains and not is_adaptive and planned_minutes > 0:
        return Forecast(FORECAST_PLANNED, planned_minutes=planned_minutes)
    return Forecast(FORECAST_BASE)


def maintenance_rule_applies(
    training_expected: Optional[bool], model_trains: bool, sheet_minutes: float, is_adaptive: bool
) -> bool:
    """#695: a previsão do dia de fase segue a #673 (`maintenance_forecast`)? Com "sim" fica a previsão de um dia comum,
    salvo em dia que o Modelo não treina e há ficha que soma (o adaptativo não soma a ficha): só nesse dia vale que o
    "sim" nunca dá menos que a #673. `training_expected` é o que vale no dia (`phases.effective_training_expected`)."""
    return training_expected is not True or (not model_trains and sheet_minutes > 0 and not is_adaptive)


def cardio_forecast_off_in_phase(training_expected: Optional[bool]) -> bool:
    """#695: o dia de fase perde o cardio previsto (#673)? Só quando não vale que haverá treino."""
    return training_expected is not True


def phase_off_reason(phase: str, training_expected: Optional[bool]) -> str:
    """Motivo gravado em `Forecast.phase_off`: a fase, marcada quando o usuário informou que não vai treinar."""
    return f"{phase}{PHASE_OFF_DECLINED_SUFFIX}" if training_expected is False else phase


def is_declined_reason(phase_off: Optional[str]) -> bool:
    return bool(phase_off) and phase_off.endswith(PHASE_OFF_DECLINED_SUFFIX)


def maintenance_forecast(
    replaced: Optional[Forecast], cardio_off: bool, pending: bool, has_planned_snapshot: bool,
    sheet_minutes: float, is_adaptive: bool, phase: str,
) -> Forecast:
    """#673: previsão do dia de fase de manutenção. `replaced` = a que o dia teria sem a fase; `cardio_off` = o dia bruto já
    perdeu o cardio previsto (`cardio_off_forecast`); `pending` = `forecast_pending`; `sheet_minutes` = slot da ficha (0 = sem ficha). A ficha
    não soma ao retrato nem vale no adaptativo (o estimador só conhece o retrato). `phase_off` marca o que deixou de entrar."""
    ficha = pending and not has_planned_snapshot and sheet_minutes > 0 and not is_adaptive
    desligou = pending and replaced is not None and (
        replaced.source == FORECAST_HISTORY or (replaced.source == FORECAST_PLANNED and not ficha)
    )
    return Forecast(
        FORECAST_SHEET if ficha else FORECAST_BASE, planned_minutes=sheet_minutes if ficha else None,
        phase_off=phase if desligou or cardio_off else None,
    )


def cardio_off_forecast(phase: str, weekly_balance_active: bool) -> Forecast:
    """#673: marcador do dia cujo cardio previsto (#606) a fase de manutenção desligou."""
    return Forecast(FORECAST_BASE if weekly_balance_active else FORECAST_CARDIO_OFF, phase_off=phase)


def forecast_day_kind(model_trains: bool) -> str:
    """#622: tipo do dia previsto pelo histórico (o mesmo critério de `forecast_expenditure`: o dia do Modelo)."""
    return FORECAST_DAY_TRAINING if model_trains else FORECAST_DAY_REST


@dataclass(frozen=True)
class DayInput:
    day: date
    expenditure_kcal: float
    raw_kcal: float  # alvo que o motor daria ao dia isolado
    min_kcal: Optional[float] = None  # piso efetivo do dia (já com TMB e segurança)
    max_kcal: Optional[float] = None  # teto do dia (o do plano, e o da estratégia no bulking)
    fixed_kcal: Optional[float] = None  # dia que já passou: fica neste valor
    phase_fixed: bool = False  # #623: dia de fase de manutenção: fica no `raw_kcal` (a manutenção), fora da redistribuição
    unphased_kcal: Optional[float] = None  # #623: alvo do dia SEM a fase (só no dia de fase): base do prescrito


@dataclass(frozen=True)
class DayResult:
    day: date
    expenditure_kcal: float
    kcal: float
    floor_applied: bool = False
    cap_applied: bool = False
    fixed: bool = False
    phase_fixed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "local_date": self.day.isoformat(), "tdee_kcal": round(self.expenditure_kcal), "kcal": round(self.kcal),
            "floor_applied": self.floor_applied, "cap_applied": self.cap_applied, "fixed": self.fixed,
            "phase_fixed": self.phase_fixed,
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
    # #623: decomposição do déficit (kcal/semana; ver o docstring do módulo). None = não calculável.
    prescribed_weekly_deficit_kcal: Optional[float] = None
    phase_discount_kcal: Optional[float] = None
    cycle_delta_kcal: Optional[float] = None
    target_weekly_deficit_kcal: Optional[float] = None
    effective_weekly_rate: Optional[float] = None
    configured_rate: Optional[float] = None
    energy_density_kcal_per_kg: Optional[float] = None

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
            "prescribed_weekly_deficit_kcal": _round(self.prescribed_weekly_deficit_kcal),
            "phase_discount_kcal": _round(self.phase_discount_kcal),
            "cycle_delta_kcal": _round(self.cycle_delta_kcal),
            "target_weekly_deficit_kcal": _round(self.target_weekly_deficit_kcal),
            "effective_weekly_rate": self.effective_weekly_rate,
            "configured_rate": self.configured_rate,
            "energy_density_kcal_per_kg": _round(self.energy_density_kcal_per_kg),
        }





def _round(value: Optional[float]) -> Optional[float]:
    return None if value is None else round(value)


def distribute(days: Sequence[DayInput], share: float = WEEKLY_BALANCE_SPREAD_SHARE) -> WeekDistribution:
    """Distribui a semana (ver o docstring do módulo). As kcal saem inteiras e a soma fecha em W: o resíduo do
    arredondamento vai ao livre de maior gasto."""
    fixos: dict[date, float] = {d.day: float(d.fixed_kcal) for d in days if d.fixed_kcal is not None}
    pisos: set[date] = set()
    tetos: set[date] = set()
    for d in days:  # #623: dia de fase fica na manutenção (com as guardas do piso e do teto), fora da redistribuição
        if d.phase_fixed and d.day not in fixos:
            fixos[d.day] = float(d.raw_kcal)
            if d.min_kcal is not None and fixos[d.day] < d.min_kcal:
                fixos[d.day] = float(d.min_kcal)
                pisos.add(d.day)
            elif d.max_kcal is not None and fixos[d.day] > d.max_kcal:
                fixos[d.day] = float(d.max_kcal)
                tetos.add(d.day)
    # #695: o dia de fase entra na soma com o valor em que ficou fixo, senão a diferença entre previsto e real iria aos
    # livres. Semana toda já passada: o alvo é o que foi gravado, sem descasamento a explicar.
    passada = all(d.fixed_kcal is not None for d in days)
    semanal = float(sum(fixos[d.day] if passada or d.phase_fixed else d.raw_kcal for d in days))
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
            phase_fixed=d.phase_fixed,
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
        prescribed_weekly_deficit_kcal=float(sum(d.expenditure_kcal - _unphased(d) for d in days)),
        phase_discount_kcal=float(sum(fixos[d.day] - _unphased(d) for d in days if d.phase_fixed)),
    )


def _unphased(d: DayInput) -> float:
    return float(d.unphased_kcal if d.phase_fixed and d.unphased_kcal is not None else d.raw_kcal)


def configured_weekly_rate(strategy_params: Any) -> Optional[float]:
    """Ritmo configurado (fração do peso por semana) do cutting por ritmo; None nos outros modos (percentual, bulking,
    manutenção), que não têm ritmo para comparar."""
    if strategy_params.strategy != strategy_mod.Strategy.CUTTING or strategy_params.balance_share is not None:
        return None
    taxa = strategy_params.weekly_rate_share
    return float(taxa if taxa is not None else strategy_mod.CUT_WEEKLY_RATE_SHARE_DEFAULT)


def with_deficit_breakdown(
    dist: WeekDistribution, final_kcal: Sequence[Optional[float]], weight_kg: Any, fat_mass_kg: Any, configured_rate: Optional[float]
) -> WeekDistribution:
    """Completa o bloco da semana com o Δ do ciclo, o déficit das metas FINAIS (`final_kcal`, um por dia na ordem de
    `dist.days`, já com o ciclo e os tetos diários) e a taxa efetiva com a densidade usada."""
    # Fora do cutting por ritmo não há prescrito: prescrito e desconto ficam None (coerente com o check-in).
    base = dist if configured_rate is not None else replace(dist, prescribed_weekly_deficit_kcal=None, phase_discount_kcal=None)
    if len(final_kcal) != len(dist.days) or any(k is None for k in final_kcal):
        return replace(base, configured_rate=configured_rate)
    finais = [float(k) for k in final_kcal if k is not None]
    ciclo = sum(finais) - float(sum(d.kcal for d in dist.days))
    deficit = float(sum(d.expenditure_kcal for d in dist.days)) - sum(finais)
    dias = len(dist.days) or DAYS_PER_WEEK
    return replace(
        base, cycle_delta_kcal=ciclo, target_weekly_deficit_kcal=deficit, configured_rate=configured_rate,
        effective_weekly_rate=density_mod.weekly_rate_share_for_daily_kcal(deficit / dias, weight_kg, fat_mass_kg),
        energy_density_kcal_per_kg=density_mod.tissue_energy_density(fat_mass_kg),
    )


@dataclass(frozen=True)
class WeekDeficits:
    """#623: os três déficits da semana do check-in (kcal/semana, positivo = abaixo do gasto)."""

    prescribed_weekly_deficit_kcal: Optional[float]
    target_weekly_deficit_kcal: Optional[float]
    executed_weekly_deficit_kcal: Optional[float]
    limitations: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "prescribed_weekly_deficit_kcal": _round(self.prescribed_weekly_deficit_kcal),
            "target_weekly_deficit_kcal": _round(self.target_weekly_deficit_kcal),
            "executed_weekly_deficit_kcal": _round(self.executed_weekly_deficit_kcal),
            "weekly_deficit_limitations": list(self.limitations),
        }


def week_deficits(
    configured_rate: Optional[float], weight_kg: Any, fat_mass_kg: Any,
    target_days: Sequence[tuple[float, float]], complete_days: Sequence[tuple[float, float]], min_complete_days: int,
) -> WeekDeficits:
    """Prescrito = 7 × déficit diário do ritmo configurado pela densidade do motor; das metas = média (gasto − meta) dos
    dias com meta × 7; executado = média (gasto − ingestão) dos dias COMPLETOS × 7, só com `min_complete_days` (a mesma
    regra da semana válida do check-in). Pares = (gasto, meta) e (gasto, ingestão)."""
    limitacoes: list[str] = []
    peso = None if weight_kg is None or configured_rate is None else float(weight_kg) * configured_rate
    diario = density_mod.daily_kcal_for_weekly_rate(peso, fat_mass_kg)
    if diario is None:
        limitacoes.append(LIMIT_WEEKLY_DEFICIT_NO_PRESCRIBED)
    metas = [g - m for g, m in target_days]
    feitos = [g - i for g, i in complete_days]
    if metas and len(metas) < DAYS_PER_WEEK:
        limitacoes.append(LIMIT_WEEKLY_DEFICIT_PARTIAL_WEEK)
    executado = None
    if len(feitos) >= min_complete_days and feitos:
        executado = sum(feitos) / len(feitos) * DAYS_PER_WEEK
    else:
        limitacoes.append(LIMIT_WEEKLY_DEFICIT_FEW_COMPLETE_DAYS)
    return WeekDeficits(
        prescribed_weekly_deficit_kcal=None if diario is None else diario * DAYS_PER_WEEK,
        target_weekly_deficit_kcal=sum(metas) / len(metas) * DAYS_PER_WEEK if metas else None,
        executed_weekly_deficit_kcal=executado,
        limitations=tuple(limitacoes),
    )
