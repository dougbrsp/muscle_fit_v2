// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, createElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { Conteudo } from './ExercicioScreen';

vi.mock('next/navigation', () => ({ useParams: () => ({}), useRouter: () => ({}), usePathname: () => '/' }));
const resetMock = vi.hoisted(() => vi.fn());
vi.mock('@/lib/dashboard-api', async (orig) => ({
  ...(await orig<typeof import('@/lib/dashboard-api')>()),
  resetExerciseProgression: resetMock,
}));
const PERMS = { progressao: { editar: 'todos' } };
const botao = (texto: string) =>
  [...document.body.querySelectorAll('button')].find((b) => b.textContent === texto) as HTMLButtonElement | undefined;

async function esperar(fn: () => void) {
  for (let i = 0; i < 60; i++) {
    try {
      return fn();
    } catch {
      await act(async () => { await new Promise((r) => setTimeout(r, 50)); });
    }
  }
  fn();
}

let root: Root | null = null;
let host: HTMLElement;
let client: QueryClient;

beforeAll(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  window.matchMedia ??= ((q: string) => ({
    matches: false, media: q, addEventListener: () => {}, removeEventListener: () => {},
    addListener: () => {}, removeListener: () => {}, onchange: null, dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
});

afterEach(async () => {
  await act(async () => root?.unmount());
  root = null;
  host?.remove();
  document.body.innerHTML = '';
  resetMock.mockReset();
});

const data = (over: Record<string, unknown> = {}) => ({
  window: { date_from: '2026-10-01', date_to: '2026-11-01' },
  exercise: { exercise_id: 7, name: 'Supino reto', amazfit_name: null },
  comparability_key: null,
  status: 'PROGRESSING',
  status_scope: null,
  status_reasons: [],
  exposures: [],
  records: {},
  e1rm_series: [],
  deload_sessions: [],
  progression_decisions: [],
  metric_versions: {},
  data_quality: 'ok',
  limitations: [],
  ...over,
});

async function render(body: unknown, permissions: unknown = null) {
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
  client = new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } });
  if (permissions) client.setQueryData(['current-user'], { permissions });
  await act(async () => {
    root!.render(
      createElement(QueryClientProvider, { client },
        createElement(MantineProvider, { env: 'test' }, createElement(Conteudo, { data: body as never, defaultGoal: null }))),
    );
  });
}

async function abrirConfirmacao() {
  await act(async () => botao('Reiniciar progressão')!.click());
  await esperar(() => { expect(document.body.textContent).toContain('Não é possível desfazer'); expect(botao('Reiniciar')).toBeDefined(); });
}

describe('ExercicioScreen mobile: reiniciar progressão (#421)', () => {
  it('sem permissão não mostra a ação nem a data', async () => {
    await render(data());
    expect(botao('Reiniciar progressão')).toBeUndefined();
    expect(host.querySelector('[data-testid="reset-at"]')).toBeNull();
  });

  it('com permissão mostra a ação', async () => {
    await render(data(), PERMS);
    expect(botao('Reiniciar progressão')).toBeDefined();
  });

  it('mostra a data do reinício e o estado sem referência', async () => {
    await render(data({ status: 'INSUFFICIENT_DATA', progression_reset_at: '2026-12-03T10:00:00' }));
    expect(host.querySelector('[data-testid="reset-at"]')?.textContent).toBe('Progressão reiniciada em 03/12/2026');
    expect(host.textContent).toContain('Sem referência desde o reinício');
    expect(host.textContent).not.toContain('Ainda não dá para dizer');
  });

  it('confirma, executa e invalida o dashboard', async () => {
    resetMock.mockResolvedValue({ exercise_id: 7, reset_at: 'x', removed_tracks: 1, refrozen_plans: 0 });
    await render(data(), PERMS);
    const spy = vi.spyOn(client, 'invalidateQueries');
    await abrirConfirmacao();
    await act(async () => botao('Reiniciar')!.click());
    expect(resetMock).toHaveBeenCalledWith(7);
    await esperar(() => expect(host.querySelector('[data-testid="reset-ok"]')).not.toBeNull());
    expect(spy).toHaveBeenCalledWith({ queryKey: ['dashboard'] });
  });

  it('mostra a mensagem do 409 do backend', async () => {
    resetMock.mockRejectedValue(new Error('Finalize o treino em andamento para reiniciar a progressão deste exercício.'));
    await render(data(), PERMS);
    await abrirConfirmacao();
    await act(async () => botao('Reiniciar')!.click());
    await esperar(() => expect(document.body.textContent).toContain('Finalize o treino em andamento'));
  });
});
