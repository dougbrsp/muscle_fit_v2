"""Sugestão de carga/reps para UM par exercício × equipamento, fora da geração
de ficha (M76, Lote 1a — C1, C2, C3).

Antes deste módulo existiam três motores de prescrição. O legado
(`progression_service.suggest_load_and_reps`, +5% sem passo, faixa derivada da
própria sessão — e por isso nunca subia carga) alimentava quatro telas:
`GET /exercises/suggested-progression` (troca de equipamento no Modo Treino,
treino livre, exercício extra em `/planos-treino`), o card "Sugestão para a
próxima sessão" de `/dashboard/progressao`, o drill-down de músculos e o
congelamento de linhas acrescentadas à mão na ficha. Todas passam a ler daqui,
e daqui só sai o que o motor v2 decide (`generation/deterministic_prescription.prescribe_pairs`
→ `domain/progression_engine.prescribe`), com a mesma segurança do par e o
mesmo contrato de recuperação PROJETADO da geração de ficha.

O que este módulo NÃO faz (regra do M76: consumidor não recalcula):

- não decide carga, reps, RPE, incremento nem teto — tudo vem da decisão;
- não tira média de RPE nem olha aquecimento;
- a ÚNICA leitura própria é a da última execução, para o que a tela mostra
  como "última vez" (`last_*`) e para a carga de partida de uma trilha que o
  avaliador ainda não calibrou — e mesmo essa usa a regra de calibração do
  motor (`progression_engine.session_working_load`: mínimo das séries de
  trabalho, seção 5.10).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, Mapping, Optional, Sequence

from .equipment_context import context_gym_id
from .form_practice import FORM_PRACTICE_COLUMN, counts_for_progression
from .progression_reset import PROGRESSION_RESET_COLUMN
from .progression_engine import (
    ADD_SET,
    APPLY_TECHNIQUE,
    CALIBRATION_CODE_START_OTHER_GYM,
    latest_in_gym_context,
    DECREASE_LOAD,
    EQUIPMENT_CEILING_LIMITED,
    EQUIPMENT_CEILING_REACHED,
    EQUIPMENT_CEILING_START_LIMITED,
    EQUIPMENT_LOAD_CEILING_LIMITED_NOTE,
    EQUIPMENT_LOAD_CEILING_NOTE,
    EQUIPMENT_LOAD_CEILING_START_NOTE,
    EVIDENCE_CONTEXT_CALIBRATION,
    EVIDENCE_EQUIPMENT_LOAD_CEILING,
    EVIDENCE_TRANSITION_DEFERRED,
    INCREASE_LOAD,
    LOAD_NOT_APPLICABLE,
    NO_DIRECT_WORK_NO_LOAD_REASON,
    NO_DIRECT_WORK_REASON,
    SET_REP_RANGE_10_12,
    SKIP,
    cap_load_to_ceiling,
    ceiling_reference,
    ReadinessContract,
    classify_sets,
    resolve_track,
    session_working_load,
)
from .session_loads import load_step
from .set_measures import SetMeasure, is_rep_based, normalize_measure
from .progression_evaluator import goal_tracks
from .technique_accounting import format_reps_range
from .training_history import SetRecord

# Rótulo do motor gravado no snapshot de linha acrescentada à mão na ficha
# (congelamento fora dos Modos A/B). O contrato do snapshot não muda.
PAIR_SUGGESTION_ENGINE_VERSION = "pair-suggestion-v2"
#: Janela de logs (series mais recentes) que os chamadores leem para a sugestao.
SUGGESTION_LOG_LIMIT = 300

LOAD_SOURCE_ENGINE = "engine"  # carga da trilha (ou da decisão do motor)
LOAD_SOURCE_LAST_EXECUTION = "last_execution"  # trilha sem carga: calibração pela execução
NO_HISTORY_NOTE = "Sem histórico registrado"
NO_HISTORY_ON_EQUIPMENT_NOTE = "Sem histórico neste equipamento"
# #706: par já executado, mas a decisão não traz carga (máximo de reps, tempo, sem carga aplicável).
NO_SUGGESTED_LOAD_NOTE = "Sem carga sugerida: siga o alvo da série e o RPE-alvo."
SERIES_TARGET_NOTE = "Siga o alvo da série e o RPE-alvo."  # #754: linha fora de `reps` com carga
# Objetivo de força: a carga vem da faixa de %1RM, não do passo nem do critério da progressão dupla.
STRENGTH_E1RM_NOTE = "Carga calculada por percentual do 1RM estimado."
# #188: máquina sem execução nesta academia - carga de PARTIDA do mesmo
# aparelho em outra academia (`progression_engine.resolve_track`).
LOAD_SOURCE_OTHER_GYM_START = "other_gym_start"
# #422 (decisão do usuário, 04/12): linha prescrita por TEMPO repete a carga da
# última série de trabalho por tempo no mesmo aparelho; tempo não tem progressão.
LOAD_SOURCE_KEEP_TIMED = "keep_timed"
CONTEXT_CALIBRATION_NOTE = (
    "Calibrando a máquina nesta academia: mantenha a última carga executada aqui; "
    "a progressão volta ao fim da calibração."
)
OTHER_GYM_START_NOTE = (
    "Primeira vez nesta máquina nesta academia: carga de partida = a última usada no mesmo aparelho "
    "em outra academia (calibração)."
)

# Mesmos códigos de `progression` que a UI já desenha como seta.
PROGRESSION_INCREASED = "increased"
PROGRESSION_DECREASED = "decreased"
PROGRESSION_SAME = "same"
_TREND_BY_PROGRESSION = {PROGRESSION_INCREASED: "up", PROGRESSION_DECREASED: "down", PROGRESSION_SAME: "same"}


@dataclass(frozen=True)
class PairQuery:
    """Pedido de sugestão. `equipment_id` é o `equipment.id` CANÔNICO (não o
    `gym_equipment.id`); ausente = usa a trilha mais recente do exercício."""

    exercise_id: int
    equipment_id: Optional[int] = None
    muscle_group_id: Optional[int] = None
    rpe_target: Optional[str] = None  # alvo de RPE da linha/ficha (intenção; o motor corta)
    sets_count: Optional[int] = None
    # M97 F1: objetivo da linha (VALOR do dono `training_goal`; None = default).
    # A trilha e a fase lidas são SÓ as desse objetivo.
    training_goal: Optional[str] = None
    # #188: academia da maquina, JA resolvida pelo dono
    # `equipment_context.context_gym_id` (None = peso livre ou sem academia).
    gym_context: Optional[int] = None
    # #422: medida prescrita da linha (`workout_plan_exercises.measure`; None = reps).
    measure: Optional[str] = None

    @property
    def key(self) -> tuple[int, Optional[int]]:
        return (int(self.exercise_id), None if self.equipment_id is None else int(self.equipment_id))


@dataclass(frozen=True)
class LastExecution:
    """Última execução do exercício (só séries de TRABALHO contam)."""

    local_date: Any
    equipment_id: Optional[int]
    last_load_kg: Optional[float]  # última série de trabalho
    last_reps: Optional[int]
    working_load_kg: Optional[float]  # mínimo das séries de trabalho (calibração, seção 5.10)
    # #188: máquina sem execução na academia pedida; esta é a de OUTRA academia
    from_other_gym: bool = False


@dataclass(frozen=True)
class PairSuggestion:
    exercise_id: int
    equipment_id: Optional[int]
    decision: Mapping[str, Any]
    suggested_load_kg: Optional[float]
    load_source: Optional[str]
    load_increment_kg: float
    last_execution: Optional[LastExecution] = None
    track_load_status: Optional[str] = None
    # Teto de carga do par marcado pelo usuario (migracao 110; None = sem teto).
    max_load_kg: Optional[float] = None
    # #706: a trilha do par já teve execução (a ficha não lê `last_execution`).
    track_executed: bool = False

    @property
    def reps_target(self) -> Optional[str]:
        low, high = self.decision.get("suggested_reps_min"), self.decision.get("suggested_reps_max")
        if low is None or high is None:
            return None
        return format_reps_range(low, high)

    @property
    def rpe_target(self) -> Optional[str]:
        target = self.decision.get("effective_rpe_target")
        return None if target is None else str(target)

    @property
    def strength_load(self) -> Optional[dict[str, Any]]:
        """Faixa de carga de forca por %1RM da decisao (evidencia do motor
        `progression_engine.EVIDENCE_STRENGTH_E1RM_LOAD`); None fora dela."""
        from .progression_engine import EVIDENCE_STRENGTH_E1RM_LOAD

        value = (self.decision.get("evidence") or {}).get(EVIDENCE_STRENGTH_E1RM_LOAD)
        return dict(value) if value else None

    @property
    def progression(self) -> Optional[str]:
        """Seta da UI: carga sugerida contra a última carga de trabalho."""
        last = self.last_execution.last_load_kg if self.last_execution else None
        if self.suggested_load_kg is None or last is None:
            return None
        if self.suggested_load_kg > last:
            return PROGRESSION_INCREASED
        if self.suggested_load_kg < last:
            return PROGRESSION_DECREASED
        return PROGRESSION_SAME

    @property
    def trend(self) -> str:
        return _TREND_BY_PROGRESSION.get(self.progression or "", "unknown")

    @property
    def calibrating(self) -> bool:
        # #188: maquina calibrando o contexto ou partindo da carga de outra academia: ha codigo
        return self.calibration_code is not None

    @property
    def calibration_code(self) -> Optional[str]:
        # codigo do motor (`progression_engine.CALIBRATION_CODE_*`), que `to_dict` leva so na evidencia;
        # sem ele, o da partida pelo `load_source` (derivado de `track.start_from_other_gym` ou, sem carga
        # do motor, de `last_execution_from_logs` - ambos pela regra unica `latest_in_gym_context`)
        code = (self.decision.get("evidence") or {}).get(EVIDENCE_CONTEXT_CALIBRATION)
        if code is None and self.load_source == LOAD_SOURCE_OTHER_GYM_START:
            return CALIBRATION_CODE_START_OTHER_GYM
        return code


# ---------------------------------------------------------------------------
# Funções puras
# ---------------------------------------------------------------------------


def _int_or_none(value: Any) -> Optional[int]:
    try:
        return None if value is None else int(value)
    except (TypeError, ValueError):
        return None


def _set_record(raw: Mapping[str, Any]) -> SetRecord:
    weight = raw.get("weight_kg")
    rpe = raw.get("rpe")
    return SetRecord(
        set_number=int(raw.get("set_number") or 0),
        set_type=raw.get("set_type") or "working",
        reps=_int_or_none(raw.get("reps")),
        weight_kg=None if weight is None else Decimal(str(weight)),
        rpe=None if rpe is None else Decimal(str(rpe)),
        technique_code=raw.get("technique_code"),
        anchor_set_number=_int_or_none(raw.get("anchor_set_number")),
        # Lote T3: medida da serie (ausente = reps).
        measure=normalize_measure(raw.get("measure")),
        duration_seconds=_int_or_none(raw.get("duration_seconds")),
    )


def last_execution_from_logs(
    logs: Sequence[Mapping[str, Any]],
    exercise_id: int,
    equipment_id: Optional[int] = None,
    gym_context: Optional[int] = None,
    measure: Optional[SetMeasure] = None,
) -> Optional[LastExecution]:
    """Última execução do exercício em `services.list_exercise_logs` (já em
    ordem do mais recente para o mais antigo, `mapping_id` já canônico).

    Com equipamento (resolvido: o pedido ou, na falta, o derivado da última
    execução com trilha ou da trilha mais recente, ver `suggest_for_pairs`),
    só vale a última NO equipamento (`equipment_catalog_id`); sem nenhuma nele, `None`: a carga de outro
    equipamento nunca é carga de partida (decisão de 15/11/2026, #137 B).
    Sem equipamento, a última do exercício. Ocorrência sem série de trabalho com
    carga (só aquecimento, só técnica) é pulada: aquecimento não conta e
    aplicação de técnica nunca vira carga base (bug G2).

    `measure` (#422): só séries dessa medida exata contam; ausente = só as de
    repetições (`is_rep_based`). Tempo e reps nunca são base um do outro."""
    candidates = []
    for entry in logs or ():
        if _int_or_none(entry.get("mapping_id")) != int(exercise_id):
            continue
        # #196 (ADR 0017): aprimoramento de tecnica nunca e referencia de carga;
        # #421: nem execucao anterior ao reinicio da progressao.
        if not counts_for_progression(entry.get(FORM_PRACTICE_COLUMN), entry.get(PROGRESSION_RESET_COLUMN)):
            continue
        records = [_set_record(item) for item in (entry.get("sets") or []) if item]
        # Lote T3 (medidas de serie): serie por tempo/maximo de reps nao e carga
        # base (`set_measures.is_rep_based`), como a aplicacao de tecnica.
        working = [
            item
            for item in classify_sets(records).working
            if item.weight_kg is not None
            and (measure is None or item.weight_kg > 0)  # #422: tempo com 0 kg nao e carga
            and (is_rep_based(item.measure) if measure is None else item.measure == measure)
        ]
        if not working:
            continue
        candidates.append((entry, working))
    if not candidates:
        return None
    if equipment_id is not None:
        candidates = [
            item for item in candidates if _int_or_none(item[0].get("equipment_catalog_id")) == int(equipment_id)
        ]
        if not candidates:
            return None
    # #188: maquina (`gym_context`) - regra unica do dono (`latest_in_gym_context`,
    # itens do mais antigo ao mais recente: os logs chegam do mais recente).
    chosen, from_other_gym = latest_in_gym_context(candidates[::-1], gym_context, lambda item: _log_gym_context(item[0]))
    if chosen is None:
        return None
    entry, working = chosen
    last = working[-1]
    minimum = session_working_load(working)
    return LastExecution(
        local_date=entry.get("local_date"),
        equipment_id=_int_or_none(entry.get("equipment_catalog_id")),
        last_load_kg=float(last.weight_kg) if last.weight_kg is not None else None,
        last_reps=last.reps,
        working_load_kg=float(minimum) if minimum is not None else None,
        from_other_gym=from_other_gym,
    )


def _log_gym_context(entry: Mapping[str, Any]) -> Optional[int]:
    # academia do contexto de maquina da execucao (vinculo do equipamento, dono `equipment_context`)
    return context_gym_id(entry.get("equipment_type_code"), entry.get("equipment_gym_id"))


def progression_note(suggestion: PairSuggestion) -> str:
    """Texto curto da decisão para a tela (com acentos). O motor grava
    `reason` técnico; este é o rótulo para o usuário, a partir dos MESMOS
    rótulos do "Ajuste de hoje" (`exercise_briefing.DECISION_LABELS`)."""
    from .exercise_briefing import DECISION_LABELS

    decision = suggestion.decision
    code = decision.get("decision")
    evidence = decision.get("evidence") or {}
    reps = suggestion.reps_target
    load = suggestion.suggested_load_kg or None  # #709: 0 kg (tempo, peso corporal) não é carga no texto
    # #706: antes do "sem histórico" - num dia sem trabalho direto não se manda começar o exercício.
    if code == SKIP:
        return NO_DIRECT_WORK_REASON if load is not None else NO_DIRECT_WORK_NO_LOAD_REASON
    if suggestion.last_execution is None and load is None and not suggestion.track_executed:
        if suggestion.equipment_id is not None and suggestion.track_load_status is None:
            # sem trilha do par: de fato sem histórico NESTE equipamento
            return f"{NO_HISTORY_ON_EQUIPMENT_NOTE} — comece conservador dentro da faixa {reps or 'prescrita'}."
        return f"{NO_HISTORY_NOTE} — comece conservador dentro da faixa {reps or 'prescrita'}."
    if (
        (suggestion.track_executed or suggestion.last_execution is not None)
        and load is None
        and (code not in (ADD_SET, APPLY_TECHNIQUE, SET_REP_RANGE_10_12) or suggestion.calibrating)
    ):
        return NO_SUGGESTED_LOAD_NOTE
    partes: list[str] = []
    teto = evidence.get(EVIDENCE_EQUIPMENT_LOAD_CEILING)
    if teto == EQUIPMENT_CEILING_START_LIMITED:
        # #706: a partida de outra academia foi cortada; "carga de partida = a última usada" seria falso.
        partes.append(EQUIPMENT_LOAD_CEILING_START_NOTE)
    # A carga %1RM ignora a dose reduzida ("manter a carga" seria falso); só o teto a corta.
    elif suggestion.strength_load and code not in (ADD_SET, APPLY_TECHNIQUE, SET_REP_RANGE_10_12):
        if teto == EQUIPMENT_CEILING_REACHED and code != DECREASE_LOAD:
            partes.append(EQUIPMENT_LOAD_CEILING_NOTE)
        elif teto == EQUIPMENT_CEILING_LIMITED:
            partes.append(EQUIPMENT_LOAD_CEILING_LIMITED_NOTE)
        else:
            partes.append(STRENGTH_E1RM_NOTE)
    elif evidence.get(EVIDENCE_TRANSITION_DEFERRED):
        partes.append("Dose reduzida pela recuperação: manter a carga e adiar a progressão.")
    elif suggestion.calibration_code == CALIBRATION_CODE_START_OTHER_GYM:
        partes.append(OTHER_GYM_START_NOTE)
    elif suggestion.calibrating:
        partes.append(CONTEXT_CALIBRATION_NOTE)
    elif evidence.get(EVIDENCE_EQUIPMENT_LOAD_CEILING) == EQUIPMENT_CEILING_REACHED and code != DECREASE_LOAD:
        partes.append(EQUIPMENT_LOAD_CEILING_NOTE)
    elif evidence.get(EVIDENCE_EQUIPMENT_LOAD_CEILING) == EQUIPMENT_CEILING_LIMITED and code == INCREASE_LOAD:
        partes.append(EQUIPMENT_LOAD_CEILING_LIMITED_NOTE)
    elif code in (ADD_SET, APPLY_TECHNIQUE, SET_REP_RANGE_10_12):
        partes.append(f"{DECISION_LABELS[code]}.")
    elif code == INCREASE_LOAD and evidence.get("load_increment_kg") is not None:
        partes.append(f"Aumentar carga: +{_kg(evidence['load_increment_kg'])} kg (passo do equipamento).")
    elif code == DECREASE_LOAD and evidence.get("load_increment_kg") is not None:
        partes.append(
            f"Reduzir carga: −{_kg(abs(float(evidence['load_increment_kg'])))} kg "
            "(duas sessões abaixo do piso de repetições)."
        )
    else:
        partes.append("Manter carga e faixa de repetições até cumprir o critério de progressão.")
    if suggestion.load_source == LOAD_SOURCE_LAST_EXECUTION:
        partes.append("Carga de partida = a da última execução (calibração).")
    return " ".join(partes)


def load_for_measure(suggestion: Any, measure: Any) -> Optional[float]:
    """#422: carga da sugestão que vale para a medida. Por TEMPO, só a da última
    série por tempo (`LOAD_SOURCE_KEEP_TIMED`), nunca a do motor de repetições."""
    if normalize_measure(measure) == SetMeasure.DURATION and suggestion.load_source != LOAD_SOURCE_KEEP_TIMED:
        return None
    return suggestion.suggested_load_kg


def non_rep_note(decision_code: Any, load_kg: Any) -> Optional[str]:
    """#754: nota de linha fora de `reps`; None = SKIP, vale a nota da própria decisão."""
    if decision_code == SKIP:
        return None
    return SERIES_TARGET_NOTE if load_kg else NO_SUGGESTED_LOAD_NOTE


def non_rep_pair_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """#754: resposta de `suggested-progression` para um exercício fora de
    `reps`: sem alvo de repetições, carga mantida. Aplicar DEPOIS do overlay de
    deload (que regrava o alvo); em deload a nota é a do deload."""
    out = {**payload, "reps_target": "", "suggested_reps": None}
    if out.get("deload"):
        out["deload"] = {**out["deload"], "reps_target": None}
        return out
    note = non_rep_note(out.get("decision"), out.get("suggested_load_kg"))
    if note is not None:
        out["progression_note"] = note
    return out


def sheet_progression_note(prescription: Any, equipment_id: Optional[int], measure: Any = None) -> str:
    """#706: `progression_note` da FICHA (rascunho e congelamento), a partir da
    `PairPrescription` da geração. O `reason` técnico fica só no snapshot."""
    decision = prescription.decision.to_dict()
    # A faixa do motor é a do grupo; a linha mostra a do Modelo (ou é por tempo). A ficha não cita número.
    decision = {**decision, "suggested_reps_min": None, "suggested_reps_max": None}
    # #754: fora de `reps` não há técnica, faixa nem progressão de carga a citar, com ou sem histórico; SKIP segue.
    note = None if is_rep_based(measure) else non_rep_note(decision.get("decision"), prescription.suggested_load_kg)
    if note is not None:
        return note
    return progression_note(
        PairSuggestion(
            exercise_id=0,  # a nota não depende do exercício
            equipment_id=equipment_id,
            decision=decision,
            suggested_load_kg=prescription.suggested_load_kg,
            load_source=None,
            load_increment_kg=0.0,
            track_executed=prescription.track_executed,
        )
    )


def _kg(value: Any) -> str:
    number = float(value)
    return str(int(number)) if number == int(number) else f"{number:.2f}".rstrip("0").rstrip(".").replace(".", ",")


# ---------------------------------------------------------------------------
# Acesso a dados (somente SELECT) + motor
# ---------------------------------------------------------------------------


def current_readiness(user_id: int) -> dict[int, ReadinessContract]:
    """Contrato de recuperação por grupo para AGORA, pela mesma função da
    geração de ficha (`freeze_mode_b.projected_readiness`, alvo = agora)."""
    from ..generation.freeze_mode_b import projected_readiness

    return projected_readiness(int(user_id), None, None)


def _has_pair_track(
    tracks: Mapping[tuple, Any], exercise_id: int, equipment_id: Optional[int], training_goal: Optional[str] = None
) -> bool:
    """Ha trilha do par (em qualquer contexto de fadiga e academia) entre
    `tracks` (ja as do objetivo pedido)? Resolve pelo dono (`resolve_track`)."""
    return resolve_track(tracks, exercise_id, equipment_id, None, training_goal)[0] is not None


def _latest_track_equipment(
    tracks: Mapping[tuple, Any], exercise_id: int, training_goal: Optional[str] = None
) -> Optional[int]:
    """Equipamento da trilha executada mais recentemente para o exercício
    (entre `tracks`, ja as do objetivo pedido): a trilha de cada equipamento
    vem do dono (`resolve_track`); aqui so se escolhe a mais recente."""
    candidates = (
        resolve_track(tracks, exercise_id, equipment, None, training_goal)[0]
        for equipment in {track.equipment_id for track in tracks.values()}
    )
    found = [track for track in candidates if track is not None]
    if not found:
        return None
    found.sort(key=lambda track: (track.last_executed_at or datetime.min, track.id or 0))
    return int(found[-1].equipment_id)


def suggest_for_pairs(
    conn: Any,
    user_id: int,
    queries: Sequence[PairQuery],
    *,
    readiness: Optional[Mapping[int, ReadinessContract]] = None,
    logs: Optional[Sequence[Mapping[str, Any]]] = None,
    now: Optional[datetime] = None,
) -> dict[tuple[int, Optional[int]], PairSuggestion]:
    """Uma sugestão por pedido (chave = `PairQuery.key` como veio), em número
    fixo de queries (o motor lê em lote).

    Equipamento RESOLVIDO: o pedido ou, sem pedido, o da última execução (se
    houver trilha nele) ou o da trilha executada mais recentemente; a "última
    execução" e a carga de partida do par só vêm de execuções NESSE
    equipamento (nunca de outro), mesmo no caminho sem equipamento pedido.

    `readiness` ausente = contrato PROJETADO para agora (nunca READY fixo);
    `logs` = `services.list_exercise_logs` do usuário, para a última execução."""
    from .. import progression_state as ps
    from ..generation.deterministic_prescription import PairRequest, prescribe_pairs

    queries = list(queries)
    if not queries:
        return {}
    if readiness is None:
        readiness = current_readiness(user_id)

    all_tracks = ps.load_tracks(conn, int(user_id))

    resolved: list[tuple[PairQuery, Optional[int]]] = []
    for query in queries:
        # M97 F1: so as trilhas do objetivo do pedido
        tracks = goal_tracks(all_tracks, query.training_goal)
        equipment_id = query.equipment_id
        if equipment_id is None:
            # Sem equipamento pedido: o da ULTIMA execucao (a "ultima vez" que a
            # tela mostra), se houver trilha nele; senao a trilha executada mais
            # recentemente.
            executed = last_execution_from_logs(logs or (), int(query.exercise_id)) if logs else None
            if executed is not None and _has_pair_track(
                tracks, int(query.exercise_id), executed.equipment_id, query.training_goal
            ):
                equipment_id = executed.equipment_id
            else:
                equipment_id = _latest_track_equipment(tracks, int(query.exercise_id), query.training_goal)
        resolved.append((query, equipment_id))

    requests = [
        PairRequest(
            exercise_id=int(query.exercise_id),
            equipment_id=equipment_id,
            muscle_group_id=query.muscle_group_id,
            model_sets_count=query.sets_count,
            model_rpe_target=query.rpe_target,
            training_goal=query.training_goal,
            # #188: so com o equipamento PEDIDO (o vinculo e dele); o derivado do historico fica sem academia
            gym_context=query.gym_context if query.equipment_id is not None else None,
        )
        for query, equipment_id in resolved
    ]
    prescriptions = prescribe_pairs(conn, int(user_id), requests, readiness=readiness, now=now)
    steps = ps.load_equipment_steps(conn, [equipment for _, equipment in resolved if equipment is not None])
    ceilings = ps.load_user_load_ceilings(conn, int(user_id))

    result: dict[tuple[int, Optional[int]], PairSuggestion] = {}
    for (query, equipment_id), request in zip(resolved, requests):
        prescription = prescriptions.get(request.key)
        if prescription is None:
            continue
        decision = prescription.decision.to_dict()
        # Sem posicao planejada: a trilha do par executada mais recentemente
        # (qualquer contexto de fadiga) - a mesma que `prescribe_pairs` usou.
        track = (
            resolve_track(
                all_tracks, int(query.exercise_id), equipment_id, None, query.training_goal, request.gym_context
            )[0]
            if equipment_id is not None
            else None
        )
        last = (
            last_execution_from_logs(logs or (), int(query.exercise_id), equipment_id, request.gym_context)
            if logs is not None
            else None
        )
        load = decision.get("suggested_load_kg")
        step = steps.get(int(equipment_id)) if equipment_id is not None else None
        ceiling = ceilings.get((int(query.exercise_id), int(equipment_id))) if equipment_id is not None else None
        source = None
        if load is not None:
            # carga do MOTOR: ja cortada pelo teto no dono (`_clamp_to_equipment_ceiling`)
            source = (
                LOAD_SOURCE_OTHER_GYM_START if track is not None and track.start_from_other_gym else LOAD_SOURCE_ENGINE
            )
        elif (
            (track is None or track.load_status != LOAD_NOT_APPLICABLE)
            and last is not None
            and last.working_load_kg is not None
        ):
            # Trilha que o avaliador ainda nao calibrou: a calibracao do motor
            # (secao 5.10) adota o minimo das series de trabalho executadas.
            load = _executed_load_within_ceiling(last.working_load_kg, ceiling, last.from_other_gym)
            source = LOAD_SOURCE_OTHER_GYM_START if last.from_other_gym else LOAD_SOURCE_LAST_EXECUTION
        timed = (
            last_execution_from_logs(
                logs, int(query.exercise_id), equipment_id, request.gym_context, measure=SetMeasure.DURATION
            )
            if logs is not None and equipment_id is not None and normalize_measure(query.measure) == SetMeasure.DURATION
            else None
        )
        if timed is not None:
            # #422: linha por TEMPO repete a ultima carga por tempo do aparelho (sem progressao); sem
            # historico por tempo, fica o que ja havia
            load = _executed_load_within_ceiling(timed.last_load_kg, ceiling, timed.from_other_gym)
            source = LOAD_SOURCE_KEEP_TIMED
        result[query.key] = PairSuggestion(
            exercise_id=int(query.exercise_id),
            equipment_id=equipment_id,
            decision=decision,
            suggested_load_kg=load,
            load_source=source,
            load_increment_kg=float(load_step(step)),
            last_execution=last,
            track_load_status=track.load_status if track is not None else None,
            max_load_kg=float(ceiling) if ceiling is not None else None,
            # #706: executado só por tempo/máximo de reps não é "sem histórico" (como na ficha).
            track_executed=track is not None and track.last_executed_at is not None,
        )
    return result


def _executed_load_within_ceiling(load: float, ceiling: Any, from_other_gym: bool) -> float:
    # o teto so limita aumento (a carga e a ultima executada, nunca ha reducao por causa do
    # teto); a partida de OUTRA academia nao foi executada neste aparelho: corta no teto (17/11)
    if ceiling is None:
        return load
    current = ceiling_reference(Decimal(str(load)), from_other_gym=from_other_gym)
    return float(cap_load_to_ceiling(Decimal(str(load)), ceiling, current=current))


def suggest_for_pair(
    conn: Any,
    user_id: int,
    exercise_id: int,
    equipment_id: Optional[int] = None,
    *,
    readiness: Optional[Mapping[int, ReadinessContract]] = None,
    logs: Optional[Sequence[Mapping[str, Any]]] = None,
    rpe_target: Optional[str] = None,
    now: Optional[datetime] = None,
    training_goal: Optional[str] = None,
    gym_context: Optional[int] = None,
    measure: Optional[str] = None,
) -> Optional[PairSuggestion]:
    """Atalho de `suggest_for_pairs` para um par só. `training_goal` (VALOR do
    dono `training_goal`; None = default) escolhe a trilha, a fase e a escada
    do objetivo (M97, a mesma `PairQuery.training_goal` da geração de ficha)."""
    query = PairQuery(
        exercise_id=int(exercise_id),
        equipment_id=equipment_id,
        rpe_target=rpe_target,
        training_goal=training_goal,
        gym_context=gym_context,
        measure=measure,
    )
    return suggest_for_pairs(conn, user_id, [query], readiness=readiness, logs=logs, now=now).get(query.key)


def legacy_indicators(suggestion: Optional[PairSuggestion]) -> dict[str, Any]:
    """Os 4 indicadores que a ficha já exibia (`progression`,
    `progression_note`, `suggested_load_kg`, `suggested_reps`), agora vindos
    da decisão do motor v2."""
    if suggestion is None:
        return {"progression": None, "progression_note": None, "suggested_load_kg": None, "suggested_reps": None}
    return {
        "progression": suggestion.progression,
        "progression_note": progression_note(suggestion),
        "suggested_load_kg": suggestion.suggested_load_kg,
        "suggested_reps": suggestion.decision.get("suggested_reps_max"),
    }
