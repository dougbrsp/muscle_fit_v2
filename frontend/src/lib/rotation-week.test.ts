import { describe, expect, it } from 'vitest';
import {
  rotationReference,
  rotationReferenceText,
  rotationSourceText,
  rotationWeekOptionLabel,
  rotationWeeksPath,
  rotationWeekToSend,
  type RotationWeeksResponse,
} from './rotation-week';

const WEEKS: RotationWeeksResponse = {
  has_rotation: true,
  default_week: 2,
  cycle_length: 3,
  weeks: [
    { week: 2, cycle_position: 2 },
    { week: 3, cycle_position: 3 },
    { week: 4, cycle_position: 1 },
  ],
};

describe('rótulos', () => {
  it('opção usa só os campos da rota', () => {
    expect(rotationWeekOptionLabel({ week: 2, cycle_position: 2 }, 3)).toBe('Ciclo 2 de 3');
  });

  it('lista de ciclos 1..M gera os rótulos "Ciclo N de M"', () => {
    const labels = [1, 2, 3].map((n) => rotationWeekOptionLabel({ week: n, cycle_position: n }, 3));
    expect(labels).toEqual(['Ciclo 1 de 3', 'Ciclo 2 de 3', 'Ciclo 3 de 3']);
  });

  it('caminho com e sem template_slot_sequence, nunca plan_date', () => {
    expect(rotationWeeksPath('5', '2')).toBe('/workout-plan-templates/5/rotation-weeks?template_slot_sequence=2');
    expect(rotationWeeksPath('5', '__auto__')).toBe('/workout-plan-templates/5/rotation-weeks');
    expect(rotationWeeksPath('5', '')).toBe('/workout-plan-templates/5/rotation-weeks');
    expect(rotationWeeksPath('5')).not.toContain('plan_date');
    expect(rotationWeeksPath('5', '2')).not.toContain('plan_date');
  });
});

describe('rotationWeekToSend', () => {
  it('padrão, sem escolha ou sem rotação não envia', () => {
    expect(rotationWeekToSend(null, WEEKS)).toBeNull();
    expect(rotationWeekToSend(2, WEEKS)).toBeNull();
    expect(rotationWeekToSend(3, { ...WEEKS, has_rotation: false, weeks: [] })).toBeNull();
    expect(rotationWeekToSend(3, undefined)).toBeNull();
  });

  it('semana oferecida diferente do padrão é enviada; fora da lista não', () => {
    expect(rotationWeekToSend(3, WEEKS)).toBe(3);
    expect(rotationWeekToSend(9, WEEKS)).toBeNull();
  });
});

describe('rotationReference', () => {
  const rotation = { week: 3, source: 'user' };

  it('lê do rascunho e do raw_payload da ficha salva', () => {
    const expected = { week: 3, source: 'user' };
    expect(rotationReference({ raw_payload: { generation_audit: { rotation } } })).toEqual(expected);
    expect(rotationReference({ generation_audit: { rotation } })).toEqual(expected);
  });

  it('ficha antiga com monday mostra só o ciclo, sem data', () => {
    const ref = rotationReference({ generation_audit: { rotation: { week: 3, monday: '2026-11-16', source: 'auto' } } });
    expect(ref).toEqual({ week: 3, source: 'auto' });
    expect(rotationReferenceText(ref!)).toBe('Ciclo da rotação: 3');
  });

  it('ficha nova lê o cycle', () => {
    expect(rotationReference({ generation_audit: { rotation: { week: 3, cycle: 7, source: 'user' } } })).toEqual({ week: 7, source: 'user' });
  });

  it('ficha antiga ou bloco malformado = null', () => {
    expect(rotationReference({ generation_audit: { alternative_rotations: [] } })).toBeNull();
    expect(rotationReference({ generation_audit: { rotation: { week: '3' } } })).toBeNull();
    expect(rotationReference(null)).toBeNull();
  });

  it('texto e origem', () => {
    expect(rotationReferenceText({ week: 3, source: 'auto' })).toBe('Ciclo da rotação: 3');
    expect(rotationSourceText('user')).toBe('escolhida');
    expect(rotationSourceText('auto')).toBe('automática');
    expect(rotationSourceText(null)).toBeNull();
  });
});
