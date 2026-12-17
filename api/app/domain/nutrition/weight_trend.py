"""Peso de tendência (EMA com meia-vida) e inclinação para o gasto adaptativo.

Dono único do peso de tendência do modo adaptativo (mapa
`docs/motores/FONTES_DA_VERDADE.md` §3.7; guarda
`api/tests/unit/test_guarda_fontes_da_verdade.py`). Spec §8 em
`.omc/research/NUTRICAO-spec-2026-11-05.md`.

Regras:

- EMA por dia local com meia-vida `WEIGHT_HALF_LIFE_DAYS`; `WEIGHT_ALPHA` é
  DERIVADO dela (1 − 2^(−1/meia-vida)), nunca escrito à mão. Dia sem pesagem
  carrega a tendência anterior (não cria pesagem fictícia).
- Mais de uma pesagem no mesmo dia: vale a MÉDIA das pesagens válidas do dia
  (uma observação por dia; pesagens repetidas não pesam mais na EMA).
- Aquecimento: a EMA é semeada pela primeira pesagem do histórico e percorre
  TODO o histórico anterior à janela, para o peso de tendência exibido e a
  regra do outlier já nascerem aquecidos. Desde a `adaptive-v3` a inclinação
  não depende do aquecimento (sai das pesagens, não da EMA).
- Valores impossíveis (fora de `WEIGHT_PLAUSIBLE_RANGE_KG`, não numéricos) são
  ignorados e contados. Outlier: pesagem do dia a mais de
  `OUTLIER_DEVIATION_KG` da tendência vigente. É SINALIZADO e NÃO move a EMA;
  se o desvio persiste em `OUTLIER_ACCEPT_STREAK` pesagens seguidas, a última é
  aceita como mudança de patamar (a tendência é re-semeada nela e o ponto leva
  `level_shift`).
- Inclinação (kg/dia, `adaptive-v3`, #385): mínimos quadrados ordinários sobre as PESAGENS USADAS da janela (não
  outlier), nas datas reais (índice = dia da janela), reaproveitando `adaptive_tdee.weight_trend` (sem alterá-lo).
  Dia sem pesagem NÃO é ponto: o valor carregado da EMA não entra (até a v2 entrava e uma lacuna de 8 dias pesava
  como 8 dias planos, amortecendo a inclinação). OLS, e não regressão robusta, porque os atípicos já saem pela regra
  do outlier (`OUTLIER_DEVIATION_KG`) e os degraus pela mudança de patamar; o OLS dá o erro-padrão fechado
  (`WeightWindow.slope_se_kg_per_day`) que a qualidade e a incerteza em kcal usam. Depois de uma mudança de patamar
  a regressão parte do degrau (não o mede como inclinação); com poucos dias depois dele, fica indisponível.
  Limitação conhecida: degrau persistente ABAIXO de `OUTLIER_DEVIATION_KG` (água/glicogênio após troca de fase) não
  corta o segmento e entra como inclinação, salvo quando há evento conhecido do plano.
- Degrau por EVENTO conhecido (`adaptive-v4`, #385 L93; decisão do usuário: nunca por busca nos pesos): com dias de
  evento (`adaptive_energy.detect_plan_events`), a regressão vira `y ~ a + b·t + Σδ_k·1[t ≥ e_k]` e as pesagens dos
  `transition_days` dias a partir de cada evento saem; o erro-padrão é o do coeficiente `b` (SSR/(n − p)·inv(X'X)).
  Sem eventos, o caminho da `adaptive-v3` sem nenhuma mudança.
- Contexto da pesagem (`adaptive-v5.2`, #547): a inclinação vira mínimos quadrados PONDERADOS (WLS) com peso a priori
  1 / fator de variância de cada dia. Pesagem a mais de `OFF_HOUR_MINUTES` (distância CIRCULAR no relógio de 24 h, hora
  local sem fuso) do horário de referência da janela entra com variância × `OFF_HOUR_VARIANCE_FACTOR`; pós-treino
  (`WEIGH_CONTEXT_POST_WORKOUT`), × `POST_WORKOUT_VARIANCE_FACTOR`. Referência = a pesagem cuja soma das distâncias
  circulares às demais é mínima (com pelo menos `CONTEXT_MIN_TIMED_READINGS` horários); dia com várias pesagens: média
  dos fatores. Com todos os pesos 1 (sem contexto ou contexto neutro) o caminho é LITERALMENTE o OLS da `adaptive-v5.1`.
  O erro-padrão é o do OLS com os resíduos NÃO ponderados em torno da reta WLS (nunca abaixo do OLS, que minimiza esse
  SSR). Huber/IRLS foi medido e descartado no replay #547 (base +40 kcal sobre a v5.1).
- A EMA continua para EXIBIÇÃO (peso de tendência) e para a regra do outlier. Atraso: numa rampa, a EMA fica
  (1 − α)/α dias atrás do peso real (≈ 9,6 dias com meia-vida de 7), por isso a inclinação não sai dela.
- Suficiência: histórico mínimo `MIN_HISTORY_DAYS`, ideal
  `IDEAL_HISTORY_DAYS`; pesagens por semana: mínimo duro
  `MIN_WEIGHINS_PER_WEEK`, recomendado `RECOMMENDED_WEIGHINS_PER_WEEK`.

Defaults de desenho, SEM fonte bibliográfica (a confirmar pelo usuário):
`WEIGHT_PLAUSIBLE_RANGE_KG`, `OUTLIER_DEVIATION_KG`, `OUTLIER_ACCEPT_STREAK`,
`MIN_WEIGHINS_PER_WEEK`. Vêm da spec §8: meia-vida 7 dias, histórico mínimo 14 dias, ≥5 pesagens por semana.
Janela de 28 dias: desenho da #385 (era 21 na spec §8); o ideal de histórico acompanha a janela.

Módulo PURO: sem banco, sem FastAPI, sem I/O.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Any, Final, Iterable, Optional, Sequence

from .adaptive_tdee import LIMIT_TOO_FEW_WEIGHTS, WeightTrend, weight_trend
from .anthropometrics import positive_number
from .energy_density import DAYS_PER_WEEK

# Spec §8.
WEIGHT_HALF_LIFE_DAYS: Final[float] = 7.0
WEIGHT_ALPHA: Final[float] = 1.0 - 2.0 ** (-1.0 / WEIGHT_HALF_LIFE_DAYS)
# Desenho (#385, adaptive-v3): janela principal de 28 dias (4 semanas: o ciclo semanal de ingestão e pesagem
# cancela e o erro-padrão da inclinação cai ~(21/28)^1,5 frente aos 21 dias da v2).
TREND_WINDOW_DAYS: Final[int] = 28
MIN_HISTORY_DAYS: Final[int] = 14
IDEAL_HISTORY_DAYS: Final[int] = TREND_WINDOW_DAYS
RECOMMENDED_WEIGHINS_PER_WEEK: Final[float] = 5.0

# Defaults de desenho (a confirmar).
WEIGHT_PLAUSIBLE_RANGE_KG: Final[tuple[float, float]] = (20.0, 400.0)
OUTLIER_DEVIATION_KG: Final[float] = 3.0
OUTLIER_ACCEPT_STREAK: Final[int] = 3
MIN_WEIGHINS_PER_WEEK: Final[float] = 2.0
# Desenho (#385 L92): com poucas pesagens o SSR/(n − 2) é instável demais para medir a precisão da inclinação.
SLOPE_SE_MIN_READINGS: Final[int] = 5
# Desenho (#385 L93a): o δ de um evento só é estimado com pelo menos isto de pesagens usadas de cada lado (antes do
# evento e depois da transição) no segmento, e entre eventos consecutivos mantidos; δ instável com poucas pesagens.
EVENT_MIN_READINGS_EACH_SIDE: Final[int] = 3

FLAG_WEIGHT_MISSING = "weight_missing"
FLAG_WEIGHT_INVALID_READINGS = "weight_invalid_readings_ignored"
FLAG_WEIGHT_OUTLIER = "weight_outlier"
FLAG_WEIGHT_LEVEL_SHIFT = "weight_level_shift"
FLAG_WEIGHT_HISTORY_SHORT = "weight_history_short"
FLAG_WEIGHT_HISTORY_BELOW_IDEAL = "weight_history_below_ideal"
FLAG_WEIGHINS_BELOW_MIN = "weighins_below_min"
FLAG_WEIGHINS_BELOW_RECOMMENDED = "weighins_below_recommended"
# Degrau de peso por EVENTO conhecido do plano (#385 L93; os eventos vêm de `adaptive_energy.detect_plan_events`).
FLAG_WEIGHT_EVENT_STEP = "weight_event_step"
FLAG_WEIGHT_EVENT_STEP_UNESTIMABLE = "weight_event_step_unestimable"
# Contexto da pesagem (adaptive-v5.2, #547): defaults de desenho a confirmar nos sintéticos #547 (fator 4 = desvio-padrão
# dobrado; 3 h da mediana separa manhã de tarde/noite).
OFF_HOUR_MINUTES: Final[float] = 180.0
OFF_HOUR_VARIANCE_FACTOR: Final[float] = 4.0
POST_WORKOUT_VARIANCE_FACTOR: Final[float] = 4.0
CONTEXT_MIN_TIMED_READINGS: Final[int] = 5
WEIGH_CONTEXT_POST_WORKOUT = "post_workout"
MINUTES_PER_DAY: Final[int] = 24 * 60
# Pivô mínimo da eliminação de Gauss-Jordan (abaixo disso o sistema é tratado como singular).
_PIVOT_TOLERANCE: Final[float] = 1e-9


@dataclass(frozen=True)
class TrendState:
    """Estado da EMA (o que persiste entre dias)."""

    trend_kg: Optional[float] = None
    first_day: Optional[date] = None
    last_day: Optional[date] = None
    outlier_streak: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "trend_kg": self.trend_kg,
            "first_day": self.first_day.isoformat() if self.first_day else None,
            "last_day": self.last_day.isoformat() if self.last_day else None,
            "outlier_streak": self.outlier_streak,
        }


@dataclass(frozen=True)
class TrendPoint:
    """Um dia da série: pesagem do dia (média das válidas), tendência e marcas."""

    day: date
    measured_kg: Optional[float]
    trend_kg: Optional[float]
    outlier: bool = False
    level_shift: bool = False
    invalid_readings: int = 0
    # (minuto do dia local, `weigh_context`) de cada pesagem VÁLIDA do dia; vazio = sem contexto (adaptive-v5.2).
    contexts: tuple[tuple[Optional[int], Optional[str]], ...] = ()

    @property
    def used(self) -> bool:
        """A pesagem do dia entrou na EMA (existe e não foi descartada como outlier)."""
        return self.measured_kg is not None and not self.outlier

    def to_dict(self) -> dict[str, Any]:
        return {
            "day": self.day.isoformat(),
            "measured_kg": self.measured_kg,
            "trend_kg": self.trend_kg,
            "outlier": self.outlier,
            "level_shift": self.level_shift,
            "invalid_readings": self.invalid_readings,
        }


def _valid_weight(value: Any) -> Optional[float]:
    peso = positive_number(value)
    if peso is None:
        return None
    minimo, maximo = WEIGHT_PLAUSIBLE_RANGE_KG
    if peso < minimo or peso > maximo:
        return None
    return peso


def trend_step(
    state: TrendState, day: date, readings_kg: Iterable[Any] = (),
    contexts: Sequence[tuple[Optional[int], Optional[str]]] = (),
) -> tuple[TrendState, TrendPoint]:
    """Avança a EMA um dia. `readings_kg` são as pesagens do dia local (0..n); `contexts` (opcional, mesma ordem) =
    (minuto do dia local, `weigh_context`) de cada uma. O contexto não move a EMA: só pesa na regressão."""
    brutas = list(readings_kg)
    ctx = list(contexts) if len(contexts) == len(brutas) else [(None, None)] * len(brutas)
    pares = [(p, c) for p, c in ((_valid_weight(v), c) for v, c in zip(brutas, ctx)) if p is not None]
    validas = [p for p, _ in pares]
    contextos = tuple(c for _, c in pares) if any(m is not None or k is not None for _, (m, k) in pares) else ()
    invalidas = len(brutas) - len(validas)
    if not validas:
        return replace(state, last_day=day), TrendPoint(day, None, state.trend_kg, invalid_readings=invalidas)
    medida = sum(validas) / len(validas)
    primeiro = state.first_day or day
    if state.trend_kg is None:
        novo = TrendState(medida, primeiro, day, 0)
        return novo, TrendPoint(day, medida, medida, invalid_readings=invalidas, contexts=contextos)
    if abs(medida - state.trend_kg) > OUTLIER_DEVIATION_KG:
        sequencia = state.outlier_streak + 1
        if sequencia < OUTLIER_ACCEPT_STREAK:
            novo = replace(state, first_day=primeiro, last_day=day, outlier_streak=sequencia)
            return novo, TrendPoint(day, medida, state.trend_kg, outlier=True, invalid_readings=invalidas, contexts=contextos)
        novo = replace(state, trend_kg=medida, first_day=primeiro, last_day=day, outlier_streak=0)
        return novo, TrendPoint(day, medida, medida, level_shift=True, invalid_readings=invalidas, contexts=contextos)
    tendencia = WEIGHT_ALPHA * medida + (1.0 - WEIGHT_ALPHA) * state.trend_kg
    novo = replace(state, trend_kg=tendencia, first_day=primeiro, last_day=day, outlier_streak=0)
    return novo, TrendPoint(day, medida, tendencia, invalid_readings=invalidas, contexts=contextos)


@dataclass(frozen=True)
class WeightWindow:
    """Inclinação da janela e indicadores de suficiência.

    `slope_se_kg_per_day`: erro-padrão da inclinação pelo OLS (None com menos de `SLOPE_SE_MIN_READINGS` pesagens usadas no segmento).
    `max_gap_days`: maior sequência de dias seguidos da janela sem pesagem usada (pesagem diária = 0), sem contar os
    dias anteriores à primeira pesagem do histórico.
    `segment_start`: índice do primeiro dia da janela que a regressão usa (0 ou o último `level_shift`).
    `event_days`: eventos do plano que tocam a janela (o dia ou a transição); `event_steps_kg`: degrau estimado de cada
    um, na mesma ordem (None = não estimado: antes da primeira pesagem do segmento ou sem pesagens dos dois lados)."""

    slope: WeightTrend
    weighin_days: int
    weighins_per_week: float
    history_days: int
    flags: tuple[str, ...] = ()
    sufficient: bool = False
    slope_se_kg_per_day: Optional[float] = None
    max_gap_days: int = 0
    segment_start: int = 0
    event_days: tuple[date, ...] = ()
    event_steps_kg: tuple[Optional[float], ...] = ()

    @property
    def slope_kg_per_day(self) -> Optional[float]:
        return self.slope.slope_kg_per_day

    def to_dict(self) -> dict[str, Any]:
        return {
            "slope": self.slope.to_dict(),
            "weighin_days": self.weighin_days,
            "weighins_per_week": self.weighins_per_week,
            "history_days": self.history_days,
            "flags": list(self.flags),
            "sufficient": self.sufficient,
            "slope_se_kg_per_day": self.slope_se_kg_per_day,
            "max_gap_days": self.max_gap_days,
        }


def _slope_standard_error(pontos: Sequence[tuple[float, float]], inclinacao: float) -> Optional[float]:
    """Erro-padrão do coeficiente angular do OLS: sqrt(SSR / (n − 2) / Sxx). None com n < `SLOPE_SE_MIN_READINGS` ou
    Sxx = 0."""
    n = len(pontos)
    if n < SLOPE_SE_MIN_READINGS:
        return None
    media_x = sum(x for x, _ in pontos) / n
    media_y = sum(y for _, y in pontos) / n
    sxx = sum((x - media_x) ** 2 for x, _ in pontos)
    if sxx <= 0.0:
        return None
    ssr = sum((y - media_y - inclinacao * (x - media_x)) ** 2 for x, y in pontos)
    return (ssr / (n - 2) / sxx) ** 0.5


def _max_gap_days(points: Sequence[TrendPoint]) -> int:
    # Dias antes da PRIMEIRA pesagem do histórico (tendência ainda None) não são lacuna: são histórico ainda inexistente,
    # já medido por `MIN_HISTORY_DAYS`. Sem isso, um usuário novo teria a qualidade zerada só por ser novo.
    maior = atual = 0
    for p in points:
        if p.trend_kg is None:
            continue
        atual = 0 if p.used else atual + 1
        maior = max(maior, atual)
    return maior


def _ols_fit(
    segmento: Sequence[Optional[float]], priors: Optional[Sequence[float]] = None
) -> tuple[WeightTrend, Optional[float]]:
    """Caminho sem degrau por evento: OLS das pesagens (o da `adaptive-v3`, intocado com pesos 1) ou WLS com o peso a
    priori do contexto (`priors`, alinhado a `segmento`; `adaptive-v5.2`), e erro-padrão do OLS em torno da reta."""
    inclinacao = weight_trend(segmento)
    if inclinacao.slope_kg_per_day is None:
        return inclinacao, None
    pontos = [(float(i), kg) for i, kg in enumerate(segmento) if kg is not None]
    b = inclinacao.slope_kg_per_day
    if _weighted(priors):
        beta = _wls_beta([[1.0, t] for t, _ in pontos], [kg for _, kg in pontos], [priors[int(t)] for t, _ in pontos])
        b = b if beta is None else beta[1]
    return replace(inclinacao, slope_kg_per_day=b), _slope_standard_error(pontos, b)


def _solve_least_squares(
    linhas: Sequence[Sequence[float]], ys: Sequence[float]
) -> Optional[tuple[list[float], list[list[float]]]]:
    """(β, inv(X'X)) das equações normais por Gauss-Jordan com pivô parcial; None se X'X é singular."""
    p = len(linhas[0])
    xtx = [[sum(r[i] * r[j] for r in linhas) for j in range(p)] for i in range(p)]
    xty = [sum(r[i] * y for r, y in zip(linhas, ys)) for i in range(p)]
    escala = max(abs(xtx[i][i]) for i in range(p)) or 1.0
    aum = [xtx[i] + [1.0 if i == j else 0.0 for j in range(p)] + [xty[i]] for i in range(p)]
    for c in range(p):
        piv = max(range(c, p), key=lambda r: abs(aum[r][c]))
        if abs(aum[piv][c]) < _PIVOT_TOLERANCE * escala:
            return None
        aum[c], aum[piv] = aum[piv], aum[c]
        aum[c] = [v / aum[c][c] for v in aum[c]]
        for r in range(p):
            if r != c and aum[r][c] != 0.0:
                fator = aum[r][c]
                aum[r] = [a - fator * b for a, b in zip(aum[r], aum[c])]
    return [aum[i][-1] for i in range(p)], [aum[i][p:2 * p] for i in range(p)]


def _weighted(priors: Optional[Sequence[float]]) -> bool:
    """Algum peso a priori diferente de 1? Sem isso o caminho é o OLS da `adaptive-v5.1`, bit a bit."""
    return priors is not None and any(w != 1.0 for w in priors)


def _wls_beta(
    linhas: Sequence[Sequence[float]], ys: Sequence[float], priors: Sequence[float]
) -> Optional[list[float]]:
    """Mínimos quadrados ponderados: cada linha e y × raiz do peso a priori (`adaptive-v5.2`, #547)."""
    raiz = [w**0.5 for w in priors]
    solucao = _solve_least_squares([[r * v for v in linha] for r, linha in zip(raiz, linhas)], [r * y for r, y in zip(raiz, ys)])
    return None if solucao is None else solucao[0]


def _clock_distance(a: float, b: float) -> float:
    """Distância circular em minutos no relógio de 24 h (23:50 e 00:10 ficam a 20 min)."""
    d = abs(a - b) % MINUTES_PER_DAY
    return min(d, MINUTES_PER_DAY - d)


def _context_priors(points: Sequence[TrendPoint]) -> list[float]:
    """Peso a priori (1 / fator de variância) de cada ponto pelo contexto das pesagens (`adaptive-v5.2`, #547). Horário
    fora do padrão = a mais de `OFF_HOUR_MINUTES` (circular) da pesagem de referência das usadas da janela."""
    minutos = [m for p in points if p.used for m, _ in p.contexts if m is not None]
    referencia = (
        min(minutos, key=lambda c: sum(_clock_distance(c, m) for m in minutos))
        if len(minutos) >= CONTEXT_MIN_TIMED_READINGS else None
    )

    def fator(minuto: Optional[int], contexto: Optional[str]) -> float:
        f = 1.0
        if referencia is not None and minuto is not None and _clock_distance(minuto, referencia) > OFF_HOUR_MINUTES:
            f *= OFF_HOUR_VARIANCE_FACTOR
        if contexto == WEIGH_CONTEXT_POST_WORKOUT:
            f *= POST_WORKOUT_VARIANCE_FACTOR
        return f

    return [len(p.contexts) / sum(fator(m, k) for m, k in p.contexts) if p.contexts else 1.0 for p in points]


def _event_fit(
    points: Sequence[TrendPoint], inicio: int, segmento: Sequence[Optional[float]], events: Iterable[date],
    transition_days: int, priors: Optional[Sequence[float]] = None,
) -> tuple[WeightTrend, Optional[float], tuple[date, ...], tuple[Optional[float], ...], tuple[str, ...]]:
    """OLS `y ~ a + b·t + Σδ_k·1[t ≥ e_k]` com as pesagens dos `transition_days` dias a partir de cada evento fora.
    Evento antes da primeira pesagem do segmento só exclui a transição; evento com menos de
    `EVENT_MIN_READINGS_EACH_SIDE` pesagens usadas depois dele, ou antes dele desde o evento anterior MANTIDO (após a
    transição deste), não ganha δ e leva `FLAG_WEIGHT_EVENT_STEP_UNESTIMABLE` (a transição continua excluída e a
    inclinação segue). Se a falta é de pesagens DEPOIS do evento, todas as pesagens com t ≥ evento também saem (as
    poucas já no novo patamar, sem δ, enviesariam a inclinação); se é ANTES, só a flag."""
    primeiro, ultimo = points[0].day, points[-1].day
    relevantes = tuple(sorted({e for e in events if e <= ultimo and e + timedelta(days=transition_days) > primeiro}))
    if not relevantes:
        return (*_ols_fit(segmento, priors), (), (), ())
    dia0 = points[inicio].day
    indices = [(e - dia0).days for e in relevantes]
    filtrado = [
        None if kg is None or any(0 <= i - e < transition_days for e in indices) else kg for i, kg in enumerate(segmento)
    ]
    pontos = [(float(i), kg) for i, kg in enumerate(filtrado) if kg is not None]
    primeira = next((i for i, kg in enumerate(segmento) if kg is not None), None)
    degraus: list[Optional[float]] = [None] * len(relevantes)
    flags: list[str] = []
    limite = len(segmento) + 1_000_000  # t a partir do qual as pesagens foram cortadas (nenhum, no início)
    while True:
        colunas: list[tuple[int, tuple[float, ...]]] = []
        flags = []
        corte: Optional[int] = None
        anterior: Optional[int] = None  # índice do último evento mantido (as pesagens da transição dele já saíram)
        for k, e in enumerate(indices):
            if primeira is None or e <= primeira:
                continue
            if e >= limite:  # o corte anterior o deixou sem pesagens depois: sem δ
                flags.append(FLAG_WEIGHT_EVENT_STEP_UNESTIMABLE)
                continue
            coluna = tuple(1.0 if t >= e else 0.0 for t, _ in pontos)
            antes = sum(1 for t, _ in pontos if t < e and (anterior is None or t >= anterior))
            if min(sum(coluna), antes) < EVENT_MIN_READINGS_EACH_SIDE:
                flags.append(FLAG_WEIGHT_EVENT_STEP_UNESTIMABLE)
                if sum(coluna) < EVENT_MIN_READINGS_EACH_SIDE:
                    corte = e
                    break
                continue
            colunas.append((k, coluna))
            anterior = e
        if corte is None:
            break
        # Poucas pesagens depois: as já no novo patamar, sem δ, entortariam a inclinação (fim da janela, alta alavancagem).
        limite = corte
        pontos = [(t, kg) for t, kg in pontos if t < corte]
        filtrado = [None if i >= corte else kg for i, kg in enumerate(filtrado)]
    base = weight_trend(filtrado)
    if base.slope_kg_per_day is None:
        return base, None, relevantes, tuple(degraus), tuple(flags)
    if not colunas:
        if _weighted(priors):
            return (*_ols_fit(filtrado, priors), relevantes, tuple(degraus), tuple(flags))
        return base, _slope_standard_error(pontos, base.slope_kg_per_day), relevantes, tuple(degraus), tuple(flags)
    linhas = [[1.0, t, *(c[j] for _, c in colunas)] for j, (t, _) in enumerate(pontos)]
    ys = [kg for _, kg in pontos]
    n, p = len(linhas), 2 + len(colunas)
    solucao = _solve_least_squares(linhas, ys) if n >= p else None
    ponderado = (
        _wls_beta(linhas, ys, [priors[int(t)] for t, _ in pontos]) if solucao is not None and _weighted(priors) else None
    )
    if solucao is None:
        return (
            WeightTrend(None, base.readings, base.span_days, (LIMIT_TOO_FEW_WEIGHTS,)), None, relevantes,
            tuple(degraus), tuple(flags),
        )
    # β do WLS quando há contexto (senão o do OLS, v5.1); inv(X'X) e SSR NÃO ponderados (EP nunca abaixo do OLS).
    beta, inversa = ponderado or solucao[0], solucao[1]
    for (k, _), delta in zip(colunas, beta[2:]):
        degraus[k] = delta
    erro_padrao: Optional[float] = None
    if n >= SLOPE_SE_MIN_READINGS and n - p >= 1:
        ssr = sum((y - sum(b * x for b, x in zip(beta, linha))) ** 2 for linha, y in zip(linhas, ys))
        erro_padrao = max(ssr / (n - p) * inversa[1][1], 0.0) ** 0.5
    flags.append(FLAG_WEIGHT_EVENT_STEP)
    return replace(base, slope_kg_per_day=beta[1]), erro_padrao, relevantes, tuple(degraus), tuple(flags)


def assess_window(
    points: Sequence[TrendPoint], history_days: int, events: Iterable[date] = (), transition_days: int = 0
) -> WeightWindow:
    """Regressão das pesagens usadas + suficiência. `points` = um ponto por dia da janela,
    em ordem; `history_days` = dias corridos desde a primeira pesagem. `events` = dias de evento conhecido do plano
    (#385 L93): a regressão ganha um degrau por evento e descarta as pesagens dos `transition_days` dias a partir dele.
    Sem eventos, o caminho da `adaptive-v3` exato. A suficiência (pesagens por semana, maior lacuna) conta as pesagens
    reais, inclusive as da transição: a transição não é falta de pesagem."""
    # Corte de segmento: a regressão parte do último `level_shift`, para não medir o salto como inclinação. Com poucos
    # dias depois dele, fica indisponível.
    inicio = max((i for i, p in enumerate(points) if p.level_shift), default=0)
    segmento = [p.measured_kg if p.used else None for p in points[inicio:]]
    eventos: tuple[date, ...] = ()
    degraus: tuple[Optional[float], ...] = ()
    flags_evento: tuple[str, ...] = ()
    eventos_lista = tuple(events)
    priors = _context_priors(points)[inicio:]
    if eventos_lista and points:
        inclinacao, erro_padrao, eventos, degraus, flags_evento = _event_fit(
            points, inicio, segmento, eventos_lista, transition_days, priors
        )
    else:
        inclinacao, erro_padrao = _ols_fit(segmento, priors)
    dias_pesados = sum(1 for p in points if p.used)
    por_semana = dias_pesados / (len(points) / DAYS_PER_WEEK) if points else 0.0
    flags: list[str] = []
    if history_days <= 0:
        flags.append(FLAG_WEIGHT_MISSING)
    elif history_days < MIN_HISTORY_DAYS:
        flags.append(FLAG_WEIGHT_HISTORY_SHORT)
    elif history_days < IDEAL_HISTORY_DAYS:
        flags.append(FLAG_WEIGHT_HISTORY_BELOW_IDEAL)
    if history_days > 0:
        if por_semana < MIN_WEIGHINS_PER_WEEK:
            flags.append(FLAG_WEIGHINS_BELOW_MIN)
        elif por_semana < RECOMMENDED_WEIGHINS_PER_WEEK:
            flags.append(FLAG_WEIGHINS_BELOW_RECOMMENDED)
    if any(p.outlier for p in points):
        flags.append(FLAG_WEIGHT_OUTLIER)
    if any(p.level_shift for p in points):
        flags.append(FLAG_WEIGHT_LEVEL_SHIFT)
    if any(p.invalid_readings for p in points):
        flags.append(FLAG_WEIGHT_INVALID_READINGS)
    flags.extend(flags_evento)
    suficiente = (
        inclinacao.slope_kg_per_day is not None and history_days >= MIN_HISTORY_DAYS and por_semana >= MIN_WEIGHINS_PER_WEEK
    )
    return WeightWindow(
        inclinacao, dias_pesados, por_semana, max(history_days, 0), tuple(dict.fromkeys(flags)), suficiente,
        erro_padrao, _max_gap_days(points), inicio, eventos, degraus,
    )


@dataclass(frozen=True)
class WeightTrendSeries:
    """Série de tendência dos últimos dias até `end` + avaliação da janela."""

    points: tuple[TrendPoint, ...]
    window: WeightWindow
    state: TrendState

    def to_dict(self) -> dict[str, Any]:
        return {
            "points": [p.to_dict() for p in self.points],
            "window": self.window.to_dict(),
            "state": self.state.to_dict(),
        }


def history_days_of(state: TrendState, day: date) -> int:
    """Dias corridos (inclusive) da primeira pesagem até `day`; 0 sem pesagem."""
    if state.first_day is None:
        return 0
    return (day - state.first_day).days + 1


def weight_trend_series(
    readings: Iterable[tuple[date, Any]],
    end: date,
    window_days: int = TREND_WINDOW_DAYS,
) -> WeightTrendSeries:
    """Percorre TODO o histórico de pesagens até `end` (aquecimento) e devolve os
    últimos `window_days` dias. Dias antes da primeira pesagem saem sem tendência."""
    por_dia: dict[date, list[Any]] = defaultdict(list)
    for dia, kg in readings:
        if dia <= end:
            por_dia[dia].append(kg)
    estado = TrendState()
    por_data: dict[date, TrendPoint] = {}
    if por_dia:
        dia = min(por_dia)
        while dia <= end:
            estado, ponto = trend_step(estado, dia, por_dia.get(dia, ()))
            por_data[dia] = ponto
            dia += timedelta(days=1)
    janela = tuple(
        por_data.get(d) or TrendPoint(d, None, None)
        for d in (end - timedelta(days=window_days - 1 - i) for i in range(window_days))
    )
    return WeightTrendSeries(janela, assess_window(janela, history_days_of(estado, end)), estado)
