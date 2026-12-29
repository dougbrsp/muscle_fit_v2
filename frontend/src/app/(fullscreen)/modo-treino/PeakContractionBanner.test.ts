// @vitest-environment jsdom
// #701: a faixa do pico diz "em cada repetição" e some sem valor.
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { PeakContractionBanner } from './PeakContractionBanner';

function render(seconds: number | null | undefined) {
  const host = document.createElement('div');
  host.innerHTML = renderToStaticMarkup(createElement(PeakContractionBanner, { seconds }));
  return host;
}

describe('PeakContractionBanner', () => {
  it('mostra os segundos em cada repetição, como nota', () => {
    expect(render(3).querySelector('[role="note"]')?.textContent).toBe(
      'Pico de contração: segure 3 s em cada repetição',
    );
  });

  it.each([0, null, undefined])('não renderiza com %s', (seconds) => {
    expect(render(seconds).innerHTML).toBe('');
  });
});
