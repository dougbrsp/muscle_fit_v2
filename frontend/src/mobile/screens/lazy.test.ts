// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core';
import { act, createElement as h } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { CHUNK_RELOAD_KEY } from './chunk-error';
import { lazyScreen } from './lazy';

let root: Root | null = null;
let host: HTMLElement;

beforeAll(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  window.matchMedia ??= ((q: string) => ({
    matches: false,
    media: q,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
    onchange: null,
    dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
});

afterEach(async () => {
  await act(async () => {
    root?.unmount();
  });
  root = null;
  host?.remove();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  window.sessionStorage.clear();
});

async function renderChunkFailure(online = true) {
  vi.spyOn(console, 'error').mockImplementation(() => undefined);
  const reload = vi.fn();
  vi.stubGlobal('location', { ...window.location, reload });
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(online);
  const err = Object.assign(new Error('Loading chunk 12 failed'), { name: 'ChunkLoadError' });
  const Screen = lazyScreen(() => Promise.reject(err));
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => {
    root!.render(h(MantineProvider, null, h(Screen)));
  });
  return reload;
}

describe('lazyScreen: falha de chunk', () => {
  it('online: recarrega a página uma vez', async () => {
    const reload = await renderChunkFailure();
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it('offline: não recarrega e mostra o OfflineState', async () => {
    const reload = await renderChunkFailure(false);
    expect(reload).not.toHaveBeenCalled();
    expect(host.textContent).toContain('Sem conexão');
  });

  it('marca dentro do prazo: não recarrega', async () => {
    window.sessionStorage.setItem(CHUNK_RELOAD_KEY, String(Date.now()));
    const reload = await renderChunkFailure();
    expect(reload).not.toHaveBeenCalled();
    expect(host.textContent).toContain('Sem conexão');
  });
});
