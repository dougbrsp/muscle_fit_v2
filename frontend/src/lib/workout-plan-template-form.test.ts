import { describe, expect, it } from 'vitest';

import {
  addOptionPatch,
  duplicateSlot,
  canAddOption,
  countSlotSafetyWarnings,
  hydrateSlotsWithItemIds,
  itemOptions,
  moveOptionPatch,
  removeOptionPatch,
  FREE_EXERCISE_PATCH,
  isFreeExerciseItem,
  hydrateSlots,
  isNormalSlotWithoutItems,
  itemMeasureSummary,
  MEASURE_SELECT_DATA,
  measureChangePatch,
  newItem,
  newSlot,
  pairSelectionPatch,
  safetyWarningsForItem,
  slotsToPayload,
  storedRpeTextOnly,
  validateSlots,
  type ItemState,
  type SlotState,
} from './workout-plan-template-form';
import { WARMUP_TYPE_CODE } from './strength-set-plan';
import { ADVANCED_BLOCK_PRESENCE_FIELDS, DEFAULT_MEASURE, MEASURE_LIMITS, MEASURE_OPTIONS, MEASURE_VALUES } from './set-measures';
import motorConstants from './motor-constants.generated.json';
import { OPTION_PARAM_FIELDS, effectiveItem, reorderOptionsPreservingEffective } from './alternative-rotation';
import { cardioMode } from './cardio-prescription';
import { gridPayload, resolveGrid } from './slot-grid';
import type {
  TemplateSafetyWarning,
  WorkoutPlanTemplateSlot,
  WorkoutPlanTemplateSlotItem,
} from './workout-plan-templates-types';

// Fixtures no formato do backend (GET do modelo / rascunho de periodização).
function apiItem(overrides: Partial<WorkoutPlanTemplateSlotItem>): WorkoutPlanTemplateSlotItem {
  return {
    item_order: 1,
    item_kind: 'equipment',
    muscle_group_id: null,
    mapping_id: null,
    equipment_id: null,
    sets_count: null,
    reps_target: null,
    rpe_target: null,
    prioritize: false,
    cardio_duration_minutes: null,
    priority_min_pct: null,
    priority_max_pct: null,
    advanced_technique: null,
    advanced_technique_applications: null,
    advanced_technique_duration_seconds: null,
    warmup_sets_count: null,
    warmup_reps: null,
    warmup_rest_seconds: null,
    feeler_set_sets_count: null,
    feeler_set_reps: null,
    feeler_set_rest_seconds: null,
    peak_contraction_seconds: null,
    rest_seconds: null,
    ...overrides,
  };
}

function apiSlot(overrides: Partial<WorkoutPlanTemplateSlot>): WorkoutPlanTemplateSlot {
  return {
    sequence: 1,
    name: 'Dia',
    weekday: null,
    slot_type: 'normal',
    priority_min_pct: null,
    priority_max_pct: null,
    items: [],
    ...overrides,
  };
}

// Estado local montado à mão (sem passar pela hidratação).
function item(overrides: Partial<ItemState>): ItemState {
  return { ...newItem(overrides.item_kind ?? 'muscle_group'), ...overrides };
}

function slot(overrides: Partial<SlotState>): SlotState {
  return { ...newSlot(1), name: 'A', ...overrides };
}

function warning(overrides: Partial<TemplateSafetyWarning>): TemplateSafetyWarning {
  return {
    slot_sequence: 1,
    slot_name: 'A',
    item_order: 1,
    muscle_group_id: null,
    mapping_id: null,
    equipment_id: null,
    code: 'RPE_ABOVE_SAFE_CEILING',
    message: 'RPE acima do teto',
    technique: null,
    max_safe_rpe: null,
    rpe_target: null,
    ...overrides,
  };
}

describe('newItem / newSlot', () => {
  it('preenche os padrões por tipo de item', () => {
    expect(newItem('muscle_group').sets_count).toBe(3);
    expect(newItem('equipment').sets_count).toBe(3);
    expect(newItem('cardio').sets_count).toBeNull();
    expect(newItem('cardio').cardio_duration_minutes).toBe(20);
    expect(newItem('equipment').cardio_duration_minutes).toBeNull();
    expect(newItem('equipment').rest_seconds).toBeNull();
    expect(newItem('equipment').prioritize).toBe(false);
  });

  it('nomeia o slot novo pela sequência e começa vazio', () => {
    const s = newSlot(4);
    expect(s.name).toBe('Dia 4');
    expect(s.slot_type).toBe('normal');
    expect(s.weekday).toBeNull();
    expect(s.items).toEqual([]);
  });

  it('gera localId distinto a cada item', () => {
    expect(newItem('cardio').localId).not.toBe(newItem('cardio').localId);
  });
});

describe('hydrateSlots -> slotsToPayload (round-trip)', () => {
  const fromApi: WorkoutPlanTemplateSlot[] = [
    apiSlot({
      sequence: 7,
      name: 'Pernas',
      weekday: 3,
      items: [
        apiItem({
          item_order: 1,
          item_kind: 'equipment',
          muscle_group_id: 10,
          mapping_id: 200,
          equipment_id: 300,
          sets_count: 7,
          reps_target: '8-12',
          rpe_target: '8',
          prioritize: true,
          advanced_technique: 'fst7',
          advanced_technique_applications: 3,
          advanced_technique_duration_seconds: 15,
          warmup_sets_count: 2,
          warmup_reps: 12,
          warmup_rest_seconds: 60,
          feeler_set_sets_count: 1,
          feeler_set_reps: 5,
          feeler_set_rest_seconds: 90,
          peak_contraction_seconds: 2,
          rest_seconds: 120,
        }),
        apiItem({
          item_order: 2,
          item_kind: 'equipment',
          muscle_group_id: 11,
          mapping_id: 201,
          equipment_id: 301,
          sets_count: 3,
          advanced_technique: 'drop_set',
          advanced_technique_applications: 2,
          advanced_technique_duration_seconds: 10,
        }),
      ],
    }),
    apiSlot({
      sequence: 2,
      name: 'Cardio',
      slot_type: 'descanso',
      items: [
        apiItem({
          item_order: 1,
          item_kind: 'cardio',
          cardio_duration_minutes: 30,
          // Lixo que o payload de cardio nunca envia.
          muscle_group_id: 99,
          sets_count: 4,
          reps_target: '10',
          rest_seconds: 45,
        }),
      ],
    }),
  ];

  it('ordena pelos `sequence` do backend e renumera como índice + 1', () => {
    const payload = slotsToPayload(hydrateSlots(fromApi));
    expect(payload.map((s) => [s.sequence, s.name])).toEqual([
      [1, 'Cardio'],
      [2, 'Pernas'],
    ]);
    expect(payload[1].weekday).toBe(3);
    expect(payload[1].items.map((i) => i.item_order)).toEqual([1, 2]);
  });

  it('M97 F3: o override do objetivo do item sobrevive ao round-trip; cardio vai sem', () => {
    const goal = 'qualquer-valor-da-api';
    const slots = [
      apiSlot({
        sequence: 1,
        items: [
          apiItem({ item_order: 1, item_kind: 'equipment', training_goal: goal }),
          apiItem({ item_order: 2, item_kind: 'muscle_group', training_goal: goal }),
          apiItem({ item_order: 3, item_kind: 'equipment' }),
          apiItem({ item_order: 4, item_kind: 'cardio', training_goal: goal }),
        ],
      }),
    ];
    const [slot] = slotsToPayload(hydrateSlots(slots));
    expect(slot.items.map((i) => i.training_goal)).toEqual([goal, goal, null, null]);
  });

  it('não altera a entrada ao ordenar', () => {
    hydrateSlots(fromApi);
    expect(fromApi.map((s) => s.sequence)).toEqual([7, 2]);
  });

  it('FST-7/GVT: aplicações e pausa vão zeradas; demais campos de equipamento passam', () => {
    const [, pernas] = slotsToPayload(hydrateSlots(fromApi));
    const fst7 = pernas.items[0];
    expect(fst7.advanced_technique).toBe('fst7');
    expect(fst7.sets_count).toBe(7);
    expect(fst7.advanced_technique_applications).toBeNull();
    expect(fst7.advanced_technique_duration_seconds).toBeNull();
    expect(fst7).toMatchObject({
      muscle_group_id: 10,
      mapping_id: 200,
      equipment_id: 300,
      reps_target: '8-12',
      rpe_target: '8',
      prioritize: true,
      warmup_sets_count: 2,
      warmup_reps: 12,
      warmup_rest_seconds: 60,
      feeler_set_sets_count: 1,
      feeler_set_reps: 5,
      feeler_set_rest_seconds: 90,
      peak_contraction_seconds: 2,
      rest_seconds: 120,
      cardio_duration_minutes: null,
      priority_min_pct: null,
      priority_max_pct: null,
    });
  });

  it('GVT também zera aplicações e pausa', () => {
    const s = slot({
      items: [
        item({
          item_kind: 'equipment',
          advanced_technique: 'gvt',
          advanced_technique_applications: 4,
          advanced_technique_duration_seconds: 20,
        }),
      ],
    });
    const [payloadSlot] = slotsToPayload([s]);
    expect(payloadSlot.items[0].advanced_technique_applications).toBeNull();
    expect(payloadSlot.items[0].advanced_technique_duration_seconds).toBeNull();
  });

  it('técnica com aplicações (drop-set) mantém aplicações e pausa', () => {
    const [, pernas] = slotsToPayload(hydrateSlots(fromApi));
    expect(pernas.items[1].advanced_technique).toBe('drop_set');
    expect(pernas.items[1].advanced_technique_applications).toBe(2);
    expect(pernas.items[1].advanced_technique_duration_seconds).toBe(10);
  });

  it('cardio só envia duração e priorizado; o resto vai nulo', () => {
    const [cardio] = slotsToPayload(hydrateSlots(fromApi));
    expect(cardio.slot_type).toBe('descanso');
    expect(cardio.items[0]).toMatchObject({
      item_order: 1,
      item_kind: 'cardio',
      cardio_duration_minutes: 30,
      muscle_group_id: null,
      sets_count: null,
      reps_target: null,
      rest_seconds: null,
      advanced_technique: null,
    });
  });

  it('rest_seconds ausente no backend (Modelo anterior à Fase 7) vira null', () => {
    const legacyItem = apiItem({ item_kind: 'equipment' }) as Partial<WorkoutPlanTemplateSlotItem>;
    delete legacyItem.rest_seconds;
    const [hydrated] = hydrateSlots([apiSlot({ items: [legacyItem as WorkoutPlanTemplateSlotItem] })]);
    expect(hydrated.items[0].rest_seconds).toBeNull();
  });

  it('grupo muscular envia faixa de prioridade e zera campos de equipamento', () => {
    const s = slot({
      items: [
        item({
          item_kind: 'muscle_group',
          muscle_group_id: 5,
          mapping_id: 1,
          equipment_id: 2,
          priority_min_pct: 10,
          priority_max_pct: 30,
          rest_seconds: 60,
          warmup_sets_count: 2,
        }),
      ],
    });
    const [payloadSlot] = slotsToPayload([s]);
    expect(payloadSlot.items[0]).toMatchObject({
      muscle_group_id: 5,
      mapping_id: null,
      equipment_id: null,
      sets_count: 3,
      priority_min_pct: 10,
      priority_max_pct: 30,
      rest_seconds: null,
      warmup_sets_count: null,
    });
  });

  it('hidratação gera localIds novos para slots e itens', () => {
    const hydrated = hydrateSlots(fromApi);
    const ids = [...hydrated.map((s) => s.localId), ...hydrated.flatMap((s) => s.items.map((i) => i.localId))];
    expect(new Set(ids).size).toBe(ids.length);
  });

  it('grade gravada volta no payload junto com os slots', () => {
    const three = [apiSlot({ sequence: 1 }), apiSlot({ sequence: 2 }), apiSlot({ sequence: 3 })];
    const hydrated = hydrateSlots(three);
    const grid = resolveGrid(2, 2, hydrated.length);
    expect({ ...gridPayload(grid, hydrated.length), slots: slotsToPayload(hydrated).map((s) => s.sequence) }).toEqual({
      grid_rows: 2,
      grid_cols: 2,
      slots: [1, 2, 3],
    });
  });

  it('grade NULL no GET sai como a padrão no save (sempre os dois campos)', () => {
    const five = [1, 2, 3, 4, 5].map((sequence) => apiSlot({ sequence }));
    const hydrated = hydrateSlots(five);
    expect(gridPayload(resolveGrid(null, null, hydrated.length), hydrated.length)).toEqual({
      grid_rows: 2,
      grid_cols: 4,
    });
  });
});

describe('set_plan (#508): eco no PUT replace-all', () => {
  const setPlan = [
    { type: 'top_set', load_pct: 85, load_basis: 'e1rm', reps_min: 3, reps_max: 5, rpe: 8.5, rest_seconds: 180 },
    { type: 'back_off', load_pct: 75, load_basis: 'e1rm', reps_min: 6, reps_max: 8, rpe: 8, rest_seconds: 120 },
  ];

  it('item hidratado com set_plan sai igual no payload', () => {
    const [payloadSlot] = slotsToPayload(
      hydrateSlots([apiSlot({ items: [apiItem({ item_kind: 'equipment', set_plan: setPlan })] })]),
    );
    expect(payloadSlot.items[0].set_plan).toEqual(setPlan);
  });

  it('item sem set_plan não leva a chave no payload', () => {
    const [payloadSlot] = slotsToPayload(hydrateSlots([apiSlot({ items: [apiItem({ item_kind: 'equipment' })] })]));
    expect('set_plan' in payloadSlot.items[0]).toBe(false);
  });

  it('newItem nasce com set_plan nulo', () => {
    expect(newItem('muscle_group').set_plan).toBeNull();
    expect(newItem('equipment').set_plan).toBeNull();
  });
});

describe('validateSlots', () => {
  const okEquipment = () =>
    item({ item_kind: 'equipment', muscle_group_id: 1, equipment_id: 2, mapping_id: 3, sets_count: 3 });

  it('item de força: sets_count é pulado, mas reps e carga são exigidas por série', () => {
    const run = (plan: object[], sets: number | null = null) =>
      validateSlots([slot({ items: [{ ...okEquipment(), sets_count: sets, set_plan: plan as never }] })], 'equipment_series', null);
    const good = { type: 'work', load_pct: 80, load_basis: 'e1rm', reps_min: 5, reps_max: 5 };
    expect(run([good])).toBeNull();
    expect(run([good, { ...good, reps_min: null }])).toMatch(/série 2/);
    expect(run([{ ...good, reps_min: 6, reps_max: 5 }])).toMatch(/série 1/);
    expect(run([{ ...good, reps_max: 999 }])).toMatch(/reps/);
    expect(run([{ ...good, load_pct: null }])).toMatch(/carga/);
    expect(run([{ ...good, load_pct: undefined, load_basis: undefined, load_kg: 0 }])).toMatch(/carga/);
    expect(run([{ type: 'work', load_kg: 100, reps_min: 5, reps_max: 5 }])).toBeNull();
  });

  it('série em cluster: ignora reps escondidas e valida os 3 campos do cluster', () => {
    const run = (plan: object[]) =>
      validateSlots([slot({ items: [{ ...okEquipment(), sets_count: null, set_plan: plan as never }] })], 'equipment_series', null);
    const cluster = { blocks: 3, reps_per_block: 2, intra_rest_seconds: 20 };
    const row = { type: 'work', load_kg: 100, cluster };
    expect(run([row])).toBeNull();
    expect(run([{ ...row, cluster: { ...cluster, blocks: null } }])).toMatch(/série 1.*blocos/);
    expect(run([{ ...row, cluster: { ...cluster, blocks: 99 } }])).toMatch(/blocos/);
    expect(run([{ ...row, cluster: { ...cluster, reps_per_block: 1.5 } }])).toMatch(/reps por bloco/);
    expect(run([{ ...row, cluster: { ...cluster, intra_rest_seconds: 0 } }])).toMatch(/descanso entre blocos/);
    expect(run([{ ...row, load_kg: null }])).toMatch(/carga/);
  });

  it('plano só de aquecimento não vale: exige série de trabalho e cita o slot', () => {
    const w = { type: WARMUP_TYPE_CODE, load_kg: 20, reps_min: 10, reps_max: 10 };
    const run = (plan: object[]) =>
      validateSlots([slot({ name: 'Peito', items: [{ ...okEquipment(), sets_count: null, set_plan: plan as never }] })], 'equipment_series', null);
    expect(run([w])).toMatch(/Slot "Peito".*série de trabalho/);
    expect(run([w, { ...w, type: 'work' }])).toBeNull();
  });

  it('no máximo 8 slots (espelha o backend)', () => {
    const nine = Array.from({ length: 9 }, () => slot({}));
    expect(validateSlots(nine, 'percent_budget', null)).toBe('Um modelo pode ter no máximo 8 slots.');
    expect(validateSlots(nine.slice(0, 8), 'percent_budget', null)).toBeNull();
  });

  it('legado acima de 8 aceita até a quantidade já gravada', () => {
    const ten = Array.from({ length: 10 }, () => slot({}));
    expect(validateSlots(ten, 'percent_budget', null, { maxSlots: 10, grid: null })).toBeNull();
    expect(validateSlots([...ten, slot({})], 'percent_budget', null, { maxSlots: 10 })).toBe(
      'Um modelo pode ter no máximo 10 slots.',
    );
  });

  it('a grade precisa comportar todos os slots', () => {
    const three = [slot({}), slot({}), slot({})];
    expect(validateSlots(three, 'percent_budget', null, { grid: { rows: 1, cols: 2 } })).toBe(
      'A grade 1x2 comporta 2 slots, mas o modelo tem 3.',
    );
    expect(validateSlots(three, 'percent_budget', null, { grid: { rows: 1, cols: 3 } })).toBeNull();
  });

  it('exige ao menos 1 slot', () => {
    expect(validateSlots([], 'percent_budget', null)).toBe('Um modelo precisa de pelo menos 1 slot.');
  });

  it('aceita um modelo válido em cada modo', () => {
    expect(
      validateSlots([slot({ items: [item({ muscle_group_id: 1 })] })], 'percent_budget', null),
    ).toBeNull();
    expect(validateSlots([slot({ items: [okEquipment()] })], 'equipment_series', null)).toBeNull();
    expect(validateSlots([slot({ items: [] })], 'percent_budget', null)).toBeNull();
  });

  it('slot de descanso só aceita cardio', () => {
    const s = slot({ name: 'Folga', slot_type: 'descanso', items: [item({ muscle_group_id: 1 })] });
    expect(validateSlots([s], 'percent_budget', null)).toContain('Slot "Folga" (descanso)');
    const cardioOnly = slot({ slot_type: 'descanso', items: [item({ item_kind: 'cardio' })] });
    expect(validateSlots([cardioOnly], 'percent_budget', null)).toBeNull();
  });

  it('no máximo 3 itens priorizados por slot', () => {
    const items = [1, 2, 3, 4].map((id) => item({ muscle_group_id: id, prioritize: true }));
    expect(validateSlots([slot({ items })], 'percent_budget', null)).toContain('no máximo 3 itens');
    expect(validateSlots([slot({ items: items.slice(0, 3) })], 'percent_budget', null)).toBeNull();
  });

  it('grupo muscular não é permitido no modo equipment_series', () => {
    const s = slot({ items: [item({ muscle_group_id: 1 })] });
    expect(validateSlots([s], 'equipment_series', null)).toContain('não permite itens de grupo muscular');
  });

  it('grupo muscular precisa de grupo selecionado', () => {
    expect(validateSlots([slot({ items: [item({})] })], 'percent_budget', null)).toContain(
      'precisa de um grupo selecionado',
    );
  });

  it('equipamento só no modo equipment_series e completo', () => {
    expect(validateSlots([slot({ items: [okEquipment()] })], 'percent_budget', null)).toContain(
      'itens de equipamento só são permitidos',
    );
    // M101b: par pela metade é inválido; só o grupo = exercício livre.
    const missingMapping = { ...okEquipment(), mapping_id: null };
    expect(validateSlots([slot({ items: [missingMapping] })], 'equipment_series', null)).toContain(
      'par equipamento — exercício',
    );
    const missingEquipment = { ...okEquipment(), equipment_id: null };
    expect(validateSlots([slot({ items: [missingEquipment] })], 'equipment_series', null)).toContain(
      'par equipamento — exercício',
    );
    const freeExercise = { ...okEquipment(), equipment_id: null, mapping_id: null };
    expect(validateSlots([slot({ items: [freeExercise] })], 'equipment_series', null)).toBeNull();
    const noGroup = { ...freeExercise, muscle_group_id: null };
    expect(validateSlots([slot({ items: [noGroup] })], 'equipment_series', null)).toContain(
      'grupo muscular selecionado',
    );
    const zeroSets = { ...okEquipment(), sets_count: 0 };
    expect(validateSlots([slot({ items: [zeroSets] })], 'equipment_series', null)).toContain(
      'ao menos 1 série de trabalho',
    );
  });

  it('cardio precisa da duração mínima do dono', () => {
    const s = slot({ items: [item({ item_kind: 'cardio', cardio_duration_minutes: 0 })] });
    expect(validateSlots([s], 'percent_budget', null)).toContain(
      `duração de pelo menos ${motorConstants.cardio_prescription.limits.cardio_duration_minutes.min} min`,
    );
  });

  it('faixa de prioridade exige min e max juntos e min <= max', () => {
    const onlyMin = slot({ items: [item({ muscle_group_id: 1, priority_min_pct: 10 })] });
    expect(validateSlots([onlyMin], 'percent_budget', null)).toContain('preenchidos juntos');
    const inverted = slot({ items: [item({ muscle_group_id: 1, priority_min_pct: 50, priority_max_pct: 10 })] });
    expect(validateSlots([inverted], 'percent_budget', null)).toContain('mínima não pode ser maior');
  });

  it('com Meta de Ativação vinculada, Min%/Max% do grupo muscular são obrigatórios', () => {
    const s = slot({ items: [item({ muscle_group_id: 1 })] });
    expect(validateSlots([s], 'percent_budget', '7')).toContain('obrigatório quando o modelo tem Meta de Ativação');
    const filled = slot({ items: [item({ muscle_group_id: 1, priority_min_pct: 10, priority_max_pct: 20 })] });
    expect(validateSlots([filled], 'percent_budget', '7')).toBeNull();
    // Cardio não usa faixa de prioridade.
    const cardio = slot({ items: [item({ item_kind: 'cardio' })] });
    expect(validateSlots([cardio], 'percent_budget', '7')).toBeNull();
  });

  it('devolve o primeiro erro encontrado, na ordem dos slots', () => {
    const bad1 = slot({ name: 'Primeiro', items: [item({})] });
    const bad2 = slot({ name: 'Segundo', items: [item({ item_kind: 'cardio', cardio_duration_minutes: null })] });
    expect(validateSlots([bad1, bad2], 'percent_budget', null)).toContain('Slot "Primeiro"');
  });
});

describe('safetyWarningsForItem / countSlotSafetyWarnings', () => {
  const s = slot({
    items: [
      item({ item_kind: 'equipment', muscle_group_id: 1, equipment_id: 10, mapping_id: 100 }),
      item({ item_kind: 'equipment', muscle_group_id: 2, equipment_id: 20, mapping_id: 200 }),
      item({ item_kind: 'cardio' }),
    ],
  });

  it('sem avisos, conta zero', () => {
    expect(countSlotSafetyWarnings([], 0, s)).toBe(0);
    expect(safetyWarningsForItem([], 0, 0, s.items[0])).toEqual([]);
  });

  it('casa por slot_sequence/item_order (1-based) e confirma a identidade do item', () => {
    const all = [
      warning({ slot_sequence: 1, item_order: 1, mapping_id: 100, equipment_id: 10, muscle_group_id: 1 }),
      // Posição certa, identidade errada (item foi trocado desde o save).
      warning({ slot_sequence: 1, item_order: 2, mapping_id: 999 }),
      // Outro slot.
      warning({ slot_sequence: 2, item_order: 1 }),
    ];
    expect(safetyWarningsForItem(all, 0, 0, s.items[0])).toHaveLength(1);
    expect(safetyWarningsForItem(all, 0, 1, s.items[1])).toEqual([]);
    expect(countSlotSafetyWarnings(all, 0, s)).toBe(1);
    // O mesmo slot na 2ª posição do ciclo casa só o aviso de slot_sequence 2.
    expect(countSlotSafetyWarnings(all, 1, s)).toBe(1);
  });

  it('conta itens com aviso, não avisos', () => {
    const all = [
      warning({ item_order: 1, code: 'RPE_ABOVE_SAFE_CEILING' }),
      warning({ item_order: 1, code: 'MODEL_TECHNIQUE_INVALID' }),
      warning({ item_order: 3 }),
    ];
    expect(safetyWarningsForItem(all, 0, 0, s.items[0])).toHaveLength(2);
    expect(countSlotSafetyWarnings(all, 0, s)).toBe(2);
  });

  it('campos de identidade nulos no aviso não restringem o casamento', () => {
    const all = [warning({ item_order: 2, mapping_id: null, equipment_id: null, muscle_group_id: null })];
    expect(countSlotSafetyWarnings(all, 0, s)).toBe(1);
  });
});

describe('isNormalSlotWithoutItems', () => {
  it('avisa no slot normal sem nenhum item', () => {
    expect(isNormalSlotWithoutItems({ slot_type: 'normal', items: [] })).toBe(true);
  });

  it('não avisa no slot de descanso, mesmo vazio', () => {
    expect(isNormalSlotWithoutItems({ slot_type: 'descanso', items: [] })).toBe(false);
  });

  it('não avisa no slot normal com itens (inclusive só cardio)', () => {
    expect(isNormalSlotWithoutItems({ slot_type: 'normal', items: [newItem('equipment')] })).toBe(false);
    expect(isNormalSlotWithoutItems({ slot_type: 'normal', items: [newItem('cardio')] })).toBe(false);
  });

  it('retrato do Modelo 28: só os slots 4 e 8 ("Descanso", normais e vazios) são avisados', () => {
    const slots: SlotState[] = [1, 2, 3, 4, 5, 6, 7, 8].map((sequence) => ({
      ...newSlot(sequence),
      items: sequence === 4 || sequence === 8 ? [] : [newItem('equipment')],
    }));
    const avisados = slots.flatMap((slot, index) => (isNormalSlotWithoutItems(slot) ? [index + 1] : []));
    expect(avisados).toEqual([4, 8]);
  });
});

// Lote T2: o editor ainda não edita a medida da série (T4), mas salvar o Modelo
// pelo editor atual não pode apagar a medida por tempo / máximo gravada.
describe('medida da série no round-trip do editor (Lote T2)', () => {
  it('preserva medida, tempo por série e janela do item de equipamento', () => {
    const [hydrated] = hydrateSlots([
      apiSlot({
        items: [
          apiItem({
            item_kind: 'equipment',
            muscle_group_id: 1,
            mapping_id: 2,
            equipment_id: 3,
            sets_count: 3,
            measure: MEASURE_VALUES.duration,
            duration_seconds_target: 60,
          }),
          apiItem({
            item_order: 2,
            item_kind: 'equipment',
            muscle_group_id: 1,
            mapping_id: 4,
            equipment_id: 5,
            sets_count: 2,
            measure: MEASURE_VALUES.max_reps,
            time_window_seconds: 30,
          }),
        ],
      }),
    ]);
    const [payload] = slotsToPayload([hydrated]);
    expect(payload.items[0]).toMatchObject({
      measure: MEASURE_VALUES.duration,
      duration_seconds_target: 60,
      time_window_seconds: null,
    });
    expect(payload.items[1]).toMatchObject({
      measure: MEASURE_VALUES.max_reps,
      duration_seconds_target: null,
      time_window_seconds: 30,
    });
  });

  it('item sem medida (API antiga) e item novo vão sem medida (= repetições)', () => {
    const [hydrated] = hydrateSlots([apiSlot({ items: [apiItem({ sets_count: 3 })] })]);
    const [payload] = slotsToPayload([hydrated, slot({ items: [newItem('equipment')] })]);
    expect(payload.items[0].measure).toBeNull();
    expect(slotsToPayload([slot({ items: [newItem('equipment')] })])[0].items[0].measure).toBeNull();
  });

  it('fora do item de equipamento a medida não vai no payload', () => {
    const [payload] = slotsToPayload([
      slot({ items: [item({ item_kind: 'muscle_group', measure: MEASURE_VALUES.duration, duration_seconds_target: 60 })] }),
    ]);
    expect(payload.items[0]).toMatchObject({ measure: null, duration_seconds_target: null, time_window_seconds: null });
  });
});

// Lote T4: o card de equipamento edita a medida. Vocabulário e limites vêm do
// espelho (`set-measures.ts`); aqui só a forma do estado do editor.
describe('medida da série no editor (Lote T4)', () => {
  const equipmentItem = (overrides: Partial<ItemState> = {}) =>
    item({
      item_kind: 'equipment',
      muscle_group_id: 1,
      mapping_id: 2,
      equipment_id: 3,
      sets_count: 3,
      reps_target: '8-12',
      rpe_target: '8',
      advanced_technique: 'drop_set',
      advanced_technique_applications: 2,
      advanced_technique_duration_seconds: 10,
      warmup_sets_count: 2,
      warmup_reps: 12,
      warmup_rest_seconds: 60,
      feeler_set_sets_count: 1,
      feeler_set_reps: 5,
      feeler_set_rest_seconds: 90,
      peak_contraction_seconds: 2,
      ...overrides,
    });
  const advancedCleared = {
    reps_target: null,
    advanced_technique: null,
    advanced_technique_applications: null,
    advanced_technique_duration_seconds: null,
    warmup_sets_count: null,
    warmup_reps: null,
    warmup_rest_seconds: null,
    feeler_set_sets_count: null,
    feeler_set_reps: null,
    feeler_set_rest_seconds: null,
    peak_contraction_seconds: null,
  };

  it('o Select usa as opções e rótulos do dono, na ordem dele', () => {
    expect(MEASURE_SELECT_DATA).toEqual(MEASURE_OPTIONS.map((o) => ({ value: o.value, label: o.label })));
  });

  it('trocar para tempo limpa reps, bloco avançado e janela; marca como escolhida', () => {
    const after = { ...equipmentItem({ time_window_seconds: 30 }), ...measureChangePatch(MEASURE_VALUES.duration) };
    expect(after).toMatchObject({
      ...advancedCleared,
      measure: MEASURE_VALUES.duration,
      time_window_seconds: null,
      measure_touched: true,
      sets_count: 3,
      rpe_target: '8',
    });
  });

  it('fora de reps limpa todo campo que o dono conta como bloco avançado', () => {
    for (const kind of [MEASURE_VALUES.duration, MEASURE_VALUES.max_reps]) {
      const patch = measureChangePatch(kind) as Record<string, unknown>;
      for (const field of ADVANCED_BLOCK_PRESENCE_FIELDS) {
        expect(patch, field).toHaveProperty(field, null);
      }
    }
  });

  it('trocar para máximo de reps limpa reps, bloco avançado e tempo por série', () => {
    const after = { ...equipmentItem({ duration_seconds_target: 60 }), ...measureChangePatch(MEASURE_VALUES.max_reps) };
    expect(after).toMatchObject({ ...advancedCleared, measure: MEASURE_VALUES.max_reps, duration_seconds_target: null });
  });

  it('voltar para reps limpa só os campos de tempo; o resto do item fica', () => {
    const before = equipmentItem({ measure: MEASURE_VALUES.duration, duration_seconds_target: 60, reps_target: null });
    expect({ ...before, ...measureChangePatch(DEFAULT_MEASURE) }).toMatchObject({
      measure: DEFAULT_MEASURE,
      duration_seconds_target: null,
      time_window_seconds: null,
      advanced_technique: 'drop_set',
      warmup_reps: 12,
    });
  });

  it('payload de item por tempo sai sem os campos que o servidor recusaria', () => {
    const edited = { ...equipmentItem(), ...measureChangePatch(MEASURE_VALUES.duration), duration_seconds_target: 45 };
    const [payload] = slotsToPayload([slot({ items: [edited] })]);
    expect(payload.items[0]).toMatchObject({
      ...advancedCleared,
      measure: MEASURE_VALUES.duration,
      duration_seconds_target: 45,
      time_window_seconds: null,
    });
    expect(payload.items[0]).not.toHaveProperty('measure_touched');
  });

  describe('exercício livre (M101b)', () => {
    it('o item livre é só o grupo, sem par', () => {
      const withGroup = { ...newItem('equipment'), muscle_group_id: 3 };
      expect(isFreeExerciseItem(withGroup)).toBe(true);
      expect(isFreeExerciseItem({ ...withGroup, mapping_id: 8, equipment_id: 7 })).toBe(false);
      expect(isFreeExerciseItem({ ...withGroup, mapping_id: 8 })).toBe(false);
      expect(isFreeExerciseItem(newItem('equipment'))).toBe(false); // sem grupo
      expect(isFreeExerciseItem({ ...newItem('cardio'), muscle_group_id: 3 })).toBe(false);
    });

    it('a opção do motor limpa o par e mantém o grupo', () => {
      const pair = { ...newItem('equipment'), muscle_group_id: 3, equipment_id: 7, mapping_id: 8 };
      expect(isFreeExerciseItem({ ...pair, ...FREE_EXERCISE_PATCH })).toBe(true);
    });
  });

  describe('pré-seleção pelo default_measure do par', () => {
    it('item novo pega a medida sugerida do par e limpa o incompatível', () => {
      const fresh = { ...newItem('equipment'), reps_target: '10' };
      const patch = pairSelectionPatch(fresh, 7, 8, MEASURE_VALUES.duration);
      expect(patch).toMatchObject({ equipment_id: 7, mapping_id: 8, measure: MEASURE_VALUES.duration, reps_target: null });
      expect(patch.measure_touched).toBeUndefined();
    });

    it('par sem sugestão (ou desconhecida) volta à medida padrão do dono enquanto o usuário não mexeu', () => {
      const auto = { ...newItem('equipment'), measure: MEASURE_VALUES.duration, duration_seconds_target: 60 };
      expect(pairSelectionPatch(auto, 7, 8, null)).toMatchObject({ measure: DEFAULT_MEASURE, duration_seconds_target: null });
      expect(pairSelectionPatch(auto, 7, 8, 'xpto')).toMatchObject({ measure: DEFAULT_MEASURE });
    });

    it('mesma medida: só troca o par, sem limpar nada', () => {
      const fresh: ItemState = { ...newItem('equipment'), reps_target: '10' };
      expect(pairSelectionPatch(fresh, 7, 8, DEFAULT_MEASURE)).toEqual({
        equipment_id: 7,
        mapping_id: 8,
      });
    });

    it('depois de o usuário escolher a medida, o par não muda mais nada', () => {
      const touched = { ...newItem('equipment'), ...measureChangePatch(DEFAULT_MEASURE) };
      expect(pairSelectionPatch(touched, 7, 8, MEASURE_VALUES.duration)).toEqual({ equipment_id: 7, mapping_id: 8 });
    });

    it('item hidratado (salvo ou da Periodização) conta como escolhido', () => {
      const [hydrated] = hydrateSlots([
        apiSlot({ items: [apiItem({ sets_count: 3, measure: DEFAULT_MEASURE, reps_target: '10' })] }),
      ]);
      expect(pairSelectionPatch(hydrated.items[0], 7, 8, MEASURE_VALUES.duration)).toEqual({
        equipment_id: 7,
        mapping_id: 8,
      });
    });
  });

  it('round-trip de item reps sem tocar a medida: payload idêntico ao que veio', () => {
    const reps = apiItem({
      item_kind: 'equipment',
      muscle_group_id: 1,
      mapping_id: 2,
      equipment_id: 3,
      sets_count: 4,
      reps_target: '8-12',
      rpe_target: '8',
      advanced_technique: 'drop_set',
      advanced_technique_applications: 2,
      advanced_technique_duration_seconds: 10,
      warmup_sets_count: 1,
      warmup_reps: 12,
      warmup_rest_seconds: 60,
      peak_contraction_seconds: 2,
      rest_seconds: 90,
      measure: DEFAULT_MEASURE,
      duration_seconds_target: null,
      time_window_seconds: null,
      // M97 F3: a API devolve o override (null = herda) e o payload o ecoa.
      training_goal: null,
    });
    const [payload] = slotsToPayload(hydrateSlots([apiSlot({ items: [reps] })]));
    expect(payload.items[0]).toEqual(reps);
  });

  it('resumo do card recolhido: só fora de reps, com séries e unidade do dono', () => {
    const maxLabel = MEASURE_OPTIONS.find((o) => o.value === MEASURE_VALUES.max_reps)!.shortLabel;
    const base = { sets_count: 3, duration_seconds_target: null, time_window_seconds: null };
    expect(itemMeasureSummary(equipmentItem())).toBeNull();
    expect(itemMeasureSummary({ ...base, measure: MEASURE_VALUES.duration, duration_seconds_target: 60 })).toBe('3 × 60 s');
    expect(itemMeasureSummary({ ...base, measure: MEASURE_VALUES.max_reps, time_window_seconds: 30 })).toBe(
      `3 × ${maxLabel} em 30 s`,
    );
    expect(itemMeasureSummary({ ...base, measure: MEASURE_VALUES.max_reps })).toBe(`3 × ${maxLabel}`);
  });

  describe('validateSlots: forma da medida com os limites do dono', () => {
    const check = (overrides: Partial<ItemState>) =>
      validateSlots([slot({ items: [equipmentItem({ ...advancedCleared, ...overrides })] })], 'equipment_series', null);

    it('tempo exige o tempo por série dentro dos limites', () => {
      expect(check({ measure: MEASURE_VALUES.duration })).toMatch(/tempo por série/);
      expect(
        check({ measure: MEASURE_VALUES.duration, duration_seconds_target: MEASURE_LIMITS.durationSecondsMax + 1 }),
      ).toMatch(/tempo por série/);
      expect(check({ measure: MEASURE_VALUES.duration, duration_seconds_target: MEASURE_LIMITS.durationSecondsMin })).toBeNull();
    });

    it('janela do máximo é opcional, mas dentro dos limites quando preenchida', () => {
      expect(check({ measure: MEASURE_VALUES.max_reps })).toBeNull();
      expect(check({ measure: MEASURE_VALUES.max_reps, time_window_seconds: MEASURE_LIMITS.timeWindowSecondsMin - 1 })).toMatch(
        /janela/,
      );
      expect(check({ measure: MEASURE_VALUES.max_reps, time_window_seconds: MEASURE_LIMITS.timeWindowSecondsMax })).toBeNull();
    });
  });
});

// M98 C0: a prescrição de cardio (colunas da 095) ainda não tem tela, mas o PUT
// é replace-all — o editor atual repassa os campos para não apagá-los.
describe('prescrição de cardio no editor atual (M98 C0)', () => {
  const hiit = {
    cardio_mode: 'hiit',
    cardio_warmup_minutes: 10,
    cardio_cooldown_minutes: 5,
    cardio_target_zone: null,
    hiit_low_seconds: 90,
    hiit_high_seconds: 30,
    hiit_low_zone: 2,
    hiit_high_zone: 4,
    hiit_rounds: 8,
  };

  it('hidrata e devolve no payload os campos novos do item de cardio', () => {
    const slots = hydrateSlots([
      apiSlot({ items: [apiItem({ item_kind: 'cardio', muscle_group_id: null, cardio_duration_minutes: null, ...hiit })] }),
    ]);
    const payload = slotsToPayload(slots)[0].items[0];
    expect(payload).toMatchObject(hiit);
    expect(payload.cardio_duration_minutes).toBeNull();
  });

  it('item que não é cardio não leva os campos novos', () => {
    const payload = slotsToPayload([slot({ items: [item({ item_kind: 'muscle_group', muscle_group_id: 1 })] })])[0]
      .items[0];
    expect('cardio_mode' in payload).toBe(false);
  });

  it('cardio novo nasce com a duração padrão do dono', () => {
    expect(newItem('cardio').cardio_duration_minutes).toBe(
      motorConstants.cardio_prescription.defaults.continuous.cardio_duration_minutes,
    );
  });

  it('HIIT não exige a duração do Normal (a validação completa é do backend)', () => {
    const s = slot({ items: [item({ item_kind: 'cardio', cardio_duration_minutes: null, ...hiit })] });
    expect(validateSlots([s], 'percent_budget', null)).toBeNull();
  });

  it('M98 C1: cardio novo nasce Normal com todos os padrões do dono', () => {
    const novo = newItem('cardio');
    expect(novo.cardio_mode).toBe(motorConstants.cardio_prescription.default_mode);
    expect(novo).toMatchObject(motorConstants.cardio_prescription.defaults.continuous);
    expect(novo.hiit_rounds).toBeNull();
    expect('cardio_mode' in newItem('equipment')).toBe(false);
  });

  it('M98 C1: cardio antigo (só duração) abre como Normal e volta igual no save', () => {
    const [hydrated] = hydrateSlots([
      apiSlot({ items: [apiItem({ item_kind: 'cardio', muscle_group_id: null, cardio_duration_minutes: 25 })] }),
    ]);
    const antigo = hydrated.items[0];
    expect(cardioMode(antigo)).toBe('continuous');
    const payload = slotsToPayload([hydrated])[0].items[0];
    // Nada inventado: o modo e os campos novos seguem vazios (forma canônica de
    // antes da 095 -> o PUT sem mudança não abre versão).
    expect(payload).toMatchObject({
      cardio_duration_minutes: 25,
      cardio_mode: null,
      cardio_warmup_minutes: null,
      cardio_cooldown_minutes: null,
      cardio_target_zone: null,
    });
  });
});

describe('RPE esperado por série no payload (#146)', () => {
  const payloadOf = (state: ItemState) => slotsToPayload([slot({ items: [state] })])[0].items[0];

  it('editado: envia a lista (ajustada às séries) e nenhum texto divergente', () => {
    const p = payloadOf(
      item({ item_kind: 'equipment', sets_count: 4, rpe_target: '7-8', rpe_targets_by_set: [7, 8], rpe_edited: true }),
    );
    expect(p.rpe_targets_by_set).toEqual([7, 8, 8, 8]);
    expect(p.rpe_target).toBeNull();
  });

  it('editado: lista maior que as séries é cortada no fim (evita 422)', () => {
    const p = payloadOf(item({ sets_count: 2, rpe_targets_by_set: [7, 8, 9], rpe_edited: true }));
    expect(p.rpe_targets_by_set).toEqual([7, 8]);
  });

  it('editado e limpo: envia [] (sem alvo)', () => {
    const p = payloadOf(item({ sets_count: 3, rpe_target: null, rpe_targets_by_set: [], rpe_edited: true }));
    expect(p.rpe_targets_by_set).toEqual([]);
    expect(p.rpe_target).toBeNull();
  });

  it('não editado: reenvia o texto e não envia lista', () => {
    const p = payloadOf(item({ sets_count: 2, rpe_target: '7-8-9', rpe_targets_by_set: [7, 8] }));
    expect(p.rpe_target).toBe('7-8-9');
    expect('rpe_targets_by_set' in p).toBe(false);
  });

  describe('round-trip "7-8-9" com 2 séries (backend devolve a lista truncada)', () => {
    const hydrate = (sets: number) =>
      hydrateSlots([apiSlot({ items: [apiItem({ sets_count: 2, rpe_target: '7-8-9', rpe_targets_by_set: [7, 8] })] })])
        .map((s) => ({ ...s, items: s.items.map((i) => ({ ...i, sets_count: sets })) }))[0];

    it('sem tocar: texto preservado e sem lista', () => {
      const p = slotsToPayload([hydrate(2)])[0].items[0];
      expect(p.rpe_target).toBe('7-8-9');
      expect('rpe_targets_by_set' in p).toBe(false);
    });

    it('mudar só o nº de séries: texto preservado e sem lista', () => {
      const p = slotsToPayload([hydrate(4)])[0].items[0];
      expect(p.rpe_target).toBe('7-8-9');
      expect('rpe_targets_by_set' in p).toBe(false);
    });

    it('editar uma série: lista enviada e texto null', () => {
      const s = hydrate(2);
      s.items[0] = { ...s.items[0], rpe_targets_by_set: [7, 9], rpe_target: null, rpe_edited: true };
      const p = slotsToPayload([s])[0].items[0];
      expect(p.rpe_targets_by_set).toEqual([7, 9]);
      expect(p.rpe_target).toBeNull();
    });

    it('limpar tudo: envia []', () => {
      const s = hydrate(2);
      s.items[0] = { ...s.items[0], rpe_targets_by_set: [], rpe_target: null, rpe_edited: true };
      const p = slotsToPayload([s])[0].items[0];
      expect(p.rpe_targets_by_set).toEqual([]);
      expect(p.rpe_target).toBeNull();
    });
  });

  it('texto legado sem lista (rascunho): mantém o texto e não envia lista', () => {
    const p = payloadOf(item({ rpe_target: '8-9', rpe_targets_by_set: [] }));
    expect(p.rpe_target).toBe('8-9');
    expect('rpe_targets_by_set' in p).toBe(false);
  });

  it('hidrata a lista do backend (mostrada no campo) e o round-trip reenvia só o texto', () => {
    const [hydrated] = hydrateSlots([
      apiSlot({ items: [apiItem({ sets_count: 5, rpe_target: '7-8-9', rpe_targets_by_set: [7, 8, 9, 9, 9] })] }),
    ]);
    expect(hydrated.items[0].rpe_targets_by_set).toEqual([7, 8, 9, 9, 9]);
    const p = slotsToPayload([hydrated])[0].items[0];
    expect(p.rpe_target).toBe('7-8-9');
    expect('rpe_targets_by_set' in p).toBe(false);
  });

  it('séries nulas: a rampa gravada é mostrada inteira e a edição não a aumenta', () => {
    const [hydrated] = hydrateSlots([
      apiSlot({ items: [apiItem({ item_kind: 'muscle_group', sets_count: null, rpe_target: '7-8-9-9-9', rpe_targets_by_set: [7, 8, 9, 9, 9] })] }),
    ]);
    const edited = { ...hydrated.items[0], rpe_targets_by_set: [7, 8, 9, 9, 9], rpe_edited: true };
    expect(slotsToPayload([{ ...hydrated, items: [edited] }])[0].items[0].rpe_targets_by_set).toEqual([7, 8, 9, 9, 9]);
  });

  describe('texto gravado sem lista (rascunho/semente da IA)', () => {
    const seeded = () =>
      hydrateSlots([apiSlot({ items: [apiItem({ sets_count: 3, rpe_target: '7-8-9', rpe_targets_by_set: undefined })] })])[0];

    it('detecta o estado e preserva o texto literal sem ligar rpe_edited', () => {
      const i = seeded().items[0];
      expect(i.rpe_edited).toBeUndefined();
      expect(storedRpeTextOnly(i)).toBe('7-8-9');
    });

    it('sem tocar: reenvia o texto e nenhuma lista', () => {
      const p = slotsToPayload([seeded()])[0].items[0];
      expect(p.rpe_target).toBe('7-8-9');
      expect('rpe_targets_by_set' in p).toBe(false);
    });

    it('após definir por série: lista enviada e texto null; estado some', () => {
      const s = seeded();
      s.items[0] = { ...s.items[0], rpe_targets_by_set: [7, 7, 7], rpe_target: null, rpe_edited: true };
      expect(storedRpeTextOnly(s.items[0])).toBeNull();
      const p = slotsToPayload([s])[0].items[0];
      expect(p.rpe_targets_by_set).toEqual([7, 7, 7]);
      expect(p.rpe_target).toBeNull();
    });

    it('lista do backend e item sem alvo não entram no estado', () => {
      expect(storedRpeTextOnly(item({ rpe_target: '7-8', rpe_targets_by_set: [7, 8] }))).toBeNull();
      expect(storedRpeTextOnly(item({ rpe_target: null, rpe_targets_by_set: [] }))).toBeNull();
      expect(storedRpeTextOnly(item({ rpe_target: '  ', rpe_targets_by_set: [] }))).toBeNull();
    });
  });
});

describe('alternativas da posição (#356)', () => {
  const P1 = { mapping_id: 100, equipment_id: 10 };
  const P2 = { mapping_id: 200, equipment_id: 20 };
  const P3 = { mapping_id: 300, equipment_id: 30 };
  const P4 = { mapping_id: 400, equipment_id: 40 };
  const eq = (o: Partial<ItemState> = {}) => item({ item_kind: 'equipment', muscle_group_id: 1, ...P1, ...o });
  const apply = (it: ItemState, patch: Partial<ItemState> | null): ItemState => {
    expect(patch).not.toBeNull();
    if (patch === null) throw new Error('patch nulo');
    return { ...it, ...patch };
  };

  it('ida e volta hydrate -> slotsToPayload com e sem alternativas', () => {
    const api: WorkoutPlanTemplateSlot = {
      sequence: 1,
      name: 'A',
      weekday: null,
      slot_type: 'normal',
      priority_min_pct: null,
      priority_max_pct: null,
      items: [
        apiItem({ item_order: 1, muscle_group_id: 1, ...P1, alternatives: [P2, P3], sets_count: 3 }),
        apiItem({ item_order: 2, muscle_group_id: 1, ...P4, sets_count: 3 }),
      ],
    };
    const state = hydrateSlotsWithItemIds([api]).slots;
    expect(state[0].items[0].alternatives).toEqual([P2, P3]);
    expect(state[0].items[1].alternatives).toBeUndefined();
    const [a, b] = slotsToPayload(state)[0].items;
    expect(a.alternatives).toEqual([P2, P3]);
    expect('alternatives' in b).toBe(false);
  });

  it('item "o motor escolhe", cardio e grupo muscular não enviam alternativas', () => {
    const free = eq({ mapping_id: null, equipment_id: null, alternatives: [P2] });
    const cardio = item({ item_kind: 'cardio', alternatives: [P2] });
    const grp = item({ item_kind: 'muscle_group', alternatives: [P2] });
    for (const p of slotsToPayload([slot({ items: [free, cardio, grp] })])[0].items) {
      expect('alternatives' in p).toBe(false);
    }
  });

  it('adicionar respeita o máximo do espelho e recusa par repetido', () => {
    let it = eq();
    expect(itemOptions(it)).toEqual([P1]);
    expect(canAddOption(it, P1)).toBe(false);
    expect(addOptionPatch(it, P1)).toEqual({});
    it = apply(it, addOptionPatch(it, P2));
    expect(it.alternatives).toEqual([P2]);
    it = apply(it, addOptionPatch(it, P3));
    expect(itemOptions(it)).toEqual([P1, P2, P3]);
    expect(motorConstants.alternative_rotation.max_options).toBe(itemOptions(it).length);
    expect(addOptionPatch(it, P4)).toEqual({});
    expect(addOptionPatch(newItem('equipment'), P2)).toEqual({});
  });

  it('remover: opção 3, opção 1 promove a 2, única opção não sai', () => {
    const it = eq({ alternatives: [P2, P3] });
    expect(itemOptions(apply(it, removeOptionPatch(it, 3)))).toEqual([P1, P2]);
    expect(itemOptions(apply(it, removeOptionPatch(it, 1)))).toEqual([P2, P3]);
    expect(removeOptionPatch(eq(), 1)).toEqual({});
  });

  it('mover: troca vizinhos, mover para a 1 troca o par sem tocar na medida, limites são no-op', () => {
    const it = eq({ alternatives: [P2, P3], measure: 'duration', measure_touched: false });
    const moved = apply(it, moveOptionPatch(it, 2, -1));
    expect(itemOptions(moved)).toEqual([P2, P1, P3]);
    expect(moved).toMatchObject({ ...P2, measure: 'duration', measure_touched: false });
    expect(itemOptions(apply(it, moveOptionPatch(it, 2, 1)))).toEqual([P1, P3, P2]);
    expect(moveOptionPatch(it, 1, -1)).toEqual({});
    expect(moveOptionPatch(it, 3, 1)).toEqual({});
  });

  describe('preservação do efetivo por exercício (#507)', () => {
    const full = (o: Partial<ItemState> = {}) =>
      eq({ sets_count: 3, rpe_target: '8', rest_seconds: 90, measure: 'reps', duration_seconds_target: null, time_window_seconds: null, ...o });
    const withParams = () =>
      full({
        alternatives: [
          { ...P2, sets_count: 5, measure: 'max_reps', time_window_seconds: 30 },
          { ...P3, rest_seconds: 45, rpe_target: '9' },
        ],
      });
    const FIELDS = [...OPTION_PARAM_FIELDS, 'duration_seconds_target'] as const;
    // efetivo por par (equipment:mapping), só campos de prescrição
    const byPair = (it: ItemState) => {
      const out: Record<string, unknown> = {};
      for (const k of itemOptions(it).keys()) {
        const e = effectiveItem(it, k) as unknown as Record<string, unknown>;
        out[`${e.equipment_id}:${e.mapping_id}`] = Object.fromEntries(FIELDS.map((f) => [f, e[f] ?? null]));
      }
      return out;
    };

    it('mover opção 2 para a 1, com troca de medida', () => {
      const it = withParams();
      const after = apply(it, moveOptionPatch(it, 2, -1));
      expect(itemOptions(after).map((o) => o.mapping_id)).toEqual([200, 100, 300]);
      expect(byPair(after)).toEqual(byPair(it));
    });

    it('mover a opção 1 para a 2 e a 3 para a 2', () => {
      const it = withParams();
      expect(byPair(apply(it, moveOptionPatch(it, 1, 1)))).toEqual(byPair(it));
      expect(byPair(apply(it, moveOptionPatch(it, 3, -1)))).toEqual(byPair(it));
    });

    it('remover a opção 1 mantém o efetivo dos que ficam', () => {
      const it = withParams();
      const after = apply(it, removeOptionPatch(it, 1));
      const { [`${P1.equipment_id}:${P1.mapping_id}`]: _gone, ...expected } = byPair(it);
      void _gone;
      expect(itemOptions(after).map((o) => o.mapping_id)).toEqual([200, 300]);
      expect(byPair(after)).toEqual(expected);
    });

    it('remover a opção 3 não mexe nas demais', () => {
      const it = withParams();
      const after = apply(it, removeOptionPatch(it, 3));
      expect(byPair(after)[`${P2.equipment_id}:${P2.mapping_id}`]).toEqual(byPair(it)[`${P2.equipment_id}:${P2.mapping_id}`]);
    });

    it('reordenar direto (trocar opção 1 e 2) preserva o efetivo', () => {
      const it = withParams();
      const after = apply(it, reorderOptionsPreservingEffective(it, [1, 0, 2]));
      expect(byPair(after)).toEqual(byPair(it));
    });

    it('mover duration (45 s) com opção 2 em reps devolve null', () => {
      const it = full({ measure: 'duration', duration_seconds_target: 45, alternatives: [{ ...P2, measure: 'reps' }, P3] });
      expect(moveOptionPatch(it, 2, -1)).toBeNull();
    });

    it('mover com rpe_target nulo e opção 2 com RPE 9 devolve null', () => {
      const it = full({ rpe_target: null, alternatives: [{ ...P2, rpe_target: '9' }, P3] });
      expect(moveOptionPatch(it, 2, -1)).toBeNull();
    });

    it('mover com descanso nulo e opção 2 com descanso devolve null', () => {
      const it = full({ rest_seconds: null, alternatives: [{ ...P2, rest_seconds: 60 }, P3] });
      expect(moveOptionPatch(it, 2, -1)).toBeNull();
    });

    it('remover a opção 1 quando só o removido teria efetivo diferente não é null', () => {
      const it = full({ alternatives: [P2, P3] });
      const patch = removeOptionPatch(it, 1);
      expect(patch).not.toBeNull();
      expect(itemOptions(apply(it, patch)).map((o) => o.mapping_id)).toEqual([200, 300]);
    });

    it('measure nulo e opção 2 max_reps: reordenar grava reps na rebaixada e preserva o efetivo', () => {
      const it = full({ measure: null, alternatives: [{ ...P2, measure: 'max_reps' }, P3] });
      const after = apply(it, moveOptionPatch(it, 2, -1));
      expect(itemOptions(after).map((o) => o.mapping_id)).toEqual([200, 100, 300]);
      expect(after.alternatives?.[0]).toMatchObject({ ...P1, measure: 'reps' });
      const norm = (it2: ItemState) =>
        Object.fromEntries(Object.entries(byPair(it2)).map(([k, v]) => [k, { ...(v as object), measure: (v as { measure: unknown }).measure ?? 'reps' }]));
      expect(norm(after)).toEqual(norm(it));
    });

    it('sem parâmetros nunca devolve null', () => {
      const it = full({ alternatives: [P2, P3] });
      for (const [i, d] of [[2, -1], [3, -1], [1, 1], [2, 1]] as const) expect(moveOptionPatch(it, i, d)).not.toBeNull();
      for (const i of [1, 2, 3]) expect(removeOptionPatch(it, i)).not.toBeNull();
    });

    it('sem parâmetros por opção a saída é só par e alternativas, como antes', () => {
      const it = full({ alternatives: [P2, P3] });
      expect(moveOptionPatch(it, 2, -1)).toEqual({ ...P2, alternatives: [P1, P3] });
      expect(removeOptionPatch(it, 1)).toEqual({ ...P2, alternatives: [P3] });
    });
  });

  it('payload: janela de alternativa sem medida sai fora de max_reps e fica em max_reps', () => {
    const alt = { ...P2, time_window_seconds: 30 };
    const repsItem = eq({ measure: 'reps', alternatives: [alt] });
    const maxItem = eq({ measure: 'max_reps', time_window_seconds: 20, alternatives: [alt] });
    const [r, m] = slotsToPayload([slot({ items: [repsItem, maxItem] })])[0].items;
    expect(r.alternatives).toEqual([P2]);
    expect(m.alternatives).toEqual([{ ...P2, time_window_seconds: 30 }]);
  });

  it('"o motor escolhe" zera as alternativas', () => {
    expect(FREE_EXERCISE_PATCH.alternatives).toEqual([]);
    const it = apply(eq({ alternatives: [P2] }), FREE_EXERCISE_PATCH);
    expect(slotsToPayload([slot({ items: [it] })])[0].items[0].alternatives).toBeUndefined();
  });

  it('avisos de segurança por opção: entrada da alternativa vai ao item certo e a contagem bate', () => {
    const s = slot({ items: [eq({ alternatives: [P2, P3] }), eq({ ...P4, alternatives: [] })] });
    const all = [
      warning({ item_order: 1, ...P1 }),
      warning({ item_order: 1, option_index: 3, ...P3 }),
      warning({ item_order: 1, option_index: 2, mapping_id: 999, equipment_id: 20 }),
      warning({ item_order: 2, option_index: 2, ...P2 }),
    ];
    const got = safetyWarningsForItem(all, 0, 0, s.items[0]);
    expect(got.map((w) => w.option_index)).toEqual([undefined, 3]);
    expect(safetyWarningsForItem(all, 0, 1, s.items[1])).toEqual([]);
    expect(countSlotSafetyWarnings(all, 0, s)).toBe(1);
  });
});

describe('duplicateSlot', () => {
  const build = (): SlotState[] => {
    const mk = (name: string): SlotState => {
      const slot = newSlot(0);
      slot.name = name;
      const item = { ...newItem('equipment'), mapping_id: 1, equipment_id: 2, sets_count: 3, rpe_targets_by_set: [7, 8, 9], alternatives: [{ mapping_id: 3, equipment_id: 4 }] };
      slot.items = [item, { ...newItem('equipment'), sets_count: 2 }];
      return slot;
    };
    return [mk('A'), mk('B'), mk('C')];
  };

  it('insere a cópia logo após o original e mantém o nome', () => {
    const slots = build();
    const out = duplicateSlot(slots, slots[1].localId);
    expect(out).toHaveLength(4);
    expect(out.map((s) => s.name)).toEqual(['A', 'B', 'B', 'C']);
    expect(out[1]).toBe(slots[1]);
    expect(out[3]).toBe(slots[2]);
  });

  it('cópia profunda: alterar a cópia não toca o original (alternativas e RPE por série)', () => {
    const slots = build();
    const out = duplicateSlot(slots, slots[0].localId);
    const copy = out[1];
    copy.items[0].alternatives!.push({ mapping_id: 9, equipment_id: 9 });
    copy.items[0].alternatives![0].mapping_id = 99;
    copy.items[0].rpe_targets_by_set.push(10);
    copy.items[0].sets_count = 8;
    copy.items.pop();
    expect(slots[0].items).toHaveLength(2);
    expect(slots[0].items[0].alternatives).toEqual([{ mapping_id: 3, equipment_id: 4 }]);
    expect(slots[0].items[0].rpe_targets_by_set).toEqual([7, 8, 9]);
    expect(slots[0].items[0].sets_count).toBe(3);
  });

  it('localIds novos e únicos no slot e nos itens', () => {
    const slots = build();
    const out = duplicateSlot(slots, slots[0].localId);
    const ids = out.flatMap((s) => [s.localId, ...s.items.map((i) => i.localId)]);
    expect(new Set(ids).size).toBe(ids.length);
    expect(out[1].localId).not.toBe(slots[0].localId);
    out[1].items.forEach((it, i) => expect(it.localId).not.toBe(slots[0].items[i].localId));
  });

  it('não muta a entrada; localId desconhecido devolve o mesmo array', () => {
    const slots = build();
    const snapshot = JSON.stringify(slots);
    duplicateSlot(slots, slots[0].localId);
    expect(slots).toHaveLength(3);
    expect(JSON.stringify(slots)).toBe(snapshot);
    expect(duplicateSlot(slots, 'nao-existe')).toBe(slots);
  });

  it('não checa limite de slots (fica no Builder)', () => {
    let slots: SlotState[] = Array.from({ length: 30 }, (_, i) => newSlot(i));
    slots = duplicateSlot(slots, slots[0].localId);
    expect(slots).toHaveLength(31);
  });
});

describe('parâmetros por opção no payload e na hidratação (#507)', () => {
  const rich = { mapping_id: 200, equipment_id: 20, sets_count: 5, rpe_target: '9', rest_seconds: 45, measure: 'max_reps', time_window_seconds: 60 };
  const api = (alternatives: unknown[]): WorkoutPlanTemplateSlot => ({
    sequence: 1,
    name: 'A',
    weekday: null,
    slot_type: 'normal',
    priority_min_pct: null,
    priority_max_pct: null,
    items: [apiItem({ item_order: 1, muscle_group_id: 1, mapping_id: 100, equipment_id: 10, sets_count: 3, alternatives } as Partial<WorkoutPlanTemplateSlotItem>)],
  });

  it('payload preserva os 5 campos e omite nulos/indefinidos', () => {
    const state = hydrateSlotsWithItemIds([
      api([rich, { mapping_id: 300, equipment_id: 30, sets_count: null, rpe_target: null, rest_seconds: 0 }]),
    ]).slots;
    const alts = slotsToPayload(state)[0].items[0].alternatives!;
    expect(alts[0]).toEqual(rich);
    expect(alts[1]).toEqual({ mapping_id: 300, equipment_id: 30, rest_seconds: 0 });
    expect(Object.keys(alts[1])).not.toContain('sets_count');
  });

  it('ida e volta: o payload hidratado de novo é idêntico', () => {
    const first = slotsToPayload(hydrateSlotsWithItemIds([api([rich])]).slots);
    const back = slotsToPayload(hydrateSlotsWithItemIds([api(first[0].items[0].alternatives as unknown[])]).slots);
    expect(back).toEqual(first);
    expect(first[0].items[0].alternatives).toEqual([rich]);
  });

  it('sem parâmetros o payload é igual ao de antes (só o par)', () => {
    const alts = slotsToPayload(hydrateSlotsWithItemIds([api([{ mapping_id: 200, equipment_id: 20, extra: 1 }])]).slots)[0].items[0].alternatives;
    expect(alts).toEqual([{ mapping_id: 200, equipment_id: 20 }]);
  });
});
