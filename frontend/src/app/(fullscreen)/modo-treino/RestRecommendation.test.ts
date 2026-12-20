// @vitest-environment jsdom
// #612: o "Editar" do descanso na série unilateral edita reps e RPE por lado.
import { MantineProvider } from '@mantine/core';
import { act, createElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { theme } from '@/theme';
import { RestSavedSetEditor } from './RestRecommendation';

let root: Root | null = null;
let host: HTMLDivElement | null = null;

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
});

async function mount(values: Parameters<typeof RestSavedSetEditor>[0]['values'], onSave = vi.fn(async () => {})) {
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => {
    root!.render(
      createElement(MantineProvider, { theme }, createElement(RestSavedSetEditor, { values, weightUnit: 'kg', onSave, startOpen: true })),
    );
  });
  return onSave;
}

async function click(selector: string) {
  const el = host!.querySelector<HTMLElement>(selector);
  expect(el).not.toBeNull();
  await act(async () => {
    el!.click();
  });
}

const UNILATERAL = {
  reps: 8,
  weight_kg: 30,
  rpe: 9,
  reps_left: 8,
  reps_right: 10,
  rpe_left: 9,
  rpe_right: 8,
  sides_text: 'reps E 8 · D 10; RPE E 9 · D 8',
};

describe('RestSavedSetEditor (#612)', () => {
  it('série unilateral mostra reps e RPE por lado e carga única', async () => {
    await mount(UNILATERAL);
    expect(host!.querySelector('[data-testid="rest-set-edit-sides"]')).not.toBeNull();
    for (const label of ['Repetições do lado esquerdo', 'RPE do lado esquerdo', 'Repetições do lado direito', 'RPE do lado direito']) {
      expect(host!.querySelector(`[aria-label="Aumentar ${label}"]`)).not.toBeNull();
    }
    expect(host!.querySelectorAll('[aria-label="Aumentar Carga (kg)"]')).toHaveLength(1);
    expect(host!.querySelector('[aria-label="Aumentar Reps"]')).toBeNull();
    expect(host!.querySelector('[data-testid="rest-set-summary"]')!.textContent).toBe(
      '8 reps · 30 kg · RPE 9 (reps E 8 · D 10; RPE E 9 · D 8)',
    );
  });

  it('salvar chama onSave só com os lados alterados', async () => {
    const onSave = await mount(UNILATERAL);
    await click('[aria-label="Aumentar Repetições do lado esquerdo"]');
    await click('[aria-label="Diminuir RPE do lado direito"]');
    await click('[data-testid="rest-set-edit-save"]');
    expect(onSave).toHaveBeenCalledWith({ reps_left: 9, rpe_right: 7.5 });
  });

  it('série bilateral continua com os campos únicos', async () => {
    const onSave = await mount({ reps: 10, weight_kg: 32.5, rpe: 8 });
    expect(host!.querySelector('[data-testid="rest-set-edit-sides"]')).toBeNull();
    await click('[aria-label="Aumentar Reps"]');
    await click('[data-testid="rest-set-edit-save"]');
    expect(onSave).toHaveBeenCalledWith({ reps: 11 });
  });
});
