import { describe, expect, it } from 'vitest';
import { estimateSlotTime } from '@/lib/template-time-estimate';
import { newItem, storedRpeTextOnly, type ItemState } from '@/lib/workout-plan-template-form';
import {
  INCOMPLETE_BLOCK_NOTICE,
  blockIncomplete,
  blockOn,
  blockTogglePatch,
  canOpenAdvanced,
  clearsBlock,
  executionLines,
  exerciseBadges,
  exerciseSummary,
  exerciseTime,
  exerciseTitle,
  hasPrepAndTechnique,
  advancedOptionView,
  routeAdvancedPatch,
  shouldClosePrepOnExternalChange,
} from './advancedEditorModel';
import { MEASURE_VALUES } from '@/lib/set-measures';
import { cardioShortDescribe } from '@/lib/cardio-prescription';
import { MIN_SETS_COUNT } from '@/lib/prescription-defaults';
import { buildAdvancedExerciseCounters, prepBlockTargetSets } from '@/lib/workout-mode-advanced-counters';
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
    ['warmup', 'warmup_sets_count', 'warmup_reps', 'warmup_rest_seconds'],
    ['feeler', 'feeler_set_sets_count', 'feeler_set_reps', 'feeler_set_rest_seconds'],
  ] as const)('%s: desliga zerando os três campos e religa restaurando os três', (block, c, r, d) => {
    const item = eq({ [c]: 3, [r]: 12, [d]: 45 });
    const off = blockTogglePatch(item, block, false);
    expect(off.patch).toEqual({ [c]: null, [r]: null, [d]: null });
    expect(off.remember).toEqual({ [c]: 3, [r]: 12, [d]: 45 });
    const off2 = { ...item, ...off.patch };
    expect(blockOn(off2, block)).toBe(false);
    expect(blockTogglePatch(off2, block, true, off.remember).patch).toEqual({ [c]: 3, [r]: 12, [d]: 45 });
  });

  it.each([
    ['warmup', 'warmup_sets_count', 'warmup_reps', 'warmup_rest_seconds'],
    ['feeler', 'feeler_set_sets_count', 'feeler_set_reps', 'feeler_set_rest_seconds'],
  ] as const)('%s: religar com memória parcial restaura só o que não é null', (block, c, r, d) => {
    expect(blockTogglePatch(eq(), block, true, { [c]: 2, [r]: null, [d]: 30 }).patch).toEqual({ [c]: 2, [d]: 30 });
  });

  it.each([
    ['warmup', 'warmup_sets_count'],
    ['feeler', 'feeler_set_sets_count'],
  ] as const)('%s: ligar sem memória devolve {}; desligar já desligado mantém a memória', (block, key) => {
    expect(blockTogglePatch(eq(), block, true).patch).toEqual({});
    const mem = { [key]: 4 };
    expect(blockTogglePatch(eq(), block, false, mem).remember).toBe(mem);
  });

  it.each([
    ['warmup', 'warmup_sets_count', 'warmup_reps', 'warmup_rest_seconds'],
    ['feeler', 'feeler_set_sets_count', 'feeler_set_reps', 'feeler_set_rest_seconds'],
  ] as const)('%s: bloco incompleto guarda o que foi digitado; três nulos mantêm a memória', (block, c, r, d) => {
    const onlyRest = eq({ [d]: 60 });
    const off = blockTogglePatch(onlyRest, block, false);
    expect(off.remember).toEqual({ [c]: null, [r]: null, [d]: 60 });
    expect(blockTogglePatch(eq(), block, true, off.remember).patch).toEqual({ [d]: 60 });
    expect(blockTogglePatch(eq({ [c]: 3 }), block, false).remember).toEqual({ [c]: 3, [r]: null, [d]: null });
    const mem = { [c]: 4, [r]: 8, [d]: 30 };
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
  it.each([
    ['warmup', 'warmup_sets_count', 'warmup_reps', 'warmup_rest_seconds'],
    ['feeler', 'feeler_set_sets_count', 'feeler_set_reps', 'feeler_set_rest_seconds'],
  ] as const)('%s: ida e volta devolve contagem, reps e descanso', (block, c, r, d) => {
    const before = eq({ [c]: 3, [r]: 12, [d]: 45 });
    const { patch } = blockTogglePatch(before, block, false);
    const after = apply(before, patch);
    const undo = buildUndoPatch(before, patch, after);
    expect(undo).toEqual({ [c]: 3, [r]: 12, [d]: 45 });
    expect(apply(after, undo)).toEqual(before);
  });
  it('reeditar só a contagem prevalece: o Desfazer devolve reps e descanso, não a contagem', () => {
    const before = eq({ warmup_sets_count: 3, warmup_reps: 12, warmup_rest_seconds: 45 });
    const { patch } = blockTogglePatch(before, 'warmup', false);
    const edited = apply(apply(before, patch), { warmup_sets_count: 5 });
    expect(buildUndoPatch(before, patch, edited)).toEqual({ warmup_reps: 12, warmup_rest_seconds: 45 });
  });
});

describe('clearsBlock', () => {
  it.each([
    ['warmup', 'warmup_sets_count'],
    ['feeler', 'feeler_set_sets_count'],
  ] as const)('%s', (block, key) => {
    const reps = block === 'warmup' ? 'warmup_reps' : 'feeler_set_reps';
    const on = eq({ [key]: 3, [reps]: 10 });
    expect(clearsBlock(on, block, { [reps]: null })).toBe(true);
    expect(clearsBlock(eq(), block, { [reps]: null })).toBe(false);
    expect(clearsBlock(eq({ [key]: 3 }), block, { [reps]: null })).toBe(false);
    expect(clearsBlock(on, block, { sets_count: 4 })).toBe(false);
    expect(clearsBlock(on, block, { [reps]: 8 })).toBe(false);
    expect(clearsBlock(on, block, { [key]: null })).toBe(false);
  });
});

describe('exerciseSummary e exerciseBadges', () => {
  it('completo', () => {
    const item = eq({
      warmup_sets_count: 3,
      warmup_reps: 10,
      feeler_set_sets_count: 2,
      feeler_set_reps: 8,
      sets_count: 4,
      advanced_technique: 'drop_set',
    });
    expect(exerciseSummary(item, label)).toBe('Aquec. 3 • Ajuste 2 • Válidas 4 • Drop set');
    expect(exerciseBadges(item, label)).toEqual([
      { key: 'warmup', label: 'Aquec.' },
      { key: 'feeler', label: 'Ajuste' },
      { key: 'technique', label: 'Drop set' },
    ]);
  });
  it('aquecimento e ajuste sem reps: contagem conta como bloco desligado, sem selo', () => {
    const item = eq({ warmup_sets_count: 3, feeler_set_sets_count: 2, sets_count: 4 });
    expect(exerciseSummary(item, label)).toBe('Válidas 4 • Sem técnica');
    expect(exerciseBadges(item, label)).toEqual([]);
  });
  it('contagem nula com reps: o resumo mostra o alvo (piso)', () => {
    const item = eq({ warmup_reps: 10, feeler_set_reps: 8, sets_count: 4 });
    expect(exerciseSummary(item, label)).toBe(`Aquec. ${MIN_SETS_COUNT} • Ajuste ${MIN_SETS_COUNT} • Válidas 4 • Sem técnica`);
  });
  describe('paridade com prepBlockTargetSets', () => {
    const cases: Array<[number | null, number | null, 'warmup' | 'feeler']> = [];
    for (const c of [null, 0, 3]) for (const r of [null, 10]) for (const b of ['warmup', 'feeler'] as const) cases.push([c, r, b]);
    it.each(cases)('contagem %s, reps %s, %s', (count, reps, block) => {
      const item = eq(
        block === 'warmup'
          ? { warmup_sets_count: count, warmup_reps: reps, sets_count: 4 }
          : { feeler_set_sets_count: count, feeler_set_reps: reps, sets_count: 4 },
      );
      const target = prepBlockTargetSets(item, block);
      expect(blockOn(item, block)).toBe(target > 0);
      // Paridade real: o Modo Treino (avançado) usa o mesmo N que o editor.
      const counters = buildAdvancedExerciseCounters({ planExercise: item, loggedSets: [], advancedMode: true });
      const modeTarget = block === 'warmup' ? counters.warmupTarget : counters.feelerTarget;
      expect(modeTarget).toBe(target);
      expect(blockOn(item, block)).toBe(modeTarget > 0);
      const prefix = block === 'warmup' ? 'Aquec.' : 'Ajuste';
      const summary = exerciseSummary(item, label);
      if (target > 0) expect(summary).toContain(`${prefix} ${target} `);
      else expect(summary).not.toContain(prefix);
    });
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
  it('cardio usa o resumo da Semana', () => {
    const cardio = newItem('cardio');
    expect(exerciseSummary(cardio, label)).toBe(cardioShortDescribe(cardio));
    expect(exerciseSummary(newItem('cardio'), label)).not.toContain('Válidas');
  });
  it('medida por tempo', () => {
    expect(exerciseSummary(eq({ measure: 'duration', duration_seconds_target: 30, sets_count: 5 }), label)).toBe(
      'Válidas 5 • Sem técnica',
    );
    const item = eq({ measure: 'duration', duration_seconds_target: 30 });
    expect(exerciseSummary(item, label)).toBe('Válidas 3 • Sem técnica');
    const time = exerciseTime(item);
    expect(time.breakdown.work).toBeGreaterThan(0);
    const work = executionLines(item, false, label).find((l) => l.key === 'work');
    expect(work?.seconds).toBe(time.breakdown.work);
    expect(work?.detail).toContain('30');
  });
});

describe('hasPrepAndTechnique', () => {
  it('só com medida por reps em equipamento', () => {
    expect(hasPrepAndTechnique('equipment_series', eq())).toBe(true);
    expect(hasPrepAndTechnique('equipment_series', eq({ measure: 'duration' }))).toBe(false);
    expect(hasPrepAndTechnique('percent_budget', eq())).toBe(false);
  });
});

describe('exerciseTitle', () => {
  const name = (p: { mapping_id: number }) => (p.mapping_id === 7 ? 'Supino' : undefined);
  it('cardio, exercício, fallback de nome, grupo e não escolhido', () => {
    expect(exerciseTitle(newItem('cardio'), 1, name, 'Peito')).toBe('Cardio');
    expect(exerciseTitle(eq({ mapping_id: 7, equipment_id: 2 }), 1, name, 'Peito')).toBe('Supino');
    expect(exerciseTitle(eq({ mapping_id: 9, equipment_id: 2 }), 1, name, 'Peito')).toBe('Exercício #9');
    expect(exerciseTitle(eq({ muscle_group_id: 1 }), 1, name, 'Peito')).toBe('Peito');
    expect(exerciseTitle(eq({ muscle_group_id: 1 }), 1, name, undefined)).toBe('Grupo não identificado');
    expect(exerciseTitle(eq({ mapping_id: null, equipment_id: null, muscle_group_id: null }), 1, name, 'Peito')).toBe(
      'Exercício não escolhido',
    );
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
  it('contagem nula com reps: o detalhe mostra o alvo, não null', () => {
    const lines = executionLines(eq({ warmup_reps: 12, feeler_set_reps: 10 }), true, label);
    expect(lines[0].detail).toBe(`${MIN_SETS_COUNT} × 12 reps`);
    expect(lines[1].detail).toBe(`${MIN_SETS_COUNT} × 10 reps`);
    expect(`${lines[0].detail}${lines[1].detail}`).not.toContain('null');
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

describe('blockIncomplete', () => {
  it.each([
    ['warmup', 'warmup_sets_count', 'warmup_reps'],
    ['feeler', 'feeler_set_sets_count', 'feeler_set_reps'],
  ] as const)('%s', (block, count, reps) => {
    expect(blockIncomplete(eq({ [count]: 3, [reps]: null }), block, true)).toBe(true);
    expect(blockIncomplete(eq({ [count]: null, [reps]: null }), block, true)).toBe(true);
    expect(blockIncomplete(eq({ [count]: 3, [reps]: null }), block, false)).toBe(false);
    expect(blockIncomplete(eq({ [count]: 3, [reps]: null }), block)).toBe(false);
    expect(blockIncomplete(eq({ [count]: 3, [reps]: 10 }), block, true)).toBe(false);
    expect(blockIncomplete(eq({ [count]: null, [reps]: 10 }), block, true)).toBe(false);
    expect(blockIncomplete(eq({ [count]: 0, [reps]: 10 }), block, true)).toBe(false);
    expect(INCOMPLETE_BLOCK_NOTICE[block].length).toBeGreaterThan(0);
  });
});

describe('shouldClosePrepOnExternalChange', () => {
  it('mudança externa que deixa os três nulos fecha', () => {
    expect(shouldClosePrepOnExternalChange([3, 10, 60], [null, null, null], false)).toBe(true);
    expect(shouldClosePrepOnExternalChange([3, 10, 60], [undefined, null, undefined], false)).toBe(true);
  });
  it('mudança própria não fecha', () => {
    expect(shouldClosePrepOnExternalChange([3, 10, 60], [null, null, null], true)).toBe(false);
  });
  it('mudança externa com algum campo preenchido não fecha', () => {
    expect(shouldClosePrepOnExternalChange([3, 10, 60], [null, 8, null], false)).toBe(false);
  });
  it('nada mudou não fecha', () => {
    expect(shouldClosePrepOnExternalChange([null, null, null], [null, null, null], false)).toBe(false);
    expect(shouldClosePrepOnExternalChange([3, 10, 60], [3, 10, 60], false)).toBe(false);
  });
});

describe('edição avançada por opção da rotação (#507)', () => {
  const rot = (over: Partial<ItemState> = {}): ItemState =>
    eq({
      mapping_id: 1,
      equipment_id: 1,
      sets_count: 3,
      rest_seconds: 90,
      alternatives: [
        { mapping_id: 2, equipment_id: 1 },
        { mapping_id: 3, equipment_id: 1 },
      ],
      ...over,
    });
  const apply = (item: ItemState, patch: Partial<ItemState>): ItemState => ({ ...item, ...patch });

  it('opção 1 e item sem alternativas: patch inalterado', () => {
    const patch = { sets_count: 5, rest_seconds: 60 };
    expect(routeAdvancedPatch(eq(), 1, patch)).toBe(patch);
    expect(routeAdvancedPatch(rot(), 1, patch)).toBe(patch);
  });

  it('opção 2: séries, descanso, medida e janela gravam na opção, sem tocar item nem opção 3', () => {
    const item = rot();
    const out = routeAdvancedPatch(item, 2, { sets_count: 5, rest_seconds: 45 });
    expect(out.sets_count).toBeUndefined();
    expect(out.rest_seconds).toBeUndefined();
    expect(out.alternatives?.[0]).toMatchObject({ sets_count: 5, rest_seconds: 45 });
    expect(out.alternatives?.[1]).toEqual(item.alternatives![1]);
    const m = routeAdvancedPatch(item, 2, { measure: MEASURE_VALUES.max_reps, time_window_seconds: 30 });
    expect(m.measure).toBeUndefined();
    expect(m.time_window_seconds).toBeUndefined();
    expect(m.alternatives?.[0]).toMatchObject({ measure: MEASURE_VALUES.max_reps, time_window_seconds: 30 });
    expect(m.alternatives?.[1]).toEqual(item.alternatives![1]);
  });

  it('RPE por série na opção 2 vira texto da opção; item intacto', () => {
    const out = routeAdvancedPatch(rot(), 2, { rpe_targets_by_set: [9, 10, 10], rpe_edited: true });
    expect('rpe_targets_by_set' in out).toBe(false);
    expect('rpe_edited' in out).toBe(false);
    expect('rpe_target' in out).toBe(false);
    expect(out.alternatives?.[0].rpe_target).toBe('9 / 10 / 10');
    expect(out.alternatives?.[1].rpe_target ?? null).toBeNull();
  });

  it('campo compartilhado na opção 2 vai para o item', () => {
    const out = routeAdvancedPatch(rot(), 2, { reps_target: '12', advanced_technique: 'drop_set' });
    expect(out).toEqual({ reps_target: '12', advanced_technique: 'drop_set' });
  });

  it('valor vazio ou nulo limpa e volta a herdar', () => {
    const item = rot({
      alternatives: [{ mapping_id: 2, equipment_id: 1, sets_count: 5, rest_seconds: 45 }, { mapping_id: 3, equipment_id: 1 }],
    });
    const out = routeAdvancedPatch(item, 2, { sets_count: null, rest_seconds: '' as unknown as number });
    expect(out.alternatives?.[0].sets_count ?? null).toBeNull();
    expect(out.alternatives?.[0].rest_seconds ?? null).toBeNull();
    expect(advancedOptionView(apply(item, out), 2).sets_count).toBe(3);
  });

  it('Tempo na opção 2: {} com item em reps; aplica com item por tempo', () => {
    expect(routeAdvancedPatch(rot(), 2, { measure: MEASURE_VALUES.duration })).toEqual({});
    const timed = rot({ measure: MEASURE_VALUES.duration });
    const out = routeAdvancedPatch(timed, 2, { measure: MEASURE_VALUES.duration });
    expect(out.alternatives?.[0].measure).toBe(MEASURE_VALUES.duration);
  });

  it('trocar a medida da opção 2 para reps tira a janela própria', () => {
    const item = rot({
      alternatives: [
        { mapping_id: 2, equipment_id: 1, measure: MEASURE_VALUES.max_reps, time_window_seconds: 30 },
        { mapping_id: 3, equipment_id: 1 },
      ],
    });
    const out = routeAdvancedPatch(item, 2, { measure: MEASURE_VALUES.reps });
    expect(out.alternatives?.[0].time_window_seconds ?? null).toBeNull();
    expect(out.alternatives?.[0].measure).toBe(MEASURE_VALUES.reps);
  });

  it('advancedOptionView: medida própria, RPE em texto e opção 1', () => {
    const item = rot({
      alternatives: [
        { mapping_id: 2, equipment_id: 1, measure: MEASURE_VALUES.max_reps, time_window_seconds: 30, rpe_target: '9 / 10' },
        { mapping_id: 3, equipment_id: 1 },
      ],
    });
    const v = advancedOptionView(item, 2);
    expect(v.measure).toBe(MEASURE_VALUES.max_reps);
    expect(v.rpe_target).toBe('9 / 10');
    expect(v.rpe_targets_by_set).toEqual([]);
    expect(v.rpe_edited).toBe(false);
    expect(advancedOptionView(item, 1)).toEqual(item);
  });

  it('advancedOptionView: RPE em faixa "9-10" fica literal, sem rampa', () => {
    const item = rot({
      alternatives: [{ mapping_id: 2, equipment_id: 1, rpe_target: '9-10' }, { mapping_id: 3, equipment_id: 1 }],
    });
    const v = advancedOptionView(item, 2);
    expect(v.rpe_target).toBe('9-10');
    expect(v.rpe_targets_by_set).toEqual([]);
    expect(v.rpe_edited).toBe(false);
    expect(storedRpeTextOnly(v)).toBe('9-10');
  });

  it('advancedOptionView: opção sem RPE próprio mantém o RPE do item', () => {
    const item = rot({
      rpe_target: '8',
      rpe_targets_by_set: [8, 8, 9],
      rpe_edited: true,
      alternatives: [{ mapping_id: 2, equipment_id: 1 }, { mapping_id: 3, equipment_id: 1 }],
    });
    const v = advancedOptionView(item, 2);
    expect(v.rpe_target).toBe('8');
    expect(v.rpe_targets_by_set).toEqual([8, 8, 9]);
    expect(v.rpe_edited).toBe(true);
  });

  it('exerciseSummary e exerciseTime com a semana da opção 2 refletem a opção', () => {
    const item = rot({
      alternatives: [{ mapping_id: 2, equipment_id: 1, sets_count: 6, rest_seconds: 30 }, { mapping_id: 3, equipment_id: 1 }],
    });
    expect(exerciseSummary(item, label, 1)).toContain('Válidas 3');
    expect(exerciseSummary(item, label, 2)).toContain('Válidas 6');
    expect(exerciseTime(item, 2)).toEqual(estimateSlotTime([{ ...item, sets_count: 6, rest_seconds: 30 }]));
    expect(exerciseTime(item, 2)).not.toEqual(exerciseTime(item, 1));
  });
});
