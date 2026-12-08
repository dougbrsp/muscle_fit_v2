import { MantineProvider } from '@mantine/core';
import { createElement, type FunctionComponent } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import type { RotationWeeksResponse } from '@/lib/rotation-week';
import { theme } from '@/theme';
import { RotationWeekLine, RotationWeekSelect } from './RotationWeekSelect';

function html<P extends object>(node: FunctionComponent<P>, props: P) {
  return renderToStaticMarkup(createElement(MantineProvider, { theme }, createElement(node, props))).replace(
    /<style[\s\S]*?<\/style>/g,
    '',
  );
}

const WITH: RotationWeeksResponse = {
  has_rotation: true,
  default_week: 2,
  cycle_length: 2,
  weeks: [
    { week: 2, monday: '2026-11-09', sunday: '2026-11-15', cycle_position: 2 },
    { week: 3, monday: '2026-11-16', sunday: '2026-11-22', cycle_position: 1 },
  ],
};
const onChange = () => {};

describe('RotationWeekSelect', () => {
  it('aparece com has_rotation, pré-selecionando default_week', () => {
    const out = html(RotationWeekSelect, { data: WITH, value: null, onChange });
    expect(out).toContain('Semana da rotação');
    expect(out).toContain('Semana 2 · seg 09/11 (posição 2 de 2 no ciclo)');
  });

  it('some sem rotação ou sem dados', () => {
    expect(html(RotationWeekSelect, { data: { ...WITH, has_rotation: false, weeks: [] }, value: null, onChange })).toBe('');
    expect(html(RotationWeekSelect, { data: undefined, value: null, onChange })).toBe('');
  });

  it('erro avisa que a geração segue automática', () => {
    expect(html(RotationWeekSelect, { data: undefined, isError: true, value: null, onChange })).toContain('semana automática');
  });
});

describe('RotationWeekLine', () => {
  it('mostra a semana e a origem a partir do generation_audit', () => {
    const out = html(RotationWeekLine, { source: { generation_audit: { rotation: { week: 3, monday: '2026-11-16', source: 'user' } } } });
    expect(out).toContain('Semana da rotação: 3 (seg 16/11)');
    expect(out).toContain('escolhida');
  });

  it('ficha antiga sem rotation não mostra nada', () => {
    expect(html(RotationWeekLine, { source: { generation_audit: {} } })).toBe('');
  });
});
