import { describe, expect, it } from 'vitest';
import { describeEchoMismatch } from './echo';

// #692: série unilateral vai para a fila sem reps/RPE (o servidor calcula o pior lado).
const SIDES = { reps_left: 10, reps_right: 8, rpe_left: 8, rpe_right: 9 };
const SENT = { reps: null, rpe: null, weight_kg: 40, set_type: 'working', ...SIDES };
const STORED = { duplicate: true, reps: 8, rpe: 9, weight_kg: 40, set_type: 'working', ...SIDES };

describe('eco do servidor: série unilateral', () => {
  it('replay com os mesmos lados não é conflito, apesar de reps/RPE nulos no envio', () => {
    expect(describeEchoMismatch(SENT, STORED)).toBeNull();
  });

  it('carga, tipo da série ou lado diferente continua sendo conflito', () => {
    expect(describeEchoMismatch(SENT, { ...STORED, weight_kg: 42.5 })).toContain('carga');
    expect(describeEchoMismatch(SENT, { ...STORED, set_type: 'backoff' })).toContain('tipo da série');
    expect(describeEchoMismatch(SENT, { ...STORED, reps_left: 9 })).toContain('repetições (E)');
  });

  it('servidor sem os lados no eco não vira conflito', () => {
    expect(describeEchoMismatch(SENT, { duplicate: true, reps: 8, rpe: 9, weight_kg: 40 })).toBeNull();
  });

  it('bilateral com reps nulas no envio e valor no servidor segue como conflito', () => {
    const sent = { reps: null, weight_kg: 40 };
    expect(describeEchoMismatch(sent, { duplicate: true, reps: 8, weight_kg: 40 })).toContain('repetições');
  });
});
