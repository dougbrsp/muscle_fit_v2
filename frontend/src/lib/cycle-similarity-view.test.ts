import { describe, expect, it } from 'vitest';

import {
  buildCyclesPayload,
  comparisonFor,
  cycleSummarySegments,
  levelColor,
  pairSegments,
  rotatingItems,
  rotatingRowIndexes,
} from './cycle-similarity-view';
import type { SlotState } from './workout-plan-template-form';

const item = (mapping_id: number | null, equipment_id: number | null, alternatives: unknown[] = []) =>
  ({ mapping_id, equipment_id, alternatives }) as never;
const slot = (localId: string, items: unknown[]) => ({ localId, items }) as unknown as SlotState;

describe('cycle-similarity-view', () => {
  const slots = [
    slot('a', []),
    slot('b', [
      item(1, 10),
      item(2, 20, [{ mapping_id: 3, equipment_id: 30 }, { mapping_id: 4, equipment_id: 40 }]),
      item(null, null),
    ]),
  ];

  it('monta o payload: sem alternativa fora, principal antes das alternativas', () => {
    const items = rotatingItems(slots, null); // null = primeiro dia com itens
    expect(buildCyclesPayload(items, 3)).toEqual({
      cycle_length: 3,
      items: [[{ mapping_id: 2, equipment_id: 20 }, { mapping_id: 3, equipment_id: 30 }, { mapping_id: 4, equipment_id: 40 }]],
    });
  });

  it('envia cycle_length como está e respeita o dia escolhido', () => {
    expect(buildCyclesPayload([], 9).cycle_length).toBe(9);
    expect(buildCyclesPayload([], 0).cycle_length).toBe(0);
    expect(rotatingItems(slots, 'a')).toEqual([]);
  });

  it('liga a linha do dia ao item_index da API e acha a comparação por ciclo', () => {
    const rows = slots[1].items;
    expect(rotatingRowIndexes(rows)).toEqual([null, 0, null]);
    const data = {
      version: '1',
      cycle_length: 3,
      display_levels: [{ level: 'high', label: 'Alta' }],
      items: [{ item_index: 0, base_option_index: 0, comparisons: [{ cycle: 2, display_level: 'high' }, { cycle: 3, display_level: 'low' }] }],
      pairs: [
        { cycle_a: 1, cycle_b: 2, counts: { high: 1 } },
        { cycle_a: 2, cycle_b: 3, counts: { high: 5 } },
      ],
    } as never;
    expect(comparisonFor(data, 0, 3)?.display_level).toBe('low');
    expect(comparisonFor(data, null, 2)).toBeUndefined();
    expect(comparisonFor(data, 0, 1)).toBeUndefined();
  });

  it('resumo por coluna usa só o par C1 x Cn', () => {
    const data = {
      display_levels: [{ level: 'high', label: 'Alta' }],
      pairs: [
        { cycle_a: 1, cycle_b: 2, counts: { high: 2 } },
        { cycle_a: 2, cycle_b: 3, counts: { high: 5 } },
      ],
    } as never;
    expect(cycleSummarySegments(data, 2).map((s) => [s.level, s.count, s.percent])).toEqual([['high', 2, 100]]);
    expect(cycleSummarySegments(data, 3)).toEqual([]);
  });

  it('mapeia nível para cor', () => {
    expect(['near_duplicate', 'high', 'moderate', 'low', 'insufficient'].map(levelColor)).toEqual([
      'red', 'red', 'orange', 'green', 'gray',
    ]);
    expect(levelColor('x')).toBe('gray');
  });

  it('proporções do resumo na ordem da API, sem segmentos zerados', () => {
    const levels = [
      { level: 'high', label: 'Alta' },
      { level: 'low', label: 'Baixa' },
      { level: 'insufficient', label: 'Sem dados' },
    ];
    const segs = pairSegments({ counts: { high: 1, low: 3, insufficient: 0 } }, levels);
    expect(segs.map((s) => [s.level, s.percent, s.color])).toEqual([
      ['high', 25, 'red'],
      ['low', 75, 'green'],
    ]);
    expect(pairSegments({ counts: {} }, levels)).toEqual([]);
  });
});
