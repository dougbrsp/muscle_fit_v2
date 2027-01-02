// @vitest-environment jsdom
// #760: o padrão do `NumberInput` vem do tema real.
import { MantineProvider, NumberInput, type NumberInputProps } from '@mantine/core';
import { act, createElement, useState } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { theme } from '@/theme';

let root: Root | null = null;
let host: HTMLDivElement;
let last: number | string = '';

beforeAll(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
});

afterEach(() => {
  act(() => root?.unmount());
  host.remove();
  root = null;
  last = '';
});

function Field(props: NumberInputProps) {
  const [value, setValue] = useState<number | string>(props.value ?? '');
  return createElement(NumberInput, {
    ...props,
    value,
    onChange: (next: number | string) => {
      last = next;
      setValue(next);
    },
  });
}

async function mount(props: NumberInputProps = {}, withTheme = true): Promise<HTMLInputElement> {
  host = document.body.appendChild(document.createElement('div'));
  root = createRoot(host);
  await act(async () => root!.render(createElement(MantineProvider, { theme: withTheme ? theme : undefined }, createElement(Field, props))));
  return host.querySelector('input')!;
}

/** Troca o texto e o cursor como o navegador faria. */
async function change(input: HTMLInputElement, text: string) {
  const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!;
  await act(async () => {
    set.call(input, text);
    input.setSelectionRange(text.length, text.length);
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
}

async function typeKeys(input: HTMLInputElement, keys: string) {
  await act(async () => input.focus());
  for (const key of keys) await change(input, input.value + key);
}

/** `paste` de verdade; o jsdom não executa a colagem padrão, então ela é feita aqui se ninguém a impedir. */
async function paste(input: HTMLInputElement, text: string) {
  const event = new Event('paste', { bubbles: true, cancelable: true });
  Object.defineProperty(event, 'clipboardData', { value: { getData: () => text } });
  await act(async () => {
    input.focus();
    input.dispatchEvent(event);
  });
  if (event.defaultPrevented || input.disabled || input.readOnly) return;
  const start = input.selectionStart!;
  const next = input.value.slice(0, start) + text + input.value.slice(input.selectionEnd!);
  const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!;
  await act(async () => {
    set.call(input, next);
    input.setSelectionRange(start + text.length, start + text.length);
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
}

const blur = (input: HTMLInputElement) => act(async () => input.blur());

describe('NumberInput com o padrão do tema', () => {
  it.each(['47,5', '47.5'])('digitar "%s" vira 47.5 e mostra vírgula', async (keys) => {
    const input = await mount();
    await typeKeys(input, keys);
    await blur(input);
    expect(last).toBe(47.5);
    expect(input.value).toBe('47,5');
    expect(input.getAttribute('inputmode')).toBe('decimal');
  });

  it.each(['0,5', '47,05'])('"%s" não perde a vírgula no meio da digitação', async (keys) => {
    const input = await mount();
    await typeKeys(input, keys);
    expect(input.value).toBe(keys);
    await blur(input);
    expect(last).toBe(Number(keys.replace(',', '.')));
  });

  it.each(['47,5', '47.5', ' 47.5 '])('colar "%s" vira 47.5', async (text) => {
    const input = await mount();
    await paste(input, text);
    expect(last).toBe(47.5);
    await blur(input);
    expect(input.value).toBe('47,5');
  });

  it('colar milhar "10.000" num inteiro com separador de milhar dá 10000', async () => {
    const input = await mount({ thousandSeparator: '.', allowDecimal: false, inputMode: 'numeric' });
    await paste(input, '10.000');
    await blur(input);
    expect(last).toBe(10000);
  });

  // "1.234,5" o handler não toca: a colagem nativa descarta o ponto.
  it.each([
    ['1.234', 1234],
    ['12.345.678', 12345678],
    ['0.125', 0.125],
    ['1.234,5', 1234.5],
  ])('colar "%s" num campo decimal dá %f', async (text, expected) => {
    const input = await mount();
    await paste(input, text);
    await blur(input);
    expect(Number(last)).toBe(expected);
  });

  it('colar sobre uma seleção troca só o trecho selecionado', async () => {
    const input = await mount({ value: 120 });
    await act(async () => input.focus());
    input.setSelectionRange(1, 3);
    await paste(input, '7.5');
    expect(input.value).toBe('17,5');
    expect(last).toBe(17.5);
  });

  it('colar "abc" não muda o valor', async () => {
    const input = await mount({ value: 12 });
    await paste(input, 'abc');
    expect(input.value).toBe('12');
    expect(last).toBe('');
  });

  it.each([{ disabled: true }, { readOnly: true }])('campo %o não muda ao colar', async (props) => {
    const input = await mount({ ...props, value: 12 });
    await paste(input, '47.5');
    expect(input.value).toBe('12');
    expect(last).toBe('');
  });

  it('campo de inteiro não ganha casas ao colar decimal', async () => {
    const input = await mount({ allowDecimal: false, inputMode: 'numeric' });
    await paste(input, '47.5');
    await blur(input);
    expect(input.value).not.toContain(',');
    expect(Number.isInteger(Number(last))).toBe(true);
  });

  it('`onPaste` do componente vence o do tema', async () => {
    const onPaste = vi.fn((e: { preventDefault(): void }) => e.preventDefault());
    const input = await mount({ onPaste });
    await paste(input, '47.5');
    expect(onPaste).toHaveBeenCalledOnce();
    expect(input.value).toBe('');
  });

  it.each([47.5, '47.5'])('value %o aparece com vírgula', async (value) => {
    expect((await mount({ value })).value).toBe('47,5');
  });

  it('inteiro: teclado numérico e sem casas', async () => {
    const input = await mount({ allowDecimal: false, inputMode: 'numeric' });
    await typeKeys(input, '12');
    expect(last).toBe(12);
    expect(input.getAttribute('inputmode')).toBe('numeric');
  });

  it('controle: sem o tema "47,5" vira 475', async () => {
    const input = await mount({}, false);
    await typeKeys(input, '47,5');
    expect(last).toBe(475);
  });
});
