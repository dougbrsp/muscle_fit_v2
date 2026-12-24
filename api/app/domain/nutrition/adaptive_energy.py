"""Gasto energético adaptativo com estado (modo "sombra" no Lote A).

Dono único do estimador adaptativo (mapa `docs/motores/FONTES_DA_VERDADE.md`
§3.7; guarda `api/tests/unit/test_guarda_fontes_da_verdade.py`). Spec §7 e
§9–§13 e §18 em `.omc/research/NUTRICAO-spec-2026-11-05.md`; plano em
`.omc/plans/nutricao-adaptativo-2026-11-05.md`.

Forma de "fold": `step(estado_anterior, entrada_do_dia) -> estado` e
`replay(entradas) -> lista de estados`. A sombra (recalculada em memória) e o
estado persistido (lote futuro) usam a MESMA função, logo dão o mesmo
resultado. O estado carrega os últimos `EXTENDED_WINDOW_DAYS` dias e a EMA do peso.

Regras (todas as constantes abaixo são nomeadas; nada é escrito na conta):

- Status do dia: COMPLETE / PARTIAL / MISSING (`classify_day`). Só `LOGGED`
  vira COMPLETE, e apenas se a ingestão for >= `COMPLETE_MIN_INTAKE_BMR_SHARE`
  da TMB (decisão D3 do plano). Dia PARCIAL nunca entra na média de ingestão.
  `OUT_OF_PLAN` e `OPEN_TODAY` contam como MISSING (a sombra não classifica o
  que o dashboard não classifica).
  Fechamento manual (Lote G, "Fechei o dia"): COMPLEMENTA a regra. Dia fechado com registro e energia conhecida é
  COMPLETE sem exigir a fração da TMB; `completeness_source` diz a origem (`intake_rule`, `manual_close` ou
  `auto_close`). O fechamento da rotina diária (`auto`, #643) tem o mesmo efeito do manual; só a origem muda.
- Janela válida (v3): dias COMPLETE suficientes no período alinhado ao segmento de peso
  (`QUALITY_INTAKE_COMPLETE_DAYS_RAMP`/cobertura mínima `MIN_INTAKE_COVERAGE_SHARE` em cada metade da ampliada),
  peso suficiente (`weight_trend.assess_window`), inclinação plausível
  (`MAX_PLAUSIBLE_WEEKLY_CHANGE_KG`), densidade calculável (massa gorda
  conhecida) e gasto observado dentro de `OBSERVED_BMR_SHARE_RANGE` da TMB.
  Janela inválida: mantém o adaptativo anterior, limita a confiança a
  `SUSPENDED_CONFIDENCE_CAP` (e nunca acima da anterior) e lista o que falta
  (`suspension_reasons`, com o que se tem e o que se precisa).
- Gasto observado = média de ingestão dos dias COMPLETE da janela − inclinação
  (kg/dia) × densidade do dono `energy_density.tissue_energy_density`.
- Suavização (spec §11): `EXPENDITURE_ALPHA` e passo máximo
  `EXPENDITURE_MAX_STEP_KCAL` em relação ao valor anterior. SEMENTE: a primeira
  atualização válida adota o observado bruto (sem suavizar), porque a
  transição bootstrap -> adaptativo é feita pelo `mix_weight` (spec §12) e semear
  com o bootstrap faria o `mix_weight` misturar dois valores quase iguais.
- adaptive-v3 (#385): janela principal `WINDOW_DAYS` (28), ampliada até `EXTENDED_WINDOW_DAYS` (42) pelo critério
  de `WINDOW_REASON_*` (amostragem insuficiente em 28, ou inclinação imprecisa: EP × densidade >
  `WINDOW_EXTEND_SLOPE_SE_KCAL`), só se a ampliada passa na amostragem E tem cobertura de consumo
  >= `MIN_INTAKE_COVERAGE_SHARE` em CADA metade do período alinhado (`worst_half_share`, #385 L92); sem isso a
  ampliada também não serve de comparador da estabilidade 28 × 42. Inclinação = OLS das pesagens usadas nas
  datas reais (`weight_trend.assess_window`; peso carregado não é ponto). Consumo ALINHADO ao período do peso
  (a partir do último degrau de patamar), com cobertura mínima `MIN_INTAKE_COVERAGE_SHARE` além dos
  `MIN_COMPLETE_DAYS_IN_WINDOW`.
- Qualidade 0–1 (v3) = confiança = o MENOR dos componentes `QUALITY_*` (cobertura do consumo,
  pesagens por semana, maior intervalo sem pesagem, precisão da inclinação em kcal, estabilidade 28 × 42 dias).
  Não é probabilidade de acerto. A cobertura de atividade e a distribuição do consumo nas metades do período
  (`worst_half_share`) não entram no `min` (ficam em `quality_inputs`; a distribuição só elege a ampliada): o
  gasto observado não usa a atividade, e a distribuição no `min` desfaria a rampa equivalente à da v2. A rampa da v2 (7 a 21 dias completos) continua, agora como
  componente `QUALITY_INTAKE_COVERAGE` (`QUALITY_INTAKE_COMPLETE_DAYS_RAMP`, em dias completos do período alinhado). Sem adaptativo ainda, a confiança é 0 e a base é o bootstrap médio.
  base = lerp(bootstrap médio da janela principal, adaptativo, `mix_weight`).
- adaptive-v5.1 (#547): a fórmula vale só como PARTIDA. `mix_weight` fica em 0 até a primeira EVIDÊNCIA SUFICIENTE
  (`MIX_EVIDENCE_MIN_CONFIDENCE`: dia com atualização válida e confiança média); daí sobe até 1 com passo máximo
  `MIX_WEIGHT_MAX_DAILY_STEP` por dia (o salto que o passo evita continua evitado) e NUNCA recua. Em suspensão o peso
  fica parado. Confiança baixa ou suspensão não move a base em direção à fórmula: alarga a incerteza exibida
  (`observed_uncertainty_kcal`): a diferença 28 × 42 dias entra em quadratura e, em suspensão, a incerteza guardada
  cresce como passeio aleatório (`UNCERTAINTY_DRIFT_KCAL_PER_SQRT_DAY` × raiz de `estimate_age_days`). Até a v5 o
  peso perseguia a confiança e, quando ela caía, a base deslizava de volta para a fórmula (#547: a base ficava ancorada no
  bootstrap com `mix_weight` de cerca de 1/3 e confiança média).
- adaptive-v5.2 (#547): inclinação por mínimos quadrados PONDERADOS no dono `weight_trend` com peso a priori pelo
  contexto da pesagem (`DayInput.weigh_contexts`: horário fora do padrão e pós-treino entram com variância maior; sem
  contexto, o OLS da v5.1 bit a bit). Huber/IRLS foi medido e descartado (replay #547: base +40 kcal). A incerteza exibida soma, em quadratura, o salto do gasto por kg de tendência em
  `KCAL_PER_KG_JUMP_DAYS` dias (base_kcal / peso de tendência): só o excesso acima de `KCAL_PER_KG_JUMP_THRESHOLD`,
  convertido em kcal pelo peso de tendência de hoje, alarga a incerteza; não move a base nem gera aviso.
- Incerteza (v3, aproximação de 1 EP): EP da inclinação × densidade e EP da média do consumo, em quadratura.
  Sensibilidade da composição: observado com a densidade do dono para a massa gorda × `COMPOSITION_FAT_MASS_FACTOR_RANGE`.
  Em suspensão, a composição repete a última válida (coerente com o observado guardado); a incerteza, v5.1 acima.
  Dados insuficientes: o último adaptativo válido segue em uso; `estimate_age_days` diz há quantos dias.
- Bootstrap do dia (spec §7): TMB × fator sedentário (dono:
  `anthropometrics.NON_EXERCISE_ACTIVITY_FACTORS`) + kcal ativas do dia. Dia sem
  atividade confirmada usa a média das atividades confirmadas recentes da
  janela (nunca "zero por ausência"); sem nenhuma, só o fator e a flag.
- Ajuste diário (spec §13): ajuste = clamp((hoje − média da janela) ×
  `ACTIVITY_ADJUSTMENT_COEFFICIENT`, `MIN`, `MAX`). Descanso CONFIRMADO entra
  como zero; dia não confirmado fica fora da média e, se for hoje, o ajuste
  é 0 com a flag `activity_pending`. Para a META do dia (`estimate_for_day`), hoje e o dia anterior não confirmado
  (até `ACTIVITY_PROVISIONAL_MAX_AGE_DAYS`) usam o ajuste PROVISÓRIO: mesma fórmula, piso
  `ACTIVITY_PROVISIONAL_ADJUSTMENT_MIN_KCAL`, com a atividade importada e o treino lançado só no app (#364). Só hoje
  ainda pode receber o ajuste do treino PREVISTO (#385 L95a, `planned_training_adjustment`), quando maior que o provisório.
- adaptive-v4 (#385 L93): eventos conhecidos do plano (`detect_plan_events`: troca de estratégia e mudança de meta
  >= `EVENT_TARGET_CHANGE_KCAL`) entram nas janelas de 28 e 42 dias como degrau na regressão do peso, com
  `EVENT_TRANSITION_DAYS` dias de pesagem descartados (`weight_trend.assess_window`). Decisão do usuário: degrau por
  evento conhecido, nunca por busca nos pesos. Sem eventos, o cálculo é o da v3.
- adaptive-v5 (#385 L93c1): dia com fase REFEED/DIET_BREAK (`DayInput.phase_kind`, resolvida pelo dono
  `phases.phase_kind_for_day`) e o assentamento seguinte (`PHASE_WASHOUT_DAYS`: refeed 1 dia, diet break 3) têm a
  PESAGEM excluída da regressão do peso (`phase_excluded`; sem degrau, sem evento). O CONSUMO desses dias ENTRA na
  média e na cobertura: a inclinação do peso já contém a energia deles, e tirar só o consumo enviesaria o gasto.
  A suficiência do peso (pesagens por semana, maior lacuna) conta as pesagens reais, como na transição da v4. Medição do
  Tech Lead (DEV): tratar a fase como evento com degrau secava a regressão. Sem fase, o cálculo é o da v4.
- Déficit e meta de consumo NÃO são calculados aqui (strategy.py/daily_target.py).

Defaults de desenho, SEM fonte bibliográfica (a confirmar pelo usuário):
`COMPLETE_MIN_INTAKE_BMR_SHARE`, `MAX_PLAUSIBLE_WEEKLY_CHANGE_KG`,
`OBSERVED_BMR_SHARE_RANGE`, `SUSPENDED_CONFIDENCE_CAP`, `CONFIDENCE_MEDIUM_FROM`/`HIGH_FROM` e todos os
parâmetros da v3 (#385: janelas, cobertura, rampas da qualidade, faixa da composição). Da spec:
`MIN_COMPLETE_DAYS_IN_WINDOW`, `EXPENDITURE_*`, `ACTIVITY_ADJUSTMENT_*`.

Módulo PURO: sem banco, sem FastAPI, sem I/O. Importa `DayState` de
`dashboard.py`: `dashboard.py` NÃO pode importar este módulo (ciclo).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta
from enum import Enum
from typing import Any, Final, Iterable, Mapping, Optional, Sequence

from .activity_energy import ROUNDING_DIGITS_PUBLIC
from .anthropometrics import NON_EXERCISE_ACTIVITY_FACTORS, ActivityLevel, non_negative_number, positive_number
from .dashboard import DayState
from .energy_density import DAYS_PER_WEEK, tissue_energy_density
from .phases import DAY_PHASE_KINDS, PhaseKind
from .weight_trend import (
    FLAG_WEIGHINS_BELOW_MIN,
    FLAG_WEIGHINS_BELOW_RECOMMENDED,
    FLAG_WEIGHT_LEVEL_SHIFT,
    MIN_HISTORY_DAYS,
    MIN_WEIGHINS_PER_WEEK,
    SLOPE_SE_MIN_READINGS,
    TREND_WINDOW_DAYS,
    TrendPoint,
    TrendState,
    WeightWindow,
    assess_window,
    history_days_of,
    trend_step,
)

ALGORITHM_VERSION: Final[str] = "adaptive-v5.2"

# Spec §10–§13. Janela principal: a do peso (`weight_trend.TREND_WINDOW_DAYS`, 28 dias desde a v3, #385).
WINDOW_DAYS: Final[int] = TREND_WINDOW_DAYS
MIN_COMPLETE_DAYS_IN_WINDOW: Final[int] = 14

# --- adaptive-v3 (#385). Todos "desenho" (parâmetros iniciais de produto a validar; nenhum calibrado). -----------------
# Janela ampliada: 6 semanas. Amplia (critério verificável, `WINDOW_REASON_*`) só se a de 42 dias passa na amostragem e
# (a) a de 28 não passa na amostragem, ou (b) a inclinação da de 28 é imprecisa: erro-padrão × densidade acima de
# `WINDOW_EXTEND_SLOPE_SE_KCAL` kcal/dia. Precisão, e não |inclinação|/EP: com peso estável a razão é ~0 e toda
# manutenção ampliaria. 150 kcal/dia ≈ metade de um déficit típico de 10–15%.
EXTENDED_WINDOW_DAYS: Final[int] = 42
WINDOW_EXTEND_SLOPE_SE_KCAL: Final[float] = 150.0
# Cobertura mínima de consumo (dias completos / dias do período alinhado): 0,5 = os 14 de 28 da regra de contagem.
MIN_INTAKE_COVERAGE_SHARE: Final[float] = 0.5
# Qualidade 0–1 = o MENOR componente (a evidência mais fraca limita; uma lacuna de pesagem não é compensada por dias
# completos). Cada componente é uma rampa linear (valor em que vale 0, valor em que vale 1).
# Consumo: em DIAS completos da janela principal, 7 -> 0 e 21 -> 1 (reproduz a rampa 7 -> 21 dias da confiança da v2).
# No uso conta os dias completos do período alinhado (não a fração dele): depois de um corte de segmento o período
# encurta e a fração inflaria para 1,0 com poucos dias.
QUALITY_INTAKE_COMPLETE_DAYS_RAMP: Final[tuple[int, int]] = (7, 21)
# Pesagens por semana: 1 -> 0 e 3 -> 1 (≥3/semana basta; lacunas longas são punidas pelo componente da maior lacuna).
QUALITY_WEIGHINS_PER_WEEK_RAMP: Final[tuple[float, float]] = (1.0, 3.0)
# Maior intervalo sem pesagem: até 3 dias -> 1; 14 dias (duas semanas) -> 0. Lacuna de 8 dias -> 6/11 ≈ 0,55.
QUALITY_WEIGHIN_GAP_DAYS_RAMP: Final[tuple[float, float]] = (14.0, 3.0)
# Erro-padrão da inclinação em kcal/dia (EP × densidade): até 100 -> 1; 400 -> 0.
QUALITY_SLOPE_SE_KCAL_RAMP: Final[tuple[float, float]] = (400.0, 100.0)
# Diferença entre os gastos observados de 28 e de 42 dias (quando os dois existem): até 100 -> 1; 400 -> 0.
QUALITY_WINDOW_DIFF_KCAL_RAMP: Final[tuple[float, float]] = (400.0, 100.0)
# Sensibilidade da composição: a densidade do DONO (`energy_density.tissue_energy_density`) com a massa gorda × 0,5 e
# × 2 (varia a ENTRADA do dono; a curva não é reimplementada). Desenho: a curva de Forbes/Hall é média populacional e
# não modela a variação individual (Hall 2008).
COMPOSITION_FAT_MASS_FACTOR_RANGE: Final[tuple[float, float]] = (0.5, 2.0)
# --- fim dos parâmetros da v3 ------------------------------------------------------------------------------------------

# --- adaptive-v4 (#385 L93): eventos conhecidos do plano. Todos "desenho" (nenhum calibrado). ---------------------------
# Decisão do usuário: o degrau de peso (água/glicogênio na troca de fase) é tratado por EVENTO conhecido, nunca por busca
# nos pesos. Mudança de meta = |média da meta de kcal dos 7 dias a partir do dia − média dos 7 anteriores| >= 300.
EVENT_TARGET_WINDOW_DAYS: Final[int] = 7
EVENT_TARGET_CHANGE_KCAL: Final[float] = 300.0
# Eventos a menos de 7 dias um do outro viram um só (o primeiro); a transição descarta 5 dias de pesagem do evento.
EVENT_MIN_SPACING_DAYS: Final[int] = 7
EVENT_TRANSITION_DAYS: Final[int] = 5
EVENT_KIND_STRATEGY: Final[str] = "strategy_change"
EVENT_KIND_TARGET: Final[str] = "target_change"

# --- adaptive-v5 (#385 L93c1): dias de refeed/diet break fora do cálculo. "Desenho" (não calibrado): assentamento por
# tipo; a água/glicogênio de um refeed normaliza em ~1 dia, a de um diet break leva mais.
PHASE_WASHOUT_DAYS_REFEED: Final[int] = 1
PHASE_WASHOUT_DAYS_DIET_BREAK: Final[int] = 3
PHASE_WASHOUT_DAYS: Final[dict[PhaseKind, int]] = {
    PhaseKind.REFEED: PHASE_WASHOUT_DAYS_REFEED,
    PhaseKind.DIET_BREAK: PHASE_WASHOUT_DAYS_DIET_BREAK,
}

# Spec §11 e §13.
EXPENDITURE_ALPHA: Final[float] = 0.20
EXPENDITURE_MAX_STEP_KCAL: Final[float] = 75.0
ACTIVITY_ADJUSTMENT_COEFFICIENT: Final[float] = 0.60
ACTIVITY_ADJUSTMENT_MIN_KCAL: Final[float] = -250.0
ACTIVITY_ADJUSTMENT_MAX_KCAL: Final[float] = 300.0
# Ajuste PROVISÓRIO (#364): piso 0 (dia incompleto não reduz a meta) e idade máxima, em dias, do dia não confirmado.
ACTIVITY_PROVISIONAL_ADJUSTMENT_MIN_KCAL: Final[float] = 0.0
ACTIVITY_PROVISIONAL_MAX_AGE_DAYS: Final[int] = 1
# Estado do ajuste no retrato do dia (#364).
ADJUSTMENT_STATE_PROVISIONAL: Final[str] = "provisional"
ADJUSTMENT_STATE_CONFIRMED: Final[str] = "confirmed"
ADJUSTMENT_STATE_NO_DATA: Final[str] = "no_data"
# Treino previsto de hoje (#385 L95a, decisão do usuário de 30/11): parcela provisória SÓ de hoje = (média de atividade dos
# dias de treino confirmados − média geral, ambas na janela principal) × `ACTIVITY_ADJUSTMENT_COEFFICIENT`, na faixa
# [piso provisório, teto]. Mínimo de dias de treino com atividade confirmada: 4 (cerca de 1 por semana em 28 dias); com
# menos, o erro-padrão da média (DP/√n) passa da metade do DP da atividade diária e o ajuste seria ruído. Sem o mínimo:
# não sobe e avisa.
ADJUSTMENT_STATE_PLANNED: Final[str] = "planned"
PLANNED_TRAINING_MIN_CONFIRMED_DAYS: Final[int] = 4
BOOTSTRAP_ACTIVITY_FACTOR: Final[float] = NON_EXERCISE_ACTIVITY_FACTORS[ActivityLevel.SEDENTARY]

# Defaults de desenho (a confirmar). Dia fechado abaixo de 70% da TMB é quase
# sempre refeição faltando; o piso do plano é 1,0 x TMB, então quem segue o plano
# fica acima. Variação plausível: 1,5 kg/semana é o teto de qualquer protocolo
# razoável. Gasto observado: Katch tem erro de ~10%, daí o piso de 90% da TMB.
COMPLETE_MIN_INTAKE_BMR_SHARE: Final[float] = 0.70
MAX_PLAUSIBLE_WEEKLY_CHANGE_KG: Final[float] = 1.5
OBSERVED_BMR_SHARE_RANGE: Final[tuple[float, float]] = (0.9, 3.0)
SUSPENDED_CONFIDENCE_CAP: Final[float] = 0.5
# Peso da mistura adaptativo × inicial na base (#385 L92; v5.1; default de desenho a confirmar, não calibrado): fica
# em 0 até haver evidência, depois só sobe, no máximo 0,05 por dia até 1, e não recua; assim a base não pula 100–300
# kcal num dia quando um componente da qualidade despenca (o passo de `EXPENDITURE_MAX_STEP_KCAL` só protege o
# adaptativo, não a mistura).
MIX_WEIGHT_MAX_DAILY_STEP: Final[float] = 0.05
# Incerteza em suspensão (#547; default de desenho a confirmar, não calibrado): o gasto real anda como passeio
# aleatório enquanto o adaptativo fica parado; 25 kcal por raiz de dia somam ~95 kcal em 14 dias, a ordem de 1 EP
# típico da janela válida, sem chegar ao passo máximo diário do adaptativo.
UNCERTAINTY_DRIFT_KCAL_PER_SQRT_DAY: Final[float] = 25.0
# v5.2 (#547): salto do gasto por kg de tendência (base_kcal / trend_kg) em 7 dias acima do limiar alarga a incerteza.
# Default de desenho a confirmar: 2,5 kcal/kg ≈ 225 kcal a 90 kg, acima da deriva normal de uma semana.
KCAL_PER_KG_JUMP_DAYS: Final[int] = 7
KCAL_PER_KG_JUMP_THRESHOLD: Final[float] = 2.5

# Forma pública (API/tela, que não arredondam nem classificam). kcal seguem o padrão do pacote
# (`activity_energy.ROUNDING_DIGITS_PUBLIC`). Limiares do nível de confiança: default de desenho a confirmar
# (14 dias completos dão 0,50 = médio; a partir de 19 dias completos, alto).
CONFIDENCE_PUBLIC_DECIMALS: Final[int] = 2
WEIGHT_KG_PUBLIC_DECIMALS: Final[int] = 2
SLOPE_KG_PER_DAY_PUBLIC_DECIMALS: Final[int] = 4
CONFIDENCE_MEDIUM_FROM: Final[float] = 0.40
CONFIDENCE_HIGH_FROM: Final[float] = 0.80
# Evidência suficiente para a mistura sair da fórmula (#547, decisão do usuário): o primeiro dia com atualização válida
# e confiança MÉDIA. Reusa o limiar público do nível médio para "evidência" e "confiança média"
# não divergirem; abaixo dele a tela já diz confiança baixa, e mover a base com isso seria seguir ruído.
MIX_EVIDENCE_MIN_CONFIDENCE: Final[float] = CONFIDENCE_MEDIUM_FROM
# Horizonte de histórico que a sombra reprocessa a cada leitura (default de desenho a confirmar): ~4 meias-vidas
# da EMA do peso (28 d) + a janela de 21 d da v2 já passavam de 49 d; 90 d deixam o erro de aquecimento abaixo de 1% e dão
# ~40 atualizações suavizadas para o adaptativo convergir sem o limite de passo. v3: comporta a janela ampliada de
# `EXTENDED_WINDOW_DAYS` (42) e ainda deixa 48 dias de atualizações (a inclinação não depende mais da EMA aquecida).
REPLAY_HISTORY_DAYS: Final[int] = 90

# Retrato do dia para a META (modo `adaptive_balance`): kcal arredondadas em `ROUNDING_DIGITS_PUBLIC`, e a soma
# base + ajuste = gasto estimado usa os valores JÁ arredondados (o que a meta consome é o que o retrato mostra).
FLAG_DAY_IN_PROGRESS = "day_in_progress"
# A leitura do histórico FALHOU: a estimativa gravada/mostrada é só a inicial por fórmula (nunca regrava meta existente).
FLAG_HISTORY_UNAVAILABLE = "history_unavailable"

FLAG_ACTIVITY_PENDING = "activity_pending"
FLAG_BOOTSTRAP_ACTIVITY_UNKNOWN = "bootstrap_activity_unknown"
FLAG_BMR_MISSING = "bmr_missing"
FLAG_PARTIAL_DAYS_EXCLUDED = "partial_days_excluded"
FLAG_UPDATE_SUSPENDED = "update_suspended"
FLAG_ADAPTIVE_UNAVAILABLE = "adaptive_unavailable"
FLAG_ADJUSTMENT_CLAMPED = "activity_adjustment_clamped"
FLAG_UPDATE_CLAMPED = "adaptive_update_clamped"
FLAG_PHASE_DAYS_EXCLUDED = "phase_days_excluded"
FLAG_PLANNED_TRAINING_HISTORY_SHORT = "planned_training_history_short"
# Treino lançado só no app, sem calorias e sem peso/duração para a MET, ficou fora do ajuste provisório (#370).
FLAG_APP_SESSION_WITHOUT_LOAD = "app_session_without_load"

# Por que a janela escolhida (v3; rótulos em `labels.WINDOW_SELECTION_REASON_LABELS`).
WINDOW_REASON_PRIMARY = "window_primary"
WINDOW_REASON_EXTENDED_LOW_SAMPLING = "window_extended_low_sampling"
WINDOW_REASON_EXTENDED_IMPRECISE_SLOPE = "window_extended_imprecise_slope"

# Componentes da qualidade (v3; chave em `quality_components`, motivo em `quality_reasons`, rótulos em
# `labels.QUALITY_COMPONENT_LABELS`). A janela entre janelas só entra quando os dois observados existem e a ampliada
# tem consumo nas duas metades (`MIN_INTAKE_COVERAGE_SHARE`).
QUALITY_INTAKE_COVERAGE = "quality_intake_coverage"
QUALITY_WEIGHIN_FREQUENCY = "quality_weighin_frequency"
QUALITY_WEIGHIN_GAP = "quality_weighin_gap"
QUALITY_SLOPE_PRECISION = "quality_slope_precision"
QUALITY_WINDOW_STABILITY = "quality_window_stability"

# Origem da completude do dia (Lote G; rótulos em `labels.py`, grupo `completeness_source`): a regra da ingestão
# (>= `COMPLETE_MIN_INTAKE_BMR_SHARE` da TMB) ou o fechamento do dia, pelo usuário ou pela rotina. Dia não completo = None.
COMPLETENESS_SOURCE_INTAKE_RULE: Final[str] = "intake_rule"
COMPLETENESS_SOURCE_MANUAL_CLOSE: Final[str] = "manual_close"
COMPLETENESS_SOURCE_AUTO_CLOSE: Final[str] = "auto_close"

# Quem fechou o dia (#643 E2b), como gravado em `nutrition_day_closures.source`: o usuário ("Fechei o dia") ou a rotina
# diária (`daily_routine`). Lido sempre por `close_source`.
CLOSE_SOURCE_MANUAL: Final[str] = "manual"
CLOSE_SOURCE_AUTO: Final[str] = "auto"

# Base do gasto no resumo do relatório (Lote G): com gasto adaptativo aprendido ou só a estimativa inicial por fórmula.
REPORT_BASIS_ADAPTIVE: Final[str] = "adaptive"
REPORT_BASIS_BOOTSTRAP: Final[str] = "bootstrap"

REASON_COMPLETE_DAYS_BELOW_MIN = "complete_days_below_min"
REASON_WEIGHT_HISTORY_SHORT = "weight_history_short"
REASON_WEIGHINS_BELOW_MIN = "weighins_below_min"
REASON_SLOPE_UNAVAILABLE = "weight_slope_unavailable"
REASON_SLOPE_IMPLAUSIBLE = "weight_slope_implausible"
REASON_FAT_MASS_MISSING = "fat_mass_missing"
REASON_OBSERVED_IMPLAUSIBLE = "observed_tdee_implausible"
REASON_INTAKE_COVERAGE_BELOW_MIN = "intake_coverage_below_min"

# Motivos que são CONTAGEM (a tela mostra "have de need unit"); os demais não têm número para exibir.
REASON_COUNT_UNITS: Final[Mapping[str, str]] = {
    REASON_COMPLETE_DAYS_BELOW_MIN: "days",
    REASON_WEIGHT_HISTORY_SHORT: "days",
    REASON_WEIGHINS_BELOW_MIN: "per_week",
}


class ConfidenceLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


def confidence_level(confidence: float) -> ConfidenceLevel:
    if confidence >= CONFIDENCE_HIGH_FROM:
        return ConfidenceLevel.HIGH
    if confidence >= CONFIDENCE_MEDIUM_FROM:
        return ConfidenceLevel.MEDIUM
    return ConfidenceLevel.LOW


def _pub(value: Optional[float], digits: int) -> Optional[float]:
    return None if value is None else round(float(value), digits)


def _pub_opt(value: Optional[float], digits: Optional[int]) -> Optional[float]:
    """`_pub` só quando há casas (forma pública); sem casas, o valor bruto (forma interna)."""
    return value if digits is None else _pub(value, digits)


class DayStatus(str, Enum):
    COMPLETE = "complete"
    PARTIAL = "partial"
    MISSING = "missing"


@dataclass(frozen=True)
class DayInput:
    """Entrada de um dia local.

    `activity_confirmed` True = a sincronização cobre o dia (kcal ativas valem;
    0/None = descanso confirmado); False/None = não confirmado (dia fora da
    média, ajuste pendente). kcal inválida com dia confirmado -> não confirmado.
    """

    day: date
    day_state: DayState
    intake_kcal: Optional[float] = None
    bmr_kcal: Optional[float] = None
    weights_kg: tuple[float, ...] = ()
    fat_mass_kg: Optional[float] = None
    active_kcal: Optional[float] = None
    activity_confirmed: Optional[bool] = None
    manually_closed: bool = False  # dia FECHADO (migração 108), por qualquer origem: conta como completo
    strategy: Optional[str] = None  # estratégia do plano no dia (eventos, v4); None = desconhecida
    kcal_target: Optional[float] = None  # meta de kcal do dia (eventos, v4); None = desconhecida
    plan_id: Optional[int] = None  # plano vigente no dia (eventos, v4); None = desconhecido
    phase_kind: Optional[PhaseKind] = None  # fase do dia (`phases.phase_kind_for_day`, v5); None = dia comum
    # (minuto do dia local, `weigh_context`) de cada pesagem, na ordem de `weights_kg` (v5.2); vazio = sem contexto.
    weigh_contexts: tuple[tuple[Optional[int], Optional[str]], ...] = ()
    closure_source: Optional[str] = None  # `CLOSE_SOURCE_*` do fechamento (None = manual); só vale com o dia fechado


@dataclass(frozen=True)
class WindowDay:
    day: date
    status: DayStatus
    intake_kcal: Optional[float]
    active_kcal: Optional[float]
    bootstrap_kcal: Optional[float]
    weight: TrendPoint
    completeness_source: Optional[str] = None  # `COMPLETENESS_SOURCE_*`; None = dia não completo
    strategy: Optional[str] = None
    kcal_target: Optional[float] = None
    plan_id: Optional[int] = None
    phase_kind: Optional[PhaseKind] = None
    phase_excluded: bool = False  # v5: PESAGEM de dia de fase ou de washout, fora da regressão (o consumo entra)


@dataclass(frozen=True)
class Shortfall:
    """O que falta para a janela atualizar: `have` do que existe, `need` do que se exige."""

    code: str
    have: float
    need: float

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "have": self.have, "need": self.need}

    def to_public_dict(self) -> dict[str, Any]:
        """Forma para a tela: `have`/`need`/`unit` só nos motivos de CONTAGEM (`REASON_COUNT_UNITS`); nos demais
        (sim/não e faixa plausível) saem `null`, porque "0 de 1" ou "4.900 de 4.800" enganam."""
        unidade = REASON_COUNT_UNITS.get(self.code)
        if unidade is None:
            return {"code": self.code, "have": None, "need": None, "unit": None}
        return {
            "code": self.code,
            "have": round(self.have, WEIGHT_KG_PUBLIC_DECIMALS),
            "need": round(self.need, WEIGHT_KG_PUBLIC_DECIMALS),
            "unit": unidade,
        }


@dataclass(frozen=True)
class IntakeCoverage:
    """Cobertura de consumo do período ALINHADO ao peso (janela escolhida, a partir do último degrau de patamar):
    dias completos por origem, parciais e ausentes, e a fração completa contra `MIN_INTAKE_COVERAGE_SHARE`.
    `worst_half_share`: a fração completa da pior metade do período (consumo concentrado num pedaço só da janela não
    representa o período da inclinação)."""

    window_days: int
    aligned_days: int
    complete_intake_rule: int
    complete_manual_close: int
    partial: int
    missing: int
    worst_half_share: float
    complete_auto_close: int = 0

    @property
    def complete(self) -> int:
        return self.complete_intake_rule + self.complete_manual_close + self.complete_auto_close

    @property
    def share(self) -> float:
        return self.complete / self.aligned_days if self.aligned_days else 0.0

    def to_dict(self, digits: Optional[int] = None) -> dict[str, Any]:
        return {
            "window_days": self.window_days,
            "aligned_days": self.aligned_days,
            "complete": self.complete,
            "complete_intake_rule": self.complete_intake_rule,
            "complete_manual_close": self.complete_manual_close,
            # Só quando há: sem fechamento automático o retrato gravado fica idêntico ao anterior.
            **({"complete_auto_close": self.complete_auto_close} if self.complete_auto_close else {}),
            "partial": self.partial,
            "missing": self.missing,
            "share": _pub_opt(self.share, digits),
            "worst_half_share": _pub_opt(self.worst_half_share, digits),
            "min_share": MIN_INTAKE_COVERAGE_SHARE,
        }


@dataclass(frozen=True)
class CompositionSensitivity:
    """Gasto observado com a densidade do dono para a massa gorda × `COMPOSITION_FAT_MASS_FACTOR_RANGE`.
    `observed_low/high` = menor e maior gasto observado nessa faixa."""

    fat_mass_kg: float
    fat_mass_factor_low: float
    fat_mass_factor_high: float
    observed_low_kcal: float
    observed_high_kcal: float

    def to_dict(self, kcal_digits: Optional[int] = None, share_digits: Optional[int] = None) -> dict[str, Any]:
        return {
            "fat_mass_kg": _pub_opt(self.fat_mass_kg, share_digits),
            "fat_mass_factor_low": self.fat_mass_factor_low,
            "fat_mass_factor_high": self.fat_mass_factor_high,
            "observed_tdee_low": _pub_opt(self.observed_low_kcal, kcal_digits),
            "observed_tdee_high": _pub_opt(self.observed_high_kcal, kcal_digits),
        }


@dataclass(frozen=True)
class ObservedTerms:
    """Termos do gasto observado guardado (#538): observado = ingestão média − inclinação × densidade.
    `intake_days` = dias completos do período alinhado que entraram na média."""

    intake_mean_kcal: float
    intake_days: int
    density_kcal_per_kg: float
    slope_term_kcal: float
    slope_kg_per_day: float  # inclinação usada no termo: slope_term_kcal = slope_kg_per_day × densidade

    def to_dict(self, kcal_digits: Optional[int] = None) -> dict[str, Any]:
        publico = kcal_digits is not None
        return {
            "slope_kg_per_day": _pub_opt(self.slope_kg_per_day, SLOPE_KG_PER_DAY_PUBLIC_DECIMALS if publico else None),
            "slope_kg_per_week": _pub_opt(
                self.slope_kg_per_day * DAYS_PER_WEEK, WEIGHT_KG_PUBLIC_DECIMALS if publico else None
            ),
            "intake_mean_kcal": _pub_opt(self.intake_mean_kcal, kcal_digits),
            "intake_days": self.intake_days,
            "energy_density_kcal_per_kg": _pub_opt(self.density_kcal_per_kg, kcal_digits),
            "slope_term_kcal": _pub_opt(self.slope_term_kcal, kcal_digits),
        }


@dataclass(frozen=True)
class AdaptiveEnergyState:
    """Estado do dia (retrato no espírito do `DailyEnergySnapshot`, spec §18).

    v3: `window` é o buffer dos últimos `EXTENDED_WINDOW_DAYS` dias; `window_days` é o tamanho da janela ESCOLHIDA
    (`window_selection_reason`) e `valid_days` os dias completos do período alinhado que entraram na média.
    `confidence` É a qualidade 0–1 (o menor de `quality_components`; teto `SUSPENDED_CONFIDENCE_CAP` com a janela
    inválida). Não é probabilidade de acerto. O peso da mistura com a estimativa inicial é `mix_weight`: 0 até a
    primeira evidência suficiente (`MIX_EVIDENCE_MIN_CONFIDENCE`), depois sobe até 1 com passo máximo
    `MIX_WEIGHT_MAX_DAILY_STEP` por dia e nunca recua (v5.1, #547; base = inicial + (adaptativo − inicial) × peso)."""

    day: date
    window: tuple[WindowDay, ...]
    trend: TrendState
    bmr_kcal: Optional[float]
    fat_mass_kg: Optional[float]
    bootstrap_today_kcal: Optional[float]
    bootstrap_mean_kcal: Optional[float]
    observed_kcal: Optional[float]
    adaptive_kcal: Optional[float]
    last_update_day: Optional[date]
    base_kcal: Optional[float]
    confidence: float
    valid_days: int
    window_days: int
    activity_today_kcal: Optional[float]
    activity_average_kcal: Optional[float]
    activity_adjustment_kcal: float
    estimated_today_kcal: Optional[float]
    weight: WeightWindow
    flags: tuple[str, ...] = ()
    suspension_reasons: tuple[Shortfall, ...] = ()
    algorithm_version: str = ALGORITHM_VERSION
    window_selection_reason: str = WINDOW_REASON_PRIMARY
    intake_coverage: Optional[IntakeCoverage] = None
    quality_components: tuple[tuple[str, float], ...] = ()
    quality_inputs: tuple[tuple[str, Optional[float]], ...] = ()
    observed_uncertainty_kcal: Optional[float] = None
    # Incerteza da última atualização válida, sem o alargamento da suspensão (v5.1; interno, fora do payload).
    observed_uncertainty_base_kcal: Optional[float] = None
    composition: Optional[CompositionSensitivity] = None
    mix_weight: float = 0.0
    # v4: eventos do plano (dia, `EVENT_KIND_*`) detectados em `plan_lookback + window`; `plan_lookback` = os
    # `EVENT_TARGET_WINDOW_DAYS` dias que já saíram do buffer (bloco "antes" da mudança de meta no começo do buffer).
    plan_events: tuple[tuple[date, str], ...] = ()
    plan_lookback: tuple[WindowDay, ...] = ()
    observed_terms: Optional[ObservedTerms] = None
    # v5.2: base_kcal / trend_kg dos últimos `KCAL_PER_KG_JUMP_DAYS` dias anteriores (o mais antigo primeiro; interno).
    kcal_per_kg_recent: tuple[Optional[float], ...] = ()

    @property
    def selected_window(self) -> tuple[WindowDay, ...]:
        """Os dias da janela escolhida (os últimos `window_days` do buffer)."""
        return self.window[-self.window_days:] if self.window_days else ()

    @property
    def complete_days(self) -> int:
        """Dias COMPLETE da janela escolhida (= `valid_days`, salvo depois de um degrau de patamar do peso)."""
        return sum(1 for w in self.selected_window if w.status is DayStatus.COMPLETE)

    @property
    def manually_closed_days(self) -> int:
        """Dias da janela escolhida que contam como completos POR causa do fechamento manual."""
        return sum(1 for w in self.selected_window if w.completeness_source == COMPLETENESS_SOURCE_MANUAL_CLOSE)

    @property
    def auto_closed_days(self) -> int:
        """Dias da janela escolhida que contam como completos POR causa do fechamento automático."""
        return sum(1 for w in self.selected_window if w.completeness_source == COMPLETENESS_SOURCE_AUTO_CLOSE)

    @property
    def estimate_age_days(self) -> Optional[int]:
        """Dias desde a última atualização válida do adaptativo (0 = atualizou hoje; None = nunca)."""
        return None if self.last_update_day is None else (self.day - self.last_update_day).days

    @property
    def quality_reasons(self) -> tuple[str, ...]:
        """Componentes abaixo de 1, do mais fraco ao mais forte (o primeiro é o que limita a qualidade)."""
        return tuple(c for c, v in sorted(self.quality_components, key=lambda kv: kv[1]) if v < 1.0)

    def _v3_dict(self, public: bool) -> dict[str, Any]:
        """Campos acrescentados na v3 (payload aditivo: nenhuma chave da v2 muda de nome ou sai)."""
        kcal = ROUNDING_DIGITS_PUBLIC if public else None
        frac = CONFIDENCE_PUBLIC_DECIMALS if public else None
        return {
            "window_selection_reason": self.window_selection_reason,
            "intake_coverage": None if self.intake_coverage is None else self.intake_coverage.to_dict(frac),
            "quality_components": {k: _pub_opt(v, frac) for k, v in self.quality_components},
            "quality_reasons": list(self.quality_reasons),
            "quality_inputs": {k: _pub_opt(v, frac) for k, v in self.quality_inputs},
            "weight_slope_se_kg_per_day": _pub_opt(
                self.weight.slope_se_kg_per_day, SLOPE_KG_PER_DAY_PUBLIC_DECIMALS if public else None
            ),
            "max_weighin_gap_days": self.weight.max_gap_days,
            "observed_uncertainty_kcal": _pub_opt(self.observed_uncertainty_kcal, kcal),
            "composition_sensitivity": None if self.composition is None else self.composition.to_dict(kcal, frac),
            "observed_terms": None if self.observed_terms is None else self.observed_terms.to_dict(kcal),
            "estimate_age_days": self.estimate_age_days,
            "mix_weight": _pub_opt(self.mix_weight, frac),
            # v4 (aditivo): eventos do plano e degrau de peso estimado em cada um (None = não estimado).
            "plan_events": [{"date": d.isoformat(), "kind": k} for d, k in self.plan_events],
            "event_steps_kg": [
                {"date": d.isoformat(), "kg": _pub_opt(kg, WEIGHT_KG_PUBLIC_DECIMALS if public else None)}
                for d, kg in zip(self.weight.event_days, self.weight.event_steps_kg)
            ],
            # v5 (aditivo): dias da janela escolhida fora do cálculo por fase (refeed/diet break + washout).
            "phase_excluded_days": [w.day.isoformat() for w in self.selected_window if w.phase_excluded],
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "date": self.day.isoformat(),
            "bmr": self.bmr_kcal,
            "bootstrap_tdee": self.bootstrap_today_kcal,
            "bootstrap_mean_tdee": self.bootstrap_mean_kcal,
            "observed_tdee": self.observed_kcal,
            "adaptive_tdee": self.adaptive_kcal,
            "base_tdee": self.base_kcal,
            "activity_calories_today": self.activity_today_kcal,
            "average_activity_calories": self.activity_average_kcal,
            "activity_adjustment": self.activity_adjustment_kcal,
            "estimated_tdee_today": self.estimated_today_kcal,
            "confidence": self.confidence,
            "valid_days": self.valid_days,
            "window_days": self.window_days,
            "last_update_date": self.last_update_day.isoformat() if self.last_update_day else None,
            "trend_weight_kg": self.trend.trend_kg,
            "weight_slope_kg_per_day": self.weight.slope_kg_per_day,
            "suspension_reasons": [r.to_dict() for r in self.suspension_reasons],
            "algorithm_version": self.algorithm_version,
            "data_quality_flags": list(self.flags),
            **self._v3_dict(public=False),
        }

    def to_public_dict(self) -> dict[str, Any]:
        """Forma para API/tela: kcal em `ROUNDING_DIGITS_PUBLIC`, confiança com 2 casas + `confidence_level`,
        inclinação por dia e por semana. Mesmas chaves de `to_dict` mais `confidence_level` e
        `weight_slope_kg_per_week`."""
        d = self.to_dict()
        for chave in (
            "bmr",
            "bootstrap_tdee",
            "bootstrap_mean_tdee",
            "observed_tdee",
            "adaptive_tdee",
            "base_tdee",
            "activity_calories_today",
            "average_activity_calories",
            "activity_adjustment",
            "estimated_tdee_today",
        ):
            d[chave] = _pub(d[chave], ROUNDING_DIGITS_PUBLIC)
        inclinacao = self.weight.slope_kg_per_day
        d["confidence"] = round(self.confidence, CONFIDENCE_PUBLIC_DECIMALS)
        d["confidence_level"] = confidence_level(self.confidence).value
        d["trend_weight_kg"] = _pub(d["trend_weight_kg"], WEIGHT_KG_PUBLIC_DECIMALS)
        d["weight_slope_kg_per_day"] = _pub(inclinacao, SLOPE_KG_PER_DAY_PUBLIC_DECIMALS)
        d["weight_slope_kg_per_week"] = _pub(None if inclinacao is None else inclinacao * DAYS_PER_WEEK, WEIGHT_KG_PUBLIC_DECIMALS)
        d["suspension_reasons"] = [r.to_public_dict() for r in self.suspension_reasons]
        d.update(self._v3_dict(public=True))
        return d


def resolve_day_bmr(recorded_bmr_kcal: Any, fallback_bmr_kcal: Any, default_bmr_kcal: Any = None) -> Optional[float]:
    """TMB do dia no histórico e na estimativa inicial (regra ÚNICA, decisão de desenho): a gravada na meta do dia, se
    válida (> 0); senão a da fórmula do PLANO em jogo (`fallback`); senão a da fórmula PADRÃO (`default`, para dia sem
    plano); senão `None`. O serviço só entrega os valores calculados (`bmr.bmr` com `plan.history_bmr_formula`)."""
    for candidata in (recorded_bmr_kcal, fallback_bmr_kcal, default_bmr_kcal):
        valida = positive_number(candidata)
        if valida is not None:
            return valida
    return None


def latest_bmr(bmrs: Iterable[Any]) -> Optional[float]:
    """TMB mais recente (decisão de desenho): a ÚLTIMA válida (> 0) na ordem dada (cronológica); `None` sem nenhuma.
    É a TMB usada no desconto do repouso das atividades brutas."""
    ultima: Optional[float] = None
    for valor in bmrs:
        valida = positive_number(valor)
        if valida is not None:
            ultima = valida
    return ultima


def shadow_day_state(
    day: date, today: date, has_record: bool, is_complete: bool, manually_closed: bool = False
) -> DayState:
    """Estado do dia para a sombra, INDEPENDENTE de haver plano: hoje/futuro = `OPEN_TODAY` (MISSING);
    registro completo (energia + 3 macros, `weekly_budget.intake_macros`) = `LOGGED`; registro sem
    completude = `INCOMPLETE`; sem registro = `NO_RECORD`.

    Fechamento manual (Lote G): dia PASSADO fechado com registro vale `LOGGED` mesmo sem as 3 macros (a energia é o
    que o gasto adaptativo usa); sem registro, fechar não inventa ingestão: `NO_RECORD`. Fechar HOJE não muda nada
    para o próprio dia (continua `OPEN_TODAY`, a meta de hoje não se move): o fechamento passa a valer quando o dia
    vira passado, isto é, a partir de amanhã."""
    if day >= today:
        return DayState.OPEN_TODAY
    if not has_record:
        return DayState.NO_RECORD
    return DayState.LOGGED if (is_complete or manually_closed) else DayState.INCOMPLETE


def close_source(stored: Any) -> str:
    """Origem de um fechamento gravado: ausente ou desconhecida = `manual` (os fechamentos antigos são todos manuais)."""
    return CLOSE_SOURCE_AUTO if stored == CLOSE_SOURCE_AUTO else CLOSE_SOURCE_MANUAL


def classify_day_with_source(
    day_state: DayState, intake_kcal: Any, bmr_kcal: Any, manually_closed: bool = False, closure_source: Any = None
) -> tuple[DayStatus, Optional[str]]:
    """Status do dia e origem da completude (`COMPLETENESS_SOURCE_*`; None se não é COMPLETE).

    Sem fechamento: COMPLETE só para dia LOGGED com ingestão >= fração da TMB (decisão D3), origem `intake_rule`.
    Fechamento (Lote G): dia com registro (LOGGED ou INCOMPLETE) e ingestão de energia conhecida é COMPLETE sem exigir
    a fração da TMB, origem `manual_close` ou, se a rotina fechou (`closure_source`, #643), `auto_close` (vale também
    quando a regra já o completaria: a origem diz quem fechou, e reabrir o dia volta à regra). `manually_closed` é
    "o dia está fechado"; sem ingestão conhecida, o fechamento não completa o dia."""
    ingestao = non_negative_number(intake_kcal)
    if manually_closed and day_state in (DayState.LOGGED, DayState.INCOMPLETE) and ingestao is not None:
        if close_source(closure_source) == CLOSE_SOURCE_AUTO:
            return DayStatus.COMPLETE, COMPLETENESS_SOURCE_AUTO_CLOSE
        return DayStatus.COMPLETE, COMPLETENESS_SOURCE_MANUAL_CLOSE
    if day_state is DayState.INCOMPLETE:
        return DayStatus.PARTIAL, None
    if day_state is not DayState.LOGGED:
        return DayStatus.MISSING, None
    tmb = positive_number(bmr_kcal)
    if ingestao is None or tmb is None or ingestao < COMPLETE_MIN_INTAKE_BMR_SHARE * tmb:
        return DayStatus.PARTIAL, None
    return DayStatus.COMPLETE, COMPLETENESS_SOURCE_INTAKE_RULE


def classify_day(day_state: DayState, intake_kcal: Any, bmr_kcal: Any, manually_closed: bool = False) -> DayStatus:
    """COMPLETE só para dia LOGGED com ingestão >= fração da TMB (decisão D3), ou dia fechado à mão (Lote G).
    Ver `classify_day_with_source`."""
    return classify_day_with_source(day_state, intake_kcal, bmr_kcal, manually_closed)[0]


def _mean(values: Sequence[float]) -> Optional[float]:
    return sum(values) / len(values) if values else None


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _confirmed_activity(entry: DayInput) -> Optional[float]:
    """kcal ativas do dia se confirmado e válido; None se não confirmado."""
    if entry.activity_confirmed is not True:
        return None
    if entry.active_kcal is None:
        return 0.0
    return non_negative_number(entry.active_kcal)


def _empty_input(day: date) -> DayInput:
    return DayInput(day=day, day_state=DayState.NO_RECORD)


def detect_plan_events(days: Sequence[Any]) -> tuple[tuple[date, str], ...]:
    """Eventos conhecidos do plano (v4, #385 L93) em dias CONSECUTIVOS com `.day`, `.strategy`, `.kcal_target` e `.plan_id`
    (`DayInput` ou `WindowDay`). Devolve (dia, `EVENT_KIND_*`) em ordem.

    - Troca de estratégia: o dia em que a estratégia difere da última conhecida (None não conta nem apaga a última).
    - Mudança de meta: |média da meta dos `EVENT_TARGET_WINDOW_DAYS` dias a partir do dia − média dos anteriores| >=
      `EVENT_TARGET_CHANGE_KCAL`, julgada só com os dois blocos completos (todos os dias com meta). Numa sequência de
      dias acima do limiar, o evento fica no dia de maior |diferença| (o primeiro em empate). Só vale com troca do
      PLANO vigente (`.plan_id` diferente do último conhecido) no bloco anterior ou no que começa no dia: no adaptativo a
      meta gravada segue a própria estimativa, e a deriva dela não é evento (sem `plan_id`, nenhuma mudança de meta é).
    - A troca de estratégia (data exata) descarta mudanças de meta a menos de `EVENT_MIN_SPACING_DAYS` dela (antes ou
      depois); dos demais, eventos a menos de `EVENT_MIN_SPACING_DAYS` do anterior mantido fundem-se nele."""

    def _trocas(valores: Sequence[Any]) -> list[int]:
        """Índices em que o valor difere do último conhecido (None não conta nem apaga o último)."""
        indices, ultimo = [], None
        for k, v in enumerate(valores):
            if v is not None:
                if ultimo is not None and v != ultimo:
                    indices.append(k)
                ultimo = v
        return indices

    candidatos: list[tuple[date, str]] = [(days[k].day, EVENT_KIND_STRATEGY) for k in _trocas([d.strategy for d in days])]
    trocas_plano = _trocas([d.plan_id for d in days])
    n = EVENT_TARGET_WINDOW_DAYS
    metas = [None if d.kcal_target is None else float(d.kcal_target) for d in days]
    diferencas: list[Optional[float]] = [None] * len(days)
    for i in range(n, len(days) - n + 1):
        antes, depois = metas[i - n:i], metas[i:i + n]
        if None not in antes and None not in depois:
            diferencas[i] = sum(depois) / n - sum(antes) / n

    def _acima(i: int) -> bool:
        return diferencas[i] is not None and abs(diferencas[i]) >= EVENT_TARGET_CHANGE_KCAL

    i = 0
    while i < len(days):
        if not _acima(i):
            i += 1
            continue
        fim = i
        while fim + 1 < len(days) and _acima(fim + 1):
            fim += 1
        ancora = max(range(i, fim + 1), key=lambda k: abs(diferencas[k]))  # max devolve o primeiro em empate
        # Trecho que começa no primeiro índice avaliável está truncado à esquerda (o máximo real saiu da sequência).
        if i > n and any(ancora - n <= k < ancora + n for k in trocas_plano):
            candidatos.append((days[ancora].day, EVENT_KIND_TARGET))
        i = fim + 1
    estrategias = [dia for dia, tipo in candidatos if tipo == EVENT_KIND_STRATEGY]
    candidatos = [
        (dia, tipo) for dia, tipo in candidatos
        if tipo == EVENT_KIND_STRATEGY or all(abs((dia - e).days) >= EVENT_MIN_SPACING_DAYS for e in estrategias)
    ]
    eventos: list[tuple[date, str]] = []
    for dia, tipo in sorted(candidatos):
        if eventos and (dia - eventos[-1][0]).days < EVENT_MIN_SPACING_DAYS:
            continue
        eventos.append((dia, tipo))
    return tuple(eventos)


def step(prev: Optional[AdaptiveEnergyState], entry: DayInput) -> AdaptiveEnergyState:
    """Avança o estado um dia. Dias pulados entre o anterior e `entry` viram MISSING."""
    if prev is not None:
        if entry.day <= prev.day:
            raise ValueError("step exige dia posterior ao do estado anterior")
        dia = prev.day + timedelta(days=1)
        while dia < entry.day:
            prev = _advance(prev, _empty_input(dia))
            dia += timedelta(days=1)
    return _advance(prev, entry)


def replay(entries: Iterable[DayInput], initial: Optional[AdaptiveEnergyState] = None) -> list[AdaptiveEnergyState]:
    """Dobra as entradas (ordenadas por dia) a partir de `initial`; um estado por entrada."""
    estados: list[AdaptiveEnergyState] = []
    atual = initial
    for entrada in sorted(entries, key=lambda e: e.day):
        atual = step(atual, entrada)
        estados.append(atual)
    return estados


def _ramp(value: float, zero_at: float, full_at: float) -> float:
    """Rampa linear limitada a 0..1: 0 em `zero_at`, 1 em `full_at` (decrescente quando `full_at < zero_at`)."""
    return _clamp((value - zero_at) / (full_at - zero_at), 0.0, 1.0)


# Motivos de AMOSTRAGEM (a janela ampliada pode resolvê-los); os demais (plausibilidade, massa gorda) não.
_SAMPLING_REASONS: Final[frozenset[str]] = frozenset({
    REASON_COMPLETE_DAYS_BELOW_MIN,
    REASON_INTAKE_COVERAGE_BELOW_MIN,
    REASON_WEIGHT_HISTORY_SHORT,
    REASON_WEIGHINS_BELOW_MIN,
    REASON_SLOPE_UNAVAILABLE,
})


@dataclass(frozen=True)
class _WindowEval:
    """Avaliação de UMA janela candidata (principal ou ampliada)."""

    days: tuple[WindowDay, ...]
    weight: WeightWindow
    coverage: IntakeCoverage
    intake_mean: Optional[float]
    intake_se: Optional[float]
    reasons: tuple[Shortfall, ...]
    sampling_ok: bool
    observed: Optional[float]
    slope_se_kcal: Optional[float]


def _complete_share(days: Sequence[WindowDay]) -> float:
    return sum(1 for w in days if w.status is DayStatus.COMPLETE) / len(days) if days else 0.0


def _assess_weight(days: Sequence[WindowDay], history_days: int, events: tuple[date, ...]) -> WeightWindow:
    """Peso da janela. Sem dia de fase: `assess_window` direto (caminho da v4). Com dia de fase (v5): a regressão
    (inclinação, EP, segmento, degraus de evento) usa as pesagens sem os dias de fase/washout (nem o `level_shift`
    deles); frequência, maior lacuna e as flags de contagem vêm das pesagens reais."""
    pontos = [w.weight for w in days]
    real = assess_window(pontos, history_days, events, EVENT_TRANSITION_DAYS)
    if not any(w.phase_excluded for w in days):
        return real
    mascarados = [
        replace(p, measured_kg=None, level_shift=False) if w.phase_excluded else p for p, w in zip(pontos, days)
    ]
    reg = assess_window(mascarados, history_days, events, EVENT_TRANSITION_DAYS)
    contagem = (FLAG_WEIGHINS_BELOW_MIN, FLAG_WEIGHINS_BELOW_RECOMMENDED)
    flags = [f for f in real.flags if f != FLAG_WEIGHT_LEVEL_SHIFT] + [f for f in reg.flags if f not in contagem]
    return replace(
        reg,
        weighin_days=real.weighin_days,
        weighins_per_week=real.weighins_per_week,
        max_gap_days=real.max_gap_days,
        flags=tuple(dict.fromkeys(flags)),
        sufficient=reg.slope.slope_kg_per_day is not None
        and real.history_days >= MIN_HISTORY_DAYS
        and real.weighins_per_week >= MIN_WEIGHINS_PER_WEEK,
    )


def _evaluate_window(
    days: tuple[WindowDay, ...], history_days: int, tmb: Optional[float], densidade: Optional[float],
    events: tuple[date, ...] = (),
) -> _WindowEval:
    """Peso, cobertura, motivos e gasto observado de uma janela. ALINHAMENTO: consumo e peso do mesmo período, a
    partir do último degrau de patamar do peso (`WeightWindow.segment_start`), porque a inclinação também parte dele.
    `events`: dias de evento do plano (v4), com degrau e transição de `EVENT_TRANSITION_DAYS` na regressão do peso."""
    peso = _assess_weight(days, history_days, events)
    # v5: só as PESAGENS dos dias de fase/washout saem (`_assess_weight`); o consumo entra, pois a inclinação já tem a energia deles.
    alinhado = days[peso.segment_start:]
    completos = [w for w in alinhado if w.status is DayStatus.COMPLETE]
    metade = len(alinhado) // 2
    pior_metade = min(_complete_share(alinhado[:metade]), _complete_share(alinhado[metade:])) if metade else 0.0
    manuais = sum(1 for w in completos if w.completeness_source == COMPLETENESS_SOURCE_MANUAL_CLOSE)
    automaticos = sum(1 for w in completos if w.completeness_source == COMPLETENESS_SOURCE_AUTO_CLOSE)
    cobertura = IntakeCoverage(
        window_days=len(days),
        aligned_days=len(alinhado),
        complete_intake_rule=len(completos) - manuais - automaticos,
        complete_manual_close=manuais,
        complete_auto_close=automaticos,
        partial=sum(1 for w in alinhado if w.status is DayStatus.PARTIAL),
        missing=sum(1 for w in alinhado if w.status is DayStatus.MISSING),
        worst_half_share=pior_metade,
    )
    motivos: list[Shortfall] = []
    if len(completos) < MIN_COMPLETE_DAYS_IN_WINDOW:
        motivos.append(Shortfall(REASON_COMPLETE_DAYS_BELOW_MIN, len(completos), MIN_COMPLETE_DAYS_IN_WINDOW))
    elif cobertura.share < MIN_INTAKE_COVERAGE_SHARE:
        motivos.append(Shortfall(REASON_INTAKE_COVERAGE_BELOW_MIN, cobertura.share, MIN_INTAKE_COVERAGE_SHARE))
    por_peso = False
    if peso.history_days < MIN_HISTORY_DAYS:
        motivos.append(Shortfall(REASON_WEIGHT_HISTORY_SHORT, peso.history_days, MIN_HISTORY_DAYS))
        por_peso = True
    if peso.weighins_per_week < MIN_WEIGHINS_PER_WEEK:
        motivos.append(Shortfall(REASON_WEIGHINS_BELOW_MIN, peso.weighins_per_week, MIN_WEIGHINS_PER_WEEK))
        por_peso = True
    inclinacao = peso.slope_kg_per_day
    if inclinacao is None and not por_peso:
        motivos.append(Shortfall(REASON_SLOPE_UNAVAILABLE, 0, 1))
    amostragem_ok = not any(m.code in _SAMPLING_REASONS for m in motivos)
    limite_dia = MAX_PLAUSIBLE_WEEKLY_CHANGE_KG / DAYS_PER_WEEK
    if inclinacao is not None and abs(inclinacao) > limite_dia:
        motivos.append(Shortfall(REASON_SLOPE_IMPLAUSIBLE, abs(inclinacao) * DAYS_PER_WEEK, MAX_PLAUSIBLE_WEEKLY_CHANGE_KG))
    if densidade is None:
        motivos.append(Shortfall(REASON_FAT_MASS_MISSING, 0, 1))
    ingestoes = [w.intake_kcal for w in completos if w.intake_kcal is not None]
    media_ingestao = _mean(ingestoes)
    erro_ingestao: Optional[float] = None
    if len(ingestoes) >= 2 and media_ingestao is not None:
        variancia = sum((x - media_ingestao) ** 2 for x in ingestoes) / (len(ingestoes) - 1)
        erro_ingestao = (variancia / len(ingestoes)) ** 0.5
    observado: Optional[float] = None
    if media_ingestao is not None and inclinacao is not None and densidade is not None:
        observado = media_ingestao - inclinacao * densidade
        if tmb is not None:
            minimo, maximo = OBSERVED_BMR_SHARE_RANGE
            if observado < minimo * tmb or observado > maximo * tmb:
                violado = minimo * tmb if observado < minimo * tmb else maximo * tmb
                motivos.append(Shortfall(REASON_OBSERVED_IMPLAUSIBLE, observado, violado))
    erro_kcal = (
        peso.slope_se_kg_per_day * densidade
        if peso.slope_se_kg_per_day is not None and densidade is not None else None
    )
    return _WindowEval(
        days, peso, cobertura, media_ingestao, erro_ingestao, tuple(motivos), amostragem_ok, observado, erro_kcal
    )


def _composition_sensitivity(janela: _WindowEval, massa_gorda: Optional[float]) -> Optional[CompositionSensitivity]:
    """Gasto observado com a densidade do dono para a massa gorda × `COMPOSITION_FAT_MASS_FACTOR_RANGE` (sensibilidade,
    não ajuste). A densidade cresce com a massa gorda, então a faixa contém o observado com a massa gorda real."""
    inclinacao = janela.weight.slope_kg_per_day
    if janela.intake_mean is None or inclinacao is None or massa_gorda is None:
        return None
    baixo, alto = COMPOSITION_FAT_MASS_FACTOR_RANGE
    valores = []
    for fator in (baixo, alto):
        densidade = tissue_energy_density(massa_gorda * fator)
        if densidade is None:
            return None
        valores.append(janela.intake_mean - inclinacao * densidade)
    return CompositionSensitivity(massa_gorda, baixo, alto, min(valores), max(valores))


def _advance(prev: Optional[AdaptiveEnergyState], entry: DayInput) -> AdaptiveEnergyState:
    janela_anterior = prev.window if prev else ()
    tmb = positive_number(entry.bmr_kcal) or (prev.bmr_kcal if prev else None)
    massa_gorda = non_negative_number(entry.fat_mass_kg)
    if massa_gorda is None and prev is not None:
        massa_gorda = prev.fat_mass_kg
    estado_peso, ponto = trend_step(
        prev.trend if prev else TrendState(), entry.day, entry.weights_kg, entry.weigh_contexts
    )
    status, origem_completude = classify_day_with_source(
        entry.day_state, entry.intake_kcal, tmb, entry.manually_closed, entry.closure_source
    )
    ativas = _confirmed_activity(entry)
    flags: list[str] = []

    esperada = _mean([w.active_kcal for w in janela_anterior[-WINDOW_DAYS:] if w.active_kcal is not None])
    bootstrap: Optional[float] = None
    if tmb is None:
        flags.append(FLAG_BMR_MISSING)
    else:
        bootstrap = tmb * BOOTSTRAP_ACTIVITY_FACTOR
        usada = ativas if ativas is not None else esperada
        if usada is None:
            flags.append(FLAG_BOOTSTRAP_ACTIVITY_UNKNOWN)
        else:
            bootstrap += usada

    ingestao = non_negative_number(entry.intake_kcal) if status is DayStatus.COMPLETE else None
    # v5: fora do cálculo no dia de fase e no assentamento do tipo (o buffer tem os dias anteriores).
    excluido = entry.phase_kind in DAY_PHASE_KINDS or any(
        w.phase_kind is kind for kind, dias in PHASE_WASHOUT_DAYS.items() for w in janela_anterior[-dias:]
    )
    novo = WindowDay(
        entry.day, status, ingestao, ativas, bootstrap, ponto, origem_completude, entry.strategy, entry.kcal_target,
        entry.plan_id, entry.phase_kind, excluido,
    )
    combinado = tuple(janela_anterior) + (novo,)
    buffer = combinado[-EXTENDED_WINDOW_DAYS:]
    principal = buffer[-WINDOW_DAYS:]
    # Eventos (v4): recalculados todo dia de `lookback + buffer` (sem acumular), logo `replay` == `step` a step.
    lookback = ((prev.plan_lookback if prev else ()) + combinado[:-EXTENDED_WINDOW_DAYS])[-EVENT_TARGET_WINDOW_DAYS:]
    # A meta do próprio dia depende desta estimativa: só a de dias ANTERIORES entra na detecção (sem realimentação).
    eventos_plano = detect_plan_events(lookback + buffer[:-1] + (replace(novo, kcal_target=None),))
    dias_evento = tuple(d for d, _ in eventos_plano)

    # Janela (v3): avalia a principal e, com buffer maior, a ampliada; escolhe pelo critério de `WINDOW_REASON_*`.
    historico = history_days_of(estado_peso, entry.day)
    densidade = tissue_energy_density(massa_gorda)
    prim = _evaluate_window(principal, historico, tmb, densidade, dias_evento)
    escolhida, motivo_janela, ampla = prim, WINDOW_REASON_PRIMARY, None
    if len(buffer) > WINDOW_DAYS:
        ampla = _evaluate_window(buffer, historico, tmb, densidade, dias_evento)
        # Consumo concentrado numa metade da ampla compara semanas de consumo com a inclinação do período inteiro:
        # sem cobertura mínima em CADA metade, a ampla não é candidata nem comparador de estabilidade (#385 L92).
        if ampla.coverage.worst_half_share < MIN_INTAKE_COVERAGE_SHARE:
            ampla = None
    if ampla is not None:
        if ampla.sampling_ok and not prim.sampling_ok:
            escolhida, motivo_janela = ampla, WINDOW_REASON_EXTENDED_LOW_SAMPLING
        elif ampla.sampling_ok and not ampla.reasons and densidade is not None and (
            prim.slope_se_kcal is None or prim.slope_se_kcal > WINDOW_EXTEND_SLOPE_SE_KCAL
        ):
            escolhida, motivo_janela = ampla, WINDOW_REASON_EXTENDED_IMPRECISE_SLOPE
    janela = escolhida.days
    peso = escolhida.weight
    dias_validos = escolhida.coverage.complete
    if any(w.status is DayStatus.PARTIAL for w in janela):
        flags.append(FLAG_PARTIAL_DAYS_EXCLUDED)
    if any(w.phase_excluded for w in janela):
        flags.append(FLAG_PHASE_DAYS_EXCLUDED)
    flags.extend(peso.flags)
    motivos = list(escolhida.reasons)
    observado = escolhida.observed

    observado_anterior = prev.observed_kcal if prev else None
    adaptativo_anterior = prev.adaptive_kcal if prev else None
    ultima_atualizacao = prev.last_update_day if prev else None
    adaptativo = adaptativo_anterior
    obs_guardado = observado_anterior
    if not motivos and observado is not None:
        obs_guardado = observado
        ultima_atualizacao = entry.day
        if adaptativo_anterior is None:
            adaptativo = observado
        else:
            suave = EXPENDITURE_ALPHA * observado + (1.0 - EXPENDITURE_ALPHA) * adaptativo_anterior
            adaptativo = _clamp(
                suave,
                adaptativo_anterior - EXPENDITURE_MAX_STEP_KCAL,
                adaptativo_anterior + EXPENDITURE_MAX_STEP_KCAL,
            )
            if adaptativo != suave:
                flags.append(FLAG_UPDATE_CLAMPED)
    else:
        flags.append(FLAG_UPDATE_SUSPENDED)

    # Qualidade (v3) = confiança: o menor componente; a cobertura de atividade é só informativa (o observado não a usa).
    cobertura = escolhida.coverage
    se_kcal = escolhida.slope_se_kcal
    componentes: list[tuple[str, float]] = [
        (QUALITY_INTAKE_COVERAGE, _ramp(cobertura.complete, *QUALITY_INTAKE_COMPLETE_DAYS_RAMP)),
        (QUALITY_WEIGHIN_FREQUENCY, _ramp(peso.weighins_per_week, *QUALITY_WEIGHINS_PER_WEEK_RAMP)),
        (QUALITY_WEIGHIN_GAP, _ramp(peso.max_gap_days, *QUALITY_WEIGHIN_GAP_DAYS_RAMP)),
        (QUALITY_SLOPE_PRECISION, 0.0 if se_kcal is None else _ramp(se_kcal, *QUALITY_SLOPE_SE_KCAL_RAMP)),
    ]
    diferenca: Optional[float] = None
    if ampla is not None and prim.observed is not None and ampla.observed is not None:
        diferenca = abs(prim.observed - ampla.observed)
        componentes.append((QUALITY_WINDOW_STABILITY, _ramp(diferenca, *QUALITY_WINDOW_DIFF_KCAL_RAMP)))
    cobertura_atividade = sum(1 for w in principal if w.active_kcal is not None) / len(principal)
    entradas_qualidade: tuple[tuple[str, Optional[float]], ...] = (
        ("intake_coverage_share", cobertura.share),
        ("intake_worst_half_share", cobertura.worst_half_share),
        ("weighins_per_week", peso.weighins_per_week),
        ("max_weighin_gap_days", float(peso.max_gap_days)),
        ("slope_se_kcal_per_day", se_kcal),
        ("window_difference_kcal", diferenca),
        # 1 = ampla elegível (consumo nas duas metades); 0 = buffer longo sem comparador válido.
        ("window_comparator_valid", None if len(buffer) <= WINDOW_DAYS else float(ampla is not None)),
        ("activity_coverage_share", cobertura_atividade),
    )
    # Incerteza e composição descrevem o observado GUARDADO: em suspensão a composição repete a do `prev` e a incerteza
    # guardada (`incerteza_base`) cresce com a idade do adaptativo (v5.1, #547).
    atualizou = not motivos and observado is not None
    incerteza_base = prev.observed_uncertainty_base_kcal if prev else None
    composicao = prev.composition if prev else None
    if not motivos and observado is not None:
        incerteza_base = None
        if se_kcal is not None:
            # Aproximação de 1 erro-padrão (não é intervalo de confiança): EP da inclinação × densidade e EP da média do
            # consumo, somados em quadratura como se independentes; v5.1: mais a diferença 28 × 42 dias (o limitante
            # da estabilidade), para confiança baixa alargar a incerteza em vez de mover a base. Não capta o erro
            # sistemático de registro nem o da densidade (este vai em `composition_sensitivity`).
            incerteza_base = (se_kcal**2 + (escolhida.intake_se or 0.0) ** 2 + (diferenca or 0.0) ** 2) ** 0.5
        composicao = _composition_sensitivity(escolhida, massa_gorda)
    incerteza = incerteza_base
    if incerteza_base is not None and not atualizou and ultima_atualizacao is not None:
        idade = (entry.day - ultima_atualizacao).days
        incerteza = (incerteza_base**2 + idade * UNCERTAINTY_DRIFT_KCAL_PER_SQRT_DAY**2) ** 0.5
    termos = prev.observed_terms if prev else None
    if not motivos and observado is not None:
        termos = ObservedTerms(
            escolhida.intake_mean, escolhida.coverage.complete, densidade,
            peso.slope_kg_per_day * densidade, peso.slope_kg_per_day,
        )

    # Confiança e base (médias da rotina sempre na janela PRINCIPAL: a rotina não oscila com a janela escolhida).
    media_bootstrap = _mean([w.bootstrap_kcal for w in principal if w.bootstrap_kcal is not None])
    if adaptativo is None:
        confianca = 0.0
        flags.append(FLAG_ADAPTIVE_UNAVAILABLE)
    else:
        confianca = min(v for _, v in componentes)
        if motivos:
            confianca = min(confianca, SUSPENDED_CONFIDENCE_CAP, prev.confidence if prev else confianca)
    # v5.1 (#547): o peso sai de 0 só com evidência suficiente; depois sobe a passo limitado até 1 em todo dia com
    # atualização válida e nunca recua (em suspensão, parado). `peso_anterior > 0` é a trava da evidência já vista.
    peso_anterior = prev.mix_weight if prev else 0.0
    peso_mistura = peso_anterior
    if atualizou and (peso_anterior > 0.0 or confianca >= MIX_EVIDENCE_MIN_CONFIDENCE):
        peso_mistura = min(1.0, peso_anterior + MIX_WEIGHT_MAX_DAILY_STEP)
    # v4 (P3): logo depois de um degrau de patamar, a precisão da inclinação ainda não é medível (poucas pesagens no
    # segmento novo); a qualidade cai a 0 por falta de dado, não por evidência ruim, então o peso da mistura fica parado.
    pesagens_segmento = sum(1 for w in janela[peso.segment_start:] if w.weight.used and not w.phase_excluded)
    if peso.segment_start > 0 and peso.slope_se_kg_per_day is None and pesagens_segmento < SLOPE_SE_MIN_READINGS:
        peso_mistura = peso_anterior
    if adaptativo is None:
        base = media_bootstrap
    elif media_bootstrap is None:
        base = adaptativo
    else:
        base = media_bootstrap + (adaptativo - media_bootstrap) * peso_mistura

    # Ajuste diário.
    media_atividade = _mean([w.active_kcal for w in principal if w.active_kcal is not None])
    ajuste = 0.0
    if ativas is None:
        flags.append(FLAG_ACTIVITY_PENDING)
    elif base is not None and media_atividade is not None:
        bruto = (ativas - media_atividade) * ACTIVITY_ADJUSTMENT_COEFFICIENT
        ajuste = _clamp(bruto, ACTIVITY_ADJUSTMENT_MIN_KCAL, ACTIVITY_ADJUSTMENT_MAX_KCAL)
        if ajuste != bruto:
            flags.append(FLAG_ADJUSTMENT_CLAMPED)
    estimado = base + ajuste if base is not None else None

    # v5.2: salto do gasto por kg em `KCAL_PER_KG_JUMP_DAYS` dias; só o excesso sobre o limiar alarga a incerteza exibida.
    tendencia = estado_peso.trend_kg
    kcal_por_kg = base / tendencia if base is not None and tendencia else None
    historico_kk = prev.kcal_per_kg_recent if prev else ()
    antes = historico_kk[0] if len(historico_kk) == KCAL_PER_KG_JUMP_DAYS else None
    if incerteza is not None and kcal_por_kg is not None and antes is not None:
        excesso = abs(kcal_por_kg - antes) - KCAL_PER_KG_JUMP_THRESHOLD
        if excesso > 0.0:
            incerteza = (incerteza**2 + (excesso * tendencia) ** 2) ** 0.5

    return AdaptiveEnergyState(
        day=entry.day,
        window=buffer,
        trend=estado_peso,
        bmr_kcal=tmb,
        fat_mass_kg=massa_gorda,
        bootstrap_today_kcal=bootstrap,
        bootstrap_mean_kcal=media_bootstrap,
        observed_kcal=obs_guardado,
        adaptive_kcal=adaptativo,
        last_update_day=ultima_atualizacao,
        base_kcal=base,
        confidence=confianca,
        valid_days=dias_validos,
        window_days=len(janela),
        activity_today_kcal=ativas,
        activity_average_kcal=media_atividade,
        activity_adjustment_kcal=ajuste,
        estimated_today_kcal=estimado,
        weight=peso,
        flags=tuple(dict.fromkeys(flags)),
        suspension_reasons=tuple(motivos),
        window_selection_reason=motivo_janela,
        intake_coverage=cobertura,
        quality_components=tuple(componentes),
        quality_inputs=entradas_qualidade,
        observed_uncertainty_kcal=incerteza,
        observed_uncertainty_base_kcal=incerteza_base,
        composition=composicao,
        mix_weight=peso_mistura,
        plan_events=eventos_plano,
        plan_lookback=lookback,
        observed_terms=termos,
        kcal_per_kg_recent=(historico_kk + (kcal_por_kg,))[-KCAL_PER_KG_JUMP_DAYS:],
    )


@dataclass(frozen=True)
class DayEnergyEstimate:
    """Gasto estimado de UM dia, pronto para a meta (`daily_target`, modo `adaptive_balance`) e para a tela.

    `estimated_kcal` = `base_kcal` + `adjustment_kcal` (todos em `ROUNDING_DIGITS_PUBLIC`). `bootstrap` = sem gasto
    adaptativo ainda (confiança 0; base = estimativa inicial por fórmula). `day_open` = hoje ou dia futuro: o ajuste
    pela atividade NUNCA é aplicado (spec §13); passados sem atividade confirmada ficam com `activity_pending`.
    `snapshot` é o retrato público do estado (`to_public_dict`) já com o ajuste que valeu para o dia."""

    day: date
    estimated_kcal: float
    base_kcal: float
    adjustment_kcal: float
    confidence: float
    confidence_level: str
    bootstrap: bool
    activity_pending: bool
    day_open: bool
    algorithm_version: str
    snapshot: Mapping[str, Any]
    history_unavailable: bool = False
    adjustment_state: Optional[str] = None  # `ADJUSTMENT_STATE_*`; None = o chamador não informou provisório (#364)
    provisional_activity_kcal: Optional[float] = None
    # Treino previsto de hoje (#385 L95a): o INCREMENTO que o previsto somou ao gasto (ajuste final − ajuste sem ele; None
    # quando o provisório venceu ou o histórico é curto), ou o aviso de histórico curto. Ausentes
    # (None/False) sem previsto: hash e retrato como antes.
    planned_adjustment_kcal: Optional[float] = None
    planned_history_short: bool = False

    def to_dict(self) -> dict[str, Any]:
        """O que entra no hash das entradas do dia (`DayContext.to_dict`): o necessário para reproduzir a meta."""
        dados: dict[str, Any] = {
            "day": self.day.isoformat(),
            "estimated_kcal": self.estimated_kcal,
            "base_kcal": self.base_kcal,
            "adjustment_kcal": self.adjustment_kcal,
            "confidence": self.confidence,
            "bootstrap": self.bootstrap,
            "algorithm_version": self.algorithm_version,
        }
        if self.history_unavailable:
            dados["history_unavailable"] = True
        if self.adjustment_state == ADJUSTMENT_STATE_PROVISIONAL:  # só aí o hash ganha campos (#364)
            dados["adjustment_state"] = self.adjustment_state
            dados["provisional_activity_kcal"] = self.provisional_activity_kcal
        if self.planned_adjustment_kcal is not None:
            dados["planned_adjustment_kcal"] = self.planned_adjustment_kcal
        if self.planned_history_short:
            dados["planned_history_short"] = True
        return dados

    def snapshot_dict(self) -> dict[str, Any]:
        """Retrato público do dia, gravado em `inputs_json.energy` e mostrado no cartão."""
        return dict(self.snapshot)


def _round_kcal(value: float) -> float:
    return round(float(value), ROUNDING_DIGITS_PUBLIC)


def _estimate_from(
    day: date, base_raw: float, adjustment_raw: float, confidence: float, bootstrap: bool, pending: bool, open_day: bool,
    snapshot: dict[str, Any], history_unavailable: bool = False,
    adjustment_state: Optional[str] = None, provisional_kcal: Optional[float] = None,
) -> DayEnergyEstimate:
    base = _round_kcal(base_raw)
    ajuste = _round_kcal(adjustment_raw)
    estimado = _round_kcal(base + ajuste)
    nivel = confidence_level(confidence).value
    snapshot = {
        **snapshot,
        "date": day.isoformat(),
        "base_tdee": base,
        "activity_adjustment": ajuste,
        "estimated_tdee_today": estimado,
        "confidence": round(confidence, CONFIDENCE_PUBLIC_DECIMALS),
        "confidence_level": nivel,
    }
    return DayEnergyEstimate(
        day=day,
        estimated_kcal=estimado,
        base_kcal=base,
        adjustment_kcal=ajuste,
        confidence=round(confidence, CONFIDENCE_PUBLIC_DECIMALS),
        confidence_level=nivel,
        bootstrap=bootstrap,
        activity_pending=pending,
        day_open=open_day,
        algorithm_version=ALGORITHM_VERSION,
        snapshot=snapshot,
        history_unavailable=history_unavailable,
        adjustment_state=adjustment_state,
        provisional_activity_kcal=None if provisional_kcal is None else _round_kcal(provisional_kcal),
    )


@dataclass(frozen=True)
class ProvisionalActivity:
    """Atividade provisória do dia (#364), por origem: `imported_kcal` (Intervals, já normalizada e deduplicada por
    `activity_energy`) e `app_only_kcal` (treino concluído no app sem atividade correspondente; entra SÓ aqui)."""

    imported_kcal: float = 0.0
    app_only_kcal: float = 0.0
    # Sessões do app que entraram em `app_only_kcal` e quantas por estimativa (MET): só exibição (natureza das kcal).
    app_only_sessions: int = 0
    app_only_estimated_sessions: int = 0
    # Sessões do app que ficaram fora (sem kcal e sem como estimar): só vira a flag `FLAG_APP_SESSION_WITHOUT_LOAD`.
    app_only_skipped_sessions: int = 0

    @property
    def total_kcal(self) -> float:
        return (non_negative_number(self.imported_kcal) or 0.0) + (non_negative_number(self.app_only_kcal) or 0.0)


def _provisional_adjustment(estado: AdaptiveEnergyState, prov: Optional[ProvisionalActivity]) -> Optional[tuple[float, bool]]:
    """(ajuste, limitado) pela MESMA fórmula do confirmado, com piso `ACTIVITY_PROVISIONAL_ADJUSTMENT_MIN_KCAL`.
    `None` sem atividade computada ou sem média histórica (ajuste 0, estado `no_data`)."""
    if prov is None or prov.total_kcal <= 0.0 or estado.activity_average_kcal is None:
        return None
    bruto = (prov.total_kcal - estado.activity_average_kcal) * ACTIVITY_ADJUSTMENT_COEFFICIENT
    ajuste = _clamp(bruto, ACTIVITY_PROVISIONAL_ADJUSTMENT_MIN_KCAL, ACTIVITY_ADJUSTMENT_MAX_KCAL)
    # No provisório só o TETO gera a flag; levar ao piso zero é a regra do dia incompleto, não limite da faixa.
    return ajuste, bruto > ACTIVITY_ADJUSTMENT_MAX_KCAL


def in_provisional_window(day: date, today: date) -> bool:
    """O dia (hoje ou até `ACTIVITY_PROVISIONAL_MAX_AGE_DAYS` atrás) ainda pode receber o ajuste provisório, se não
    estiver confirmado. Única regra de idade: `estimate_for_day` e o payload dos dias usam esta função."""
    return day <= today and (today - day).days <= ACTIVITY_PROVISIONAL_MAX_AGE_DAYS


def has_realized_training(has_completed_session: bool, counted_imported_activities: int = 0) -> bool:
    """Dia com treino REALIZADO (ADR 0059): sessão do app concluída OU ao menos uma atividade importada do Intervals que
    CONTA no dia pelo dono (`activity_energy.DayActivity.counted`: com kcal válida, sem duplicata certa nem exclusão do
    usuário; qualquer tipo, inclusive caminhada). Só decide se o previsto vale; não define dia de treino do ciclo."""
    return has_completed_session or counted_imported_activities > 0


def planned_training_applies(
    day: date, today: date, has_completed_session: bool, counted_imported_activities: int = 0
) -> bool:
    """O treino previsto (#385 L95a) só vale HOJE e enquanto não há treino realizado no dia (`has_realized_training`: sessão
    concluída ou atividade importada que conta); o realizado o substitui e, passado o dia, a meta volta à de descanso.
    Única regra: a meta (`daily_target.day_context_for`), o estimador e o diário a usam."""
    return day == today and not has_realized_training(has_completed_session, counted_imported_activities)


def planned_training_adjustment(
    estado: AdaptiveEnergyState, training_days: Iterable[date]
) -> tuple[Optional[float], bool]:
    """(ajuste, limitado) do treino previsto de hoje: (média de atividade dos dias de treino com atividade confirmada −
    média geral) × `ACTIVITY_ADJUSTMENT_COEFFICIENT`, as duas médias sobre a janela principal (o mesmo subconjunto de
    `activity_average_kcal`), na faixa [`ACTIVITY_PROVISIONAL_ADJUSTMENT_MIN_KCAL`, `ACTIVITY_ADJUSTMENT_MAX_KCAL`].
    `(None, False)` com menos de `PLANNED_TRAINING_MIN_CONFIRMED_DAYS` dias de treino confirmados (não sobe)."""
    treino = set(training_days)
    principal = [w for w in estado.window[-WINDOW_DAYS:] if w.active_kcal is not None]
    dias_treino = [w.active_kcal for w in principal if w.day in treino]
    media_treino, media_geral = _mean(dias_treino), _mean([w.active_kcal for w in principal])
    if len(dias_treino) < PLANNED_TRAINING_MIN_CONFIRMED_DAYS or media_treino is None or media_geral is None:
        return None, False
    bruto = (media_treino - media_geral) * ACTIVITY_ADJUSTMENT_COEFFICIENT
    return _clamp(bruto, ACTIVITY_PROVISIONAL_ADJUSTMENT_MIN_KCAL, ACTIVITY_ADJUSTMENT_MAX_KCAL), bruto > ACTIVITY_ADJUSTMENT_MAX_KCAL


def estimate_for_day(
    states: Sequence[AdaptiveEnergyState],
    day: date,
    today: date,
    provisional: Optional[Mapping[date, ProvisionalActivity]] = None,
    planned_training_days: Optional[Iterable[date]] = None,
) -> Optional[DayEnergyEstimate]:
    """Gasto estimado de `day` a partir dos estados do `replay` (um por dia, em ordem).

    - Dia PASSADO (`day < today`): o estado DAQUELE dia (a janela que terminava nele), com o ajuste pela atividade
      que valeu (confirmado). Se o dia não foi confirmado: 0 + `activity_pending`, salvo o provisório (abaixo). Sem
      estado para o dia: `None`.
    - Hoje e dia futuro: a BASE do estado mais recente até hoje, flag `day_in_progress`; ajuste 0 (`day_open`),
      exceto o provisório de hoje (abaixo).
    - Sem base (sem TMB): `None` (a meta já não é calculável sem TMB).
    - `provisional` (#364, por data; `None` = comportamento anterior, retrato sem campos novos): hoje e o dia anterior
      não confirmado (até `ACTIVITY_PROVISIONAL_MAX_AGE_DAYS`) usam o ajuste provisório (mesma fórmula, piso
      `ACTIVITY_PROVISIONAL_ADJUSTMENT_MIN_KCAL`, teto atual) contra a média dos dias CONFIRMADOS; sem atividade ou sem
      média, 0 (`no_data`); nesse caso o retrato ainda informa a atividade do dia (só exibição, fora do hash).
      Dia confirmado usa o ajuste confirmado (`ADJUSTMENT_STATE_CONFIRMED`).
    - `planned_training_days` (#385 L95a; só vem quando o plano aplica o treino previsto): SÓ para hoje, o ajuste do treino
      previsto (`planned_training_adjustment`) vale se maior que o ajuste já em uso (0 ou provisório; não soma com ele,
      estado `ADJUSTMENT_STATE_PLANNED`); histórico curto demais gera `FLAG_PLANNED_TRAINING_HISTORY_SHORT`.
    Nada disso toca o `replay`/calibração."""
    por_dia = {estado.day: estado for estado in states}
    aberto = day >= today
    if aberto:
        candidatos = [d for d in por_dia if d <= today]
        if not candidatos:
            return None
        estado = por_dia[max(candidatos)]
    else:
        estado = por_dia.get(day)
        if estado is None:
            return None
    if estado.base_kcal is None:
        return None
    retrato = estado.to_public_dict()
    retrato["state_date"] = estado.day.isoformat()
    flags = list(retrato["data_quality_flags"])
    nao_confirmado = aberto or FLAG_ACTIVITY_PENDING in flags
    prov = provisional.get(day) if provisional is not None else None
    elegivel = nao_confirmado and in_provisional_window(day, today)
    calculo = _provisional_adjustment(estado, prov) if elegivel else None
    if aberto:
        ajuste = 0.0
        if FLAG_DAY_IN_PROGRESS not in flags:
            flags.append(FLAG_DAY_IN_PROGRESS)
        flags = [f for f in flags if f != FLAG_ACTIVITY_PENDING]
        pendente = False
    else:
        ajuste = estado.activity_adjustment_kcal
        pendente = FLAG_ACTIVITY_PENDING in flags
    situacao: Optional[str] = None
    provisorio_kcal: Optional[float] = None
    if provisional is not None:
        situacao = ADJUSTMENT_STATE_NO_DATA if nao_confirmado else ADJUSTMENT_STATE_CONFIRMED
        if calculo is not None:
            ajuste, limitado = calculo
            situacao, provisorio_kcal, pendente = ADJUSTMENT_STATE_PROVISIONAL, prov.total_kcal, False
            flags = [f for f in flags if f != FLAG_ACTIVITY_PENDING]
            if limitado:
                flags.append(FLAG_ADJUSTMENT_CLAMPED)
        retrato["activity_adjustment_state"] = situacao
        retrato["provisional_activity_calories"] = None if provisorio_kcal is None else _round_kcal(provisorio_kcal)
        # Só exibição: a atividade do dia aparece também em `no_data` (ajuste 0); nada disto entra no hash (`to_dict`).
        mostrar = elegivel and prov is not None and prov.total_kcal > 0.0
        if mostrar and provisorio_kcal is None:
            retrato["provisional_activity_calories"] = _round_kcal(prov.total_kcal)
        retrato["provisional_imported_calories"] = _round_kcal(prov.imported_kcal) if mostrar else None
        retrato["provisional_app_only_calories"] = _round_kcal(prov.app_only_kcal) if mostrar else None
        retrato["provisional_app_only_sessions"] = prov.app_only_sessions if mostrar else None
        retrato["provisional_app_only_estimated_sessions"] = prov.app_only_estimated_sessions if mostrar else None
        if elegivel and prov is not None and prov.app_only_skipped_sessions > 0:
            flags.append(FLAG_APP_SESSION_WITHOUT_LOAD)
    # Treino previsto (#385 L95a; `planned_training_days` só vem quando `planned_training_applies`): parcela provisória
    # SÓ de hoje. Não soma com o provisório (#364): vale o MAIOR dos dois. Nunca entra no `replay` nem na calibração.
    previsto_kcal: Optional[float] = None
    historico_curto = False
    if planned_training_days is not None and day == today:
        calculo_previsto = planned_training_adjustment(estado, planned_training_days)
        if calculo_previsto[0] is None:
            historico_curto = True
            flags.append(FLAG_PLANNED_TRAINING_HISTORY_SHORT)
        elif calculo_previsto[0] > ajuste:
            previsto_kcal = calculo_previsto[0] - ajuste  # incremento real sobre o que já valia (0 ou o provisório)
            ajuste = calculo_previsto[0]
            situacao, provisorio_kcal = ADJUSTMENT_STATE_PLANNED, None
            retrato["activity_adjustment_state"] = situacao
            retrato["provisional_activity_calories"] = None
            if calculo_previsto[1]:
                flags.append(FLAG_ADJUSTMENT_CLAMPED)
        retrato["planned_training_adjustment"] = None if previsto_kcal is None else _round_kcal(ajuste)  # ajuste total que valeu
    retrato["data_quality_flags"] = list(dict.fromkeys(flags))
    estimativa = _estimate_from(
        day, estado.base_kcal, ajuste, estado.confidence, estado.adaptive_kcal is None, pendente, aberto, retrato,
        adjustment_state=situacao, provisional_kcal=provisorio_kcal,
    )
    if previsto_kcal is None and not historico_curto:
        return estimativa
    return replace(
        estimativa,
        planned_adjustment_kcal=None if previsto_kcal is None else _round_kcal(previsto_kcal),
        planned_history_short=historico_curto,
    )


def bootstrap_only_estimate(day: date, bmr_kcal: Any, history_unavailable: bool = False) -> Optional[DayEnergyEstimate]:
    """Estimativa inicial SEM histórico (plano adaptativo recém-publicado, prévia do rascunho, referências do
    check-in): TMB × fator sedentário (`BOOTSTRAP_ACTIVITY_FACTOR`), sem atividade nem ajuste, confiança 0. `None`
    sem TMB. `history_unavailable=True` marca que a leitura do histórico falhou (flag `history_unavailable`)."""
    tmb = positive_number(bmr_kcal)
    if tmb is None:
        return None
    retrato: dict[str, Any] = {
        "bmr": _round_kcal(tmb),
        "bootstrap_tdee": _round_kcal(tmb * BOOTSTRAP_ACTIVITY_FACTOR),
        "observed_tdee": None,
        "adaptive_tdee": None,
        "valid_days": 0,
        "window_days": 0,
        "last_update_date": None,
        "algorithm_version": ALGORITHM_VERSION,
        "data_quality_flags": [FLAG_ADAPTIVE_UNAVAILABLE, *([FLAG_HISTORY_UNAVAILABLE] if history_unavailable else [])],
        "suspension_reasons": [],
        # v3: sem histórico não há janela nem qualidade (campos aditivos, nulos/vazios).
        "window_selection_reason": None,
        "intake_coverage": None,
        "quality_components": {},
        "quality_reasons": [],
        "quality_inputs": {},
        "weight_slope_se_kg_per_day": None,
        "max_weighin_gap_days": None,
        "observed_uncertainty_kcal": None,
        "composition_sensitivity": None,
        "observed_terms": None,
        "estimate_age_days": None,
        "mix_weight": 0.0,
        "plan_events": [],
        "event_steps_kg": [],
    }
    return _estimate_from(
        day, tmb * BOOTSTRAP_ACTIVITY_FACTOR, 0.0, 0.0, True, False, False, retrato, history_unavailable=history_unavailable
    )
