// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { createElement, act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '@/lib/api';
import { cancelPhasePeriod, createPhasePeriod, fetchPhasePeriods } from '@/lib/nutrition-phase-periods';
import { PhasePeriodsCard } from './PhasePeriodsCard';

vi.mock('@/lib/nutrition-phase-periods', async (original) => ({
  ...(await original<typeof import('@/lib/nutrition-phase-periods')>()),
  fetchPhasePeriods: vi.fn(),
  createPhasePeriod: vi.fn(),
  cancelPhasePeriod: vi.fn(async () => ({})),
}));

let root: Root | null = null;
let host: HTMLElement;

beforeAll(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  window.matchMedia ||= ((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addListener() {},
    removeListener() {},
    addEventListener() {},
    removeEventListener() {},
    dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
  class RO {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
  (globalThis as { ResizeObserver?: unknown }).ResizeObserver ||= RO;
  window.HTMLElement.prototype.scrollIntoView ||= () => {};
});

beforeEach(() => {
  host = document.createElement('div');
  document.body.appendChild(host);
  vi.mocked(fetchPhasePeriods).mockResolvedValue({
    user_id: 7,
    constants: { max_days: { refeed: 2, diet_break: 14 } },
    items: [
      { id: 1, user_id: 7, kind: 'refeed', starts_on: '2026-12-01', ends_on: '2026-12-02', cancelled: false, ended: false },
      { id: 2, user_id: 7, kind: 'diet_break', starts_on: '2026-11-01', ends_on: '2026-11-07', cancelled: true, ended: true },
    ],
  });
});

afterEach(async () => {
  await act(async () => root?.unmount());
  root = null;
  host.remove();
  document.body.innerHTML = '';
  vi.clearAllMocks();
});

async function montar() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  root = createRoot(host);
  await act(async () => {
    root!.render(
      createElement(
        QueryClientProvider,
        { client },
        createElement(MantineProvider, { env: 'test' }, createElement(PhasePeriodsCard, { userId: 7 })),
      ),
    );
  });
  await act(async () => {
    await new Promise((r) => setTimeout(r, 0));
  });
}
const botao = (texto: string) => Array.from(document.querySelectorAll('button')).find((b) => b.textContent === texto)!;
// Espera fora do polling dentro de act: cada tick descarrega as atualizações em um act curto.
async function esperar(cond: () => boolean, ms = 3000) {
  for (let t = 0; t < ms && !cond(); t += 20) {
    await act(async () => {
      await new Promise((r) => setTimeout(r, 20));
    });
  }
}

describe('PhasePeriodsCard', () => {
  it('lista só os períodos com ended=false do aluno-alvo', async () => {
    await montar();
    expect(fetchPhasePeriods).toHaveBeenCalledWith(7);
    const linhas = host.querySelectorAll('[data-testid="phase-period-row"]');
    expect(linhas).toHaveLength(1);
    expect(linhas[0].textContent).toContain('01/12/2026 a 02/12/2026');
    expect(host.textContent).not.toContain('Encerrado');
    expect(host.textContent).not.toContain('01/11/2026');
  });

  it('item sem ended (API antiga durante o deploy) aparece na lista', async () => {
    vi.mocked(fetchPhasePeriods).mockResolvedValue({
      user_id: 7,
      constants: { max_days: { refeed: 2, diet_break: 14 } },
      items: [{ id: 3, user_id: 7, kind: 'refeed', starts_on: '2026-12-05', ends_on: '2026-12-06', cancelled: false }] as never,
    });
    await montar();
    expect(host.querySelectorAll('[data-testid="phase-period-row"]')).toHaveLength(1);
  });

  it('com todos encerrados mostra o estado vazio', async () => {
    vi.mocked(fetchPhasePeriods).mockResolvedValue({
      user_id: 7,
      constants: { max_days: { refeed: 2, diet_break: 14 } },
      items: [{ id: 2, user_id: 7, kind: 'diet_break', starts_on: '2026-11-01', ends_on: '2026-11-07', cancelled: false, ended: true }],
    });
    await montar();
    expect(host.querySelectorAll('[data-testid="phase-period-row"]')).toHaveLength(0);
    expect(host.textContent).toContain('Nenhum período cadastrado.');
  });

  it('mostra o rótulo do backend no 409 ao adicionar', async () => {
    vi.mocked(createPhasePeriod).mockRejectedValue(
      new ApiError('x', 409, { error: 'phase_period_overlap', message: 'Já existe um período nessas datas.' }),
    );
    await montar();
    const campo = host.querySelector<HTMLInputElement>('input[readonly]')!;
    await act(async () => campo.click());
    const opcao = document.querySelector('[role="option"]') as HTMLElement;
    await act(async () => opcao.click());
    await act(async () => botao('Adicionar período').click());
    expect(createPhasePeriod).toHaveBeenCalledWith(expect.objectContaining({ user_id: 7 }));
    await esperar(() => !!host.querySelector('[role="alert"]')?.textContent?.includes('Já existe um período nessas datas.'));
    expect(host.querySelector('[role="alert"]')?.textContent).toContain('Já existe um período nessas datas.');
  });

  it('encerra só depois da confirmação', async () => {
    await montar();
    await act(async () => botao('Encerrar').click());
    expect(cancelPhasePeriod).not.toHaveBeenCalled();
    await esperar(() => !!botao('Encerrar período'));
    expect(botao('Encerrar período'), 'modal de confirmação não abriu').toBeTruthy();
    await act(async () => botao('Encerrar período').click());
    await esperar(() => vi.mocked(cancelPhasePeriod).mock.calls.length > 0);
    expect(cancelPhasePeriod).toHaveBeenCalledWith(1);
  });
});
