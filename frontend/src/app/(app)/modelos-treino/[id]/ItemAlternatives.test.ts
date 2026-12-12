import { describe, expect, it } from 'vitest';
import { MAX_ALTERNATIVE_OPTIONS, optionForWeek } from '@/lib/alternative-rotation';
import type { EquipmentExerciseLink } from '@/lib/equipment-exercises-types';
import { OPTIONS_VIEWPORT_STYLE, availablePairs, inheritOptionPatch, optionParamPatch, optionButtonsState, optionLabel, rotationSequenceText } from './ItemAlternatives';
import { contributionText, resistanceLines, roleText } from './OptionComparison';

const pair = (equipment_id: number, exercise_id: number, exercise_name: string): EquipmentExerciseLink =>
  ({ equipment_id, exercise_id, exercise_name, equipment_name: `Eq${equipment_id}`, exercise_amazfit_name: null }) as EquipmentExerciseLink;

const PAIRS = [pair(1, 10, 'Rosca Direta'), pair(2, 11, 'Rosca Scott'), pair(3, 12, 'Rosca Martelo'), pair(4, 13, 'Concentrada')];

describe('optionLabel', () => {
  it('resolve "Equipamento — Exercício" pelo catálogo', () => {
    expect(optionLabel({ equipment_id: 2, mapping_id: 11 }, PAIRS)).toEqual({
      text: 'Eq2 — Rosca Scott',
      shortText: 'Rosca Scott',
      inactive: false,
    });
  });
  it('par fora do catálogo: aviso de inativo; carregando não acusa inativo', () => {
    expect(optionLabel({ equipment_id: 9, mapping_id: 99 }, PAIRS).inactive).toBe(true);
    expect(optionLabel({ equipment_id: 9, mapping_id: 99 }, [], true).inactive).toBe(false);
  });
});

describe('encaixe da rolagem', () => {
  // Limite: confere o estilo declarado, não o encaixe real no navegador.
  it('o viewport rolável declara scroll-snap-type horizontal', () => {
    expect(OPTIONS_VIEWPORT_STYLE.scrollSnapType).toBe('x proximity');
  });
});

describe('optionButtonsState', () => {
  it('desabilita nos limites e não remove a única opção', () => {
    expect(optionButtonsState(3, 1)).toEqual({ canLeft: false, canRight: true, canRemove: true });
    expect(optionButtonsState(3, 3)).toEqual({ canLeft: true, canRight: false, canRemove: true });
    expect(optionButtonsState(1, 1).canRemove).toBe(false);
  });
});

describe('availablePairs', () => {
  const base = { mapping_id: 10, equipment_id: 1 };
  it('exclui os pares já usados', () => {
    const ids = availablePairs({ ...base, alternatives: [{ mapping_id: 11, equipment_id: 2 }] }, PAIRS).map((p) => p.exercise_id);
    expect(ids).toEqual([12, 13]);
  });
  it('some ao atingir o máximo', () => {
    const alternatives = PAIRS.slice(1, MAX_ALTERNATIVE_OPTIONS).map((p) => ({ mapping_id: p.exercise_id, equipment_id: p.equipment_id }));
    expect(availablePairs({ ...base, alternatives }, PAIRS)).toEqual([]);
  });
  it('item sem par fixo não oferece adicionar', () => {
    expect(availablePairs({ mapping_id: null, equipment_id: null }, PAIRS)).toEqual([]);
  });
});

describe('rotationSequenceText', () => {
  it('só com mais de uma opção e segue optionForWeek', () => {
    expect(rotationSequenceText(['A'])).toBeNull();
    const names = ['Rosca Direta', 'Rosca Scott', 'Rosca Martelo'];
    const expected = names.map((_, i) => `Semana ${i + 1}: ${names[optionForWeek(3, i + 1) - 1]}`).join(' · ');
    expect(rotationSequenceText(names)).toBe(expected);
  });
});

describe('OptionComparison (puras)', () => {
  const comp = { key: 'k', label: 'Curva', code: 'c', value_label: 'Crescente', known: true };
  const base = { registered: true, status: 's', status_label: 's', confidence: 'c', confidence_label: 'c', reliable: true };
  it('perfil não cadastrado e componente desconhecido nunca mostram valor', () => {
    expect(resistanceLines({ ...base, registered: false, components: [comp] })).toEqual(['Sem perfil cadastrado']);
    expect(resistanceLines({ ...base, components: [comp, { ...comp, label: 'Pico', known: false }] })).toEqual([
      'Curva: Crescente',
      'Pico: desconhecido',
    ]);
  });
  it('papel traduzido só se houver rótulo; grupo sem nome cai em #id', () => {
    expect(roleText('primary')).toBe('Primário');
    expect(roleText('outro')).toBe('outro');
    expect(contributionText({ muscle_group_id: 5, role: 'PRIMARY' }, new Map([[5, 'Bíceps']]))).toBe('Bíceps (Primário)');
    expect(contributionText({ muscle_group_id: 6, role: 'x' }, new Map())).toBe('Grupo #6 (x)');
  });
});

describe('optionParamPatch / inheritOptionPatch (#507)', () => {
  const item = {
    measure: 'reps',
    alternatives: [
      { mapping_id: 2, equipment_id: 3, sets_count: 4, measure: 'max_reps', time_window_seconds: 60 },
      { mapping_id: 4, equipment_id: 5, sets_count: 2, rpe_target: '9', rest_seconds: 30 },
    ],
  };

  it('define o campo só na opção pedida (1-based) sem mutar o original', () => {
    const snap = JSON.stringify(item);
    const { alternatives } = optionParamPatch(item, 3, 'sets_count', 6);
    expect(alternatives![1].sets_count).toBe(6);
    expect(alternatives![0]).toEqual(item.alternatives[0]);
    expect(JSON.stringify(item)).toBe(snap);
  });

  it('vazio, nulo, indefinido e NaN limpam o campo (volta a herdar)', () => {
    for (const raw of ['', null, undefined, Number.NaN]) {
      const alt = optionParamPatch(item, 3, 'sets_count', raw).alternatives![1];
      expect('sets_count' in alt).toBe(false);
      expect(alt.rpe_target).toBe('9');
    }
  });

  it('0 é valor válido e não limpa', () => {
    expect(optionParamPatch(item, 3, 'rest_seconds', 0).alternatives![1].rest_seconds).toBe(0);
  });

  it('trocar a medida para algo que não é max_reps limpa a janela; max_reps mantém', () => {
    const toReps = optionParamPatch(item, 2, 'measure', 'reps').alternatives![0];
    expect(toReps.measure).toBe('reps');
    expect('time_window_seconds' in toReps).toBe(false);
    const clear = optionParamPatch(item, 2, 'measure', null).alternatives![0];
    expect('measure' in clear).toBe(false);
    expect('time_window_seconds' in clear).toBe(false);
    const keep = optionParamPatch(item, 2, 'measure', 'max_reps').alternatives![0];
    expect(keep.time_window_seconds).toBe(60);
  });

  it('inheritOptionPatch limpa todos os parâmetros da opção e mantém o par e as outras opções', () => {
    const out = inheritOptionPatch(item, 3).alternatives!;
    expect(out[1]).toEqual({ mapping_id: 4, equipment_id: 5 });
    expect(out[0]).toEqual(item.alternatives[0]);
    expect(inheritOptionPatch({ alternatives: undefined }, 2).alternatives).toEqual([]);
  });
});
