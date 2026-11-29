// @vitest-environment jsdom
import { act, createElement, useState } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeAll, describe, expect, it } from 'vitest';
import { DRAG_DEAD_ZONE_PX as DZ, DRAG_PIXELS_PER_STEP as PX } from '@/lib/workout-mode-drag-adjust';
import { DragNumberField, type DragNumberFieldProps } from './DragNumberField';

let root: Root | null = null;
let host: HTMLElement;

beforeAll(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
});

afterEach(async () => {
  await act(async () => {
    root?.unmount();
  });
  root = null;
  host?.remove();
});

type Props = Omit<DragNumberFieldProps, 'value' | 'onChange'> & { initial: number };

// Limites e passos são dados de teste: quem chama os lê do servidor/espelho.
async function mount(props: Partial<Props> = {}) {
  const changes: number[] = [];
  const { initial = 10, ...rest } = props;
  function Harness() {
    const [value, setValue] = useState(initial);
    return createElement(DragNumberField, {
      label: 'Repetições',
      step: 1,
      min: 0,
      max: 12,
      ...rest,
      value,
      onChange: (v: number) => {
        changes.push(v);
        setValue(v);
      },
    });
  }
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => {
    root!.render(createElement(Harness));
  });
  const spin = host.querySelector('[role="spinbutton"]') as HTMLElement;
  const minus = host.querySelector('button[aria-label^="Diminuir"]') as HTMLButtonElement;
  const plus = host.querySelector('button[aria-label^="Aumentar"]') as HTMLButtonElement;
  return { spin, minus, plus, changes };
}

// jsdom não tem PointerEvent: MouseEvent com o tipo pointer* chega aos handlers do React (pointerId fica undefined).
function pointer(el: HTMLElement, type: string, clientY: number) {
  act(() => {
    el.dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, clientY, button: 0 }));
  });
}

function key(el: HTMLElement, k: string) {
  act(() => {
    el.dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true }));
  });
}

describe('DragNumberField', () => {
  it('renderiza valor, rótulo e ARIA', async () => {
    const { spin, minus, plus } = await mount({ initial: 7.5, step: 0.5, label: 'Carga', unit: 'kg', max: 200 });
    expect(spin.textContent).toContain('Carga');
    expect(spin.textContent).toContain('7,5');
    expect(spin.getAttribute('aria-valuenow')).toBe('7.5');
    expect(spin.getAttribute('aria-valuemin')).toBe('0');
    expect(spin.getAttribute('aria-valuemax')).toBe('200');
    expect(spin.getAttribute('aria-valuetext')).toBe('7,5 kg');
    expect(spin.getAttribute('aria-label')).toBe('Carga');
    expect(spin.tabIndex).toBe(0);
    expect(minus.getAttribute('aria-label')).toBe('Diminuir Carga');
    expect(plus.getAttribute('aria-label')).toBe('Aumentar Carga');
  });

  it('sem limites: sem aria-valuemin/max', async () => {
    const { spin } = await mount({ min: null, max: undefined });
    expect(spin.hasAttribute('aria-valuemin')).toBe(false);
    expect(spin.hasAttribute('aria-valuemax')).toBe(false);
  });

  it('botões respeitam os limites', async () => {
    const { spin, minus, plus } = await mount({ initial: 11 });
    act(() => plus.click());
    expect(spin.getAttribute('aria-valuenow')).toBe('12');
    expect(plus.disabled).toBe(true);
    act(() => minus.click());
    expect(spin.getAttribute('aria-valuenow')).toBe('11');
  });

  it('teclado: setas e Home/End', async () => {
    const { spin, changes } = await mount({ initial: 5 });
    key(spin, 'ArrowUp');
    expect(spin.getAttribute('aria-valuenow')).toBe('6');
    key(spin, 'ArrowDown');
    key(spin, 'ArrowDown');
    expect(spin.getAttribute('aria-valuenow')).toBe('4');
    key(spin, 'End');
    expect(spin.getAttribute('aria-valuenow')).toBe('12');
    key(spin, 'Home');
    expect(spin.getAttribute('aria-valuenow')).toBe('0');
    key(spin, 'Home');
    expect(changes).toEqual([6, 5, 4, 12, 0]);
  });

  it('arrasto muda o valor durante o gesto e para ao soltar', async () => {
    const { spin, changes } = await mount({ initial: 5 });
    pointer(spin, 'pointerdown', 300);
    pointer(spin, 'pointermove', 300 - (DZ + 1));
    expect(spin.getAttribute('aria-valuenow')).toBe('6');
    pointer(spin, 'pointermove', 300 - (DZ + PX * 2));
    expect(spin.getAttribute('aria-valuenow')).toBe('8');
    pointer(spin, 'pointermove', 300 + (DZ + 1)); // volta abaixo do início
    expect(spin.getAttribute('aria-valuenow')).toBe('4');
    pointer(spin, 'pointerup', 300 + (DZ + 1));
    pointer(spin, 'pointermove', 0);
    expect(spin.getAttribute('aria-valuenow')).toBe('4');
    expect(changes).toEqual([6, 8, 4]);
  });

  it('toque curto (zona morta) não muda o valor; pointercancel encerra o gesto', async () => {
    const { spin, changes } = await mount({ initial: 5 });
    pointer(spin, 'pointerdown', 300);
    pointer(spin, 'pointermove', 300 - DZ);
    pointer(spin, 'pointercancel', 300 - DZ);
    pointer(spin, 'pointermove', 0);
    expect(spin.getAttribute('aria-valuenow')).toBe('5');
    expect(changes).toEqual([]);
  });

  it('disabled: nada muda', async () => {
    const { spin, minus, plus, changes } = await mount({ initial: 5, disabled: true });
    expect(minus.disabled && plus.disabled).toBe(true);
    expect(spin.getAttribute('aria-disabled')).toBe('true');
    expect(spin.tabIndex).toBe(-1);
    key(spin, 'ArrowUp');
    pointer(spin, 'pointerdown', 300);
    pointer(spin, 'pointermove', 0);
    expect(changes).toEqual([]);
  });
});
