// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, createElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { PlanoClient } from './PlanoClient';

// Regressão (#675): irmãos com a mesma `key` deixavam o campo do check-in do aluno anterior órfão na tela.
// A rede é simulada no `apiFetch`; PlanoClient, PlanManager, UserPicker e os cartões são os reais.

const apiFetch = vi.hoisted(() => vi.fn());
vi.mock('@/lib/api', async (orig) => ({ ...(await orig<typeof import('@/lib/api')>()), apiFetch }));

const DOUG = { id: 1, username: 'doug', full_name: 'Doug' };
const ANA = { id: 2, username: 'ana', full_name: 'Ana Souza' };
const DIAS = [
  { value: 0, label: 'Segunda' },
  { value: 4, label: 'Sexta' },
];

async function responder(path: string) {
  const url = new URL(path, 'http://x');
  const aluno = Number(url.searchParams.get('user_id'));
  if (url.pathname === '/auth/me') return { ...DOUG, permissions: { 'nutricao.plano': { editar: 'todos' } } };
  if (url.pathname === '/workout-plan-templates/users-lookup') return { items: [DOUG, ANA], total: 2 };
  if (url.pathname === '/nutrition/checkin/settings') {
    const dia = DIAS[aluno === ANA.id ? 1 : 0];
    return { weekday: dia.value, weekday_label: dia.label, is_default: false, weekday_options: DIAS };
  }
  if (url.pathname === '/nutrition/plans') return { items: [], user: aluno === ANA.id ? ANA : DOUG };
  throw new Error(`rota não simulada: ${path}`);
}

let root: Root | null = null;
let host: HTMLElement;
let erros: unknown[][];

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
  window.HTMLElement.prototype.scrollIntoView ||= () => {};
});

beforeEach(() => {
  erros = [];
  vi.spyOn(console, 'error').mockImplementation((...args) => {
    erros.push(args);
  });
  apiFetch.mockImplementation(responder);
  host = document.createElement('div');
  document.body.appendChild(host);
});

afterEach(async () => {
  await act(async () => root?.unmount());
  root = null;
  host.remove();
  vi.restoreAllMocks();
});

async function assentar() {
  for (let i = 0; i < 5; i++) await act(async () => new Promise((r) => setTimeout(r, 10)));
}

async function montar() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  root = createRoot(host);
  await act(async () => {
    root!.render(
      createElement(QueryClientProvider, { client }, createElement(MantineProvider, null, createElement(PlanoClient))),
    );
  });
  await assentar();
}

/** Valor mostrado em cada campo "Dia do check-in semanal" presente na tela. */
const camposCheckin = () =>
  [...host.querySelectorAll('label')]
    .filter((l) => l.textContent === 'Dia do check-in semanal')
    .map((l) => (document.getElementById(l.htmlFor) as HTMLInputElement).value);

const limparAluno = async () => {
  const limpar = host.querySelector<HTMLButtonElement>('.mantine-InputClearButton-root')!;
  await act(async () => limpar.click());
  await assentar();
};

const escolherAluno = async (nome: string) => {
  const label = [...host.querySelectorAll('label')].find((l) => l.textContent === 'Aluno')!;
  const input = document.getElementById(label.htmlFor) as HTMLInputElement;
  await act(async () => input.click());
  // Digita o nome: com o rótulo do escolhido na caixa, o Select filtra a lista por ele.
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, nome);
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
  await assentar();
  const opcao = [...document.body.querySelectorAll<HTMLElement>('[role="option"]')].find((o) => o.textContent?.includes(nome))!;
  await act(async () => opcao.click());
  await assentar();
};

const chaveRepetida = () => erros.filter((args) => String(args[0]).includes('same key'));

describe('PlanoClient: campo do dia do check-in ao mudar de aluno', () => {
  it('limpar o aluno remove o campo', async () => {
    await montar();
    expect(camposCheckin()).toEqual(['Segunda']);
    await limparAluno();
    expect(camposCheckin()).toEqual([]);
    expect(chaveRepetida()).toEqual([]);
  });

  it('trocar de aluno deixa um campo só, do aluno atual', async () => {
    await montar();
    await escolherAluno('Ana');
    expect(camposCheckin()).toEqual(['Sexta']);
    expect(chaveRepetida()).toEqual([]);
  });
});
