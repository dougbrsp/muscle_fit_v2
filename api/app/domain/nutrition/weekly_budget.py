"""Semana: orçamento, banco de kcal e aderência.

Dono único (mapa `docs/motores/FONTES_DA_VERDADE.md` §3.7; guarda
`api/tests/unit/test_guarda_fontes_da_verdade.py`). Plano:
`docs/nutricao/PLANO_NUTRICAO_2026-10-14.md` §3.5 e §7 (decisão D-H, E3).

- Semana começa na segunda (`WEEK_STARTS_ON_WEEKDAY` = 0 em `date.weekday()`).
- Orçamento semanal = soma das 7 metas materializadas (semana derivada, sem
  tabela própria: E3).
- Banco: transferência entre dias ≤ 10% do alvo diário e ≤ 5% do semanal.
- Aderência = Σ ingestão / Σ alvo nos dias registrados; tolerância de 5% nas
  kcal; proteína ≥ 90% do alvo. Semana "válida" com ≥ 5 dias registrados.

Diário (Lote L4, mapa §52):
- Dia "registrado" = tem refeição E o total de energia, proteína, carboidrato
  e gordura COMPLETO (`intake_macros`). Dia com refeição de total incompleto
  (alimento sem energia ou macro na tabela, `meal_math`) fica FORA do banco e
  da aderência (`incomplete_days`, `intake_incomplete_days`): um mínimo não é
  a ingestão do dia e entraria como falta de comida.
- Balanço do dia (`day_balance`): por nutriente, meta − ingestão (`remaining`)
  e ingestão / meta (`share`), só com meta e ingestão COMPLETA daquele
  nutriente; e o balanço energético ingestão − gasto (TDEE da meta).
- `week_report` reúne orçamento, banco e aderência da semana do diário.
- Prévia da refeição (#730, `meal_target_share`): quanto da meta do dia (kcal e macros) já foi consumido pelas
  outras refeições e quanto a refeição acrescenta. Nutriente ausente em algum alimento conta como 0 e o valor é o
  mínimo conhecido (`before_complete`/`meal_complete` falsos).
- Mapa de calor do check-in (#669, `macro_heatmap`): por dia e nutriente, a fração
  da meta com a faixa (no alvo / perto / longe) e o resumo da janela. Os limites
  são comparados em kcal/g. A janela é de quem chama (`weekly_checkin.trailing_week_dates`).
  Meta zero não dá fração: fica fora da média aqui, mas continua contada em
  `weekly_adherence`. Só neste mapa, a fibra sem informação em algum alimento
  conta como 0 g e o valor sai marcado como mínimo (`intake_complete` falso, #678).

Módulo PURO: sem banco, sem FastAPI, sem I/O.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, timedelta
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal
from typing import Any, Final, Optional, Sequence

from .anthropometrics import non_negative_number, positive_number
from .energy_density import DAYS_PER_WEEK
from .macros import Macros, MacroTargets
from .meal_math import CARB_FIELD, ENERGY_FIELD, FAT_FIELD, FIBER_FIELD, PROTEIN_FIELD, NutritionTotals

WEEK_STARTS_ON_WEEKDAY: Final[int] = 0  # segunda-feira em `date.weekday()`
MAX_DAILY_CARRYOVER_SHARE: Final[float] = 0.10
MAX_WEEKLY_BANK_SHARE: Final[float] = 0.05
ADHERENCE_KCAL_TOLERANCE_SHARE: Final[float] = 0.05
ADHERENCE_PROTEIN_MIN_SHARE: Final[float] = 0.90
MIN_LOGGED_DAYS_FOR_WEEK: Final[int] = 5
# Faixas do mapa de calor (#669): defaults de desenho, sem fonte bibliográfica. O "no alvo" das kcal é
# `ADHERENCE_KCAL_TOLERANCE_SHARE` e o da proteína é `ADHERENCE_PROTEIN_MIN_SHARE`.
# Os dois abaixo só coincidem no valor com o banco diário e o mínimo de proteína: são conceitos separados.
MACRO_BAND_KCAL_NEAR_SHARE: Final[float] = 0.10
MACRO_BAND_FIBER_ON_TARGET_SHARE: Final[float] = 0.90
MACRO_BAND_CARB_FAT_ON_TARGET_SHARE: Final[float] = 0.10
MACRO_BAND_CARB_FAT_NEAR_SHARE: Final[float] = 0.20
MACRO_BAND_MINIMUM_NEAR_SHARE: Final[float] = 0.80

CLAMP_DAILY_CARRYOVER = "max_daily_carryover_share"
CLAMP_WEEKLY_BANK = "max_weekly_bank_share"
LIMIT_NO_TARGETS = "no_daily_targets"
LIMIT_NO_LOGGED_DAYS = "no_logged_days"


def week_start(day: date) -> date:
    """Segunda-feira da semana de `day`."""
    return day - timedelta(days=(day.weekday() - WEEK_STARTS_ON_WEEKDAY) % DAYS_PER_WEEK)


def week_days(day: date) -> tuple[date, ...]:
    inicio = week_start(day)
    return tuple(inicio + timedelta(days=i) for i in range(DAYS_PER_WEEK))


@dataclass(frozen=True)
class WeeklyBudget:
    kcal: Optional[float]
    protein_g: Optional[float]
    carb_g: Optional[float]
    fat_g: Optional[float]
    days_with_target: int
    limitations: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "kcal": self.kcal,
            "protein_g": self.protein_g,
            "carb_g": self.carb_g,
            "fat_g": self.fat_g,
            "days_with_target": self.days_with_target,
            "limitations": list(self.limitations),
        }


def weekly_budget(day_targets: Sequence[Optional[MacroTargets]]) -> WeeklyBudget:
    """Soma das metas dos dias que têm meta calculável."""
    validas = [t for t in day_targets if t is not None and t.computable]
    if not validas:
        return WeeklyBudget(kcal=None, protein_g=None, carb_g=None, fat_g=None, days_with_target=0, limitations=(LIMIT_NO_TARGETS,))
    return WeeklyBudget(
        kcal=sum(float(t.kcal) for t in validas),  # type: ignore[arg-type]
        protein_g=sum(float(t.protein_g) for t in validas),  # type: ignore[arg-type]
        carb_g=sum(float(t.carb_g) for t in validas),  # type: ignore[arg-type]
        fat_g=sum(float(t.fat_g) for t in validas),  # type: ignore[arg-type]
        days_with_target=len(validas),
    )


@dataclass(frozen=True)
class BankState:
    """Saldo da semana (positivo = kcal sobrando) e quanto pode ir para o dia seguinte."""

    balance_kcal: Optional[float]
    carryover_kcal: Optional[float]
    max_daily_carryover_kcal: Optional[float]
    max_weekly_bank_kcal: Optional[float]
    logged_days: int
    clamped_by: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "balance_kcal": self.balance_kcal,
            "carryover_kcal": self.carryover_kcal,
            "max_daily_carryover_kcal": self.max_daily_carryover_kcal,
            "max_weekly_bank_kcal": self.max_weekly_bank_kcal,
            "logged_days": self.logged_days,
            "clamped_by": list(self.clamped_by),
            "limitations": list(self.limitations),
        }


def bank_state(targets_kcal: Sequence[Optional[float]], intakes_kcal: Sequence[Optional[float]]) -> BankState:
    """Saldo acumulado (alvo − ingestão) nos dias registrados e a transferência
    permitida para o próximo dia, limitada por dia e pela semana."""
    pares = [
        (positive_number(alvo), non_negative_number(ingestao))
        for alvo, ingestao in zip(targets_kcal, intakes_kcal)
    ]
    alvos = [alvo for alvo, _ in pares if alvo is not None]
    if not alvos:
        return BankState(None, None, None, None, 0, limitations=(LIMIT_NO_TARGETS,))
    registrados = [(alvo, ing) for alvo, ing in pares if alvo is not None and ing is not None]
    teto_dia = MAX_DAILY_CARRYOVER_SHARE * (sum(alvos) / len(alvos))
    teto_semana = MAX_WEEKLY_BANK_SHARE * sum(alvos)
    if not registrados:
        return BankState(None, None, teto_dia, teto_semana, 0, limitations=(LIMIT_NO_LOGGED_DAYS,))
    saldo = sum(alvo - ing for alvo, ing in registrados)
    clamps: list[str] = []
    transferencia = saldo
    if abs(transferencia) > teto_semana:
        transferencia = teto_semana if transferencia > 0 else -teto_semana
        clamps.append(CLAMP_WEEKLY_BANK)
    if abs(transferencia) > teto_dia:
        transferencia = teto_dia if transferencia > 0 else -teto_dia
        clamps.append(CLAMP_DAILY_CARRYOVER)
    return BankState(
        balance_kcal=saldo,
        carryover_kcal=transferencia,
        max_daily_carryover_kcal=teto_dia,
        max_weekly_bank_kcal=teto_semana,
        logged_days=len(registrados),
        clamped_by=tuple(clamps),
    )


@dataclass(frozen=True)
class Adherence:
    kcal_share: Optional[float]
    protein_share: Optional[float]
    logged_days: int
    valid_week: bool
    kcal_within_tolerance: Optional[bool]
    protein_ok: Optional[bool]
    limitations: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "kcal_share": self.kcal_share,
            "protein_share": self.protein_share,
            "logged_days": self.logged_days,
            "valid_week": self.valid_week,
            "kcal_within_tolerance": self.kcal_within_tolerance,
            "protein_ok": self.protein_ok,
            "limitations": list(self.limitations),
        }


def weekly_adherence(day_targets: Sequence[Optional[MacroTargets]], intakes: Sequence[Optional[Macros]]) -> Adherence:
    """Σ ingestão / Σ alvo nos dias com meta E registro."""
    pares = [
        (alvo, ing)
        for alvo, ing in zip(day_targets, intakes)
        if alvo is not None and alvo.computable and ing is not None
    ]
    registrados = len(pares)
    valida = registrados >= MIN_LOGGED_DAYS_FOR_WEEK
    if not pares:
        return Adherence(None, None, 0, False, None, None, limitations=(LIMIT_NO_LOGGED_DAYS,))
    alvo_kcal = sum(float(a.kcal) for a, _ in pares)  # type: ignore[arg-type]
    alvo_prot = sum(float(a.protein_g) for a, _ in pares)  # type: ignore[arg-type]
    ing_kcal = sum(i.kcal for _, i in pares)
    ing_prot = sum(i.protein_g for _, i in pares)
    share_kcal = ing_kcal / alvo_kcal if alvo_kcal > 0 else None
    share_prot = ing_prot / alvo_prot if alvo_prot > 0 else None
    # Limites comparados em kcal/g, não pela razão: 2.100 de 2.000 (5% exatos)
    # dá razão 1,0500000000000000444 e cairia fora da tolerância por arredondamento.
    return Adherence(
        kcal_share=share_kcal,
        protein_share=share_prot,
        logged_days=registrados,
        valid_week=valida,
        kcal_within_tolerance=(
            None if share_kcal is None else abs(ing_kcal - alvo_kcal) <= ADHERENCE_KCAL_TOLERANCE_SHARE * alvo_kcal
        ),
        protein_ok=None if share_prot is None else ing_prot >= ADHERENCE_PROTEIN_MIN_SHARE * alvo_prot,
    )


# ---------------------------------------------------------------------------
# Diário (Lote L4, mapa §52): dia registrado, balanço do dia e relatório da semana
# ---------------------------------------------------------------------------

LIMIT_INCOMPLETE_INTAKE_DAYS = "intake_incomplete_days"
LIMIT_NO_DAY_TARGET = "no_day_target"
LIMIT_NO_INTAKE = "no_intake_logged"

# Nutriente do diário (código da RDC 429, `meal_math`) -> campo da meta
# (`MacroTargets`): a correspondência é daqui, nenhum consumidor a refaz.
BALANCE_FIELDS: Final[tuple[tuple[str, str], ...]] = (
    (ENERGY_FIELD, "kcal"),
    (PROTEIN_FIELD, "protein_g"),
    (CARB_FIELD, "carb_g"),
    (FAT_FIELD, "fat_g"),
    (FIBER_FIELD, "fiber_g"),
)


def target_macros(
    kcal: Any, protein_g: Any, carb_g: Any, fat_g: Any, fiber_g: Any = None
) -> Optional[MacroTargets]:
    """Meta materializada (colunas da 079) como `MacroTargets`; sem nenhum
    valor -> `None` (sem meta)."""
    valores = [non_negative_number(v) for v in (kcal, protein_g, carb_g, fat_g, fiber_g)]
    if all(valor is None for valor in valores):
        return None
    energia, proteina, carbo, gordura, fibra = valores
    return MacroTargets(
        kcal=energia,
        protein_g=proteina,
        carb_g=carbo,
        fat_g=gordura,
        fiber_g=fibra,
        protein_basis=None,
        protein_basis_kg=None,
        protein_g_per_kg=None,
    )


def complete_energy_kcal(totals: Optional[NutritionTotals]) -> Optional[float]:
    """kcal do dia SÓ quando a energia do total é completa; incompleto ou sem refeição = `None`
    (a tela não decide o que é "dia completo")."""
    if totals is None:
        return None
    return totals.complete_nutrients().get(ENERGY_FIELD)


def intake_macros(totals: Optional[NutritionTotals]) -> Optional[Macros]:
    """Ingestão do dia para a semana: só com energia e os três macros
    COMPLETOS (sem refeição ou com total incompleto -> `None`)."""
    if totals is None:
        return None
    return totals.complete_nutrients().as_macros()


@dataclass(frozen=True)
class BalanceRow:
    """Um nutriente do dia: meta, ingestão (mínimo, se incompleta), quanto
    falta (meta − ingestão) e a fração da meta já ingerida.

    Partes para o gráfico "consumido × a consumir" (N5, mapa §82), prontas para a
    tela não calcular: `within_target` (ingerido até a meta), `to_consume` (o que
    falta, nunca negativo) e `excess` (o que passou da meta, nunca negativo);
    `within_target + to_consume` = meta. Com meta e ingestão completa, ou com meta e nenhuma
    refeição (0 consumido, meta toda a consumir); ingestão incompleta fica sem partes.
    `remaining` e `share` seguem nulos sem refeição (não há ingestão para subtrair nem dividir),
    enquanto `to_consume = meta`: quem desenha o gráfico lê as partes, não esses dois.
    Quem mostra o CONSUMIDO do dia lê `consumed_share` e `consumed_complete`: sem refeição são 0.0 (só com meta > 0)
    e verdadeiro; nos outros casos, iguais a `share` e `intake_complete`."""

    field: str
    target: Optional[float]
    intake: Optional[float]
    intake_complete: bool
    remaining: Optional[float]
    share: Optional[float]
    within_target: Optional[float] = None
    to_consume: Optional[float] = None
    excess: Optional[float] = None
    consumed_share: Optional[float] = None
    consumed_complete: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "field": self.field,
            "target": self.target,
            "intake": self.intake,
            "intake_complete": self.intake_complete,
            "remaining": self.remaining,
            "share": self.share,
            "within_target": self.within_target,
            "to_consume": self.to_consume,
            "excess": self.excess,
            "consumed_share": self.consumed_share,
            "consumed_complete": self.consumed_complete,
        }


@dataclass(frozen=True)
class DayBalance:
    rows: tuple[BalanceRow, ...]
    tdee_kcal: Optional[float]
    energy_balance_kcal: Optional[float]  # ingestão − gasto do dia (negativo = déficit)
    limitations: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "rows": [linha.to_dict() for linha in self.rows],
            "tdee_kcal": self.tdee_kcal,
            "energy_balance_kcal": self.energy_balance_kcal,
            "limitations": list(self.limitations),
        }


def day_balance(target: Optional[MacroTargets], totals: Optional[NutritionTotals], tdee_kcal: Any = None) -> DayBalance:
    """Meta × ingestão do dia, por nutriente; só calcula o que tem meta E
    ingestão completa (incompleta é um mínimo: o "falta" seria falso)."""
    linhas: list[BalanceRow] = []
    for campo, campo_meta in BALANCE_FIELDS:
        meta = None if target is None else non_negative_number(getattr(target, campo_meta))
        ingestao = None if totals is None else totals.nutrients.get(campo)
        completa = totals is not None and totals.is_complete(campo)
        calculavel = meta is not None and completa and ingestao is not None
        # Dia com meta e SEM refeição: nada consumido, a meta inteira a consumir (as partes do gráfico).
        # Ingestão incompleta continua sem partes (seria um mínimo, nunca um total fechado).
        sem_refeicao = meta is not None and totals is None
        fracao = ingestao / meta if calculavel and meta > 0 else None  # type: ignore[operator]
        linhas.append(
            BalanceRow(
                field=campo,
                target=meta,
                intake=ingestao,
                intake_complete=completa,
                remaining=meta - ingestao if calculavel else None,  # type: ignore[operator]
                share=fracao,
                within_target=0.0 if sem_refeicao else (min(ingestao, meta) if calculavel else None),  # type: ignore[type-var]
                to_consume=meta if sem_refeicao else (max(meta - ingestao, 0.0) if calculavel else None),  # type: ignore[operator]
                excess=0.0 if sem_refeicao else (max(ingestao - meta, 0.0) if calculavel else None),  # type: ignore[operator]
                consumed_share=0.0 if sem_refeicao and meta > 0 else fracao,  # type: ignore[operator]
                consumed_complete=totals is None or completa,
            )
        )
    gasto = positive_number(tdee_kcal)
    energia_completa = totals is not None and totals.is_complete(ENERGY_FIELD)
    balanco = totals.nutrients.energy_kcal - gasto if gasto is not None and energia_completa else None  # type: ignore[union-attr, operator]
    limitacoes: list[str] = []
    if target is None:
        limitacoes.append(LIMIT_NO_DAY_TARGET)
    if totals is None:
        limitacoes.append(LIMIT_NO_INTAKE)
    else:
        limitacoes.extend(totals.limitations)
    return DayBalance(rows=tuple(linhas), tdee_kcal=gasto, energy_balance_kcal=balanco, limitations=tuple(limitacoes))


@dataclass(frozen=True)
class MealShareRow:
    """Um nutriente da prévia da refeição: `before` (outras refeições do dia), `meal`, `after` = soma, as frações da
    meta (`None` sem meta ou com meta 0) e o que resta / passou depois da refeição (`None` sem meta)."""

    field: str
    target: Optional[float]
    before: float
    meal: float
    after: float
    meal_share: Optional[float]
    after_share: Optional[float]
    remaining: Optional[float]
    excess: Optional[float]
    before_complete: bool
    meal_complete: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def meal_target_share(
    target: Optional[MacroTargets], others: Optional[NutritionTotals], meal: NutritionTotals
) -> tuple[MealShareRow, ...]:
    """Quanto a refeição consome da meta do dia. `target` é a meta que o Diário mostraria (já ajustada);
    `others` = totais das OUTRAS refeições do dia (`None` = nenhuma)."""
    linhas: list[MealShareRow] = []
    for campo, campo_meta in BALANCE_FIELDS:
        if campo == FIBER_FIELD:
            continue
        meta = None if target is None else non_negative_number(getattr(target, campo_meta))
        antes = 0.0 if others is None else (others.nutrients.get(campo) or 0.0)
        refeicao = meal.nutrients.get(campo) or 0.0
        depois = antes + refeicao
        linhas.append(
            MealShareRow(
                field=campo,
                target=meta,
                before=antes,
                meal=refeicao,
                after=depois,
                meal_share=refeicao / meta if meta else None,
                after_share=depois / meta if meta else None,
                remaining=None if meta is None else max(meta - depois, 0.0),
                excess=None if meta is None else max(depois - meta, 0.0),
                before_complete=others is None or others.is_complete(campo),
                meal_complete=meal.is_complete(campo),
            )
        )
    return tuple(linhas)


@dataclass(frozen=True)
class WeekReport:
    """Semana do diário: orçamento, banco e aderência, os dias registrados
    (total completo) e os dias com refeição de total incompleto."""

    days: tuple[date, ...]
    budget: WeeklyBudget
    bank: BankState
    adherence: Adherence
    logged_days: tuple[date, ...]
    incomplete_days: tuple[date, ...]
    limitations: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "days": [dia.isoformat() for dia in self.days],
            "budget": self.budget.to_dict(),
            "bank": self.bank.to_dict(),
            "adherence": self.adherence.to_dict(),
            "logged_days": [dia.isoformat() for dia in self.logged_days],
            "incomplete_days": [dia.isoformat() for dia in self.incomplete_days],
            "limitations": list(self.limitations),
        }


def week_report(
    days: Sequence[date],
    day_targets: Sequence[Optional[MacroTargets]],
    day_totals: Sequence[Optional[NutritionTotals]],
) -> WeekReport:
    """Orçamento, banco e aderência dos dias pedidos (a semana do diário)."""
    ingestoes = [intake_macros(total) for total in day_totals]
    registrados = tuple(dia for dia, ingestao in zip(days, ingestoes) if ingestao is not None)
    incompletos = tuple(
        dia for dia, total, ingestao in zip(days, day_totals, ingestoes) if total is not None and ingestao is None
    )
    orcamento = weekly_budget(day_targets)
    banco = bank_state(
        [None if meta is None else meta.kcal for meta in day_targets],
        [None if ingestao is None else ingestao.kcal for ingestao in ingestoes],
    )
    aderencia = weekly_adherence(day_targets, ingestoes)
    limitacoes: list[str] = []
    for codigo in (
        *orcamento.limitations,
        *banco.limitations,
        *banco.clamped_by,
        *aderencia.limitations,
        *((LIMIT_INCOMPLETE_INTAKE_DAYS,) if incompletos else ()),
    ):
        if codigo not in limitacoes:
            limitacoes.append(codigo)
    return WeekReport(
        days=tuple(days),
        budget=orcamento,
        bank=banco,
        adherence=aderencia,
        logged_days=registrados,
        incomplete_days=incompletos,
        limitations=tuple(limitacoes),
    )


# ---------------------------------------------------------------------------
# Progresso da semana corrente (#617): meta da semana × consumido até hoje
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DayProgress:
    local_date: date
    target_kcal: Optional[float]  # meta final do dia (futuro = prevista); sem meta calculável = `None`
    consumed_kcal: Optional[float]  # kcal de total completo até hoje; futuro ou incompleto = `None`
    is_future: bool
    intake_incomplete: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "local_date": self.local_date.isoformat(),
            "target_kcal": self.target_kcal,
            "consumed_kcal": self.consumed_kcal,
            "is_future": self.is_future,
            "intake_incomplete": self.intake_incomplete,
        }


@dataclass(frozen=True)
class WeekProgress:
    target_kcal: Optional[float]
    consumed_kcal: float
    remaining_kcal: Optional[float]  # meta − consumido; `None` com excedente ou sem meta
    excess_kcal: Optional[float]  # consumido − meta; `None` sem excedente ou sem meta
    consumed_share: Optional[float]  # consumido / meta (fração); `None` sem meta
    days: tuple[DayProgress, ...]
    limitations: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "target_kcal": self.target_kcal,
            "consumed_kcal": self.consumed_kcal,
            "remaining_kcal": self.remaining_kcal,
            "excess_kcal": self.excess_kcal,
            "consumed_share": self.consumed_share,
            "days": [dia.to_dict() for dia in self.days],
            "limitations": list(self.limitations),
        }


def week_progress(
    days: Sequence[date],
    day_targets: Sequence[Optional[MacroTargets]],
    day_totals: Sequence[Optional[NutritionTotals]],
    today: date,
) -> WeekProgress:
    """Meta da semana (Σ metas finais calculáveis, dias futuros com a prevista: o mesmo
    `weekly_budget`) × consumido até hoje (Σ kcal de total COMPLETO, `complete_energy_kcal`,
    a mesma do diário). Dia futuro só entra na meta; dia sem meta fica fora da meta
    (`no_day_target`); dia de total incompleto fica fora do consumido (`intake_incomplete_days`):
    o mínimo somado como total seria falso. Sem refeição = 0 consumido, sem limitação."""
    linhas: list[DayProgress] = []
    for dia, meta, total in zip(days, day_targets, day_totals):
        futuro = dia > today
        consumido = None if futuro else complete_energy_kcal(total)
        linhas.append(
            DayProgress(
                local_date=dia,
                target_kcal=float(meta.kcal) if meta is not None and meta.computable else None,  # type: ignore[arg-type]
                consumed_kcal=consumido,
                is_future=futuro,
                intake_incomplete=not futuro and total is not None and consumido is None,
            )
        )
    alvo = weekly_budget(day_targets).kcal
    consumido_semana = sum((linha.consumed_kcal for linha in linhas if linha.consumed_kcal is not None), 0.0)
    saldo = None if alvo is None else alvo - consumido_semana
    limitacoes: list[str] = []
    if any(linha.target_kcal is None for linha in linhas):
        limitacoes.append(LIMIT_NO_DAY_TARGET)
    if any(linha.intake_incomplete for linha in linhas):
        limitacoes.append(LIMIT_INCOMPLETE_INTAKE_DAYS)
    return WeekProgress(
        target_kcal=alvo,
        consumed_kcal=consumido_semana,
        remaining_kcal=saldo if saldo is not None and saldo >= 0 else None,
        excess_kcal=-saldo if saldo is not None and saldo < 0 else None,
        consumed_share=consumido_semana / alvo if alvo else None,
        days=tuple(linhas),
        limitations=tuple(limitacoes),
    )


# ---------------------------------------------------------------------------
# Mapa de calor do check-in (#669): fração da meta por dia e nutriente
# ---------------------------------------------------------------------------

BAND_ON_TARGET = "on_target"
BAND_NEAR = "near"
BAND_OFF = "off"
BANDS: Final[tuple[str, ...]] = (BAND_ON_TARGET, BAND_NEAR, BAND_OFF)
DIRECTION_BELOW = "below"
DIRECTION_ABOVE = "above"
CELL_LOGGED = "logged"
CELL_NO_MEAL = "no_meal"
CELL_INCOMPLETE = "incomplete"
CELL_NO_TARGET = "no_target"

# Só mínimo: passar da meta continua no alvo.
MINIMUM_ONLY_FIELDS: Final[tuple[str, ...]] = (PROTEIN_FIELD, FIBER_FIELD)


def band_limits(field: str) -> tuple[float, float]:
    """(limite do "no alvo", limite do "perto"): fração mínima da meta nos `MINIMUM_ONLY_FIELDS`, tolerância para
    os dois lados nos demais."""
    if field == ENERGY_FIELD:
        return ADHERENCE_KCAL_TOLERANCE_SHARE, MACRO_BAND_KCAL_NEAR_SHARE
    if field == PROTEIN_FIELD:
        return ADHERENCE_PROTEIN_MIN_SHARE, MACRO_BAND_MINIMUM_NEAR_SHARE
    if field == FIBER_FIELD:
        return MACRO_BAND_FIBER_ON_TARGET_SHARE, MACRO_BAND_MINIMUM_NEAR_SHARE
    if field in (CARB_FIELD, FAT_FIELD):
        return MACRO_BAND_CARB_FAT_ON_TARGET_SHARE, MACRO_BAND_CARB_FAT_NEAR_SHARE
    raise KeyError(field)


def _ate(valor: float, limite: float) -> bool:
    """`valor <= limite` em kcal/g. A diferença é arredondada a 6 casas porque o produto da fração pela meta traz
    ruído de ponto flutuante (ex.: 1,05 × meta) e o valor exatamente no limite cairia na faixa errada."""
    return round(valor - limite, 6) <= 0


def macro_band(field: str, intake: float, target: float) -> tuple[str, Optional[str]]:
    """(faixa, direção) da ingestão contra a meta (> 0) do nutriente; direção só fora do alvo."""
    no_alvo, perto = band_limits(field)
    if field in MINIMUM_ONLY_FIELDS:
        if _ate(no_alvo * target, intake):
            return BAND_ON_TARGET, None
        return (BAND_NEAR if _ate(perto * target, intake) else BAND_OFF), DIRECTION_BELOW
    desvio = abs(intake - target)
    if _ate(desvio, no_alvo * target):
        return BAND_ON_TARGET, None
    faixa = BAND_NEAR if _ate(desvio, perto * target) else BAND_OFF
    return faixa, DIRECTION_BELOW if intake < target else DIRECTION_ABOVE


def display_percent(share: float, direction: Optional[str], step: str = "1") -> float:
    """Percentual para exibir sem contradizer a faixa: no alvo (sem direção), arredondamento comum; fora, para LONGE
    da meta. O `round(…, 6)` tira o ruído do ponto flutuante. `step`: "1" (inteiro) ou "0.1"."""
    modo = {None: ROUND_HALF_UP, DIRECTION_BELOW: ROUND_FLOOR, DIRECTION_ABOVE: ROUND_CEILING}[direction]
    valor = Decimal(repr(round(share * 100, 6))).quantize(Decimal(step), rounding=modo)
    return int(valor) if step == "1" else float(valor)


@dataclass(frozen=True)
class HeatmapCell:
    field: str
    state: str
    target: Optional[float]
    intake: Optional[float] = None
    share: Optional[float] = None
    status: Optional[str] = None
    direction: Optional[str] = None
    percent: Optional[float] = None
    intake_complete: Optional[bool] = None  # falso: `intake` é um mínimo (só a fibra, #678); `None` sem valor

    def to_dict(self) -> dict[str, Any]:
        return {
            "field": self.field,
            "share": self.share,
            "percent": self.percent,
            "target": self.target,
            "intake": self.intake,
            "status": self.status,
            "direction": self.direction,
            "state": self.state,
            "intake_complete": self.intake_complete,
        }


@dataclass(frozen=True)
class HeatmapDay:
    local_date: date
    state: str
    cells: tuple[HeatmapCell, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "local_date": self.local_date.isoformat(),
            "state": self.state,
            "cells": [celula.to_dict() for celula in self.cells],
        }


def _heatmap_day(dia: date, target: Optional[MacroTargets], totals: Optional[NutritionTotals]) -> HeatmapDay:
    """Estado do dia pela regra da aderência. Num dia registrado, a fibra incompleta usa a soma conhecida (0 sem
    nenhuma informação) e marca a célula (#678)."""
    meta_do_dia = target if target is not None and target.computable else None
    if meta_do_dia is None:
        estado = CELL_NO_TARGET
    elif totals is None:
        estado = CELL_NO_MEAL
    elif intake_macros(totals) is None:
        estado = CELL_INCOMPLETE
    else:
        estado = CELL_LOGGED
    celulas: list[HeatmapCell] = []
    for linha in day_balance(meta_do_dia, totals).rows:
        meta = linha.target if linha.target is not None and linha.target > 0 else None
        if estado != CELL_LOGGED:
            celulas.append(HeatmapCell(linha.field, estado, meta))
        elif meta is None:
            celulas.append(HeatmapCell(linha.field, CELL_NO_TARGET, None))
        else:
            # Só a fibra chega incompleta: os outros quatro já são completos num dia registrado.
            ingestao = 0.0 if linha.intake is None else linha.intake
            fracao = ingestao / meta if linha.share is None else linha.share
            faixa, direcao = macro_band(linha.field, ingestao, meta)
            percentual = display_percent(fracao, direcao)
            celulas.append(
                HeatmapCell(
                    linha.field, CELL_LOGGED, meta, ingestao, fracao, faixa, direcao, percentual, linha.intake_complete
                )
            )
    return HeatmapDay(local_date=dia, state=estado, cells=tuple(celulas))


def _heatmap_summary(field: str, days: Sequence[HeatmapDay]) -> dict[str, Any]:
    """Média = Σ ingestão / Σ meta dos dias válidos do nutriente (como `weekly_adherence`), a faixa dela, os extremos,
    quantos dias entraram com valor mínimo e quantos ficaram fora por estado. `intake_complete` da média é `None`
    sem nenhum dia. No `max` só é verdadeiro sem nenhum dia incompleto (o real deles pode passar do maior); o `min`
    leva a marca do próprio dia, porque um menor completo é exato."""
    validas = [(dia.local_date, c) for dia in days for c in dia.cells if c.field == field and c.share is not None]
    incompletos = sum(not c.intake_complete for _, c in validas)
    media: dict[str, Any] = {"share": None, "percent": None, "status": None, "direction": None, "days": len(validas)}
    media["intake_complete"] = incompletos == 0 if validas else None
    estados = [c.state for dia in days for c in dia.cells if c.field == field]
    fora = [
        {"state": estado, "days": estados.count(estado)}
        for estado in (CELL_INCOMPLETE, CELL_NO_MEAL, CELL_NO_TARGET)
        if estado in estados
    ]
    if not validas:
        return {"field": field, "average": media, "min": None, "max": None, "incomplete_days": 0, "excluded": fora}
    ingestao = sum(c.intake for _, c in validas)  # type: ignore[misc]
    meta = sum(c.target for _, c in validas)  # type: ignore[misc]
    media["share"] = ingestao / meta
    media["status"], media["direction"] = macro_band(field, ingestao, meta)
    media["percent"] = display_percent(media["share"], media["direction"], "0.1")
    menor = min(validas, key=lambda par: par[1].share)  # type: ignore[arg-type, return-value]
    maior = max(validas, key=lambda par: par[1].share)  # type: ignore[arg-type, return-value]
    extremos = {
        chave: {
            "share": celula.share,
            "percent": celula.percent,
            "local_date": dia.isoformat(),
            "intake_complete": exato,
        }
        for chave, (dia, celula), exato in (
            ("min", menor, menor[1].intake_complete),
            ("max", maior, incompletos == 0),
        )
    }
    return {"field": field, "average": media, **extremos, "incomplete_days": incompletos, "excluded": fora}


def macro_heatmap(
    days: Sequence[date],
    day_targets: Sequence[Optional[MacroTargets]],
    day_totals: Sequence[Optional[NutritionTotals]],
) -> Optional[dict[str, Any]]:
    """O mapa de calor dos dias pedidos (só códigos; os textos são de `labels`). `None` sem nenhum dia com meta nem
    com refeição."""
    if not any(t is not None and t.computable for t in day_targets) and all(t is None for t in day_totals):
        return None
    dias = [_heatmap_day(*item) for item in zip(days, day_targets, day_totals)]
    return {
        "date_from": days[0].isoformat(),
        "date_to": days[-1].isoformat(),
        "nutrients": [_heatmap_summary(campo, dias) for campo, _ in BALANCE_FIELDS],
        "days": [dia.to_dict() for dia in dias],
    }
