// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { createElement, act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { BarcodeConflictReview } from './BarcodeConflictReview';

// #445: existente x novo; Manter = comportamento atual; Substituir só com can_edit e depois de confirmar (PUT no existente).

const fetchFood = vi.hoisted(() => vi.fn());
const updateFood = vi.hoisted(() => vi.fn());
vi.mock('@/lib/nutrition-api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/lib/nutrition-api')>()),
  fetchFood,
  updateFood,
}));

const existente = (can_edit: boolean) => ({
  id: 5, name: 'Iogurte antigo', brand: 'Marca A', basis: 'g', table_base_amount: 100,
  per_100: { energy_kcal: 60 }, per_table_base: { energy_kcal: 60 }, permissions: { can_edit },
});
const PAYLOAD = { name: 'Iogurte novo', brand: 'Marca B', basis: 'g', table_base_amount: 100, energy_kcal: 70 };

let root: Root | null = null;
let host: HTMLElement;

beforeAll(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  window.matchMedia ||= ((query: string) => ({
    matches: false, media: query, onchange: null, addListener() {}, removeListener() {},
    addEventListener() {}, removeEventListener() {}, dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
});
beforeEach(() => {
  host = document.createElement('div');
  document.body.appendChild(host);
});
afterEach(async () => {
  await act(async () => { root?.unmount(); });
  root = null;
  host.remove();
  document.body.innerHTML = '';
  vi.clearAllMocks();
});

const esperar = async () => { for (let i = 0; i < 3; i++) await act(async () => { await new Promise((r) => setTimeout(r, 25)); }); };
const botao = (texto: string) => Array.from(host.querySelectorAll('button')).find((b) => b.textContent?.includes(texto)) ?? null;
const clicar = async (el: HTMLElement | null) => { expect(el).not.toBeNull(); await act(async () => { el!.click(); }); await esperar(); };

async function montar(canEdit: boolean, over: Record<string, unknown> = {}, food: Record<string, unknown> = {}) {
  fetchFood.mockResolvedValue({ ...existente(canEdit), ...food });
  const props = { existingId: 5, payload: PAYLOAD, onKeep: vi.fn(), onReplaced: vi.fn(), onCancel: vi.fn(), ...over };
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  root = createRoot(host);
  await act(async () => {
    root!.render(createElement(QueryClientProvider, { client }, createElement(MantineProvider, { env: 'test' }, createElement(BarcodeConflictReview, props))));
  });
  await esperar();
  return props;
}

describe('BarcodeConflictReview', () => {
  it('mostra existente e novo lado a lado', async () => {
    await montar(true);
    expect(host.textContent).toContain('Iogurte antigo');
    expect(host.textContent).toContain('Iogurte novo');
  });

  it('Manter seleciona o existente sem gravar', async () => {
    const props = await montar(true);
    await clicar(botao('Manter'));
    expect(props.onKeep).toHaveBeenCalledWith(5);
    expect(updateFood).not.toHaveBeenCalled();
  });

  it('Substituir pede confirmação e só então faz PUT no existente', async () => {
    updateFood.mockResolvedValue({ id: 5 });
    const props = await montar(true);
    await clicar(botao('Substituir'));
    expect(updateFood).not.toHaveBeenCalled();
    expect(host.querySelector('[data-testid="conflito-confirmar-texto"]')).not.toBeNull();
    await clicar(botao('Confirmar substituição'));
    expect(updateFood).toHaveBeenCalledWith(5, PAYLOAD);
    expect(props.onReplaced.mock.calls[0][0]).toEqual({ id: 5 });
  });

  it('sem can_edit: explica e só oferece Manter', async () => {
    await montar(false);
    expect(botao('Substituir')).toBeNull();
    expect(host.querySelector('[data-testid="conflito-sem-permissao"]')).not.toBeNull();
    expect(botao('Manter')).not.toBeNull();
  });

  it('Cancelar não altera nada', async () => {
    const props = await montar(true);
    await clicar(botao('Cancelar'));
    expect(props.onCancel).toHaveBeenCalled();
    expect(updateFood).not.toHaveBeenCalled();
  });

  it('sem onKeep, "Manter o existente" não aparece', async () => {
    await montar(true, { onKeep: undefined });
    expect(botao('Manter')).toBeNull();
    expect(botao('Cancelar')).not.toBeNull();
  });

  it('base nula no existente: mostra só a unidade, sem número inventado', async () => {
    await montar(true, {}, { table_base_amount: null });
    const col = host.querySelector('[data-testid="conflito-Existente"]')!;
    expect(col.textContent).toContain('Tabela por g');
    expect(col.textContent).not.toContain('100 g');
  });
});
