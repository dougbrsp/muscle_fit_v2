// Modo Intensivo (#366): GVT no bloco novo, etapas de rest-pause e drop set
// (estado próprio, pausa por instantes, registro editável por etapa) e a
// família "além da falha". Pausa, RPE-alvo e carga do drop vêm da prescrição
// ou do dono (`techniqueApplicationLoad`); nada de número de regra aqui.
import { describe, expect, it } from 'vitest';

import { FALLBACK_ADVANCED_TECHNIQUES, getAdvancedTechniqueSetType } from './advanced-techniques';
import motorConstants from './motor-constants.generated.json';
import { SET_LOGGER_FALLBACK_REPS } from './prescription-defaults';
import {
  createIntensiveBlock,
  createIntensiveStages,
  initialPauseKey,
  intensiveApplicationKey,
  intensiveBlockLabel,
  intensiveExtraRepsEnabled,
  intensiveExtraRepsPayload,
  intensiveOutbox,
  intensiveReducer,
  intensiveRestSeconds,
  intensiveStageRecordPayload,
  intensiveStagePauseRemainingSeconds,
  intensiveStagePlannedLoad,
  intensiveStageTransitionRecord,
  intensiveStagesInitialPause,
  intensiveStagesLabel,
  intensiveStagesReducer,
  intensiveStretchMessage,
  intensiveTapAllowed,
  INTENSIVE_SCREEN_SWAP_GUARD_MS,
  isIntensiveBlockProfile,
  isTechniqueStageProfile,
  reconcileIntensiveStages,
  resolveIntensiveProfile,
  restoreIntensiveStages,
  type IntensiveBlockState,
  type IntensiveEvent,
  type IntensiveProfile,
  type IntensiveStagesEvent,
  type IntensiveStagesState,
} from './workout-mode-intensive';
import type { StoredWorkoutModeSession } from './workout-mode-types';
import { buildAdvancedExerciseCounters } from './workout-mode-advanced-counters';
import { advancedStageOf } from './workout-mode-advanced-stage';
import { techniqueApplicationLoad } from './workout-mode-load-suggestions';
import { isAdvancedExerciseDone } from './workout-mode-plan-flow';

const T0 = Date.parse('2026-11-29T12:00:00Z');
const GVT_SETS = motorConstants.technique_accounting.sets_only_default_sets.gvt;

function profileOf(
  techniqueCode: string,
  overrides: Partial<Parameters<typeof resolveIntensiveProfile>[0]> = {},
): IntensiveProfile {
  const profile = resolveIntensiveProfile({
    techniqueCode,
    catalog: FALLBACK_ADVANCED_TECHNIQUES,
    parameters: { technique_code: techniqueCode, target_rpe: 9 },
    plannedSetsCount: 4,
    itemRestSeconds: 90,
    ...overrides,
  });
  if (!profile) throw new Error(`perfil esperado: ${techniqueCode}`);
  return profile;
}

function runBlock(state: IntensiveBlockState, ...events: IntensiveEvent[]): IntensiveBlockState {
  return events.reduce(intensiveReducer, state);
}

function runStages(state: IntensiveStagesState, ...events: IntensiveStagesEvent[]): IntensiveStagesState {
  return events.reduce(intensiveStagesReducer, state);
}

describe('GVT: mesmo bloco do FST-7, sem mensagem de alongamento', () => {
  const profile = profileOf('gvt', { plannedSetsCount: null, parameters: { technique_code: 'gvt' } });

  it('séries do catálogo/espelho e descanso do item', () => {
    expect(profile).toMatchObject({ stageKind: 'working_block', totalSets: GVT_SETS, restBetween: { kind: 'item_rest', seconds: 90 } });
    expect(intensiveStretchMessage(profile, 'Quadríceps')).toBeNull();
  });

  it('percorre o bloco inteiro: iniciar descanso, zerar, próxima série; a última vai para a revisão', () => {
    let state = runBlock(createIntensiveBlock(profile, 60, T0), { type: 'START', now: T0 });
    let now = T0;
    for (let i = 1; i <= GVT_SETS; i += 1) {
      expect(intensiveBlockLabel(state)).toBe(`Série ${i} de ${GVT_SETS}`);
      now += 30_000;
      state = runBlock(state, { type: 'START_REST', clientKey: `g${i}`, setNumber: i, now, restSeconds: intensiveRestSeconds(profile) });
      if (i < GVT_SETS) state = runBlock(state, { type: 'REST_EXPIRED', now: state.rest!.endsAt });
    }
    expect(state.records).toHaveLength(GVT_SETS);
    expect(state.records.every((r) => r.reps === SET_LOGGER_FALLBACK_REPS && r.rpe === null)).toBe(true);
    expect(state.phase).toBe('REGISTRO_PENDENTE');
  });
});

describe('rest-pause: mini-blocos com a pausa prescrita', () => {
  const profile = profileOf('rest_pause', { parameters: { technique_code: 'rest_pause', pause_seconds: 15, target_rpe: 10 } });
  const stages = () => createIntensiveStages({ profile, anchorSetNumber: 4, totalStages: 3, now: T0 });
  const pause = intensiveRestSeconds(profile);
  const complete = (i: number, now: number, kg = 50): IntensiveStagesEvent => ({
    type: 'COMPLETE_STAGE',
    clientKey: `rp${i}`,
    setNumber: 4 + i,
    now,
    planned: { kg, source: null },
    pauseSeconds: pause,
  });

  it('perfil de etapas com a pausa da prescrição e carga constante', () => {
    expect(isTechniqueStageProfile(profile)).toBe(true);
    expect(profile).toMatchObject({ restBetween: { kind: 'technique_pause', seconds: 15 }, loadConstant: true });
    expect(intensiveStretchMessage(profile, 'Peitoral')).toBeNull();
  });

  it('"Mini-bloco X de Y": registra com os iniciais, pausa por instantes e avança ao zerar uma vez', () => {
    let state = stages();
    expect(intensiveStagesLabel(state)).toBe('Mini-bloco 1 de 3');
    state = runStages(state, complete(1, T0));
    expect(state.phase).toBe('TRANSICAO');
    expect(intensiveStageTransitionRecord(state)).toMatchObject({ clientKey: 'rp1', reps: SET_LOGGER_FALLBACK_REPS, rpe: 10, weightKg: 50 });
    expect(intensiveStagePauseRemainingSeconds(state, T0 + 1)).toBe(pause);
    expect(runStages(state, { type: 'PAUSE_EXPIRED', now: T0 + pause * 1000 - 1 })).toBe(state);
    const next = runStages(state, { type: 'PAUSE_EXPIRED', now: T0 + pause * 1000, restKey: 'rp1' });
    expect(next).toMatchObject({ phase: 'ETAPA', currentStage: 2, pause: null });
    expect(intensiveStagesLabel(next)).toBe('Mini-bloco 2 de 3');
    expect(runStages(next, { type: 'PAUSE_EXPIRED', now: T0 + pause * 2000 })).toBe(next);
  });

  it('RPE e reps editados na pausa ficam na etapa certa e no POST da etapa', () => {
    let state = runStages(stages(), complete(1, T0));
    state = runStages(state, { type: 'UPDATE_RECORD', clientKey: 'rp1', reps: 4, rpe: 9.5 });
    state = runStages(state, { type: 'PAUSE_EXPIRED', now: T0 + pause * 1000 });
    state = runStages(state, complete(2, T0 + pause * 1000 + 10_000));
    expect(state.records.map((r) => [r.index, r.reps, r.rpe])).toEqual([[1, 4, 9.5], [2, SET_LOGGER_FALLBACK_REPS, 10]]);
    expect(intensiveStageRecordPayload(state, state.records[0], { setType: getAdvancedTechniqueSetType('rest_pause'), restSeconds: pause })).toMatchObject({
      set_type: 'rest_pause',
      technique_code: 'rest_pause',
      anchor_set_number: 4,
      reps: 4,
      rpe: 9.5,
      reps_pending: false,
      client_key: 'rp1',
    });
  });

  it('"Concluir" repetido não grava etapa extra; a última etapa espera a confirmação e conclui', () => {
    let state = runStages(stages(), complete(1, T0));
    expect(runStages(state, complete(1, T0 + 1))).toBe(state);
    state = runStages(state, { type: 'CONFIRM_STAGE', now: T0 + 2 }, complete(2, T0 + 3), { type: 'CONFIRM_STAGE', now: T0 + 4 }, complete(3, T0 + 5));
    expect(state).toMatchObject({ phase: 'TRANSICAO', pause: null });
    state = runStages(state, { type: 'CONFIRM_STAGE', now: T0 + 6 });
    expect(state.phase).toBe('CONCLUIDA');
    expect(state.records).toHaveLength(3);
    expect(intensiveTapAllowed(state, T0 + 6 + INTENSIVE_SCREEN_SWAP_GUARD_MS - 1)).toBe(false);
  });

  it('carga constante: a etapa seguinte repete a carga executada (ajuste do registro vale)', () => {
    let state = runStages(stages(), complete(1, T0));
    state = runStages(state, { type: 'UPDATE_RECORD', clientKey: 'rp1', weightKg: 45 }, { type: 'CONFIRM_STAGE', now: T0 + 1 });
    const key = intensiveApplicationKey('item', 4, 2);
    expect(intensiveStagePlannedLoad(state, { profile, protocolKg: 50, key })).toEqual({ kg: 45, source: null });
  });

  it('retomada: pausa e edição não enviada sobrevivem a recarregar; pausa vencida avança uma vez', () => {
    let state = runStages(stages(), complete(1, T0), { type: 'SAVE_OK', clientKey: 'rp1', revision: 0 });
    state = runStages(state, { type: 'UPDATE_RECORD', clientKey: 'rp1', rpe: 8 });
    const stored = restoreIntensiveStages(JSON.parse(JSON.stringify({ x: state }))).x;
    const reconcile = (now: number) =>
      reconcileIntensiveStages({ stored, profile, anchorSetNumber: 4, totalStages: 3, serverSets: [], now });
    const mid = reconcile(T0 + 1000);
    expect(mid).toMatchObject({ phase: 'TRANSICAO', pause: state.pause });
    expect(intensiveOutbox(mid)).toEqual([{ op: 'update', clientKey: 'rp1', revision: 1 }]);
    const late = reconcile(T0 + pause * 1000 * 10);
    expect(late).toMatchObject({ phase: 'ETAPA', currentStage: 2 });
    expect(late.records).toHaveLength(1);
  });

  it('retomada só pelo servidor: posição pelas linhas da técnica ligadas à âncora', () => {
    const serverSets = [
      { set_number: 4, set_type: 'working', reps: 8 },
      { set_number: 5, set_type: 'rest_pause', technique_code: 'rest_pause', anchor_set_number: 4, reps: 3, client_key: 'rp1' },
    ];
    const state = reconcileIntensiveStages({ stored: null, profile, anchorSetNumber: 4, totalStages: 3, serverSets, now: T0 });
    expect(state).toMatchObject({ phase: 'ETAPA', currentStage: 2 });
    expect(intensiveStagesLabel(state)).toBe('Mini-bloco 2 de 3');
  });
});

describe('pular etapa (SKIP_STAGE): avança sem criar registro', () => {
  const profile = profileOf('rest_pause', { parameters: { technique_code: 'rest_pause', pause_seconds: 15, target_rpe: 10 } });
  const pause = intensiveRestSeconds(profile);
  const stages = () => createIntensiveStages({ profile, anchorSetNumber: 4, totalStages: 3, now: T0 });
  const complete = (i: number, now: number): IntensiveStagesEvent => ({
    type: 'COMPLETE_STAGE', clientKey: `rp${i}`, setNumber: 4 + i, now, planned: { kg: 50, source: null }, pauseSeconds: pause,
  });

  it('ETAPA: pula para a próxima sem registro; toque repetido (mesma fase/etapa) é ignorado', () => {
    const skip: IntensiveStagesEvent = { type: 'SKIP_STAGE', now: T0 + 1, phase: 'ETAPA', stage: 1 };
    const next = runStages(stages(), skip);
    expect(next).toMatchObject({ phase: 'ETAPA', currentStage: 2, records: [], pause: null, phaseSince: T0 + 1 });
    expect(intensiveStagesLabel(next)).toBe('Mini-bloco 2 de 3');
    expect(runStages(next, skip)).toBe(next);
  });

  it('ETAPA: descarta o ajuste de carga da etapa pulada', () => {
    const key = intensiveApplicationKey('item', 4, 1);
    let state = runStages(stages(), { type: 'ADJUST_STAGE_LOAD', key, base: { kg: 50, source: null }, kg: 45, source: 'manual' });
    expect(state.adjustment).not.toBeNull();
    state = runStages(state, { type: 'SKIP_STAGE', now: T0 + 1 });
    expect(state.adjustment).toBeNull();
  });

  it('TRANSICAO: segue para a próxima etapa mantendo o registro e a edição não enviada', () => {
    const state = runStages(stages(), complete(1, T0), { type: 'UPDATE_RECORD', clientKey: 'rp1', rpe: 8 });
    const skip: IntensiveStagesEvent = { type: 'SKIP_STAGE', now: T0 + 2, phase: 'TRANSICAO', stage: 2 };
    const next = runStages(state, skip);
    expect(next).toMatchObject({ phase: 'ETAPA', currentStage: 2, pause: null, transitionKey: null });
    expect(next.records).toEqual(state.records);
    expect(intensiveOutbox(next)).toEqual(intensiveOutbox(state));
    expect(runStages(next, skip)).toBe(next);
  });

  it('última etapa: pular conclui; CONCLUIDA ignora', () => {
    let state = runStages(stages(), complete(1, T0), { type: 'CONFIRM_STAGE', now: T0 + 1 }, complete(2, T0 + 2), { type: 'CONFIRM_STAGE', now: T0 + 3 });
    expect(state).toMatchObject({ phase: 'ETAPA', currentStage: 3 });
    state = runStages(state, { type: 'SKIP_STAGE', now: T0 + 4 });
    expect(state).toMatchObject({ phase: 'CONCLUIDA', currentStage: 4 });
    expect(state.records.map((r) => r.clientKey)).toEqual(['rp1', 'rp2']);
    expect(intensiveStagesLabel(state)).toBe('Mini-bloco 3 de 3');
    expect(runStages(state, { type: 'SKIP_STAGE', now: T0 + 5 })).toBe(state);
  });
});

describe('rest-pause: pausa prescrita antes do 1º mini-bloco', () => {
  const profile = profileOf('rest_pause', { parameters: { technique_code: 'rest_pause', pause_seconds: 15, target_rpe: 10 } });
  const pause = intensiveRestSeconds(profile);
  const key = initialPauseKey(4);
  const stages = () => createIntensiveStages({ profile, anchorSetNumber: 4, totalStages: 3, now: T0, initialPauseSeconds: pause });

  it('começa na PAUSA_INICIAL sem registro editável; expira uma vez para a etapa 1', () => {
    const state = stages();
    expect(state).toMatchObject({ phase: 'PAUSA_INICIAL', currentStage: 1, transitionKey: null, records: [] });
    expect(intensiveStagesInitialPause(state)).toEqual({ key, startedAt: T0, endsAt: T0 + pause * 1000, totalSeconds: pause });
    expect(intensiveStageTransitionRecord(state)).toBeNull();
    expect(intensiveStagePauseRemainingSeconds(state, T0 + 1)).toBe(pause);
    expect(intensiveStagesLabel(state)).toBe('Mini-bloco 1 de 3');
    expect(runStages(state, { type: 'PAUSE_EXPIRED', now: T0 + pause * 1000 - 1 })).toBe(state);
    expect(runStages(state, { type: 'PAUSE_EXPIRED', now: T0 + pause * 1000, restKey: 'outra' })).toBe(state);
    const next = runStages(state, { type: 'PAUSE_EXPIRED', now: T0 + pause * 1000, restKey: key });
    expect(next).toMatchObject({ phase: 'ETAPA', currentStage: 1, pause: null });
    expect(intensiveStagesInitialPause(next)).toBeNull();
    expect(runStages(next, { type: 'PAUSE_EXPIRED', now: T0 + pause * 2000, restKey: key })).toBe(next);
  });

  it('confirmar ou pular a pausa leva à etapa 1 (sem pular a etapa); Concluir na pausa é ignorado', () => {
    const state = stages();
    expect(runStages(state, { type: 'CONFIRM_STAGE', now: T0 + 1 })).toMatchObject({ phase: 'ETAPA', currentStage: 1 });
    const skip: IntensiveStagesEvent = { type: 'SKIP_STAGE', now: T0 + 1, phase: 'PAUSA_INICIAL', stage: 1 };
    const skipped = runStages(state, skip);
    expect(skipped).toMatchObject({ phase: 'ETAPA', currentStage: 1, records: [] });
    expect(runStages(skipped, skip)).toBe(skipped);
    const completeEarly: IntensiveStagesEvent = {
      type: 'COMPLETE_STAGE', clientKey: 'rp1', setNumber: 5, now: T0 + 1, planned: { kg: 50, source: null }, pauseSeconds: pause,
    };
    expect(runStages(state, completeEarly)).toBe(state);
  });

  it('retomada: pausa em curso sobrevive a recarregar; vencida avança uma vez; sem snapshot conta do fim da âncora', () => {
    const stored = restoreIntensiveStages(JSON.parse(JSON.stringify({ x: stages() }))).x;
    const reconcile = (now: number) => reconcileIntensiveStages({ stored, profile, anchorSetNumber: 4, totalStages: 3, serverSets: [], now });
    expect(reconcile(T0 + 1000)).toMatchObject({ phase: 'PAUSA_INICIAL', pause: stored.pause });
    const late = reconcile(T0 + pause * 1000 * 10);
    expect(late).toMatchObject({ phase: 'ETAPA', currentStage: 1, records: [] });
    expect(intensiveStagesReducer(late, { type: 'PAUSE_EXPIRED', now: T0 + pause * 1000 * 11 })).toBe(late);
    const fresh = (now: number) =>
      reconcileIntensiveStages({
        stored: null, profile, anchorSetNumber: 4, totalStages: 3, serverSets: [], now, initialPauseSeconds: pause, initialPauseStartedAt: T0,
      });
    expect(fresh(T0 + 1000)).toMatchObject({ phase: 'PAUSA_INICIAL', pause: { startedAt: T0, endsAt: T0 + pause * 1000 } });
    expect(fresh(T0 + pause * 1000)).toMatchObject({ phase: 'ETAPA', currentStage: 1 });
  });

  it('drop set sem pausa configurada: sem pausa inicial; zero etapas conclui', () => {
    const dropSet = profileOf('drop_set', { parameters: { technique_code: 'drop_set', target_rpe: 9 } });
    const state = createIntensiveStages({ profile: dropSet, anchorSetNumber: 3, totalStages: 2, now: T0, initialPauseSeconds: intensiveRestSeconds(dropSet) });
    expect(state).toMatchObject({ phase: 'ETAPA', currentStage: 1, pause: null });
    const none = createIntensiveStages({ profile, anchorSetNumber: 4, totalStages: 0, now: T0, initialPauseSeconds: pause });
    expect(none).toMatchObject({ phase: 'CONCLUIDA', pause: null });
  });
});

describe('sessão salva: intensive_stages', () => {
  const profile = profileOf('rest_pause', { parameters: { technique_code: 'rest_pause', pause_seconds: 15, target_rpe: 10 } });

  it('com o campo: restaura por String(workout_plan_exercise_id); sem o campo: vazio', () => {
    const stages = createIntensiveStages({ profile, anchorSetNumber: 4, totalStages: 3, now: T0, initialPauseSeconds: intensiveRestSeconds(profile) });
    const withStages: Pick<StoredWorkoutModeSession, 'intensive_stages'> = { intensive_stages: { '42': stages } };
    const restored = restoreIntensiveStages(JSON.parse(JSON.stringify(withStages)).intensive_stages);
    expect(restored['42']).toEqual(stages);
    const without: Pick<StoredWorkoutModeSession, 'intensive_stages'> = {};
    expect(restoreIntensiveStages(without.intensive_stages)).toEqual({});
  });
});

describe('drop set: carga do protocolo por drop, pausa só se configurada', () => {
  const noPause = profileOf('drop_set', { parameters: { technique_code: 'drop_set', target_rpe: 9 } });
  const withPause = profileOf('drop_set', { parameters: { technique_code: 'drop_set', target_rpe: 9 }, techniqueDurationSeconds: 10 });
  const protocolKg = (i: number) => techniqueApplicationLoad('drop_set', 80, i);

  it('sem "Pausa (segundos)" na ficha não há pausa; com ela, a da ficha', () => {
    expect(noPause.restBetween).toEqual({ kind: 'none' });
    expect(withPause.restBetween).toEqual({ kind: 'technique_pause', seconds: 10 });
    expect(noPause.loadConstant).toBe(false);
  });

  it('sem pausa: registro na transição e segue para o próximo drop ao confirmar; carga de cada drop preservada', () => {
    let state = createIntensiveStages({ profile: noPause, anchorSetNumber: 3, totalStages: 2, now: T0 });
    expect(intensiveStagesLabel(state)).toBe('Drop 1 de 2');
    for (const i of [1, 2]) {
      const key = intensiveApplicationKey('item', 3, i);
      const planned = intensiveStagePlannedLoad(state, { profile: noPause, protocolKg: protocolKg(i), key });
      expect(planned).toEqual({ kg: protocolKg(i), source: 'protocol' });
      state = runStages(state, {
        type: 'COMPLETE_STAGE', clientKey: `d${i}`, setNumber: 3 + i, now: T0 + i, planned, pauseSeconds: intensiveRestSeconds(noPause),
      });
      expect(state).toMatchObject({ phase: 'TRANSICAO', pause: null });
      state = runStages(state, { type: 'UPDATE_RECORD', clientKey: `d${i}`, rpe: 10 }, { type: 'CONFIRM_STAGE', now: T0 + i + 1 });
    }
    expect(state.phase).toBe('CONCLUIDA');
    expect(state.records.map((r) => [r.clientKey, r.weightKg, r.rpe])).toEqual([['d1', protocolKg(1), 10], ['d2', protocolKg(2), 10]]);
  });

  it('com pausa: contagem regressiva entre os drops', () => {
    let state = createIntensiveStages({ profile: withPause, anchorSetNumber: 3, totalStages: 2, now: T0 });
    state = runStages(state, {
      type: 'COMPLETE_STAGE', clientKey: 'd1', setNumber: 4, now: T0, planned: { kg: protocolKg(1), source: 'protocol' }, pauseSeconds: intensiveRestSeconds(withPause),
    });
    expect(state.pause).toEqual({ key: 'd1', startedAt: T0, endsAt: T0 + 10_000, totalSeconds: 10 });
    expect(runStages(state, { type: 'PAUSE_EXPIRED', now: T0 + 10_000 })).toMatchObject({ phase: 'ETAPA', currentStage: 2 });
  });

  it('ajuste manual da carga do drop vence o protocolo; desfazer volta ao protocolo', () => {
    const key = intensiveApplicationKey('item', 3, 1);
    const base = { kg: protocolKg(1), source: 'protocol' as const };
    let state = createIntensiveStages({ profile: noPause, anchorSetNumber: 3, totalStages: 2, now: T0 });
    state = runStages(state, { type: 'ADJUST_STAGE_LOAD', key, base, kg: 50, source: 'manual' });
    expect(intensiveStagePlannedLoad(state, { profile: noPause, protocolKg: protocolKg(1), key })).toEqual({ kg: 50, source: 'manual' });
    state = runStages(state, { type: 'UNDO_STAGE_LOAD', key });
    expect(intensiveStagePlannedLoad(state, { profile: noPause, protocolKg: protocolKg(1), key })).toEqual(base);
  });
});

describe('família "além da falha": reps extras com um toque', () => {
  const profile = profileOf('partial_reps', { plannedSetsCount: 2 });

  it('perfil de etapas (não é bloco) e reps extras só na última série', () => {
    expect(isIntensiveBlockProfile(profile)).toBe(false);
    expect(intensiveExtraRepsEnabled(profile, 1, 2)).toBe(false);
    expect(intensiveExtraRepsEnabled(profile, 2, 2)).toBe(true);
  });

  it('reps extras gravadas numa linha ligada à série; sem chave são ignoradas', () => {
    const state = runBlock(createIntensiveBlock(profile, 30, T0), {
      type: 'START_REST', clientKey: 'b1', setNumber: 1, now: T0, restSeconds: 0, extraReps: 2, extraClientKey: 'b1x',
    });
    expect(intensiveExtraRepsPayload(state.records[0], { techniqueCode: 'partial_reps', setType: 'forced_rep' })).toMatchObject({
      set_number: 2, anchor_set_number: 1, reps: 2, client_key: 'b1x',
    });
    const noKey = runBlock(createIntensiveBlock(profile, 30, T0), { type: 'START_REST', clientKey: 'b1', setNumber: 1, now: T0, restSeconds: 0, extraReps: 2 });
    expect(noKey.records[0].extraReps).toBeUndefined();
  });
});

describe('séries normais primeiro, etapas da técnica depois (partial_reps, rest_pause)', () => {
  type Case = { code: string; sets: number; applications: number; stageSetType: string };
  const CASES: Case[] = [
    { code: 'partial_reps', sets: 3, applications: 2, stageSetType: 'forced_rep' },
    { code: 'rest_pause', sets: 3, applications: 2, stageSetType: 'rest_pause' },
  ];
  const working = (n: number) => Array.from({ length: n }, () => ({ set_type: 'working' }));

  function stageAfter(c: Case, logged: Array<{ set_type?: string | null }>, skipped = 0) {
    const planExercise = {
      sets_count: c.sets,
      advanced_technique: c.code,
      advanced_technique_applications: c.applications,
    };
    const counters = buildAdvancedExerciseCounters({
      planExercise,
      loggedSets: logged,
      advancedMode: false,
      localProgress: { warmupDone: 0, feelerDone: 0, techniqueSkipped: skipped },
    });
    return {
      counters,
      stage: advancedStageOf({ advancedMode: false, planExercise: { ...planExercise, warmup_reps: null, feeler_set_reps: null }, counters }),
      done: isAdvancedExerciseDone(counters),
    };
  }

  for (const c of CASES) {
    describe(c.code, () => {
      const profile = profileOf(c.code, { plannedSetsCount: c.sets });

      it('o perfil NÃO é bloco Intensivo: a tela das séries é a normal', () => {
        expect(isIntensiveBlockProfile(profile)).toBe(false);
        expect(isTechniqueStageProfile(profile)).toBe(true);
      });

      it('as 3 séries de trabalho não têm etapa de técnica (tela normal "Série N de 3")', () => {
        for (const n of [0, 1, 2]) {
          const { stage, done } = stageAfter(c, working(n));
          expect(stage).toBeNull();
          expect(done).toBe(false);
        }
      });

      it('depois das 3 séries vêm as 2 aplicações, uma por etapa, e só então o exercício conclui', () => {
        const first = stageAfter(c, working(3));
        expect(first.counters.techniqueTarget).toBe(2);
        expect(first.stage).toEqual({ kind: 'technique', index: 1, total: 2 });
        expect(first.done).toBe(false);
        const second = stageAfter(c, [...working(3), { set_type: c.stageSetType }]);
        expect(second.stage).toEqual({ kind: 'technique', index: 2, total: 2 });
        const last = stageAfter(c, [...working(3), { set_type: c.stageSetType }, { set_type: c.stageSetType }]);
        expect(last.stage).toBeNull();
        expect(last.done).toBe(true);
      });

      it('retomada: a etapa deriva das séries gravadas; pular a última aplicação conclui', () => {
        expect(stageAfter(c, [...working(3), { set_type: c.stageSetType }]).stage).toMatchObject({ index: 2 });
        const skipped = stageAfter(c, [...working(3), { set_type: c.stageSetType }], 1);
        expect(skipped.stage).toBeNull();
        expect(skipped.done).toBe(true);
      });
    });
  }

  it('além da falha sem aplicações prescritas segue sem etapa (reps extras na última série)', () => {
    const counters = buildAdvancedExerciseCounters({
      planExercise: { sets_count: 3, advanced_technique: 'partial_reps', advanced_technique_applications: null },
      loggedSets: working(3),
      advancedMode: false,
    });
    expect(counters.techniqueTarget).toBe(0);
    expect(isAdvancedExerciseDone(counters)).toBe(true);
  });

  it('FST-7 e GVT seguem como bloco de séries e sem etapas de técnica', () => {
    for (const code of ['fst7', 'gvt']) {
      expect(isIntensiveBlockProfile(profileOf(code, { plannedSetsCount: 7 }))).toBe(true);
      const counters = buildAdvancedExerciseCounters({
        planExercise: { sets_count: 7, advanced_technique: code, advanced_technique_applications: 7 },
        loggedSets: [],
        advancedMode: false,
      });
      expect(counters.techniqueTarget).toBe(0);
    }
  });
});
