import { describe, expect, it } from 'vitest';

import { newItem, type ItemState } from '@/lib/workout-plan-template-form';
import type { SlotItemAlternative } from '@/lib/workout-plan-templates-types';

import { buildWeeksCompare, defaultDayIndex, sameProfileText, type ResistanceInfo } from './compareWeeksModel';
import { SHEET_RESOLVES_LABEL, plannedOptionForWeek } from './weekOverviewModel';

const eq = (mapping_id: number, over: Partial<ItemState> = {}): ItemState => ({
  ...newItem('equipment'),
  muscle_group_id: 1,
  mapping_id,
  equipment_id: 20,
  sets_count: 3,
  reps_target: '8-10',
  ...over,
});
const name = (p: SlotItemAlternative) => `E${p.equipment_id} — X${p.mapping_id}`;
const profiles: Record<number, ResistanceInfo> = {
  1: { resistance_signature: 'sig-a', resistance_label: 'Mais difícil no início', resistance_reliable: true },
  2: { resistance_signature: 'sig-b', resistance_label: 'Constante', resistance_reliable: true },
  3: { resistance_signature: 'sig-a', resistance_label: 'Mais difícil no início', resistance_reliable: true },
  4: { resistance_signature: null, resistance_label: null, resistance_reliable: null },
  5: { resistance_signature: 'sig-c', resistance_label: 'Mais difícil no fim', resistance_reliable: false },
};
const movements: Record<number, string> = { 1: 'Empurrar horizontal', 2: 'Empurrar horizontal', 3: 'Empurrar vertical' };
const base = {
  weeks: 3,
  exerciseName: name,
  movement: (p: SlotItemAlternative) => movements[p.mapping_id] ?? null,
  resistance: (p: SlotItemAlternative) => profiles[p.mapping_id],
  muscleGroupNameById: new Map([[1, 'Peitoral']]),
};
const threeOptions = eq(1, {
  alternatives: [
    { mapping_id: 2, equipment_id: 20 },
    { mapping_id: 3, equipment_id: 20 },
  ],
});

describe('buildWeeksCompare', () => {
  it('uma coluna por semana, na ordem do dia, com a opção planejada de cada semana', () => {
    const rows = buildWeeksCompare({ ...base, items: [threeOptions, eq(2)] });
    expect(rows.map((r) => r.position)).toEqual([1, 2]);
    expect(rows[0].cells.map((c) => c.week)).toEqual([1, 2, 3]);
    const expected = [1, 2, 3].map((w) => name(plannedOptionForWeek(threeOptions, w).pair!));
    expect(rows[0].cells.map((c) => c.title)).toEqual(expected);
    expect(new Set(expected).size).toBe(3);
    expect(rows[0].cells[0].summary).toBe('3 × 8-10');
  });

  it('opção diferente por semana: movimentos diferentes viram "vários"', () => {
    const [row] = buildWeeksCompare({ ...base, items: [threeOptions] });
    expect(row.movement).toBe('vários');
    expect(row.noVariation).toBe(false);
  });

  it('mesmo perfil em semanas não adjacentes recebe a marca nas duas', () => {
    const [row] = buildWeeksCompare({ ...base, items: [threeOptions] });
    const weeksOf = (sig: string) =>
      row.cells.filter((c) => c.profile?.kind === 'profile' && c.profile.signature === sig).map((c) => c.week);
    const [w1, w2] = weeksOf('sig-a');
    expect(Math.abs(w1 - w2)).toBeGreaterThan(1);
    expect(row.cells.find((c) => c.week === w1)!.sameProfileWeeks).toEqual([w2]);
    expect(row.cells.find((c) => c.week === w2)!.sameProfileWeeks).toEqual([w1]);
    expect(row.cells.filter((c) => !weeksOf('sig-a').includes(c.week)).every((c) => c.sameProfileWeeks.length === 0)).toBe(true);
    expect(sameProfileText([1])).toBe('= C1');
    expect(sameProfileText([1, 3])).toBe('= C1, C3');
    expect(sameProfileText([])).toBeNull();
  });

  it('sem perfil e par fora dos dados carregados são distintos', () => {
    const [none, unknown] = buildWeeksCompare({ ...base, weeks: 1, items: [eq(4), eq(99)] });
    expect(none.cells[0].profile).toEqual({ kind: 'none' });
    expect(unknown.cells[0].profile).toEqual({ kind: 'unknown' });
  });

  it('perfil sugerido (resistance_reliable false) leva a marca', () => {
    const [row] = buildWeeksCompare({ ...base, weeks: 1, items: [eq(5)] });
    expect(row.cells[0].profile).toEqual({ kind: 'profile', label: 'Mais difícil no fim', signature: 'sig-c', suggested: true });
  });

  it('mesmo exercício em todas as semanas: "sem variação" e sem marcas de perfil', () => {
    const [row] = buildWeeksCompare({ ...base, items: [eq(1)] });
    expect(row.noVariation).toBe(true);
    expect(row.movement).toBe('Empurrar horizontal');
    expect(row.cells.every((c) => c.sameProfileWeeks.length === 0)).toBe(true);
  });

  it('não resolvido usa o texto da Semana e não tem perfil', () => {
    const [sheet, unset] = buildWeeksCompare({
      ...base,
      items: [eq(1, { mapping_id: null, equipment_id: null }), eq(1, { mapping_id: null, equipment_id: null, muscle_group_id: null })],
    });
    expect(sheet.cells[0]).toMatchObject({ state: 'sheet_resolves', title: 'Peitoral', note: SHEET_RESOLVES_LABEL, profile: null });
    expect(unset.cells[0]).toMatchObject({ state: 'unset', title: 'Exercício não escolhido', profile: null });
    expect(sheet.noVariation).toBe(false);
    expect(sheet.movement).toBeNull();
  });

  it('cardio: linha de cardio sem perfil', () => {
    const [row] = buildWeeksCompare({ ...base, items: [{ ...newItem('cardio') }] });
    expect(row.movement).toBe('Cardio');
    expect(row.cells.every((c) => c.state === 'cardio' && c.title === 'Cardio' && c.profile === null)).toBe(true);
  });

  it('dia padrão é o primeiro com itens', () => {
    expect(defaultDayIndex([{ items: [] }, { items: [1] }])).toBe(1);
    expect(defaultDayIndex([{ items: [] }])).toBe(0);
  });
});
