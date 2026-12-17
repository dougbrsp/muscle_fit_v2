import {
  localStorageColorSchemeManager,
  type MantineColorScheme,
  type MantineColorSchemeManager,
} from '@mantine/core';
import { THEME_COLOR } from '@/theme';

/**
 * Flag da prévia do tema claro (#559). Mesmo padrão de `lib/mobile/flags.ts`.
 * Módulo único: nenhum outro arquivo lê `NEXT_PUBLIC_LIGHT_THEME` nem
 * `musclefit.flag.light-theme`.
 *
 * Precedência (maior primeiro):
 *   1. query `?tema-claro=0|1` (QA), persistida no storage pelo script de boot;
 *   2. override em `localStorage['musclefit.flag.light-theme']` = `on`/`off`;
 *   3. `NEXT_PUBLIC_LIGHT_THEME` (build-time); sem valor reconhecido = DESLIGADA.
 *
 * Com a flag desligada o app fica sempre escuro, mesmo que a preferência salva
 * seja `light`. Sem `'use client'` e sem hooks: o `layout.tsx` (server) usa
 * `lightThemeBootScript`. Todo acesso a storage é protegido.
 */

export const LIGHT_THEME_STORAGE_KEY = 'musclefit.flag.light-theme';
export const LIGHT_THEME_QUERY_PARAM = 'tema-claro';
/** Chave da preferência de esquema (a padrão do Mantine). */
export const COLOR_SCHEME_STORAGE_KEY = 'mantine-color-scheme-value';

export type LightThemeOverride = 'on' | 'off';

const TRUTHY = new Set(['1', 'true', 'on', 'yes']);

export function parseBuildFlag(raw: string | undefined | null): boolean {
  if (raw == null) return false;
  return TRUTHY.has(raw.trim().toLowerCase());
}

export function parseStoredOverride(raw: string | null | undefined): LightThemeOverride | null {
  return raw === 'on' || raw === 'off' ? raw : null;
}

/** `?tema-claro=`; só `0` e `1` valem. */
export function parseQueryOverride(search: string | null | undefined): LightThemeOverride | null {
  if (!search) return null;
  let value: string | null;
  try {
    value = new URLSearchParams(search).get(LIGHT_THEME_QUERY_PARAM);
  } catch {
    return null;
  }
  if (value === '1') return 'on';
  if (value === '0') return 'off';
  return null;
}

export function resolveLightTheme(
  buildFlag: boolean,
  storedOverride: LightThemeOverride | null,
  queryOverride: LightThemeOverride | null,
): boolean {
  const override = queryOverride ?? storedOverride;
  return override ? override === 'on' : buildFlag;
}

function buildFlag(): boolean {
  // Literal para o Next substituir em build-time.
  return parseBuildFlag(process.env.NEXT_PUBLIC_LIGHT_THEME);
}

function readStoredOverride(): LightThemeOverride | null {
  try {
    return parseStoredOverride(window.localStorage.getItem(LIGHT_THEME_STORAGE_KEY));
  } catch {
    return null;
  }
}

/** Flag efetiva (leitura pura). No servidor usa só o valor de build. */
export function isLightThemeEnabled(): boolean {
  if (typeof window === 'undefined') return buildFlag();
  let query: LightThemeOverride | null = null;
  try {
    query = parseQueryOverride(window.location.search);
  } catch {
    query = null;
  }
  return resolveLightTheme(buildFlag(), readStoredOverride(), query);
}

/** Atualiza `<meta name="theme-color">` para o esquema efetivo. */
export function syncThemeColor(scheme: MantineColorScheme): void {
  if (typeof document === 'undefined') return;
  const color = scheme === 'light' ? THEME_COLOR.light : THEME_COLOR.dark;
  document.querySelectorAll('meta[name="theme-color"]').forEach((m) => m.setAttribute('content', color));
}

/**
 * Manager do Mantine sobre o `localStorageColorSchemeManager`: com a flag
 * desligada `get` devolve sempre `dark` e eventos de outra aba são ignorados.
 * A preferência salva é preservada para quando a flag voltar.
 */
export function lightThemeColorSchemeManager(
  isEnabled: () => boolean = isLightThemeEnabled,
): MantineColorSchemeManager {
  const inner = localStorageColorSchemeManager({ key: COLOR_SCHEME_STORAGE_KEY });
  const effective = (value: MantineColorScheme): MantineColorScheme => {
    const scheme = isEnabled() ? value : 'dark';
    syncThemeColor(scheme);
    return scheme;
  };
  return {
    get: (defaultValue) => effective(inner.get(defaultValue)),
    set: (value) => {
      inner.set(value);
      syncThemeColor(isEnabled() ? value : 'dark');
    },
    subscribe: (onUpdate) => inner.subscribe((value) => {
      if (isEnabled()) onUpdate(value);
    }),
    unsubscribe: inner.unsubscribe,
    clear: inner.clear,
  };
}

/**
 * Script inline do `<head>`, depois do `ColorSchemeScript`: persiste o
 * `?tema-claro=` e, com a flag desligada, força `dark` antes da primeira
 * pintura (sem piscar no export estático). `buildRaw` = valor de
 * `NEXT_PUBLIC_LIGHT_THEME` no build.
 */
export function lightThemeBootScript(buildRaw: string | undefined = process.env.NEXT_PUBLIC_LIGHT_THEME): string {
  const k = JSON.stringify(LIGHT_THEME_STORAGE_KEY);
  const q = JSON.stringify(LIGHT_THEME_QUERY_PARAM);
  return `(function(){try{var on=${parseBuildFlag(buildRaw)},s=null;` +
    `try{s=localStorage.getItem(${k})}catch(e){}` +
    `var q=null;try{q=new URLSearchParams(location.search).get(${q})}catch(e){}` +
    `if(q==='1'||q==='0'){s=q==='1'?'on':'off';try{localStorage.setItem(${k},s)}catch(e){}}` +
    `if(s==='on')on=true;else if(s==='off')on=false;` +
    `if(!on)document.documentElement.setAttribute('data-mantine-color-scheme','dark')}catch(e){}})();`;
}
