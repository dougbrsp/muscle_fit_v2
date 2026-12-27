import { describe, expect, it } from 'vitest';
import { buildPlanMuscleMapItems } from './plan-muscle-map';
import { buildSyntheticContinuation, secondaryMusclesFor, syntheticExtraToPlanExercise } from './workout-mode-plan-flow';
import { buildMuscleMapItems } from './workout-mode-types';
import { toWorkoutPlanExerciseInput } from './workout-plan-payload';
import type { WorkoutPlanExercise } from './workout-plans-types';

const ex = (muscle_primary?: string | null, muscle_secondary?: string | null) => ({ muscle_primary, muscle_secondary });
const levels = (items: ReturnType<typeof buildPlanMuscleMapItems>) =>
  items.map((item) => [item.muscle_group, item.intensity]);

describe('buildPlanMuscleMapItems', () => {
  it('principal vence secundário em qualquer ordem', () => {
    const a = ex('Peitoral', 'Tríceps');
    const b = ex('Tríceps', 'Peitoral');
    for (const list of [[a, b], [b, a]]) {
      expect(levels(buildPlanMuscleMapItems(list)).sort()).toEqual([['Peitoral', 2], ['Tríceps', 2]]);
    }
  });

  it('um item por grupo, com o nome exato (sem dividir por vírgula)', () => {
    const items = buildPlanMuscleMapItems([
      ex('Peitoral', 'Tríceps'),
      ex('Peitoral', 'Tríceps'),
      ex('Bíceps, Antebraço', 'Bíceps, Antebraço'),
    ]);
    expect(levels(items)).toEqual([['Peitoral', 2], ['Bíceps, Antebraço', 2], ['Tríceps', 1]]);
    expect(items.map((item) => item.tooltip)).toEqual([
      'Peitoral (principal)',
      'Bíceps, Antebraço (principal)',
      'Tríceps (secundário)',
    ]);
  });

  it('ignora nulos e vazios', () => {
    expect(buildPlanMuscleMapItems([ex(null, null), ex(), ex('', '')])).toEqual([]);
    expect(levels(buildPlanMuscleMapItems([ex(null, 'Tríceps')]))).toEqual([['Tríceps', 1]]);
    expect(buildPlanMuscleMapItems([])).toEqual([]);
  });
});

describe('secondary_muscles (#684)', () => {
  const item = {
    workout_plan_exercise_id: 1,
    sequence: 1,
    exercise_name: 'Supino',
    mapping_id: 7,
    muscle_primary: 'Peitoral',
    muscle_secondary: 'Antigo',
    secondary_muscles: ['Tríceps', 'Ombros'],
    sets_count: 3,
  } as WorkoutPlanExercise;

  it('pinta todos os da lista e ignora o campo antigo; principal vence', () => {
    expect(levels(buildPlanMuscleMapItems([item]))).toEqual([['Peitoral', 2], ['Tríceps', 1], ['Ombros', 1]]);
    expect(levels(buildPlanMuscleMapItems([item, { ...item, muscle_primary: 'Tríceps', secondary_muscles: [] }]))).toEqual([
      ['Peitoral', 2],
      ['Tríceps', 2],
      ['Ombros', 1],
    ]);
  });

  it('lista vazia não cai no campo antigo; campo ausente cai', () => {
    expect(levels(buildPlanMuscleMapItems([{ ...item, secondary_muscles: [] }]))).toEqual([['Peitoral', 2]]);
    expect(levels(buildPlanMuscleMapItems([{ ...item, secondary_muscles: undefined }]))).toEqual([
      ['Peitoral', 2],
      ['Antigo', 1],
    ]);
  });

  it('exercício trocado: helper devolve [] e a continuação não leva a chave; mesmo exercício mantém', () => {
    expect(secondaryMusclesFor(item, 7)).toEqual(['Tríceps', 'Ombros']);
    expect(secondaryMusclesFor(item, 9)).toEqual([]);
    for (const [mappingId, expected] of [[7, item.secondary_muscles], [9, undefined]] as const) {
      const extra = buildSyntheticContinuation({
        localId: -1000,
        current: item,
        remainingSets: 2,
        choice: { exercise_name: 'X', mapping_id: mappingId, equipment_link_id: 2, equipment_name: 'Y' },
        targets: { reps_target: null, load_target: null, rpe_target: null },
        existingExtras: [],
      });
      for (const value of [extra, syntheticExtraToPlanExercise(extra)]) {
        const json = JSON.parse(JSON.stringify(value));
        expect(json.secondary_muscles).toEqual(expected);
        expect('secondary_muscles' in json).toBe(expected !== undefined);
      }
    }
  });

  it('trocado não pinta o muscle_secondary do antigo; mesmo exercício com backend antigo pinta', () => {
    const old = { ...item, secondary_muscles: undefined };
    for (const planExercise of [item, old]) {
      const swapped = secondaryMusclesFor(planExercise, 9);
      expect(levels(buildMuscleMapItems('Peitoral', 'Antigo', swapped))).toEqual([['Peitoral', 2]]);
    }
    expect(levels(buildMuscleMapItems('Peitoral', 'Antigo', secondaryMusclesFor(old, 7)))).toEqual([
      ['Peitoral', 2],
      ['Antigo', 1],
    ]);
  });

  it('não vai no payload de salvamento da ficha', () => {
    expect(toWorkoutPlanExerciseInput(item, 1)).not.toHaveProperty('secondary_muscles');
  });
});
