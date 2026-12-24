import { MantineProvider } from '@mantine/core';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { theme } from '@/theme';
import { TdeeBreakdownLines } from './TdeeBreakdown';

const html = (detail_label?: string) =>
  renderToStaticMarkup(
    createElement(
      MantineProvider,
      { theme },
      createElement(TdeeBreakdownLines, {
        breakdown: { parts: [{ code: 'training', label: 'Treino', kcal: 500, detail_label }], notes: [], total_kcal: 2500 },
      }),
    ),
  );

describe('TdeeBreakdownLines: detail_label', () => {
  it('mostra o texto da API quando houver', () => {
    expect(html('Detalhe de exemplo.')).toContain('Detalhe de exemplo.');
  });

  it('sem o campo não há linha extra', () => {
    expect(html()).not.toContain('gasto-detalhe');
  });
});
