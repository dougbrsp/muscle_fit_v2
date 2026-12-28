import { beforeEach, describe, expect, it, vi } from 'vitest';
import { apiFetch } from './api';
import { cancelPhasePeriod, createPhasePeriod, fetchPhasePeriods, setPhasePeriodTraining } from './nutrition-phase-periods';
import { breakRefeedPayload, toggleRefeedDay } from './nutrition-plan-form';

vi.mock('./api', () => ({ apiFetch: vi.fn(async () => ({})) }));

beforeEach(() => vi.mocked(apiFetch).mockClear());

describe('cliente de períodos de fase', () => {
  it('lista com user_id do alvo e sem query quando não há alvo', async () => {
    await fetchPhasePeriods(7);
    await fetchPhasePeriods(null);
    expect(vi.mocked(apiFetch).mock.calls.map((c) => c[0])).toEqual([
      '/nutrition/phase-periods?user_id=7',
      '/nutrition/phase-periods',
    ]);
  });

  it('cria com user_id no corpo e encerra por id', async () => {
    await createPhasePeriod({ kind: 'refeed', starts_on: '2026-12-01', ends_on: '2026-12-02', user_id: 7 });
    await cancelPhasePeriod(3);
    const [criar, encerrar] = vi.mocked(apiFetch).mock.calls;
    expect(criar[0]).toBe('/nutrition/phase-periods');
    expect(JSON.parse(String(criar[1]?.body))).toEqual({ kind: 'refeed', starts_on: '2026-12-01', ends_on: '2026-12-02', user_id: 7 });
    expect(encerrar[0]).toBe('/nutrition/phase-periods/3/cancel');
    expect(encerrar[1]?.method).toBe('POST');
  });
});

describe('resposta sobre treino (#695)', () => {
  it.each([true, false])('POST leva training_expected=%s no corpo', async (training_expected) => {
    await createPhasePeriod({ kind: 'refeed', starts_on: '2026-12-01', ends_on: '2026-12-02', training_expected });
    expect(JSON.parse(String(vi.mocked(apiFetch).mock.calls[0][1]?.body)).training_expected).toBe(training_expected);
  });

  it.each([true, false, null])('PATCH manda só a resposta (%s)', async (resposta) => {
    await setPhasePeriodTraining(3, resposta);
    const [caminho, init] = vi.mocked(apiFetch).mock.calls[0];
    expect(caminho).toBe('/nutrition/phase-periods/3');
    expect(init?.method).toBe('PATCH');
    expect(JSON.parse(String(init?.body))).toEqual({ training_expected: resposta });
  });
});

describe('dias de refeed do formulário', () => {
  it('respeita o limite e avisa ao exceder; marcar de novo desmarca', () => {
    expect(toggleRefeedDay([5], 6, 2)).toEqual({ days: [5, 6], exceeded: false });
    expect(toggleRefeedDay([5, 6], 1, 2)).toEqual({ days: [5, 6], exceeded: true });
    expect(toggleRefeedDay([5, 6], 5, 2)).toEqual({ days: [6], exceeded: false });
  });
  it('payload manda os dias como estão (o dono no backend ordena)', () => {
    expect(breakRefeedPayload('matador', [6, 2])).toEqual({ break_protocol: 'matador', refeed_weekdays: [6, 2] });
  });
});
