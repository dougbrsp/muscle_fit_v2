// #754: o que a tela compõe ao trocar de exercício (item da fila e aviso), nos dois caminhos.
import { describe, expect, it } from 'vitest';
import { optionalLoadDefault, setMeasureOf } from '@/lib/workout-mode-measures';
import {
  buildSyntheticContinuation,
  isMeasureUnconfirmed,
  isTechniqueRunning,
  suggestedTimedLoad,
  resolveContinuationMeasure,
  swappedQueueItem,
  syntheticExtraToPlanExercise,
} from '@/lib/workout-mode-plan-flow';
import type { WorkoutModeEquipmentOverride, WorkoutPlanExercise } from '@/lib/workout-mode-types';

const item: WorkoutPlanExercise = {
  workout_plan_exercise_id: 7,
  sequence: 1,
  exercise_name: 'Crucifixo',
  mapping_id: 12,
  sets_count: 3,
  reps_target: '10-15',
  feeler_set_reps: 5,
};
const plank: WorkoutPlanExercise = { ...item, reps_target: null, feeler_set_reps: null, measure: 'duration', duration_seconds_target: 60 };
const TIME = { measure: 'duration', duration_seconds_target: 45, time_window_seconds: null };
const REPS = { measure: 'reps', duration_seconds_target: null, time_window_seconds: null };

const swapTo = (mapping_id: number, item_measure?: WorkoutModeEquipmentOverride['item_measure']): WorkoutModeEquipmentOverride => ({
  mapping_id,
  equipment_link_id: 1,
  exercise_name: 'x',
  equipment_name: 'y',
  ...(item_measure === undefined ? {} : { item_measure }),
});

const continuation = (current: WorkoutPlanExercise, mapping_id: number) =>
  buildSyntheticContinuation({
    localId: -1,
    current,
    remainingSets: 2,
    choice: { exercise_name: 'x', mapping_id, equipment_link_id: 1, equipment_name: 'y' },
    targets: { reps_target: null, load_target: null, rpe_target: null },
    existingExtras: [],
  });

const measureOf = (value: WorkoutPlanExercise) => setMeasureOf(value).measure;

describe('item da fila com a troca antes da 1ª série', () => {
  it('repetições -> tempo e tempo -> repetições', () => {
    expect(setMeasureOf(swappedQueueItem(item, item, swapTo(22, TIME))).durationSecondsTarget).toBe(45);
    expect(measureOf(swappedQueueItem(plank, plank, swapTo(22, REPS)))).toBe('reps');
  });

  it('de volta à ficha, só equipamento, sessão salva antiga e sem troca: o próprio item', () => {
    for (const original of [item, plank]) {
      expect(swappedQueueItem(original, original, swapTo(12))).toBe(original);
      expect(swappedQueueItem(original, original, swapTo(12, null))).toBe(original);
      expect(swappedQueueItem(original, original, swapTo(22))).toBe(original);
      expect(swappedQueueItem(original, original, undefined)).toBe(original);
    }
  });
});

describe('item da fila com a troca sobre uma continuação sem série', () => {
  const repsExtra = continuation(item, 13);
  const timeExtra = continuation({ ...item, feeler_set_reps: null, ...TIME }, 22);

  it('continuação por repetições -> exercício por tempo', () => {
    const out = swappedQueueItem(syntheticExtraToPlanExercise(repsExtra), item, swapTo(22, TIME));
    expect(setMeasureOf(out).durationSecondsTarget).toBe(45);
    expect(out.feeler_set_reps).toBeNull();
  });

  it('continuação por tempo -> exercício da ficha, mesmo sem resposta', () => {
    const out = swappedQueueItem(syntheticExtraToPlanExercise(timeExtra), item, swapTo(12));
    expect(measureOf(out)).toBe('reps');
    expect(out.feeler_set_reps).toBe(5);
  });

  it('só o equipamento: mantém a medida da continuação, sem aviso', () => {
    const current = syntheticExtraToPlanExercise(timeExtra);
    expect(swappedQueueItem(current, item, swapTo(22))).toBe(current);
    expect(isMeasureUnconfirmed(swapTo(22), 12, timeExtra)).toBe(false);
  });
});

describe('aviso de medida não confirmada', () => {
  it('só quando o servidor não respondeu e o exercício é outro', () => {
    expect(isMeasureUnconfirmed(swapTo(22), 12, null)).toBe(true);
    expect(isMeasureUnconfirmed(swapTo(22, null), 12, null)).toBe(false);
    expect(isMeasureUnconfirmed(swapTo(12), 12, null)).toBe(false);
    expect(isMeasureUnconfirmed(undefined, 12, continuation(item, 13))).toBe(false);
    expect(isMeasureUnconfirmed(swapTo(13), 12, { mapping_id: 13, measure_unconfirmed: true })).toBe(true);
  });

  it('continuação criada sem rede e resolvida depois', () => {
    const pending = { ...continuation(item, 22), measure_unconfirmed: true };
    expect(isMeasureUnconfirmed(undefined, 12, pending)).toBe(true);
    const solved = resolveContinuationMeasure(pending, item, TIME, { reps_target: '', load_target: '' });
    expect(isMeasureUnconfirmed(undefined, 12, solved)).toBe(false);
    expect(measureOf(syntheticExtraToPlanExercise(solved))).toBe('duration');
  });
});

describe('máximo -> outro exercício por máximo', () => {
  const MAX = { measure: 'max_reps', duration_seconds_target: null, time_window_seconds: 60 };
  const maxItem: WorkoutPlanExercise = { ...item, ...MAX, feeler_set_reps: null, load_target: '40' };

  it('mesma medida: o próprio item, com alvos e carga', () => {
    expect(swappedQueueItem(maxItem, maxItem, swapTo(22, MAX))).toBe(maxItem);
  });

  it('continuação sem resposta, resolvida depois, fica com a carga sugerida', () => {
    const pending = { ...continuation(maxItem, 22), measure_unconfirmed: true };
    const solved = resolveContinuationMeasure(pending, maxItem, MAX, { reps_target: '', load_target: '32.5' });
    expect(solved.load_target).toBe('32.5');
    expect(solved.measure_unconfirmed).toBeUndefined();
  });

  it('resposta null (a medida é a do item) mantém a carga sugerida', () => {
    const pending = { ...continuation(maxItem, 22), measure_unconfirmed: true };
    const solved = resolveContinuationMeasure(pending, maxItem, null, { reps_target: '', load_target: '32.5' });
    expect(solved.load_target).toBe('32.5');
  });
});

describe('só o aparelho num item por tempo: carga da sugestão', () => {
  it.each([
    ['chave com objeto', { item_measure: TIME }, 40],
    ['chave null (só o aparelho)', { item_measure: null }, 40],
    ['sem a chave', {}, null],
  ] as const)('%s no override e na continuação', (_caso, answer, expected) => {
    const load = suggestedTimedLoad({ ...answer, suggested_load_kg: 40 });
    expect(optionalLoadDefault({ measure: 'duration', loadWithinCeiling: load })).toBe(expected);
    const extra = buildSyntheticContinuation({
      localId: -1,
      current: plank,
      remainingSets: 2,
      choice: { exercise_name: 'x', mapping_id: 12, equipment_link_id: 2, equipment_name: 'y' },
      targets: { reps_target: null, load_target: null, rpe_target: null, timed_load_kg: load },
      existingExtras: [],
    });
    expect(optionalLoadDefault({ measure: 'duration', loadWithinCeiling: extra.timed_load_kg ?? null })).toBe(expected);
  });
});

describe('resposta tardia durante a técnica', () => {
  it('espera o bloco ou a etapa; fora disso aplica', () => {
    expect(isTechniqueRunning({ phase: 'DESCANSO' }, null, null)).toBe(true);
    expect(isTechniqueRunning(null, { phase: 'ETAPA' }, null)).toBe(true);
    expect(isTechniqueRunning(undefined, undefined, 'technique')).toBe(true);
    expect(isTechniqueRunning({ phase: 'TECNICA_CONCLUIDA' }, { phase: 'CONCLUIDA' }, null)).toBe(false);
    expect(isTechniqueRunning({ phase: 'BRIEFING' }, undefined, 'feeler')).toBe(false);
  });
});
