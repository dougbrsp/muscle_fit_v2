import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { RedundancyPreviewResponse } from '@/lib/exercise-redundancy-api';
import { loadComparison, visibleComparison } from './OptionComparison';

const res = (n: number): RedundancyPreviewResponse => ({
  items: [],
  options: [
    {
      index: n,
      mapping_id: n,
      equipment_id: null,
      in_catalog: true,
      resistance: {
        registered: false,
        status: 'unknown',
        status_label: '',
        confidence: 'low',
        confidence_label: '',
        reliable: false,
        components: [],
      },
      contributions: [],
    },
  ],
});

describe('OptionComparison', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it('espera o debounce antes de chamar', async () => {
    const fetcher = vi.fn().mockResolvedValue(res(0));
    const p = loadComparison('a', fetcher, new AbortController().signal, 600);
    await vi.advanceTimersByTimeAsync(599);
    expect(fetcher).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    expect(await p).toEqual({ key: 'a', data: res(0), failed: false });
  });

  it('cancelada no debounce nunca chama; cancelada em voo não devolve resposta antiga', async () => {
    const f1 = vi.fn();
    const c1 = new AbortController();
    const p1 = loadComparison('a', f1, c1.signal, 600);
    c1.abort();
    expect(await p1).toBeNull();
    expect(f1).not.toHaveBeenCalled();

    let resolveOld!: (r: RedundancyPreviewResponse) => void;
    const c2 = new AbortController();
    const p2 = loadComparison('a', () => new Promise((r) => (resolveOld = r)), c2.signal, 0);
    await vi.advanceTimersByTimeAsync(0);
    c2.abort();
    resolveOld(res(1)); // chega fora de ordem, depois do cancelamento
    expect(await p2).toBeNull();
  });

  it('erro vira failed sem dado; erro após cancelamento é ignorado', async () => {
    const p = loadComparison('a', () => Promise.reject(new Error('x')), new AbortController().signal, 0);
    await vi.advanceTimersByTimeAsync(0);
    expect(await p).toEqual({ key: 'a', data: null, failed: true });

    const c = new AbortController();
    const p2 = loadComparison('a', () => new Promise((_, rej) => setTimeout(() => rej(new Error('x')), 10)), c.signal, 0);
    await vi.advanceTimersByTimeAsync(0);
    c.abort();
    await vi.advanceTimersByTimeAsync(10);
    expect(await p2).toBeNull();
  });

  it('visibleComparison: resultado de outra chave some (carregando); erro sem dado antigo', () => {
    const ok = { key: 'a', data: res(0), failed: false };
    expect(visibleComparison(null, 'a')).toEqual({ status: 'loading', data: null });
    expect(visibleComparison(ok, 'a').status).toBe('ready');
    expect(visibleComparison(ok, 'b')).toEqual({ status: 'loading', data: null });
    expect(visibleComparison({ key: 'b', data: null, failed: true }, 'b')).toEqual({ status: 'failed', data: null });
  });
});
