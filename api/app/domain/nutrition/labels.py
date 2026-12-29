"""Rótulos pt-BR dos códigos do motor de nutrição e vocabulário do rótulo
nutricional (RDC 429/2020 + IN 75/2020).

Dono único (mapa `docs/motores/FONTES_DA_VERDADE.md` §3.7; guarda
`api/tests/unit/test_guarda_fontes_da_verdade.py`, padrão `rotulo_estrategia`).
Plano: `docs/nutricao/PLANO_NUTRICAO_2026-10-14.md` §4 e §7.

Telas, prompts e relatórios NÃO escrevem estes textos à mão: o FE lê o bloco
`nutrition` de `motor-constants.generated.json` (gerado por
`export_for_frontend()`), prompts interpolam daqui.

Módulo PURO: sem banco, sem FastAPI, sem I/O.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final, Mapping, Optional

from . import activity_energy as activity_mod
from . import adaptive_energy as adaptive_energy_mod
from . import adaptive_tdee as atdee_mod
from . import ai_usage as ai_usage_mod
from . import bmr as bmr_mod
from . import body_composition as bc_mod
from . import carb_cycling as cc_mod
from . import weekly_balance as wbal_mod
from . import catalog as catalog_mod
from . import daily_target as dt_mod
from . import dashboard as dash_mod
from . import diary as diary_mod
from . import energy_expenditure as ee_mod
from . import expenditure_check as check_mod
from . import external_sources as ext_mod
from . import favorites as fav_mod
from . import label_photo as lp_mod
from . import macros as macros_mod
from . import manual_targets as manual_mod
from . import meal_math as meal_math_mod
from . import meal_parse as meal_parse_mod
from . import meal_photo as mp_mod
from . import neat as neat_mod
from . import phases as phases_mod
from . import plan as plan_mod
from . import plan_suggestion as ps_mod
from . import recipe as recipe_mod
from . import strength_energy as strength_energy_mod
from . import strategy as strategy_mod
from . import weekly_budget as wb_mod
from . import weekly_checkin as wc_mod
from . import weight_trend as weight_trend_mod
from .ai_usage import AiFeature
from .anthropometrics import ActivityLevel, Sex
from .bmr import BmrFormula
from .body_composition import BodyFatMethod
from .carb_cycling import DayKind
from .energy_density import DAYS_PER_WEEK
from .catalog import FoodSource
from .diary import MealSlot  # noqa: F401 - reexport (o enum mora no dono do diário desde o L4)
from .energy_expenditure import SessionKind, TdeeMode, TrainingKcalNature
from .external_sources import UsdaDataType
from .label_photo import LabelLegibility
from .meal_math import GENERIC_PORTIONS, MealNature, Unit
from .meal_parse import MatchStatus
from .manual_targets import RangeStatus
from .phases import BreakProtocol, GoalKind, PhaseKind, ProjectionStatus
from .plan import PlanState
from .strategy import MacroPriority, ProteinBasis, Strategy
from .weekly_checkin import CheckinStatus, CheckinVerdict


SEX_LABELS: Final[Mapping[Sex, str]] = {
    Sex.MALE: "Masculino",
    Sex.FEMALE: "Feminino",
    Sex.OTHER: "Outro",
}

ACTIVITY_LEVEL_LABELS: Final[Mapping[ActivityLevel, str]] = {
    ActivityLevel.SEDENTARY: "Sedentário",
    ActivityLevel.LIGHT: "Leve",
    ActivityLevel.MODERATE: "Moderado",
    ActivityLevel.ACTIVE: "Ativo",
    ActivityLevel.VERY_ACTIVE: "Muito ativo",
}

# Direção do ajuste calórico percentual (#372) nas estratégias que aceitam o modo (`strategy.balance_share_max_for`).
BALANCE_DIRECTION_LABELS: Final[Mapping[Strategy, str]] = {
    Strategy.CUTTING: "Déficit",
    Strategy.BULKING: "Superávit",
}

STRATEGY_LABELS: Final[Mapping[Strategy, str]] = {
    Strategy.CUTTING: "Cutting",
    Strategy.BULKING: "Bulking",
    Strategy.MAINTENANCE: "Manutenção",
}

PROTEIN_BASIS_LABELS: Final[Mapping[ProteinBasis, str]] = {
    ProteinBasis.FAT_FREE_MASS: "g por kg de massa livre de gordura",
    ProteinBasis.BODY_WEIGHT: "g por kg de peso corporal",
}

DAY_KIND_LABELS: Final[Mapping[DayKind, str]] = {
    DayKind.HIGH: "Dia alto em carbo",
    DayKind.NORMAL: "Dia normal",
    DayKind.LOW: "Dia baixo em carbo",
}

MACRO_PRIORITY_LABELS: Final[Mapping[MacroPriority, str]] = {
    MacroPriority.BALANCED: "Equilibrado",
    MacroPriority.FIXED_PROTEIN: "Proteína fixa (gordura pela % configurada, carboidrato com o resto)",
    MacroPriority.HIGH_CARB: "Carboidrato alto (gordura baixa)",
    MacroPriority.HIGH_FAT: "Gordura alta (carboidrato baixo)",
}

MANUAL_TRAINING_MODE_LABELS: Final[Mapping[manual_mod.ManualTrainingMode, str]] = {
    manual_mod.ManualTrainingMode.FIXED: "Metas fixas todo dia",
    manual_mod.ManualTrainingMode.ADD_TRAINING: "Somar o treino do dia em carboidrato",
}

# Explicação de cada modo (a tela mostra a do modo escolhido).
MANUAL_TRAINING_MODE_HINTS: Final[Mapping[manual_mod.ManualTrainingMode, str]] = {
    manual_mod.ManualTrainingMode.FIXED: (
        "Os números que você digitou valem todos os dias; treino e estratégia não alteram essas metas."
    ),
    manual_mod.ManualTrainingMode.ADD_TRAINING: (
        "Os números valem para o dia sem treino e o gasto do treino do dia soma em carboidrato, "
        "pela conversão de energia do motor. Só vale com o gasto do treino à parte."
    ),
}

CARB_CYCLE_POLICY_LABELS: Final[Mapping[cc_mod.CarbCyclePolicy, str]] = {
    cc_mod.CarbCyclePolicy.VARY_KCAL: "Variar as calorias",
    cc_mod.CarbCyclePolicy.FAT_COMPENSATION: "Compensar com gordura",
}

# #272: `UNAVAILABLE` não tem rótulo (a API devolve o código com texto nulo). Só a API entrega estes textos; o espelho do
# frontend não os exporta.
DAY_PRIORITY_LABELS: Final[Mapping[cc_mod.DayPriority, str]] = {
    cc_mod.DayPriority.CARB: "Priorizar carboidrato",
    cc_mod.DayPriority.FAT: "Priorizar gordura",
    cc_mod.DayPriority.REDUCED_CARB: "Carboidrato reduzido",
    cc_mod.DayPriority.NORMAL: "Distribuição normal",
}

DAY_PRIORITY_EXPLANATIONS: Final[Mapping[cc_mod.DayPriority, str]] = {
    cc_mod.DayPriority.CARB: "Hoje o plano concentra mais carboidratos.",
    cc_mod.DayPriority.FAT: "Hoje o plano reduz carboidratos e transfere parte da energia para gorduras.",
    cc_mod.DayPriority.REDUCED_CARB: "Hoje o plano reduz carboidratos e também pode ter menor ingestão energética.",
    cc_mod.DayPriority.NORMAL: "Hoje o plano não tem prioridade especial entre carboidrato e gordura.",
}

CARB_CYCLE_POLICY_HINTS: Final[Mapping[cc_mod.CarbCyclePolicy, str]] = {
    cc_mod.CarbCyclePolicy.VARY_KCAL: (
        "Os dias podem ter calorias diferentes e a gordura segue a configuração do plano."
    ),
    cc_mod.CarbCyclePolicy.FAT_COMPENSATION: (
        "Menos carboidrato deixa espaço para mais gordura, mantendo a energia já calculada para o dia. "
        "O percentual de gordura ou os macros manuais passam a definir a base, não a gordura final de cada dia."
    ),
}

RANGE_STATUS_LABELS: Final[Mapping[RangeStatus, str]] = {
    RangeStatus.WITHIN_RANGE: "Dentro da faixa recomendada",
    RangeStatus.WARNING: "Fora da faixa recomendada (salva com aviso)",
    RangeStatus.BLOCKED: "Valor não permitido",
}

GOAL_KIND_LABELS: Final[Mapping[GoalKind, str]] = {
    GoalKind.WEIGHT: "Peso-alvo",
    GoalKind.BODY_FAT: "% de gordura alvo",
}

PROJECTION_STATUS_LABELS: Final[Mapping[ProjectionStatus, str]] = {
    ProjectionStatus.PROJECTED: "Projeção até o alvo",
    ProjectionStatus.GOAL_REACHED: "Alvo alcançado",
    ProjectionStatus.INCOHERENT: "Alvo incoerente com a estratégia",
    ProjectionStatus.INSUFFICIENT_DATA: "Dados insuficientes para projetar",
}

# Dia da semana do ciclo de carbo (0 = segunda … 6 = domingo, como em `phases.refeed_dates`).
WEEKDAY_LABELS: Final[Mapping[int, str]] = {
    0: "Segunda-feira",
    1: "Terça-feira",
    2: "Quarta-feira",
    3: "Quinta-feira",
    4: "Sexta-feira",
    5: "Sábado",
    6: "Domingo",
}

MEAL_SLOT_LABELS: Final[Mapping[MealSlot, str]] = {
    MealSlot.BREAKFAST: "Café da manhã",
    MealSlot.MORNING_SNACK: "Lanche da manhã",
    MealSlot.LUNCH: "Almoço",
    MealSlot.AFTERNOON_SNACK: "Lanche da tarde",
    MealSlot.PRE_WORKOUT: "Pré-treino",
    MealSlot.POST_WORKOUT: "Pós-treino",
    MealSlot.DINNER: "Jantar",
    MealSlot.SUPPER: "Ceia",
    MealSlot.OTHER: "Outra refeição",
}

BMR_FORMULA_LABELS: Final[Mapping[BmrFormula, str]] = {
    BmrFormula.AUTO: "Automática",
    BmrFormula.MIFFLIN_ST_JEOR: "Mifflin-St Jeor",
    BmrFormula.KATCH_MCARDLE: "Katch-McArdle",
    BmrFormula.CUNNINGHAM: "Cunningham",
    BmrFormula.HARRIS_BENEDICT: "Harris-Benedict (revisada)",
}

TDEE_MODE_LABELS: Final[Mapping[TdeeMode, str]] = {
    TdeeMode.EXPLICIT_TRAINING: "Treino somado à parte (fator SEM exercício)",
    TdeeMode.INCLUDED_IN_FACTOR: "Treino embutido no fator (fator COM exercício)",
    TdeeMode.AUTO_INTERVALS: "Automático pelo Intervals (rotina + treino e cardio medidos)",
    TdeeMode.ADAPTIVE_BALANCE: "Adaptativo (alimentação + peso de tendência + Intervals)",
    TdeeMode.NEAT_STEPS: "NEAT por passos (TMB + passos + treino + cardio sem passos)",
}

# Frase curta sob o seletor, por modo: deixa claro se o fator da conta inclui ou não o exercício.
TDEE_MODE_HINTS: Final[Mapping[TdeeMode, str]] = {
    TdeeMode.EXPLICIT_TRAINING: (
        "O fator de atividade cobre só a sua rotina, sem exercício; o gasto do treino do dia é somado à parte."
    ),
    TdeeMode.INCLUDED_IN_FACTOR: (
        "O fator de atividade já inclui o seu exercício; o treino do dia não é somado de novo."
    ),
    TdeeMode.AUTO_INTERVALS: (
        "Com o Intervals conectado e sincronizado: rotina fora do exercício + treino de força + cardio e caminhadas "
        "medidos. Sem conexão ou com a sincronização parada, usa o fator que inclui exercício, do seu nível de "
        "atividade do perfil."
    ),
    TdeeMode.ADAPTIVE_BALANCE: (
        "O gasto vem do que você come e de como o peso de tendência varia; o Intervals só ajusta o dia pela diferença "
        "em relação à sua rotina média. Começa por uma estimativa inicial e ganha confiança com os dias registrados "
        f"(a partir de {adaptive_energy_mod.MIN_COMPLETE_DAYS_IN_WINDOW} dias completos de refeições e pesagens regulares)."
    ),
    TdeeMode.NEAT_STEPS: (
        "Sem fator de atividade: TMB + passos do dia × kcal por passo + treino de força + cardio que não gera passos. "
        "Caminhada, corrida e trilha do Intervals já entram pelos passos. Sem passos no dia, usa a média dos últimos "
        f"{neat_mod.STEPS_AVG_WINDOW_DAYS} dias registrados."
    ),
}

# Campos do plano que no modo adaptativo mudam de papel (o formulário mostra a dica sob o campo).
ADAPTIVE_FIELD_HINTS: Final[Mapping[str, str]] = {
    "activity_level": (
        "No modo adaptativo este nível não entra na conta: a estimativa inicial usa o fator de rotina sedentária do "
        "motor e o gasto adaptativo vem dos seus registros."
    ),
    "bmr_formula": "Usado apenas na estimativa inicial e para conferir se o gasto observado é plausível.",
    "watch_calorie_mode": (
        "Diz o que as calorias do relógio significam. Ativas (padrão): entram como vieram, porque o relógio já "
        "separa o repouso. Totais do exercício: o motor desconta o repouso que a sua TMB já contém. Não sei: são "
        "tratadas como totais (desconta o repouso) e o ajuste do dia fica com precisão reduzida."
    ),
}

# Como o gasto do dia foi montado, por base (`ee.TdeeBasis`): o aviso só existe no fallback do modo automático.
TDEE_BASIS_NOTES: Final[Mapping[str, str]] = {
    "auto_fallback": (
        "Estimado pelo fator: Intervals sem sincronizar. O treino e o cardio deste dia não foram somados ao gasto."
    ),
    "adaptive_bootstrap": (
        "Estimativa inicial: ainda não há dados suficientes para o gasto adaptativo; ele entra aos poucos conforme os dias fecham."
    ),
}

# Nome curto da base do gasto (`ee.TdeeBasis`), para o relatório Markdown (a tela usa `TDEE_BASIS_NOTES`).
TDEE_BASIS_LABELS: Final[Mapping[str, str]] = {
    "classic": "Clássico (fator de atividade e treino do dia)",
    "auto_synced": "Automático, Intervals sincronizado (treino e atividades somados)",
    "auto_fallback": "Automático sem sincronizar (estimado pelo fator; treino e cardio não somados)",
    "adaptive_bootstrap": "Adaptativo, estimativa inicial (TMB × fator de rotina)",
    "adaptive": "Adaptativo (alimentação + peso de tendência + Intervals)",
    "neat_steps": "NEAT por passos (TMB + passos + treino + cardio sem passos)",
}

# --- Composição do gasto da prévia (`energy_expenditure.tdee_breakdown`): rótulos das parcelas e notas ---------------
TDEE_BREAKDOWN_BASE_LABELS: Final[Mapping[ee_mod.BreakdownBase, str]] = {
    ee_mod.BreakdownBase.ROUTINE: "Gasto-base de rotina (TMB × fator sem exercício)",
    ee_mod.BreakdownBase.FACTOR_WITH_EXERCISE: "Gasto total pelo fator com exercício (TMB × fator, treino já incluso)",
    ee_mod.BreakdownBase.AUTO_FALLBACK: "Estimado pelo fator com exercício (Intervals sem sincronizar)",
    ee_mod.BreakdownBase.ADAPTIVE: "Gasto adaptativo médio",
    ee_mod.BreakdownBase.ADAPTIVE_BOOTSTRAP: "Estimativa inicial (TMB × fator de rotina)",
    ee_mod.BreakdownBase.BMR: "Taxa metabólica basal (TMB)",
}
TDEE_BREAKDOWN_PART_LABELS: Final[Mapping[str, str]] = {
    ee_mod.BREAKDOWN_STRENGTH: "Treino de força (sem o repouso da sessão)",
    ee_mod.BREAKDOWN_EXTRAS: "Atividades do Intervals (sem o repouso)",
    ee_mod.BREAKDOWN_ACTIVITY_ADJUSTMENT: "Ajuste pela atividade",
    ee_mod.BREAKDOWN_NEAT: "Passos (NEAT)",
    ee_mod.BREAKDOWN_CARDIO_FORECAST: "Extra de cardio previsto (estimado)",  # #606: só hoje, pelo padrão das 4 semanas
    ee_mod.BREAKDOWN_HISTORY_FORECAST: "Previsão pelo histórico (estimada)",  # #622: sem dia da semana/tipo conhecidos
}
# #622: parcelas estimadas (a tela marca como estimativa).
TDEE_BREAKDOWN_ESTIMATED_PARTS: Final[frozenset[str]] = frozenset({ee_mod.BREAKDOWN_HISTORY_FORECAST})
FORECAST_DAY_KIND_LABELS: Final[Mapping[str, str]] = {
    wbal_mod.FORECAST_DAY_TRAINING: "com treino",
    wbal_mod.FORECAST_DAY_REST: "sem treino de força",  # #698: a média pode ter cardio
}
FORECAST_SOURCE_LABELS: Final[Mapping[str, str]] = {wbal_mod.FORECAST_HISTORY: "Previsto pelo histórico"}


TDEE_BREAKDOWN_NOTE_LABELS: Final[Mapping[str, str]] = {
    ee_mod.BREAKDOWN_NOTE_INCLUDED: "O fator de atividade já inclui o seu exercício; o treino do dia não é somado de novo.",
    ee_mod.BREAKDOWN_NOTE_AUTO_FALLBACK: TDEE_BASIS_NOTES["auto_fallback"],
    ee_mod.BREAKDOWN_NOTE_ADAPTIVE_BOOTSTRAP: TDEE_BASIS_NOTES["adaptive_bootstrap"],
    ee_mod.BREAKDOWN_NOTE_ADAPTIVE_CONFIDENCE_LOW: "Confiança baixa: poucos dias completos ou pesagens; o gasto ainda pesa pouco.",
    ee_mod.BREAKDOWN_NOTE_ADAPTIVE_CONFIDENCE_MEDIUM: "Confiança média: o gasto adaptativo ainda está ganhando peso.",
    ee_mod.BREAKDOWN_NOTE_ADAPTIVE_ACTIVITY_PENDING: "Atividades deste dia ainda não sincronizadas: sem ajuste pela atividade.",
    ee_mod.BREAKDOWN_NOTE_ADAPTIVE_HISTORY_UNAVAILABLE: "Não foi possível ler o histórico agora: este dia mostra só a estimativa inicial.",
    ee_mod.BREAKDOWN_NOTE_ADAPTIVE_DAY_OPEN: "Dia em andamento: sem ajuste pela atividade neste cálculo.",
    ee_mod.BREAKDOWN_NOTE_ADAPTIVE_ADJUSTMENT_PROVISIONAL: (
        "Ajuste provisório: usa a atividade registrada até agora e se confirma quando o dia fechar e sincronizar."
    ),
    ee_mod.BREAKDOWN_NOTE_ADAPTIVE_ADJUSTMENT_NO_DATA: "Sem ajuste pela atividade: falta atividade do dia ou histórico para comparar.",
    ee_mod.BREAKDOWN_NOTE_ADAPTIVE_ADJUSTMENT_PLANNED: "Ajuste pelo treino previsto de hoje, a partir do histórico.",
    ee_mod.BREAKDOWN_NOTE_NEAT_STEPS_AVG7: (
        f"Passos pela média dos últimos {neat_mod.STEPS_AVG_WINDOW_DAYS} dias registrados: "
        "dia sem registro ou, hoje, registro parcial abaixo da média."
    ),
}


def _weekday_name(weekday: int, plural: bool) -> str:
    """"segunda"/"segundas" a partir de `WEEKDAY_LABELS` ("Segunda-feira", "Sábado")."""
    nome = WEEKDAY_LABELS[weekday].split("-")[0].lower()
    return f"{nome}s" if plural else nome


def history_forecast_label(weekday: Optional[int], day_kind: Optional[str], sample_size: Optional[int] = None) -> str:
    """#622: "Previsão pelo histórico (média de 4 segundas com treino, estimada)"; sem `sample_size` fica "média das
    segundas com treino"; sem dia da semana ou tipo, o rótulo genérico da parcela."""
    if weekday is None or day_kind not in FORECAST_DAY_KIND_LABELS:
        return TDEE_BREAKDOWN_PART_LABELS[ee_mod.BREAKDOWN_HISTORY_FORECAST]
    tipo = FORECAST_DAY_KIND_LABELS[day_kind]
    if sample_size:
        media = f"média de {sample_size} {_weekday_name(weekday, sample_size != 1)} {tipo}"
    else:
        artigo = "dos" if weekday >= 5 else "das"  # sábado/domingo são masculinos
        media = f"média {artigo} {_weekday_name(weekday, True)} {tipo}"
    return f"Previsão pelo histórico ({media}, estimada)"


def history_forecast_public(weekday: int, day_kind: Optional[str], sample_size: Optional[int] = None) -> dict[str, Any]:
    """#622: marcador do dia PREVISTO (origem `history`, tipo treino/descanso). Não muda `is_training_day`."""
    return {
        "source": wbal_mod.FORECAST_HISTORY,
        "source_label": FORECAST_SOURCE_LABELS[wbal_mod.FORECAST_HISTORY],
        "day_kind": day_kind,
        "day_kind_label": FORECAST_DAY_KIND_LABELS.get(day_kind),
        "sample_size": sample_size,
        "label": history_forecast_label(weekday, day_kind, sample_size),
    }

# --- Bloco de atividades do dia (diário): rótulos prontos; a tela não escreve texto de regra --------------------------
ACTIVITIES_BLOCK_TITLE: Final[str] = "Atividades do Intervals"
NET_OF_REST_SUFFIX: Final[str] = "líquido do repouso da sessão"
EXCLUDED_ACTIVITY_REASON_LABELS: Final[Mapping[str, str]] = {
    ee_mod.EXCLUDED_DUPLICATE: "Duplicada: já conta como outro treino do dia",
    ee_mod.EXCLUDED_ABOVE_CEILING: "Acima do teto plausível de kcal: não somou",
    ee_mod.EXCLUDED_NO_KCAL: "Sem kcal: não somou",
    ee_mod.EXCLUDED_BY_USER: "Excluída por você: não somou",
    ee_mod.EXCLUDED_STEPS_COUNTED_LEGACY: "Contada nos passos (regra anterior)",  # só exibição de dia congelado (#603)
}


# #603: rótulos da linha de cardio que gera passos no modo NEAT (líquido, crédito de passos, passos, estimado, extra).
STEP_SESSION_LABELS: Final[Mapping[str, str]] = {
    "activity_net": "Gasto líquido",
    "steps_credit": "Crédito de passos",
    "steps": "Passos",
    "steps_estimated": "Passos estimados (sem cadência medida)",
    "extra": "Extra (líquido menos o crédito de passos)",
}


def activity_block_labels() -> dict[str, Any]:
    """Rótulos do bloco de atividades do dia: título, sufixo do valor usado (líquido) e motivos de exclusão por código."""
    return {
        "activities_title": ACTIVITIES_BLOCK_TITLE,
        "net_suffix": NET_OF_REST_SUFFIX,
        "excluded_reasons": dict(EXCLUDED_ACTIVITY_REASON_LABELS),
        "step_session": dict(STEP_SESSION_LABELS),
    }


def late_activity_public(kcal: Any) -> Any:
    """Atividade que não entrou na meta do dia (#385 L95b): `{kcal, label}` com o texto pronto; `None` sem valor (os
    motores são `daily_target.late_activity_kcal` e `daily_target.late_adaptive_activity_kcal`). A meta só é refeita
    quando o dia é aberto: a atividade pode ter chegado antes do congelamento e ainda assim ficado de fora, então o
    texto não afirma "depois do fechamento"."""
    if kcal is None:
        return None
    return {"kcal": kcal, "label": f"Atividade que não entrou na meta deste dia: +{kcal:.0f} kcal"}


# #643: força pela densidade (dono do número: `strength_energy`; só formatação aqui).
STRENGTH_MODEL_PART_LABEL: Final[str] = "Treino de força estimado (sem o repouso da sessão)"
# Dia com sessão informada e estimada juntas (`TrainingKcalComparison.partial`), em qualquer modo de gasto.
TRAINING_PARTIAL_DAY_LABEL: Final[str] = "informado em parte das sessões e estimado nas demais"


def strength_model_label(model: Mapping[str, Any]) -> str:
    """"Estimado pela densidade do treino: MET 3,5, 90 min. O relógio informou 600 kcal (referência)."."""
    previsto = model.get("duration_source") == strength_energy_mod.DURATION_SOURCE_PLANNED
    if model.get("density") is None:
        origem = "Previsto pelo MET de referência" if previsto else "Estimado pelo MET de referência"
    else:
        origem = "Previsto pela densidade dos treinos recentes" if previsto else "Estimado pela densidade do treino"
    met = f"{model['met']:.1f}".replace(".", ",")
    texto = f"{origem}: MET {met}, {model['minutes']:.0f} min."
    if model.get("watch_kcal") is not None:
        texto += f" O relógio informou {model['watch_kcal']:.0f} kcal (referência)."
    return texto


# #673: a fase de manutenção desligou uma previsão do dia: aviso na composição do gasto.
FORECAST_OFF_NOTE_CODE: Final[str] = "forecast_off_phase"
FORECAST_OFF_PHASE_REASONS: Final[Mapping[str, str]] = {
    PhaseKind.REFEED.value: "refeed programado",
    PhaseKind.DIET_BREAK.value: "pausa de dieta programada",
    PhaseKind.MAINTENANCE.value: "fase de manutenção programada",
    # #695: o período diz que não haverá treino.
    PhaseKind.REFEED.value + wbal_mod.PHASE_OFF_DECLINED_SUFFIX: "você informou que não vai treinar neste refeed",
    PhaseKind.DIET_BREAK.value + wbal_mod.PHASE_OFF_DECLINED_SUFFIX: "você informou que não vai treinar nesta pausa de dieta",
}


# #695: o que o app supõe no período sem resposta, pela regra de `phases.PHASES_ASSUMING_TRAINING`.
UNANSWERED_TRAINING_NOTES: Final[Mapping[bool, str]] = {
    True: "Sem resposta, vale como \"Vou treinar\".",
    False: "Sem resposta, vale como \"Não vou treinar\".",
}


def unanswered_training_note(kind: str) -> str:
    return UNANSWERED_TRAINING_NOTES[PhaseKind(kind) in phases_mod.PHASES_ASSUMING_TRAINING]


def forecast_off_label(phase: str, base: ee_mod.BreakdownBase, source: Optional[str] = None) -> Optional[str]:
    """#673: texto do aviso, pelo que o gasto conta em cada modo (passos só no NEAT; o adaptativo, o automático sem
    sincronização e o plano sem equilíbrio, `FORECAST_CARDIO_OFF`, não somam a ficha). None = fase sem rótulo."""
    motivo = FORECAST_OFF_PHASE_REASONS.get(phase)
    if motivo is None:
        return None
    com_ficha = 'o treino só com ficha para o dia, marcado em "Vou treinar hoje" ou depois de registrado'
    if source == wbal_mod.FORECAST_CARDIO_OFF:
        conta = 'a TMB, os passos e o treino só depois de registrado ou marcado em "Vou treinar hoje"'
    elif base == ee_mod.BreakdownBase.BMR:
        conta = f"a TMB, os passos e {com_ficha}"
    elif base in (ee_mod.BreakdownBase.ADAPTIVE, ee_mod.BreakdownBase.ADAPTIVE_BOOTSTRAP):
        conta = 'a estimativa adaptativa e o treino só depois de registrado ou marcado em "Vou treinar hoje"'
    elif base == ee_mod.BreakdownBase.AUTO_FALLBACK:  # o treino já está no fator: nada a somar
        conta = "o fator de atividade, que já inclui o treino; a ficha do dia não soma"
    else:
        conta = f"a base do dia e {com_ficha}"
    return f"Previsão pelo histórico: desligada ({motivo}). O gasto conta {conta}."


def tdee_breakdown_public(
    breakdown: Any, forecast_label: Optional[str] = None, phase_off: Optional[str] = None, forecast_source: Optional[str] = None
) -> Any:
    """Composição do gasto pronta para a tela (`None` se o motor não montou): o motor entrega códigos e kcal; aqui só
    entram os rótulos pt-BR. `forecast_label` (#622, `history_forecast_label`) substitui o rótulo genérico da parcela de previsão;
    `phase_off` e `forecast_source` (#673, `Forecast`) acrescentam o aviso de previsão desligada pela fase."""
    if breakdown is None:
        return None
    partes = []
    for parte in breakdown.parts:
        if parte.label:  # atividade do Intervals: o nome vem do Intervals
            rotulo = parte.label
        elif parte.code == ee_mod.BREAKDOWN_BASE:
            rotulo = TDEE_BREAKDOWN_BASE_LABELS[breakdown.base]
        else:
            rotulo = TDEE_BREAKDOWN_PART_LABELS[parte.code]
        if parte.code == ee_mod.BREAKDOWN_HISTORY_FORECAST and forecast_label:
            rotulo = forecast_label
        publica = {"code": parte.code, "label": rotulo, "kcal": parte.kcal}
        if parte.code in TDEE_BREAKDOWN_ESTIMATED_PARTS:
            publica["estimated"] = True
        if parte.strength_model is not None:  # #643: só no modo NEAT
            if parte.code == ee_mod.BREAKDOWN_STRENGTH:
                publica["label"] = STRENGTH_MODEL_PART_LABEL
            publica["estimated"] = True
            publica["detail_label"] = strength_model_label(parte.strength_model)
        if parte.energy_nature is not None:  # #591: só no modo NEAT
            publica["energy_nature"] = parte.energy_nature
            publica["energy_nature_label"] = ENERGY_NATURE_LABELS[parte.energy_nature]
            publica["resting_discount_kcal"] = parte.resting_discount_kcal
        partes.append(publica)
    notas = [{"code": codigo, "label": TDEE_BREAKDOWN_NOTE_LABELS[codigo]} for codigo in breakdown.notes]
    aviso = forecast_off_label(phase_off, breakdown.base, forecast_source) if phase_off else None
    if aviso:
        notas.append({"code": FORECAST_OFF_NOTE_CODE, "label": aviso})
    return {"parts": partes, "notes": notas, "total_kcal": breakdown.total_kcal}


# --- Gasto adaptativo em sombra (Lote A): a tela só exibe estes textos; os códigos são dos donos ---------------------
# Nível de confiança (`adaptive_energy.ConfidenceLevel`).
CONFIDENCE_LEVEL_LABELS: Final[Mapping[adaptive_energy_mod.ConfidenceLevel, str]] = {
    adaptive_energy_mod.ConfidenceLevel.LOW: "Baixa",
    adaptive_energy_mod.ConfidenceLevel.MEDIUM: "Média",
    adaptive_energy_mod.ConfidenceLevel.HIGH: "Alta",
}

# Por que a janela não atualizou o gasto adaptativo (`Shortfall.code` de `suspension_reasons`).
SUSPENSION_REASON_LABELS: Final[Mapping[str, str]] = {
    adaptive_energy_mod.REASON_COMPLETE_DAYS_BELOW_MIN: "Poucos dias com registro alimentar completo na janela.",
    adaptive_energy_mod.REASON_WEIGHT_HISTORY_SHORT: "Histórico de peso curto demais.",
    adaptive_energy_mod.REASON_WEIGHINS_BELOW_MIN: "Poucas pesagens por semana.",
    adaptive_energy_mod.REASON_SLOPE_UNAVAILABLE: "Não foi possível calcular a tendência do peso.",
    adaptive_energy_mod.REASON_SLOPE_IMPLAUSIBLE: "A variação de peso na janela é grande demais para ser confiável.",
    adaptive_energy_mod.REASON_FAT_MASS_MISSING: "Falta a massa gorda (bioimpedância) para estimar a energia do peso.",
    adaptive_energy_mod.REASON_OBSERVED_IMPLAUSIBLE: "O gasto observado ficou fora de uma faixa plausível.",
    adaptive_energy_mod.REASON_INTAKE_COVERAGE_BELOW_MIN: (
        "Poucos dias com registro alimentar completo no período usado para o peso."
    ),
}

# Por que a janela do gasto adaptativo tem o tamanho que tem (`window_selection_reason`, adaptive-v3).
WINDOW_SELECTION_REASON_LABELS: Final[Mapping[str, str]] = {
    adaptive_energy_mod.WINDOW_REASON_PRIMARY: f"Janela padrão de {adaptive_energy_mod.WINDOW_DAYS} dias.",
    adaptive_energy_mod.WINDOW_REASON_EXTENDED_LOW_SAMPLING: (
        f"Janela ampliada para {adaptive_energy_mod.EXTENDED_WINDOW_DAYS} dias: faltaram registros ou pesagens "
        f"nos últimos {adaptive_energy_mod.WINDOW_DAYS}."
    ),
    adaptive_energy_mod.WINDOW_REASON_EXTENDED_IMPRECISE_SLOPE: (
        f"Janela ampliada para {adaptive_energy_mod.EXTENDED_WINDOW_DAYS} dias: a tendência do peso estava "
        "imprecisa no período menor."
    ),
}

# Componentes da qualidade da estimativa (`quality_components`/`quality_reasons`, adaptive-v3). A qualidade é o menor
# deles; não é probabilidade de acerto.
QUALITY_COMPONENT_LABELS: Final[Mapping[str, str]] = {
    adaptive_energy_mod.QUALITY_INTAKE_COVERAGE: "Dias com registro alimentar completo no período.",
    adaptive_energy_mod.QUALITY_WEIGHIN_FREQUENCY: "Pesagens por semana.",
    adaptive_energy_mod.QUALITY_WEIGHIN_GAP: "Maior intervalo sem pesagem.",
    adaptive_energy_mod.QUALITY_SLOPE_PRECISION: "Precisão da tendência do peso.",
    adaptive_energy_mod.QUALITY_WINDOW_STABILITY: "Concordância entre a janela padrão e a ampliada.",
}

# Marcas de qualidade dos dados (`data_quality_flags` do estado): do estimador e da tendência de peso.
DATA_QUALITY_FLAG_LABELS: Final[Mapping[str, str]] = {
    adaptive_energy_mod.FLAG_ACTIVITY_PENDING: "Atividades de hoje ainda não sincronizadas.",
    adaptive_energy_mod.FLAG_PLANNED_TRAINING_HISTORY_SHORT: (
        "Poucos dias de treino confirmados no histórico: o treino previsto não aumentou o gasto de hoje."
    ),
    adaptive_energy_mod.FLAG_APP_SESSION_WITHOUT_LOAD: "Treino sem peso nem calorias não entra no ajuste de hoje.",
    adaptive_energy_mod.FLAG_BOOTSTRAP_ACTIVITY_UNKNOWN: "Sem atividade confirmada recente para a estimativa inicial.",
    adaptive_energy_mod.FLAG_BMR_MISSING: "Sem taxa metabólica basal calculável.",
    adaptive_energy_mod.FLAG_PARTIAL_DAYS_EXCLUDED: "Dias com registro parcial ficaram fora da média.",
    adaptive_energy_mod.FLAG_UPDATE_SUSPENDED: "Atualização do gasto adaptativo suspensa (veja os motivos).",
    adaptive_energy_mod.FLAG_ADAPTIVE_UNAVAILABLE: "Gasto adaptativo ainda indisponível; usando a estimativa inicial.",
    adaptive_energy_mod.FLAG_ADJUSTMENT_CLAMPED: "Ajuste diário pelas atividades limitado à faixa permitida.",
    adaptive_energy_mod.FLAG_UPDATE_CLAMPED: "Atualização do gasto limitada ao passo máximo permitido.",
    adaptive_energy_mod.FLAG_PHASE_DAYS_EXCLUDED: (
        "Pesagens de dias de refeed ou pausa de dieta, e dos dias logo depois, ficaram fora do cálculo do gasto."
    ),
    adaptive_energy_mod.FLAG_HISTORY_UNAVAILABLE: "Não foi possível ler o histórico: estimativa inicial no lugar do gasto adaptativo.",
    adaptive_energy_mod.FLAG_DAY_IN_PROGRESS: (
        "Dia em andamento: o ajuste pela atividade ainda pode mudar até o dia fechar e sincronizar."
    ),
    weight_trend_mod.FLAG_WEIGHT_MISSING: "Sem pesagem no período.",
    weight_trend_mod.FLAG_WEIGHT_INVALID_READINGS: "Pesagens inválidas foram ignoradas.",
    weight_trend_mod.FLAG_WEIGHT_OUTLIER: "Uma pesagem atípica foi desconsiderada.",
    weight_trend_mod.FLAG_WEIGHT_LEVEL_SHIFT: "O peso mudou de patamar e a tendência foi reajustada.",
    weight_trend_mod.FLAG_WEIGHT_HISTORY_SHORT: "Histórico de peso curto.",
    weight_trend_mod.FLAG_WEIGHT_HISTORY_BELOW_IDEAL: "Histórico de peso abaixo do ideal.",
    weight_trend_mod.FLAG_WEIGHINS_BELOW_MIN: "Poucas pesagens por semana.",
    weight_trend_mod.FLAG_WEIGHINS_BELOW_RECOMMENDED: "Pesagens abaixo do recomendado (cerca de 5 por semana).",
    weight_trend_mod.FLAG_WEIGHT_EVENT_STEP: (
        "Uma mudança no plano mexeu no peso (água e glicogênio): esse degrau ficou fora da tendência."
    ),
    weight_trend_mod.FLAG_WEIGHT_EVENT_STEP_UNESTIMABLE: (
        "Houve mudança no plano, mas faltam pesagens antes ou depois dela para separar o degrau da tendência."
    ),
}

# Eventos do plano detectados pelo estimador (`plan_events`, adaptive-v4).
PLAN_EVENT_KIND_LABELS: Final[Mapping[str, str]] = {
    adaptive_energy_mod.EVENT_KIND_STRATEGY: "Troca de estratégia",
    adaptive_energy_mod.EVENT_KIND_TARGET: "Mudança da meta",
}


def adaptive_explanation(state: adaptive_energy_mod.AdaptiveEnergyState) -> dict[str, Any]:
    """Resumo explicável do estimador (#385 §9): contrato único de tela, check-in e relatório.

    Sem conta nova: reorganiza `to_public_dict` (mesmo arredondamento de toda a API) e põe os rótulos deste módulo.
    Mora aqui, e não em `adaptive_energy`, porque precisa dos rótulos e `labels` já importa o motor (o inverso seria
    circular). JSON puro (datas em ISO), para poder ser congelado no check-in."""
    p = state.to_public_dict()
    nivel = adaptive_energy_mod.ConfidenceLevel(p["confidence_level"])
    base_source = (
        adaptive_energy_mod.REPORT_BASIS_ADAPTIVE if state.adaptive_kcal is not None
        else adaptive_energy_mod.REPORT_BASIS_BOOTSTRAP
    )
    fase = len(p["phase_excluded_days"])
    return {
        "as_of": p["date"],
        "algorithm_version": p["algorithm_version"],
        "base_kcal": p["base_tdee"],
        "base_source": base_source,
        "base_source_label": REPORT_ADAPTIVE_BASIS_LABELS[base_source],
        "confidence": p["confidence"],
        "confidence_level": nivel.value,
        "confidence_level_label": CONFIDENCE_LEVEL_LABELS[nivel],
        "quality_reasons": [
            {"code": c, "label": QUALITY_COMPONENT_LABELS.get(c, c), "value": p["quality_components"][c]}
            for c in p["quality_reasons"]
        ],
        "uncertainty_kcal": p["observed_uncertainty_kcal"],
        "max_weighin_gap_days": p["max_weighin_gap_days"],
        "estimate_age_days": p["estimate_age_days"],
        "window_days": p["window_days"],
        "valid_days": p["valid_days"],
        "window_selection_reason": p["window_selection_reason"],
        "window_selection_label": WINDOW_SELECTION_REASON_LABELS.get(
            p["window_selection_reason"], p["window_selection_reason"]
        ),
        "plan_events": [{**e, "label": PLAN_EVENT_KIND_LABELS.get(e["kind"], e["kind"])} for e in p["plan_events"]],
        "plan_event_count": len(p["plan_events"]),
        "phase_excluded_days": fase,
        "phase_excluded_label": (
            DATA_QUALITY_FLAG_LABELS.get(adaptive_energy_mod.FLAG_PHASE_DAYS_EXCLUDED) if fase else None
        ),
        "suspension_items": [
            {"code": r["code"], "label": SUSPENSION_REASON_LABELS.get(r["code"], r["code"])}
            for r in p["suspension_reasons"]
        ],
    }

# Modo da kcal do relógio (`activity_energy.CalorieMode`).
CALORIE_MODE_LABELS: Final[Mapping[activity_mod.CalorieMode, str]] = {
    activity_mod.CalorieMode.ACTIVE: "Calorias ativas",
    activity_mod.CalorieMode.GROSS: "Calorias totais do exercício",
    activity_mod.CalorieMode.UNKNOWN: "Não sei (tratado como total)",
}

# Marcas por atividade (`activity_energy.ActivityFlag`).
ACTIVITY_FLAG_LABELS: Final[Mapping[activity_mod.ActivityFlag, str]] = {
    activity_mod.ActivityFlag.INVALID_KCAL: "Calorias ausentes ou inválidas: fora do total.",
    activity_mod.ActivityFlag.MISSING_DURATION: "Sem duração: não dá para descontar o repouso; fora do total.",
    activity_mod.ActivityFlag.MISSING_BMR: "Sem taxa metabólica basal: não dá para descontar o repouso; fora do total.",
    activity_mod.ActivityFlag.REDUCED_PRECISION: "Precisão reduzida: não se sabe se as calorias são ativas ou totais.",
    activity_mod.ActivityFlag.EXCLUDED_BY_USER: "Excluída por você: fora do total.",
    activity_mod.ActivityFlag.DUPLICATE_EXTERNAL_ID: "Duplicata (mesmo identificador): fora do total.",
    activity_mod.ActivityFlag.DUPLICATE_FINGERPRINT: "Duplicata (mesmos horário, duração e calorias): fora do total.",
    activity_mod.ActivityFlag.POSSIBLE_DUPLICATE: "Possível duplicata: contada, confira.",
}

# Por que o bloco do gasto adaptativo não veio (`unavailable_reason` do dashboard).
ADAPTIVE_UNAVAILABLE_NO_DATA = "no_data"
ADAPTIVE_UNAVAILABLE_ERROR = "error"
ADAPTIVE_UNAVAILABLE_LABELS: Final[Mapping[str, str]] = {
    ADAPTIVE_UNAVAILABLE_NO_DATA: "Ainda não há refeições nem pesagens suficientes para estimar.",
    ADAPTIVE_UNAVAILABLE_ERROR: "Não foi possível calcular agora.",
}


# Diário explicável (Lote F): estado do dia quanto à sincronização e de onde veio a confirmação.
DAY_SYNC_STATUS_LABELS: Final[Mapping[str, str]] = {
    activity_mod.DAY_SYNC_STATUS_CONFIRMED: "Atividade do dia confirmada",
    activity_mod.DAY_SYNC_STATUS_PENDING: "Pendente de sincronização",
}
DAY_CONFIRMATION_SOURCE_LABELS: Final[Mapping[str, str]] = {
    activity_mod.DAY_CONFIRMATION_SOURCE_RUN: "Confirmado por uma sincronização que cobre o dia",
    activity_mod.DAY_CONFIRMATION_SOURCE_LAST_SYNC: "Confirmado pela última sincronização (dia anterior ao registro de execuções)",
}

# Fechamento do dia e correção de atividades (Lote G). Quem fechou o dia (#643) rotula o bloco `closure` do diário.
CLOSURE_SOURCE_LABELS: Final[Mapping[str, str]] = {
    adaptive_energy_mod.CLOSE_SOURCE_MANUAL: "Fechado por você",
    adaptive_energy_mod.CLOSE_SOURCE_AUTO: "Fechado automaticamente",
}
COMPLETENESS_SOURCE_LABELS: Final[Mapping[str, str]] = {
    adaptive_energy_mod.COMPLETENESS_SOURCE_INTAKE_RULE: "Completo pela regra",
    adaptive_energy_mod.COMPLETENESS_SOURCE_MANUAL_CLOSE: CLOSURE_SOURCE_LABELS[adaptive_energy_mod.CLOSE_SOURCE_MANUAL],
    adaptive_energy_mod.COMPLETENESS_SOURCE_AUTO_CLOSE: CLOSURE_SOURCE_LABELS[adaptive_energy_mod.CLOSE_SOURCE_AUTO],
}


def closure_source_label(stored: Any) -> str:
    """Texto pronto do bloco `closure` de um dia FECHADO, pela origem gravada (`adaptive_energy.close_source`)."""
    return CLOSURE_SOURCE_LABELS[adaptive_energy_mod.close_source(stored)]


REPORT_ADAPTIVE_BASIS_LABELS: Final[Mapping[str, str]] = {
    adaptive_energy_mod.REPORT_BASIS_ADAPTIVE: "Gasto adaptativo (aprendido com ingestão e peso)",
    adaptive_energy_mod.REPORT_BASIS_BOOTSTRAP: "Estimativa inicial (ainda sem gasto adaptativo)",
}
ACTIVITY_CORRECTION_ACTION_LABELS: Final[Mapping[str, str]] = {
    activity_mod.CORRECTION_ACTION_EXCLUDE: "Excluída (duplicada ou errada)",
    activity_mod.CORRECTION_ACTION_RECLASSIFY: "Reclassificada",
}
ACTIVITY_KCAL_CLASSIFICATION_LABELS: Final[Mapping[str, str]] = {
    activity_mod.KCAL_CLASSIFICATION_AUTO: "Automático",
    activity_mod.KCAL_CLASSIFICATION_MANUAL: "Manual",
}
# Origem da atividade, indexada pelo valor de `source` do payload.
# Ajuste pela atividade do dia (#364): estado (`adaptive_energy.ADJUSTMENT_STATE_*`), origem e natureza da parcela
# provisória e uso do retrato (plano vigente × simulação). A tela só exibe estes textos.
ADJUSTMENT_STATE_LABELS: Final[Mapping[str, str]] = {
    adaptive_energy_mod.ADJUSTMENT_STATE_PROVISIONAL: "Provisório: com a atividade registrada até agora",
    adaptive_energy_mod.ADJUSTMENT_STATE_CONFIRMED: "Confirmado: com a atividade sincronizada do dia",
    adaptive_energy_mod.ADJUSTMENT_STATE_NO_DATA: "Sem dados para ajustar: falta atividade do dia ou histórico para comparar",
    adaptive_energy_mod.ADJUSTMENT_STATE_PLANNED: "Previsto: ajuste pelo treino de hoje, a partir do histórico",
}
# Treino previsto (#385 L95a): rótulo neutro do slot sem nome nem sequência no Modelo.
PLANNED_TRAINING_SLOT_FALLBACK_LABEL: Final[str] = "Treino"
PROVISIONAL_ACTIVITY_TITLE: Final[str] = "Atividade computada até agora"
PROVISIONAL_ORIGIN_IMPORTED: Final[str] = "imported"
PROVISIONAL_ORIGIN_APP_ONLY: Final[str] = "app_only"
PROVISIONAL_ORIGIN_LABELS: Final[Mapping[str, str]] = {
    PROVISIONAL_ORIGIN_IMPORTED: "Atividade importada do Intervals",
    PROVISIONAL_ORIGIN_APP_ONLY: "Treino do app (sem atividade no Intervals; vale só até o dia confirmar)",
}
PROVISIONAL_KCAL_NATURE_REPORTED: Final[str] = "reported"
PROVISIONAL_KCAL_NATURE_ESTIMATED: Final[str] = "estimated"
PROVISIONAL_KCAL_NATURE_LABELS: Final[Mapping[str, str]] = {
    PROVISIONAL_KCAL_NATURE_REPORTED: "Calorias informadas",
    PROVISIONAL_KCAL_NATURE_ESTIMATED: "Calorias estimadas pela duração do treino",
}
ADJUSTMENT_USAGE_LIVE: Final[str] = "live"
ADJUSTMENT_USAGE_PREVIEW: Final[str] = "preview"
ADJUSTMENT_USAGE_LABELS: Final[Mapping[str, str]] = {
    ADJUSTMENT_USAGE_LIVE: "Em uso no plano vigente",
    ADJUSTMENT_USAGE_PREVIEW: "Simulação (prévia do plano)",
}

ACTIVITY_SOURCE_LABELS: Final[Mapping[str, str]] = {
    activity_mod.FINGERPRINT_SOURCE_DEFAULT: "Intervals",
}
ACTIVITY_CORRECTION_ENERGY_KIND_LABELS: Final[Mapping[str, str]] = {
    activity_mod.CalorieMode.ACTIVE.value: "Calorias ativas",
    activity_mod.CalorieMode.GROSS.value: "Calorias totais",
}


def adaptive_unavailable_label(code: str) -> str:
    return ADAPTIVE_UNAVAILABLE_LABELS.get(code, code)


# "Rotina fora do exercício" (modo automático): o que a pessoa faz no dia sem contar o treino. Os códigos são os de
# `ActivityLevel` (a coluna `activity_level` do plano guarda a rotina) e o fator vem da tabela de NÃO-exercício.
ROUTINE_LEVEL_LABELS: Final[Mapping[ActivityLevel, str]] = {
    ActivityLevel.SEDENTARY: "Quase sempre sentado(a)",
    ActivityLevel.LIGHT: "Leve: em pé ou andando um pouco",
    ActivityLevel.MODERATE: "Moderada: em pé ou andando boa parte do dia",
    ActivityLevel.ACTIVE: "Intensa: muito tempo em pé ou andando",
    ActivityLevel.VERY_ACTIVE: "Muito intensa: trabalho físico pesado",
}

# #587: origem do fator × TMB (dono: `energy_expenditure.TdeeResult.activity_factor_source`).
ACTIVITY_FACTOR_SOURCE_LABELS: Final[Mapping[str, str]] = {
    ee_mod.ACTIVITY_FACTOR_SOURCE_INFORMED: "informado",
    ee_mod.ACTIVITY_FACTOR_SOURCE_LEVEL: "pela escala",
}


def activity_factor_label(factor: Any, source: Optional[str]) -> Optional[str]:
    """"fator 1,11 (informado)" / "fator 1,20 (pela escala)"; `None` sem fator. Só formatação: o número vem do motor."""
    if factor is None or source is None:
        return None
    return f"fator {float(factor):.2f}".replace(".", ",") + f" ({ACTIVITY_FACTOR_SOURCE_LABELS.get(source, source)})"


# #591: natureza da energia de cada parcela do modo NEAT (dono: `neat`).
ENERGY_NATURE_LABELS: Final[Mapping[str, str]] = {
    neat_mod.ENERGY_NATURE_NET: "líquido, acima do repouso",
    neat_mod.ENERGY_NATURE_GROSS: "bruto, com o repouso dentro",
}
# #591: origem dos passos e do kcal/passo do modo NEAT (dono: `neat`).
NEAT_STEPS_SOURCE_LABELS: Final[Mapping[str, str]] = {
    neat_mod.STEPS_SOURCE_DAY: "do dia",
    neat_mod.STEPS_SOURCE_AVG7: f"média de {neat_mod.STEPS_AVG_WINDOW_DAYS} dias",
}
KCAL_PER_STEP_SOURCE_LABELS: Final[Mapping[str, str]] = {
    neat_mod.KCAL_PER_STEP_SOURCE_INFORMED: "informado",
    neat_mod.KCAL_PER_STEP_SOURCE_DEFAULT: "padrão por peso e altura",
}


def neat_label(parts: Any) -> Optional[str]:
    """"8.000 passos (do dia) × 0,0295 kcal/passo (padrão por peso e altura) = 236 kcal"; `None` fora do NEAT. Só
    formatação: os números vêm de `energy_expenditure.NeatParts`."""
    if parts is None:
        return None
    coef = f"{parts.kcal_per_step:.4f}".replace(".", ",")
    coef_origem = KCAL_PER_STEP_SOURCE_LABELS.get(parts.kcal_per_step_source, parts.kcal_per_step_source)
    if parts.neat_kcal is None:  # sem passos: só o coeficiente efetivo
        return f"{coef} kcal/passo ({coef_origem}, {ENERGY_NATURE_LABELS[neat_mod.NEAT_COEFFICIENT_NATURE]})"
    passos = f"{parts.steps:,.0f}".replace(",", ".")
    origem = NEAT_STEPS_SOURCE_LABELS.get(parts.steps_source, parts.steps_source)
    texto = f"{passos} passos ({origem}) × {coef} kcal/passo ({coef_origem}, {ENERGY_NATURE_LABELS[neat_mod.NEAT_COEFFICIENT_NATURE]}) = {parts.neat_kcal:.0f} kcal"
    for parcela in getattr(parts, "activity_parcels", ()) or ():
        rotulo = TDEE_BREAKDOWN_PART_LABELS.get(parcela.get("code"), parcela.get("code"))
        natureza = ENERGY_NATURE_LABELS.get(parcela.get("energy_nature"), parcela.get("energy_nature"))
        if parcela.get("rest_not_discounted"):
            detalhe = "repouso não descontado: sem duração"
        elif parcela.get("energy_nature") == neat_mod.ENERGY_NATURE_GROSS:
            detalhe = f"{parcela.get('gross_kcal') or 0:.0f} kcal − {parcela.get('resting_discount_kcal') or 0:.0f} kcal de repouso"
        else:
            detalhe = "sem desconto"
        estimada = parcela.get("met") is not None  # #643: força pela densidade
        if estimada:
            rotulo = STRENGTH_MODEL_PART_LABEL
        texto += f"; {rotulo}: {parcela.get('kcal') or 0:.0f} kcal ({natureza}, {detalhe})"
        if estimada:
            texto += f". {strength_model_label(parcela)}"
    return texto


SESSION_KIND_LABELS: Final[Mapping[SessionKind, str]] = {
    SessionKind.VIGOROUS: "Musculação vigorosa",
    SessionKind.SQUAT_DEADLIFT: "Agachamento / levantamento terra",
    SessionKind.MULTIPLE_EXERCISES: "Múltiplos exercícios",
    SessionKind.CIRCUIT: "Circuito",
}

# Natureza, não proveniência: "manual" × "Intervals" é rótulo de
# `domain/calories_source.py` (L0), nunca deste pacote.
TRAINING_KCAL_NATURE_LABELS: Final[Mapping[TrainingKcalNature, str]] = {
    TrainingKcalNature.REPORTED: "Informada",
    TrainingKcalNature.MET: "Estimada por MET",
}

MEAL_NATURE_LABELS: Final[Mapping[MealNature, str]] = {
    MealNature.DERIVED: "Calculado do catálogo",
    MealNature.ESTIMATED: "Estimado",
    MealNature.USER_ENTERED: "Informado por você",
    MealNature.MIXED: "Misto",
}

# Unidades do item da refeição (L4). As medidas caseiras usam o rótulo da
# própria porção genérica (`meal_math.GENERIC_PORTIONS`).
UNIT_LABELS: Final[Mapping[Unit, str]] = {
    Unit.GRAM: "Gramas (g)",
    Unit.MILLILITER: "Mililitros (ml)",
    Unit.UNIT: "Unidade",
    Unit.PORTION: "Porção",
    **{unidade: porcao.label for unidade, porcao in GENERIC_PORTIONS.items()},
}

BODY_FAT_METHOD_LABELS: Final[Mapping[BodyFatMethod, str]] = {
    BodyFatMethod.BIOIMPEDANCE: "Bioimpedância",
    BodyFatMethod.NAVY: "Circunferências (Marinha dos EUA)",
}

PHASE_KIND_LABELS: Final[Mapping[PhaseKind, str]] = {
    PhaseKind.CUTTING: "Cutting",
    PhaseKind.BULKING: "Bulking",
    PhaseKind.MAINTENANCE: "Manutenção",
    PhaseKind.DIET_BREAK: "Pausa de dieta",
    PhaseKind.REFEED: "Refeed",
}

BREAK_PROTOCOL_LABELS: Final[Mapping[BreakProtocol, str]] = {
    BreakProtocol.NONE: "Sem pausas programadas",
    BreakProtocol.MATADOR: "MATADOR",
    BreakProtocol.ICECAP: "ICECAP",
}

# Catálogo de alimentos (Lote L3a; regras e citações em `catalog`).
FOOD_SOURCE_LABELS: Final[Mapping[FoodSource, str]] = {
    FoodSource.TACO: "TACO 4ª ed.",
    FoodSource.USDA: "USDA FoodData Central",
    FoodSource.OFF: "Open Food Facts",
    FoodSource.FATSECRET: "FatSecret",
    FoodSource.TBCA_MANUAL: "TBCA (digitado)",
    FoodSource.USER: "Cadastro próprio",
    FoodSource.LABEL_PHOTO: "Foto do rótulo",
    FoodSource.AI_ESTIMATE: "Estimativa da IA",
    FoodSource.RECIPE: "Receita",
}

# Origem do alimento na lista (`catalog.food_origin`).
FOOD_ORIGIN_LABELS: Final[Mapping[catalog_mod.FoodOrigin, str]] = {
    catalog_mod.FoodOrigin.LABEL_PHOTO: "Rótulo (IA)",
    catalog_mod.FoodOrigin.BARCODE_OFF: "Código de barras (Open Food Facts)",
    catalog_mod.FoodOrigin.BARCODE: "Código de barras",
    catalog_mod.FoodOrigin.TYPED: "Digitado",
    catalog_mod.FoodOrigin.USDA: "USDA",
    catalog_mod.FoodOrigin.FATSECRET: "FatSecret",
    catalog_mod.FoodOrigin.TACO: "TACO",
    catalog_mod.FoodOrigin.TBCA_MANUAL: "TBCA",
    catalog_mod.FoodOrigin.AI: "IA",
    catalog_mod.FoodOrigin.RECIPE: "Receita",
}

# Tipos de dado do USDA FoodData Central importados (L3b; códigos do FDC em `external_sources`).
USDA_DATA_TYPE_LABELS: Final[Mapping[UsdaDataType, str]] = {
    UsdaDataType.FOUNDATION: "Foundation Foods",
    UsdaDataType.SR_LEGACY: "SR Legacy (Standard Reference)",
}

# Unidade da base da tabela digitada (seletor "valores por ___ g/ml"): só o código, sem "por 100".
TABLE_BASE_UNIT_LABELS: Final[Mapping[Unit, str]] = {Unit.GRAM: "g", Unit.MILLILITER: "ml"}

FOOD_BASIS_LABELS: Final[Mapping[Unit, str]] = {
    Unit.GRAM: f"por {meal_math_mod.PER_100G_REFERENCE:g} g",
    Unit.MILLILITER: f"por {meal_math_mod.PER_100G_REFERENCE:g} ml",
}

# Uso de IA (Lote L5a; features, cota e custo em `ai_usage`).
AI_FEATURE_LABELS: Final[Mapping[AiFeature, str]] = {
    AiFeature.MEAL_PARSE: "Leitura da refeição por IA",
    AiFeature.LABEL_PHOTO: "Leitura do rótulo por foto",
    AiFeature.MEAL_PHOTO: "Leitura da foto do prato",
    AiFeature.PLAN_SUGGESTION: "Sugestão de metas por IA",
}

# O que a cota conta, no plural, para o texto do 429.
_AI_QUOTA_NOUNS: Final[Mapping[AiFeature, str]] = {
    AiFeature.MEAL_PARSE: "leituras de refeição por IA",
    AiFeature.LABEL_PHOTO: "leituras de rótulo por foto",
    AiFeature.MEAL_PHOTO: "análises de foto do prato",
    AiFeature.PLAN_SUGGESTION: "sugestões de metas por IA",
}


# Foto do rótulo (Lote L6; upload, revisão e retenção em `label_photo`).
LABEL_LEGIBILITY_LABELS: Final[Mapping[LabelLegibility, str]] = {
    LabelLegibility.OK: "Tabela legível",
    LabelLegibility.PARTIAL: "Tabela parcialmente legível",
    LabelLegibility.UNREADABLE: "Tabela ilegível",
}

# Foto do prato (#323): origem do item e incerteza principal, como a tela mostra.
MEAL_PHOTO_EVIDENCE_LABELS: Final[Mapping[mp_mod.ItemEvidence, str]] = {
    mp_mod.ItemEvidence.OBSERVED: "Visto na foto",
    mp_mod.ItemEvidence.USER_INFORMED: "Informado por você",
    mp_mod.ItemEvidence.HYPOTHESIS: "Hipótese da IA",
}
MEAL_PHOTO_UNCERTAINTY_LABELS: Final[Mapping[mp_mod.Uncertainty, str]] = {
    mp_mod.Uncertainty.NONE: "Sem incerteza relevante",
    mp_mod.Uncertainty.HIDDEN_PORTION: "Parte do alimento está coberta",
    mp_mod.Uncertainty.PORTION_SCALE: "Tamanho da porção difícil de avaliar",
    mp_mod.Uncertainty.PREPARATION: "Preparo incerto (cru ou cozido, pele, caldo)",
    mp_mod.Uncertainty.ADDED_FAT: "Óleo ou gordura do preparo não visível",
    mp_mod.Uncertainty.IDENTITY: "Alimento incerto",
    mp_mod.Uncertainty.INEDIBLE_PARTS: "Osso, casca ou sobra no peso",
}

# Norma do rótulo nutricional, citada no prompt da leitura da foto (interpolada, nunca escrita à mão).
LABEL_REGULATION_REFERENCE: Final[str] = "RDC nº 429/2020 e IN nº 75/2020 da Anvisa"

# Leitura da refeição por IA (Lote L5b, `meal_parse`): a decisão do casamento de cada item.
MEAL_PARSE_MATCH_STATUS_LABELS: Final[Mapping[MatchStatus, str]] = {
    MatchStatus.SELECTED: "Encontrado no catálogo",
    MatchStatus.CHOICE: "Escolha o alimento",
    MatchStatus.ESTIMATED: "Estimado pela IA",
    MatchStatus.UNMATCHED: "Não encontrado no catálogo",
}


def days_label(days: int) -> str:
    """`1 dia`, `30 dias`: o prazo do dono, no texto para a pessoa."""
    return f"{days} dia" if days == 1 else f"{days} dias"


def ai_quota_exceeded_label(feature: Any) -> str:
    """Texto do 429 da feature, com a cota do dono (`ai_usage.DAILY_QUOTA`)."""
    codigo = ai_usage_mod.normalize_feature(feature)
    return (
        f"Limite de {ai_usage_mod.DAILY_QUOTA[codigo]} {_AI_QUOTA_NOUNS[codigo]} por dia atingido. "
        "Tente de novo amanhã."
    )


@dataclass(frozen=True)
class Rdc429Field:
    """Campo da tabela nutricional (RDC 429/2020): código estável, rótulo e unidade."""

    code: str
    label: str
    unit: str
    required: bool

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "label": self.label, "unit": self.unit, "required": self.required}


# Ordem e nomes da tabela obrigatória (por 100 g/ml e por porção) + campos da porção.
RDC429_FIELDS: Final[tuple[Rdc429Field, ...]] = (
    Rdc429Field("serving_size", "Porção", "g ou ml", True),
    Rdc429Field("household_measure", "Medida caseira", "texto", True),
    Rdc429Field("servings_per_package", "Porções por embalagem", "n", False),
    Rdc429Field("energy_kcal", "Valor energético", "kcal", True),
    Rdc429Field("energy_kj", "Valor energético", "kJ", False),
    Rdc429Field("carbohydrates_g", "Carboidratos", "g", True),
    Rdc429Field("total_sugars_g", "Açúcares totais", "g", True),
    Rdc429Field("added_sugars_g", "Açúcares adicionados", "g", True),
    Rdc429Field("protein_g", "Proteínas", "g", True),
    Rdc429Field("total_fat_g", "Gorduras totais", "g", True),
    Rdc429Field("saturated_fat_g", "Gorduras saturadas", "g", True),
    Rdc429Field("trans_fat_g", "Gorduras trans", "g", True),
    Rdc429Field("fiber_g", "Fibras alimentares", "g", True),
    Rdc429Field("sodium_mg", "Sódio", "mg", True),
)


def labels_by_code(mapping: Mapping[Any, str]) -> dict[str, str]:
    """`{Enum: rótulo}` -> `{código: rótulo}` para exportar (chave sem `.value`,
    como o nível da escala de fome, vira texto)."""
    return {str(getattr(chave, "value", chave)): rotulo for chave, rotulo in mapping.items()}


# ---------------------------------------------------------------------------
# Plano do aluno e limitações (Lote L2b)
# ---------------------------------------------------------------------------

PLAN_STATE_LABELS: Final[Mapping[PlanState, str]] = {
    PlanState.DRAFT: "Rascunho",
    PlanState.CURRENT: "Vigente",
    PlanState.SUPERSEDED: "Substituído",
}

# Check-in semanal (N7): veredito e estado da proposta, com o texto que a tela mostra.
CHECKIN_VERDICT_LABELS: Final[Mapping[CheckinVerdict, str]] = {
    CheckinVerdict.ON_TRACK: "No ritmo",
    CheckinVerdict.SLOW: "Abaixo do ritmo esperado",
    CheckinVerdict.FAST: "Acima do ritmo esperado",
    CheckinVerdict.ABOVE_BAND: "Peso acima da banda de manutenção",
    CheckinVerdict.BELOW_BAND: "Peso abaixo da banda de manutenção",
    CheckinVerdict.INCONCLUSIVE: "Inconclusivo",
    CheckinVerdict.GOAL_REACHED: "Objetivo do plano atingido",
}

CHECKIN_STATUS_LABELS: Final[Mapping[CheckinStatus, str]] = {
    CheckinStatus.PROPOSED: "Aguardando sua resposta",
    CheckinStatus.ACCEPTED: "Aceito",
    CheckinStatus.DECLINED: "Recusado",
    CheckinStatus.EXPIRED: "Expirado",
    CheckinStatus.INFORMATIVE: "Sem mudança de metas",
}

# O que as metas "antes e depois" da proposta representam (`weekly_checkin.SCOPE_*`).
CHECKIN_SCOPE_LABELS: Final[Mapping[str, str]] = {
    wc_mod.SCOPE_REST_DAY: "Dia sem treino",
    wc_mod.SCOPE_CYCLE_AVERAGE: f"Média dos {DAYS_PER_WEEK} dias do ciclo",
    wc_mod.SCOPE_WEEK_AVERAGE: "Média da semana",
}

# Campos do plano, para os códigos `<prefixo>:<campo>` (faixa, código inválido,
# campo de outra estratégia).
PLAN_FIELD_LABELS: Final[Mapping[str, str]] = {
    "strategy": "Estratégia",
    ps_mod.FIELD_ADVANCED: "Nível avançado",
    "protein_g_per_kg": "Proteína (g/kg)",
    "fat_kcal_share": "Gordura (% das kcal)",
    "weekly_rate_share": "Ritmo de perda semanal",
    "surplus_share": "Superávit",
    "carb_min_g_per_kg": "Carboidrato mínimo (g/kg)",
    "meals_per_day": "Refeições por dia",
    "goal_body_fat_percent": "% de gordura alvo",
    "goal_weight_kg": "Peso-alvo",
    "bmr_formula": "Fórmula da TMB",
    "tdee_mode": "Gasto do treino",
    "activity_level": "Nível de atividade",
    plan_mod.FIELD_ACTIVITY_FACTOR: "Fator de atividade informado",
    plan_mod.FIELD_KCAL_PER_STEP: "kcal por passo",
    wbal_mod.FIELD_WEEKLY_BALANCE: "equilíbrio semanal",
    wbal_mod.FIELD_WEEKLY_BALANCE_FLOOR: "piso diário do equilíbrio semanal",
    wbal_mod.FIELD_WEEKLY_BALANCE_CAP: "teto diário do equilíbrio semanal",
    manual_mod.FIELD_PROTEIN: "Proteína (g)",
    manual_mod.FIELD_CARB: "Carboidrato (g)",
    manual_mod.FIELD_FAT: "Gordura (g)",
    manual_mod.FIELD_KCAL: "Energia do dia (kcal)",
    plan_mod.FIELD_MACRO_PRIORITY: "Prioridade de macros",
    plan_mod.FIELD_MANUAL_TARGETS: "Gramas manuais",
    plan_mod.FIELD_ENERGY_PARAMS: "Parâmetros de energia",
    plan_mod.FIELD_MANUAL_TRAINING_MODE: "Gramas manuais e treino",
    plan_mod.FIELD_CARB_CYCLE_POLICY: "Política do ciclo de carboidrato",
    plan_mod.FIELD_BREAK_PROTOCOL: "Protocolo de diet break",
    plan_mod.FIELD_REFEED_WEEKDAYS: "Dias de refeed",
    plan_mod.FIELD_BALANCE_SHARE: "Ajuste calórico (% do gasto)",
    plan_mod.FIELD_FAT_G_PER_KG: "Gordura (g/kg)",
    plan_mod.FIELD_CALORIE_BALANCE: "Ajuste calórico percentual",
    "maintenance_kcal_adjust": "Ajuste da manutenção (kcal por dia)",
    "manual_macros": "Gramas manuais",
    "cycle_kinds": "Dias de mais e menos gasto",
}


def _percent(share: float) -> str:
    return f"{share:.0%}"


def _decimal(value: float) -> str:
    """Número com vírgula decimal (pt-BR), sem zeros à direita."""
    return f"{value:g}".replace(".", ",")


# Mapa de calor do check-in (#669): faixas, estados e a regra de cada nutriente.
MACRO_BAND_LABELS: Final[Mapping[str, str]] = {wb_mod.BAND_ON_TARGET: "No alvo", wb_mod.BAND_NEAR: "Perto", wb_mod.BAND_OFF: "Longe"}
MACRO_CELL_STATE_LABELS: Final[Mapping[str, str]] = {
    wb_mod.CELL_NO_MEAL: "Sem refeição",
    wb_mod.CELL_INCOMPLETE: "Total incompleto",
    wb_mod.CELL_NO_TARGET: "Sem meta",
}


# Cabeçalho das colunas em tela estreita (360 px).
MACRO_SHORT_LABELS: Final[Mapping[str, str]] = {
    wb_mod.ENERGY_FIELD: "kcal",
    wb_mod.PROTEIN_FIELD: "Prot.",
    wb_mod.CARB_FIELD: "Carb.",
    wb_mod.FAT_FIELD: "Gord.",
    wb_mod.FIBER_FIELD: "Fibra",
}


# Dias fora da média: o que vem depois de "1 dia" / "N dias".
MACRO_EXCLUDED_LABELS: Final[Mapping[str, str]] = {
    wb_mod.CELL_INCOMPLETE: "com total incompleto: há alimento com dado faltando no cadastro",
    wb_mod.CELL_NO_MEAL: "sem refeição",
    wb_mod.CELL_NO_TARGET: "sem meta",
}


def macro_excluded_text(state: str, days: int) -> str:
    return f"{days} {'dia' if days == 1 else 'dias'} {MACRO_EXCLUDED_LABELS[state]}"


def macro_incomplete_text(days: int) -> Optional[str]:
    """Dias que entraram com a fibra só como mínimo (#678); `None` sem nenhum."""
    if not days:
        return None
    return f"{days} {'dia' if days == 1 else 'dias'} com alimento sem fibra informada: o valor é o mínimo"


def macro_rule_text(field: str) -> str:
    no_alvo, perto = wb_mod.band_limits(field)
    if field in wb_mod.MINIMUM_ONLY_FIELDS:
        return f"No alvo a partir de {_percent(no_alvo)} da meta; perto a partir de {_percent(perto)}."
    return f"No alvo até {_percent(no_alvo)} para mais ou para menos; perto até {_percent(perto)}."


def macro_heatmap_public(heatmap: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """O retorno de `weekly_budget.macro_heatmap` com os rótulos, o texto da regra e a legenda."""
    if heatmap is None:
        return None
    nomes = {campo.code: campo.label for campo in RDC429_FIELDS}

    def estado(item: dict[str, Any]) -> dict[str, Any]:
        return {**item, "state_label": MACRO_CELL_STATE_LABELS.get(item["state"])}

    return {
        **heatmap,
        "nutrients": [
            {
                **n,
                "label": nomes[n["field"]],
                "short_label": MACRO_SHORT_LABELS[n["field"]],
                "rule_text": macro_rule_text(n["field"]),
                "incomplete_text": macro_incomplete_text(n["incomplete_days"]),
                "excluded": [{**e, "label": macro_excluded_text(e["state"], e["days"])} for e in n["excluded"]],
            }
            for n in heatmap["nutrients"]
        ],
        "days": [{**estado(dia), "cells": [estado(c) for c in dia["cells"]]} for dia in heatmap["days"]],
        "legend": [{"status": faixa, "label": MACRO_BAND_LABELS[faixa]} for faixa in wb_mod.BANDS],
    }


# Código de limitação/clamp/erro -> texto exibido. Número no texto vem do dono.
LIMITATION_LABELS: Final[Mapping[str, str]] = {
    # Receita (L37): erros e limitações do motor; os três `recipe_ingredient_*` são da rota (`nutrition_recipes`).
    recipe_mod.ERR_NO_INGREDIENTS: "A receita precisa de ao menos um ingrediente.",
    recipe_mod.ERR_TOO_MANY_INGREDIENTS: "Ingredientes demais na receita.",
    recipe_mod.ERR_INVALID_FINAL_WEIGHT: "Peso final da receita inválido.",
    recipe_mod.ERR_FINAL_WEIGHT_REQUIRED_ML: "Informe o peso final pronto: há ingrediente em ml e a soma em gramas não vale como peso.",
    recipe_mod.ERR_YIELD_IMPLAUSIBLE: "Rendimento implausível: confira o peso final e os ingredientes.",
    recipe_mod.LIMIT_RAW_WEIGHT_EXCLUDES_ML: "Receita gravada antes do cálculo com líquidos: salve de novo para recalcular o peso cru e o rendimento.",
    recipe_mod.LIMIT_RAW_WEIGHT_ASSUMES_ML_DENSITY: (
        f"Líquidos convertidos a {meal_math_mod.DEFAULT_DENSITY_G_PER_ML:g} g/ml no peso cru (o cadastro não tem densidade)."
    ),
    recipe_mod.ERR_OVERRIDE_FIELD: "Há nutriente que não pode ser editado na receita.",
    recipe_mod.ERR_INGREDIENT_NOT_FOUND: "Ingrediente não encontrado.",
    recipe_mod.ERR_INGREDIENT_IS_RECIPE: "Receita não pode ser ingrediente de outra receita.",
    recipe_mod.ERR_INGREDIENT_PORTION_NOT_FOUND: "Porção não encontrada para o ingrediente.",
    recipe_mod.ERR_PUBLISH_ARCHIVED: "Receita arquivada não pode ser publicada.",
    "food_is_recipe": "Receita se edita pela tela de receita.",
    recipe_mod.ERR_PUBLISH_NAME_REQUIRED: "A receita precisa de nome para ser publicada.",
    recipe_mod.ERR_PUBLISH_FINAL_WEIGHT_REQUIRED: "A receita precisa do peso final para ser publicada.",
    recipe_mod.ERR_PUBLISH_NO_INGREDIENTS: "A receita precisa de ao menos um ingrediente para ser publicada.",
    recipe_mod.ERR_PUBLISH_INVALID_VALUES: "Os valores por 100 g da receita estão fora das regras do catálogo.",
    recipe_mod.ERR_PUBLIC_EDIT_FORBIDDEN: "Receita pública só é editada por quem administra o catálogo.",
    recipe_mod.ERR_VERSION_CONFLICT: "Outra edição da receita foi salva ao mesmo tempo. Tente de novo.",
    # Dado do sujeito (o 422 do preview lista estes).
    bmr_mod.LIMIT_MISSING_SEX: "Sexo não informado no perfil.",
    bmr_mod.LIMIT_SEX_OTHER_REQUIRES_FFM: "Sexo \"Outro\" exige a massa livre de gordura (bioimpedância) para a TMB.",
    bmr_mod.LIMIT_MISSING_HEIGHT: "Altura ausente ou fora da faixa no perfil.",
    bmr_mod.LIMIT_MISSING_WEIGHT: "Nenhum peso registrado até o dia.",
    bmr_mod.LIMIT_MISSING_AGE: "Data de nascimento ausente no perfil.",
    bmr_mod.LIMIT_MISSING_FFM: "Massa livre de gordura indisponível (bioimpedância ou %G).",
    bmr_mod.LIMIT_FFM_STALE: f"Massa livre de gordura com mais de {bmr_mod.FFM_FRESHNESS_MAX_DAYS} dias.",
    ee_mod.LIMIT_MISSING_ACTIVITY_LEVEL: "Nível de atividade não informado (perfil ou plano).",
    ee_mod.LIMIT_ADAPTIVE_ESTIMATE_MISSING: "Sem estimativa de gasto adaptativo para o dia (falta a taxa metabólica basal).",
    strategy_mod.LIMIT_MISSING_FAT_MASS: (
        "Massa gorda indisponível: o cutting precisa de %G (bioimpedância ou pescoço e cintura na fita)."
    ),
    macros_mod.LIMIT_MISSING_PROTEIN_BASIS: "Sem a base da proteína (peso ou massa livre de gordura).",
    # Derivadas.
    ee_mod.LIMIT_MISSING_BMR: "TMB não calculável.",
    ee_mod.LIMIT_NEAT_STEPS_MISSING: (
        f"Modo NEAT sem nenhum registro de passos no dia nem nos {neat_mod.STEPS_AVG_WINDOW_DAYS} dias anteriores: "
        "a meta não é publicada."
    ),
    ee_mod.LIMIT_NEAT_STEPS_AVG7: (
        f"Sem passos no dia: o gasto usa a média dos últimos {neat_mod.STEPS_AVG_WINDOW_DAYS} dias registrados."
    ),
    wbal_mod.LIMIT_WEEKLY_BALANCE_INFEASIBLE: (
        "Equilíbrio semanal: o piso e o teto escolhidos não deixam fechar a meta da semana; os dias ficam no limite."
    ),
    wbal_mod.LIMIT_WEEKLY_BALANCE_INCOMPLETE_WEEK: "Equilíbrio semanal calculado com menos de 7 dias.",
    wbal_mod.LIMIT_WEEKLY_BALANCE_NO_FORECAST: (
        "Equilíbrio semanal sem previsão dos treinos futuros: o Modelo ativo não tem o dia da semana em todos os slots."
    ),
    wbal_mod.LIMIT_WEEKLY_BALANCE_FORECAST_UNAVAILABLE: (
        "Equilíbrio semanal sem previsão dos treinos futuros: não foi possível ler o Modelo ativo agora."
    ),
    wbal_mod.LIMIT_WEEKLY_BALANCE_UNAVAILABLE: "Equilíbrio semanal indisponível: um dia da semana está sem gasto calculado.",
    wbal_mod.LIMIT_WEEKLY_DEFICIT_NO_PRESCRIBED: (
        "Sem déficit prescrito: o plano não é de corte por ritmo, ou faltam peso ou massa gorda."
    ),
    wbal_mod.LIMIT_WEEKLY_DEFICIT_FEW_COMPLETE_DAYS: (
        f"Déficit executado só com {wb_mod.MIN_LOGGED_DAYS_FOR_WEEK} dias completos ou mais no diário."
    ),
    wbal_mod.LIMIT_WEEKLY_DEFICIT_PARTIAL_WEEK: "Déficit das metas estimado pela média dos dias com meta × 7.",
    ee_mod.LIMIT_NEAT_KCAL_PER_STEP_MISSING: "Sem kcal por passo: informe o número ou registre peso e altura.",
    strategy_mod.LIMIT_MISSING_TDEE: "Gasto total (TDEE) não calculável.",
    strategy_mod.LIMIT_MISSING_BMR_FOR_FLOOR: "Sem TMB para aplicar o piso de ingestão do cutting.",
    macros_mod.LIMIT_MISSING_KCAL: "Alvo calórico não calculável.",
    macros_mod.LIMIT_KCAL_BELOW_PROTEIN_AND_FAT: "As kcal do dia não cobrem a proteína e a gordura: carboidrato zerado.",
    macros_mod.LIMIT_CARB_BELOW_MIN: "Carboidrato abaixo do mínimo do bulking.",
    # Treino do dia.
    ee_mod.LIMIT_NO_TRAINING_KCAL: "Dia de treino sem kcal nem duração: o treino não entrou no gasto.",
    ee_mod.LIMIT_AUTO_REQUIRES_PROFILE_LEVEL: (
        "O modo automático precisa do nível de atividade no seu perfil: é com ele que o gasto é estimado quando o "
        "Intervals não está sincronizado. Preencha o nível no perfil e salve o plano de novo."
    ),
    ee_mod.LIMIT_TRAINING_PARTIALLY_ESTIMATED: "Treino parcialmente estimado: há sessão com a kcal estimada.",
    ee_mod.LIMIT_POSSIBLE_DOUBLE_COUNT: (
        "Possível treino em duplicidade (início e duração parecidos): os dois entraram no gasto; exclua um se for o mesmo."
    ),
    ee_mod.LIMIT_ACTIVITY_WITHOUT_KCAL: "Atividade do Intervals sem kcal: não entrou no gasto (a kcal não é estimada).",
    ee_mod.LIMIT_REST_NOT_DISCOUNTED: (
        "Treino ou atividade sem duração: o repouso da sessão não foi descontado e a kcal entrou como veio."
    ),
    dt_mod.LIMIT_TRAINING_UNKNOWN_FUTURE_DAY: "Dia futuro: o treino ainda não aconteceu e não entrou no gasto.",
    dt_mod.LIMIT_TRAINING_PLANNED: "Treino previsto: o gasto do dia já conta o treino marcado ou programado; o realizado o substitui.",
    dt_mod.LIMIT_TRAINING_PLANNED_HISTORY_SHORT: (
        "Treino previsto sem histórico suficiente de dias de treino: a meta de hoje não subiu."
    ),
    dt_mod.ERR_PLANNED_TRAINING_NOT_TODAY: "Só dá para marcar o treino previsto no dia de hoje.",
    dt_mod.ERR_PLANNED_TRAINING_NO_TEMPLATE: "Sem Modelo de treino ativo: não há treino previsto para marcar.",
    dt_mod.ERR_PLANNED_TRAINING_NO_ESTIMATE: "O próximo treino do Modelo não tem tempo de força estimado (descanso, só cardio ou sem exercícios).",
    # Ciclo de carbo (L8).
    dt_mod.LIMIT_WEEK_FLAGS_REQUIRED_FOR_CYCLE: "O ciclo de carbo precisa dos dias de treino da semana.",
    cc_mod.LIMIT_WEEK_NOT_SEVEN_DAYS: "A semana do ciclo de carbo precisa ter sete dias.",
    cc_mod.LIMIT_CARB_FLOOR_PREVENTS_CYCLE: "O piso de carboidrato impede o ciclo nesta semana.",
    cc_mod.LIMIT_TARGET_NOT_COMPUTABLE: "Meta não calculável.",
    cc_mod.LIMIT_FAT_COMPENSATION_INFEASIBLE: (
        "A compensação com gordura não fecha neste plano: a gordura do dia alto ficaria abaixo do mínimo ou a do "
        "dia baixo acima do máximo. Reduza a oscilação do ciclo ou ajuste a gordura base."
    ),
    cc_mod.LIMIT_FAT_COMPENSATION_CARB_LIMITED: (
        "A compensação com gordura limitou a oscilação do carboidrato neste dia para a gordura ficar dentro da faixa "
        "recomendada da estratégia. A energia e a proteína do dia não mudam."
    ),
    cc_mod.LIMIT_FAT_COMPENSATION_IGNORED_MANUAL: (
        "Com gramas manuais, a compensação pela gordura não se aplica: o ciclo varia as calorias."
    ),
    cc_mod.LIMIT_FAT_COMPENSATION_CYCLE_SKIPPED: "gordura base fora da faixa da estratégia: ciclo não aplicado neste dia",
    cc_mod.LIMIT_FAT_COMPENSATION_TARGET_NOT_CLOSED: (
        "A meta base não fecha em calorias, proteína, carboidrato e gordura; a compensação com gordura não pode ser aplicada."
    ),
    # %G.
    bc_mod.LIMIT_BODY_FAT_MISSING: "Sem % de gordura (bioimpedância ou fita).",
    cc_mod.ERR_INVALID_DAY_MAP: "Escolha de dias do ciclo de carbo inválida: esperado um mapa dia da semana → tipo.",
    cc_mod.ERR_CYCLE_ALL_DAYS_SAME_EXTREME: (
        "Com os sete dias altos (ou os sete baixos) não há ciclo: marque ao menos um dia de outro tipo."
    ),
    # Prioridade de macros (N1).
    macros_mod.ERR_INVALID_MACRO_PRIORITY: "Prioridade de macros inválida.",
    # Períodos com data de refeed/diet break (#385 L93c2).
    phases_mod.ERR_PHASE_PERIOD_KIND_INVALID: "Tipo de período inválido: use refeed ou diet break.",
    phases_mod.ERR_PHASE_PERIOD_END_BEFORE_START: "A data final vem antes da inicial.",
    phases_mod.ERR_REFEED_PERIOD_TOO_LONG: f"O refeed dura no máximo {phases_mod.MAX_REFEED_PERIOD_DAYS} dias.",
    phases_mod.ERR_DIET_BREAK_PERIOD_TOO_LONG: (
        f"O diet break dura no máximo {phases_mod.MAX_DIET_BREAK_PERIOD_DAYS} dias."
    ),
    phases_mod.ERR_PHASE_PERIOD_OVERLAP: "Já existe um período de refeed ou diet break ativo nessas datas.",
    "phase_period_cancelled": "Este período foi cancelado: não dá para mudar a resposta sobre o treino.",
    "user_not_found": "Usuário não encontrado.",
    # Projeção até o alvo (N1).
    phases_mod.REASON_MISSING_WEIGHT: "Sem peso atual para projetar.",
    phases_mod.REASON_MISSING_BODY_FAT: "Sem % de gordura atual válido para projetar o alvo de gordura.",
    phases_mod.REASON_MISSING_TARGET: "Defina o peso-alvo ou o % de gordura alvo.",
    phases_mod.REASON_TWO_TARGETS: "Defina só um alvo: peso ou % de gordura.",
    phases_mod.REASON_INVALID_TARGET: "Alvo fora da faixa plausível.",
    phases_mod.REASON_MISSING_RATE: "Sem ritmo semanal válido (dentro da faixa da estratégia) para projetar.",
    phases_mod.REASON_MISSING_TARGET_WEIGHT: "Não foi possível calcular o peso em que o alvo de gordura se cumpre.",
    phases_mod.REASON_BEYOND_HORIZON: "Nesse ritmo o alvo fica além do horizonte da projeção.",
    phases_mod.REASON_CURVE_OBSERVED_RATE_MISSING: "Sem ritmo observado do peso (faltam pesagens) para traçar a curva real.",
    phases_mod.REASON_CURVE_OBSERVED_RATE_ZERO: "O peso está estável: no ritmo observado não chega ao alvo.",
    phases_mod.REASON_CURVE_OBSERVED_RATE_AWAY: "O peso está indo no sentido contrário ao alvo: no ritmo observado não chega lá.",
    phases_mod.REASON_CURVE_PLAN_UNAVAILABLE: "Sem projeção pelo ritmo do plano.",
    phases_mod.WARN_PLAN_CHANGED_IN_WINDOW: "O plano mudou dentro da janela do ritmo real: o ritmo pode não refletir o plano vigente.",
    phases_mod.WARN_EXECUTION_DIVERGES: (
        "Você comeu nos últimos dias bem diferente da média da janela: o ritmo real pode não se repetir daqui para frente."
    ),
    phases_mod.REASON_START_WRONG_SIDE: "O ponto de partida está do lado errado do alvo: o percentual do caminho não se aplica.",
    phases_mod.REASON_RATE_OUTSIDE_RANGE: (
        "O ritmo que o plano implica está fora da faixa recomendada da estratégia; a projeção usa o ritmo do plano."
    ),
    phases_mod.REASON_TREND_PAST_TARGET_WEIGHT: (
        "A tendência do peso já chegou ao peso-alvo; o alvo de gordura depende da próxima medida de composição."
    ),
    phases_mod.REASON_LEAN_MASS_CONSTANT: (
        "Estimativa mínima: supõe a massa livre de gordura atual constante; o prazo real tende a ser maior."
    ),
    phases_mod.REASON_MISSING_START: "Sem o ponto de partida: o percentual do caminho não pode ser calculado.",
    phases_mod.REASON_TARGET_AGAINST_STRATEGY: "O alvo está no sentido contrário ao da estratégia.",
    phases_mod.REASON_TARGET_MOVES_WITHOUT_STRATEGY: "A manutenção não move o peso: o alvo está distante do atual.",
    # Clamps do cutting (decisão D-B).
    strategy_mod.CLAMP_MAX_DEFICIT_SHARE: (
        f"Déficit limitado a {_percent(strategy_mod.CUT_MAX_DEFICIT_SHARE)} do gasto total."
    ),
    strategy_mod.CLAMP_MAX_SURPLUS_SHARE: (
        f"Superávit limitado a {_percent(strategy_mod.BALANCE_SURPLUS_MAX_SHARE)} do gasto total."
    ),
    # Tetos diários na meta final (#385 §8).
    strategy_mod.LIMIT_DAILY_DEFICIT_CAPPED: (
        f"Meta do dia elevada: nenhum dia tem déficit maior que {_percent(strategy_mod.CUT_MAX_DEFICIT_SHARE)} "
        "do gasto previsto do dia (o carboidrato foi ajustado)."
    ),
    macros_mod.LIMIT_DAILY_SURPLUS_CAPPED: (
        f"Meta do dia reduzida: nenhum dia tem superávit maior que {_percent(strategy_mod.BALANCE_SURPLUS_MAX_SHARE)} "
        "do gasto previsto do dia (o carboidrato foi ajustado)."
    ),
    macros_mod.LIMIT_WEEKLY_BUDGET_ADJUSTED: (
        "O ajuste ao limite diário mudou a meta deste dia; o total da semana difere do planejado nessa diferença."
    ),
    cc_mod.LIMIT_CYCLE_AMPLITUDE_REDUCED: (
        f"Ciclo de carboidrato suavizado: com a variação cheia o dia baixo passaria do déficit de "
        f"{_percent(strategy_mod.CUT_MAX_DEFICIT_SHARE)} (ou o dia alto do superávit de "
        f"{_percent(strategy_mod.BALANCE_SURPLUS_MAX_SHARE)}) do gasto do dia; a variação foi reduzida até caber."
    ),
    cc_mod.LIMIT_DAILY_LIMIT_CONFLICT: (
        "Conflito: a meta do dia passa do limite diário de déficit ou superávit e só caberia mexendo nas gramas "
        "configuradas (proteína, gordura ou gramas manuais). Revise o plano."
    ),
    strategy_mod.CLAMP_MIN_INTAKE_BMR_MULTIPLE: "Ingestão elevada ao piso do cutting (TMB).",
    strategy_mod.CLAMP_MIN_KCAL_BLOCK: "Ingestão elevada ao piso de energia (TMB).",
    # Entrada do plano.
    plan_mod.NOTE_TEMPLATE_NOT_ASSIGNED: "Você não tem Modelo de treino atribuído: marque os dias à mão.",
    plan_mod.NOTE_TEMPLATE_WITHOUT_WEEKDAYS: (
        "O Modelo não define os dias da semana dos treinos: marque os dias à mão."
    ),
    plan_mod.NOTE_TEMPLATE_NO_CYCLE: (
        "As sessões do Modelo têm tempo e gasto planejados parecidos (até "
        f"{cc_mod.TEMPLATE_CYCLE_TOLERANCE_SHARE:.0%} da média da semana): não há dia de mais ou menos gasto para marcar."
    ),
    dt_mod.LIMIT_MANUAL_TARGETS_IGNORE_PHASE: (
        "Pausa ou refeed: as gramas manuais continuam as mesmas (a fase não as altera)."
    ),
    plan_mod.ERR_CYCLE_KCAL_BELOW_MIN: (
        f"Num dia do ciclo a energia fica abaixo do mínimo seguro ({manual_mod.KCAL_BLOCK_MIN:.0f} kcal). Não pode ser salvo."
    ),
    plan_mod.ERR_CYCLE_KCAL_ABOVE_MAX: (
        f"Num dia do ciclo a energia passa do máximo aceito ({manual_mod.KCAL_BLOCK_MAX:.0f} kcal). Não pode ser salvo."
    ),
    plan_mod.WARN_CYCLE_KCAL_BELOW_BMR: "Num dia do ciclo a energia fica abaixo da taxa metabólica basal. Salva, mas confira.",
    plan_mod.WARN_CYCLE_PARTIAL_WEEK: (
        "Publicando fora da segunda-feira, os dias que já passaram não entram e não há compensação: a média da "
        "semana só fecha em semana completa do mesmo plano."
    ),
    plan_mod.REASON_MANUAL_AGAINST_STRATEGY: (
        "As gramas manuais vão contra a estratégia (superávit no cutting ou déficit no bulking): sem projeção."
    ),
    plan_mod.REASON_MANUAL_MISSING_FAT_MASS: (
        "Sem massa gorda (% de gordura) não dá para derivar o ritmo das gramas manuais: registre um % de gordura."
    ),
    plan_mod.REASON_TDEE_WITHOUT_TRAINING: (
        "Sem treino registrado nos últimos dias, o gasto usado na projeção é o da base sem treino."
    ),
    plan_mod.REASON_MANUAL_MISSING_TDEE: "Sem o gasto total (TDEE) não dá para derivar o ritmo das gramas manuais.",
    plan_mod.NOTE_TEMPLATE_PARTIAL_WEEKDAYS: (
        "Só alguns slots do Modelo têm dia da semana: marque os dias à mão."
    ),
    plan_mod.ERR_DRAFT_LIMIT: "Você atingiu o limite de rascunhos: apague um para criar outro.",
    plan_mod.ERR_MANUAL_REQUIRES_WEIGHT: "Para salvar gramas manuais, registre seu peso: sem ele o motor não confere as faixas em g/kg.",
    # Ajuste calórico percentual (#372).
    plan_mod.ERR_BALANCE_WITH_MANUAL: (
        "O ajuste calórico percentual e as gramas manuais não valem juntos: escolha um dos dois."
    ),
    plan_mod.ERR_FAT_G_PER_KG_WITH_BALANCE_OR_MANUAL: (
        "A gordura em g/kg do plano não vale junto com o ajuste calórico percentual (que já traz a gordura em g/kg) "
        "nem com as gramas manuais: use só um deles."
    ),
    plan_mod.ERR_FAT_G_PER_KG_WITH_PRIORITY: (
        "Com a gordura em g/kg a divisão dos macros fica fixa e a prioridade de macros não se aplica: "
        "volte a prioridade para a equilibrada."
    ),
    plan_mod.ERR_BALANCE_WITH_PRIORITY: (
        "Com o ajuste calórico percentual a gordura fica em g/kg e a prioridade de macros não se aplica: "
        "volte a prioridade para a equilibrada."
    ),
    plan_mod.ERR_BALANCE_REQUIRES_WEIGHT: (
        "Registre seu peso: sem ele a proteína e a gordura em g/kg não são calculadas e o plano não pode ser publicado."
    ),
    plan_mod.ERR_BALANCE_REQUIRES_TDEE: (
        "Sem o gasto do dia a meta calórica não tem base: complete os dados do gasto para publicar o plano."
    ),
    strategy_mod.LIMIT_BALANCE_SHARE_IGNORED_MAINTENANCE: (
        "Na manutenção o ajuste percentual não se aplica: a meta segue o gasto do dia."
    ),
    dt_mod.LIMIT_FAT_COMPENSATION_IGNORED_FAT_G_PER_KG: (
        "Com a gordura em g/kg, a compensação pela gordura não se aplica: o ciclo varia as calorias pelo carboidrato."
    ),
    dt_mod.LIMIT_BALANCE_SHARE_IGNORED_PHASE: (
        "Pausa de dieta ou refeed: o percentual não se aplica neste dia; proteína e gordura seguem em g/kg."
    ),
    plan_mod.WARN_BALANCE_WITH_CYCLE: (
        "Com o ciclo de carboidratos, os dias alto e baixo variam as calorias em torno da meta do percentual; "
        "proteína e gordura seguem em g/kg."
    ),
    f"{strategy_mod.LIMIT_PARAM_OUT_OF_RANGE}:{plan_mod.FIELD_BALANCE_SHARE}": (
        "Ajuste calórico (% do gasto): informe um valor acima de zero e até o máximo da estratégia."
    ),
    # Janelas de recálculo.
    dt_mod.ERR_DATE_FROM_FROZEN: (
        f"Dias com mais de {dt_mod.TARGET_FREEZE_LAG_DAYS - 1} dia(s) no passado já estão congelados e não são recalculados."
    ),
    dt_mod.ERR_DATE_TO_BEFORE_DATE_FROM: "A data final vem antes da inicial.",
    dt_mod.ERR_RANGE_TOO_LONG: f"Intervalo maior que {dt_mod.TARGET_RECOMPUTE_MAX_DAYS} dias.",
    # Catálogo de alimentos (L3a).
    catalog_mod.ERR_INVALID_BASIS: (
        f"Base da tabela inválida: use {' ou '.join(base.value for base in catalog_mod.FOOD_BASES)}."
    ),
    catalog_mod.ERR_INVALID_NAME: "Informe o nome do alimento.",
    catalog_mod.ERR_INVALID_SOURCE: "Fonte de alimento desconhecida.",
    catalog_mod.ERR_INVALID_PORTION_AMOUNT: (
        f"A porção precisa ser maior que zero e até {catalog_mod.PORTION_AMOUNT_MAX:g} na base do alimento (g ou ml)."
    ),
    catalog_mod.ERR_SOURCE_READ_ONLY: (
        "Alimento de tabela publicada ou de base externa: não é editável. Cadastre um alimento novo com os "
        "valores que quiser."
    ),
    # Fontes externas (L3b).
    ext_mod.ERR_INVALID_BARCODE: (
        f"Código de barras inválido: informe os {', '.join(str(n) for n in ext_mod.GTIN_LENGTHS[:-1])} ou "
        f"{ext_mod.GTIN_LENGTHS[-1]} dígitos do EAN/GTIN, com o dígito verificador."
    ),
    ext_mod.ERR_OFF_DAILY_LIMIT: (
        f"Limite de {ext_mod.OFF_LOOKUPS_PER_USER_DAY} consultas novas de código de barras por dia atingido. "
        "Produtos já consultados continuam disponíveis; tente de novo amanhã."
    ),
    ext_mod.ERR_FATSECRET_DAILY_LIMIT: (
        f"Limite de {ext_mod.FATSECRET_IMPORTS_PER_USER_DAY} importações novas da FatSecret por dia atingido. "
        "Alimentos já importados continuam disponíveis; tente de novo amanhã."
    ),
    # Uso de IA (L5a): o 429 de cada feature leva o número (`ai_quota_exceeded_label`).
    ai_usage_mod.ERR_AI_QUOTA_EXCEEDED: "Limite diário de leituras por IA atingido. Tente de novo amanhã.",
    # Foto do rótulo (L6, `label_photo`): upload, worker e revisão da leitura.
    lp_mod.ERR_LABEL_PHOTO_EMPTY: "A foto chegou vazia. Escolha a foto de novo.",
    lp_mod.ERR_LABEL_PHOTO_TOO_LARGE: (
        f"Foto maior que {_decimal(lp_mod.LABEL_PHOTO_MAX_MIB)} MB mesmo depois de reduzida. Tire outra foto, "
        "mais perto da tabela."
    ),
    lp_mod.ERR_LABEL_PHOTO_UNSUPPORTED_TYPE: "Formato de imagem não aceito: a tela envia a foto reduzida em JPEG.",
    lp_mod.ERR_LABEL_PHOTO_INVALID_ENCODING: "A foto chegou corrompida. Escolha a foto de novo.",
    lp_mod.ERR_LABEL_PHOTO_STORAGE_FAILED: "Não foi possível guardar a foto agora. Tente de novo em instantes.",
    lp_mod.ERR_LABEL_PHOTO_DISPATCH_FAILED: (
        "Não foi possível iniciar a leitura do rótulo agora. Tente de novo em instantes."
    ),
    lp_mod.ERR_LABEL_PHOTO_KEY_INVALID: "Foto do rótulo inválida.",
    lp_mod.ERR_LABEL_PHOTO_NOT_FOUND: (
        f"A foto não está mais disponível (as fotos de rótulo ficam guardadas por {lp_mod.LABEL_PHOTO_RETENTION_DAYS} "
        "dias). Envie de novo."
    ),
    lp_mod.ERR_LABEL_READING_INVALID: "A IA devolveu a leitura do rótulo fora do formato. Tente de novo.",
    lp_mod.ERR_LABEL_UNREADABLE: (
        "Não deu para ler a tabela nutricional nesta foto. Tire outra de frente, com a tabela inteira, nítida e "
        "bem iluminada."
    ),
    lp_mod.WARN_LABEL_PARTIAL: "Parte da tabela não ficou legível: confira os campos vazios antes de salvar.",
    lp_mod.WARN_LABEL_BASIS_ASSUMED: (
        f"A foto não mostra se a tabela é {FOOD_BASIS_LABELS[catalog_mod.FOOD_BASES[0]]} ou "
        f"{FOOD_BASIS_LABELS[catalog_mod.FOOD_BASES[1]]}: considerada "
        f"{FOOD_BASIS_LABELS[catalog_mod.DEFAULT_FOOD_BASIS]}. Confira."
    ),
    lp_mod.WARN_LABEL_ENERGY_FROM_KJ: "Valor energético lido só em kJ e convertido para kcal.",
    lp_mod.WARN_LABEL_NAME_MISSING: "O nome do produto não foi lido: digite o nome antes de salvar.",
    # Sugestão de metas por IA (N6, `plan_suggestion`).
    ps_mod.ERR_SUGGESTION_SHAPE: "A resposta da IA não veio na forma esperada.",
    ps_mod.ERR_SUGGESTION_REASON_INVALID: "A resposta da IA trouxe um motivo fora da lista.",
    ps_mod.ERR_SUGGESTION_STOP_REACHED: "A estratégia sugerida já atingiu o % de gordura de parada.",
    ps_mod.ERR_SUGGESTION_NOT_COMPUTABLE: "O motor não calcula a meta desta estratégia com os dados atuais do perfil.",
    ps_mod.ERR_SUGGESTION_TIMEOUT: "A IA demorou demais para responder. Nada mudou no formulário. Tente de novo em instantes.",
    ps_mod.ERR_SUGGESTION_REFUSED: (
        "A sugestão da IA ficou fora das regras do motor e foi descartada. Nada mudou no formulário. Tente de novo."
    ),
    ps_mod.ERR_SUGGESTION_FAILED: "Não foi possível gerar a sugestão agora. Tente de novo em instantes.",
    ps_mod.ERR_SUGGESTION_DISPATCH_FAILED: "Não foi possível iniciar a sugestão agora. Tente de novo em instantes.",
    # Foto do prato (L10, `meal_photo`): upload, worker e revisão da leitura.
    mp_mod.ERR_MEAL_PHOTO_EMPTY: "A foto chegou vazia. Escolha a foto de novo.",
    mp_mod.ERR_MEAL_PHOTO_TOO_LARGE: (
        f"Foto maior que {_decimal(lp_mod.LABEL_PHOTO_MAX_MIB)} MB mesmo depois de reduzida. Tire outra foto."
    ),
    mp_mod.ERR_MEAL_PHOTO_COUNT_INVALID: (
        f"Envie de 1 a {mp_mod.MEAL_PHOTO_IMAGES_PER_READING} fotos da mesma refeição."
    ),
    mp_mod.ERR_MEAL_PHOTO_TOTAL_TOO_LARGE: (
        f"As fotos juntas passam de {_decimal(mp_mod.MEAL_PHOTO_TOTAL_MAX_MIB)} MB. Envie menos fotos ou tire outras."
    ),
    mp_mod.ERR_MEAL_PHOTO_UNSUPPORTED_TYPE: "Formato de imagem não aceito: a tela envia a foto reduzida em JPEG.",
    mp_mod.ERR_MEAL_PHOTO_INVALID_ENCODING: "A foto chegou corrompida. Escolha a foto de novo.",
    mp_mod.ERR_MEAL_PHOTO_STORAGE_FAILED: "Não foi possível guardar a foto agora. Tente de novo em instantes.",
    mp_mod.ERR_MEAL_PHOTO_DISPATCH_FAILED: "Não foi possível iniciar a análise da foto agora. Tente de novo em instantes.",
    mp_mod.ERR_MEAL_PHOTO_KEY_INVALID: "Foto do prato inválida.",
    mp_mod.ERR_MEAL_PHOTO_NOT_FOUND: (
        f"A foto não está mais disponível (as fotos do prato expiram depois de {days_label(mp_mod.MEAL_PHOTO_RETENTION_DAYS)}). "
        "Envie de novo."
    ),
    mp_mod.ERR_MEAL_READING_INVALID: "A IA devolveu a análise da foto fora do formato. Tente de novo.",
    mp_mod.ERR_MEAL_READING_UNEXPECTED: "Não foi possível analisar a foto agora. Tente novamente.",
    mp_mod.LIMIT_PHOTO_NO_FOOD: "Não encontramos comida nesta foto. Tire outra foto do prato ou registre a refeição à mão.",
    mp_mod.LIMIT_PHOTO_UNCLEAR: (
        "Não deu para identificar os alimentos nesta foto. Tire outra, de cima, com o prato inteiro e bem iluminado, "
        "ou registre a refeição à mão."
    ),
    mp_mod.LIMIT_GRAMS_OUT_OF_RANGE: "O peso estimado pela IA ficou fora do limite do diário: informe a quantidade.",
    mp_mod.ERR_MEAL_PHOTO_DESCRIPTION_TOO_LONG: (
        f"Descreva a refeição em até {mp_mod.MEAL_PHOTO_DESCRIPTION_MAX_CHARS} caracteres."
    ),
    mp_mod.ERR_MEAL_PHOTO_TOTAL_GRAMS_INVALID: (
        "Informe o peso total da refeição em gramas inteiros, "
        f"de {mp_mod.MEAL_PHOTO_TOTAL_GRAMS_MIN} a {mp_mod.MEAL_PHOTO_TOTAL_GRAMS_MAX} g."
    ),
    mp_mod.LIMIT_TOTAL_GRAMS_MISMATCH: (
        "A soma dos pesos dos itens não bate com o peso total informado: confira as quantidades antes de salvar."
    ),
    # Leitura da refeição por IA (L5b, `meal_parse`).
    meal_parse_mod.ERR_TEXT_EMPTY: "Descreva a refeição.",
    meal_parse_mod.ERR_TEXT_TOO_LONG: f"Descreva a refeição em até {meal_parse_mod.TEXT_MAX_CHARS} caracteres.",
    meal_parse_mod.LIMIT_AI_ESTIMATE: (
        "Alimento fora do catálogo: valores estimados pela IA. Cadastre o alimento para usar valores de tabela."
    ),
    meal_parse_mod.LIMIT_ESTIMATE_INVALID: (
        "A estimativa da IA para este alimento não passou nas regras do catálogo e foi descartada."
    ),
    meal_parse_mod.LIMIT_QUANTITY_FROM_GRAMS: (
        "Quantidade em gramas estimada pela IA a partir da medida descrita (unidade, colher, xícara ou ml). Confira."
    ),
    meal_parse_mod.LIMIT_QUANTITY_MISSING: "A IA não identificou a quantidade deste alimento: informe.",
    meal_parse_mod.LIMIT_ITEMS_TRUNCATED: (
        f"A descrição tinha mais de {diary_mod.MEAL_MAX_ITEMS} alimentos: só os primeiros foram lidos."
    ),
    meal_parse_mod.LIMIT_NO_ITEMS: "A IA não encontrou alimentos na descrição.",
    meal_parse_mod.ERR_PARSE_FAILED: "Não foi possível ler a refeição agora. Tente novamente.",
    meal_parse_mod.ERR_MATCH_FAILED: "A IA leu a refeição, mas a busca no catálogo falhou. Tente novamente.",
    meal_parse_mod.ERR_DISPATCH_FAILED: "Não foi possível iniciar a leitura da refeição. Tente novamente em instantes.",
    diary_mod.ERR_ITEM_FOOD_OR_ESTIMATE: (
        "Cada item precisa de uma origem só: um alimento do catálogo, a estimativa da IA ou o lançamento rápido."
    ),
    diary_mod.ERR_QUICK_ENTRY_WEIGHT: (
        f"O peso precisa ser maior que zero e até {diary_mod.ITEM_AMOUNT_MAX:g} g."
    ),
    diary_mod.ERR_INVALID_CLOCK_TIME: "Hora inválida: use o formato HH:MM (00:00 a 23:59).",
    catalog_mod.ERR_INVALID_TABLE_BASE: (
        f"A quantidade a que os valores se referem precisa estar entre {catalog_mod.TABLE_BASE_AMOUNT_MIN:g} e "
        f"{catalog_mod.TABLE_BASE_AMOUNT_MAX:g} (g ou ml)."
    ),
    ext_mod.ERR_FATSECRET_NO_METRIC_SERVING: (
        "O alimento da FatSecret não traz porção em g ou ml, então não dá para converter para 100 g/ml; "
        "cadastre-o manualmente."
    ),
    ext_mod.ERR_USDA_DATA_TYPE: (
        "Só alimentos "
        + " e ".join(USDA_DATA_TYPE_LABELS[tipo] for tipo in ext_mod.USDA_DATA_TYPES)
        + " do USDA são importados."
    ),
    catalog_mod.WARN_ATWATER: (
        f"As kcal informadas diferem mais de {_percent(meal_math_mod.ATWATER_TOLERANCE_SHARE)} "
        "das kcal calculadas pelos macros (Atwater). Confira os valores."
    ),
    catalog_mod.WARN_MACROS_ABOVE_BASIS: "Proteína, carboidrato e gordura somados passam da base do alimento.",
    # Diário (L4): quantidade do item, macro ausente e totais.
    meal_math_mod.LIMIT_MISSING_QUANTITY: "Quantidade ausente ou inválida (precisa ser maior que zero).",
    meal_math_mod.LIMIT_UNKNOWN_UNIT: "Unidade desconhecida.",
    meal_math_mod.LIMIT_MISSING_PORTION_G: "Porção sem quantidade: escolha uma porção cadastrada do alimento ou use g/ml.",
    meal_math_mod.LIMIT_UNKNOWN_BASIS: "Base da tabela do alimento desconhecida.",
    meal_math_mod.LIMIT_ASSUMED_DENSITY: (
        f"Sem densidade do alimento: g e ml convertidos a {meal_math_mod.DEFAULT_DENSITY_G_PER_ML:g} g por ml (água)."
    ),
    meal_math_mod.LIMIT_FIBER_INFERRED_ZERO: (
        "Fibra ausente na tabela, considerada zero porque o carboidrato do alimento é zero."
    ),
    diary_mod.ERR_INVALID_MEAL_SLOT: "Refeição inválida.",
    diary_mod.ERR_MEAL_WITHOUT_ITEMS: "A refeição precisa de pelo menos um alimento.",
    diary_mod.ERR_TOO_MANY_ITEMS: f"A refeição aceita até {diary_mod.MEAL_MAX_ITEMS} alimentos.",
    diary_mod.ERR_UNIT_WITHOUT_CONVERSION: (
        "Unidade sem conversão para este alimento: use g, ml, uma medida caseira ou uma porção cadastrada."
    ),
    diary_mod.ERR_ITEM_AMOUNT_OUT_OF_RANGE: (
        f"Quantidade acima de {diary_mod.ITEM_AMOUNT_MAX:g} g ou ml num alimento só."
    ),
    # Alimentos preferidos (N3, `favorites`).
    fav_mod.ERR_TOO_MANY_FAVORITES: f"A lista de preferidos aceita até {fav_mod.MAX_FAVORITES} alimentos.",
    fav_mod.ERR_DEFAULT_INCOMPLETE: "Porção padrão: informe a quantidade e a unidade juntas, ou deixe as duas vazias.",
    fav_mod.ERR_DEFAULT_PORTION_UNIT: "Porção cadastrada só vale com a unidade porção ou unidade.",
    fav_mod.ERR_INVALID_ORDER: "A nova ordem precisa conter exatamente os alimentos da lista, cada um uma vez.",
    # Semana e balanço do dia (L4, `weekly_budget`).
    wb_mod.LIMIT_NO_TARGETS: "Nenhum dia da semana tem meta calculada.",
    wb_mod.LIMIT_NO_LOGGED_DAYS: "Nenhum dia da semana com refeições de total completo.",
    wb_mod.LIMIT_INCOMPLETE_INTAKE_DAYS: (
        "Dia com refeição de total incompleto (alimento sem energia ou macro na tabela) fica fora do banco e da aderência."
    ),
    wb_mod.LIMIT_NO_DAY_TARGET: "Sem meta para o dia (sem plano publicado ou com dados do aluno faltando).",
    wb_mod.LIMIT_NO_INTAKE: "Nenhuma refeição registrada no dia.",
    wb_mod.CLAMP_DAILY_CARRYOVER: (
        f"Transferência para o dia seguinte limitada a {_percent(wb_mod.MAX_DAILY_CARRYOVER_SHARE)} do alvo diário."
    ),
    wb_mod.CLAMP_WEEKLY_BANK: f"Banco da semana limitado a {_percent(wb_mod.MAX_WEEKLY_BANK_SHARE)} do alvo semanal.",
    # Dashboard de nutrição (N5, `dashboard`) e gasto observado (`adaptive_tdee`).
    dash_mod.EMPTY_NO_PLAN: "Sem plano de nutrição publicado: não há meta para comparar com o que você comeu.",
    dash_mod.EMPTY_NO_GOAL: "O plano não tem peso-alvo nem % de gordura alvo: sem projeção de chegada.",
    dash_mod.EMPTY_NO_WEIGHT: (
        "Nenhuma pesagem de balança ou bioimpedância (Indicadores físicos) no período. Este painel só lê essas "
        "pesagens: peso que está só no relógio ou no Intervals.icu não aparece aqui."
    ),
    dash_mod.EMPTY_NO_BIOIMPEDANCE: "Nenhuma bioimpedância no período: sem % de gordura nem massa muscular.",
    dash_mod.EMPTY_FEW_LOGGED_DAYS: (
        f"Menos de {dash_mod.FEW_LOGGED_DAYS} dias fechados com refeições de total completo desde o início do plano "
        "(dentro do período): a aderência ainda diz pouco."
    ),
    dash_mod.EMPTY_DAYS_WITHOUT_TARGET: (
        "Há dia(s) com refeição registrada e sem meta calculada (a meta nasce ao abrir o diário do dia): "
        "ficam fora da aderência."
    ),
    check_mod.LIMIT_TOO_FEW_ESTIMATED_DAYS: "Poucos dias com gasto estimado pelo app no período.",
    check_mod.LIMIT_WINDOW_NOT_FILLED: "Ainda não há dias fechados suficientes para esta janela.",
    check_mod.LIMIT_NO_VARIATION: "Pouca variação nos dados para calcular a margem de erro.",
    atdee_mod.LIMIT_WINDOW_TOO_SHORT: (
        f"Período curto para o gasto observado (mínimo de {atdee_mod.MIN_WINDOW_DAYS} dias)."
    ),
    atdee_mod.LIMIT_TOO_FEW_LOGGED_DAYS: (
        f"Menos de {_percent(atdee_mod.MIN_LOGGED_DAYS_SHARE)} dos dias com refeições de total completo."
    ),
    atdee_mod.LIMIT_TOO_FEW_WEIGHTS: "Pesagens insuficientes para a tendência do peso.",
    atdee_mod.LIMIT_WEIGHT_SPAN_TOO_SHORT: (
        f"As pesagens cobrem menos de {atdee_mod.MIN_WEIGHT_SPAN_DAYS} dias entre a primeira e a última."
    ),
    atdee_mod.LIMIT_MISSING_FAT_MASS: "Sem massa gorda estimada para converter a variação do peso em energia.",
    atdee_mod.LIMIT_FORMULA_TDEE_MISSING: "Sem gasto calculado pela fórmula para comparar com o observado.",
    # Check-in semanal (N7, `weekly_checkin`): o que faltou e por que o motor decidiu assim.
    wc_mod.MISSING_FEW_COMPLETE_DAYS: (
        f"Menos de {wc_mod.MIN_COMPLETE_DAYS} dias da semana com refeições de total completo."
    ),
    wc_mod.NONE_NO_PLAN: "Sem plano publicado: o check-in semanal começa depois que você publicar um plano.",
    wc_mod.NONE_MIGRATION_PENDING: "O check-in semanal ainda não está disponível neste ambiente (atualização em andamento).",
    wc_mod.MISSING_PLAN_CHANGED_IN_WEEK: (
        f"O plano mudou durante a semana avaliada: só há menos de {wc_mod.MIN_DAYS_UNDER_CURRENT_PLAN} dias sob o plano "
        "atual para julgá-lo. O próximo check-in avalia a semana inteira com ele."
    ),
    wc_mod.NONE_PLAN_AFTER_WEEK: "Seu plano começou depois da última semana fechada: o primeiro check-in vem na próxima semana.",
    wc_mod.MISSING_NO_TARGETS: "Nenhum dia da semana com meta calculada.",
    wc_mod.MISSING_FEW_WEIGHINGS: (
        f"Pesagens insuficientes: a tendência pede ao menos {wc_mod.MIN_WEIGHT_READINGS_FOR_TREND} pesagens "
        f"nos últimos {wc_mod.WEIGHT_WINDOW_DAYS} dias."
    ),
    wc_mod.MISSING_NO_WEIGHING_IN_WEEK: "Nenhuma pesagem dentro da semana avaliada.",
    wc_mod.MISSING_WEIGHT_SPAN_SHORT: (
        f"As pesagens cobrem menos de {atdee_mod.MIN_WEIGHT_SPAN_DAYS} dias: falta tempo entre a primeira e a última."
    ),
    wc_mod.MISSING_FAT_MASS: "Sem massa gorda estimada para converter a variação do peso em energia.",
    wc_mod.MISSING_SUBJECT: "Faltam dados do perfil para avaliar a semana.",
    wc_mod.REASON_ADHERENCE_OFF: (
        f"A ingestão da semana ficou fora de {_percent(wb_mod.ADHERENCE_KCAL_TOLERANCE_SHARE)} da meta: baixa aderência "
        "não vira corte de calorias, então as metas ficam como estão."
    ),
    wc_mod.REASON_ADJUSTMENT_BELOW_MIN: (
        f"A mudança nas metas seria menor que {wc_mod.MIN_KCAL_STEP:.0f} kcal por dia, dentro do ruído: nada muda."
    ),
    wc_mod.REASON_AT_STRATEGY_LIMIT: "O plano já está no limite da faixa da estratégia: não há como ajustar mais.",
    wc_mod.REASON_BLOCKED_BY_CYCLE: "O ajuste faria algum dia do ciclo cair fora dos pisos de energia.",
    wc_mod.REASON_BLOCKED_BY_MANUAL: "O ajuste violaria a checagem das gramas manuais.",
    wc_mod.REASON_PROPOSAL_INVALID: "Não foi possível montar metas novas válidas para o plano.",
    wc_mod.REASON_BIA_SHORT_TREND: (
        f"A bioimpedância tem menos de {wc_mod.MIN_BIA_SPAN_DAYS // DAYS_PER_WEEK} semanas de tendência: ruidosa, foi "
        "ignorada neste ajuste."
    ),
    wc_mod.REASON_LEAN_LOSS: (
        "A massa magra estimada pela bioimpedância caiu acima do limite nas últimas semanas: o déficit é reduzido."
    ),
    wc_mod.REASON_FAT_GAIN: (
        "A gordura estimada pela bioimpedância subiu acima do limite nas últimas semanas: o superávit é reduzido."
    ),
    wc_mod.REASON_BIA_HOLD: "O ritmo está lento, mas o corpo sinaliza perda de massa magra ou ganho de gordura: sem ajuste.",
    wc_mod.REASON_GOAL_WEIGHT_REACHED: "O peso-alvo do plano foi atingido: revise o plano.",
    wc_mod.REASON_GOAL_BODY_FAT_REACHED: "O % de gordura de parada foi atingido: revise o plano.",
    wc_mod.REASON_ADAPTIVE_INFORMATIVE: (
        "Sem a estimativa do gasto adaptativo para esta semana: o check-in é só informativo e não propõe mudança de meta."
    ),
    wc_mod.REASON_ADAPTIVE_LOW_QUALITY: (
        "O ritmo saiu da faixa, mas a qualidade da estimativa do gasto ainda é baixa: sem mudança de meta por enquanto."
    ),
    wc_mod.REASON_ADAPTIVE_PHASE_WEEK: (
        "O ritmo saiu da faixa numa semana com refeed ou diet break: a variação de peso pode ser água; sem mudança de meta."
    ),
    wc_mod.REASON_ADAPTIVE_PLAN_EVENT_WEEK: (
        "O ritmo saiu da faixa numa semana em que o plano mudou: espere uma semana inteira no plano novo antes de ajustar."
    ),
    wc_mod.REASON_STRATEGY_CHANGED_IN_WEEK: (
        "A estratégia do plano mudou durante a semana avaliada: o veredito compara o peso com o esperado dos dois planos, "
        "mas não há ajuste automático; o próximo check-in avalia a semana inteira no plano atual."
    ),
    wc_mod.REASON_ADAPTIVE_AWAITING_CONFIRMATION: (
        "O ritmo saiu da faixa nesta semana: se continuar assim na próxima, o check-in propõe um pequeno ajuste."
    ),
    wc_mod.MISSING_ADAPTIVE_RATE: "A estimativa do gasto ainda não tem a tendência do peso desta semana.",
    wc_mod.REASON_WITHIN_WEIGHT_MARGIN: (
        f"O peso saiu do ritmo esperado, mas {wc_mod.WEIGHT_WINDOW_DAYS} dias de balança ainda não bastam para "
        "confirmar: a diferença está dentro da margem de erro ou faltam pesagens. Metas mantidas."
    ),
    wc_mod.REASON_CALORIE_BALANCE_NO_PROPOSAL: (
        "No ajuste calórico percentual o check-in não propõe mudança automática: ajuste o percentual no plano, se quiser."
    ),
    # Meta lida pelo diário (L4, `daily_target.diary_target_action`).
    dt_mod.LIMIT_TARGET_BACKFILLED: (
        "Meta calculada depois que o dia congelou (ninguém abriu o diário a tempo), com os dados disponíveis no dia "
        "em que o diário foi aberto."
    ),
    dt_mod.LIMIT_TARGET_FUTURE_BEYOND_WEEK: "Dia além da semana atual: a meta é calculada quando a semana chegar.",
}

# Avisos exibidos pelas telas (o FE lê do bloco `nutrition.notices`).
NOTICE_SCALE_BMR_DEVIATION = "scale_bmr_deviation"
NOTICE_PHASE_SHOULD_STOP = "phase_should_stop"
# Diário (L4): selos e dicas das telas com o MESMO texto das limitações do motor.
NOTICE_TARGET_FROZEN = "target_frozen"
NOTICE_TARGET_BACKFILLED = dt_mod.LIMIT_TARGET_BACKFILLED
NOTICE_INCOMPLETE_INTAKE_DAYS = wb_mod.LIMIT_INCOMPLETE_INTAKE_DAYS
NOTICE_TRAINING_UNKNOWN_FUTURE_DAY = dt_mod.LIMIT_TRAINING_UNKNOWN_FUTURE_DAY
# Item de refeição lido por IA com `low_confidence` (selo da tela).
NOTICE_MEAL_ITEM_LOW_CONFIDENCE = "meal_item_low_confidence"

NOTICE_LABELS: Final[Mapping[str, str]] = {
    NOTICE_MEAL_ITEM_LOW_CONFIDENCE: "Estimativa a conferir",
    NOTICE_SCALE_BMR_DEVIATION: (
        f"A TMB da balança difere mais de {_percent(bmr_mod.SCALE_BMR_DEVIATION_WARN_SHARE)} da calculada pela fórmula."
    ),
    NOTICE_PHASE_SHOULD_STOP: "O % de gordura atual já chegou à meta desta fase.",
    NOTICE_TARGET_FROZEN: (
        f"Meta congelada: {dt_mod.TARGET_FREEZE_LAG_DAYS} dia(s) depois do dia ela não muda mais."
    ),
    NOTICE_TARGET_BACKFILLED: LIMITATION_LABELS[NOTICE_TARGET_BACKFILLED],
    NOTICE_INCOMPLETE_INTAKE_DAYS: LIMITATION_LABELS[NOTICE_INCOMPLETE_INTAKE_DAYS],
    NOTICE_TRAINING_UNKNOWN_FUTURE_DAY: LIMITATION_LABELS[NOTICE_TRAINING_UNKNOWN_FUTURE_DAY],
}

# Códigos com campo (`<prefixo>:<campo>`): o texto recebe o rótulo do campo.
_CYCLE_DAY_WORDS: Final[Mapping[str, str]] = {
    DayKind.HIGH.value: "alto",
    DayKind.NORMAL.value: "normal",
    DayKind.LOW.value: "baixo",
}

# Gordura de um dia do ciclo com compensação (`plan.check_cycle_floors`): `{day}` = alto/normal/baixo, `{percent}` = % das kcal.
CYCLE_FAT_LABELS: Final[Mapping[str, str]] = {
    plan_mod.ERR_CYCLE_FAT_BELOW_MIN: (
        "Ciclo de carboidrato: no dia {day} a gordura ficaria em {percent}% das kcal "
        f"(mínimo seguro {_percent(manual_mod.FAT_BLOCK_MIN_KCAL_SHARE)}). Não pode ser salvo."
    ),
    plan_mod.ERR_CYCLE_FAT_ABOVE_MAX: (
        "Ciclo de carboidrato: no dia {day} a gordura ficaria em {percent}% das kcal "
        f"(máximo aceito {_percent(manual_mod.FAT_BLOCK_MAX_KCAL_SHARE)}). Não pode ser salvo."
    ),
    plan_mod.WARN_CYCLE_FAT_BELOW_RANGE: (
        "Ciclo de carboidrato: no dia {day} a gordura fica em {percent}% das kcal, abaixo da faixa recomendada. "
        "Salva, mas confira."
    ),
    plan_mod.WARN_CYCLE_FAT_ABOVE_RANGE: (
        "Ciclo de carboidrato: no dia {day} a gordura fica em {percent}% das kcal, acima da faixa recomendada. "
        "Salva, mas confira."
    ),
}

PREFIXED_LIMITATION_LABELS: Final[Mapping[str, str]] = {
    recipe_mod.ERR_INVALID_INGREDIENT_AMOUNT: "Ingrediente {field}: quantidade inválida.",
    recipe_mod.ERR_INGREDIENT_AMOUNT_OUT_OF_RANGE: (
        f"Ingrediente {{field}}: quantidade acima de {recipe_mod.RECIPE_INGREDIENT_AMOUNT_MAX:g} g ou ml."
    ),
    recipe_mod.ERR_OVERRIDE_VALUE: "{field}: valor inválido.",
    recipe_mod.LIMIT_INCOMPLETE: "{field}: nutriente ausente em algum ingrediente; o total é parcial.",
    recipe_mod.ERR_INGREDIENT_NOT_FOUND: "Ingrediente {field}: não encontrado.",
    recipe_mod.ERR_INGREDIENT_IS_RECIPE: "Ingrediente {field}: receita não pode ser ingrediente.",
    recipe_mod.ERR_INGREDIENT_PORTION_NOT_FOUND: "Ingrediente {field}: porção não encontrada.",
    # Limitação de UM ingrediente da receita (`<código>:<índice>`, `recipe.calculate_recipe`).
    meal_math_mod.LIMIT_ASSUMED_DENSITY: (
        f"Ingrediente {{field}}: sem densidade, g e ml convertidos a {meal_math_mod.DEFAULT_DENSITY_G_PER_ML:g} g por ml (água)."
    ),
    # Erros de quantidade do ingrediente (`diary.item_amount_errors` + `:<índice>`); sem sufixo, saem no diário.
    **{
        codigo: "Ingrediente {field}: " + LIMITATION_LABELS[codigo][0].lower() + LIMITATION_LABELS[codigo][1:]
        for codigo in (
            meal_math_mod.LIMIT_MISSING_QUANTITY,
            diary_mod.ERR_UNIT_WITHOUT_CONVERSION,
            diary_mod.ERR_ITEM_AMOUNT_OUT_OF_RANGE,
        )
    },
    strategy_mod.LIMIT_PARAM_OUT_OF_RANGE: "{field}: fora da faixa da fonte.",
    plan_mod.ERR_INVALID_CODE: "{field}: código inválido.",
    # Padrão de fases do plano (#385 L93c2): `<código>:refeed_weekdays`.
    phases_mod.ERR_REFEED_WEEKDAY_INVALID: "{field}: use dias da semana de segunda a domingo.",
    phases_mod.ERR_REFEED_WEEKDAY_REPEATED: "{field}: o mesmo dia aparece mais de uma vez.",
    phases_mod.ERR_REFEED_WEEKDAYS_TOO_MANY: f"{{field}}: no máximo {phases_mod.MAX_REFEED_WEEKDAYS} dias por semana.",
    # Gramas manuais (N1, D6): `<código>:<campo>`.
    manual_mod.MANUAL_INVALID_VALUE: "{field}: valor inválido (número maior ou igual a zero).",
    manual_mod.MANUAL_BELOW_RANGE: "{field}: abaixo da faixa recomendada. Salva, mas confira.",
    manual_mod.MANUAL_ABOVE_RANGE: "{field}: acima da faixa recomendada. Salva, mas confira.",
    manual_mod.MANUAL_BLOCKED_BELOW: "{field}: abaixo do mínimo seguro. Não pode ser salvo.",
    manual_mod.MANUAL_BLOCKED_ABOVE: "{field}: acima do máximo aceito. Não pode ser salvo.",
    manual_mod.MANUAL_BELOW_BMR: "{field}: abaixo da taxa metabólica basal. Salva, mas confira.",
    manual_mod.MANUAL_DIFFERS_FROM_TARGET: "{field}: distante da meta calórica da estratégia. Salva, mas confira.",
    manual_mod.LIMIT_MISSING_BASE: "{field}: sem peso ou massa livre de gordura, a faixa em g/kg não foi conferida.",
    # Dias do ciclo de carbo (N1, D5).
    cc_mod.ERR_INVALID_WEEKDAY: "Dia da semana inválido: {field}.",
    cc_mod.ERR_DUPLICATE_WEEKDAY: "Dia da semana repetido: {field}.",
    cc_mod.ERR_INVALID_DAY_KIND: "Tipo de dia inválido ({field}).",
    plan_mod.ERR_PARAM_NOT_APPLICABLE: "{field}: não se aplica a esta estratégia.",
    # Ajuste calórico percentual (#372): `<código>:<campo>`.
    plan_mod.ERR_BALANCE_INCOMPLETE: "{field}: obrigatório no ajuste calórico percentual (percentual e gordura em g/kg andam juntos).",
    plan_mod.ERR_FAT_G_PER_KG_REPLACES_FIELD: "{field}: não vale com a gordura em g/kg, que fixa a divisão dos macros. Retire o campo.",
    plan_mod.ERR_BALANCE_REPLACES_FIELD: "{field}: não vale com o ajuste calórico percentual, que define a meta. Retire o campo.",
    plan_mod.ERR_BALANCE_PROTEIN_FAT_EXCESS: (
        "{field}: proteína e gordura passam da meta calórica do dia. Reduza a proteína ou a gordura em g/kg para publicar."
    ),
    plan_mod.ERR_BALANCE_BLOCKED_BELOW: "{field}: abaixo do mínimo seguro com a meta de hoje. Ajuste para publicar.",
    plan_mod.ERR_BALANCE_BLOCKED_ABOVE: "{field}: acima do máximo aceito com a meta de hoje. Ajuste para publicar.",
    # Só no dia sem treino (`plan.calorie_balance_checks` com `rest_day`): hoje a conta fecha, o descanso não.
    plan_mod.ERR_BALANCE_PROTEIN_FAT_EXCESS_REST_DAY: (
        "{field}: num dia sem treino a meta calórica cai e proteína e gordura passam dela. "
        "Reduza a proteína ou a gordura em g/kg para publicar."
    ),
    plan_mod.ERR_BALANCE_BLOCKED_BELOW_REST_DAY: (
        "{field}: num dia sem treino a meta calórica cai e o valor fica abaixo do mínimo seguro. Ajuste para publicar."
    ),
    plan_mod.ERR_BALANCE_BLOCKED_ABOVE_REST_DAY: (
        "{field}: num dia sem treino a meta calórica cai e o valor fica acima do máximo aceito. Ajuste para publicar."
    ),
    plan_mod.WARN_BALANCE_BELOW_RANGE: "{field}: abaixo da faixa recomendada da estratégia com a meta de hoje. Publica, mas confira.",
    plan_mod.WARN_BALANCE_ABOVE_RANGE: "{field}: acima da faixa recomendada da estratégia com a meta de hoje. Publica, mas confira.",
    # Sugestão de metas por IA (N6): o que a revisão do motor recusou.
    ps_mod.ERR_SUGGESTION_FIELD_FORBIDDEN: "{field}: a IA não pode sugerir este campo.",
    ps_mod.ERR_SUGGESTION_FIELD_MISSING: "{field}: faltou na resposta da IA.",
    ps_mod.ERR_SUGGESTION_FIELD_INVALID: "{field}: valor inválido na resposta da IA.",
    bc_mod.LIMIT_BODY_FAT_OUT_OF_RANGE: "% de gordura fora da faixa plausível ({field}).",
    # Catálogo de alimentos (L3a): `<código>:<campo da RDC 429>`.
    catalog_mod.ERR_MISSING_FIELD: "{field}: obrigatório.",
    catalog_mod.ERR_INVALID_VALUE: "{field}: valor inválido (número maior ou igual a zero).",
    catalog_mod.ERR_ABOVE_BASIS: "{field}: acima do máximo possível para a base da tabela.",
    diary_mod.ERR_QUICK_ABOVE_WEIGHT: "{field}: acima do que o peso informado comporta.",
    diary_mod.ERR_QUICK_VALUE_TOO_HIGH: "{field}: acima do máximo aceito num lançamento rápido.",
    catalog_mod.WARN_SUBTOTAL_ABOVE_TOTAL: "{field}: maior que o total que o contém.",
    # Diário (L4): `<código>:<campo da RDC 429>` (regra do macro ausente, `meal_math`).
    meal_math_mod.LIMIT_MACRO_INFERRED_ZERO: (
        "{field}: ausente na tabela, considerado zero porque a energia do alimento já é explicada pelos outros "
        "macros (Atwater)."
    ),
    meal_math_mod.LIMIT_NUTRIENT_UNKNOWN: "{field}: a tabela não informa; o total fica incompleto.",
    meal_math_mod.LIMIT_TOTAL_INCOMPLETE: "{field}: total incompleto (há alimento sem esse valor na tabela).",
    # Foto do rótulo (L6): `<código>:<campo da RDC 429>` (revisão de `label_photo`).
    lp_mod.WARN_LABEL_DERIVED_FROM_SERVING: (
        "{field}: a coluna por 100 não foi lida; o valor saiu da coluna da porção. Confira."
    ),
    lp_mod.WARN_LABEL_NOT_SIGNIFICANT: (
        "{field}: a tabela declara que não há quantidade significativa; considerado zero. Confira."
    ),
    lp_mod.WARN_LABEL_SERVING_INCONSISTENT: (
        f"{{field}}: o valor por porção difere mais de {_percent(meal_math_mod.LABEL_SERVING_TOLERANCE_SHARE)} "
        "do valor por 100 aplicado à porção. Confira a leitura."
    ),
}

# Campo da RDC 429 com a unidade ("Valor energético (kcal)" × "(kJ)").
RDC429_FIELD_LABELS: Final[Mapping[str, str]] = {campo.code: f"{campo.label} ({campo.unit})" for campo in RDC429_FIELDS}

_FIELD_LABELS: Final[Mapping[str, str]] = {
    **PLAN_FIELD_LABELS,
    **{str(indice): nome for indice, nome in WEEKDAY_LABELS.items()},
    **labels_by_code(BODY_FAT_METHOD_LABELS),
    **RDC429_FIELD_LABELS,
    diary_mod.QUICK_ENTRY_WEIGHT_FIELD: "Peso (g)",
    wc_mod.CHANGE_BALANCE_SHARE: "Ajuste calórico percentual",
}


# Sugestão de metas por IA (N6): o único "texto" da IA que chega à tela é um destes rótulos.
PLAN_SUGGESTION_REASON_LABELS: Final[Mapping[ps_mod.SuggestionReason, str]] = {
    ps_mod.SuggestionReason.GOAL_WEIGHT_BELOW_CURRENT: "O peso-alvo está abaixo do peso atual.",
    ps_mod.SuggestionReason.GOAL_WEIGHT_ABOVE_CURRENT: "O peso-alvo está acima do peso atual.",
    ps_mod.SuggestionReason.BODY_FAT_ABOVE_GOAL: "O % de gordura está acima do alvo.",
    ps_mod.SuggestionReason.BODY_FAT_BELOW_GOAL: "O % de gordura está abaixo do alvo.",
    ps_mod.SuggestionReason.WEIGHT_TREND_DOWN: "O peso vem caindo nas últimas semanas.",
    ps_mod.SuggestionReason.WEIGHT_TREND_UP: "O peso vem subindo nas últimas semanas.",
    ps_mod.SuggestionReason.WEIGHT_TREND_STABLE: "O peso está estável nas últimas semanas.",
    ps_mod.SuggestionReason.HIGH_TRAINING_LOAD: "O gasto de treino recente é alto.",
    ps_mod.SuggestionReason.LOW_TRAINING_LOAD: "O gasto de treino recente é baixo.",
    ps_mod.SuggestionReason.PRESERVE_LEAN_MASS: "Prioriza preservar a massa magra.",
    ps_mod.SuggestionReason.CONSERVATIVE_PACE: "Ritmo conservador, mais fácil de sustentar.",
    ps_mod.SuggestionReason.LIMITED_DATA: "Há poucos dados recentes: confira com atenção.",
}
PLAN_SUGGESTION_NO_VALUE: Final[str] = "—"


def _decimal_text(value: float) -> str:
    return f"{value:g}".replace(".", ",")


def plan_suggestion_value_label(field: str, value: Any) -> str:
    """Valor de um campo da sugestão como texto para a tela: a tela não converte nem formata regra."""
    if value is None:
        return PLAN_SUGGESTION_NO_VALUE
    if field == "strategy":
        return STRATEGY_LABELS[strategy_mod.Strategy(value)]
    if field == plan_mod.FIELD_MACRO_PRIORITY:
        return MACRO_PRIORITY_LABELS[strategy_mod.MacroPriority(value)]
    if field in (ps_mod.FIELD_ADVANCED, ps_mod.FIELD_MANUAL_ACTIVE):
        return "Sim" if value else "Não"
    if field == ps_mod.FIELD_MAINTENANCE_ADJUST:
        return f"{int(value):+d} kcal por dia" if value else "0 kcal por dia"
    if field.endswith("_share"):
        return f"{_decimal_text(round(float(value) * ps_mod.SHARE_TO_PERCENT, ps_mod.PERCENT_LABEL_DECIMALS))}%"
    if field.endswith("_g_per_kg"):
        return f"{_decimal_text(float(value))} g/kg"
    return _decimal_text(float(value))


def plan_suggestion_change_items(changes: Any) -> list[dict[str, Any]]:
    """"O que mudou" para a tela: rótulo do campo e os dois valores já em texto."""
    return [
        {
            "field": mudanca.field,
            "label": field_label(mudanca.field),
            "before_label": plan_suggestion_value_label(mudanca.field, mudanca.before),
            "after_label": plan_suggestion_value_label(mudanca.field, mudanca.after),
        }
        for mudanca in changes
    ]


def plan_suggestion_reason_items(reasons: Any) -> list[dict[str, str]]:
    return [{"code": motivo.value, "label": PLAN_SUGGESTION_REASON_LABELS[motivo]} for motivo in reasons]


def field_label(code: str) -> str:
    """Rótulo pt-BR de um campo (`protein_g`, `kcal`...); desconhecido volta como o próprio código."""
    return _FIELD_LABELS.get(code, code)


def limitation_label(code: str) -> str:
    """Texto pt-BR do código; desconhecido volta como o próprio código."""
    if code in LIMITATION_LABELS:
        return LIMITATION_LABELS[code]
    prefixo, _, campo = code.partition(":")
    if prefixo in CYCLE_FAT_LABELS:  # `<código>:<tipo do dia>:<percentual>`
        tipo, _, percentual = campo.partition(":")
        if tipo in _CYCLE_DAY_WORDS and percentual.isdigit():
            return CYCLE_FAT_LABELS[prefixo].format(day=_CYCLE_DAY_WORDS[tipo], percent=percentual)
        return code
    modelo = PREFIXED_LIMITATION_LABELS.get(prefixo)
    if modelo is None or not campo:
        return code
    # Índice do ingrediente é número puro: `_FIELD_LABELS` mapeia "2" para dia da semana.
    if modelo.startswith("Ingrediente {field}") and campo.isdigit():
        return modelo.format(field=int(campo) + 1)  # índice 0-based no código, posição 1-based no texto
    return modelo.format(field=_FIELD_LABELS.get(campo, campo))


def projection_plan_rate_label(share: Any) -> str | None:
    """Origem do ritmo da curva do plano (#542): a fração do peso por semana, em %, do `project_goal`."""
    if not isinstance(share, (int, float)):
        return None
    percentual = _decimal_text(round(float(share) * ps_mod.SHARE_TO_PERCENT, ps_mod.PERCENT_LABEL_DECIMALS))
    return f"ritmo do plano: {percentual}% do peso por semana"


def projection_observed_source_label(kind: Any, window_days: Any) -> str:
    """Origem do ritmo real (#542): o da janela do adaptativo, ou o do período selecionado na tela (fallback)."""
    if kind == phases_mod.CURVE_SOURCE_SCREEN_PERIOD:
        return "ritmo do período selecionado na tela"
    return f"ritmo da janela passada de {window_days} dias" if window_days else "ritmo da janela passada"


# #643 E2a: divergência entre o gasto estimado e o indicado pela balança (números: `expenditure_check`).
EXPENDITURE_CHECK_STATUS_LABELS: Final[Mapping[check_mod.CheckStatus, str]] = {
    check_mod.CheckStatus.INSUFFICIENT_DATA: "Sem dados para calibrar",
    check_mod.CheckStatus.WITHIN_MARGIN: "Dentro da margem de erro",
    check_mod.CheckStatus.ESTIMATE_ABOVE: "Estimativa do app acima do indicado pela balança",
    check_mod.CheckStatus.ESTIMATE_BELOW: "Estimativa do app abaixo do indicado pela balança",
}
_EXPENDITURE_CHECK_VERDICTS: Final[Mapping[check_mod.CheckStatus, str]] = {
    check_mod.CheckStatus.WITHIN_MARGIN: "A diferença está dentro da margem de erro.",
    check_mod.CheckStatus.ESTIMATE_ABOVE: "A estimativa do app está acima do que a balança indica, além da margem de erro.",
    check_mod.CheckStatus.ESTIMATE_BELOW: "A estimativa do app está abaixo do que a balança indica, além da margem de erro.",
}
_EXPENDITURE_CHECK_NUMBERS: Final[tuple[str, ...]] = ("estimated_kcal", "implied_kcal", "divergence_kcal", "margin_kcal")


def _thousands(value: float) -> str:
    return f"{value:,.0f}".replace(",", ".")


def _last_days_title(days: Optional[int]) -> str:
    if not days:
        return "Período"
    return "Último dia" if days == 1 else f"Últimos {days} dias"


def expenditure_check_window(window: Mapping[str, Any]) -> dict[str, Any]:
    """Janela com os textos. Aceita snapshot gravado: sem status conhecido ou sem número, é "sem dados"."""
    numeros = {chave: window.get(chave) for chave in _EXPENDITURE_CHECK_NUMBERS}
    status = next((s for s in _EXPENDITURE_CHECK_VERDICTS if s.value == window.get("status")), None)
    if status is None or None in numeros.values():
        status, numeros = check_mod.CheckStatus.INSUFFICIENT_DATA, dict.fromkeys(numeros)
    dias = window.get("window_days")
    periodo = f"nos últimos {dias} dias" if dias else "no período"
    titulo = _last_days_title(dias)
    usados = window.get("used_days")  # ausente em retrato antigo; 0 = janela não preenchida
    cortada = bool(usados and dias and usados < dias)
    trecho = f"no{'' if usados == 1 else 's'} {_last_days_title(usados).lower()}, desde a mudança de patamar do peso" if cortada else periodo
    titulo_trecho = _last_days_title(usados) if cortada else titulo
    motivos = limitation_items(window.get("limitations"))
    calculada = status != check_mod.CheckStatus.INSUFFICIENT_DATA
    if calculada:
        frase = (
            f"{trecho[0].upper()}{trecho[1:]}, o app estimou {_thousands(numeros['estimated_kcal'])} kcal/dia, e a "
            f"balança indica {_thousands(numeros['implied_kcal'])} (± {_thousands(numeros['margin_kcal'])}). "
            f"{_EXPENDITURE_CHECK_VERDICTS[status]}"
        )
    elif cortada and any(m["code"] == atdee_mod.LIMIT_WINDOW_TOO_SHORT for m in motivos):
        titulo_trecho = titulo  # a frase fala da janela inteira; o título acompanha
        frase = (
            f"Sem dados para calibrar {periodo}. O peso mudou de patamar há poucos dias, e o trecho desde a mudança "
            "ainda é curto para comparar."
        )
    else:
        frase = " ".join([f"Sem dados para calibrar {trecho}.", *(m["label"] for m in motivos)])
    imprecisa = calculada and bool(window.get("imprecise"))
    return {
        **window,
        **numeros,
        "status": status.value,
        "status_label": EXPENDITURE_CHECK_STATUS_LABELS[status],
        "title": titulo_trecho,
        "sentence": frase,
        "imprecise_label": "Janela curta: a leitura é imprecisa." if imprecisa else None,
        "limitations": motivos,
    }


def expenditure_check_shadow_base(base: Mapping[str, Any]) -> dict[str, Any]:
    nivel = CONFIDENCE_LEVEL_LABELS.get(base.get("confidence_level"))
    kcal, dia = base.get("kcal"), base.get("last_update_day")
    if kcal is None:
        frase = "O estimador adaptativo ainda não tem um valor para comparar."
    else:
        detalhes = [f"confiança {nivel.lower()}"] if nivel else []
        detalhes.append(f"atualizado em {_date_pt(dia)}" if dia else "ainda sem atualização pelos seus dados")
        frase = (
            f"Estimador adaptativo, só como referência: {_thousands(kcal)} kcal/dia ({', '.join(detalhes)}). "
            "Este quadro não altera a sua meta."
        )
    return {**base, "confidence_level_label": nivel, "sentence": frase}


def expenditure_check_recorded_label(generated_on: Optional[str]) -> str:
    quando = f"em {_date_pt(generated_on)}" if generated_on else "no check-in"
    return f"Valores registrados {quando}; o cálculo de hoje pode ser diferente."


WEEKLY_BALANCE_MEAN_EXPENDITURE_LABEL = "Gasto médio dos dias em aberto"  # #598: rótulo do gasto médio da prévia semanal


def limitation_items(codes: Any) -> list[dict[str, str]]:
    """`[{code, label}]` na ordem recebida, sem repetir código."""
    vistos: list[str] = []
    for codigo in codes or ():
        if codigo not in vistos:
            vistos.append(str(codigo))
    return [{"code": codigo, "label": limitation_label(codigo)} for codigo in vistos]


# ---------------------------------------------------------------------------
# Proveniência por campo (M85, `catalog.FieldSource`): a nota que a tela mostra
# ---------------------------------------------------------------------------

FIELD_SOURCE_REASON_LABELS: Final[Mapping[catalog_mod.FieldSourceReason, str]] = {
    catalog_mod.FieldSourceReason.TACO_UNDER_REVIEW: f"em reavaliação na {FOOD_SOURCE_LABELS[FoodSource.TACO]}",
}

# Nome do campo da RDC 429 sem a unidade, para a frase da nota ("Valor energético, carboidratos...").
_RDC429_FIELD_NAMES: Final[Mapping[str, str]] = {campo.code: campo.label for campo in RDC429_FIELDS}


def _enumeration(items: list[str]) -> str:
    """Enumeração em português: "a"; "a e b"; "a, b e c"."""
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} e {items[-1]}"


def field_source_note(origin: catalog_mod.FieldSource) -> str:
    """Frase da tela: "Valor energético, carboidratos, proteínas e gorduras
    totais: USDA FoodData Central (em reavaliação na TACO 4ª ed.)."."""
    nomes = [_RDC429_FIELD_NAMES.get(campo, campo) for campo in origin.fields]
    nomes = [nome if i == 0 else nome[:1].lower() + nome[1:] for i, nome in enumerate(nomes)]
    texto = f"{_enumeration(nomes)}: {FOOD_SOURCE_LABELS.get(origin.source, origin.source.value)}"
    motivo = FIELD_SOURCE_REASON_LABELS.get(origin.reason) if origin.reason else None
    return f"{texto} ({motivo})." if motivo else f"{texto}."


def _date_pt(iso: str) -> str:
    """`2026-10-17` -> `17/10/2026`; outro formato volta como veio."""
    partes = iso.split("-")
    if len(partes) == 3 and all(p.isdigit() for p in partes):
        return f"{partes[2]}/{partes[1]}/{partes[0]}"
    return iso


def field_source_detail(origin: catalog_mod.FieldSource) -> str:
    """Detalhe da origem para o tooltip: nome na fonte, citação, licença e data
    da consulta, nesta ordem, só o que existir."""
    partes = [
        origin.name,
        origin.citation,
        f"Licença: {origin.license}" if origin.license else None,
        f"Consulta em {_date_pt(origin.retrieved_on)}" if origin.retrieved_on else None,
    ]
    return " · ".join(parte for parte in partes if parte)


def field_sources_public(raw: Any) -> list[dict[str, Any]]:
    """Origens por campo para a API (`catalog.parse_field_sources`), cada uma com
    o rótulo da fonte, a nota e o detalhe prontos. Sem origem -> `[]`."""
    return [
        {
            **origem.to_dict(),
            "source_label": FOOD_SOURCE_LABELS.get(origem.source, origem.source.value),
            "note": field_source_note(origem),
            "detail": field_source_detail(origem),
        }
        for origem in catalog_mod.parse_field_sources(raw)
    ]


def target_balance_range_public(faixa: "dt_mod.BalanceRange | None") -> dict[str, Any] | None:
    """Faixa do balanço real da meta do dia (#547; dono `daily_target.target_balance_range`) com rótulo e detalhe
    pt-BR prontos; números interpolados da faixa, nenhum escrito à mão. `None` sem faixa (nada a exibir)."""
    if faixa is None:
        return None
    corpo = faixa.to_dict()
    baixo, alto, folga = corpo["low_kcal"], corpo["high_kcal"], corpo["tolerance_kcal"]
    incerteza = (alto - baixo) / 2.0
    margem = f"Com a incerteza do gasto (±{incerteza:.0f} kcal)"
    sentido, status = faixa.direction, faixa.status
    if sentido == strategy_mod.Strategy.CUTTING:
        label = f"Déficit real entre {baixo:.0f} e {alto:.0f} kcal" if baixo >= 0 else (
            f"Balanço real entre superávit de {-baixo:.0f} e déficit de {alto:.0f} kcal"
        )
        detail = {
            dt_mod.BALANCE_RANGE_OK: f"{margem}, a meta do dia mantém o déficit com folga.",
            dt_mod.BALANCE_RANGE_NEAR_MAINTENANCE: (
                f"{margem}, o déficit pode cair a {baixo:.0f} kcal, perto da manutenção (menos de {folga:.0f} kcal)."
            ),
            dt_mod.BALANCE_RANGE_CROSSES: f"{margem}, a meta do dia pode virar superávit: o déficit não está garantido.",
        }[status]
    elif sentido == strategy_mod.Strategy.BULKING:
        label = f"Superávit real entre {-alto:.0f} e {-baixo:.0f} kcal" if alto <= 0 else (
            f"Balanço real entre déficit de {alto:.0f} e superávit de {-baixo:.0f} kcal"
        )
        detail = {
            dt_mod.BALANCE_RANGE_OK: f"{margem}, a meta do dia mantém o superávit com folga.",
            dt_mod.BALANCE_RANGE_NEAR_MAINTENANCE: (
                f"{margem}, o superávit pode cair a {-alto:.0f} kcal, perto da manutenção (menos de {folga:.0f} kcal)."
            ),
            dt_mod.BALANCE_RANGE_CROSSES: f"{margem}, a meta do dia pode virar déficit: o superávit não está garantido.",
        }[status]
    else:
        label = f"Balanço real entre {baixo:.0f} e {alto:.0f} kcal (positivo = déficit)"
        detail = f"{margem}, o balanço real da meta de manutenção varia nessa faixa."
    return {**corpo, "label": label, "detail": detail}
