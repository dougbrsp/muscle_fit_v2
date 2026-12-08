import { describe, expect, it } from 'vitest';
import {
  dayMonth,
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
    { week: 2, monday: '2026-11-09', sunday: '2026-11-15', cycle_position: 2 },
    { week: 3, monday: '2026-11-16', sunday: '2026-11-22', cycle_position: 3 },
    { week: 4, monday: '2026-11-23', sunday: '2026-11-29', cycle_position: 1 },
  ],
};

describe('rótulos', () => {
  it('dd/mm fatiando o texto, sem deslocamento de fuso', () => {
    expect(dayMonth('2026-11-09')).toBe('09/11');
    expect(dayMonth('lixo')).toBe('lixo');
  });

  it('opção usa só os campos da rota', () => {
    expect(rotationWeekOptionLabel(WEEKS.weeks[2], WEEKS.cycle_length)).toBe('Semana 4 · seg 23/11 (posição 1 de 3 no ciclo)');
  });

  it('caminho com e sem plan_date', () => {
    expect(rotationWeeksPath('5', '2026-11-10')).toBe('/workout-plan-templates/5/rotation-weeks?plan_date=2026-11-10');
    expect(rotationWeeksPath('5', '')).toBe('/workout-plan-templates/5/rotation-weeks');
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
  const rotation = { week: 3, monday: '2026-11-16', source: 'user' };

  it('lê do rascunho e do raw_payload da ficha salva', () => {
    const expected = { week: 3, monday: '2026-11-16', source: 'user' };
    expect(rotationReference({ raw_payload: { generation_audit: { rotation } } })).toEqual(expected);
    expect(rotationReference({ generation_audit: { rotation } })).toEqual(expected);
  });

  it('ficha antiga ou bloco malformado = null', () => {
    expect(rotationReference({ generation_audit: { alternative_rotations: [] } })).toBeNull();
    expect(rotationReference({ generation_audit: { rotation: { week: '3' } } })).toBeNull();
    expect(rotationReference(null)).toBeNull();
  });

  it('texto e origem', () => {
    expect(rotationReferenceText({ week: 3, monday: '2026-11-16', source: 'auto' })).toBe('Semana da rotação: 3 (seg 16/11)');
    expect(rotationReferenceText({ week: 3, monday: null, source: null })).toBe('Semana da rotação: 3');
    expect(rotationSourceText('user')).toBe('escolhida');
    expect(rotationSourceText('auto')).toBe('automática');
    expect(rotationSourceText(null)).toBeNull();
  });
});
