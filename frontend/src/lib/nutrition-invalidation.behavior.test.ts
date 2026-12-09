// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { createElement, act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import RegistroExerciciosPage from '@/app/(app)/registro-exercicios/page';
import { WorkoutDetailClient } from '@/app/(app)/registro-exercicios/[activityId]/WorkoutDetailClient';
import { apiFetch } from '@/lib/api';
import { invalidateNutritionAfterActivityChange } from '@/lib/nutrition-api';

// Comportamento (não texto): concluir e excluir treino disparam a invalidação das leituras de nutrição.
vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: vi.fn() }),
  useParams: () => ({ activityId: '7' }),
  usePathname: () => '/registro-exercicios/7',
}));
vi.mock('@/lib/api', async (orig) => ({ ...(await orig<typeof import('@/lib/api')>()), apiFetch: vi.fn() }));
vi.mock('@/lib/nutrition-api', async (orig) => ({
  ...(await orig<typeof import('@/lib/nutrition-api')>()),
  invalidateNutritionAfterActivityChange: vi.fn().mockResolvedValue(undefined),
}));

const TREINO = { id: 7, local_date: '2026-12-01', activity_type: 'strength', name: 'Treino A', session_status: 'in_progress', exercises: [] };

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
  (globalThis as { ResizeObserver?: unknown }).ResizeObserver ||= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
});

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(apiFetch).mockImplementation((async (url: string, init?: { method?: string }) => {
    if (url.startsWith('/activities?')) return { items: [TREINO] };
    if (url === '/activities/7' && !init?.method) return TREINO;
    return { items: [] };
  }) as never);
  host = document.createElement('div');
  document.body.appendChild(host);
});

afterEach(async () => {
  await act(async () => {
    root?.unmount();
  });
  root = null;
  host.remove();
  document.body.innerHTML = '';
});

async function montar(tela: Parameters<typeof createElement>[0]) {
  root = createRoot(host);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  await act(async () => {
    root!.render(createElement(QueryClientProvider, { client }, createElement(MantineProvider, { env: 'test' }, createElement(tela))));
  });
}

// Botão por papel e nome acessível (aria-label ou texto).
const botao = (nome: string) =>
  Array.from(document.body.querySelectorAll('button')).find((b) => (b.getAttribute('aria-label') ?? b.textContent ?? '').trim() === nome) as
    | HTMLElement
    | undefined;

// Espera o botão aparecer (dados assíncronos e modais) em vez de atraso fixo.
const aguardarBotao = (nome: string) => vi.waitFor(() => expect(botao(nome)).toBeTruthy());

async function clicar(el: HTMLElement | undefined | null) {
  expect(el).toBeTruthy();
  await act(async () => {
    el!.click();
  });
}

describe('invalidação da nutrição ao mudar atividade (comportamento)', () => {
  it('excluir treino (lista) dispara invalidateNutritionAfterActivityChange', async () => {
    await montar(RegistroExerciciosPage);
    // shortcut: o ActionIcon de excluir só tem Tooltip, sem aria-label; acha pelo ícone até a tela ganhar nome acessível.
    await vi.waitFor(() => expect(document.body.querySelector('svg.tabler-icon-trash')).toBeTruthy());
    await clicar(document.body.querySelector('svg.tabler-icon-trash')?.closest('button'));
    await aguardarBotao('Apagar');
    await clicar(botao('Apagar'));
    await vi.waitFor(() => {
      expect(vi.mocked(apiFetch)).toHaveBeenCalledWith('/activities/7', { method: 'DELETE' });
      expect(invalidateNutritionAfterActivityChange).toHaveBeenCalledTimes(1);
    });
  });

  it('finalizar treino (detalhe) dispara invalidateNutritionAfterActivityChange', async () => {
    await montar(WorkoutDetailClient);
    await aguardarBotao('Finalizar treino');
    await clicar(botao('Finalizar treino'));
    await aguardarBotao('Confirmar encerramento');
    await clicar(botao('Confirmar encerramento'));
    await vi.waitFor(() => {
      expect(vi.mocked(apiFetch)).toHaveBeenCalledWith('/workout-sessions/7/finish', expect.objectContaining({ method: 'POST' }));
      expect(invalidateNutritionAfterActivityChange).toHaveBeenCalledTimes(1);
    });
  });
});
