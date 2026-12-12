import { describe, expect, it } from 'vitest';
import { estimateSlotTime } from '@/lib/template-time-estimate';
import { newItem, type ItemState } from '@/lib/workout-plan-template-form';
import {
  blockOn,
  blockTogglePatch,
  canOpenAdvanced,
  executionLines,
  exerciseBadges,
  exerciseSummary,
  exerciseTime,
} from './advancedEditorModel';
import { ITEM_INPUT_LIMITS } from './itemEditFormModel';
import { buildUndoPatch } from './itemSidePanelState';

const eq = (over: Partial<ItemState> = {}): ItemState => ({ ...newItem('equipment'), measure: 'reps', ...over });
const label = (code: string) => (code === 'drop_set' ? 'Drop set' : null);

describe('canOpenAdvanced', () => {
  it('abre para equipamento em equipment_series', () => {
    expect(canOpenAdvanced('equipment_series', eq())).toBe(true);
  });
  it('não abre para cardio nem em percent_budget', () => {
    expect(canOpenAdvanced('equipment_series', newItem('cardio'))).toBe(false);
    expect(canOpenAdvanced('percent_budget', newItem('cardio'))).toBe(false);
    expect(canOpenAdvanced('percent_budget', eq())).toBe(false);
    expect(canOpenAdvanced('percent_budget', newItem('muscle_group'))).toBe(false);
  });
});

describe('blockTogglePatch', () => {
  it.each([
    ['warmup', 'warmup_sets_count'],
    ['feeler', 'feeler_set_sets_count'],
  ] as const)('%s: desliga guardando e religa restaurando', (block, key) => {
    const item = eq({ [key]: 3 });
    const off = blockTogglePatch(item, block, false);
    expect(off.patch).toEqual({ [key]: null });
    expect(off.remember).toEqual({ [key]: 3 });
    expect(blockTogglePatch({ ...item, [key]: null }, block, true, off.remember).patch).toEqual({ [key]: 3 });
  });

  it.each([
    ['warmup', 'warmup_sets_count'],
    ['feeler', 'feeler_set_sets_count'],
  ] as const)('%s: ligar sem memória usa o mínimo; desligar já desligado mantém a memória', (block, key) => {
    expect(blockTogglePatch(eq(), block, true).patch).toEqual({ [key]: ITEM_INPUT_LIMITS.prepSets.min });
    const mem = { [key]: 4 };
    expect(blockTogglePatch(eq(), block, false, mem).remember).toBe(mem);
  });

  it('técnica: desliga zerando e guardando os três; liga sem memória devolve {}', () => {
    const item = eq({
      advanced_technique: 'drop_set',
      advanced_technique_applications: 2,
      advanced_technique_duration_seconds: 20,
    });
    const off = blockTogglePatch(item, 'technique', false);
    expect(off.patch).toEqual({
      advanced_technique: null,
      advanced_technique_applications: null,
      advanced_technique_duration_seconds: null,
    });
    expect(off.remember).toEqual({
      advanced_technique: 'drop_set',
      advanced_technique_applications: 2,
      advanced_technique_duration_seconds: 20,
    });
    expect(blockTogglePatch(eq(), 'technique', true).patch).toEqual({});
    expect(blockTogglePatch(eq(), 'technique', true, off.remember).patch).toEqual(off.remember);
  });

  it('técnica já desligada mantém a memória', () => {
    const mem = { advanced_technique: 'drop_set' };
    expect(blockTogglePatch(eq(), 'technique', false, mem).remember).toBe(mem);
  });
});

describe('blockTogglePatch + Desfazer: ida e volta', () => {
  const apply = (item: ItemState, patch: Partial<ItemState>): ItemState => ({ ...item, ...patch });
  const cases: Array<[string, 'warmup' | 'feeler' | 'technique', Partial<ItemState>]> = [
    ['aquecimento', 'warmup', { warmup_sets_count: 3 }],
    ['ajuste', 'feeler', { feeler_set_sets_count: 2 }],
    [
      'técnica',
      'technique',
      { advanced_technique: 'drop_set', advanced_technique_applications: 2, advanced_technique_duration_seconds: 20 },
    ],
  ];
  it.each(cases)('%s: desligar e desfazer devolve os campos originais', (_n, block, fields) => {
    const before = eq(fields);
    const { patch } = blockTogglePatch(before, block, false);
    const after = apply(before, patch);
    const undo = buildUndoPatch(before, patch, after);
    expect(apply(after, undo)).toEqual(before);
    for (const k of Object.keys(fields) as Array<keyof ItemState>) expect(apply(after, undo)[k]).toEqual(fields[k]);
  });
  it('edição posterior do mesmo campo prevalece sobre o Desfazer', () => {
    const before = eq({ warmup_sets_count: 3 });
    const { patch } = blockTogglePatch(before, 'warmup', false);
    const edited = apply(before, { warmup_sets_count: 5 });
    expect(buildUndoPatch(before, patch, edited)).toEqual({});
  });
});

describe('memória ao limpar a contagem', () => {
  it.each([
    ['warmup', 'warmup_sets_count'],
    ['feeler', 'feeler_set_sets_count'],
  ] as const)('%s: contagem 3 vai para remember e é restaurada', (block, key) => {
    const item = eq({ [key]: 3 });
    const off = blockTogglePatch(item, block, false);
    expect(off.remember).toEqual({ [key]: 3 });
    expect(blockTogglePatch({ ...item, [key]: null }, block, true, off.remember).patch).toEqual({ [key]: 3 });
  });
});

describe('exerciseSummary e exerciseBadges', () => {
  it('completo', () => {
    const item = eq({ warmup_sets_count: 3, feeler_set_sets_count: 2, sets_count: 4, advanced_technique: 'drop_set' });
    expect(exerciseSummary(item, label)).toBe('Aquec. 3 • Ajuste 2 • Válidas 4 • Drop set');
    expect(exerciseBadges(item, label)).toEqual([
      { key: 'warmup', label: 'Aquec.' },
      { key: 'feeler', label: 'Ajuste' },
      { key: 'technique', label: 'Drop set' },
    ]);
  });
  it('sem aquecimento, ajuste e técnica: sem selos', () => {
    expect(exerciseSummary(eq(), label)).toBe('Válidas 3 • Sem técnica');
    expect(exerciseBadges(eq(), label)).toEqual([]);
  });
  it('blocos com 0 ou null não geram selo nem trecho', () => {
    const item = eq({ warmup_sets_count: 0, feeler_set_sets_count: null });
    expect(blockOn(item, 'warmup')).toBe(false);
    expect(exerciseSummary(item, label)).not.toContain('Aquec.');
    expect(exerciseBadges(item, label)).toEqual([]);
  });
  it('sets_count null vira travessão; técnica sem rótulo usa o código', () => {
    const item = eq({ sets_count: null, advanced_technique: 'xyz' });
    expect(exerciseSummary(item, label)).toBe('Válidas — • xyz');
    expect(exerciseBadges(item, label)).toEqual([{ key: 'technique', label: 'xyz' }]);
  });
  it('medida por tempo', () => {
    const item = eq({ measure: 'duration', duration_seconds_target: 30 });
    expect(exerciseSummary(item, label)).toBe('Válidas 3 • Sem técnica');
    const time = exerciseTime(item);
    expect(time.breakdown.work).toBeGreaterThan(0);
    const work = executionLines(item, false, label).find((l) => l.key === 'work');
    expect(work?.seconds).toBe(time.breakdown.work);
    expect(work?.detail).toContain('30');
  });
});

describe('exerciseTime', () => {
  it('é igual a estimateSlotTime([item])', () => {
    const a = eq({ warmup_sets_count: 2, warmup_reps: 10, sets_count: 4, reps_target: '8' });
    const b = eq({ measure: 'duration', duration_seconds_target: 40, sets_count: 2 });
    expect(exerciseTime(a)).toEqual(estimateSlotTime([a]));
    expect(exerciseTime(b)).toEqual(estimateSlotTime([b]));
  });
});

describe('executionLines', () => {
  const item = eq({
    warmup_sets_count: 2,
    warmup_reps: 12,
    feeler_set_sets_count: 1,
    feeler_set_reps: 10,
    advanced_technique: 'drop_set',
    advanced_technique_applications: 2,
    reps_target: '8',
  });
  it('withPrep false só devolve a linha de séries válidas', () => {
    const lines = executionLines(item, false, label);
    expect(lines.map((l) => l.key)).toEqual(['work']);
  });
  it('withPrep true traz os 4 blocos na ordem', () => {
    const lines = executionLines(item, true, label);
    expect(lines.map((l) => l.key)).toEqual(['warmup', 'feeler', 'work', 'technique']);
    expect(lines[0].detail).toContain('2 × 12 reps');
    expect(lines[3].detail).toContain('Drop set');
    expect(lines[3].detail).toContain('2 aplicações');
  });
  it('blocos desligados e nenhum texto menciona volume', () => {
    const lines = executionLines(eq(), true, label);
    expect(lines[0].detail).toBe('Sem aquecimento');
    expect(lines[1].detail).toBe('Sem séries de ajuste');
    expect(lines[3].detail).toBe('Sem técnica');
    for (const l of [...lines, ...executionLines(item, true, label), ...executionLines(item, false, label)]) {
      expect(`${l.title} ${l.detail}`.toLowerCase()).not.toContain('volume');
    }
  });
});
