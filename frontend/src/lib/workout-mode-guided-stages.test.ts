// Etapas guiadas (#701): rest-pause e família além da falha. A pausa vencida
// espera o toque, o registro nasce com o lançado e o rest-pause aceita mais um
// mini-bloco. A pausa inicial vem do espelho do motor, nunca escrita aqui.
import { describe, expect, it } from 'vitest';

import { FALLBACK_ADVANCED_TECHNIQUES, getAdvancedTechniqueApplicationNoun } from './advanced-techniques';
import motorConstants from './motor-constants.generated.json';
import {
  createIntensiveStages,
  intensiveOutbox,
  intensiveStageRecordPayload,
  intensiveStagesCanAdd,
  intensiveStagesHoldItem,
  intensiveStagesLabel,
  intensiveStagesReady,
  intensiveStagesReducer,
  normalizeIntensiveStages,
  reconcileIntensiveStages,
  resolveIntensiveProfile,
  restoreIntensiveStages,
  type IntensiveProfile,
  type IntensiveStagesEvent,
  type IntensiveStagesState,
} from './workout-mode-intensive';
import { pendingSetLabels } from './workout-mode-pending-reps';

const T0 = Date.parse('2026-12-29T12:00:00Z');
const INITIAL = motorConstants.time_estimate.rest_pause_initial_pause_seconds;
const PAUSE = 60;
const LATER = T0 + 24 * 3600 * 1000;
const BEYOND_FAILURE = ['partial_reps', 'forced_reps', 'negative_reps', 'cheat_reps'];

function profileOf(techniqueCode: string, pauseSeconds: number | null = PAUSE): IntensiveProfile {
  const profile = resolveIntensiveProfile({
    techniqueCode,
    catalog: FALLBACK_ADVANCED_TECHNIQUES,
    parameters: { technique_code: techniqueCode, target_rpe: 10, pause_seconds: pauseSeconds },
    plannedSetsCount: 3,
    itemRestSeconds: 90,
  });
  if (!profile) throw new Error(`perfil esperado: ${techniqueCode}`);
  return profile;
}

function start(profile: IntensiveProfile, totalStages: number): IntensiveStagesState {
  return createIntensiveStages({
    profile,
    anchorSetNumber: 4,
    totalStages,
    now: T0,
    initialPauseSeconds: profile.initialPauseSeconds,
  });
}

function run(state: IntensiveStagesState, ...events: IntensiveStagesEvent[]): IntensiveStagesState {
  return events.reduce(intensiveStagesReducer, state);
}

const confirm = (now: number): IntensiveStagesEvent => ({ type: 'CONFIRM_STAGE', now });
const addStage = (now: number): IntensiveStagesEvent => ({ type: 'ADD_STAGE', now, pauseSeconds: PAUSE });
const complete = (
  i: number,
  now: number,
  launched: { reps?: number | null; rpe?: number | null; weightKg?: number | null } = { reps: 4 },
): IntensiveStagesEvent => ({
  type: 'COMPLETE_STAGE',
  clientKey: `e${i}`,
  setNumber: 4 + i,
  now,
  planned: { kg: 50, source: null },
  pauseSeconds: PAUSE,
  ...launched,
});

/** Snapshot como o localStorage devolve. */
function reload(state: IntensiveStagesState): IntensiveStagesState {
  return restoreIntensiveStages(JSON.parse(JSON.stringify({ x: state }))).x;
}

function reconcile(
  stored: IntensiveStagesState | null,
  profile: IntensiveProfile,
  totalStages: number,
  now: number,
  serverSets: Parameters<typeof reconcileIntensiveStages>[0]['serverSets'] = [],
): IntensiveStagesState {
  return reconcileIntensiveStages({ stored, profile, anchorSetNumber: 4, totalStages, serverSets, now });
}

function serverStages(count: number, techniqueCode = 'rest_pause') {
  return Array.from({ length: count }, (_, i) => ({
    set_number: 5 + i,
    set_type: techniqueCode === 'rest_pause' ? 'rest_pause' : 'forced_rep',
    technique_code: techniqueCode,
    anchor_set_number: 4,
    reps: 3,
    client_key: `e${i + 1}`,
  }));
}

describe('perfil', () => {
  it('rest-pause: guiado, pausa inicial do motor e aceita mini-bloco extra', () => {
    expect(profileOf('rest_pause')).toMatchObject({ guidedStages: true, initialPauseSeconds: INITIAL, allowsExtraStage: true });
  });

  it.each(BEYOND_FAILURE)('%s: guiado, sem pausa inicial e sem etapa extra', (code) => {
    expect(profileOf(code)).toMatchObject({ guidedStages: true, initialPauseSeconds: 0, allowsExtraStage: false });
  });

  it('drop set não muda; bloco (FST-7, GVT) não tem etapas guiadas', () => {
    expect(profileOf('drop_set', 20)).toMatchObject({ guidedStages: false, initialPauseSeconds: 20, allowsExtraStage: false });
    expect(profileOf('drop_set', null)).toMatchObject({ guidedStages: false, initialPauseSeconds: 0 });
    for (const code of ['fst7', 'gvt']) {
      expect(profileOf(code)).toMatchObject({ guidedStages: false, initialPauseSeconds: 0, allowsExtraStage: false });
    }
  });
});

describe('espera pelo toque', () => {
  const profile = profileOf('rest_pause');

  it('pausa vencida não avança por evento nem por normalização: fica "pronta" até o toque', () => {
    const state = start(profile, 2);
    expect(intensiveStagesReady(state, T0 + INITIAL * 1000 - 1)).toBe(false);
    expect(run(state, { type: 'PAUSE_EXPIRED', now: LATER })).toBe(state);
    expect(normalizeIntensiveStages(state, LATER)).toBe(state);
    expect(intensiveStagesReady(state, T0 + INITIAL * 1000)).toBe(true);
    expect(run(state, confirm(LATER))).toMatchObject({ phase: 'ETAPA', currentStage: 1, pause: null });
  });

  it('app fechado durante a pausa e reaberto depois: continua pronta', () => {
    const state = run(start(profile, 2), confirm(T0), complete(1, T0 + 1000));
    const back = reconcile(reload(state), profile, 2, LATER);
    expect(back).toMatchObject({ phase: 'TRANSICAO', currentStage: 2, pause: state.pause });
    expect(intensiveStagesReady(back, LATER)).toBe(true);
  });

  it('snapshot antigo (registro com 10 reps, sem campo novo) no meio da pausa espera o toque', () => {
    const old = {
      version: 2, techniqueCode: 'rest_pause', anchorSetNumber: 4, totalStages: 3, currentStage: 2, phase: 'TRANSICAO',
      transitionKey: 'e1', pause: { key: 'e1', startedAt: T0, endsAt: T0 + PAUSE * 1000, totalSeconds: PAUSE },
      records: [{ index: 1, setNumber: 5, clientKey: 'e1', reps: 10, rpe: 10, weightKg: 50, plannedKg: 50, sync: 'saved', revision: 0, sentRevision: 0 }],
      adjustment: null, initial: { reps: 10, rpe: 10 }, phaseSince: T0,
    } as unknown as IntensiveStagesState;
    const back = reconcile(reload(old), profile, 3, LATER);
    expect(back).toMatchObject({ phase: 'TRANSICAO', totalStages: 3, currentStage: 2 });
    expect(back.records).toHaveLength(1);
    expect(intensiveStagesReady(back, LATER)).toBe(true);
    expect(run(back, confirm(LATER))).toMatchObject({ phase: 'ETAPA', currentStage: 2 });
  });
});

describe('registro na execução', () => {
  const profile = profileOf('rest_pause');
  const open = () => run(start(profile, 2), confirm(T0));

  it.each([undefined, null, 0, 0.5, -2, Number.NaN])('repetições %s: evento ignorado', (reps) => {
    const state = open();
    expect(run(state, complete(1, T0, { reps }))).toBe(state);
  });

  it('o registro nasce com o lançado e o POST sai certo e único', () => {
    const state = run(open(), complete(1, T0, { reps: 6, rpe: 8.5, weightKg: 45 }));
    expect(state.records[0]).toMatchObject({ reps: 6, rpe: 8.5, weightKg: 45, plannedKg: 50, revision: 0, sync: 'saving' });
    expect(intensiveOutbox(state)).toEqual([{ op: 'create', clientKey: 'e1', revision: 0 }]);
    expect(intensiveStageRecordPayload(state, state.records[0], { setType: 'rest_pause', restSeconds: PAUSE })).toMatchObject({
      reps: 6, rpe: 8.5, weight_kg: 45, planned_weight_kg: 50, reps_pending: false, client_key: 'e1',
    });
    const saved = run(state, { type: 'SAVE_OK', clientKey: 'e1', revision: 0 });
    expect(intensiveOutbox(saved)).toEqual([]);
    expect(intensiveOutbox(run(saved, { type: 'UPDATE_RECORD', clientKey: 'e1', reps: 7 }))).toEqual([
      { op: 'update', clientKey: 'e1', revision: 1 },
    ]);
  });

  it('sem RPE lançado vale o alvo; null grava sem RPE; sem carga, a planejada', () => {
    expect(run(open(), complete(1, T0)).records[0]).toMatchObject({ rpe: 10, weightKg: 50 });
    expect(run(open(), complete(1, T0, { reps: 4, rpe: null })).records[0].rpe).toBeNull();
  });

  it('offline: registro com envio pendente ou interrompido volta na fila com os valores lançados', () => {
    const state = run(open(), complete(1, T0, { reps: 6 }));
    const back = reconcile(reload(state), profile, 2, LATER);
    expect(back.records[0]).toMatchObject({ reps: 6, sync: 'error' });
    expect(intensiveOutbox(back)).toEqual([{ op: 'create', clientKey: 'e1', revision: 0 }]);
  });
});

describe('fim e mini-bloco extra (rest-pause)', () => {
  const profile = profileOf('rest_pause');
  const finished = () => run(start(profile, 2), confirm(T0), complete(1, T0), confirm(T0 + 1), complete(2, T0 + 2000));

  it('depois da última da ficha fica na transição, sem pausa, para concluir', () => {
    const state = finished();
    expect(state).toMatchObject({ phase: 'TRANSICAO', pause: null, currentStage: 3, totalStages: 2 });
    expect(intensiveStagesCanAdd(state)).toBe(true);
    expect(intensiveStagesReady(state, LATER)).toBe(false);
    expect(intensiveStagesHoldItem(state, 2)).toBe(true);
    const done = run(state, confirm(T0 + 3000));
    expect(done.phase).toBe('CONCLUIDA');
    expect(intensiveStagesHoldItem(done, 2)).toBe(false);
  });

  it('mais um mini-bloco: pausa contada do fim da execução; dois toques seguidos somam um só', () => {
    const now = T0 + 20_000;
    const state = run(finished(), addStage(now));
    expect(state).toMatchObject({
      phase: 'TRANSICAO', totalStages: 3, currentStage: 3, phaseSince: now,
      pause: { key: 'e2', startedAt: T0 + 2000, endsAt: T0 + 2000 + PAUSE * 1000 },
    });
    expect(run(state, addStage(now + 1))).toBe(state);
    expect(intensiveStagesCanAdd(state)).toBe(false);
    expect(intensiveStagesReady(state, now)).toBe(false);
    expect(intensiveStagesHoldItem(state, 2)).toBe(true);
  });

  it('pausa já vencida ao pedir: já está pronta; e pode repetir', () => {
    let state = run(finished(), addStage(LATER));
    expect(intensiveStagesReady(state, LATER)).toBe(true);
    state = run(state, confirm(LATER));
    expect(intensiveStagesLabel(state)).toBe('Mini-bloco 3 de 3');
    expect(intensiveStagesHoldItem(state, 2)).toBe(true);
    state = run(state, complete(3, LATER), addStage(LATER + 1));
    expect(state).toMatchObject({ totalStages: 4, currentStage: 4 });
  });

  it('etapa extra gravada e recarregada preserva total, posição e registros', () => {
    const state = run(finished(), addStage(T0 + 3000), confirm(T0 + 4000), complete(3, T0 + 5000));
    const back = reconcile(reload(state), profile, 2, LATER, serverStages(3));
    expect(back).toMatchObject({ phase: 'TRANSICAO', totalStages: 3, currentStage: 4 });
    expect(back.records.map((record) => [record.clientKey, record.sync])).toEqual([['e1', 'saved'], ['e2', 'saved'], ['e3', 'saved']]);
    const running = reconcile(reload(run(finished(), addStage(T0 + 3000), confirm(T0 + 4000))), profile, 2, LATER);
    expect(running).toMatchObject({ phase: 'ETAPA', totalStages: 3, currentStage: 3 });
  });

  it('pular a etapa extra em execução conclui', () => {
    const state = run(finished(), addStage(T0 + 3000), confirm(T0 + 4000), { type: 'SKIP_STAGE', now: T0 + 5000 });
    expect(state.phase).toBe('CONCLUIDA');
    expect(intensiveStagesHoldItem(state, 2)).toBe(false);
  });

  it('sem snapshot, mais linhas no servidor que a ficha: nada some nem duplica', () => {
    const state = reconcile(null, profile, 2, LATER, serverStages(3));
    expect(state).toMatchObject({ phase: 'CONCLUIDA', totalStages: 3, currentStage: 4 });
    expect(state.records.map((record) => record.clientKey)).toEqual(['e1', 'e2', 'e3']);
    expect(intensiveStagesLabel(state)).toBe('Mini-bloco 3 de 3');
  });

  it('etapa em execução dentro da ficha não segura o item ("Encerrar técnica" com envio pendente)', () => {
    const state = run(start(profile, 3), confirm(T0), complete(1, T0), confirm(T0 + 1));
    expect(intensiveStagesHoldItem(state, 3)).toBe(false);
    expect(intensiveStagesHoldItem(undefined, 3)).toBe(false);
  });
});

describe('parciais × 2 (família além da falha)', () => {
  const profile = profileOf('partial_reps');

  it('a 1ª abre na hora, há intervalo entre elas e a última conclui direto', () => {
    let state = start(profile, 2);
    expect(state).toMatchObject({ phase: 'ETAPA', pause: null });
    expect(intensiveStagesLabel(state)).toBe('Série parcial 1 de 2');
    state = run(state, complete(1, T0));
    expect(state).toMatchObject({ phase: 'TRANSICAO', pause: { totalSeconds: PAUSE } });
    expect(run(state, { type: 'PAUSE_EXPIRED', now: LATER })).toBe(state);
    expect(intensiveStagesReady(state, LATER)).toBe(true);
    state = run(state, confirm(LATER));
    expect(intensiveStagesLabel(state)).toBe('Série parcial 2 de 2');
    state = run(state, complete(2, LATER));
    expect(state).toMatchObject({ phase: 'CONCLUIDA', transitionKey: null, pause: null, currentStage: 3 });
    expect(state.records).toHaveLength(2);
    expect(intensiveOutbox(state)).toHaveLength(2);
    expect(intensiveStagesCanAdd(state)).toBe(false);
    expect(run(state, addStage(LATER))).toBe(state);
  });

  it('sem snapshot e com linhas no servidor, sem perder nem duplicar', () => {
    const state = reconcile(null, profile, 2, LATER, serverStages(3, 'partial_reps'));
    expect(state).toMatchObject({ phase: 'CONCLUIDA', totalStages: 3 });
    expect(state.records).toHaveLength(3);
  });

  it('o rótulo da série pendente usa o nome novo', () => {
    const labels = pendingSetLabels([
      { set_number: 4, set_type: 'working' },
      { set_number: 5, set_type: 'forced_rep', technique_code: 'partial_reps', anchor_set_number: 4 },
    ]);
    expect(labels.get(5)).toBe('série 1 · série parcial 1');
  });

  it('só as parciais mudam de nome na família', () => {
    expect(BEYOND_FAILURE.map(getAdvancedTechniqueApplicationNoun)).toEqual([
      'Série parcial', 'Repetição extra', 'Repetição extra', 'Repetição extra',
    ]);
  });
});
