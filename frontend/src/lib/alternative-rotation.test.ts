import { describe, expect, it } from 'vitest';

import {
  MAX_ALTERNATIVE_OPTIONS,
  OPTION_PARAM_FIELDS,
  effectiveItem,
  maxOptionsInSlots,
  optionParams,
  setOptionParam,
  type OptionParamField,
  optionBadgeText,
  optionForWeek,
  rotationAuditByMapping,
  slotsForRotationWeek,
} from './alternative-rotation';
import motorConstants from './motor-constants.generated.json';
import parity from './alternative-rotation.parity.json';
import type { SlotItemAlternative, WorkoutPlanTemplateSlotPayload } from './workout-plan-templates-types';

const mirror = motorConstants.alternative_rotation;

describe('tabela da rotação (espelho)', () => {
  it('lê option_by_week do JSON para cada N e semana', () => {
    expect(MAX_ALTERNATIVE_OPTIONS).toBe(mirror.max_options);
    for (const [n, weeks] of Object.entries(mirror.option_by_week)) {
      weeks.forEach((opt, i) => expect(optionForWeek(Number(n), i + 1)).toBe(opt));
    }
    // Exemplo N=3 do contrato.
    expect([1, 2, 3].map((w) => optionForWeek(3, w))).toEqual([1, 2, 3]);
  });

  it('fora da tabela devolve a opção 1', () => {
    expect(optionForWeek(3, 99)).toBe(1);
    expect(optionForWeek(1, 2)).toBe(1);
    expect(optionForWeek(9, 1)).toBe(1);
  });
});

type PayloadItem = WorkoutPlanTemplateSlotPayload['items'][number];

function payloadItem(mapping_id: number, alternatives?: { mapping_id: number; equipment_id: number }[]): PayloadItem {
  return {
    item_order: 1,
    item_kind: 'equipment',
    muscle_group_id: 1,
    mapping_id,
    equipment_id: mapping_id / 10,
    sets_count: 3,
    ...(alternatives ? { alternatives } : {}),
  } as unknown as PayloadItem;
}

describe('slotsForRotationWeek / maxOptionsInSlots', () => {
  const slots = [
    {
      sequence: 1,
      name: 'A',
      weekday: null,
      slot_type: 'normal',
      priority_min_pct: null,
      priority_max_pct: null,
      items: [
        payloadItem(100, [
          { mapping_id: 200, equipment_id: 20 },
          { mapping_id: 300, equipment_id: 30 },
        ]),
        payloadItem(400),
      ],
    },
  ] as WorkoutPlanTemplateSlotPayload[];

  it('semana 1 mantém o par; semana 2 troca só o item com alternativas, sem a chave', () => {
    const w1 = slotsForRotationWeek(slots, 1)[0].items;
    expect(w1[0]).toMatchObject({ mapping_id: 100, equipment_id: 10 });
    const w2 = slotsForRotationWeek(slots, 2)[0].items;
    expect(w2[0]).toMatchObject({ mapping_id: 200, equipment_id: 20 });
    expect('alternatives' in w2[0]).toBe(false);
    expect(w2[1]).toBe(slots[0].items[1]);
    expect(slotsForRotationWeek(slots, 3)[0].items[0]).toMatchObject({ mapping_id: 300, equipment_id: 30 });
    expect(slots[0].items[0].alternatives).toHaveLength(2);
  });

  it('maior nº de opções', () => {
    expect(maxOptionsInSlots(slots)).toBe(3);
    expect(maxOptionsInSlots([{ items: [payloadItem(1)] }])).toBe(1);
    expect(maxOptionsInSlots([])).toBe(1);
  });
});

describe('auditoria do rascunho', () => {
  const rec = (over: Record<string, unknown> = {}) => ({
    kind: 'ALTERNATIVE_ROTATION',
    sequence: 1,
    predicted_option: 2,
    chosen_option: 2,
    options_count: 3,
    rotation_week: 2,
    predicted: { mapping_id: 200, equipment_id: 20 },
    chosen: { mapping_id: 200, equipment_id: 20 },
    reason: 'WEEKLY_ROTATION',
    ...over,
  });
  const audit = {
    alternative_rotations: [
      rec(),
      rec({ chosen_option: 1, chosen: { mapping_id: 100, equipment_id: 10 }, reason: 'OPTION_UNAVAILABLE_IN_GYM' }),
      rec({ chosen: { mapping_id: 300, equipment_id: 30 }, reason: 'NOVO' }),
    ],
  };

  it('rotação normal, fallback e motivo sem rótulo; mesmo resultado nas 3 formas de entrada', () => {
    for (const src of [audit, { generation_audit: audit }, { raw_payload: { generation_audit: audit } }]) {
      const m = rotationAuditByMapping(src);
      expect(m.get(200)).toMatchObject({
        chosenOption: 2,
        optionsCount: 3,
        rotationWeek: 2,
        isFallback: false,
        reasonLabel: mirror.reason_labels.WEEKLY_ROTATION,
      });
      expect(m.get(100)).toMatchObject({ chosenOption: 1, predictedOption: 2, isFallback: true });
      expect(m.get(100)?.reasonLabel).toBe(mirror.reason_labels.OPTION_UNAVAILABLE_IN_GYM);
      expect(m.get(300)?.reasonLabel).toBe('NOVO');
    }
  });

  it('ausente ou malformado devolve vazio', () => {
    const bad = [null, undefined, 5, 'x', {}, { alternative_rotations: 'x' }, { alternative_rotations: [null, 3, { chosen: {} }] }];
    for (const b of bad) expect(rotationAuditByMapping(b).size).toBe(0);
  });

  it('selo', () => {
    expect(optionBadgeText(2, 3)).toBe('Opção 2 de 3');
  });
});

describe('parâmetros por opção (#507): paridade com o dono backend', () => {
  const base = {
    mapping_id: 100,
    equipment_id: 10,
    sets_count: 3,
    rpe_target: '8',
    rest_seconds: 90,
    measure: 'reps',
    duration_seconds_target: null as number | null,
    time_window_seconds: null as number | null,
    alternatives: [
      { mapping_id: 200, equipment_id: 20 },
      { mapping_id: 300, equipment_id: 30, sets_count: 5, rpe_target: '9', rest_seconds: 45 },
    ] as SlotItemAlternative[],
  };

  it('lista de campos igual à do espelho gerado do backend', () => {
    expect([...OPTION_PARAM_FIELDS]).toEqual(mirror.option_param_fields);
  });

  it('paridade com a fixture gerada pelo backend (effectiveItem)', () => {
    expect(parity.cases.length).toBeGreaterThan(0);
    for (const c of parity.cases) {
      expect(effectiveItem(c.item as never, c.k), c.name).toEqual(c.expected);
    }
  });

  it('opção 1 (k=0) é o item; opção sem parâmetros só troca o par e herda o resto', () => {
    expect(effectiveItem(base, 0)).toBe(base);
    expect(optionParams(base, 0)).toEqual({});
    const e = effectiveItem(base, 1);
    expect(e).toMatchObject({ mapping_id: 200, equipment_id: 20, sets_count: 3, rpe_target: '8', rest_seconds: 90 });
  });

  it('cada campo sobrepõe individualmente; os demais herdam', () => {
    const cases: [OptionParamField, number | string][] = [
      ['sets_count', 5],
      ['rpe_target', '10'],
      ['rest_seconds', 30],
    ];
    for (const [field, value] of cases) {
      const item = { ...base, alternatives: [{ mapping_id: 200, equipment_id: 20, [field]: value }] as SlotItemAlternative[] };
      const e = effectiveItem(item, 1) as Record<string, unknown>;
      expect(e[field]).toBe(value);
      for (const other of cases.map((c) => c[0]).filter((f) => f !== field)) expect(e[other]).toBe((base as Record<string, unknown>)[other]);
    }
    expect(effectiveItem(base, 2)).toMatchObject({ mapping_id: 300, sets_count: 5, rpe_target: '9', rest_seconds: 45 });
  });

  it('optionParams ignora nulos e opção inexistente', () => {
    const item = { ...base, alternatives: [{ mapping_id: 2, equipment_id: 3, sets_count: null, rpe_target: '7', rest_seconds: undefined }] as SlotItemAlternative[] };
    expect(optionParams(item, 1)).toEqual({ rpe_target: '7' });
    expect(optionParams(item, 2)).toEqual({});
    expect(optionParams(item, -1)).toEqual({});
    expect(optionParams({}, 1)).toEqual({});
  });

  it('troca de medida zera a duração e usa a janela da opção (ou null)', () => {
    const item = { ...base, measure: 'duration', duration_seconds_target: 60, time_window_seconds: 30 };
    const semJanela = effectiveItem({ ...item, alternatives: [{ mapping_id: 2, equipment_id: 3, measure: 'max_reps' }] }, 1);
    expect(semJanela).toMatchObject({ measure: 'max_reps', duration_seconds_target: null, time_window_seconds: null });
    const comJanela = effectiveItem({ ...item, alternatives: [{ mapping_id: 2, equipment_id: 3, measure: 'max_reps', time_window_seconds: 45 }] }, 1);
    expect(comJanela).toMatchObject({ duration_seconds_target: null, time_window_seconds: 45 });
  });

  it('mesma medida (inclusive sinônimo/ausente) preserva duração e janela do item', () => {
    const item = { ...base, measure: 'reps', duration_seconds_target: 60, time_window_seconds: 30 };
    const e = effectiveItem({ ...item, alternatives: [{ mapping_id: 2, equipment_id: 3, measure: 'reps', sets_count: 4 }] }, 1);
    expect(e).toMatchObject({ duration_seconds_target: 60, time_window_seconds: 30, sets_count: 4 });
    const semMedida = effectiveItem({ ...item, measure: null, alternatives: [{ mapping_id: 2, equipment_id: 3, measure: 'reps' }] }, 1);
    expect(semMedida.duration_seconds_target).toBe(60);
  });

  it('setOptionParam: define, limpa com null e não toca nas outras opções nem muta', () => {
    const alts: SlotItemAlternative[] = [{ mapping_id: 2, equipment_id: 3 }, { mapping_id: 4, equipment_id: 5, sets_count: 2 }];
    const frozen = JSON.parse(JSON.stringify(alts));
    const a = setOptionParam(alts, 1, 'sets_count', 4);
    expect(a[0]).toEqual({ mapping_id: 2, equipment_id: 3, sets_count: 4 });
    expect(a[1]).toBe(alts[1]);
    expect(alts).toEqual(frozen);
    const b = setOptionParam(a, 1, 'sets_count', null);
    expect('sets_count' in b[0]).toBe(false);
    expect(setOptionParam(undefined, 1, 'sets_count', 1)).toEqual([]);
  });

  it('slotsForRotationWeek aplica os parâmetros na semana da opção 2 e 3; sem parâmetros a saída é igual à anterior', () => {
    const mk = (alternatives: SlotItemAlternative[]) =>
      [{ sequence: 1, name: 'A', weekday: null, slot_type: 'normal', priority_min_pct: null, priority_max_pct: null, items: [{ ...base, alternatives }] }] as unknown as WorkoutPlanTemplateSlotPayload[];
    const comParams = mk(base.alternatives);
    const [w1, w2, w3] = [1, 2, 3].map((w) => slotsForRotationWeek(comParams, w)[0].items[0] as unknown as Record<string, unknown>);
    expect(w1).toMatchObject({ mapping_id: 100, sets_count: 3 });
    expect(w2).toMatchObject({ mapping_id: 200, sets_count: 3, rpe_target: '8' });
    expect(w3).toMatchObject({ mapping_id: 300, sets_count: 5, rpe_target: '9', rest_seconds: 45 });
    for (const w of [w1, w2, w3]) expect('alternatives' in w).toBe(false);
    const semParams = mk([{ mapping_id: 200, equipment_id: 20 }, { mapping_id: 300, equipment_id: 30 }]);
    const out = slotsForRotationWeek(semParams, 3)[0].items[0] as unknown as Record<string, unknown>;
    const { alternatives: _a, ...esperado } = { ...base, mapping_id: 300, equipment_id: 30 };
    void _a;
    expect(out).toEqual(esperado);
  });
});
