// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, createElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { stepsChartRows, stepsDefaultDate, stepsLatestLabel, type StepsDay } from '@/lib/steps-api';
import { theme } from '@/theme';
import { stepsCurlExample, StepsTokenCard } from './StepsTokenCard';

/** Seção Passos (#590): lacuna em vez de zero, último registro antigo, token exibido uma vez e revogação. */

const api = vi.hoisted(() => ({
  fetchStepsIngestTokens: vi.fn(),
  createStepsIngestToken: vi.fn(),
  revokeStepsIngestToken: vi.fn(),
}));
vi.mock('@/lib/steps-api', async (orig) => ({ ...(await orig<typeof import('@/lib/steps-api')>()), ...api }));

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

describe('stepsCurlExample', () => {
  it('usa placeholder, nunca um token real', () => {
    const text = stepsCurlExample('https://api.exemplo/ingest/steps');
    expect(text).toContain('Bearer mfs_SEU_TOKEN');
    expect(text).toContain('https://api.exemplo/ingest/steps');
  });
});

const botao = (texto: string) =>
  [...document.body.querySelectorAll('button')].find((b) => b.textContent === texto) as HTMLButtonElement | undefined;

async function esperar(fn: () => void) {
  for (let i = 0; i < 60; i++) {
    try {
      return fn();
    } catch {
      await act(async () => {
        await new Promise((r) => setTimeout(r, 50));
      });
    }
  }
  fn();
}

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
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
});

afterEach(async () => {
  await act(async () => {
    root?.unmount();
  });
  root = null;
  host?.remove();
  vi.clearAllMocks();
});

async function render() {
  host = document.createElement('div');
  document.body.appendChild(host);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  await act(async () => {
    root = createRoot(host);
    root.render(
      createElement(MantineProvider, { theme }, createElement(QueryClientProvider, { client }, createElement(StepsTokenCard))),
    );
  });
}

const RAW = 'mfs_segredo-de-teste-123';
const ATIVO = { id: 7, prefix: 'mfs_segr', created_at: '2026-12-19T10:00:00', last_used_at: null, revoked_at: null, revoked: false };

describe('StepsTokenCard', () => {
  it('exibe o token uma única vez, com aviso; depois só o prefixo', async () => {
    api.fetchStepsIngestTokens.mockResolvedValue({ items: [] });
    api.createStepsIngestToken.mockResolvedValue({ status: 'ok', id: 7, prefix: 'mfs_segr', token: RAW });
    await render();
    await esperar(() => expect(document.body.textContent).toContain('Nenhum token gerado.'));

    api.fetchStepsIngestTokens.mockResolvedValue({ items: [ATIVO] });
    await act(async () => botao('Gerar token')!.click());
    await esperar(() => expect(document.body.textContent).toContain(RAW));
    expect(document.body.textContent).toContain('não será exibido de novo');

    await act(async () => botao('Já copiei')!.click());
    await esperar(() => expect(document.body.textContent).toContain('mfs_segr…'));
    expect(document.body.textContent).not.toContain(RAW);
  });

  it('revoga só token ativo, pelo id', async () => {
    api.fetchStepsIngestTokens.mockResolvedValue({
      items: [ATIVO, { ...ATIVO, id: 3, prefix: 'mfs_velh', revoked_at: '2026-12-01T00:00:00', revoked: true }],
    });
    api.revokeStepsIngestToken.mockResolvedValue({ status: 'ok', id: 7, revoked: true });
    await render();
    await esperar(() => expect(document.body.textContent).toContain('mfs_velh…'));
    expect([...document.body.querySelectorAll('button')].filter((b) => b.textContent === 'Revogar')).toHaveLength(1);

    await act(async () => botao('Revogar')!.click());
    await esperar(() => expect(botao('Confirmar revogação')).toBeTruthy());
    await act(async () => botao('Confirmar revogação')!.click());
    await esperar(() => expect(api.revokeStepsIngestToken).toHaveBeenCalled());
    expect(api.revokeStepsIngestToken.mock.calls[0][0]).toBe(7);
  });
});
