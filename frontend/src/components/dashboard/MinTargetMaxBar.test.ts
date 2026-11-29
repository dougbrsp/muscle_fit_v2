// @vitest-environment jsdom
// Texto "aceito de X a Y (com margem)" da barra: aparece com os dois efetivos (mesmo iguais aos configurados), some sem eles.
import { MantineProvider } from '@mantine/core';
import { act, createElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeAll, describe, expect, it } from 'vitest';
import { theme } from '@/theme';
import { MinTargetMaxBar } from './MinTargetMaxBar';

beforeAll(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  window.matchMedia ??= ((query: string) => ({
    matches: false,
    media: query,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
    dispatchEvent: () => false,
    onchange: null,
  })) as unknown as typeof window.matchMedia;
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
});

let root: Root | null = null;
afterEach(() => {
  act(() => root?.unmount());
  root = null;
  document.body.innerHTML = '';
});

function render(props: { effectiveMin?: number | null; effectiveMax?: number | null }): string {
  const host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
  act(() => {
    root!.render(
      createElement(
        MantineProvider,
        { theme },
        createElement(MinTargetMaxBar, { min: 10, target: 14, max: 20, actual: 12, status: 'ON_TARGET', ...props }),
      ),
    );
  });
  return host.textContent ?? '';
}

describe('MinTargetMaxBar: faixa aceita', () => {
  it('com efetivos diferentes mostra o texto', () => {
    expect(render({ effectiveMin: 9, effectiveMax: 21 })).toContain('aceito de 9 a 21 (com margem)');
  });

  it('com efetivos iguais aos configurados mostra o texto (comportamento da barra)', () => {
    expect(render({ effectiveMin: 10, effectiveMax: 20 })).toContain('(com margem)');
  });

  it('sem efetivos (ou só um) não mostra', () => {
    expect(render({})).not.toContain('(com margem)');
    act(() => root?.unmount());
    expect(render({ effectiveMin: 9, effectiveMax: null })).not.toContain('(com margem)');
  });
});
