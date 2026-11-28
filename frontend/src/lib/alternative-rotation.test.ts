import { describe, expect, it } from 'vitest';

import {
  MAX_ALTERNATIVE_OPTIONS,
  maxOptionsInSlots,
  optionBadgeText,
  optionForWeek,
  rotationAuditByMapping,
  slotsForRotationWeek,
} from './alternative-rotation';
import motorConstants from './motor-constants.generated.json';
import type { WorkoutPlanTemplateSlotPayload } from './workout-plan-templates-types';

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
