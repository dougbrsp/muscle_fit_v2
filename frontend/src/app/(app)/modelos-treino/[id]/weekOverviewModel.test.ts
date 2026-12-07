import { describe, expect, it } from 'vitest';
import { newItem, type ItemState } from '@/lib/workout-plan-template-form';
import {
  dayLabel,
  equipmentThumb,
  itemKey,
  plannedOptionForWeek,
  prescriptionSummary,
  resolutionState,
  rotationBadgeText,
} from './weekOverviewModel';

const eq = (over: Partial<ItemState> = {}): ItemState => ({
  ...newItem('equipment'),
  muscle_group_id: 1,
  mapping_id: 10,
  equipment_id: 20,
  ...over,
});

describe('weekOverview', () => {
  it('rótulo do dia pela posição e chave da seleção', () => {
    expect([0, 1, 6].map(dayLabel)).toEqual(['D1', 'D2', 'D7']);
    expect(itemKey('s', 'i')).toBe('s:i');
  });

  it('uma opção por posição: usa optionForWeek e deixa as demais como alternativas', () => {
    const alt = [
      { mapping_id: 11, equipment_id: 21 },
      { mapping_id: 12, equipment_id: 22 },
    ];
    const item = eq({ alternatives: alt });
    const w1 = plannedOptionForWeek(item, 1);
    expect(w1.optionsCount).toBe(3);
    expect(w1.others).toHaveLength(2);
    const picks = [1, 2, 3].map((w) => plannedOptionForWeek(item, w).pair);
    expect(picks.every((p) => p != null)).toBe(true);
    expect(rotationBadgeText(w1)).toBe(`Opção ${w1.option} de 3`);
  });

  it('sem alternativas: opção 1, sem selo, sem outras', () => {
    const p = plannedOptionForWeek(eq(), 3);
    expect(p).toMatchObject({ option: 1, optionsCount: 1, pair: { mapping_id: 10, equipment_id: 20 }, others: [] });
    expect(rotationBadgeText(p)).toBeNull();
  });

  it('estado de resolução: par, só grupo, nada, cardio', () => {
    expect(resolutionState(eq())).toBe('resolved');
    expect(resolutionState(eq({ mapping_id: null, equipment_id: null }))).toBe('sheet_resolves');
    expect(resolutionState({ ...newItem('muscle_group'), muscle_group_id: 2 })).toBe('sheet_resolves');
    expect(resolutionState(newItem('equipment'))).toBe('unset');
    expect(resolutionState(newItem('cardio'))).toBe('cardio');
  });

  it('resumo: séries × reps, tempo, faixa % e vazio', () => {
    expect(prescriptionSummary(eq({ sets_count: 4, reps_target: '6-8' }))).toBe('4 × 6-8');
    expect(prescriptionSummary(eq({ sets_count: 4, reps_target: null }))).toBe('4 × —');
    expect(prescriptionSummary(eq({ sets_count: 3, measure: 'duration', duration_seconds_target: 60 }))).toBe('3 × 60 s');
    expect(prescriptionSummary({ ...newItem('muscle_group'), priority_min_pct: 10, priority_max_pct: 20 })).toBe(
      '10–20% da meta',
    );
    expect(prescriptionSummary(newItem('muscle_group'))).toBeNull();
    expect(prescriptionSummary({ ...newItem('cardio'), cardio_duration_minutes: 20 })).toContain('20 min');
  });
});

describe('equipmentThumb', () => {
  const pair = { mapping_id: 10, equipment_id: 20 };
  const lookup = () => ({ photo_url: 'https://x/e.jpg', equipment_name: 'Leg Press' });
  it('resolvido usa foto e alt do equipamento', () => {
    expect(equipmentThumb('resolved', pair, lookup)).toEqual({
      photoUrl: 'https://x/e.jpg',
      alt: 'Foto do equipamento Leg Press',
    });
  });
  it('cardio, sem par ou nao carregado caem no fallback', () => {
    for (const t of [equipmentThumb('cardio', pair, lookup), equipmentThumb('resolved', null, lookup), equipmentThumb('resolved', pair, () => undefined)]) {
      expect(t.photoUrl).toBeNull();
    }
  });
});
