// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { createElement, act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '@/lib/api';
import { FatSecretResults } from './FatSecretResults';

const mocks = vi.hoisted(() => ({ search: vi.fn(), imp: vi.fn(), can: vi.fn(() => true) }));
vi.mock('@/lib/use-permissions', () => ({ usePermissions: () => ({ ready: true, can: mocks.can }) }));
vi.mock('@/lib/nutrition-api', () => ({
  externalFoodKeys: { fatsecretSearch: (q: string) => ['fs', q] },
  searchFatSecretFoods: mocks.search,
  importFatSecretFood: mocks.imp,
}));

let root: Root | null = null;
let host: HTMLElement | null = null;

beforeAll(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  window.matchMedia ||= ((query: string) => ({
    matches: false, media: query, onchange: null, addListener() {}, removeListener() {},
    addEventListener() {}, removeEventListener() {}, dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
});
beforeEach(() => { vi.useFakeTimers(); });
afterEach(async () => {
  vi.useRealTimers();
  mocks.can.mockReturnValue(true);
  await act(async () => { root?.unmount(); });
  host?.remove();
  document.body.innerHTML = '';
  vi.clearAllMocks();
});

const ATTR = { text: 'Powered by fatsecret', url: 'https://www.fatsecret.com' };
const ITEM = { food_id: '33691', name: 'Rice', brand: 'Acme', food_type: 'Generic', description: 'Per 100g - Calories: 130kcal' };

async function avancar(ms: number) {
  await act(async () => { await vi.advanceTimersByTimeAsync(ms); });
}

async function montar(term: string, onImported = vi.fn(), esperaMs = 650) {
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
  const qc = new QueryClient();
  await act(async () => {
    root!.render(
      createElement(QueryClientProvider, { client: qc }, createElement(MantineProvider, { env: 'test' }, createElement(FatSecretResults, { term, onImported }))),
    );
  });
  if (esperaMs > 0) await avancar(esperaMs);
  return onImported;
}

describe('FatSecretResults (#618)', () => {
  it('some quando unavailable, lista vazia, erro ou termo curto', async () => {
    mocks.search.mockResolvedValue({ query: 'rice', total_hits: 0, items: [], unavailable: true, attribution: ATTR });
    await montar('rice');
    expect(document.querySelector('[data-testid="fatsecret-results"]')).toBeNull();
  });
  it('some com lista vazia', async () => {
    mocks.search.mockResolvedValue({ query: 'rice', total_hits: 0, items: [], unavailable: false, attribution: ATTR });
    await montar('rice');
    expect(document.querySelector('[data-testid="fatsecret-results"]')).toBeNull();
  });
  it('some com erro', async () => {
    mocks.search.mockRejectedValue(new ApiError('x', 500));
    await montar('rice');
    expect(document.querySelector('[data-testid="fatsecret-results"]')).toBeNull();
  });
  it('debounce: não busca aos 500 ms e busca aos 650 ms', async () => {
    mocks.search.mockResolvedValue({ query: 'rice', total_hits: 0, items: [], unavailable: false, attribution: ATTR });
    // useDebouncedValue começa com o valor inicial; o atraso vale para a mudança do termo.
    await montar('', vi.fn(), 0);
    await act(async () => {
      root!.render(
        createElement(QueryClientProvider, { client: new QueryClient() }, createElement(MantineProvider, { env: 'test' }, createElement(FatSecretResults, { term: 'rice', onImported: vi.fn() }))),
      );
    });
    await avancar(500);
    expect(mocks.search).not.toHaveBeenCalled();
    await avancar(150);
    expect(mocks.search).toHaveBeenCalledTimes(1);
  });
  it('não consulta com menos de 3 caracteres', async () => {
    await montar('ri');
    await avancar(1000);
    expect(mocks.search).not.toHaveBeenCalled();
  });
  it('sem permissão de editar alimentos a seção não aparece nem consulta', async () => {
    mocks.can.mockReturnValue(false);
    mocks.search.mockResolvedValue({ query: 'rice', total_hits: 1, items: [ITEM], unavailable: false, attribution: ATTR });
    await montar('rice');
    await avancar(1000);
    expect(mocks.can).toHaveBeenCalledWith('nutricao.alimentos', 'editar');
    expect(mocks.search).not.toHaveBeenCalled();
    expect(document.querySelector('[data-testid="fatsecret-results"]')).toBeNull();
  });
  it.each([
    'http://www.fatsecret.com',
    'https://evil.com/fatsecret.com',
    'https://fatsecret.com.evil.com',
    'javascript:alert(1)',
  ])('URL %s fica sem link', async (url) => {
    mocks.search.mockResolvedValue({ query: 'rice', total_hits: 1, items: [ITEM], unavailable: false, attribution: { text: 'Powered by fatsecret', url } });
    await montar('rice');
    expect(document.body.textContent).toContain('Powered by fatsecret');
    expect(document.querySelector('a')).toBeNull();
  });
  it('429 mostra a mensagem da API', async () => {
    mocks.search.mockResolvedValue({ query: 'rice', total_hits: 1, items: [ITEM], unavailable: false, attribution: ATTR });
    mocks.imp.mockRejectedValue(new ApiError('x', 429, { error: 'fatsecret_daily_limit', message: 'Limite diário da FatSecret atingido.', limit: 50 }));
    await montar('rice');
    await act(async () => { (document.querySelector('button[aria-label="Importar Rice"]') as HTMLButtonElement).click(); });
    await avancar(25);
    expect(document.body.textContent).toContain('Limite diário da FatSecret atingido.');
  });
  it('com itens mostra título, selo, descrição e atribuição com link seguro; importar chama o callback', async () => {
    mocks.search.mockResolvedValue({ query: 'rice', total_hits: 1, items: [ITEM], unavailable: false, attribution: ATTR });
    const food = { id: 9, name: 'Rice', source: 'fatsecret' };
    mocks.imp.mockResolvedValue(food);
    const onImported = await montar('rice');
    expect(document.body.textContent).toContain('Per 100g - Calories: 130kcal');
    expect(document.body.textContent).toContain('Powered by fatsecret');
    const a = document.querySelector('a') as HTMLAnchorElement;
    expect(a.getAttribute('target')).toBe('_blank');
    expect(a.getAttribute('rel')).toBe('noopener noreferrer');
    await act(async () => { (document.querySelector('button[aria-label="Importar Rice"]') as HTMLButtonElement).click(); });
    await avancar(25);
    expect(mocks.imp).toHaveBeenCalledWith('33691');
    expect(onImported).toHaveBeenCalledWith(food, expect.anything(), undefined, expect.anything());
  });
  it('422 na importação mostra mensagem curta e mantém a lista', async () => {
    mocks.search.mockResolvedValue({ query: 'rice', total_hits: 1, items: [ITEM], unavailable: false, attribution: ATTR });
    mocks.imp.mockRejectedValue(new ApiError('x', 422, { message: 'Sem porção em g ou ml (API).' }));
    await montar('rice');
    await act(async () => { (document.querySelector('button[aria-label="Importar Rice"]') as HTMLButtonElement).click(); });
    await avancar(25);
    expect(document.body.textContent).toContain('Sem porção em g ou ml (API).');
    expect(document.body.textContent).toContain('Rice');
  });
});
