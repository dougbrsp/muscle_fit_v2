"""Ciclo de carboidrato: distribuição planejada do orçamento semanal com a
média preservada e a proteína constante.

Dono único (mapa `docs/motores/FONTES_DA_VERDADE.md` §3.7; guarda
`api/tests/unit/test_guarda_fontes_da_verdade.py`). Plano:
`docs/nutricao/PLANO_NUTRICAO_2026-10-14.md` §3.3, §3.5 e §7 (decisão D-I).

Evidência fraca para composição corporal; aqui é só DISTRIBUIÇÃO do carbo da
semana: dia de treino (pernas incluídas) ×1,25, dia de descanso ×0,75, piso de
1 g/kg no dia baixo; proteína e gordura constantes; kcal do dia acompanha o
carbo. Invariante: soma semanal de carbo (e de kcal) = 7 × alvo.

Os multiplicadores são expressos como oscilação simétrica em torno da média
(`CARB_CYCLE_SWING_SHARE` = 0,25 -> 1,25 e 0,75). Quando a semana não tem o
mesmo número de dias altos e baixos, os multiplicadores nominais são
reescalados por um fator comum para que a soma continue 7 × alvo (a razão
alto/baixo se mantém). Se o piso de 1 g/kg prende o dia baixo, o dia alto
absorve o resto; se mesmo assim não dá para ciclar, a semana fica NORMAL com
limitação.

Dias escolhidos (N1, decisão D5): o usuário marca cada dia da semana como alto,
normal ou baixo (`validate_cycle_days`; 0 = segunda … 6 = domingo, como em
`phases.refeed_dates`); o botão "puxar do Modelo" usa `day_kinds_from_planned_load`
(tempo planejado de cada dia contra a média da semana, #552). A semana
pode ter só dias altos e normais, ou só baixos e normais: os multiplicadores nominais
(1,25 / 1,0 / 0,75) são reescalados por um fator comum para somar 7, e o dia normal
pode sair diferente de 1,0 (ex.: 0,933). `week_multipliers` devolve o multiplicador real
de cada tipo e `WeekDistribution.day_multipliers` o de cada dia. Só é recusada a semana
em que não há como ciclar: os 7 dias altos ou os 7 baixos. `distribute_week_over_mean`
cicla sobre a MÉDIA semanal do carbo dos sete dias: com o gasto do treino explícito cada
dia já tem um carbo diferente, e ciclar dia a dia sobre esses valores somava cerca de
+50 g/semana.

Módulo PURO: sem banco, sem FastAPI, sem I/O.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from enum import Enum
from typing import Any, Final, Mapping, Optional, Sequence

from .anthropometrics import positive_number
from .energy_density import DAYS_PER_WEEK
from .manual_targets import RANGE_EDGE_TOLERANCE
from .macros import (
    ATWATER_CLOSE_REL_TOL,
    KCAL_PER_G_CARB,
    KCAL_PER_G_FAT,
    KCAL_PER_G_PROTEIN,
    LIMIT_KCAL_BELOW_PROTEIN_AND_FAT,
    MIN_CARB_G_PER_KG,
    MacroTargets,
    carb_remainder_g,
    fiber_target_g,
    kcal_from_macros,
)

# Oscilação em kcal-equivalente de carbo sobre a base (±25% do carbo base × 4 kcal). Com `keep_fat_share` (plano por g/kg) a
# gordura acompanha a kcal do dia na fração do plano, então o carbo se move por (1 − fração) desse delta (~±20% com 20% de gordura).
CARB_CYCLE_SWING_SHARE: Final[float] = 0.25
HIGH_CARB_MULTIPLIER: Final[float] = 1.0 + CARB_CYCLE_SWING_SHARE  # 1,25
LOW_CARB_MULTIPLIER: Final[float] = 1.0 - CARB_CYCLE_SWING_SHARE  # 0,75
NORMAL_CARB_MULTIPLIER: Final[float] = 1.0
MIN_LOW_CARB_G_PER_KG: Final[float] = MIN_CARB_G_PER_KG

LIMIT_WEEK_NOT_SEVEN_DAYS = "week_must_have_seven_days"
# "Puxar do Modelo" (#552): o dia da semana cuja carga planejada (tempo do Modelo) passa da média da semana por mais
# que esta fração é alto; abaixo dela por mais que esta fração, baixo; dentro, normal.
TEMPLATE_CYCLE_TOLERANCE_SHARE: Final[float] = 0.10
LIMIT_CARB_FLOOR_PREVENTS_CYCLE = "carb_floor_prevents_cycle"
LIMIT_TARGET_NOT_COMPUTABLE = "target_not_computable"
LIMIT_FAT_COMPENSATION_INFEASIBLE = "fat_compensation_infeasible"
LIMIT_FAT_COMPENSATION_TARGET_NOT_CLOSED = "fat_compensation_target_not_closed"
LIMIT_FAT_COMPENSATION_CARB_LIMITED = "fat_compensation_carb_limited"
LIMIT_FAT_COMPENSATION_IGNORED_MANUAL = "fat_compensation_ignored_manual"  # gramas manuais: gordura fixa, ciclo varia as kcal
LIMIT_FAT_COMPENSATION_CYCLE_SKIPPED = "fat_compensation_cycle_skipped"  # gordura base já fora da faixa: delta 0
# Tetos diários (#385 §8; `strategy.daily_kcal_limits`): o dia baixo (cutting) ou o alto (bulking) estouraria o teto, então
# a amplitude do ciclo da SEMANA cai por um fator único até caber (média semanal preservada).
LIMIT_CYCLE_AMPLITUDE_REDUCED = "cycle_amplitude_reduced"
# Nem sem ciclo (amplitude 0) o dia cabe no teto, ou caberia só mexendo em proteína/gordura configuradas: conflito explícito.
LIMIT_DAILY_LIMIT_CONFLICT = "daily_limit_conflict"
# Diferença (g de carbo) abaixo da qual o delta limitado conta como igual ao pedido (sem aviso de limitação).
CARB_LIMIT_SIGNIFICANT_G = 1e-6
# Fator de amplitude abaixo de 1 por menos que isto conta como amplitude cheia (ruído de ponto flutuante, sem aviso).
SWING_SCALE_TOLERANCE: Final[float] = 1e-9
ERR_INVALID_DAY_MAP = "invalid_day_map"
ERR_INVALID_WEEKDAY = "invalid_weekday"  # `invalid_weekday:<chave>`
ERR_DUPLICATE_WEEKDAY = "duplicate_weekday"  # `duplicate_weekday:<dia>`
ERR_INVALID_DAY_KIND = "invalid_day_kind"  # `invalid_day_kind:<dia>`
ERR_CYCLE_ALL_DAYS_SAME_EXTREME = "carb_cycle_all_days_same_extreme"


class DayKind(str, Enum):
    HIGH = "high"
    NORMAL = "normal"
    LOW = "low"


class CarbCyclePolicy(str, Enum):
    """Política do ciclo (#242): `VARY_KCAL` = comportamento de sempre; `FAT_COMPENSATION` = o carbo varia e a gordura
    compensa, preservando a energia e a proteína do alvo pré-ciclo de cada data."""

    VARY_KCAL = "vary_kcal"
    FAT_COMPENSATION = "fat_compensation"


DEFAULT_CARB_CYCLE_POLICY: Final[CarbCyclePolicy] = CarbCyclePolicy.VARY_KCAL


class DayPriority(str, Enum):
    """Prioridade nutricional do dia (#272), derivada dos macros FINAIS contra os pré-ciclo; rótulos em `labels.py`."""

    CARB = "carb"
    FAT = "fat"
    REDUCED_CARB = "reduced_carb"
    NORMAL = "normal"
    UNAVAILABLE = "unavailable"


# Diferença mínima (g) para o ciclo contar como efeito real nos macros finais; abaixo disso (ruído de ponto flutuante
# ou arredondamento) o dia é "normal".
DAY_PRIORITY_CARB_TOLERANCE_G: Final[float] = 0.5


def day_priority(kind: DayKind, before: MacroTargets, after: MacroTargets) -> DayPriority:
    """Prioridade do dia. `before`/`after` = metas ANTES e DEPOIS do ciclo. Usa o `kind` E o delta: dia normal nunca vira
    "reduzido" (mesmo com multiplicador ≠ 1) e dia alto/baixo sem efeito nos macros finais (piso, inviabilidade, semana
    plana) é "normal"."""
    if not before.computable or not after.computable:
        return DayPriority.UNAVAILABLE
    delta_carb = float(after.carb_g) - float(before.carb_g)  # type: ignore[arg-type]
    if kind == DayKind.HIGH and delta_carb > DAY_PRIORITY_CARB_TOLERANCE_G:
        return DayPriority.CARB
    if kind == DayKind.LOW and delta_carb < -DAY_PRIORITY_CARB_TOLERANCE_G:
        delta_fat = float(after.fat_g) - float(before.fat_g)  # type: ignore[arg-type]
        return DayPriority.FAT if delta_fat > DAY_PRIORITY_CARB_TOLERANCE_G else DayPriority.REDUCED_CARB
    return DayPriority.NORMAL
# Chave legada em `carb_cycling_json` (ADR 0029): não é mais gravada nem lida (a política mora na coluna
# `nutrition_plans.carb_cycle_policy`, migração 123); só é descartada na leitura se ainda existir.
STORED_POLICY_KEY: Final[str] = "policy"


def stored_cycle_days(stored: Any) -> Any:
    """Mapa de dias de `carb_cycling_json`. A chave `policy` (legado, ADR 0029) já não é gravada nem lida: é descartada
    sem erro; a política mora só na coluna `carb_cycle_policy`."""
    if isinstance(stored, dict) and STORED_POLICY_KEY in stored:
        return {k: v for k, v in stored.items() if k != STORED_POLICY_KEY}
    return stored

NOMINAL_MULTIPLIERS: Final[Mapping[DayKind, float]] = {
    DayKind.HIGH: HIGH_CARB_MULTIPLIER,
    DayKind.NORMAL: NORMAL_CARB_MULTIPLIER,
    DayKind.LOW: LOW_CARB_MULTIPLIER,
}
FLAT_MULTIPLIERS: Final[Mapping[DayKind, float]] = {kind: NORMAL_CARB_MULTIPLIER for kind in DayKind}


def day_kinds_for_week(training_days: Sequence[bool]) -> tuple[DayKind, ...]:
    """Tipo de cada dia da semana (7 flags, segunda primeiro): treino -> alto,
    descanso -> baixo. Semana toda igual (só treino ou só descanso) -> normal."""
    if len(training_days) != DAYS_PER_WEEK:
        raise ValueError(LIMIT_WEEK_NOT_SEVEN_DAYS)
    flags = [bool(d) for d in training_days]
    if all(flags) or not any(flags):
        return tuple(DayKind.NORMAL for _ in flags)
    return tuple(DayKind.HIGH if treino else DayKind.LOW for treino in flags)


def day_kinds_from_planned_load(load_by_day: Sequence[float]) -> tuple[DayKind, ...]:
    """Tipo de cada dia da semana (7 cargas planejadas ≥ 0, segunda primeiro) pelo desvio da média da semana:
    acima de +`TEMPLATE_CYCLE_TOLERANCE_SHARE` -> alto, abaixo de −tolerância -> baixo, dentro -> normal (a borda
    exata é normal). Semana toda zero ou toda dentro da tolerância -> todos normais (sem ciclo). Com dias de treino
    iguais e descanso zero, dá o mesmo que `day_kinds_for_week`."""
    if len(load_by_day) != DAYS_PER_WEEK:
        raise ValueError(LIMIT_WEEK_NOT_SEVEN_DAYS)
    cargas = [float(c) for c in load_by_day]
    media = sum(cargas) / DAYS_PER_WEEK
    if not media > 0:
        return _flat_week()
    # Folga de ponto flutuante: 110/100 − 1 dá 0,1000…09, e a borda exata tem de ficar normal.
    limite = TEMPLATE_CYCLE_TOLERANCE_SHARE + SWING_SCALE_TOLERANCE

    def tipo(carga: float) -> DayKind:
        desvio = carga / media - 1.0
        if desvio > limite:
            return DayKind.HIGH
        return DayKind.LOW if desvio < -limite else DayKind.NORMAL

    return tuple(tipo(c) for c in cargas)


@dataclass(frozen=True)
class WeekMultipliers:
    by_kind: Mapping[DayKind, float]
    limitations: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {"by_kind": {k.value: v for k, v in self.by_kind.items()}, "limitations": list(self.limitations)}


def week_multipliers(kinds: Sequence[DayKind], carb_g: Any, weight_kg: Any = None) -> WeekMultipliers:
    """Multiplicador de carbo por tipo de dia que preserva a soma semanal (a soma dos 7
    multiplicadores dos dias é 7). Semana sem como ciclar (toda normal, ou os 7 dias altos,
    ou os 7 baixos) fica plana. Com o piso de 1 g/kg, o tipo mais baixo da semana (baixo, ou
    normal se não há baixo) fica no piso e o absorvedor (alto, ou normal se não há alto) leva o resto."""
    if len(kinds) != DAYS_PER_WEEK:
        raise ValueError(LIMIT_WEEK_NOT_SEVEN_DAYS)
    contagem = {kind: sum(1 for k in kinds if k == kind) for kind in DayKind}
    if DAYS_PER_WEEK in contagem.values():
        return WeekMultipliers(by_kind=dict(FLAT_MULTIPLIERS))
    soma_nominal = sum(contagem[kind] * NOMINAL_MULTIPLIERS[kind] for kind in DayKind)
    escala = DAYS_PER_WEEK / soma_nominal
    por_tipo = {kind: NOMINAL_MULTIPLIERS[kind] * escala for kind in DayKind}

    carbo = positive_number(carb_g)
    peso = positive_number(weight_kg)
    if carbo is None or peso is None:
        return WeekMultipliers(by_kind=por_tipo)
    piso = MIN_LOW_CARB_G_PER_KG * peso / carbo
    menor = DayKind.LOW if contagem[DayKind.LOW] else DayKind.NORMAL
    if por_tipo[menor] >= piso:
        return WeekMultipliers(by_kind=por_tipo)
    # O piso prende o tipo mais baixo da semana; o outro tipo absorve o resto.
    plana = WeekMultipliers(by_kind=dict(FLAT_MULTIPLIERS), limitations=(LIMIT_CARB_FLOOR_PREVENTS_CYCLE,))
    if menor == DayKind.LOW:
        baixo, normal = piso, NORMAL_CARB_MULTIPLIER
        if contagem[DayKind.HIGH]:
            alto = (DAYS_PER_WEEK - contagem[DayKind.LOW] * baixo - contagem[DayKind.NORMAL] * normal) / contagem[DayKind.HIGH]
            if alto <= normal:
                return plana
        else:
            alto = NOMINAL_MULTIPLIERS[DayKind.HIGH]  # sem dia alto: valor sem uso
            normal = (DAYS_PER_WEEK - contagem[DayKind.LOW] * baixo) / contagem[DayKind.NORMAL]
            if normal <= baixo:
                return plana
        return WeekMultipliers(by_kind={DayKind.HIGH: alto, DayKind.NORMAL: normal, DayKind.LOW: baixo})
    # Só altos e normais: o dia normal fica no piso e o alto absorve.
    normal = piso
    alto = (DAYS_PER_WEEK - contagem[DayKind.NORMAL] * normal) / contagem[DayKind.HIGH]
    if alto <= normal:
        return plana
    return WeekMultipliers(by_kind={DayKind.HIGH: alto, DayKind.NORMAL: normal, DayKind.LOW: LOW_CARB_MULTIPLIER})


def _day_target(target: MacroTargets, multiplier: float) -> MacroTargets:
    carbo = float(target.carb_g) * multiplier  # type: ignore[arg-type]
    kcal = kcal_from_macros(target.protein_g, carbo, target.fat_g)
    return replace(target, carb_g=carbo, kcal=kcal, fiber_g=fiber_target_g(kcal))


@dataclass(frozen=True)
class WeekDistribution:
    """Sete metas (segunda primeiro) com o tipo de cada dia e os multiplicadores."""

    days: tuple[MacroTargets, ...]
    kinds: tuple[DayKind, ...]
    multipliers: WeekMultipliers
    limitations: tuple[str, ...] = ()

    @property
    def day_multipliers(self) -> tuple[float, ...]:
        """Multiplicador REAL de cada dia (segunda primeiro), para a tela mostrar."""
        return tuple(self.multipliers.by_kind[kind] for kind in self.kinds)

    def to_dict(self) -> dict[str, Any]:
        return {
            "days": [d.to_dict() for d in self.days],
            "kinds": [k.value for k in self.kinds],
            "day_multipliers": list(self.day_multipliers),
            "multipliers": self.multipliers.to_dict(),
            "limitations": list(self.limitations),
        }


def distribute_week(target: MacroTargets, kinds: Sequence[DayKind], weight_kg: Any = None) -> WeekDistribution:
    """Metas dos 7 dias a partir da meta média: proteína e gordura iguais todos
    os dias; carbo pelo multiplicador do tipo; kcal recalculada."""
    tipos = tuple(kinds)
    if not target.computable:
        return WeekDistribution(
            days=tuple(target for _ in tipos),
            kinds=tipos,
            multipliers=WeekMultipliers(by_kind=dict(FLAT_MULTIPLIERS)),
            limitations=(LIMIT_TARGET_NOT_COMPUTABLE,),
        )
    mult = week_multipliers(tipos, target.carb_g, weight_kg)
    dias = tuple(_day_target(target, mult.by_kind[kind]) for kind in tipos)
    return WeekDistribution(days=dias, kinds=tipos, multipliers=mult, limitations=mult.limitations)


KcalLimits = tuple[Optional[float], Optional[float]]
NO_KCAL_LIMITS: Final[KcalLimits] = (None, None)


def cycle_swing_scale(
    base: MacroTargets, mult: WeekMultipliers, kinds: Sequence[DayKind], kcal_limits: KcalLimits = NO_KCAL_LIMITS,
    kind: Optional[DayKind] = None,
) -> tuple[float, tuple[str, ...]]:
    """Fator único da semana (0 a 1) que encolhe a amplitude do ciclo até todo tipo de dia caber nos tetos diários.

    `kcal_limits` = (mínimo, máximo) de kcal da BASE (gasto da base × (1 ∓ teto), `strategy.daily_kcal_limits`). A kcal de
    um dia do tipo `k` é Atwater(base) + 4 × carbo(base) × (mult[k] − 1) × fator; o dia mais baixo não desce do mínimo
    e o mais alto não passa do máximo (bulking). Como todo tipo usa o mesmo fator e os `(mult − 1)` da semana somam zero,
    a média semanal se preserva (com a mesma base em todos os dias). Base já fora do teto -> fator 0 (sem ciclo; a meta
    final corrige o dia em `macros.apply_daily_kcal_limits`). `LIMIT_CYCLE_AMPLITUDE_REDUCED` só quando o fator < 1 e o
    dia `kind` (se dado) é um dos que o ciclo mexe (multiplicador ≠ 1)."""
    minimo, maximo = kcal_limits
    if minimo is None and maximo is None:
        return 1.0, ()
    from .strategy import above_daily_max, below_daily_min  # import local: `strategy` não depende deste módulo

    energia = kcal_from_macros(base.protein_g, base.carb_g, base.fat_g)
    carbo = positive_number(base.carb_g)
    if energia is None or carbo is None:
        return 1.0, ()
    fator = 1.0
    if below_daily_min(energia, minimo) or above_daily_max(energia, maximo):
        fator = 0.0
    for tipo in set(kinds):
        delta_kcal = KCAL_PER_G_CARB * carbo * (mult.by_kind[tipo] - 1.0)
        if delta_kcal < 0 and minimo is not None:
            fator = min(fator, (energia - minimo) / -delta_kcal)
        elif delta_kcal > 0 and maximo is not None:
            fator = min(fator, (maximo - energia) / delta_kcal)
    fator = min(max(fator, 0.0), 1.0)
    mexe = kind is None or abs(mult.by_kind[kind] - 1.0) > SWING_SCALE_TOLERANCE
    return fator, ((LIMIT_CYCLE_AMPLITUDE_REDUCED,) if mexe and fator < 1.0 - SWING_SCALE_TOLERANCE else ())


def apply_cycle(
    target: MacroTargets, kind: DayKind, kinds: Sequence[DayKind], weight_kg: Any = None,
    kcal_limits: KcalLimits = NO_KCAL_LIMITS,
) -> tuple[MacroTargets, tuple[str, ...]]:
    """Meta de UM dia do tipo `kind` dentro da semana `kinds`. `kcal_limits`: tetos diários do próprio dia
    (`cycle_swing_scale`, com `target` como base)."""
    if not target.computable:
        return target, (LIMIT_TARGET_NOT_COMPUTABLE,)
    mult = week_multipliers(tuple(kinds), target.carb_g, weight_kg)
    fator, lim = cycle_swing_scale(target, mult, kinds, kcal_limits, kind)
    return _day_target(target, 1.0 + (mult.by_kind[kind] - 1.0) * fator), mult.limitations + lim


def weekly_carb_total(distribution: WeekDistribution) -> Optional[float]:
    if any(d.carb_g is None for d in distribution.days):
        return None
    return sum(float(d.carb_g) for d in distribution.days)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Dias escolhidos pelo usuário (N1, D5)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CycleDays:
    """Os 7 tipos de dia (segunda primeiro) e os erros da escolha. Com erro, os
    tipos voltam todos NORMAL (sem ciclo)."""

    kinds: tuple[DayKind, ...]
    errors: tuple[str, ...] = ()

    @property
    def valid(self) -> bool:
        return not self.errors

    @property
    def cycles(self) -> bool:
        return self.valid and len(set(self.kinds)) > 1

    @property
    def day_map(self) -> dict[int, str]:
        return {indice: kind.value for indice, kind in enumerate(self.kinds)}

    def to_dict(self) -> dict[str, Any]:
        return {"kinds": [k.value for k in self.kinds], "errors": list(self.errors), "cycles": self.cycles}


def _flat_week() -> tuple[DayKind, ...]:
    return tuple(DayKind.NORMAL for _ in range(DAYS_PER_WEEK))


def _weekday_index(key: Any) -> Optional[int]:
    """Dia 0..6 a partir de int ou de UM dígito ASCII (com espaços nas pontas); o resto é inválido."""
    if isinstance(key, bool):
        return None
    if isinstance(key, int):
        indice = key
    elif isinstance(key, str) and len(key.strip()) == 1 and key.strip() in "0123456789":
        indice = int(key.strip())
    else:
        return None
    return indice if 0 <= indice < DAYS_PER_WEEK else None


def _day_kind(value: Any) -> Optional[DayKind]:
    if isinstance(value, DayKind):
        return value
    try:
        return DayKind(str(value).strip().lower())
    except ValueError:
        return None


def validate_cycle_days(day_map: Any) -> CycleDays:
    """Valida o mapa dia da semana -> alto/normal/baixo. Dia ausente = NORMAL.
    Erros: dia fora de 0..6 ou repetido, tipo desconhecido e a semana em que não há como
    ciclar (os 7 dias altos ou os 7 baixos). Altos + normais ou baixos + normais é válido."""
    if not isinstance(day_map, Mapping):
        return CycleDays(kinds=_flat_week(), errors=(ERR_INVALID_DAY_MAP,))
    erros: list[str] = []
    escolhidos: dict[int, DayKind] = {}
    for chave, valor in day_map.items():
        indice = _weekday_index(chave)
        if indice is None:
            erros.append(f"{ERR_INVALID_WEEKDAY}:{chave}")
            continue
        if indice in escolhidos:
            erros.append(f"{ERR_DUPLICATE_WEEKDAY}:{indice}")
            continue
        tipo = _day_kind(valor)
        if tipo is None:
            erros.append(f"{ERR_INVALID_DAY_KIND}:{indice}")
            continue
        escolhidos[indice] = tipo
    tipos = tuple(escolhidos.get(i, DayKind.NORMAL) for i in range(DAYS_PER_WEEK))
    if not erros and len(set(tipos)) == 1 and tipos[0] != DayKind.NORMAL:
        erros.append(ERR_CYCLE_ALL_DAYS_SAME_EXTREME)
    if erros:
        return CycleDays(kinds=_flat_week(), errors=tuple(erros))
    return CycleDays(kinds=tipos)


def propose_day_kinds(training_weekdays: Any) -> CycleDays:
    """Proposta para o botão "puxar do Modelo": os dias da semana com treino
    (0 = segunda … 6 = domingo) viram dia alto, os demais baixo; sem treino ou
    treino todo dia, a semana fica normal (mesma regra de `day_kinds_for_week`)."""
    if isinstance(training_weekdays, (str, bytes)) or not hasattr(training_weekdays, "__iter__"):
        return CycleDays(kinds=_flat_week(), errors=(ERR_INVALID_DAY_MAP,))
    erros: list[str] = []
    treino: set[int] = set()
    for dia in training_weekdays:
        indice = _weekday_index(dia)
        if indice is None:
            erros.append(f"{ERR_INVALID_WEEKDAY}:{dia}")
        else:
            treino.add(indice)
    if erros:
        return CycleDays(kinds=_flat_week(), errors=tuple(erros))
    return CycleDays(kinds=day_kinds_for_week([i in treino for i in range(DAYS_PER_WEEK)]))


def distribute_week_over_mean(
    days: Sequence[MacroTargets], kinds: Sequence[DayKind], weight_kg: Any = None
) -> WeekDistribution:
    """Cicla o carbo sobre a MÉDIA semanal das 7 metas (já com o gasto do treino
    de cada dia): carbo do dia = média × multiplicador do tipo. Proteína e gordura
    ficam como cada dia as tem; a kcal do dia é RECALCULADA por Atwater. A soma
    semanal de carbo, proteína e gordura é igual à das metas de entrada; a de kcal
    também, só quando cada meta de entrada já fecha por Atwater (meta com carbo zerado
    por `kcal_below_protein_and_fat` sai com a kcal de Atwater, maior que a declarada).
    Semana em que `week_multipliers` não cicla (toda normal, os 7 iguais ou o piso de
    carbo impede) devolve as metas como vieram."""
    metas = tuple(days)
    tipos = tuple(kinds)
    if len(metas) != DAYS_PER_WEEK or len(tipos) != DAYS_PER_WEEK:
        raise ValueError(LIMIT_WEEK_NOT_SEVEN_DAYS)
    if not all(d.computable for d in metas):
        return WeekDistribution(
            days=metas,
            kinds=tipos,
            multipliers=WeekMultipliers(by_kind=dict(FLAT_MULTIPLIERS)),
            limitations=(LIMIT_TARGET_NOT_COMPUTABLE,),
        )
    media = sum(float(d.carb_g) for d in metas) / DAYS_PER_WEEK  # type: ignore[arg-type]
    mult = week_multipliers(tipos, media, weight_kg)
    if all(valor == NORMAL_CARB_MULTIPLIER for valor in mult.by_kind.values()):
        return WeekDistribution(days=metas, kinds=tipos, multipliers=mult, limitations=mult.limitations)
    dias = tuple(_day_target(replace(meta, carb_g=media), mult.by_kind[kind]) for meta, kind in zip(metas, tipos))
    return WeekDistribution(days=dias, kinds=tipos, multipliers=mult, limitations=mult.limitations)


# ---------------------------------------------------------------------------
# Ciclo dia a dia sobre a base do plano (N2, D5)
# ---------------------------------------------------------------------------


def apply_cycle_over_base(
    target: MacroTargets,
    base: MacroTargets,
    kind: DayKind,
    kinds: Sequence[DayKind],
    weight_kg: Any = None,
    keep_fat_share: bool = False,
    policy: CarbCyclePolicy = DEFAULT_CARB_CYCLE_POLICY,
    fat_share_range: Optional[tuple[float, float]] = None,
    kcal_limits: KcalLimits = NO_KCAL_LIMITS,
) -> tuple[MacroTargets, tuple[str, ...]]:
    """Meta de UM dia do tipo `kind` quando o ciclo é aplicado dia a dia (a materialização).

    `kcal_limits` (#385 §8): tetos diários de kcal da `base` (gasto SEM o treino × (1 ∓ teto)). Fora de
    `FAT_COMPENSATION` (que não muda a energia do dia), o delta é multiplicado pelo fator de `cycle_swing_scale`, o
    mesmo para a semana toda (depende só da base), então a média semanal continua preservada.

    `policy=FAT_COMPENSATION` (opcional, #242): mesmo delta de carbo, mas a energia e a proteína do `target` ficam e a
    gordura compensa (`_day_with_fat_compensation`); `keep_fat_share` não vale nesse modo. `fat_share_range` (só nesse
    modo) limita o delta de carbo para a gordura do dia ficar na faixa. Padrão = comportamento acima.

    `target` é a meta do dia sem ciclo (com o treino do dia, se o gasto é explícito) e `base`
    é a meta do mesmo dia SEM o treino (a base do plano, igual em todos os dias da semana
    enquanto o aluno e o plano são os mesmos). O carbo do dia é `target.carb_g` mais
    `base.carb_g × (multiplicador do tipo − 1)`; proteína e gordura ficam como estão e a kcal
    é recalculada por Atwater. Como os sete multiplicadores de `week_multipliers` somam 7, a
    soma semanal do que o ciclo move é zero, qualquer que seja o treino de cada dia e mesmo
    com dias futuros desconhecidos ou já congelados: cada dia só depende de si e do plano, e
    o carbo do treino entra por cima, sem ser redistribuído. Se o piso de carbo muda o
    multiplicador de um dia para outro (peso ou base diferentes), a soma da semana pode
    desviar do exato (só quando o piso prende).

    `keep_fat_share=True` (plano com macros por g/kg e fração de gordura, nunca gramas manuais): o delta de carbo
    vira delta de kcal (4 kcal/g) e a gordura acompanha a kcal final do dia na fração efetiva do `target`
    (`_day_with_fat_share`): o aumento do dia alto vai majoritariamente ao carbo, a redução do dia baixo sai do carbo
    e da gordura na mesma proporção do plano, a proteína não muda e a média semanal de kcal se preserva (e a de carbo,
    pois o delta soma zero). O piso de carbo (`MIN_LOW_CARB_G_PER_KG`) continua decidindo o multiplicador do dia baixo;
    como a gordura também cede, o carbo do dia baixo cai menos que no modo antigo (o piso fica mais folgado).

    Atwater: a kcal do dia é RECALCULADA pelas gramas (`kcal_from_macros`), então a kcal da meta com ciclo é a
    do dia sem ciclo mais 4 kcal por grama de carbo movido (a de uma meta que já não fechava por Atwater, como a
    de `kcal_below_protein_and_fat`, passa a fechar). A invariante é a soma semanal do carbo, não a da kcal-alvo."""
    if not target.computable or not base.computable:
        return target, (LIMIT_TARGET_NOT_COMPUTABLE,)
    mult = week_multipliers(tuple(kinds), base.carb_g, weight_kg)
    delta_carbo = float(base.carb_g) * (mult.by_kind[kind] - 1.0)  # type: ignore[arg-type]
    if policy == CarbCyclePolicy.FAT_COMPENSATION:
        dia, lim_comp = _day_with_fat_compensation(target, delta_carbo, fat_share_range)
        return dia, mult.limitations + lim_comp
    fator, lim_teto = cycle_swing_scale(base, mult, kinds, kcal_limits, kind)
    delta_carbo *= fator
    mult = replace(mult, limitations=mult.limitations + lim_teto)
    if keep_fat_share:
        dia, cortou = _day_with_fat_share(target, delta_carbo)
        lim = mult.limitations + ((LIMIT_CARB_FLOOR_PREVENTS_CYCLE,) if cortou and LIMIT_CARB_FLOOR_PREVENTS_CYCLE not in mult.limitations else ())
        return dia, lim
    carbo = max(float(target.carb_g) + delta_carbo, 0.0)  # type: ignore[arg-type]
    kcal = kcal_from_macros(target.protein_g, carbo, target.fat_g)
    return replace(target, carb_g=carbo, kcal=kcal, fiber_g=fiber_target_g(kcal)), mult.limitations


def _fat_base_outside_range(energia: float, gordura_base: float, fat_share_range: tuple[float, float]) -> bool:
    """Gordura do alvo pré-ciclo fora da faixa de fração (com a tolerância de borda do validador)."""
    folga = RANGE_EDGE_TOLERANCE * energia / KCAL_PER_G_FAT
    piso = fat_share_range[0] * energia / KCAL_PER_G_FAT
    teto = fat_share_range[1] * energia / KCAL_PER_G_FAT
    return not piso - folga <= gordura_base <= teto + folga


def _clamp_delta_to_fat_range(
    energia: float, gordura_base: float, delta_carb_g: float, fat_share_range: tuple[float, float]
) -> float:
    """Delta de carbo (em módulo, nunca maior que o pedido) que mantém a gordura do dia na faixa de fração das kcal.

    gordura(delta) = gordura_base − delta × 4 ÷ 9. Se a gordura do alvo pré-ciclo já está fora da faixa, o delta
    é zero (não piora). A borda tem a tolerância de ponto flutuante `RANGE_EDGE_TOLERANCE` (a mesma do validador);
    nela a janela [delta_min, delta_max] sempre contém o zero (o delta nunca troca de sinal)."""
    if _fat_base_outside_range(energia, gordura_base, fat_share_range):
        return 0.0
    piso = fat_share_range[0] * energia / KCAL_PER_G_FAT
    teto = fat_share_range[1] * energia / KCAL_PER_G_FAT
    delta_min = min(0.0, (gordura_base - teto) * KCAL_PER_G_FAT / KCAL_PER_G_CARB)
    delta_max = max(0.0, (gordura_base - piso) * KCAL_PER_G_FAT / KCAL_PER_G_CARB)
    return min(max(delta_carb_g, delta_min), delta_max)


def _day_with_fat_compensation(
    target: MacroTargets, delta_carb_g: float, fat_share_range: Optional[tuple[float, float]] = None
) -> tuple[MacroTargets, tuple[str, ...]]:
    """Meta do dia com o carbo deslocado por `delta_carb_g` e a gordura compensando a energia.

    Energia de referência = Atwater do `target` (pré-ciclo); proteína fica; carbo = carbo do `target` + delta;
    gordura = (energia − proteína × 4 − carbo × 4) ÷ 9; kcal final recalculada por Atwater. Sem arredondamento
    (como os outros modos). Inviável (devolve o `target` sem ciclo + código): macro nulo, alvo que não
    fecha por Atwater, carbo ou gordura finais negativos.

    `fat_share_range` (faixa de fração de gordura da estratégia): o delta é reduzido até a gordura caber na faixa e o
    dia sai com `LIMIT_FAT_COMPENSATION_CARB_LIMITED`; alvo pré-ciclo fora da faixa = delta zero + o código."""
    energia = kcal_from_macros(target.protein_g, target.carb_g, target.fat_g)
    if (
        not target.computable
        or energia is None
        or LIMIT_KCAL_BELOW_PROTEIN_AND_FAT in target.limitations
        or not math.isclose(float(target.kcal), energia, rel_tol=ATWATER_CLOSE_REL_TOL)  # type: ignore[arg-type]
    ):
        return target, (LIMIT_FAT_COMPENSATION_TARGET_NOT_CLOSED,)
    if not delta_carb_g:
        return target, ()
    proteina = float(target.protein_g)  # type: ignore[arg-type]
    limitacoes: tuple[str, ...] = ()
    if fat_share_range is not None:
        limitado = _clamp_delta_to_fat_range(energia, float(target.fat_g), delta_carb_g, fat_share_range)  # type: ignore[arg-type]
        if abs(limitado - delta_carb_g) > CARB_LIMIT_SIGNIFICANT_G:
            if limitado == 0.0 and _fat_base_outside_range(energia, float(target.fat_g), fat_share_range):  # type: ignore[arg-type]
                return target, (LIMIT_FAT_COMPENSATION_CYCLE_SKIPPED,)
            delta_carb_g, limitacoes = limitado, (LIMIT_FAT_COMPENSATION_CARB_LIMITED,)
            if not delta_carb_g:
                return target, limitacoes
    carbo = float(target.carb_g) + delta_carb_g  # type: ignore[arg-type]
    gordura = (energia - proteina * KCAL_PER_G_PROTEIN - carbo * KCAL_PER_G_CARB) / KCAL_PER_G_FAT
    if carbo < 0 or gordura < 0:
        return target, (LIMIT_FAT_COMPENSATION_INFEASIBLE,)
    kcal = kcal_from_macros(proteina, carbo, gordura)
    return replace(target, carb_g=carbo, fat_g=gordura, kcal=kcal, fiber_g=fiber_target_g(kcal)), limitacoes


def _day_with_fat_share(target: MacroTargets, delta_carb_g: float) -> tuple[MacroTargets, bool]:
    """Meta do dia com o delta do ciclo e a fração de gordura EFETIVA do dia preservada.

    kcal final = kcal do dia (Atwater) + 4 × delta de carbo (a soma semanal do delta é zero, então a média
    semanal de kcal se preserva). Proteína fixa; gordura = kcal final × fração ÷ 9, com a fração do `target`
    (a que o motor aplicou antes do ciclo: a configurada em BALANCED/FIXED_PROTEIN, a do preset em HIGH_CARB/
    HIGH_FAT); carboidrato = o resto ÷ 4 (nunca negativo). Sem arredondamento: quem exibe arredonda."""
    proteina = float(target.protein_g)  # type: ignore[arg-type]
    kcal_antes = kcal_from_macros(target.protein_g, target.carb_g, target.fat_g)
    if not kcal_antes or kcal_antes <= 0:
        return target, False
    fracao = float(target.fat_g) * KCAL_PER_G_FAT / kcal_antes  # type: ignore[arg-type]
    kcal_dia = kcal_antes + delta_carb_g * KCAL_PER_G_CARB
    gordura = max(fracao * kcal_dia, 0.0) / KCAL_PER_G_FAT
    carbo_bruto = carb_remainder_g(kcal_dia, proteina, gordura)
    carbo = max(carbo_bruto, 0.0)
    kcal = kcal_from_macros(proteina, carbo, gordura)
    # `True` quando o carbo teve de ser cortado em zero (a proteína + gordura já passam da kcal do dia): nesse dia a fração
    # e a média semanal deixam de valer e o chamador avisa com `carb_floor_prevents_cycle`.
    return replace(target, carb_g=carbo, fat_g=gordura, kcal=kcal, fiber_g=fiber_target_g(kcal)), carbo_bruto < 0
