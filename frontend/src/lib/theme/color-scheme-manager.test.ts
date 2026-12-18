import { afterEach, describe, expect, it, vi } from 'vitest';
import { THEME_COLOR } from '@/theme';
import { COLOR_SCHEME_STORAGE_KEY, syncThemeColor, themeColorSchemeManager } from './color-scheme-manager';

function fakeWindow(stored: Record<string, string>, systemDark = false) {
  const store = new Map(Object.entries(stored));
  vi.stubGlobal('window', {
    localStorage: {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => void store.set(k, v),
      removeItem: (k: string) => void store.delete(k),
    },
    matchMedia: () => ({ matches: systemDark, addEventListener: () => {}, removeEventListener: () => {} }),
    addEventListener: () => {},
    removeEventListener: () => {},
  });
  return store;
}

function fakeMeta() {
  const meta = { content: '', setAttribute: (_: string, v: string) => (meta.content = v) };
  vi.stubGlobal('document', { querySelectorAll: () => [meta] });
  return meta;
}

afterEach(() => vi.unstubAllGlobals());

describe('manager de esquema', () => {
  it('sem preferência salva: claro (o padrão)', () => {
    fakeWindow({});
    const meta = fakeMeta();
    expect(themeColorSchemeManager().get('light')).toBe('light');
    expect(meta.content).toBe(THEME_COLOR.light);
  });
  it('preferência salva vence o padrão', () => {
    fakeWindow({ [COLOR_SCHEME_STORAGE_KEY]: 'dark' });
    const meta = fakeMeta();
    expect(themeColorSchemeManager().get('light')).toBe('dark');
    expect(meta.content).toBe(THEME_COLOR.dark);
    fakeWindow({ [COLOR_SCHEME_STORAGE_KEY]: 'light' });
    expect(themeColorSchemeManager().get('light')).toBe('light');
  });
  it('set grava a preferência e troca o theme-color', () => {
    const store = fakeWindow({});
    const meta = fakeMeta();
    themeColorSchemeManager().set('dark');
    expect(store.get(COLOR_SCHEME_STORAGE_KEY)).toBe('dark');
    expect(meta.content).toBe(THEME_COLOR.dark);
  });
});

describe('subscribe', () => {
  it('mudança de outra aba sincroniza o theme-color e repassa ao Mantine', () => {
    let handler: (e: unknown) => void = () => {};
    fakeWindow({});
    const w = (globalThis as unknown as { window: Record<string, unknown> }).window;
    w.addEventListener = (_: string, h: (e: unknown) => void) => (handler = h);
    const meta = fakeMeta();
    const onUpdate = vi.fn();
    themeColorSchemeManager().subscribe(onUpdate);
    handler({ storageArea: w.localStorage, key: COLOR_SCHEME_STORAGE_KEY, newValue: 'dark' });
    expect(meta.content).toBe(THEME_COLOR.dark);
    expect(onUpdate).toHaveBeenCalledWith('dark');
  });
});

describe('subscribe com auto', () => {
  it('troca do tema do sistema atualiza o theme-color e o cleanup remove o listener', () => {
    let onChange: () => void = () => {};
    const remove = vi.fn();
    fakeWindow({ [COLOR_SCHEME_STORAGE_KEY]: 'auto' });
    const w = (globalThis as unknown as { window: Record<string, unknown> }).window;
    let dark = false;
    w.matchMedia = () => ({
      get matches() {
        return dark;
      },
      addEventListener: (_: string, h: () => void) => (onChange = h),
      removeEventListener: remove,
    });
    const meta = fakeMeta();
    const manager = themeColorSchemeManager();
    manager.subscribe(() => {});
    dark = true;
    onChange();
    expect(meta.content).toBe(THEME_COLOR.dark);
    manager.unsubscribe();
    expect(remove).toHaveBeenCalled();
  });
});

describe('syncThemeColor', () => {
  it('auto segue o sistema', () => {
    const meta = fakeMeta();
    fakeWindow({}, true);
    syncThemeColor('auto');
    expect(meta.content).toBe(THEME_COLOR.dark);
    fakeWindow({}, false);
    syncThemeColor('auto');
    expect(meta.content).toBe(THEME_COLOR.light);
  });
});
