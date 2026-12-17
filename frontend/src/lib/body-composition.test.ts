import { describe, expect, it } from 'vitest';
import {
  buildMeasuredAt,
  defaultWeighTime,
  timeOfMeasuredAt,
  weighContextLabel,
  weighTimeOnDateChange,
} from './body-composition';

describe('body-composition', () => {
  const now = new Date(2026, 11, 17, 8, 5);
  it('hora padrão só para hoje', () => {
    expect(defaultWeighTime('2026-12-17', now)).toBe('08:05');
    expect(defaultWeighTime('2026-12-16', now)).toBe('');
  });
  it('trocar a data ajusta o horário só se não foi editado à mão', () => {
    expect(weighTimeOnDateChange('2026-12-16', '08:05', false, now)).toBe('');
    expect(weighTimeOnDateChange('2026-12-17', '', false, now)).toBe('08:05');
    expect(weighTimeOnDateChange('2026-12-16', '07:00', true, now)).toBe('07:00');
  });
  it('extrai e monta horário', () => {
    expect(timeOfMeasuredAt('2026-12-17 07:30:00')).toBe('07:30');
    expect(timeOfMeasuredAt(null)).toBe('');
    expect(buildMeasuredAt('2026-12-17', '07:30')).toBe('2026-12-17T07:30:00');
    expect(buildMeasuredAt('2026-12-17', '')).toBeNull();
  });
  it('rótulo do contexto', () => {
    expect(weighContextLabel('post_workout')).toBe('Pesagem após treino/cardio');
    expect(weighContextLabel(null)).toBeNull();
  });
});
