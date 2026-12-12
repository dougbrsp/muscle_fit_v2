import { describe, expect, it } from 'vitest';

import type { MethodologyGroupEvaluation, MethodologyVolumeEvaluation } from '@/lib/methodology-volume-types';
import { FIXTURE_EVALUATION, FIXTURE_GROUP_WITHIN } from '@/lib/methodology-volume-fixtures';

import { newItem, type ItemState } from '@/lib/workout-plan-template-form';

import {
  buildCompare,
  buildDayList,
  buildMovementCompare,
  normalizePair,
  orderPair,
  togglePair,
  removeFromPair,
  compareSelection,
  type CompareSlot,
} from './compareDaysModel';

const slots = (names: string[]): CompareSlot[] => names.map((name, i) => ({ sequence: i + 1, name, hasItems: true }));
const grp = (id: number, name: string, sess: Record<number, number>): MethodologyGroupEvaluation => ({
  ...FIXTURE_GROUP_WITHIN,
  muscle_group_id: id,
  muscle_group_name: name,
  sessions: Object.entries(sess).map(([seq, n]) => ({ slot_sequence: Number(seq), slot_name: `S${seq}`, direct_sets: n, direct_exercises: 1 })),
});
const ev = (groups: MethodologyGroupEvaluation[]): MethodologyVolumeEvaluation => ({ ...FIXTURE_EVALUATION, groups });
const base = { isLoading: false, isError: false, volumeMode: 'equipment_series' };

describe('compareDays', () => {
  const upper = slots(['Push', 'Pull', 'Upper', 'Legs', 'Lower']);
  const e = ev([
    grp(1, 'Peitoral', { 1: 9, 3: 6 }),
    grp(2, 'Dorsais', { 2: 8, 3: 6 }),
    grp(3, 'Quadríceps', { 4: 12, 5: 8 }),
    grp(4, 'Tríceps', { 1: 6 }),
  ]);

  it('Push x Upper: grupo nos dois dias, só num lado e zero com dia avaliado', () => {
    const s = buildCompare({ ...base, evaluation: e, slots: upper, pair: [1, 3] });
    expect(s.kind).toBe('ready');
    if (s.kind !== 'ready') return;
    expect(s.rows).toEqual([
      { groupId: 1, groupName: 'Peitoral', a: 9, b: 6, both: true },
      { groupId: 2, groupName: 'Dorsais', a: 0, b: 6, both: false },
      { groupId: 4, groupName: 'Tríceps', a: 6, b: 0, both: false },
    ]);
  });

  it('Legs x Lower', () => {
    const s = buildCompare({ ...base, evaluation: e, slots: upper, pair: [4, 5] });
    expect(s.kind === 'ready' && s.rows).toEqual([{ groupId: 3, groupName: 'Quadríceps', a: 12, b: 8, both: true }]);
  });

  it('troca de um dos dias: terceiro desmarca o mais antigo', () => {
    expect(togglePair([1, 3], 4)).toEqual([3, 4]);
    expect(togglePair([1, 3], 3)).toEqual([1, 3]);
  });

  it('chip removido: escolha parcial completa com o próximo clique', () => {
    expect(removeFromPair([1, 3], 1)).toEqual([3]);
    expect(removeFromPair([3], 3)).toEqual([]);
    expect(togglePair([3], 5)).toEqual([3, 5]);
    expect(togglePair([], 2)).toEqual([2]);
    expect(togglePair([3], 3)).toEqual([3]);
  });

  it('compareSelection: padrão, parcial pelo chip e dia apagado completado', () => {
    const s: CompareSlot[] = [
      { sequence: 1, name: 'x', hasItems: false },
      { sequence: 2, name: 'y', hasItems: true },
      { sequence: 3, name: 'z', hasItems: true },
    ];
    expect(compareSelection(null, s)).toEqual([2, 3]);
    expect(compareSelection([3], s)).toEqual([3]);
    expect(compareSelection([], s)).toEqual([]);
    expect(compareSelection([9], s)).toEqual([]);
    expect(compareSelection([3, 0], s)).toEqual([3, 2]);
    expect(compareSelection([1, 2], s.slice(0, 1))).toBeNull();
  });

  it('dia sem dado avaliado vira null, não zero', () => {
    const s = buildCompare({ ...base, evaluation: e, slots: slots([...'abcdef'].slice(0, 6)), pair: [1, 6] });
    expect(s.kind === 'ready' && s.evaluatedB).toBe(false);
    expect(s.kind === 'ready' && s.rows.find((r) => r.groupId === 1)).toMatchObject({ a: 9, b: null });
  });

  it('percent_budget, erro, sem dado, carregando e resposta velha', () => {
    expect(buildCompare({ ...base, volumeMode: 'percent_budget', evaluation: e, slots: upper, pair: [1, 2] })).toEqual({ kind: 'unavailable', reason: 'percent_budget' });
    expect(buildCompare({ ...base, isError: true, evaluation: undefined, slots: upper, pair: [1, 2] }).kind).toBe('error');
    expect(buildCompare({ ...base, evaluation: null, slots: upper, pair: [1, 2] })).toEqual({ kind: 'unavailable', reason: 'no_data' });
    expect(buildCompare({ ...base, isLoading: true, evaluation: e, slots: upper, pair: [1, 2] }).kind).toBe('loading');
    // slot 5 sumiu dos slots atuais: resposta de outro rascunho
    expect(buildCompare({ ...base, evaluation: e, slots: slots(['A', 'B', 'C', 'D']), pair: [1, 2] }).kind).toBe('loading');
    expect(buildCompare({ ...base, evaluation: e, slots: slots(['A']), pair: [1] })).toEqual({ kind: 'unavailable', reason: 'few_slots' });
  });

  it('normalizePair: padrão são os dois primeiros com itens; descarta inválidos', () => {
    const s: CompareSlot[] = [
      { sequence: 1, name: 'x', hasItems: false },
      { sequence: 2, name: 'y', hasItems: true },
      { sequence: 3, name: 'z', hasItems: true },
    ];
    expect(normalizePair(null, s)).toEqual([2, 3]);
    expect(normalizePair([3, 9], s)).toEqual([3, 2]);
    expect(normalizePair([3, 3], s)).toEqual([3, 2]);
  });
});

describe('orderPair', () => {
  it('ordena pela posição no ciclo, não pelo clique', () => {
    expect(orderPair([4, 2])).toEqual([2, 4]);
    expect(orderPair([1, 3])).toEqual([1, 3]);
  });
});

describe('buildDayList', () => {
  const eq = (over: Partial<ItemState> = {}): ItemState => ({
    ...newItem('equipment'),
    muscle_group_id: 1,
    mapping_id: 10,
    equipment_id: 20,
    sets_count: 4,
    reps_target: '6-8',
    ...over,
  });
  const name = (p: { equipment_id: number; mapping_id: number }) => `E${p.equipment_id} — X${p.mapping_id}`;

  it('mantém a ordem da ficha, numera e resume a prescrição', () => {
    const rows = buildDayList({ items: [eq(), eq({ mapping_id: 11, sets_count: 3, reps_target: '8-10' })], week: 1, exerciseName: name });
    expect(rows.map((r) => [r.number, r.title, r.summary])).toEqual([
      [1, 'E20 — X10', '4 × 6-8'],
      [2, 'E20 — X11', '3 × 8-10'],
    ]);
  });

  it('mostra a opção da semana e o selo da rotação', () => {
    const item = eq({ alternatives: [{ mapping_id: 11, equipment_id: 21 }] });
    const [w1] = buildDayList({ items: [item], week: 1, exerciseName: name });
    const [w2] = buildDayList({ items: [item], week: 2, exerciseName: name });
    expect(w1.title).not.toBe(w2.title);
    expect(w2.rotation).toBe('Opção 2 de 2');
  });

  it('item só com grupo usa o nome do grupo e a nota; sem nada, não inventa', () => {
    const rows = buildDayList({
      items: [{ ...newItem('equipment'), muscle_group_id: 2 }, newItem('equipment')],
      week: 1,
      muscleGroupNameById: new Map([[2, 'Dorsais']]),
    });
    expect(rows[0]).toMatchObject({ title: 'Dorsais', note: 'a ficha resolve o exercício' });
    expect(rows[1]).toMatchObject({ title: 'Exercício não escolhido', note: null });
  });

  it('nome não resolvido cai no id; dia vazio dá lista vazia', () => {
    expect(buildDayList({ items: [eq()], week: 1 })[0].title).toBe('Exercício #10');
    expect(buildDayList({ items: [], week: 1 })).toEqual([]);
  });
});

describe('buildMovementCompare', () => {
  const eq = (mapping_id: number, over: Partial<ItemState> = {}): ItemState => ({
    ...newItem('equipment'),
    muscle_group_id: 1,
    mapping_id,
    equipment_id: 20,
    sets_count: 3,
    reps_target: '8-10',
    ...over,
  });
  const name = (p: { equipment_id: number; mapping_id: number }) => `E${p.equipment_id} — X${p.mapping_id}`;
  const patterns: Record<number, string | null> = {
    1: 'Empurrar horizontal',
    2: 'Empurrar horizontal',
    3: 'Puxar horizontal',
    4: 'Empurrar vertical',
    5: null,
    6: 'Rótulo desconhecido',
  };
  const movement = (p: { mapping_id: number }) => patterns[p.mapping_id];
  const run = (itemsA: ItemState[], itemsB: ItemState[], week = 1) =>
    buildMovementCompare({ itemsA, itemsB, week, exerciseName: name, movement, muscleGroupNameById: new Map([[1, 'Peitoral']]) });

  it('ordem do dono, só movimentos presentes, vários por padrão e presente nos dois', () => {
    const rows = run([eq(3), eq(1), eq(2, { sets_count: 4 })], [eq(1), eq(4)]);
    expect(rows.map((r) => [r.key, r.label, r.both])).toEqual([
      ['empurrar_horizontal', 'Empurrar horizontal', true],
      ['empurrar_vertical', 'Empurrar vertical', false],
      ['puxar_horizontal', 'Puxar horizontal', false],
    ]);
    expect(rows[0].a.map((e) => [e.title, e.summary])).toEqual([
      ['E20 — X1', '3 × 8-10'],
      ['E20 — X2', '4 × 8-10'],
    ]);
    expect(rows[1].a).toEqual([]);
  });

  it('movimento null ou fora do espelho vira Sem classificação, sem destaque nos dois', () => {
    const rows = run([eq(5)], [eq(6)]);
    expect(rows).toHaveLength(1);
    expect(rows[0]).toMatchObject({ key: 'none', label: 'Sem classificação', both: false });
    expect(rows[0].a).toHaveLength(1);
    expect(rows[0].b).toHaveLength(1);
  });

  it('não resolvido fica separado com a nota da Semana; cardio em linha própria, ambos no fim', () => {
    const rows = run([{ ...newItem('equipment'), muscle_group_id: 1 }, newItem('cardio')], [eq(1)]);
    expect(rows.map((r) => r.key)).toEqual(['empurrar_horizontal', 'cardio', 'unresolved']);
    expect(rows[2]).toMatchObject({ label: 'Ainda não resolvido', both: false });
    expect(rows[2].a[0]).toMatchObject({ title: 'Peitoral', note: 'a ficha resolve o exercício' });
    expect(rows[1].a[0].title).toBe('Cardio');
  });

  it('usa a opção da semana da rotação', () => {
    const item = eq(1, { alternatives: [{ mapping_id: 3, equipment_id: 21 }] });
    expect(run([item], [], 1).map((r) => r.key)).toEqual(['empurrar_horizontal']);
    const w2 = run([item], [], 2);
    expect(w2.map((r) => r.key)).toEqual(['puxar_horizontal']);
    expect(w2[0].a[0]).toMatchObject({ title: 'E21 — X3', rotation: 'Opção 2 de 2' });
  });
});
