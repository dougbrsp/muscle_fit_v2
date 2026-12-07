import { describe, expect, it } from 'vitest';

import { equipmentOptionLabel } from './equipment-label';

describe('equipmentOptionLabel', () => {
  it('junta nome e fabricante', () => {
    expect(equipmentOptionLabel('Leg Press', ' Technogym ')).toBe('Leg Press · Technogym');
  });

  it('sem fabricante devolve só o nome', () => {
    expect(equipmentOptionLabel('Leg Press')).toBe('Leg Press');
    expect(equipmentOptionLabel('Leg Press', null)).toBe('Leg Press');
    expect(equipmentOptionLabel('Leg Press', '   ')).toBe('Leg Press');
  });
});
