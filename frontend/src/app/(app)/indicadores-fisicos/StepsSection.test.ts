import { describe, expect, it } from 'vitest';
import { stepsChartRows, stepsDefaultDate, stepsLatestLabel, type StepsDay } from '@/lib/steps-api';

/** Seção Passos (#590): lacuna em vez de zero e último registro antigo. */

describe('stepsChartRows', () => {
  it('dia sem registro vira lacuna (null), nunca zero', () => {
    const days: StepsDay[] = [
      { local_date: '2026-12-17', steps: 4200, source: 'iphone', registered: true },
      { local_date: '2026-12-18', steps: null, source: null, registered: false },
      { local_date: '2026-12-19', steps: 0, source: 'manual', registered: true },
    ];
    expect(stepsChartRows(days)).toEqual([
      { data: '17/12', steps: 4200 },
      { data: '18/12', steps: null },
      { data: '19/12', steps: 0 },
    ]);
  });
});

describe('stepsDefaultDate', () => {
  it('usa today da API; sem dados, a data local do navegador (não UTC)', () => {
    expect(stepsDefaultDate('2026-12-19', new Date(2026, 11, 25))).toBe('2026-12-19');
    // 22h local do dia 19: toISOString poderia virar o dia 20 em UTC.
    expect(stepsDefaultDate(undefined, new Date(2026, 11, 19, 22, 30))).toBe('2026-12-19');
  });
});

describe('stepsLatestLabel', () => {
  const base = { steps: 9000, source: 'iphone' };
  it('registro antigo mostra há N dias e a data', () => {
    expect(stepsLatestLabel({ ...base, local_date: '2026-12-15', is_today: false, days_ago: 4 })).toBe(
      'Último registro há 4 dias (15/12/2026)',
    );
    expect(stepsLatestLabel({ ...base, local_date: '2026-12-18', is_today: false, days_ago: 1 })).toBe(
      'Último registro há 1 dia (18/12/2026)',
    );
  });
  it('hoje e sem registro', () => {
    expect(stepsLatestLabel({ ...base, local_date: '2026-12-19', is_today: true, days_ago: 0 })).toBe('Hoje (19/12/2026)');
    expect(stepsLatestLabel(null)).toBe('Nenhum registro de passos');
  });
});
