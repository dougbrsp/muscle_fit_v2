"""Estratégias (cutting / bulking / manutenção): faixas, defaults e alvo calórico.

Dono único (mapa `docs/motores/FONTES_DA_VERDADE.md` §3.7; guarda
`api/tests/unit/test_guarda_fontes_da_verdade.py`, padrão `faixa_proteina`).
Plano: `docs/nutricao/PLANO_NUTRICAO_2026-10-14.md` §3.3 e §7.

| Estratégia | Balanço | Ritmo | Proteína | Gordura | Fontes |
|---|---|---|---|---|---|
| Cutting | déficit p/ 0,5–1 % PC/sem (padrão 0,7), ≤ 25% do TDEE, ingestão ≥ 1,0 × TMB | ↓ | 2,3–3,1 g/kg MLG (padrão 2,6) | 15–30% kcal (padrão 25%) | Helms 2014; Garthe 2011 |
| Bulking | +10–20% (avançado +5–10%) | ↑ 0,25–0,5 % PC/sem | 1,6–2,2 g/kg PC (padrão 2,0) | 0,5–1,5 g/kg (20–35%) | Iraki 2019; Morton 2018 |
| Maintenance | 0 (±5%) | 0 | 1,6–2,2 g/kg PC | 20–35% | ISSN 2017 |

Defaults sem valor explícito no plano (documentados aqui, editáveis pelo
admin/PT no plano do aluno): superávit do bulking no PISO da faixa (10%;
avançado 5%) — Iraki 2019 e Slater 2019 defendem superávit pequeno; gordura do
bulking e da manutenção em 25% das kcal (dentro de 20–35%); carbo mínimo do
bulking no piso da faixa 3–5 g/kg (3,0).

Clamps do cutting (decisão D-B): déficit ≤ `CUT_MAX_DEFICIT_SHARE` do TDEE e
ingestão ≥ `CUT_MIN_INTAKE_BMR_MULTIPLE` × TMB; cada um registrado em
`KcalTarget.clamped_by`. O ritmo pedido vira kcal/dia pela densidade energética
de Hall/Forbes (`energy_density`), que exige a massa gorda: sem ela o alvo do
cutting é não calculável (None + limitação), nunca um "7.700 fixo".

Modo percentual (#372, opcional e ortogonal): com `StrategyParams.balance_share` (fração; 0,10 = 10%) a meta é
`gasto do dia × (1 − fração)` no cutting e `gasto do dia × (1 + fração)` no bulking (`_balance_target`), sobre o
gasto do DIA do modo de gasto do plano, sem TMB nem média. O teto do déficit é `CUT_MAX_DEFICIT_SHARE` e o do
superávit `BALANCE_SURPLUS_MAX_SHARE` (acima deles a fração para no teto, em `clamped_by`); os pisos de TMB e do
bloqueio de energia (`_intake_floors`) vencem a conta. Na estratégia de manutenção o percentual vale 0
(`LIMIT_BALANCE_SHARE_IGNORED_MAINTENANCE`); na pausa/refeed (`as_maintenance`) também. Com o modo ligado,
`weekly_rate_share` e `surplus_share` não participam da meta.

Módulo PURO: sem banco, sem FastAPI, sem I/O.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from typing import Any, Final, Optional

from .anthropometrics import positive_number
from .energy_density import daily_kcal_for_weekly_rate, weekly_kg_for_daily_kcal


class Strategy(str, Enum):
    CUTTING = "cutting"
    BULKING = "bulking"
    MAINTENANCE = "maintenance"


class ProteinBasis(str, Enum):
    """Base da proteína em g/kg. Desde nutrition-v4 TODAS as estratégias usam `BODY_WEIGHT`; `FAT_FREE_MASS` é mantido
    só para ler/rotular metas antigas gravadas com `protein_basis: fat_free_mass` e para o ramo legado de `manual_targets`."""

    FAT_FREE_MASS = "fat_free_mass"
    BODY_WEIGHT = "body_weight"


class MacroPriority(str, Enum):
    """Prioridade de macros (N1, 2026-11-02): como o motor reparte as kcal que
    sobram depois da proteína. O padrão (`BALANCED`) é o comportamento anterior
    ao N1, inalterado. Os presets vivem em `macros.macro_split_for_priority`."""

    BALANCED = "balanced"
    FIXED_PROTEIN = "fixed_protein"  # proteína fixa; gordura pela fração configurada (igual a BALANCED); carboidrato com o resto
    HIGH_CARB = "high_carb"  # mais carboidrato, gordura no piso da faixa da estratégia
    HIGH_FAT = "high_fat"  # mais gordura (teto da faixa), menos carboidrato


DEFAULT_MACRO_PRIORITY: Final[MacroPriority] = MacroPriority.BALANCED


# --- Cutting (Helms 2014; Garthe 2011) ---------------------------------------
CUT_WEEKLY_RATE_SHARE_RANGE: Final[tuple[float, float]] = (0.005, 0.010)  # % do PC por semana
CUT_WEEKLY_RATE_SHARE_DEFAULT: Final[float] = 0.007
# Faixa de ACOMPANHAMENTO da perda no cutting em modo percentual (#385 §6, desenho: 0,25–0,5 % do peso por semana). Não é
# parâmetro energético (o percentual é): só julga o ritmo real na revisão semanal do plano adaptativo (`weekly_checkin`).
CUT_TRACKING_WEEKLY_RATE_SHARE_RANGE: Final[tuple[float, float]] = (0.0025, 0.005)
# Teto ÚNICO do déficit, fração do gasto (issue #385 §8 + decisão do usuário 30/11; antes 0,25): vale na meta-base (clamp
# `max_deficit_share`), na meta FINAL de todo dia de toda estratégia (`daily_kcal_limits`), no percentual, na revisão
# semanal e na projeção de ritmo. Plano salvo acima disso continua calculando, no teto.
CUT_MAX_DEFICIT_SHARE: Final[float] = 0.20
CUT_MIN_INTAKE_BMR_MULTIPLE: Final[float] = 1.0
# Proteína no corte: g/kg de PESO CORPORAL TOTAL (decisão do usuário, 2026-11-08; antes era g/kg de massa livre de gordura,
# 2,3 a 3,1). Faixa de peso total em déficit (Phillips & Van Loon 2011; Helms 2014: 1,8 a 2,7 g/kg). Padrão 2,6 mantido.
CUT_PROTEIN_G_PER_KG_RANGE: Final[tuple[float, float]] = (1.8, 2.7)
CUT_PROTEIN_G_PER_KG_DEFAULT: Final[float] = 2.6
CUT_FAT_KCAL_SHARE_RANGE: Final[tuple[float, float]] = (0.15, 0.30)
CUT_FAT_KCAL_SHARE_DEFAULT: Final[float] = 0.25

# --- Bulking (Iraki 2019; Morton 2018; Slater 2019) --------------------------
BULK_SURPLUS_SHARE_RANGE: Final[tuple[float, float]] = (0.10, 0.20)
BULK_SURPLUS_SHARE_DEFAULT: Final[float] = 0.10
BULK_SURPLUS_SHARE_RANGE_ADVANCED: Final[tuple[float, float]] = (0.05, 0.10)
BULK_SURPLUS_SHARE_DEFAULT_ADVANCED: Final[float] = 0.05
# Faixa do ritmo de ganho TEÓRICO que o superávit do plano implica (superávit × TDEE na densidade energética da variação de
# peso, `energy_density`), usada no aviso `projection_rate_outside_range`. DEFAULTS DE DESENHO (N2, rodada 4), não faixa de
# literatura: o piso de 0,25 %/semana é o da faixa anterior (Iraki 2019, citado de memória); o teto e a faixa avançada vêm
# da grade realista do mapa §81 (peso 55–110 kg, TDEE 1.800–3.500 kcal, %G 8–30), de modo que os defaults de superávit (10 %
# e, avançado, 5 %) não saiam da faixa no caso típico (TDEE de 30 a 40 kcal/kg e %G de 10 a 25). O ganho OBSERVADO costuma ser
# menor que o teórico; a faixa ainda depende do indivíduo fora desse caso típico (a razão TDEE/peso varia quase 4 vezes).
BULK_WEEKLY_RATE_SHARE_RANGE: Final[tuple[float, float]] = (0.0025, 0.0065)
BULK_WEEKLY_RATE_SHARE_RANGE_ADVANCED: Final[tuple[float, float]] = (0.0012, 0.0035)
# Ritmo usado na projeção quando o superávit não pode ser convertido (sem TDEE, peso ou massa gorda): 0,25 %/semana, o
# valor que o N1 gravou (antes, o piso da faixa). Literal próprio para a faixa poder mudar sem mexer em projeção existente.
BULK_WEEKLY_RATE_SHARE_PROJECTION_DEFAULT: Final[float] = 0.0025
BULK_PROTEIN_G_PER_KG_RANGE: Final[tuple[float, float]] = (1.6, 2.2)
BULK_PROTEIN_G_PER_KG_DEFAULT: Final[float] = 2.0
BULK_FAT_G_PER_KG_RANGE: Final[tuple[float, float]] = (0.5, 1.5)
BULK_FAT_KCAL_SHARE_RANGE: Final[tuple[float, float]] = (0.20, 0.35)
BULK_FAT_KCAL_SHARE_DEFAULT: Final[float] = 0.25
BULK_CARB_MIN_G_PER_KG_RANGE: Final[tuple[float, float]] = (3.0, 5.0)
BULK_CARB_MIN_G_PER_KG: Final[float] = 3.0

# --- Manutenção (ISSN 2017) --------------------------------------------------
MAINT_TOLERANCE_SHARE: Final[float] = 0.05
MAINT_PROTEIN_G_PER_KG_RANGE: Final[tuple[float, float]] = (1.6, 2.2)
MAINT_PROTEIN_G_PER_KG_DEFAULT: Final[float] = 2.0
MAINT_FAT_KCAL_SHARE_RANGE: Final[tuple[float, float]] = (0.20, 0.35)
MAINT_FAT_KCAL_SHARE_DEFAULT: Final[float] = 0.25
# Ajuste de kcal/dia da manutenção (N7, §83): a manutenção não tinha parâmetro de balanço; o check-in semanal o move
# quando o peso sai da banda. DEFAULT DE DESENHO (sem fonte): ±500 kcal/dia é o teto que mantém a manutenção uma
# manutenção (o cutting/bulking assumem ±5% a ±25% do gasto). 0 = o plano de sempre.
MAINT_KCAL_ADJUST_RANGE: Final[tuple[int, int]] = (-500, 500)
MAINT_KCAL_ADJUST_DEFAULT: Final[int] = 0

# Modo percentual (#372): teto do superávit = teto da faixa do bulking (o do déficit é `CUT_MAX_DEFICIT_SHARE`).
BALANCE_SURPLUS_MAX_SHARE: Final[float] = BULK_SURPLUS_SHARE_RANGE[1]
# Tolerância relativa da comparação com os tetos diários: meta exatamente no teto não gera aviso por 1 ulp.
DAILY_CAP_REL_TOL: Final[float] = 1e-9
# Meta FINAL do dia elevada ao teto do déficit (`macros.apply_daily_kcal_limits`).
LIMIT_DAILY_DEFICIT_CAPPED = "daily_deficit_capped"

# Códigos de clamp e de limitação (estáveis).
CLAMP_MAX_DEFICIT_SHARE = "max_deficit_share"
CLAMP_MAX_SURPLUS_SHARE = "max_surplus_share"
CLAMP_MIN_INTAKE_BMR_MULTIPLE = "min_intake_bmr_multiple"
CLAMP_MIN_KCAL_BLOCK = "min_kcal_block"
LIMIT_MISSING_TDEE = "missing_tdee"
LIMIT_MISSING_BMR_FOR_FLOOR = "missing_bmr_for_floor"
LIMIT_MISSING_WEIGHT = "missing_weight"
LIMIT_MISSING_FAT_MASS = "missing_fat_mass"
LIMIT_PARAM_OUT_OF_RANGE = "param_out_of_range"
LIMIT_BALANCE_SHARE_IGNORED_MAINTENANCE = "balance_share_ignored_maintenance"


def protein_range_for(strategy: Strategy) -> tuple[float, float]:
    if strategy == Strategy.CUTTING:
        return CUT_PROTEIN_G_PER_KG_RANGE
    if strategy == Strategy.BULKING:
        return BULK_PROTEIN_G_PER_KG_RANGE
    return MAINT_PROTEIN_G_PER_KG_RANGE


def fat_share_range_for(strategy: Strategy) -> tuple[float, float]:
    if strategy == Strategy.CUTTING:
        return CUT_FAT_KCAL_SHARE_RANGE
    if strategy == Strategy.BULKING:
        return BULK_FAT_KCAL_SHARE_RANGE
    return MAINT_FAT_KCAL_SHARE_RANGE


def weekly_rate_share_range_for(strategy: Strategy, advanced: bool = False) -> Optional[tuple[float, float]]:
    """Faixa do ritmo semanal (fração do peso): perda no cutting, ganho no bulking (a do nível avançado, com
    superávit menor, é mais baixa); manutenção não tem."""
    if strategy == Strategy.CUTTING:
        return CUT_WEEKLY_RATE_SHARE_RANGE
    if strategy == Strategy.BULKING:
        return BULK_WEEKLY_RATE_SHARE_RANGE_ADVANCED if advanced else BULK_WEEKLY_RATE_SHARE_RANGE
    return None


def balance_share_max_for(strategy: Strategy) -> Optional[float]:
    """Teto da fração do modo percentual: déficit no cutting, superávit no bulking; manutenção não tem (vale 0)."""
    if strategy == Strategy.CUTTING:
        return CUT_MAX_DEFICIT_SHARE
    if strategy == Strategy.BULKING:
        return BALANCE_SURPLUS_MAX_SHARE
    return None


def _balance_share_applied(params: "StrategyParams") -> tuple[float, tuple[str, ...]]:
    """Fração aplicada do modo percentual (negativa vira 0; acima do teto, o teto) e o clamp, se houve."""
    teto = balance_share_max_for(params.strategy) or 0.0
    fracao = max(float(params.balance_share or 0.0), 0.0)
    if fracao > teto:
        clamp = CLAMP_MAX_DEFICIT_SHARE if params.strategy == Strategy.CUTTING else CLAMP_MAX_SURPLUS_SHARE
        return teto, (clamp,)
    return fracao, ()


def weekly_rate_share_for(
    params: "StrategyParams", tdee_kcal: Any = None, weight_kg: Any = None, fat_mass_kg: Any = None
) -> Optional[float]:
    """Ritmo semanal (fração do peso) da estratégia para projetar o alvo:
    cutting = o do plano ou o default; bulking = o implicado pelo superávit do plano
    (`surplus_share` × TDEE, na densidade energética da massa gorda atual) quando há
    TDEE, peso e massa gorda; senão `BULK_WEEKLY_RATE_SHARE_PROJECTION_DEFAULT` (0,25%/semana, literal próprio);
    manutenção = None. Modo percentual (#372): o ritmo do saldo `fração × gasto` na mesma densidade energética
    (None sem gasto, peso ou massa gorda; os pisos de TMB não entram aqui)."""
    if params.balance_share is not None and params.strategy != Strategy.MAINTENANCE:
        tdee, peso = positive_number(tdee_kcal), positive_number(weight_kg)
        if tdee is None or peso is None:
            return None
        kg_semana = weekly_kg_for_daily_kcal(_balance_share_applied(params)[0] * tdee, fat_mass_kg)
        return kg_semana / peso if kg_semana is not None and kg_semana > 0 else None
    if params.strategy == Strategy.CUTTING:
        ritmo = params.weekly_rate_share if params.weekly_rate_share is not None else CUT_WEEKLY_RATE_SHARE_DEFAULT
        tdee, peso = positive_number(tdee_kcal), positive_number(weight_kg)
        teto_kg = weekly_kg_for_daily_kcal(CUT_MAX_DEFICIT_SHARE * tdee, fat_mass_kg) if tdee and peso else None
        return min(ritmo, teto_kg / peso) if teto_kg and peso else ritmo  # o mesmo teto do clamp da meta-base
    if params.strategy == Strategy.BULKING:
        tdee, peso = positive_number(tdee_kcal), positive_number(weight_kg)
        if params.surplus_share is not None and tdee is not None and peso is not None:
            kg_semana = weekly_kg_for_daily_kcal(params.surplus_share * tdee, fat_mass_kg)
            if kg_semana is not None and kg_semana > 0:
                return kg_semana / peso
        return BULK_WEEKLY_RATE_SHARE_PROJECTION_DEFAULT
    return None


def surplus_range_for(advanced: bool) -> tuple[float, float]:
    return BULK_SURPLUS_SHARE_RANGE_ADVANCED if advanced else BULK_SURPLUS_SHARE_RANGE


def _within(value: Optional[float], bounds: tuple[float, float]) -> bool:
    return value is not None and bounds[0] <= value <= bounds[1]


@dataclass(frozen=True)
class StrategyParams:
    """Parâmetros do plano de um aluno (defaults por estratégia, editáveis).

    `balance_share` e `fat_g_per_kg` (#372): `None` = desligado (planos existentes, dicionário e hash idênticos)."""

    strategy: Strategy
    protein_g_per_kg: float
    protein_basis: ProteinBasis
    fat_kcal_share: float
    advanced: bool = False
    weekly_rate_share: Optional[float] = None  # cutting: % do PC a perder por semana
    surplus_share: Optional[float] = None  # bulking: % do TDEE acima da manutenção
    carb_min_g_per_kg: Optional[float] = None  # bulking: piso de carbo
    maintenance_kcal_adjust: int = MAINT_KCAL_ADJUST_DEFAULT  # manutenção: kcal/dia somadas ao gasto (N7)
    balance_share: Optional[float] = None  # modo percentual: fração do gasto do dia (déficit no cutting, superávit no bulking)
    fat_g_per_kg: Optional[float] = None  # gordura em g/kg de peso; ligado, a fração de gordura não participa (`macros`)

    @classmethod
    def defaults_for(cls, strategy: Strategy, advanced: bool = False) -> "StrategyParams":
        if strategy == Strategy.CUTTING:
            return cls(
                strategy=strategy,
                protein_g_per_kg=CUT_PROTEIN_G_PER_KG_DEFAULT,
                protein_basis=ProteinBasis.BODY_WEIGHT,
                fat_kcal_share=CUT_FAT_KCAL_SHARE_DEFAULT,
                advanced=advanced,
                weekly_rate_share=CUT_WEEKLY_RATE_SHARE_DEFAULT,
            )
        if strategy == Strategy.BULKING:
            return cls(
                strategy=strategy,
                protein_g_per_kg=BULK_PROTEIN_G_PER_KG_DEFAULT,
                protein_basis=ProteinBasis.BODY_WEIGHT,
                fat_kcal_share=BULK_FAT_KCAL_SHARE_DEFAULT,
                advanced=advanced,
                surplus_share=BULK_SURPLUS_SHARE_DEFAULT_ADVANCED if advanced else BULK_SURPLUS_SHARE_DEFAULT,
                carb_min_g_per_kg=BULK_CARB_MIN_G_PER_KG,
            )
        return cls(
            strategy=strategy,
            protein_g_per_kg=MAINT_PROTEIN_G_PER_KG_DEFAULT,
            protein_basis=ProteinBasis.BODY_WEIGHT,
            fat_kcal_share=MAINT_FAT_KCAL_SHARE_DEFAULT,
            advanced=advanced,
        )

    def as_maintenance(self) -> "StrategyParams":
        """Mesma proteína/gordura, balanço zero (pausa de dieta, refeed)."""
        return replace(
            self, strategy=Strategy.MAINTENANCE, weekly_rate_share=None, surplus_share=None, maintenance_kcal_adjust=0,
            balance_share=None,
        )

    def out_of_range(self) -> tuple[str, ...]:
        """Códigos dos parâmetros fora da faixa da fonte (aviso, não bloqueio)."""
        avisos: list[str] = []
        if not _within(self.protein_g_per_kg, protein_range_for(self.strategy)):
            avisos.append(f"{LIMIT_PARAM_OUT_OF_RANGE}:protein_g_per_kg")
        if self.fat_g_per_kg is None and not _within(self.fat_kcal_share, fat_share_range_for(self.strategy)):
            avisos.append(f"{LIMIT_PARAM_OUT_OF_RANGE}:fat_kcal_share")
        if (
            self.fat_g_per_kg is not None
            and self.strategy == Strategy.BULKING
            and not _within(self.fat_g_per_kg, BULK_FAT_G_PER_KG_RANGE)
        ):
            avisos.append(f"{LIMIT_PARAM_OUT_OF_RANGE}:fat_g_per_kg")
        teto_balanco = balance_share_max_for(self.strategy)
        if self.balance_share is not None and teto_balanco is not None:
            if not 0.0 < self.balance_share <= teto_balanco:
                avisos.append(f"{LIMIT_PARAM_OUT_OF_RANGE}:balance_share")
            return tuple(avisos)  # modo percentual: ritmo, superávit e carbo mínimo não participam
        if self.strategy == Strategy.CUTTING and not _within(self.weekly_rate_share, CUT_WEEKLY_RATE_SHARE_RANGE):
            avisos.append(f"{LIMIT_PARAM_OUT_OF_RANGE}:weekly_rate_share")
        if self.strategy == Strategy.MAINTENANCE and not _within(self.maintenance_kcal_adjust, MAINT_KCAL_ADJUST_RANGE):
            avisos.append(f"{LIMIT_PARAM_OUT_OF_RANGE}:maintenance_kcal_adjust")
        if self.strategy == Strategy.BULKING:
            if not _within(self.surplus_share, surplus_range_for(self.advanced)):
                avisos.append(f"{LIMIT_PARAM_OUT_OF_RANGE}:surplus_share")
            if self.fat_g_per_kg is None and self.carb_min_g_per_kg is not None and not _within(self.carb_min_g_per_kg, BULK_CARB_MIN_G_PER_KG_RANGE):
                avisos.append(f"{LIMIT_PARAM_OUT_OF_RANGE}:carb_min_g_per_kg")
        return tuple(avisos)

    def to_dict(self) -> dict[str, Any]:
        dados: dict[str, Any] = {
            "strategy": self.strategy.value,
            "protein_g_per_kg": self.protein_g_per_kg,
            "protein_basis": self.protein_basis.value,
            "fat_kcal_share": self.fat_kcal_share,
            "advanced": self.advanced,
            "weekly_rate_share": self.weekly_rate_share,
            "surplus_share": self.surplus_share,
            "carb_min_g_per_kg": self.carb_min_g_per_kg,
        }
        if self.maintenance_kcal_adjust != MAINT_KCAL_ADJUST_DEFAULT:  # plano antigo: dicionário idêntico
            dados["maintenance_kcal_adjust"] = self.maintenance_kcal_adjust
        if self.balance_share is not None:  # modo percentual (#372): só com ele ligado
            dados["balance_share"] = self.balance_share
        if self.fat_g_per_kg is not None:
            dados["fat_g_per_kg"] = self.fat_g_per_kg
        return dados


@dataclass(frozen=True)
class KcalTarget:
    """Alvo calórico do dia: kcal (None = não calculável), diferença para o
    TDEE (negativa = déficit), ritmo semanal implicado (% do PC, positivo =
    perda; só no cutting) e os clamps aplicados. `rate_applied` negativo
    significa superávit (dia acima do gasto, #623)."""

    kcal: Optional[float]
    delta_kcal: Optional[float]
    rate_applied: Optional[float]
    clamped_by: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "kcal": self.kcal,
            "delta_kcal": self.delta_kcal,
            "rate_applied": self.rate_applied,
            "clamped_by": list(self.clamped_by),
            "limitations": list(self.limitations),
        }


def _cutting_target(
    params: StrategyParams, tdee_kcal: float, bmr_kcal: Optional[float], weight_kg: Any, fat_mass_kg: Any
) -> KcalTarget:
    peso = positive_number(weight_kg)
    limitacoes: list[str] = []
    if peso is None:
        limitacoes.append(LIMIT_MISSING_WEIGHT)
    ritmo = params.weekly_rate_share if params.weekly_rate_share is not None else CUT_WEEKLY_RATE_SHARE_DEFAULT
    deficit = daily_kcal_for_weekly_rate(peso * ritmo, fat_mass_kg) if peso is not None else None
    if deficit is None and peso is not None:
        limitacoes.append(LIMIT_MISSING_FAT_MASS)
    if deficit is None:
        return KcalTarget(kcal=None, delta_kcal=None, rate_applied=None, limitations=tuple(limitacoes))

    clamps: list[str] = []
    teto_deficit = CUT_MAX_DEFICIT_SHARE * tdee_kcal
    if deficit > teto_deficit:
        deficit = teto_deficit
        clamps.append(CLAMP_MAX_DEFICIT_SHARE)
    ingestao = tdee_kcal - deficit
    if bmr_kcal is None:
        limitacoes.append(LIMIT_MISSING_BMR_FOR_FLOOR)
    else:
        piso = CUT_MIN_INTAKE_BMR_MULTIPLE * bmr_kcal
        if ingestao < piso:
            ingestao = piso
            clamps.append(CLAMP_MIN_INTAKE_BMR_MULTIPLE)
    delta = ingestao - tdee_kcal
    kg_semana = weekly_kg_for_daily_kcal(-delta, fat_mass_kg)
    ritmo_aplicado = kg_semana / peso if kg_semana is not None and peso else None
    return KcalTarget(
        kcal=ingestao,
        delta_kcal=delta,
        rate_applied=ritmo_aplicado,
        clamped_by=tuple(clamps),
        limitations=tuple(limitacoes),
    )


def _balance_target(
    params: StrategyParams, tdee_kcal: float, bmr_kcal: Optional[float], weight_kg: Any, fat_mass_kg: Any
) -> KcalTarget:
    """Modo percentual (#372): `gasto × (1 − fração)` no cutting, `gasto × (1 + fração)` no bulking; fração no teto da
    estratégia e os pisos de `_intake_floors` vencendo, cada um em `clamped_by`. Precisão completa (sem arredondar)."""
    fracao, clamps = _balance_share_applied(params)
    sinal = -1.0 if params.strategy == Strategy.CUTTING else 1.0
    ingestao, pisos, limitacoes = _intake_floors(tdee_kcal * (1.0 + sinal * fracao), tdee_kcal, bmr_kcal)
    delta = ingestao - tdee_kcal
    ritmo_aplicado = None
    peso = positive_number(weight_kg)
    if params.strategy == Strategy.CUTTING and peso is not None:  # como o cutting por ritmo: só no déficit
        kg_semana = weekly_kg_for_daily_kcal(-delta, fat_mass_kg)
        ritmo_aplicado = kg_semana / peso if kg_semana is not None else None
    return KcalTarget(
        kcal=ingestao, delta_kcal=delta, rate_applied=ritmo_aplicado, clamped_by=clamps + pisos, limitations=limitacoes
    )


def kcal_target(
    params: StrategyParams,
    tdee_kcal: Any,
    bmr_kcal: Any = None,
    weight_kg: Any = None,
    fat_mass_kg: Any = None,
) -> KcalTarget:
    """Alvo calórico do dia pela estratégia. Sem TDEE -> None."""
    tdee = positive_number(tdee_kcal)
    if tdee is None:
        return KcalTarget(kcal=None, delta_kcal=None, rate_applied=None, limitations=(LIMIT_MISSING_TDEE,))
    if params.balance_share is not None:
        if params.strategy != Strategy.MAINTENANCE:
            return _balance_target(params, tdee, positive_number(bmr_kcal), weight_kg, fat_mass_kg)
        alvo = kcal_target(replace(params, balance_share=None), tdee, bmr_kcal, weight_kg, fat_mass_kg)  # percentual = 0
        return replace(alvo, limitations=(*alvo.limitations, LIMIT_BALANCE_SHARE_IGNORED_MAINTENANCE))
    if params.strategy == Strategy.CUTTING:
        return _cutting_target(params, tdee, positive_number(bmr_kcal), weight_kg, fat_mass_kg)
    if params.strategy == Strategy.BULKING:
        superavit = params.surplus_share
        if superavit is None:
            superavit = BULK_SURPLUS_SHARE_DEFAULT_ADVANCED if params.advanced else BULK_SURPLUS_SHARE_DEFAULT
        clamps = ()
        if superavit > BALANCE_SURPLUS_MAX_SHARE:  # teto diário do superávit (#385 §8): o da faixa do bulking
            superavit, clamps = BALANCE_SURPLUS_MAX_SHARE, (CLAMP_MAX_SURPLUS_SHARE,)
        delta = superavit * tdee
        return KcalTarget(kcal=tdee + delta, delta_kcal=delta, rate_applied=None, clamped_by=clamps)
    ajuste = float(params.maintenance_kcal_adjust)
    bmr = positive_number(bmr_kcal)
    # Piso de TMB também com gasto estimado menor que a TMB (adaptativo): a ingestão não desce do piso do cutting.
    if ajuste >= 0 and (bmr is None or tdee + ajuste >= CUT_MIN_INTAKE_BMR_MULTIPLE * bmr):  # o resultado de sempre, bit a bit
        return KcalTarget(kcal=tdee + ajuste, delta_kcal=ajuste, rate_applied=None)
    return _maintenance_with_cut(tdee, ajuste, bmr)


def _maintenance_with_cut(tdee: float, ajuste: float, bmr_kcal: Optional[float]) -> KcalTarget:
    """Manutenção com ajuste NEGATIVO: a meta não desce abaixo de `CUT_MIN_INTAKE_BMR_MULTIPLE` × TMB nem do bloqueio de
    energia (`manual_targets.KCAL_BLOCK_MIN`); o piso de TMB vale mesmo que o gasto estimado seja menor (L54). O limite aplicado fica em
    `clamped_by`, como no cutting."""
    ingestao, clamps, limitacoes = _intake_floors(tdee + ajuste, tdee, bmr_kcal)
    return KcalTarget(kcal=ingestao, delta_kcal=ingestao - tdee, rate_applied=None, clamped_by=clamps, limitations=limitacoes)


def daily_kcal_limits(strategy: Strategy, tdee_kcal: Any) -> tuple[Optional[float], Optional[float]]:
    """(mínimo, máximo) de kcal FINAL do dia (#385 §8): mínimo = gasto × (1 − `CUT_MAX_DEFICIT_SHARE`) em TODA estratégia
    (manutenção com ajuste negativo, refeed e pausa incluídos: nenhum dia passa do déficit); máximo = gasto × (1 +
    `BALANCE_SURPLUS_MAX_SHARE`) só no bulking. Sem gasto = (None, None)."""
    tdee = positive_number(tdee_kcal)
    if tdee is None:
        return None, None
    maximo = tdee * (1.0 + BALANCE_SURPLUS_MAX_SHARE) if strategy == Strategy.BULKING else None
    return tdee * (1.0 - CUT_MAX_DEFICIT_SHARE), maximo


def cutting_safety_floor_kcal(strategy: Strategy, bmr_kcal: Any) -> Optional[float]:
    """Piso de segurança do cutting: `CUT_MIN_INTAKE_BMR_MULTIPLE` × TMB (None fora do cutting ou sem TMB)."""
    tmb = positive_number(bmr_kcal)
    return CUT_MIN_INTAKE_BMR_MULTIPLE * tmb if strategy == Strategy.CUTTING and tmb is not None else None


def below_daily_min(kcal: float, minimo: Optional[float]) -> bool:
    return minimo is not None and kcal < minimo * (1.0 - DAILY_CAP_REL_TOL)


def above_daily_max(kcal: float, maximo: Optional[float]) -> bool:
    return maximo is not None and kcal > maximo * (1.0 + DAILY_CAP_REL_TOL)


def _intake_floors(
    ingestao: float, tdee: float, bmr_kcal: Optional[float]
) -> tuple[float, tuple[str, ...], tuple[str, ...]]:
    """Pisos da ingestão (manutenção com corte e modo percentual): `CUT_MIN_INTAKE_BMR_MULTIPLE` × TMB (mesmo acima do
    gasto, L54) e o bloqueio de energia `min(manual_targets.KCAL_BLOCK_MIN, gasto)`. Devolve ingestão, clamps e limitações."""
    from .manual_targets import KCAL_BLOCK_MIN  # import local: `manual_targets` já importa este módulo

    clamps: list[str] = []
    limitacoes: list[str] = []
    if bmr_kcal is None:
        limitacoes.append(LIMIT_MISSING_BMR_FOR_FLOOR)
    else:
        piso_tmb = CUT_MIN_INTAKE_BMR_MULTIPLE * bmr_kcal  # vale mesmo acima do gasto (L54, igual ao cutting)
        if ingestao < piso_tmb:
            ingestao = piso_tmb
            clamps.append(CLAMP_MIN_INTAKE_BMR_MULTIPLE)
    piso_bloqueio = min(KCAL_BLOCK_MIN, tdee)
    if ingestao < piso_bloqueio:
        ingestao = piso_bloqueio
        clamps.append(CLAMP_MIN_KCAL_BLOCK)
    return ingestao, tuple(clamps), tuple(limitacoes)


def maintenance_band(tdee_kcal: Any) -> Optional[tuple[float, float]]:
    """Faixa de manutenção (±`MAINT_TOLERANCE_SHARE`) em torno do TDEE."""
    tdee = positive_number(tdee_kcal)
    if tdee is None:
        return None
    return (tdee * (1.0 - MAINT_TOLERANCE_SHARE), tdee * (1.0 + MAINT_TOLERANCE_SHARE))
