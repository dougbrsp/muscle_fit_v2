import { describe, expect, it } from 'vitest';
import type { ExerciseDetailResponse, ExerciseEquipmentLink, ExerciseMuscleContribution } from '@/lib/exercise-catalog-admin-types';
import { MEASURE_OPTIONS } from '@/lib/set-measures';
import type { EquipmentExerciseSafety } from '@/lib/training-safety';
import { buildDuplicatePayload, initialDuplicateState, validateDuplicateName } from './duplicateExerciseModel';

const EXERCISE = {
  id: 7,
  name: 'Supino reto',
  body_position: 'Deitado',
  movement: 'Empurrar',
  trajectory: null,
  biomechanical_pattern: 'Empurrar horizontal',
  primary_joint: 'Ombro',
  resistance_vector: null,
  keywords: 'peito',
  description: '  ',
  is_active: 1,
  is_unilateral: 0,
  is_compound: 1,
  default_measure: 'unidade_futura',
  is_laboral: 1,
  laboral_default_sets: 2,
  laboral_default_reps: null,
  laboral_default_load_kg: '12.5',
} as unknown as ExerciseDetailResponse['exercise'];

const CONTRIBUTIONS: ExerciseMuscleContribution[] = [
  { id: 1, exercise_id: 7, muscle_group_id: 3, muscle_group_name: 'Peitoral', role: 'PRIMARY', stimulus_weight: 0.9, fatigue_weight: 0.8, is_active: 1 },
];

const LINKS: ExerciseEquipmentLink[] = [
  { id: 11, equipment_id: 100, equipment_name: 'Banco', photo_url: null, is_preferred: 0, is_active: 1, notes: 'pegada aberta' },
  { id: 12, equipment_id: 101, equipment_name: 'Smith', photo_url: null, is_preferred: 0, is_active: 1, notes: null },
];

const SAFETY = {
  equipment_exercise_id: 11,
  max_safe_rpe_override: 8,
  safety_notes: 'cuidado',
  techniques: { drop_set: true },
  inherited: { max_safe_rpe: 9, techniques: {} },
  resolved: { max_safe_rpe: 8, failure_allowed: false },
} as unknown as EquipmentExerciseSafety;

const EMPTY_SAFETY = { ...SAFETY, equipment_exercise_id: 12, max_safe_rpe_override: null, safety_notes: null, techniques: {} } as EquipmentExerciseSafety;

describe('movimento na duplicação', () => {
  const com = (movement: string | null) => ({ ...EXERCISE, movement }) as ExerciseDetailResponse['exercise'];
  it('legado vira vazio e o corpo manda null (o POST recusa valor fora do espelho)', () => {
    const state = initialDuplicateState(com('Empurrar'), [], [], {}, false);
    expect(state.movement).toBe('');
    expect(buildDuplicatePayload(state).movement).toBeNull();
  });
  it('canônico é mantido', () => {
    const state = initialDuplicateState(com('Empurrar horizontal'), [], [], {}, false);
    expect(state.movement).toBe('Empurrar horizontal');
    expect(buildDuplicatePayload(state).movement).toBe('Empurrar horizontal');
  });
});

describe('initialDuplicateState', () => {
  it('sugere o nome da cópia e copia campos, contribuições e vínculos', () => {
    const state = initialDuplicateState(EXERCISE, CONTRIBUTIONS, LINKS, {}, false);
    expect(state.name).toBe('Supino reto (cópia)');
    expect(state.originalName).toBe('Supino reto');
    expect(state.is_compound).toBe(true);
    expect(state.is_unilateral).toBe(false);
    expect(state.laboral_default_load_kg).toBe(12.5);
    expect(state.contributions).toEqual([
      { muscle_group_id: 3, muscle_group_name: 'Peitoral', role: 'PRIMARY', stimulus_weight: 0.9, fatigue_weight: 0.8 },
    ]);
    expect(state.links.map((l) => l.equipment_id)).toEqual([100, 101]);
  });

  it('mantém is_compound nulo do original até o admin mexer', () => {
    const state = initialDuplicateState({ ...EXERCISE, is_compound: null }, [], [], {}, false);
    expect(state.is_compound).toBeNull();
    expect(buildDuplicatePayload(state).is_compound).toBeNull();
  });

  it('sem a permissão de segurança, nenhum vínculo leva safety', () => {
    const state = initialDuplicateState(EXERCISE, CONTRIBUTIONS, LINKS, { 11: SAFETY }, false);
    const payload = buildDuplicatePayload(state);
    expect(payload.equipment_links.every((link) => !('safety' in link))).toBe(true);
  });

  it('copia a convenção de carga de cada vínculo e omite a ausente', () => {
    const links = [{ ...LINKS[0], load_convention: 'per_side' as const }, { ...LINKS[1], load_convention: null }];
    const state = initialDuplicateState(EXERCISE, CONTRIBUTIONS, links, {}, false);
    expect(state.links.map((link) => link.load_convention)).toEqual(['per_side', null]);
    expect(buildDuplicatePayload(state).equipment_links).toEqual([
      { equipment_id: 100, notes: 'pegada aberta', load_convention: 'per_side' },
      { equipment_id: 101 },
    ]);
  });

  it('com a permissão, copia só os campos aceitos da safety e omite par sem override', () => {
    const state = initialDuplicateState(EXERCISE, CONTRIBUTIONS, LINKS, { 11: SAFETY, 12: EMPTY_SAFETY }, true);
    const payload = buildDuplicatePayload(state);
    expect(payload.equipment_links).toEqual([
      {
        equipment_id: 100,
        notes: 'pegada aberta',
        safety: { max_safe_rpe_override: 8, safety_notes: 'cuidado', techniques: { drop_set: true } },
      },
      { equipment_id: 101 },
    ]);
  });
});

describe('buildDuplicatePayload', () => {
  it('normaliza textos e números e mantém a medida desconhecida quando o Select não mudou', () => {
    const payload = buildDuplicatePayload(initialDuplicateState(EXERCISE, CONTRIBUTIONS, [], {}, false));
    expect(payload).toMatchObject({
      name: 'Supino reto (cópia)',
      trajectory: null,
      description: null,
      default_measure: 'unidade_futura',
      is_laboral: true,
      laboral_default_sets: 2,
      laboral_default_reps: null,
      laboral_default_load_kg: 12.5,
      muscle_contributions: [{ muscle_group_id: 3, role: 'PRIMARY', stimulus_weight: 0.9, fatigue_weight: 0.8 }],
      equipment_links: [],
    });
    expect(payload).not.toHaveProperty('is_active');
  });

  it('manda o valor do Select quando ele mudou', () => {
    const known = MEASURE_OPTIONS[0].value;
    const state = initialDuplicateState({ ...EXERCISE, default_measure: known }, [], [], {}, false);
    expect(state.default_measure).toBe(known);
    expect(buildDuplicatePayload(state).default_measure).toBe(known);
    expect(buildDuplicatePayload({ ...state, default_measure: '' }).default_measure).toBeNull();
  });
});

describe('validateDuplicateName', () => {
  it('exige nome preenchido e diferente do original', () => {
    expect(validateDuplicateName({ name: '  ', originalName: 'Supino reto' })).not.toBeNull();
    expect(validateDuplicateName({ name: ' supino RETO ', originalName: 'Supino reto' })).not.toBeNull();
    expect(validateDuplicateName({ name: 'Supino reto (cópia)', originalName: 'Supino reto' })).toBeNull();
  });
});
