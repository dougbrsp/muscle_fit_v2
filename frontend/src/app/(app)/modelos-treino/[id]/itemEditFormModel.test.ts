import { describe, expect, it, vi } from 'vitest';
import { FREE_EXERCISE_PATCH, newItem, type ItemState } from '@/lib/workout-plan-template-form';
import { effectiveItem } from '@/lib/alternative-rotation';
import type { EquipmentExerciseLink } from '@/lib/equipment-exercises-types';

vi.mock('@/lib/advanced-techniques', () => ({
  getAdvancedTechniqueDefaultSetsCount: (code: string | null) => (code === 'fst7' ? 7 : null),
}));

import {
  FREE_EXERCISE_SUMMARY,
  FREE_EXERCISE_VALUE,
  formLayout,
  headerText,
  itemKindChangePatch,
  muscleGroupChangePatch,
  openSections,
  pairChoicePatch,
  pairSelectData,
  pairSelectValue,
  peakCommitValue,
  peakToggleValue,
  prescriptionLine,
  techniqueChangePatch,
} from './itemEditFormModel';

function item(patch: Partial<ItemState> = {}): ItemState {
  return { ...newItem('equipment'), ...patch };
}

const pair = (equipment_id: number, exercise_id: number, extra: Partial<EquipmentExerciseLink> = {}) =>
  ({
    equipment_id,
    exercise_id,
    equipment_name: `Eq${equipment_id}`,
    exercise_name: `Ex${exercise_id}`,
    exercise_amazfit_name: null,
    photo_url: null,
    has_photo: false,
    ...extra,
  }) as EquipmentExerciseLink;

describe('formLayout', () => {
  it('equipamento por reps tem as três seções; fora de reps sem técnicas', () => {
    expect(formLayout('equipment_series', item({ measure: 'reps' }))).toEqual({
      kind: 'equipment',
      showKindSelect: false,
      sections: ['techniques', 'alternatives', 'more'],
    });
    expect(formLayout('equipment_series', item({ measure: 'duration' })).sections).toEqual(['alternatives', 'more']);
  });
  it('cardio no modo equipamento não tem seções nem Tipo', () => {
    expect(formLayout('equipment_series', item({ item_kind: 'cardio' }))).toEqual({
      kind: 'cardio',
      showKindSelect: false,
      sections: [],
    });
  });
  it('percent_budget: grupo muscular ou cardio, com Tipo e Demais opções', () => {
    expect(formLayout('percent_budget', item({ item_kind: 'muscle_group' }))).toEqual({
      kind: 'muscle_group',
      showKindSelect: true,
      sections: ['more'],
    });
    expect(formLayout('percent_budget', item({ item_kind: 'cardio' })).kind).toBe('cardio');
  });
});

describe('openSections', () => {
  it('em leitura abre todas; em edição respeita o estado e descarta seção indisponível', () => {
    expect(openSections(true, [], ['techniques', 'more'])).toEqual(['techniques', 'more']);
    expect(openSections(false, [], ['techniques', 'more'])).toEqual([]);
    expect(openSections(false, ['techniques', 'alternatives'], ['alternatives'])).toEqual(['alternatives']);
  });
});

describe('prescriptionLine', () => {
  it('junta séries × reps, RPE da lista e descanso formatado', () => {
    const line = prescriptionLine(item({ sets_count: 4, reps_target: '8-10', rpe_targets_by_set: [8, 8, 8, 8], rest_seconds: 90 }));
    expect(line).toBe('4 × 8-10 · RPE 8 · descanso 1min 30s');
  });
  it('lista RPE diferente por série sem média', () => {
    expect(prescriptionLine(item({ sets_count: 3, reps_target: '10', rpe_targets_by_set: [7, 8, 9.5] }))).toBe(
      '3 × 10 · RPE 7 / 8 / 9,5',
    );
  });
  it('acompanha as séries como o campo de RPE (fitRpeTargets)', () => {
    expect(prescriptionLine(item({ sets_count: 3, reps_target: '10', rpe_targets_by_set: [7, 8, 9, 9.5] }))).toBe(
      '3 × 10 · RPE 7 / 8 / 9',
    );
  });
  it('usa o texto gravado do RPE sem lista e omite descanso nulo', () => {
    expect(prescriptionLine(item({ sets_count: 3, reps_target: '10', rpe_target: '8-9', rest_seconds: null }))).toBe(
      '3 × 10 · RPE 8-9',
    );
  });
  it('sem nada definido devolve null', () => {
    expect(prescriptionLine(item({ sets_count: null, reps_target: null, rpe_targets_by_set: [], rpe_target: null, rest_seconds: null }))).toBeNull();
  });
});

describe('patches copiados do card', () => {
  it('troca de grupo zera par e alternativas', () => {
    expect(muscleGroupChangePatch('5')).toEqual({ muscle_group_id: 5, equipment_id: null, mapping_id: null, alternatives: [] });
    expect(muscleGroupChangePatch(null).muscle_group_id).toBeNull();
  });
  it('par: "free" ou vazio vira exercício livre', () => {
    expect(pairChoicePatch(item(), FREE_EXERCISE_VALUE, [])).toEqual(FREE_EXERCISE_PATCH);
    expect(pairChoicePatch(item(), null, [])).toEqual(FREE_EXERCISE_PATCH);
  });
  it('par já alternativa troca de lugar com a opção 1', () => {
    const it0 = item({ equipment_id: 1, mapping_id: 10, alternatives: [{ equipment_id: 2, mapping_id: 20 }] });
    const patch = pairChoicePatch(it0, '2:20', [pair(1, 10), pair(2, 20)]);
    expect(patch.equipment_id).toBe(2);
    expect(patch.mapping_id).toBe(20);
    expect(patch.alternatives).toEqual([{ equipment_id: 1, mapping_id: 10 }]);
  });
  it('par já alternativa: cada exercício mantém o próprio efetivo (#507)', () => {
    const it0 = item({
      equipment_id: 1,
      mapping_id: 10,
      sets_count: 3,
      rest_seconds: 90,
      alternatives: [{ equipment_id: 2, mapping_id: 20, sets_count: 5 }],
    });
    const patch = pairChoicePatch(it0, '2:20', [pair(1, 10), pair(2, 20)]);
    const after = { ...it0, ...patch } as ItemState;
    expect(patch.sets_count).toBe(5);
    expect(patch.rest_seconds).toBe(90);
    expect(patch.alternatives).toEqual([{ equipment_id: 1, mapping_id: 10, sets_count: 3 }]);
    expect(effectiveItem(after, 1)).toMatchObject({ equipment_id: 1, sets_count: 3, rest_seconds: 90 });
  });
  it('par não preservável (duration 45 s com opção 2 em reps): só troca os pares e mantém os parâmetros de cada posição (#507)', () => {
    const it0 = item({
      equipment_id: 1,
      mapping_id: 10,
      measure: 'duration',
      duration_seconds_target: 45,
      alternatives: [{ equipment_id: 2, mapping_id: 20, measure: 'reps' }],
    });
    const patch = pairChoicePatch(it0, '2:20', [pair(1, 10), pair(2, 20)]);
    expect(patch.equipment_id).toBe(2);
    expect(patch.mapping_id).toBe(20);
    expect(patch.alternatives).toEqual([{ equipment_id: 1, mapping_id: 10, measure: 'reps' }]);
    expect(patch.alternatives?.some((a) => a.measure === 'duration')).toBe(false);
  });
  it('par não preservável: measure duration sobrando na alternativa com item que não é duration é retirada (#507)', () => {
    const it0 = item({
      equipment_id: 1,
      mapping_id: 10,
      measure: 'reps',
      rpe_target: null,
      alternatives: [{ equipment_id: 2, mapping_id: 20, measure: 'duration', rpe_target: '9' }],
    });
    const patch = pairChoicePatch(it0, '2:20', [pair(1, 10), pair(2, 20)]);
    expect(patch.alternatives).toEqual([{ equipment_id: 1, mapping_id: 10, rpe_target: '9' }]);
    expect(patch.alternatives?.[0]).not.toHaveProperty('measure');
  });
  it('técnica só-séries preenche séries e zera aplicações/pausa; outra só grava o código', () => {
    expect(techniqueChangePatch('fst7')).toEqual({
      advanced_technique: 'fst7',
      sets_count: 7,
      advanced_technique_applications: null,
      advanced_technique_duration_seconds: null,
    });
    expect(techniqueChangePatch('drop_set')).toEqual({ advanced_technique: 'drop_set' });
    expect(techniqueChangePatch(null)).toEqual({ advanced_technique: null });
  });
  it('tipo: virar cardio traz a prescrição padrão; continuar cardio não', () => {
    const toCardio = itemKindChangePatch({ item_kind: 'muscle_group' }, 'cardio');
    expect(toCardio.item_kind).toBe('cardio');
    expect(Object.keys(toCardio).length).toBeGreaterThan(1);
    expect(itemKindChangePatch({ item_kind: 'cardio' }, 'cardio')).toEqual({ item_kind: 'cardio' });
    expect(itemKindChangePatch({ item_kind: 'cardio' }, null)).toEqual({ item_kind: 'muscle_group' });
  });
  it('pico de contração liga com o mesmo valor do card', () => {
    expect(peakToggleValue(true)).toBe(2);
    expect(peakToggleValue(false)).toBeNull();
    expect(peakCommitValue(5)).toBe(5);
    expect(peakCommitValue('')).toBe(2);
  });
});

describe('select do par', () => {
  it('primeira opção é o motor escolhe; rótulo igual ao do card', () => {
    const data = pairSelectData([pair(3, 30, { exercise_name: null, exercise_amazfit_name: null })]);
    expect(data[0].value).toBe(FREE_EXERCISE_VALUE);
    expect(data[1]).toEqual({ value: '3:30', label: 'Eq3 — #30' });
  });
  it('valor: par, livre ou nada', () => {
    expect(pairSelectValue({ equipment_id: 1, mapping_id: 2 }, false)).toBe('1:2');
    expect(pairSelectValue({ equipment_id: null, mapping_id: null }, true)).toBe(FREE_EXERCISE_VALUE);
    expect(pairSelectValue({ equipment_id: null, mapping_id: null }, false)).toBeNull();
  });
});

describe('headerText', () => {
  const base = { groupName: 'Peito', mapping: null, freeExercise: false, pairsPending: false, slotSequence: 2, itemIndex: 0 };
  it('com par: "Equipamento — Exercício" e dia/posição', () => {
    expect(headerText({ ...base, kind: 'equipment', item: { equipment_id: 1 }, mapping: pair(1, 10) })).toEqual({
      title: 'Eq1 — Ex10',
      muted: false,
      subtitle: 'Peito · Dia D2 · posição 1',
    });
  });
  it('sem inventar nome: livre, não escolhido e carregando', () => {
    expect(headerText({ ...base, kind: 'equipment', item: { equipment_id: null }, freeExercise: true }).title).toBe(
      FREE_EXERCISE_SUMMARY,
    );
    expect(headerText({ ...base, kind: 'equipment', item: { equipment_id: null } }).title).toBe('Equipamento não escolhido');
    expect(headerText({ ...base, kind: 'equipment', item: { equipment_id: 1 }, pairsPending: true }).title).toBe(
      'Carregando equipamento…',
    );
  });
  it('cardio e grupo muscular', () => {
    expect(headerText({ ...base, kind: 'cardio', item: { equipment_id: null } }).title).toBe('Cardio');
    expect(headerText({ ...base, kind: 'muscle_group', item: { equipment_id: null }, groupName: null })).toEqual({
      title: 'Grupo muscular não escolhido',
      muted: true,
      subtitle: 'Dia D2 · posição 1',
    });
  });
});
