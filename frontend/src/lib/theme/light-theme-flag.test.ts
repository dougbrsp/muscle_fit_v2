import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  COLOR_SCHEME_STORAGE_KEY,
  LIGHT_THEME_STORAGE_KEY,
  isLightThemeEnabled,
  lightThemeBootScript,
  lightThemeColorSchemeManager,
  parseBuildFlag,
  parseQueryOverride,
  parseStoredOverride,
  resolveLightTheme,
} from './light-theme-flag';

function fakeStorage(initial: Record<string, string>, throwing = false) {
  const store = new Map(Object.entries(initial));
  const guard = () => {
    if (throwing) throw new Error('blocked');
  };
  return {
    store,
    api: {
      getItem: (k: string) => (guard(), store.get(k) ?? null),
      setItem: (k: string, v: string) => (guard(), void store.set(k, v)),
      removeItem: (k: string) => (guard(), void store.delete(k)),
    },
  };
}

function fakeWindow(opts: { search?: string; stored?: Record<string, string>; throwing?: boolean }) {
  const { store, api } = fakeStorage(opts.stored ?? {}, opts.throwing);
  vi.stubGlobal('window', {
    location: { search: opts.search ?? '' },
    localStorage: api,
    addEventListener: () => {},
    removeEventListener: () => {},
  });
  return store;
}

/** Roda o script de boot com storage/URL sintéticos e devolve o atributo gravado. */
function runBoot(opts: { build?: string; search?: string; stored?: Record<string, string>; throwing?: boolean }) {
  const { store, api } = fakeStorage(opts.stored ?? {}, opts.throwing);
  let attr: string | null = 'light'; // o que o ColorSchemeScript teria posto
  const document = { documentElement: { setAttribute: (_: string, v: string) => (attr = v) } };
  new Function('localStorage', 'location', 'document', lightThemeBootScript(opts.build))(
    api,
    { search: opts.search ?? '' },
    document,
  );
  return { attr, store };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe('parse*', () => {
  it('build: desconhecido = desligada', () => {
    expect(parseBuildFlag(undefined)).toBe(false);
    expect(parseBuildFlag('talvez')).toBe(false);
    expect(parseBuildFlag(' 1 ')).toBe(true);
  });
  it('storage: só on/off; query: só 0/1', () => {
    expect(parseStoredOverride('on')).toBe('on');
    expect(parseStoredOverride('1')).toBeNull();
    expect(parseQueryOverride('?tema-claro=1')).toBe('on');
    expect(parseQueryOverride('?x=y&tema-claro=0')).toBe('off');
    expect(parseQueryOverride('?tema-claro=2')).toBeNull();
    expect(parseQueryOverride('')).toBeNull();
  });
});

describe('precedência: query > storage > build', () => {
  it('pura', () => {
    expect(resolveLightTheme(false, null, null)).toBe(false);
    expect(resolveLightTheme(true, null, null)).toBe(true);
    expect(resolveLightTheme(true, 'off', null)).toBe(false);
    expect(resolveLightTheme(false, 'on', null)).toBe(true);
    expect(resolveLightTheme(false, 'off', 'on')).toBe(true);
    expect(resolveLightTheme(true, 'on', 'off')).toBe(false);
  });
  it('isLightThemeEnabled lê env, storage e query', () => {
    vi.stubEnv('NEXT_PUBLIC_LIGHT_THEME', '1');
    fakeWindow({});
    expect(isLightThemeEnabled()).toBe(true);
    fakeWindow({ stored: { [LIGHT_THEME_STORAGE_KEY]: 'off' } });
    expect(isLightThemeEnabled()).toBe(false);
    fakeWindow({ search: '?tema-claro=1', stored: { [LIGHT_THEME_STORAGE_KEY]: 'off' } });
    expect(isLightThemeEnabled()).toBe(true);
  });
  it('storage bloqueado não quebra: cai no build', () => {
    vi.stubEnv('NEXT_PUBLIC_LIGHT_THEME', '');
    fakeWindow({ throwing: true });
    expect(isLightThemeEnabled()).toBe(false);
  });
});

describe('manager de esquema', () => {
  it('flag desligada: sempre dark, mesmo com light salvo; set preserva a preferência', () => {
    const store = fakeWindow({ stored: { [COLOR_SCHEME_STORAGE_KEY]: 'light' } });
    const manager = lightThemeColorSchemeManager(() => false);
    expect(manager.get('dark')).toBe('dark');
    manager.set('light');
    expect(store.get(COLOR_SCHEME_STORAGE_KEY)).toBe('light');
  });
  it('flag ligada: usa a preferência salva; sem ela, o padrão', () => {
    fakeWindow({ stored: { [COLOR_SCHEME_STORAGE_KEY]: 'light' } });
    expect(lightThemeColorSchemeManager(() => true).get('dark')).toBe('light');
    fakeWindow({});
    expect(lightThemeColorSchemeManager(() => true).get('dark')).toBe('dark');
  });
});

describe('script de boot (antes da primeira pintura)', () => {
  it('flag desligada força dark', () => {
    expect(runBoot({}).attr).toBe('dark');
  });
  it('build ligado mantém o esquema salvo', () => {
    expect(runBoot({ build: '1' }).attr).toBe('light');
  });
  it('query liga e é persistida', () => {
    const { attr, store } = runBoot({ search: '?tema-claro=1' });
    expect(attr).toBe('light');
    expect(store.get(LIGHT_THEME_STORAGE_KEY)).toBe('on');
  });
  it('query 0 vence build ligado e storage on', () => {
    const { attr, store } = runBoot({ build: '1', search: '?tema-claro=0', stored: { [LIGHT_THEME_STORAGE_KEY]: 'on' } });
    expect(attr).toBe('dark');
    expect(store.get(LIGHT_THEME_STORAGE_KEY)).toBe('off');
  });
  it('storage bloqueado: segue o build sem lançar', () => {
    expect(runBoot({ throwing: true }).attr).toBe('dark');
    expect(runBoot({ build: '1', throwing: true }).attr).toBe('light');
  });
});
