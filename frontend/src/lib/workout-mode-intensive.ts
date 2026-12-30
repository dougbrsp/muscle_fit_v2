// Modo Intensivo para técnicas avançadas: FST-7 e GVT (bloco de séries
// inteiras), drop set e rest-pause (etapas ligadas à última série) e a família
// "além da falha".
//
// Módulo PURO (sem React, `window`, `fetch` ou relógio próprio): perfil da
// técnica, máquinas de estado (bloco e etapas) e reconciliação com o servidor.
// A tela (`PlanExecutionScreen` + componentes `Intensive*`) só despacha
// eventos, desenha o estado e envia o que os seletores de envio apontam.
//
// Regra "Motores: fonte única da verdade" (`docs/motores/FONTES_DA_VERDADE.md`):
// - nenhum número de regra mora aqui. O RPE-alvo vem pronto do backend
//   (`advanced_technique_parameters.target_rpe`, dono
//   `training_safety.protocol_target_rpe`); ausente (snapshot antigo) = null.
//   O nº de séries vem da prescrição do item (ou `default_sets_count` do
//   catálogo), o descanso do `rest_seconds` do item, a pausa da técnica de
//   `pause_seconds` (ou da ficha) e as reps iniciais do registro de
//   `target_reps` do protocolo, senão de `SET_LOGGER_FALLBACK_REPS` (espelho).
// - `INTENSIVE_MODE_TECHNIQUES` é só o recorte de entrega (quais técnicas já
//   têm tela): não decide carga, esforço nem volume.
//
// Fluxo (#366), igual para o bloco e as etapas:
// - a série/etapa é REGISTRADA ao terminar ("Iniciar descanso" / "Concluir
//   etapa"), com os valores iniciais (reps e RPE acima, carga planejada), e
//   entra na fila de envio (POST idempotente pela `client_key`);
// - no descanso/pausa as reps, o RPE e a carga daquele registro são editáveis;
//   cada edição sobe a `revision` do registro e fica "não enviada" até o
//   `EDIT_SENT` (ou o `SAVE_OK`) da mesma revisão;
// - o fim do descanso/pausa avança UMA vez para a próxima série/etapa (o tempo
//   é derivado de instantes, não de contador). Sem pausa, a etapa avança ao
//   confirmar o registro.
//
// Etapas guiadas (#701: rest-pause e família além da falha; o drop set segue o
// fluxo acima): a pausa vencida ESPERA o toque e o registro nasce com as reps,
// o RPE e a carga lançados na execução (nada de reps iniciais).

import {
  getAdvancedTechniqueApplicationNoun,
  getAdvancedTechniqueCatalog,
  getAdvancedTechniqueSetType,
  getAdvancedTechniqueStretchGuidance,
  getAdvancedTechniqueStretchMessage,
  type AdvancedTechniqueCatalogItem,
} from './advanced-techniques';
import motorConstants from './motor-constants.generated.json';
import { SET_LOGGER_FALLBACK_REPS } from './prescription-defaults';
import { isTechniqueApplicationSetType, isWorkingSetType } from './set-types';
import type { LoadConvention } from './equipment-exercises-types';
import { fromKg, loadStepperStep, toKg, type WeightUnit } from './weight-units';
import {
  isLoadAdjustSource,
  mirrorQuickLoadAdjust,
  QUICK_ADJUST_ACTIONS,
  quickAdjustFactor,
  type LoadAdjustSource,
  type QuickAdjustAction,
} from './workout-mode-load-suggestions';

// ---------------------------------------------------------------------------
// Perfil da técnica
// ---------------------------------------------------------------------------

/** Família do bloco: séries inteiras (FST-7, GVT), aplicações ligadas a uma âncora (drop, rest-pause) ou reps além da falha. */
export type IntensiveStageKind = 'working_block' | 'application' | 'beyond_failure';

/** Intervalo entre as séries/etapas do bloco. */
export type IntensiveRestBetween =
  | { kind: 'item_rest'; seconds: number }
  | { kind: 'technique_pause'; seconds: number }
  | { kind: 'none' };

export type IntensiveProfile = {
  techniqueCode: string;
  techniqueName: string;
  stageKind: IntensiveStageKind;
  /** Séries do bloco: as do item da prescrição; sem elas, `default_sets_count`. */
  totalSets: number;
  restBetween: IntensiveRestBetween;
  /** Carga constante no bloco (só muda por ajuste de fadiga/manual). */
  loadConstant: boolean;
  /** Ajuste rápido de carga por fadiga disponível. */
  allowsFatigueDrop: boolean;
  /** Orientação de alongamento cadastrada para a pausa; null = não mostrar. */
  stretchGuidance: string | null;
  /** RPE-alvo do protocolo, pronto do backend; null = snapshot sem o campo. */
  targetRpe: number | null;
  /** Reps iniciais do registro: `target_reps` do protocolo, senão `SET_LOGGER_FALLBACK_REPS` do espelho. */
  initialReps: number;
  /** Alvo de reps do item ("8-12"), mostrado separado do registro; null = sem alvo. */
  repsTarget: string | null;
  /** #701: etapas guiadas (espera o toque e lança o registro na execução). */
  guidedStages: boolean;
  /** Pausa antes da 1ª etapa, para `createIntensiveStages`; 0 = a etapa abre na hora. */
  initialPauseSeconds: number;
  /** Aceita etapa além das da ficha (`ADD_STAGE`). */
  allowsExtraStage: boolean;
};

/** `advanced_technique_parameters` da prescrição (`progression_engine.technique_parameters`). */
export type AdvancedTechniqueParameters = {
  technique_code?: string | null;
  source?: string | null;
  sets_only?: boolean | null;
  default_sets_count?: number | null;
  set_type?: string | null;
  applications?: number | null;
  pause_seconds?: number | null;
  planned_equivalent?: number | null;
  target_rpe?: number | null;
  /** Relógio contínuo (FST-7). Desde #366 o Modo Intensivo não usa mais o campo (o descanso é iniciado à mão). */
  continuous_clock?: boolean | null;
  load_factor_per_application?: number | null;
  application_loads_kg?: number[] | null;
  /** Reps-alvo do protocolo (GVT), valor pronto do motor; o frontend só consome. */
  target_reps?: number | null;
};

/** Técnicas que já têm a tela do Modo Intensivo (recorte de entrega, não regra). */
export const INTENSIVE_MODE_TECHNIQUES: ReadonlySet<string> = new Set([
  'fst7',
  'gvt',
  'drop_set',
  'rest_pause',
  'forced_reps',
  'negative_reps',
  'partial_reps',
  'cheat_reps',
]);
/** Famílias que a tela desenha. */
export const INTENSIVE_SUPPORTED_STAGE_KINDS: ReadonlySet<IntensiveStageKind> = new Set([
  'working_block',
  'application',
  'beyond_failure',
]);

function positiveInt(value: unknown): number | null {
  const n = typeof value === 'string' ? Number(value) : value;
  return typeof n === 'number' && Number.isFinite(n) && n > 0 ? Math.floor(n) : null;
}

/**
 * Pausa entre as etapas da técnica: a da prescrição (`pause_seconds`, pronta
 * no dono `progression_engine.technique_pause_seconds`, que já aplica o padrão
 * do rest-pause), senão a duração da técnica na ficha (campo "Pausa
 * (segundos)", `advanced_technique_duration_seconds`; no drop set, a pausa de
 * troca de carga). Os parâmetros só valem quando são desta técnica (troca na
 * ficha). Fluxo normal e Intensivo usam a mesma função.
 */
export function techniquePauseSeconds(
  techniqueCode: string | null | undefined,
  parameters: AdvancedTechniqueParameters | null | undefined,
  techniqueDurationSeconds: number | null | undefined,
): number | null {
  const own = parameters && techniqueCode && parameters.technique_code === techniqueCode ? parameters : null;
  return positiveInt(own?.pause_seconds) ?? positiveInt(techniqueDurationSeconds);
}

function finiteNumber(value: unknown): number | null {
  if (value == null || value === '') return null;
  const n = typeof value === 'string' ? Number(value) : value;
  return typeof n === 'number' && Number.isFinite(n) ? n : null;
}

export function intensiveStageKindOf(item: Pick<AdvancedTechniqueCatalogItem, 'failure_requirement' | 'set_type' | 'default_sets_count'>): IntensiveStageKind | null {
  if (item.failure_requirement === 'beyond_failure') return 'beyond_failure';
  if (isTechniqueApplicationSetType(item.set_type)) return 'application';
  if (isWorkingSetType(item.set_type) && item.default_sets_count != null) return 'working_block';
  return null;
}

// Só valem para técnicas de etapas (o bloco FST-7/GVT não usa o reducer das etapas).
// Pelo código, e não por campo no estado: o snapshot antigo vale sem migração.
function isGuidedStageTechnique(techniqueCode: string): boolean {
  return getAdvancedTechniqueSetType(techniqueCode) !== 'drop_set';
}

function acceptsExtraStage(techniqueCode: string): boolean {
  return getAdvancedTechniqueSetType(techniqueCode) === 'rest_pause';
}

/**
 * Perfil do Modo Intensivo para a técnica do item, ou null quando o item
 * segue o fluxo normal (sem técnica, técnica ainda sem tela, família não
 * suportada, sem nº de séries).
 */
export function resolveIntensiveProfile(params: {
  techniqueCode: string | null | undefined;
  /** Catálogo de `GET /advanced-techniques` (ou o fallback local). */
  catalog?: ReadonlyArray<AdvancedTechniqueCatalogItem> | null;
  /** `prescription.advanced_technique_parameters` (pode faltar em snapshot antigo). */
  parameters?: AdvancedTechniqueParameters | null;
  /** Séries de trabalho do item na prescrição/meta da sessão. */
  plannedSetsCount?: number | null;
  /** Descanso do item já resolvido (`rest_seconds` do item ou o default de prescrição). */
  itemRestSeconds: number;
  /** Alvo de reps do item ("8-12"), exibido separado do registro. */
  repsTarget?: string | null;
  /** @deprecated ignorado desde #366 (era a duração da fase SÉRIE do relógio contínuo). */
  peakContractionSeconds?: number | null;
  /** Pausa da técnica na ficha (`advanced_technique_duration_seconds`); vale sem `pause_seconds` congelado. */
  techniqueDurationSeconds?: number | null;
  enabledTechniques?: ReadonlySet<string>;
  supportedStageKinds?: ReadonlySet<IntensiveStageKind>;
}): IntensiveProfile | null {
  const code = (params.techniqueCode ?? '').trim();
  const enabled = params.enabledTechniques ?? INTENSIVE_MODE_TECHNIQUES;
  if (!code || !enabled.has(code)) return null;
  const entry = (params.catalog ?? getAdvancedTechniqueCatalog()).find((item) => item.code === code);
  if (!entry) return null;
  const stageKind = intensiveStageKindOf(entry);
  const supported = params.supportedStageKinds ?? INTENSIVE_SUPPORTED_STAGE_KINDS;
  if (stageKind == null || !supported.has(stageKind)) return null;

  // Parâmetros congelados só valem quando são desta técnica (troca na ficha).
  const technique = params.parameters && params.parameters.technique_code === code ? params.parameters : null;
  const totalSets =
    positiveInt(params.plannedSetsCount) ??
    positiveInt(technique?.default_sets_count) ??
    positiveInt(entry.default_sets_count);
  if (totalSets == null) return null;

  const pause = techniquePauseSeconds(code, technique, params.techniqueDurationSeconds);
  const restBetween: IntensiveRestBetween =
    isTechniqueStageKind(stageKind)
      ? pause != null
        ? { kind: 'technique_pause', seconds: pause }
        : { kind: 'none' }
      : { kind: 'item_rest', seconds: Math.max(0, Math.floor(params.itemRestSeconds)) };
  const staged = isTechniqueStageKind(stageKind);
  const allowsExtraStage = staged && acceptsExtraStage(code);
  // Drop set: a pausa de troca da ficha, como sempre. Rest-pause: a do motor.
  const initialPauseSeconds = !staged
    ? 0
    : allowsExtraStage
      ? motorConstants.time_estimate.rest_pause_initial_pause_seconds
      : isGuidedStageTechnique(code)
        ? 0
        : (pause ?? 0);

  return {
    techniqueCode: code,
    techniqueName: entry.name,
    stageKind,
    totalSets,
    restBetween,
    // Só o drop set reduz a carga a cada etapa (fator do dono `session_loads`).
    loadConstant:
      stageKind !== 'application' || (technique?.load_factor_per_application == null && entry.set_type !== 'drop_set'),
    allowsFatigueDrop: true,
    stretchGuidance: restBetween.kind === 'none' ? null : getAdvancedTechniqueStretchGuidance(code),
    targetRpe: finiteNumber(technique?.target_rpe),
    // Reps iniciais: alvo do protocolo quando o servidor envia; senão o espelho `SET_LOGGER_FALLBACK_REPS`.
    initialReps: positiveInt(technique?.target_reps) ?? SET_LOGGER_FALLBACK_REPS,
    repsTarget: params.repsTarget?.trim() || null,
    guidedStages: staged && isGuidedStageTechnique(code),
    initialPauseSeconds,
    allowsExtraStage,
  };
}

/** Famílias cujas etapas vêm DEPOIS das séries de trabalho normais (sub-etapas da Fase 5). */
export function isTechniqueStageKind(stageKind: IntensiveStageKind): boolean {
  return stageKind === 'application' || stageKind === 'beyond_failure';
}

/** O perfil usa a máquina do bloco (séries inteiras: FST-7, GVT); drop, rest-pause e além da falha seguem as etapas. */
export function isIntensiveBlockProfile(profile: Pick<IntensiveProfile, 'stageKind'> | null | undefined): boolean {
  return profile != null && profile.stageKind === 'working_block';
}

/** O perfil abre etapas da técnica depois das séries normais (drop set, rest-pause, além da falha). */
export function isTechniqueStageProfile(profile: Pick<IntensiveProfile, 'stageKind'> | null | undefined): boolean {
  return profile != null && isTechniqueStageKind(profile.stageKind);
}

/** "Reps extras" de um toque: família além da falha, só na última série do bloco (como no fluxo normal). */
export function intensiveExtraRepsEnabled(
  profile: Pick<IntensiveProfile, 'stageKind'>,
  setIndex: number,
  totalSets: number,
): boolean {
  return profile.stageKind === 'beyond_failure' && setIndex >= totalSets;
}

/** Segundos de descanso entre as séries do bloco (0 = sem descanso). */
export function intensiveRestSeconds(profile: Pick<IntensiveProfile, 'restBetween'>): number {
  return profile.restBetween.kind === 'none' ? 0 : profile.restBetween.seconds;
}

// ---------------------------------------------------------------------------
// Seletores de apresentação (bloco e etapas)
// ---------------------------------------------------------------------------

/** "Série X de Y" / "Mini-bloco X de Y" / "Drop X de Y": substantivo do catálogo, posição e total do estado. */
export function intensiveStepLabel(techniqueCode: string, index: number, total: number): string {
  return intensiveApplicationLabel(getAdvancedTechniqueApplicationNoun(techniqueCode), index, total);
}

/**
 * Mensagem de alongamento do descanso: só a técnica que pede alongar na pausa
 * (FST-7) e só quando há pausa; o músculo vem de `planExercise.muscle_primary`
 * (rótulo já legível). null = não mostrar.
 */
export function intensiveStretchMessage(
  profile: Pick<IntensiveProfile, 'techniqueCode' | 'stretchGuidance'>,
  musclePrimary: string | null | undefined,
): string | null {
  if (!profile.stretchGuidance) return null;
  return getAdvancedTechniqueStretchMessage(profile.techniqueCode, musclePrimary);
}

/** #661: a sessão anterior aparece no descanso entre séries só no GVT. */
export function intensiveShowsPreviousSession(profile: Pick<IntensiveProfile, 'techniqueCode'>): boolean {
  return profile.techniqueCode === 'gvt';
}

/** Alvo PRESCRITO (identificado à parte do registro): alvo de reps do item e RPE-alvo do protocolo. */
export function intensivePrescribedTarget(profile: Pick<IntensiveProfile, 'repsTarget' | 'targetRpe'>): {
  repsTarget: string | null;
  rpe: number | null;
} {
  return { repsTarget: profile.repsTarget, rpe: profile.targetRpe };
}

/**
 * Janela de bloqueio de toque logo após a troca automática de tela (interação,
 * não regra de treino): um toque iniciado na tela anterior, ou colado na troca,
 * não aciona o botão da tela nova.
 */
export const INTENSIVE_SCREEN_SWAP_GUARD_MS = 400;

/** O toque (instante do `pointerdown`, epoch ms) pode acionar o botão da tela atual? */
export function intensiveTapAllowed(state: { phaseSince: number }, pointerDownAt: number): boolean {
  return pointerDownAt >= state.phaseSince + INTENSIVE_SCREEN_SWAP_GUARD_MS;
}

/** Segundos que faltam da pausa (arredondado para cima; 0 = pronta). */
export function pauseRemainingSeconds(endsAt: number, now: number): number {
  return Math.max(0, Math.ceil((endsAt - now) / 1000));
}

// ---------------------------------------------------------------------------
// Registro de série/etapa e fila de envio
// ---------------------------------------------------------------------------

export type IntensiveSync = 'saving' | 'saved' | 'error';

export type IntensiveSetRecord = {
  /** Posição no bloco/etapas (1..N), a do "Série N de S". */
  index: number;
  /** `set_number` FÍSICO gravado (inclui aquecimento/ajuste). */
  setNumber: number;
  /** Chave de idempotência do POST (a mesma em toda nova tentativa). */
  clientKey: string;
  /** null = repetições pendentes (só registro antigo, gravado com `reps_pending`). */
  reps: number | null;
  rpe: number | null;
  /** Carga executada (kg). */
  weightKg: number | null;
  /** Carga planejada da série depois dos ajustes (kg). */
  plannedKg: number | null;
  loadAdjustSource: LoadAdjustSource | null;
  /** Hora real da conclusão (ISO com fuso). */
  completedAt: string;
  /** Além da falha: reps extras (linha da técnica ligada a esta série); null/ausente = nenhuma. */
  extraReps?: number | null;
  /** Chave de idempotência da linha das reps extras. */
  extraClientKey?: string | null;
  /** Estado do POST (criação). */
  sync: IntensiveSync;
  error: string | null;
  /** Versão dos valores do registro: sobe a cada edição. */
  revision: number;
  /** Última versão confirmada pelo servidor (POST ou edição). `revision > sentRevision` = edição não enviada. */
  sentRevision: number;
};

/** Carga planejada das próximas séries. `source` = origem a gravar na PRÓXIMA série concluída (consumida por ela). */
export type IntensivePlannedLoad = { kg: number | null; source: LoadAdjustSource | null };

/** Descanso/pausa: `key` = `clientKey` do registro editável; tempo derivado de instantes (epoch ms). */
export type IntensiveRest = { key: string; startedAt: number; endsAt: number; totalSeconds: number };

/** Valores iniciais do registro (reps e RPE), fixados ao criar/reconciliar pelo perfil. */
export type IntensiveInitialValues = { reps: number; rpe: number | null };

export function hasUnsavedRecords(state: Pick<IntensiveBlockState, 'records'>): boolean {
  return state.records.some((record) => record.sync !== 'saved');
}

export function hasUnsentEdit(record: Pick<IntensiveSetRecord, 'revision' | 'sentRevision'>): boolean {
  return (record.revision ?? 0) > (record.sentRevision ?? 0);
}

export function pendingRepsRecords(state: Pick<IntensiveBlockState, 'records'>): IntensiveSetRecord[] {
  return state.records.filter((record) => record.reps == null);
}

/**
 * O que falta enviar: `create` = POST (idempotente pela `client_key`; o corpo
 * sai do registro ATUAL, já com as edições) para registro ainda não
 * confirmado; `update` = PATCH dos valores (`intensiveRecordPatchBody`) para
 * registro confirmado com edição não enviada. `revision` vai de volta no
 * `SAVE_OK`/`EDIT_SENT`, para uma edição feita durante o envio não ser apagada.
 */
export type IntensiveOutboxEntry = { op: 'create' | 'update'; clientKey: string; revision: number };

export function intensiveOutbox(state: { records: ReadonlyArray<IntensiveSetRecord> }): IntensiveOutboxEntry[] {
  const out: IntensiveOutboxEntry[] = [];
  for (const record of state.records) {
    if (record.sync !== 'saved') out.push({ op: 'create', clientKey: record.clientKey, revision: record.revision });
    // Corpo de PATCH vazio (reps/RPE/carga nulos): nada a enviar, e o servidor recusa PATCH vazio com 422.
    else if (hasUnsentEdit(record) && Object.keys(intensiveRecordPatchBody(record)).length > 0) out.push({ op: 'update', clientKey: record.clientKey, revision: record.revision });
  }
  return out;
}

/** Corpo do PATCH de uma edição. Omite valor nulo: o servidor grava o campo presente mesmo nulo e apagaria o gravado. */
export function intensiveRecordPatchBody(record: IntensiveSetRecord): Record<string, number> {
  // `SessionSetPatchIn` não tem `reps_pending`: o servidor deriva de `reps`.
  const body: Record<string, number> = {};
  if (record.reps != null) body.reps = record.reps;
  if (record.rpe != null) body.rpe = record.rpe;
  if (record.weightKg != null) body.weight_kg = record.weightKg;
  return body;
}

type RecordEvent =
  | { type: 'UPDATE_RECORD'; clientKey: string; reps?: number | null; weightKg?: number | null; rpe?: number | null }
  | { type: 'SAVE_OK'; clientKey: string; revision?: number }
  | { type: 'SAVE_FAILED'; clientKey: string; error: string }
  | { type: 'RETRY'; clientKey: string }
  | { type: 'EDIT_SENT'; clientKey: string; revision: number };

// Teto da escala do RPE: espelho gerado do motor (o JSON evita importar a tela/o form, sem ciclo).
const RPE_MAX: number = motorConstants.rpe_target_scale.max;

/** Edição validada: reps inteiras > 0, RPE e carga finitos >= 0 (os limites do controle são da tela). */
function editPatch(record: IntensiveSetRecord, event: Extract<RecordEvent, { type: 'UPDATE_RECORD' }>): Partial<IntensiveSetRecord> {
  const patch: Partial<IntensiveSetRecord> = {};
  const reps = positiveInt(event.reps);
  if (reps != null && reps !== record.reps) patch.reps = reps;
  if (event.rpe !== undefined) {
    const rpe = event.rpe === null ? null : finiteNumber(event.rpe);
    if ((event.rpe === null || (rpe != null && rpe >= 0 && rpe <= RPE_MAX)) && rpe !== record.rpe) patch.rpe = rpe;
  }
  if (event.weightKg != null && Number.isFinite(event.weightKg) && event.weightKg >= 0 && event.weightKg !== record.weightKg) {
    patch.weightKg = event.weightKg;
  }
  return patch;
}

function reduceRecord(record: IntensiveSetRecord, event: RecordEvent): IntensiveSetRecord {
  switch (event.type) {
    case 'UPDATE_RECORD': {
      const patch = editPatch(record, event);
      return Object.keys(patch).length === 0 ? record : { ...record, ...patch, revision: record.revision + 1 };
    }
    case 'SAVE_OK':
      return {
        ...record,
        sync: 'saved',
        error: null,
        sentRevision: Math.max(record.sentRevision, Math.min(event.revision ?? record.sentRevision, record.revision)),
      };
    case 'SAVE_FAILED':
      return { ...record, sync: 'error', error: event.error };
    case 'RETRY':
      return { ...record, sync: 'saving', error: null };
    case 'EDIT_SENT':
      return { ...record, sentRevision: Math.max(record.sentRevision, Math.min(event.revision, record.revision)) };
  }
}

function applyRecordEvent<S extends { records: IntensiveSetRecord[] }>(state: S, event: RecordEvent): S {
  const target = state.records.find((record) => record.clientKey === event.clientKey);
  if (!target) return state;
  const next = reduceRecord(target, event);
  if (next === target) return state;
  return { ...state, records: state.records.map((record) => (record === target ? next : record)) };
}

function newRecord(params: {
  index: number;
  setNumber: number;
  clientKey: string;
  initial: IntensiveInitialValues;
  planned: IntensivePlannedLoad;
  now: number;
}): IntensiveSetRecord {
  return {
    index: params.index,
    setNumber: params.setNumber,
    clientKey: params.clientKey,
    reps: params.initial.reps,
    rpe: params.initial.rpe,
    weightKg: params.planned.kg,
    plannedKg: params.planned.kg,
    loadAdjustSource: params.planned.source,
    completedAt: new Date(params.now).toISOString(),
    sync: 'saving',
    error: null,
    revision: 0,
    sentRevision: 0,
  };
}

function restOf(clientKey: string, now: number, seconds: number): IntensiveRest {
  return { key: clientKey, startedAt: now, endsAt: now + seconds * 1000, totalSeconds: seconds };
}

function initialValuesOf(profile: Pick<IntensiveProfile, 'initialReps' | 'targetRpe'>): IntensiveInitialValues {
  return { reps: profile.initialReps, rpe: profile.targetRpe };
}

// ---------------------------------------------------------------------------
// Máquina de estados do bloco (FST-7, GVT)
// ---------------------------------------------------------------------------

export const INTENSIVE_PHASES = [
  'BRIEFING',
  // "Série X de Y", carga ajustável e "Iniciar descanso" (sem relógio de série).
  'SERIE_EM_EXECUCAO',
  // Bloco encerrado com alguma série ainda sem confirmação do POST: a revisão
  // só abre quando tudo estiver gravado.
  'REGISTRO_PENDENTE',
  // Contagem regressiva com o registro da série que acabou editável.
  'DESCANSO',
  'REVISAO_FINAL',
  'TECNICA_CONCLUIDA',
] as const;
export type IntensivePhase = (typeof INTENSIVE_PHASES)[number];

/** Fases em que o bloco "segura" o exercício na tela (mesmo com todas as séries gravadas). */
const ACTIVE_PHASES: ReadonlySet<IntensivePhase> = new Set([
  'SERIE_EM_EXECUCAO',
  'REGISTRO_PENDENTE',
  'DESCANSO',
  'REVISAO_FINAL',
]);
/** Fases em que a carga planejada das próximas séries pode mudar. */
const ADJUSTABLE_PHASES: ReadonlySet<IntensivePhase> = new Set(['BRIEFING', 'SERIE_EM_EXECUCAO', 'DESCANSO']);

export const INTENSIVE_BLOCK_VERSION = 2;

export type IntensiveBlockState = {
  version: typeof INTENSIVE_BLOCK_VERSION;
  techniqueCode: string;
  phase: IntensivePhase;
  totalSets: number;
  /** Série em execução/a seguir (1-based); no DESCANSO já é a próxima; `totalSets + 1` = bloco esgotado. */
  currentSet: number;
  planned: IntensivePlannedLoad;
  /** Pilha do "Desfazer" (só a carga planejada; o histórico não muda). */
  undo: IntensivePlannedLoad[];
  records: IntensiveSetRecord[];
  /** Posições puladas (nada gravado). */
  skipped: number[];
  /** Descanso em curso (`key` = registro editável). */
  rest: IntensiveRest | null;
  /** Valores iniciais de cada registro novo. */
  initial: IntensiveInitialValues;
  /** Instante da última troca de fase/tela (bloqueio de toque fantasma). */
  phaseSince: number;
};

export type IntensiveEvent =
  | { type: 'START'; now: number }
  | {
      type: 'START_REST';
      clientKey: string;
      setNumber: number;
      now: number;
      restSeconds: number;
      /** Além da falha: reps extras da última série (gravadas numa linha ligada a ela). */
      extraReps?: number | null;
      extraClientKey?: string | null;
    }
  | RecordEvent
  | { type: 'REST_ADJUSTED'; endsAt: number; totalSeconds: number }
  /** Fim do descanso (contador zerado). `restKey` amarra o evento ao descanso que o disparou. */
  | { type: 'REST_EXPIRED'; now: number; restKey?: string }
  | { type: 'SKIP_REST'; now: number }
  | { type: 'ADJUST_LOAD'; kg: number; source: LoadAdjustSource }
  | { type: 'UNDO_ADJUST' }
  | { type: 'SKIP_SET'; now: number }
  | { type: 'END_TECHNIQUE'; now?: number }
  | { type: 'FINISH'; now?: number };

export function createIntensiveBlock(
  profile: Pick<IntensiveProfile, 'techniqueCode' | 'totalSets'> &
    Partial<Pick<IntensiveProfile, 'stageKind' | 'initialReps' | 'targetRpe'>>,
  plannedKg: number | null,
  now: number = 0,
): IntensiveBlockState {
  return {
    version: INTENSIVE_BLOCK_VERSION,
    techniqueCode: profile.techniqueCode,
    // Além da falha: sem tela própria pesada (sem briefing), direto na série.
    phase: profile.stageKind === 'beyond_failure' ? 'SERIE_EM_EXECUCAO' : 'BRIEFING',
    totalSets: profile.totalSets,
    currentSet: 1,
    planned: { kg: plannedKg, source: null },
    undo: [],
    records: [],
    skipped: [],
    rest: null,
    initial: initialValuesOf({
      initialReps: profile.initialReps ?? SET_LOGGER_FALLBACK_REPS,
      targetRpe: profile.targetRpe ?? null,
    }),
    phaseSince: now,
  };
}

export function isIntensiveBlockActive(state: Pick<IntensiveBlockState, 'phase'> | null | undefined): boolean {
  return state != null && ACTIVE_PHASES.has(state.phase);
}

export function canAdjustPlannedLoad(state: Pick<IntensiveBlockState, 'phase'>): boolean {
  return ADJUSTABLE_PHASES.has(state.phase);
}

/** Registro editável do descanso em curso (o da série que acabou); null fora do descanso. */
export function intensiveRestRecord(state: Pick<IntensiveBlockState, 'phase' | 'rest' | 'records'>): IntensiveSetRecord | null {
  if (state.phase !== 'DESCANSO' || !state.rest) return null;
  const key = state.rest.key;
  return state.records.find((record) => record.clientKey === key) ?? null;
}

/** Segundos que faltam do descanso (0 fora dele ou vencido). */
export function intensiveRestRemainingSeconds(state: Pick<IntensiveBlockState, 'rest'>, now: number): number {
  return state.rest ? pauseRemainingSeconds(state.rest.endsAt, now) : 0;
}

/** "Série X de Y" da série em execução/a seguir. */
export function intensiveBlockLabel(state: Pick<IntensiveBlockState, 'techniqueCode' | 'currentSet' | 'totalSets'>): string {
  return intensiveStepLabel(state.techniqueCode, Math.min(state.currentSet, state.totalSets), state.totalSets);
}

/** Fecha o bloco: revisão quando tudo está gravado; senão espera a gravação. */
function closeBlock(state: IntensiveBlockState, now: number): IntensiveBlockState {
  const phase: IntensivePhase =
    state.records.length === 0 ? 'TECNICA_CONCLUIDA' : hasUnsavedRecords(state) ? 'REGISTRO_PENDENTE' : 'REVISAO_FINAL';
  return { ...state, phase, rest: null, phaseSince: now };
}

/** Pendente de gravação resolvida: a revisão abre quando nada mais falta. */
function settleRegistration(state: IntensiveBlockState): IntensiveBlockState {
  if (state.phase === 'REGISTRO_PENDENTE' && !hasUnsavedRecords(state)) return { ...state, phase: 'REVISAO_FINAL' };
  return state;
}

/** Fim do descanso: a próxima série aparece (a posição já avançou no `START_REST`). */
function leaveRest(state: IntensiveBlockState, now: number): IntensiveBlockState {
  return { ...state, phase: 'SERIE_EM_EXECUCAO', rest: null, phaseSince: now };
}

export function intensiveReducer(state: IntensiveBlockState, event: IntensiveEvent): IntensiveBlockState {
  switch (event.type) {
    case 'START':
      if (state.phase !== 'BRIEFING') return state;
      return { ...state, phase: 'SERIE_EM_EXECUCAO', phaseSince: event.now };

    case 'START_REST': {
      // Idempotente: fora da série, ou a mesma chave de novo (toque repetido), não grava outra série.
      if (state.phase !== 'SERIE_EM_EXECUCAO' || state.currentSet > state.totalSets) return state;
      if (state.records.some((record) => record.clientKey === event.clientKey)) return state;
      const extraReps = event.extraClientKey ? positiveInt(event.extraReps) : null;
      const record: IntensiveSetRecord = {
        ...newRecord({
          index: state.currentSet,
          setNumber: event.setNumber,
          clientKey: event.clientKey,
          initial: state.initial,
          planned: state.planned,
          now: event.now,
        }),
        ...(extraReps != null ? { extraReps, extraClientKey: event.extraClientKey } : {}),
      };
      const next: IntensiveBlockState = {
        ...state,
        records: [...state.records, record],
        currentSet: state.currentSet + 1,
        // A origem do ajuste vai só na série que estreou a carga ajustada.
        planned: { kg: state.planned.kg, source: null },
        undo: state.undo.map((entry) => ({ kg: entry.kg, source: null })),
      };
      // Última série: segue para a revisão (onde o registro continua editável).
      if (next.currentSet > next.totalSets) return closeBlock(next, event.now);
      const seconds = Math.max(0, Math.floor(event.restSeconds));
      if (seconds === 0) return leaveRest(next, event.now);
      return { ...next, phase: 'DESCANSO', rest: restOf(record.clientKey, event.now, seconds), phaseSince: event.now };
    }

    case 'UPDATE_RECORD':
    case 'SAVE_FAILED':
    case 'RETRY':
    case 'EDIT_SENT':
      return applyRecordEvent(state, event);

    case 'SAVE_OK':
      return settleRegistration(applyRecordEvent(state, event));

    case 'REST_ADJUSTED':
      if (!state.rest || (state.rest.endsAt === event.endsAt && state.rest.totalSeconds === event.totalSeconds)) return state;
      return { ...state, rest: { ...state.rest, endsAt: event.endsAt, totalSeconds: event.totalSeconds } };

    case 'REST_EXPIRED':
      // Idempotente: só o descanso em curso, só depois do fim; o segundo disparo já está na série.
      if (state.phase !== 'DESCANSO' || !state.rest) return state;
      if (event.restKey !== undefined && event.restKey !== state.rest.key) return state;
      if (event.now < state.rest.endsAt) return state;
      return leaveRest(state, event.now);

    case 'SKIP_REST':
      if (state.phase !== 'DESCANSO') return state;
      return leaveRest(state, event.now);

    case 'ADJUST_LOAD': {
      if (!canAdjustPlannedLoad(state) || !Number.isFinite(event.kg) || event.kg < 0) return state;
      if (!isLoadAdjustSource(event.source)) return state;
      if (state.planned.kg === event.kg) return state;
      // Não mexe no histórico nem no cronômetro (`rest` intacto).
      return { ...state, undo: [...state.undo, state.planned], planned: { kg: event.kg, source: event.source } };
    }

    case 'UNDO_ADJUST': {
      if (!canAdjustPlannedLoad(state) || state.undo.length === 0) return state;
      const previous = state.undo[state.undo.length - 1];
      return { ...state, undo: state.undo.slice(0, -1), planned: previous };
    }

    case 'SKIP_SET': {
      if (state.phase !== 'SERIE_EM_EXECUCAO' || state.currentSet > state.totalSets) return state;
      const next = { ...state, skipped: [...state.skipped, state.currentSet], currentSet: state.currentSet + 1 };
      if (next.currentSet > next.totalSets) return closeBlock(next, event.now);
      return { ...next, phaseSince: event.now };
    }

    case 'END_TECHNIQUE':
      if (state.phase !== 'BRIEFING' && state.phase !== 'SERIE_EM_EXECUCAO' && state.phase !== 'DESCANSO') return state;
      return closeBlock(state, event.now ?? state.phaseSince);

    case 'FINISH':
      return state.phase === 'REVISAO_FINAL' && !hasUnsavedRecords(state)
        ? { ...state, phase: 'TECNICA_CONCLUIDA', phaseSince: event.now ?? state.phaseSince }
        : state;

    default:
      return state;
  }
}

/** Descanso que venceu com a tela fechada avança UMA vez (para a série seguinte, nunca cascateia). */
export function normalizeIntensiveBlock(state: IntensiveBlockState, now: number): IntensiveBlockState {
  if (state.phase !== 'DESCANSO') return state;
  if (!state.rest || state.rest.endsAt <= now) return leaveRest(state, now);
  return state;
}

// ---------------------------------------------------------------------------
// Snapshot e retomada pelo servidor
// ---------------------------------------------------------------------------

/** Série do exercício como `GET /activities/{id}` devolve (inclui as pendentes). */
export type IntensiveServerSet = {
  set_number: number;
  set_type?: string | null;
  reps?: number | null;
  reps_pending?: boolean | number | null;
  weight_kg?: number | string | null;
  rpe?: number | string | null;
  planned_weight_kg?: number | string | null;
  load_adjust_source?: string | null;
  completed_at?: string | null;
  client_key?: string | null;
  /** Linha da técnica (reps extras, drop, mini-bloco): série gravada a que ela se liga. */
  anchor_set_number?: number | null;
  technique_code?: string | null;
};

function isPendingServerSet(set: IntensiveServerSet): boolean {
  return Boolean(set.reps_pending);
}

function serverBlockSets(serverSets: ReadonlyArray<IntensiveServerSet>): IntensiveServerSet[] {
  return serverSets.filter((set) => isWorkingSetType(set.set_type)).sort((a, b) => a.set_number - b.set_number);
}

/**
 * Reps extras (além da falha) que só o servidor conhece (outro aparelho,
 * storage limpo): a linha da técnica ligada à série pelo `anchor_set_number`
 * volta para o registro, para a revisão listá-la. Registro com extras locais
 * não muda.
 */
function withServerExtraReps(
  records: IntensiveSetRecord[],
  serverSets: ReadonlyArray<IntensiveServerSet>,
  techniqueCode: string,
): IntensiveSetRecord[] {
  return records.map((record) => {
    if (record.extraReps) return record;
    const extra = serverSets.find(
      (set) =>
        set.anchor_set_number === record.setNumber &&
        !isWorkingSetType(set.set_type) &&
        (set.technique_code == null || set.technique_code === techniqueCode),
    );
    const reps = extra ? positiveInt(extra.reps) : null;
    if (!extra || reps == null) return record;
    return { ...record, extraReps: reps, extraClientKey: extra.client_key || null };
  });
}

/** `completed_at` do servidor (hora de parede, sem fuso) ou ISO com fuso -> epoch ms. */
export function parseCompletedAt(value: string | null | undefined): number | null {
  if (!value) return null;
  const normalized = value.includes('T') ? value : value.replace(' ', 'T');
  const time = new Date(normalized).getTime();
  return Number.isFinite(time) ? time : null;
}

function recordFromServer(set: IntensiveServerSet, index: number): IntensiveSetRecord {
  const weight = finiteNumber(set.weight_kg);
  return {
    index,
    setNumber: set.set_number,
    clientKey: set.client_key || `server-${set.set_number}`,
    // Registro antigo com `reps_pending` continua lido como pendente.
    reps: isPendingServerSet(set) ? null : (finiteNumber(set.reps) ?? null),
    rpe: finiteNumber(set.rpe),
    weightKg: weight,
    plannedKg: finiteNumber(set.planned_weight_kg) ?? weight,
    loadAdjustSource: isLoadAdjustSource(set.load_adjust_source) ? set.load_adjust_source : null,
    completedAt: set.completed_at ?? '',
    sync: 'saved',
    error: null,
    revision: 0,
    sentRevision: 0,
  };
}

/** Registro local confirmado pela linha do servidor; edição local não enviada (e reps já confirmadas) prevalecem. */
function confirmFromServer(record: IntensiveSetRecord, hit: IntensiveServerSet): IntensiveSetRecord {
  const fromServer = recordFromServer(hit, record.index);
  return { ...record, sync: 'saved', error: null, setNumber: hit.set_number, reps: record.reps ?? fromServer.reps };
}

function migrateRecord(value: unknown): IntensiveSetRecord | null {
  if (!value || typeof value !== 'object') return null;
  const record = value as Partial<IntensiveSetRecord>;
  if (typeof record.clientKey !== 'string' || typeof record.index !== 'number' || typeof record.setNumber !== 'number') return null;
  const revision = typeof record.revision === 'number' ? record.revision : 0;
  return {
    ...(record as IntensiveSetRecord),
    reps: record.reps ?? null,
    rpe: record.rpe ?? null,
    revision,
    sentRevision: typeof record.sentRevision === 'number' ? Math.min(record.sentRevision, revision) : revision,
  };
}

/**
 * Snapshot salvo -> estado v2, ou null (inválido/de outra técnica).
 *
 * Política para o formato ANTIGO (v1, relógio contínuo, treino em andamento na
 * atualização): MIGRA, porque o v1 tem tudo o que importa (séries gravadas,
 * posição, carga planejada) e descartá-lo forçaria reconstruir pelo servidor,
 * perdendo a carga ajustada e séries ainda na fila. "Próxima série pronta" e a
 * série com relógio próprio viram a série em execução da MESMA posição (nada é
 * gravado sozinho); um descanso em curso continua (fim absoluto preservado) com
 * o último registro editável; os valores iniciais vêm do perfil na
 * reconciliação.
 */
export function migrateIntensiveBlock(value: unknown): IntensiveBlockState | null {
  if (!value || typeof value !== 'object') return null;
  const raw = value as Omit<Partial<IntensiveBlockState>, 'version'> & { version?: unknown };
  if (raw.version !== 1 && raw.version !== INTENSIVE_BLOCK_VERSION) return null;
  if (typeof raw.techniqueCode !== 'string' || typeof raw.currentSet !== 'number' || typeof raw.totalSets !== 'number') return null;
  if (!Array.isArray(raw.records) || !Array.isArray(raw.undo) || raw.planned == null) return null;
  const records = raw.records.map(migrateRecord);
  if (records.some((record) => record == null)) return null;
  const clean = records as IntensiveSetRecord[];
  const rawPhase = String(raw.phase);
  const phase: IntensivePhase | null = rawPhase === 'PROXIMA_SERIE_PRONTA'
    ? 'SERIE_EM_EXECUCAO'
    : (INTENSIVE_PHASES as readonly string[]).includes(rawPhase)
      ? (rawPhase as IntensivePhase)
      : null;
  if (phase == null) return null;
  const oldRest = raw.rest as Partial<IntensiveRest> | null | undefined;
  let rest: IntensiveRest | null = null;
  if (phase === 'DESCANSO' && oldRest && typeof oldRest.endsAt === 'number' && typeof oldRest.totalSeconds === 'number') {
    const keyed = clean.find((record) => record.clientKey === oldRest.key);
    const key = keyed?.clientKey ?? clean[clean.length - 1]?.clientKey;
    if (key) {
      rest = {
        key,
        startedAt: typeof oldRest.startedAt === 'number' ? oldRest.startedAt : oldRest.endsAt - oldRest.totalSeconds * 1000,
        endsAt: oldRest.endsAt,
        totalSeconds: oldRest.totalSeconds,
      };
    }
  }
  const initial = raw.initial as IntensiveInitialValues | undefined;
  return {
    version: INTENSIVE_BLOCK_VERSION,
    techniqueCode: raw.techniqueCode,
    phase: phase === 'DESCANSO' && !rest ? 'SERIE_EM_EXECUCAO' : phase,
    totalSets: raw.totalSets,
    currentSet: raw.currentSet,
    planned: raw.planned,
    undo: raw.undo,
    records: clean,
    skipped: Array.isArray(raw.skipped) ? [...raw.skipped] : [],
    rest,
    initial: initial && typeof initial.reps === 'number' ? initial : { reps: SET_LOGGER_FALLBACK_REPS, rpe: null },
    phaseSince: typeof raw.phaseSince === 'number' ? raw.phaseSince : 0,
  };
}

/**
 * Estado do bloco a partir do snapshot local + séries do servidor.
 *
 * - Com snapshot (v2, ou v1 migrado): o servidor confirma a gravação (série
 *   com a mesma `client_key` ou `set_number` = gravada) e traz séries que só
 *   ele tem; a carga planejada, a pilha de desfazer, o descanso e as edições
 *   não enviadas continuam os locais. Descanso vencido avança uma única vez.
 * - Sem snapshot (outro aparelho, storage limpo): reconstrói pelo servidor
 *   (`reps_pending`, `completed_at`): a série seguinte, e o descanso se a
 *   última conclusão + o descanso do item ainda não venceu.
 */
export function reconcileIntensiveBlock(params: {
  stored: unknown;
  profile: Pick<IntensiveProfile, 'techniqueCode' | 'totalSets' | 'restBetween'> &
    Partial<Pick<IntensiveProfile, 'stageKind' | 'initialReps' | 'targetRpe'>>;
  serverSets: ReadonlyArray<IntensiveServerSet>;
  initialPlannedKg: number | null;
  now: number;
}): IntensiveBlockState {
  const { profile, now } = params;
  const server = serverBlockSets(params.serverSets);
  const restSeconds = intensiveRestSeconds(profile);
  const base = createIntensiveBlock(profile, params.initialPlannedKg, now);
  const stored = migrateIntensiveBlock(params.stored);

  if (stored && stored.techniqueCode === profile.techniqueCode) {
    const matched = new Set<number>();
    const records = stored.records.map((record) => {
      const hit = server.find((set) => (set.client_key && set.client_key === record.clientKey) || set.set_number === record.setNumber);
      if (!hit) return record;
      matched.add(hit.set_number);
      return confirmFromServer(record, hit);
    });
    let lastIndex = Math.max(0, ...records.map((record) => record.index), ...stored.skipped);
    for (const set of server) {
      if (matched.has(set.set_number)) continue;
      lastIndex += 1;
      records.push(recordFromServer(set, lastIndex));
    }
    records.sort((a, b) => a.index - b.index);
    // `profile.totalSets` já é inteiro > 0 (`resolveIntensiveProfile`).
    let state: IntensiveBlockState = {
      ...stored,
      totalSets: profile.totalSets,
      // Valores iniciais seguem o perfil atual (prescrição/espelho).
      initial: base.initial,
      records,
      currentSet: Math.max(stored.currentSet, lastIndex + 1),
    };
    if (state.currentSet > state.totalSets && (state.phase === 'SERIE_EM_EXECUCAO' || state.phase === 'DESCANSO')) {
      state = closeBlock(state, now);
    }
    state = { ...state, records: withServerExtraReps(state.records, params.serverSets, profile.techniqueCode) };
    return normalizeIntensiveBlock(settleRegistration(state), now);
  }

  if (server.length === 0) return base;
  const records = withServerExtraReps(
    server.map((set, i) => recordFromServer(set, i + 1)),
    params.serverSets,
    profile.techniqueCode,
  );
  const last = records[records.length - 1];
  const state: IntensiveBlockState = {
    ...base,
    records,
    currentSet: records.length + 1,
    planned: { kg: last.plannedKg ?? last.weightKg ?? params.initialPlannedKg, source: null },
  };
  if (state.currentSet > state.totalSets) return { ...state, phase: 'REVISAO_FINAL' };
  const completed = parseCompletedAt(last.completedAt);
  const endsAt = completed != null ? completed + restSeconds * 1000 : null;
  if (completed != null && endsAt != null && restSeconds > 0 && endsAt > now) {
    return {
      ...state,
      phase: 'DESCANSO',
      rest: { key: last.clientKey, startedAt: completed, endsAt, totalSeconds: restSeconds },
    };
  }
  return { ...state, phase: 'SERIE_EM_EXECUCAO' };
}

/**
 * O exercício com Modo Intensivo está concluído? O bloco "segura" o item
 * enquanto está ativo (a revisão abre com todas as séries já gravadas) e o
 * encerra ao concluir a técnica (inclusive "Encerrar técnica" antes da
 * última série). Sem snapshot, uma série pendente no servidor reabre a revisão.
 */
export function intensiveItemDone(params: {
  stored: Pick<IntensiveBlockState, 'phase'> | null | undefined;
  countersDone: boolean;
  serverSets: ReadonlyArray<IntensiveServerSet>;
}): boolean {
  const { stored, countersDone } = params;
  if (stored?.phase === 'TECNICA_CONCLUIDA') return true;
  if (isIntensiveBlockActive(stored)) return false;
  if (!stored && countersDone && serverBlockSets(params.serverSets).some(isPendingServerSet)) return false;
  return countersDone;
}

/** Próximo `set_number` físico: o maior entre o servidor e as séries locais ainda não confirmadas. */
export function nextIntensiveSetNumber(
  state: Pick<IntensiveBlockState, 'records'>,
  serverSets: ReadonlyArray<{ set_number?: number | null }>,
): number {
  let max = 0;
  for (const set of serverSets) if (typeof set.set_number === 'number' && set.set_number > max) max = set.set_number;
  for (const record of state.records) {
    // A linha das reps extras ocupa o número seguinte ao da série.
    const last = record.setNumber + (record.extraReps ? 1 : 0);
    if (last > max) max = last;
  }
  return max + 1;
}

export const INTENSIVE_SET_IN_FLIGHT_ERROR = 'A série está sendo enviada agora. Tente corrigir de novo em instantes.';

/**
 * Correção de uma série que ainda está na fila offline (`sync === 'saving'`):
 * edita a operação pendente (mesma `client_key`). 'edited' aplica a correção ao
 * registro; 'in_flight' (envio em curso) e 'none' (já saiu da fila) recusam com
 * a mensagem de sempre, sem tocar no registro.
 */
export async function correctQueuedIntensiveRecord(params: {
  correction: { reps?: number; weightKg?: number; rpe?: number | null };
  editPending: (body: Record<string, number | null>) => Promise<'edited' | 'in_flight' | 'none'>;
  apply: (patch: { reps?: number; weightKg?: number; rpe?: number | null }) => void;
}): Promise<void> {
  const { correction } = params;
  const body: Record<string, number | null> = {};
  if (correction.reps != null) body.reps = correction.reps;
  if (correction.weightKg != null) body.weight_kg = correction.weightKg;
  if (correction.rpe !== undefined) body.rpe = correction.rpe;
  const outcome = await params.editPending(body);
  if (outcome !== 'edited') throw new Error(INTENSIVE_SET_IN_FLIGHT_ERROR);
  params.apply(correction);
}

/** Corpo do `POST .../sets` de uma série do bloco (contrato do PR #617); sai do registro atual (com as edições). */
export function intensiveSetPayload(record: IntensiveSetRecord, restSeconds: number | null): Record<string, unknown> {
  return {
    set_number: record.setNumber,
    reps: record.reps,
    reps_pending: record.reps == null,
    weight_kg: record.weightKg,
    planned_weight_kg: record.plannedKg,
    ...(record.loadAdjustSource ? { load_adjust_source: record.loadAdjustSource } : {}),
    // O servidor calcula e grava o alvo; o cliente nunca manda o número.
    rpe_target_source: 'protocol',
    rpe: record.rpe,
    completed_at: record.completedAt,
    rest_seconds: restSeconds,
    client_key: record.clientKey,
  };
}

/**
 * Corpo do `POST .../sets` das reps extras (além da falha): uma linha da
 * técnica (`set_type` do catálogo) ligada à série pelo `anchor_set_number`,
 * sem RPE, como no fluxo normal (contabilização da Fase 5 inalterada).
 */
export function intensiveExtraRepsPayload(
  record: IntensiveSetRecord,
  technique: { techniqueCode: string; setType: string },
): Record<string, unknown> | null {
  if (!record.extraReps || !record.extraClientKey) return null;
  return {
    set_number: record.setNumber + 1,
    client_key: record.extraClientKey,
    set_type: technique.setType,
    reps: record.extraReps,
    reps_pending: false,
    weight_kg: record.weightKg,
    planned_weight_kg: record.weightKg,
    rpe_target_source: 'protocol',
    rpe: null,
    technique_code: technique.techniqueCode,
    anchor_set_number: record.setNumber,
    completed_at: record.completedAt,
  };
}

/** Status de uma série na revisão. */
export type IntensiveRecordStatus = 'saving' | 'error' | 'pending_reps' | 'done';

export function intensiveRecordStatus(record: Pick<IntensiveSetRecord, 'sync' | 'reps'>): IntensiveRecordStatus {
  if (record.sync === 'saving') return 'saving';
  if (record.sync === 'error') return 'error';
  return record.reps == null ? 'pending_reps' : 'done';
}

// ---------------------------------------------------------------------------
// Aplicações da técnica (drop set / rest-pause): carga e corpo do POST
// ---------------------------------------------------------------------------

/** "Drop 2 de 3" / "Mini-bloco 1 de 4" (nome da etapa do catálogo, posição da sub-etapa). */
export function intensiveApplicationLabel(noun: string, index: number, total: number): string {
  return `${noun} ${index} de ${total}`;
}

/** Ajuste local da carga da etapa atual (`key` = item + âncora + etapa); some ao trocar de etapa. */
export type IntensiveApplicationAdjustment = {
  key: string;
  planned: IntensivePlannedLoad;
  undo: IntensivePlannedLoad[];
};

export function intensiveApplicationKey(itemKey: string, anchorSetNumber: number | null, index: number): string {
  return `${itemKey}#a${anchorSetNumber ?? 0}#${index}`;
}

/**
 * Carga planejada da etapa e a origem gravada em `load_adjust_source`:
 * - ajuste feito nesta etapa (fadiga/manual) vence;
 * - drop set (`loadConstant` falso): a carga do protocolo (`protocolKg`, do
 *   dono `session_loads`, via `techniqueApplicationLoad`) com origem `protocol`;
 * - carga constante (rest-pause): repete a carga EXECUTADA na etapa anterior
 *   do bloco (um ajuste por fadiga continua valendo) ou a do protocolo (= a
 *   da âncora); sem origem (não é ajuste).
 */
export function intensiveApplicationPlannedLoad(params: {
  profile: Pick<IntensiveProfile, 'loadConstant'>;
  protocolKg: number | null;
  previousApplicationKg: number | null;
  adjustment: IntensiveApplicationAdjustment | null;
  key: string;
}): IntensivePlannedLoad {
  if (params.adjustment && params.adjustment.key === params.key) return params.adjustment.planned;
  if (!params.profile.loadConstant) {
    return { kg: params.protocolKg, source: params.protocolKg != null ? 'protocol' : null };
  }
  return { kg: params.previousApplicationKg ?? params.protocolKg, source: null };
}

/** Ajuste rápido (fadiga) ou manual da carga da etapa; a pilha permite "Desfazer". */
export function adjustApplicationLoad(
  current: IntensiveApplicationAdjustment | null,
  key: string,
  base: IntensivePlannedLoad,
  kg: number,
  source: LoadAdjustSource,
): IntensiveApplicationAdjustment | null {
  const state = current && current.key === key ? current : { key, planned: base, undo: [] };
  if (!Number.isFinite(kg) || kg < 0 || !isLoadAdjustSource(source) || state.planned.kg === kg) return current;
  return { key, planned: { kg, source }, undo: [...state.undo, state.planned] };
}

export function undoApplicationLoad(
  current: IntensiveApplicationAdjustment | null,
  key: string,
): IntensiveApplicationAdjustment | null {
  if (!current || current.key !== key || current.undo.length === 0) return current;
  return { key, planned: current.undo[current.undo.length - 1], undo: current.undo.slice(0, -1) };
}

/**
 * Corpo do `POST .../sets` de uma etapa da técnica. O vínculo da Fase 5
 * (`technique_code` + `anchor_set_number` + `set_type` do catálogo) é o mesmo
 * do fluxo normal; o RPE registrado na etapa vai junto (o servidor grava o
 * alvo do protocolo por `rpe_target_source`); reps vazias = pendente.
 */
export function intensiveApplicationPayload(params: {
  setNumber: number;
  clientKey: string;
  setType: string;
  techniqueCode: string;
  anchorSetNumber: number | null;
  reps: number | null;
  rpe?: number | null;
  planned: IntensivePlannedLoad;
  /** Carga executada, quando difere da planejada (ajuste no registro). */
  weightKg?: number | null;
  completedAt: string;
  restSeconds: number | null;
}): Record<string, unknown> {
  const reps = positiveInt(params.reps);
  return {
    set_number: params.setNumber,
    client_key: params.clientKey,
    set_type: params.setType,
    technique_code: params.techniqueCode,
    ...(params.anchorSetNumber != null ? { anchor_set_number: params.anchorSetNumber } : {}),
    reps,
    reps_pending: reps == null,
    weight_kg: params.weightKg ?? params.planned.kg,
    planned_weight_kg: params.planned.kg,
    ...(params.planned.source ? { load_adjust_source: params.planned.source } : {}),
    rpe_target_source: 'protocol',
    rpe: params.rpe ?? null,
    completed_at: params.completedAt,
    rest_seconds: params.restSeconds,
  };
}

/** Corpo do POST de uma etapa a partir do registro do estado das etapas. */
export function intensiveStageRecordPayload(
  state: Pick<IntensiveStagesState, 'techniqueCode' | 'anchorSetNumber'>,
  record: IntensiveSetRecord,
  params: { setType: string; restSeconds: number | null },
): Record<string, unknown> {
  return intensiveApplicationPayload({
    setNumber: record.setNumber,
    clientKey: record.clientKey,
    setType: params.setType,
    techniqueCode: state.techniqueCode,
    anchorSetNumber: state.anchorSetNumber,
    reps: record.reps,
    rpe: record.rpe,
    planned: { kg: record.plannedKg, source: record.loadAdjustSource },
    weightKg: record.weightKg,
    completedAt: record.completedAt,
    restSeconds: params.restSeconds,
  });
}

// ---------------------------------------------------------------------------
// Estado das etapas (rest-pause, drop set)
// ---------------------------------------------------------------------------

/**
 * - PAUSA_INICIAL: pausa entre a série âncora e a etapa 1
 *   (`initialPauseSeconds` de `createIntensiveStages`), sem registro editável;
 *   termina ao confirmar ou pular (drop set: também ao zerar, `PAUSE_EXPIRED`).
 * - ETAPA: "Mini-bloco/Drop X de Y" com a carga da etapa e "Concluir".
 * - TRANSICAO: registro da etapa que acabou editável; com `pause` (a
 *   prescrita; no drop set, a "Pausa (segundos)" da ficha). Pausa vencida: o
 *   drop set avança sozinho; etapa guiada fica "pronta" (`intensiveStagesReady`)
 *   até o toque. Sem pausa (ou na última etapa) avança ao confirmar.
 * - CONCLUIDA: todas as etapas registradas. Na família além da falha a última
 *   etapa vem direto para cá; no rest-pause ela fica na TRANSICAO, para concluir
 *   ou pedir mais um mini-bloco (`ADD_STAGE`).
 */
export const INTENSIVE_STAGE_PHASES = ['ETAPA', 'TRANSICAO', 'CONCLUIDA', 'PAUSA_INICIAL'] as const;
export type IntensiveStagePhase = (typeof INTENSIVE_STAGE_PHASES)[number];

export type IntensiveStagesState = {
  version: typeof INTENSIVE_BLOCK_VERSION;
  techniqueCode: string;
  /** Série de trabalho a que as etapas se ligam (`anchor_set_number`). */
  anchorSetNumber: number | null;
  totalStages: number;
  /** Etapa em execução/a seguir (1-based); na TRANSICAO já é a próxima; `totalStages + 1` = acabou. */
  currentStage: number;
  phase: IntensiveStagePhase;
  /** Registro editável da TRANSICAO. */
  transitionKey: string | null;
  /** Pausa entre etapas em curso (`key` = `transitionKey`; na PAUSA_INICIAL, `initialPauseKey`). */
  pause: IntensiveRest | null;
  records: IntensiveSetRecord[];
  /** Ajuste de carga da etapa atual (some ao concluir a etapa). */
  adjustment: IntensiveApplicationAdjustment | null;
  initial: IntensiveInitialValues;
  phaseSince: number;
};

export type IntensiveStagesEvent =
  | {
      type: 'COMPLETE_STAGE';
      clientKey: string;
      setNumber: number;
      now: number;
      planned: IntensivePlannedLoad;
      pauseSeconds: number | null;
      /**
       * Lançados na execução: só as etapas guiadas leem (o drop set ignora). Sem
       * `reps` > 0 o evento é ignorado; `rpe` ausente = o RPE-alvo, null = sem RPE;
       * `weightKg` ausente = a planejada.
       */
      reps?: number | null;
      rpe?: number | null;
      weightKg?: number | null;
    }
  /** Mais uma etapa depois da última (rest-pause); a pausa conta do fim da anterior. */
  | { type: 'ADD_STAGE'; now: number; pauseSeconds: number | null }
  | RecordEvent
  /** Contagem da pausa zerada (`restKey` amarra o evento à pausa). */
  | { type: 'PAUSE_EXPIRED'; now: number; restKey?: string }
  /** Confirma o registro da transição e segue (sem pausa) ou pula a pausa. */
  | { type: 'CONFIRM_STAGE'; now: number }
  /**
   * Pula sem criar registro: na ETAPA avança uma etapa (na última, conclui); na
   * TRANSICAO/PAUSA_INICIAL segue para a etapa seguinte (registro mantido).
   * `phase`/`stage` = o que a tela via; divergente = toque repetido, ignorado.
   */
  | { type: 'SKIP_STAGE'; now: number; phase?: IntensiveStagePhase; stage?: number }
  | { type: 'ADJUST_STAGE_LOAD'; key: string; base: IntensivePlannedLoad; kg: number; source: LoadAdjustSource }
  | { type: 'UNDO_STAGE_LOAD'; key: string };

export function createIntensiveStages(params: {
  profile: Pick<IntensiveProfile, 'techniqueCode' | 'initialReps' | 'targetRpe'>;
  anchorSetNumber: number | null;
  totalStages: number;
  now: number;
  /** Pausa antes da etapa 1 (`profile.initialPauseSeconds`); vazia/0 = começa na etapa. */
  initialPauseSeconds?: number | null;
  /** Início da pausa inicial (fim da série âncora); padrão `now`. */
  initialPauseStartedAt?: number | null;
}): IntensiveStagesState {
  const totalStages = Math.max(0, Math.floor(params.totalStages));
  const pauseSeconds = totalStages > 0 ? (positiveInt(params.initialPauseSeconds) ?? 0) : 0;
  const pause = pauseSeconds > 0 ? restOf(initialPauseKey(params.anchorSetNumber), params.initialPauseStartedAt ?? params.now, pauseSeconds) : null;
  return {
    version: INTENSIVE_BLOCK_VERSION,
    techniqueCode: params.profile.techniqueCode,
    anchorSetNumber: params.anchorSetNumber,
    totalStages,
    currentStage: 1,
    phase: totalStages === 0 ? 'CONCLUIDA' : pause ? 'PAUSA_INICIAL' : 'ETAPA',
    transitionKey: null,
    pause,
    records: [],
    adjustment: null,
    initial: initialValuesOf(params.profile),
    phaseSince: params.now,
  };
}

/** `restKey` da pausa inicial (para `PAUSE_EXPIRED`). */
export function initialPauseKey(anchorSetNumber: number | null): string {
  return `initial:${anchorSetNumber ?? ''}`;
}

/** Pausa antes da etapa 1 em curso, ou null fora da PAUSA_INICIAL. */
export function intensiveStagesInitialPause(state: Pick<IntensiveStagesState, 'phase' | 'pause'>): IntensiveRest | null {
  return state.phase === 'PAUSA_INICIAL' ? state.pause : null;
}

function nextStage(state: IntensiveStagesState, now: number): IntensiveStagesState {
  return {
    ...state,
    phase: state.currentStage > state.totalStages ? 'CONCLUIDA' : 'ETAPA',
    transitionKey: null,
    pause: null,
    phaseSince: now,
  };
}

export function intensiveStagesReducer(state: IntensiveStagesState, event: IntensiveStagesEvent): IntensiveStagesState {
  switch (event.type) {
    case 'COMPLETE_STAGE': {
      if (state.phase !== 'ETAPA' || state.currentStage > state.totalStages) return state;
      if (state.records.some((record) => record.clientKey === event.clientKey)) return state;
      const guided = isGuidedStageTechnique(state.techniqueCode);
      if (guided && !positiveInt(event.reps)) return state;
      const base = newRecord({
        index: state.currentStage,
        setNumber: event.setNumber,
        clientKey: event.clientKey,
        initial: state.initial,
        planned: event.planned,
        now: event.now,
      });
      // Os lançados passam pela mesma validação da edição; a revisão continua 0 (vão no POST).
      const record: IntensiveSetRecord = guided
        ? {
            ...base,
            ...editPatch(base, {
              type: 'UPDATE_RECORD',
              clientKey: base.clientKey,
              reps: event.reps,
              rpe: event.rpe,
              weightKg: event.weightKg,
            }),
          }
        : base;
      const isLast = state.currentStage >= state.totalStages;
      const seconds = isLast ? 0 : (positiveInt(event.pauseSeconds) ?? 0);
      return {
        ...state,
        records: [...state.records, record],
        currentStage: state.currentStage + 1,
        phase: isLast && guided && !acceptsExtraStage(state.techniqueCode) ? 'CONCLUIDA' : 'TRANSICAO',
        transitionKey: isLast && guided && !acceptsExtraStage(state.techniqueCode) ? null : record.clientKey,
        pause: seconds > 0 ? restOf(record.clientKey, event.now, seconds) : null,
        adjustment: null,
        phaseSince: event.now,
      };
    }

    case 'UPDATE_RECORD':
    case 'SAVE_OK':
    case 'SAVE_FAILED':
    case 'RETRY':
    case 'EDIT_SENT':
      return applyRecordEvent(state, event);

    case 'ADD_STAGE': {
      // Só na transição depois da última: o 2º toque seguido já não passa aqui.
      if (!acceptsExtraStage(state.techniqueCode) || state.currentStage <= state.totalStages) return state;
      const previous = intensiveStageTransitionRecord(state);
      if (!previous) return state;
      const seconds = positiveInt(event.pauseSeconds) ?? 0;
      const executedAt = parseCompletedAt(previous.completedAt) ?? event.now;
      return {
        ...state,
        totalStages: state.totalStages + 1,
        pause: seconds > 0 ? restOf(previous.clientKey, executedAt, seconds) : null,
        phaseSince: event.now,
      };
    }

    case 'PAUSE_EXPIRED':
      if (isGuidedStageTechnique(state.techniqueCode)) return state;
      if ((state.phase !== 'TRANSICAO' && state.phase !== 'PAUSA_INICIAL') || !state.pause) return state;
      if (event.restKey !== undefined && event.restKey !== state.pause.key) return state;
      if (event.now < state.pause.endsAt) return state;
      return nextStage(state, event.now);

    case 'CONFIRM_STAGE':
      if (state.phase !== 'TRANSICAO' && state.phase !== 'PAUSA_INICIAL') return state;
      return nextStage(state, event.now);

    case 'SKIP_STAGE':
      if (event.phase !== undefined && event.phase !== state.phase) return state;
      if (event.stage !== undefined && event.stage !== state.currentStage) return state;
      if (state.phase === 'TRANSICAO' || state.phase === 'PAUSA_INICIAL') return nextStage(state, event.now);
      if (state.phase !== 'ETAPA') return state;
      return nextStage({ ...state, currentStage: state.currentStage + 1, adjustment: null }, event.now);

    case 'ADJUST_STAGE_LOAD': {
      if (state.phase !== 'ETAPA') return state;
      const adjustment = adjustApplicationLoad(state.adjustment, event.key, event.base, event.kg, event.source);
      return adjustment === state.adjustment ? state : { ...state, adjustment };
    }

    case 'UNDO_STAGE_LOAD': {
      if (state.phase !== 'ETAPA') return state;
      const adjustment = undoApplicationLoad(state.adjustment, event.key);
      return adjustment === state.adjustment ? state : { ...state, adjustment };
    }

    default:
      return state;
  }
}

/** Carga da etapa atual (protocolo/anterior/ajuste), pelo mesmo `intensiveApplicationPlannedLoad`. */
export function intensiveStagePlannedLoad(
  state: Pick<IntensiveStagesState, 'records' | 'adjustment'>,
  params: { profile: Pick<IntensiveProfile, 'loadConstant'>; protocolKg: number | null; key: string },
): IntensivePlannedLoad {
  const previous = state.records[state.records.length - 1];
  return intensiveApplicationPlannedLoad({
    profile: params.profile,
    protocolKg: params.protocolKg,
    previousApplicationKg: previous?.weightKg ?? null,
    adjustment: state.adjustment,
    key: params.key,
  });
}

/** Registro editável da transição (a etapa que acabou). */
export function intensiveStageTransitionRecord(state: Pick<IntensiveStagesState, 'phase' | 'transitionKey' | 'records'>): IntensiveSetRecord | null {
  if (state.phase !== 'TRANSICAO' || !state.transitionKey) return null;
  return state.records.find((record) => record.clientKey === state.transitionKey) ?? null;
}

/** Segundos que faltam da pausa entre etapas (0 = sem pausa ou vencida). */
export function intensiveStagePauseRemainingSeconds(state: Pick<IntensiveStagesState, 'pause'>, now: number): number {
  return state.pause ? pauseRemainingSeconds(state.pause.endsAt, now) : 0;
}

/**
 * Etapa guiada com a pausa vencida, esperando o toque (`CONFIRM_STAGE` abre a
 * etapa). No drop set é sempre false (a pausa vencida avança sozinha).
 */
export function intensiveStagesReady(
  state: Pick<IntensiveStagesState, 'techniqueCode' | 'phase' | 'pause'>,
  now: number,
): boolean {
  return (
    isGuidedStageTechnique(state.techniqueCode) &&
    (state.phase === 'TRANSICAO' || state.phase === 'PAUSA_INICIAL') &&
    state.pause != null &&
    now >= state.pause.endsAt
  );
}

/** Última etapa registrada e a técnica aceita mais uma: oferecer concluir (`CONFIRM_STAGE`) ou `ADD_STAGE`. */
export function intensiveStagesCanAdd(
  state: Pick<IntensiveStagesState, 'techniqueCode' | 'phase' | 'currentStage' | 'totalStages'>,
): boolean {
  return state.phase === 'TRANSICAO' && state.currentStage > state.totalStages && acceptsExtraStage(state.techniqueCode);
}

/**
 * As etapas guardadas ainda seguram o item aberto, mesmo com os contadores da
 * ficha completos? `sheetTotal` = etapas da ficha (`techniqueStageTarget`).
 * Segura: registro a confirmar, pausa e execução de etapa extra.
 */
export function intensiveStagesHoldItem(
  state: Pick<IntensiveStagesState, 'phase' | 'currentStage'> | null | undefined,
  sheetTotal: number,
): boolean {
  if (!state) return false;
  return state.phase === 'TRANSICAO' || (state.phase === 'ETAPA' && state.currentStage > sheetTotal);
}

/** "Mini-bloco X de Y" / "Drop X de Y" da etapa em execução/a seguir. */
export function intensiveStagesLabel(state: Pick<IntensiveStagesState, 'techniqueCode' | 'currentStage' | 'totalStages'>): string {
  return intensiveStepLabel(state.techniqueCode, Math.min(state.currentStage, state.totalStages), state.totalStages);
}

/** Pausa vencida com a tela fechada avança UMA vez (drop set); etapa guiada espera o toque. */
export function normalizeIntensiveStages(state: IntensiveStagesState, now: number): IntensiveStagesState {
  if (isGuidedStageTechnique(state.techniqueCode)) return state;
  if ((state.phase === 'TRANSICAO' || state.phase === 'PAUSA_INICIAL') && state.pause && state.pause.endsAt <= now) return nextStage(state, now);
  return state;
}

function isStoredStages(value: unknown): value is IntensiveStagesState {
  if (!value || typeof value !== 'object') return false;
  const state = value as Partial<IntensiveStagesState>;
  return (
    state.version === INTENSIVE_BLOCK_VERSION &&
    typeof state.techniqueCode === 'string' &&
    typeof state.currentStage === 'number' &&
    typeof state.totalStages === 'number' &&
    (INTENSIVE_STAGE_PHASES as readonly string[]).includes(String(state.phase)) &&
    Array.isArray(state.records)
  );
}

/**
 * Estado das etapas a partir do snapshot local + linhas da técnica no servidor
 * (`technique_code` + `anchor_set_number`). Com snapshot desta técnica e
 * âncora: confirma a gravação pela `client_key`/`set_number` e mantém as
 * edições não enviadas e a pausa (vencida: ver `normalizeIntensiveStages`). Sem
 * snapshot: reconstrói a posição pelas linhas gravadas. Etapa guiada: o total
 * maior que o da ficha (mini-bloco extra) é preservado. Não há snapshot de etapa no
 * formato antigo (a pausa vivia no componente): nada a migrar.
 */
export function reconcileIntensiveStages(params: {
  stored: unknown;
  profile: Pick<IntensiveProfile, 'techniqueCode' | 'initialReps' | 'targetRpe'>;
  anchorSetNumber: number | null;
  totalStages: number;
  serverSets: ReadonlyArray<IntensiveServerSet>;
  now: number;
  /** Ver `createIntensiveStages`; só vale sem snapshot e sem etapa no servidor. */
  initialPauseSeconds?: number | null;
  initialPauseStartedAt?: number | null;
}): IntensiveStagesState {
  const { profile, now } = params;
  const base = createIntensiveStages({ ...params, now });
  const server = params.serverSets
    .filter(
      (set) =>
        !isWorkingSetType(set.set_type) &&
        set.anchor_set_number === params.anchorSetNumber &&
        set.technique_code === profile.techniqueCode,
    )
    .sort((a, b) => a.set_number - b.set_number);
  const stored = params.stored;
  const guided = isGuidedStageTechnique(profile.techniqueCode);
  if (isStoredStages(stored) && stored.techniqueCode === profile.techniqueCode && stored.anchorSetNumber === params.anchorSetNumber) {
    const records = stored.records.map((value) => {
      const record = migrateRecord(value) ?? (value as IntensiveSetRecord);
      const hit = server.find((set) => (set.client_key && set.client_key === record.clientKey) || set.set_number === record.setNumber);
      return hit ? confirmFromServer(record, hit) : record;
    });
    const totalStages = guided ? Math.max(base.totalStages, stored.totalStages) : base.totalStages;
    return normalizeIntensiveStages({ ...stored, totalStages, initial: base.initial, records }, now);
  }
  if (server.length === 0) return normalizeIntensiveStages(base, now);
  const records = server.map((set, i) => recordFromServer(set, i + 1));
  const totalStages = guided ? Math.max(base.totalStages, records.length) : base.totalStages;
  return nextStage({ ...base, totalStages, records, currentStage: records.length + 1 }, now);
}

// ---------------------------------------------------------------------------
// Ajuste rápido na unidade exibida
// ---------------------------------------------------------------------------

/**
 * Carga planejada (kg) depois do ajuste `action`: converte a carga e o passo
 * do equipamento para a unidade exibida (`weight-units.ts`), aplica o espelho
 * do dono (`session_loads.quick_load_adjust`) e volta para kg.
 */
export function quickAdjustPlannedKg(params: {
  plannedKg: number;
  unit: WeightUnit;
  loadIncrementKg: number | null | undefined;
  action: QuickAdjustAction;
}): number {
  const step = loadStepperStep(params.unit, params.loadIncrementKg);
  const shown = fromKg(params.plannedKg, params.unit);
  return toKg(mirrorQuickLoadAdjust(shown, step, params.action), params.unit);
}

export type QuickAdjustOption = { action: QuickAdjustAction; label: string; accessibleLabel: string };

/** Botões do ajuste rápido, na ordem do backend, com o rótulo na unidade exibida. */
export function quickAdjustOptions(unit: WeightUnit, loadIncrementKg: number | null | undefined): QuickAdjustOption[] {
  const step = loadStepperStep(unit, loadIncrementKg);
  return QUICK_ADJUST_ACTIONS.map((action) => {
    const factor = quickAdjustFactor(action);
    if (factor == null) {
      return { action, label: `−${step} ${unit}`, accessibleLabel: `Reduzir ${step} ${unit}` };
    }
    const percent = Math.round((1 - factor) * 100);
    return { action, label: `−${percent}%`, accessibleLabel: `Reduzir ${percent}%` };
  });
}

// Convenções em que o número registrado vale por unidade do implemento (o
// rótulo acompanha a carga). `total`/ausente não ganha rótulo.
const PER_UNIT_LOAD_LABELS: Partial<Record<LoadConvention, string>> = {
  per_side: 'por lado',
  per_dumbbell: 'por halter',
};

export function intensiveLoadConventionSuffix(convention: string | null | undefined): string | null {
  if (!convention) return null;
  return PER_UNIT_LOAD_LABELS[convention as LoadConvention] ?? null;
}

// ---------------------------------------------------------------------------
// Snapshot local
// ---------------------------------------------------------------------------

export const INTENSIVE_INTERRUPTED_SAVE = 'envio interrompido; toque em "Tentar de novo"';

/** Registro "gravando" sem resposta (página fechada) vira erro visível; a nova tentativa reusa a `client_key`. */
function interruptSaving(record: IntensiveSetRecord): IntensiveSetRecord {
  return record.sync === 'saving' ? { ...record, sync: 'error', error: INTENSIVE_INTERRUPTED_SAVE } : record;
}

/**
 * `intensive_blocks` do localStorage -> estado por `workout_plan_exercise_id`
 * (v1 migrado por `migrateIntensiveBlock`; inválido some). As edições não
 * enviadas continuam marcadas e voltam no `intensiveOutbox`.
 */
export function restoreIntensiveBlocks(raw: unknown): Record<number, IntensiveBlockState> {
  if (!raw || typeof raw !== 'object') return {};
  const result: Record<number, IntensiveBlockState> = {};
  for (const [key, value] of Object.entries(raw as Record<string, unknown>)) {
    const id = Number(key);
    const state = Number.isFinite(id) ? migrateIntensiveBlock(value) : null;
    if (!state) continue;
    result[id] = { ...state, records: state.records.map(interruptSaving) };
  }
  return result;
}

/** Snapshot das etapas (chave livre, ex. `intensiveApplicationKey` sem o índice) -> estado; inválido some. */
export function restoreIntensiveStages(raw: unknown): Record<string, IntensiveStagesState> {
  if (!raw || typeof raw !== 'object') return {};
  const result: Record<string, IntensiveStagesState> = {};
  for (const [key, value] of Object.entries(raw as Record<string, unknown>)) {
    if (!isStoredStages(value)) continue;
    const records = value.records.map(migrateRecord);
    if (records.some((record) => record == null)) continue;
    result[key] = { ...value, records: (records as IntensiveSetRecord[]).map(interruptSaving) };
  }
  return result;
}
