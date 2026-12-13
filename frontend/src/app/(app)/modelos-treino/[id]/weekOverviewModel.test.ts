import { describe, expect, it } from 'vitest';
import { itemActivationKey } from '@/lib/item-activation-summary';
import { estimateSlotTime } from '@/lib/template-time-estimate';
import { newItem, newSlot, type SlotState, type ItemState } from '@/lib/workout-plan-template-form';
import {
  ENGINE_PICKS_LABEL,
  daySummary,
  daySummaryText,
  showsSlotTime,
  weekTotals,
  dayLabel,
  equipmentThumb,
  itemKey,
  itemRowLabel,
  priorFatigueAt,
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

describe('resumo do dia e da semana (#494)', () => {
  const slotOf = (items: ItemState[]): SlotState => ({ ...newSlot(0), items });
  const work = (sets: number | null) => eq({ sets_count: sets, reps_target: '8-10' });

  it('ENGINE_PICKS_LABEL texto exato', () => {
    expect(ENGINE_PICKS_LABEL).toBe('O motor escolhe o exercício na geração da ficha');
  });

  it('showsSlotTime: só equipment_series com itens', () => {
    const full = slotOf([work(3)]);
    expect(showsSlotTime('equipment_series', full)).toBe(true);
    expect(showsSlotTime('equipment_series', slotOf([]))).toBe(false);
    expect(showsSlotTime('percent_budget', full)).toBe(false);
  });

  it('dia vazio e dia de descanso', () => {
    expect(daySummary('equipment_series', slotOf([]))).toEqual({ exercises: 0, prescribedSets: 0, totalSeconds: null });
    const rest: SlotState = { ...newSlot(0), slot_type: 'rest' as SlotState['slot_type'], items: [] };
    expect(daySummary('percent_budget', rest)).toEqual({ exercises: 0, prescribedSets: 0, totalSeconds: null });
  });

  it('sets_count null vale 0; cardio conta exercício mas fica fora das séries', () => {
    const cardio = { ...newItem('cardio'), sets_count: 5 };
    const s = daySummary('equipment_series', slotOf([work(null), work(4), cardio]));
    expect(s.exercises).toBe(3);
    expect(s.prescribedSets).toBe(4);
  });

  it('percent_budget com muscle_group: soma séries e sem tempo', () => {
    const mg = { ...newItem('muscle_group'), muscle_group_id: 1, sets_count: 3 };
    expect(daySummary('percent_budget', slotOf([mg, mg]))).toEqual({ exercises: 2, prescribedSets: 6, totalSeconds: null });
  });

  it('totalSeconds igual ao estimateSlotTime quando mostra tempo', () => {
    const items = [work(3), work(4)];
    const s = daySummary('equipment_series', slotOf(items));
    expect(s.totalSeconds).toBe(estimateSlotTime(items).totalSeconds);
    expect(s.prescribedSets).toBe(7);
  });

  it('com week, séries e tempo seguem a opção da semana; sem week ficam como antes (#507)', () => {
    const it = work(3);
    const rot = { ...it, mapping_id: 1, equipment_id: 1, alternatives: [{ mapping_id: 2, equipment_id: 2, sets_count: 6 }] } as ItemState;
    const slot = slotOf([rot]);
    const opt2 = { ...rot, mapping_id: 2, equipment_id: 2, sets_count: 6 } as ItemState;
    expect(daySummary('equipment_series', slot).prescribedSets).toBe(3);
    expect(daySummary('equipment_series', slot, 1).prescribedSets).toBe(3);
    const w2 = daySummary('equipment_series', slot, 2);
    expect(w2.prescribedSets).toBe(6);
    expect(w2.totalSeconds).toBe(estimateSlotTime([opt2]).totalSeconds);
    expect(w2.totalSeconds).not.toBe(daySummary('equipment_series', slot).totalSeconds);
    expect(weekTotals('equipment_series', [slot, slot], 2).prescribedSets).toBe(12);
    expect(weekTotals('equipment_series', [slot, slot]).prescribedSets).toBe(6);
    expect(daySummary('equipment_series', slot, 2).exercises).toBe(1);
  });

  it('weekTotals soma os daySummary; tempo null se nenhum dia mostra', () => {
    const slots = [slotOf([work(3)]), slotOf([]), slotOf([work(2), { ...newItem('cardio') }])];
    const days = slots.map((s) => daySummary('equipment_series', s));
    const t = weekTotals('equipment_series', slots);
    expect(t.exercises).toBe(days.reduce((a, d) => a + d.exercises, 0));
    expect(t.prescribedSets).toBe(5);
    expect(t.totalSeconds).toBe((days[0].totalSeconds ?? 0) + (days[2].totalSeconds ?? 0));
    expect(weekTotals('percent_budget', slots).totalSeconds).toBeNull();
    expect(weekTotals('equipment_series', [slotOf([])]).totalSeconds).toBeNull();
    expect(weekTotals('equipment_series', [])).toEqual({ exercises: 0, prescribedSets: 0, totalSeconds: null });
  });

  it('daySummaryText: singular, plural e zero', () => {
    expect(daySummaryText({ exercises: 1, prescribedSets: 1 })).toBe('1 exercício · 1 série de trabalho prescrita');
    expect(daySummaryText({ exercises: 5, prescribedSets: 12 })).toBe('5 exercícios · 12 séries de trabalho prescritas');
    expect(daySummaryText({ exercises: 0, prescribedSets: 0 })).toBe('0 exercícios · 0 séries de trabalho prescritas');
  });
});

describe('itemRowLabel e priorFatigueAt', () => {
  it('itemRowLabel ignora vazios e une por vírgula', () => {
    expect(itemRowLabel(['Supino', null, undefined, false, '', '3x10'])).toBe('Supino, 3x10');
    expect(itemRowLabel([null, false, ''])).toBe('');
  });
  it('priorFatigueAt: slot 0 casa com a chave do dia 1; índice inexistente é undefined', () => {
    const m = new Map([[itemActivationKey(1, 0), 'a'], [itemActivationKey(2, 1), 'b']]);
    expect(priorFatigueAt(m, 0, 0)).toBe('a');
    expect(priorFatigueAt(m, 1, 1)).toBe('b');
    expect(priorFatigueAt(m, 0, 5)).toBeUndefined();
    expect(priorFatigueAt(m, 9, 0)).toBeUndefined();
  });
});

describe('plannedOptionForWeek com parâmetros por opção (#507)', () => {
  const alternatives = [
    { mapping_id: 11, equipment_id: 21, sets_count: 5 },
    { mapping_id: 12, equipment_id: 22, rpe_target: '9', rest_seconds: 45 },
  ];

  it('item efetivo por semana: opção 1 é o item; 2 e 3 sobrepõem só o que têm', () => {
    const item = eq({ sets_count: 3, rpe_target: '8', rest_seconds: 90, alternatives });
    const [w1, w2, w3] = [1, 2, 3].map((w) => plannedOptionForWeek(item, w).item);
    expect(w1).toBe(item);
    expect(w2).toMatchObject({ mapping_id: 11, equipment_id: 21, sets_count: 5, rpe_target: '8', rest_seconds: 90 });
    expect(w3).toMatchObject({ mapping_id: 12, sets_count: 3, rpe_target: '9', rest_seconds: 45 });
  });

  it('sem parâmetros: só o par muda e o resto do item fica igual', () => {
    const item = eq({ sets_count: 3, alternatives: [{ mapping_id: 11, equipment_id: 21 }] });
    const planned = plannedOptionForWeek(item, 2);
    expect(planned.item).toEqual({ ...item, mapping_id: 11, equipment_id: 21 });
    expect(planned.option).toBe(2);
  });

  it('sem alternativas devolve o próprio item', () => {
    const item = eq();
    expect(plannedOptionForWeek(item, 5).item).toBe(item);
  });
});
