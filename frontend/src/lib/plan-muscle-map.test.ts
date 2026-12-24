import { describe, expect, it } from 'vitest';
import { buildPlanMuscleMapItems } from './plan-muscle-map';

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
