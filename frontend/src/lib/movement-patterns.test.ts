import { describe, expect, it } from 'vitest';
import motorConstants from '@/lib/motor-constants.generated.json';
import { MOVEMENT_OPTIONS, NO_MOVEMENT_LABEL, movementSelectData } from './movement-patterns';

describe('movement-patterns', () => {
  it('opções vêm do espelho, na ordem do dono, com o rótulo como valor', () => {
    expect(MOVEMENT_OPTIONS.map((o) => o.value)).toEqual(motorConstants.movement_patterns.map((p) => p.label));
    expect(MOVEMENT_OPTIONS.every((o) => o.value === o.label)).toBe(true);
    expect(MOVEMENT_OPTIONS.length).toBeGreaterThan(0);
  });
  it('rótulo de vazio vem do espelho', () => {
    expect(NO_MOVEMENT_LABEL).toBe(motorConstants.movement_unclassified_label);
  });
  it('valor legado vira opção extra marcada; valor do padrão ou vazio não', () => {
    expect(movementSelectData(null)).toBe(MOVEMENT_OPTIONS);
    expect(movementSelectData('  ')).toBe(MOVEMENT_OPTIONS);
    expect(movementSelectData(MOVEMENT_OPTIONS[0].value)).toBe(MOVEMENT_OPTIONS);
    const data = movementSelectData('Levantar');
    expect(data).toHaveLength(MOVEMENT_OPTIONS.length + 1);
    expect(data[data.length - 1]).toEqual({ value: 'Levantar', label: 'Levantar (fora do padrão)' });
  });
});
