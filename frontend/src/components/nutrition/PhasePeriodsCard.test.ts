// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { createElement, act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '@/lib/api';
import { cancelPhasePeriod, createPhasePeriod, fetchPhasePeriods, setPhasePeriodTraining } from '@/lib/nutrition-phase-periods';
import { targetsChangedKeys } from '@/lib/nutrition-plan-form';
import { PhasePeriodsCard } from './PhasePeriodsCard';

vi.mock('@/lib/nutrition-phase-periods', async (original) => ({
  ...(await original<typeof import('@/lib/nutrition-phase-periods')>()),
  fetchPhasePeriods: vi.fn(),
  createPhasePeriod: vi.fn(),
  cancelPhasePeriod: vi.fn(async () => ({})),
  setPhasePeriodTraining: vi.fn(async () => ({})),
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

async function montar(client = new QueryClient({ defaultOptions: { queries: { retry: false } } })) {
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
// Radio "Vou treinar" / "Não vou treinar" dentro de um radiogroup (o do formulário é o único com aria-labelledby).
const radios = (grupo: string) => Array.from(host.querySelectorAll<HTMLInputElement>(`${grupo} input[type="radio"]`));
const FORM = '[role="radiogroup"][aria-labelledby="phase-training-label"]';
const LINHA = '[data-testid="phase-period-row"] [role="radiogroup"]';
async function escolherTipo() {
  await act(async () => host.querySelector<HTMLInputElement>('input[readonly]')!.click());
  await act(async () => (document.querySelector('[role="option"]') as HTMLElement).click());
}
const periodo = (id: number, training_expected: boolean | null) => ({
  id, user_id: 7, kind: 'refeed', starts_on: `2026-12-0${id}`, ends_on: `2026-12-0${id}`, cancelled: false, ended: false, training_expected,
});
const listar = (...items: ReturnType<typeof periodo>[]) =>
  vi.mocked(fetchPhasePeriods).mockResolvedValue({ user_id: 7, constants: { max_days: { refeed: 2 } }, items });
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
    await escolherTipo();
    await act(async () => radios(FORM)[0].click());
    await act(async () => botao('Adicionar período').click());
    expect(createPhasePeriod).toHaveBeenCalledWith(expect.objectContaining({ user_id: 7 }));
    await esperar(() => !!host.querySelector('[role="alert"]')?.textContent?.includes('Já existe um período nessas datas.'));
    expect(host.querySelector('[role="alert"]')?.textContent).toContain('Já existe um período nessas datas.');
  });

  it.each([
    [0, true],
    [1, false],
  ])('só libera Adicionar após a resposta (opção %i envia %s) e volta a ficar sem marcação', async (indice, esperado) => {
    vi.mocked(createPhasePeriod).mockResolvedValue({} as never);
    await montar();
    await escolherTipo();
    expect(radios(FORM).some((r) => r.checked)).toBe(false);
    expect(botao('Adicionar período').disabled).toBe(true);
    await act(async () => radios(FORM)[indice].click());
    expect(botao('Adicionar período').disabled).toBe(false);
    await act(async () => botao('Adicionar período').click());
    expect(createPhasePeriod).toHaveBeenCalledWith(expect.objectContaining({ training_expected: esperado }));
    await esperar(() => !radios(FORM).some((r) => r.checked));
    expect(radios(FORM).some((r) => r.checked)).toBe(false);
  });

  it('mostra os três rótulos, sem marcação no período não informado', async () => {
    listar(periodo(1, true), periodo(2, false), periodo(3, null));
    await montar();
    const linhas = Array.from(host.querySelectorAll('[data-testid="phase-period-row"]'));
    expect(linhas.map((l) => /com treino|sem treino|treino não informado/.exec(l.textContent!)?.[0])).toEqual([
      'com treino',
      'sem treino',
      'treino não informado',
    ]);
    expect(linhas.map((l) => Array.from(l.querySelectorAll('input')).map((r) => r.checked))).toEqual([
      [true, false],
      [false, true],
      [false, false],
    ]);
  });

  it.each([
    ['sem resposta, mostra o texto da API', null, { training_unanswered_note: 'Texto vindo da API.' }, true],
    ['com resposta, não mostra', true, { training_unanswered_note: null }, false],
    ['com o campo ausente (API antiga), não mostra', null, {}, false],
  ])('nota do período %s', async (_caso, resposta, extra, aparece) => {
    listar({ ...periodo(1, resposta), ...extra });
    await montar();
    const linha = host.querySelector('[data-testid="phase-period-row"]')!;
    expect(linha.textContent!.includes('Texto vindo da API.')).toBe(aparece);
    // A nota fica entre o rótulo e as opções; sem ela, o rótulo encosta nas opções.
    const rotulo = resposta === null ? 'treino não informado' : 'com treino';
    expect(linha.textContent).toContain(`${rotulo}${aparece ? 'Texto vindo da API.' : ''}Vou treinar`);
  });

  it.each([
    [null, 0, true],
    [true, 1, false],
  ])('troca a resposta (de %s) por PATCH e invalida as consultas', async (atual, indice, esperado) => {
    listar(periodo(1, atual));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const invalidar = vi.spyOn(client, 'invalidateQueries');
    await montar(client);
    await act(async () => radios(LINHA)[indice].click());
    await esperar(() => vi.mocked(fetchPhasePeriods).mock.calls.length > 1 && invalidar.mock.calls.length > 1);
    expect(setPhasePeriodTraining).toHaveBeenCalledWith(1, esperado);
    expect(fetchPhasePeriods).toHaveBeenCalledTimes(2);
    for (const queryKey of targetsChangedKeys()) expect(invalidar).toHaveBeenCalledWith({ queryKey });
  });

  it('mostra carregamento e o erro da API só na linha trocada', async () => {
    listar(periodo(1, null), periodo(2, null));
    let falhar: (e: unknown) => void = () => {};
    vi.mocked(setPhasePeriodTraining).mockReturnValue(new Promise((_, reject) => (falhar = reject)));
    await montar();
    const linhas = () => Array.from(host.querySelectorAll('[data-testid="phase-period-row"]'));
    await act(async () => linhas()[1].querySelector('input')!.click());
    await esperar(() => !!linhas()[1].querySelector('[role="status"]'));
    expect(linhas()[1].querySelector('[role="status"]')).toBeTruthy();
    expect(linhas()[0].querySelector('[role="status"]')).toBeNull();
    await act(async () => falhar(new ApiError('x', 409, { error: 'phase_period_cancelled', message: 'Período encerrado.' })));
    await esperar(() => !!linhas()[1].querySelector('[role="alert"]'));
    expect(linhas()[1].querySelector('[role="alert"]')?.textContent).toContain('Período encerrado.');
    expect(linhas()[0].querySelector('[role="alert"]')).toBeNull();
    expect(Array.from(linhas()[1].querySelectorAll('input')).some((r) => r.checked)).toBe(false);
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
