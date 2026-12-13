import { describe, expect, it } from 'vitest';
import { clampRotationWeek, rotationWeekValues } from './RotationWeekSelector';

describe('RotationWeekSelector', () => {
  it('semanas = 1..máximo de opções; sem seletor com 0 ou 1', () => {
    expect(rotationWeekValues(3)).toEqual([1, 2, 3]);
    expect(rotationWeekValues(2)).toEqual([1, 2]);
    expect(rotationWeekValues(1)).toEqual([]);
    expect(rotationWeekValues(0)).toEqual([]);
  });

  it('rótulo "Ciclo k" por valor', () => {
    expect(rotationWeekValues(3).map((w) => `Ciclo ${w}`)).toEqual(['Ciclo 1', 'Ciclo 2', 'Ciclo 3']);
  });

  it('valor fora do intervalo volta para 1', () => {
    expect(clampRotationWeek(2, 3)).toBe(2);
    expect(clampRotationWeek(3, 2)).toBe(1);
    expect(clampRotationWeek(0, 3)).toBe(1);
    expect(clampRotationWeek(-1, 3)).toBe(1);
  });
});
