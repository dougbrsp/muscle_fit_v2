import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { CHUNK_RELOAD_WINDOW_MS, isChunkLoadError, reloadOnceOnChunkError } from './chunk-error';

describe('isChunkLoadError', () => {
  it('reconhece falha de chunk e de import dinamico', () => {
    const named = new Error('x');
    named.name = 'ChunkLoadError';
    expect(isChunkLoadError(named)).toBe(true);
    expect(isChunkLoadError(new Error('Loading chunk 123 failed.'))).toBe(true);
    expect(isChunkLoadError(new Error('Loading CSS chunk 9 failed'))).toBe(true);
    expect(isChunkLoadError(new TypeError('Failed to fetch dynamically imported module: /a.js'))).toBe(true);
    expect(isChunkLoadError(new TypeError('Importing a module script failed.'))).toBe(true);
  });
  it('erros de render comuns NAO sao falha de chunk', () => {
    expect(isChunkLoadError(new Error('Cannot read properties of undefined'))).toBe(false);
    expect(isChunkLoadError(new TypeError('x is not a function'))).toBe(false);
    expect(isChunkLoadError(null)).toBe(false);
    expect(isChunkLoadError('Loading chunk')).toBe(false);
  });
});

describe('reloadOnceOnChunkError', () => {
  const chunkErr = new Error('Loading chunk 6915 failed.\n(missing: https://x/_next/static/chunks/6915-473ae72646990745.js)');
  let store: Map<string, string>;
  let reload: ReturnType<typeof vi.fn>;
  let online: boolean;
  let throwing: boolean;

  beforeEach(() => {
    store = new Map();
    reload = vi.fn();
    online = true;
    throwing = false;
    vi.stubGlobal('window', {
      location: { reload },
      sessionStorage: {
        getItem: (k: string) => {
          if (throwing) throw new Error('blocked');
          return store.get(k) ?? null;
        },
        setItem: (k: string, v: string) => {
          if (throwing) throw new Error('blocked');
          store.set(k, v);
        },
      },
    });
    vi.stubGlobal('navigator', {
      get onLine() {
        return online;
      },
    });
  });
  afterEach(() => vi.unstubAllGlobals());

  it('detecta a mensagem real de producao', () => {
    expect(isChunkLoadError(chunkErr)).toBe(true);
  });
  it('recarrega uma vez', () => {
    expect(reloadOnceOnChunkError(chunkErr, 1000)).toBe(true);
    expect(reload).toHaveBeenCalledTimes(1);
  });
  it('nao recarrega de novo dentro do prazo', () => {
    reloadOnceOnChunkError(chunkErr, 1000);
    expect(reloadOnceOnChunkError(chunkErr, 1000 + CHUNK_RELOAD_WINDOW_MS - 1)).toBe(false);
    expect(reload).toHaveBeenCalledTimes(1);
  });
  it('recarrega de novo depois do prazo', () => {
    reloadOnceOnChunkError(chunkErr, 1000);
    expect(reloadOnceOnChunkError(chunkErr, 1000 + CHUNK_RELOAD_WINDOW_MS)).toBe(true);
    expect(reload).toHaveBeenCalledTimes(2);
  });
  it('erro que nao e de chunk nao recarrega', () => {
    expect(reloadOnceOnChunkError(new Error('Cannot read properties of undefined'))).toBe(false);
    expect(reload).not.toHaveBeenCalled();
  });
  it('offline nao recarrega', () => {
    online = false;
    expect(reloadOnceOnChunkError(chunkErr)).toBe(false);
    expect(reload).not.toHaveBeenCalled();
  });
  it('sessionStorage lancando erro nao recarrega nem quebra', () => {
    throwing = true;
    expect(reloadOnceOnChunkError(chunkErr)).toBe(false);
    expect(reload).not.toHaveBeenCalled();
  });
});
