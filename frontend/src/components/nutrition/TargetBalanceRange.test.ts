import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MantineProvider } from '@mantine/core';
import { describe, expect, it } from 'vitest';
import { TargetBalanceRange, balanceRangeTone } from './TargetBalanceRange';
import type { TargetBalanceRangeData } from '@/lib/nutrition-dashboard';

const base: TargetBalanceRangeData = {
  low_kcal: 50, high_kcal: 550, status: 'ok', direction: 'cutting', tolerance_kcal: 140,
  label: 'Déficit real entre 50 e 550 kcal', detail: 'Detalhe do motor.',
};
const html = (range: TargetBalanceRangeData | null) =>
  renderToStaticMarkup(createElement(MantineProvider, null, createElement(TargetBalanceRange, { range })));

describe('TargetBalanceRange', () => {
  it('mapeia status para cor e aviso', () => {
    expect(balanceRangeTone('ok')).toEqual({ color: 'gray', alert: false });
    expect(balanceRangeTone('near_maintenance')).toEqual({ color: 'yellow', alert: true });
    expect(balanceRangeTone('crosses')).toEqual({ color: 'red', alert: true });
  });
  it('ok mostra só o label', () => {
    const h = html(base);
    expect(h).toContain(base.label);
    expect(h).not.toContain(base.detail);
  });
  it('near_maintenance e crosses mostram label e detalhe', () => {
    for (const status of ['near_maintenance', 'crosses'] as const) {
      const h = html({ ...base, status });
      expect(h).toContain(base.label);
      expect(h).toContain(base.detail);
    }
  });
  it('null não renderiza', () => {
    expect(renderToStaticMarkup(createElement(TargetBalanceRange, { range: null }))).toBe('');
  });
});
