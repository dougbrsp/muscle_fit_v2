import {
  localStorageColorSchemeManager,
  type MantineColorScheme,
  type MantineColorSchemeManager,
} from '@mantine/core';
import { THEME_COLOR } from '@/theme';

/**
 * Esquema de cor (#559): claro por padrão; vale a preferência salva no
 * aparelho (`light`/`dark`; `auto` segue o sistema, como no Mantine).
 */

/** Chave da preferência de esquema (a padrão do Mantine). */
export const COLOR_SCHEME_STORAGE_KEY = 'mantine-color-scheme-value';

function resolveScheme(scheme: MantineColorScheme): 'light' | 'dark' {
  if (scheme !== 'auto') return scheme;
  try {
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  } catch {
    return 'light';
  }
}

/** Atualiza `<meta name="theme-color">` para o esquema efetivo. */
export function syncThemeColor(scheme: MantineColorScheme): void {
  if (typeof document === 'undefined') return;
  const color = THEME_COLOR[resolveScheme(scheme)];
  document.querySelectorAll('meta[name="theme-color"]').forEach((m) => m.setAttribute('content', color));
}

/** `localStorageColorSchemeManager` que também sincroniza o `theme-color`. */
export function themeColorSchemeManager(): MantineColorSchemeManager {
  const inner = localStorageColorSchemeManager({ key: COLOR_SCHEME_STORAGE_KEY });
  let mql: MediaQueryList | undefined;
  const onSystem = () => syncThemeColor(inner.get('light'));
  return {
    ...inner,
    get: (defaultValue) => {
      const scheme = inner.get(defaultValue);
      syncThemeColor(scheme);
      return scheme;
    },
    // Mudança vinda de outra aba também atualiza o theme-color.
    subscribe: (onUpdate) => {
      inner.subscribe((scheme) => {
        syncThemeColor(scheme);
        onUpdate(scheme);
      });
      // Com `auto`, a troca de tema do sistema com o app aberto muda a meta.
      mql?.removeEventListener('change', onSystem);
      try {
        mql = window.matchMedia('(prefers-color-scheme: dark)');
        mql.addEventListener('change', onSystem);
      } catch {
        mql = undefined;
      }
    },
    unsubscribe: () => {
      inner.unsubscribe();
      mql?.removeEventListener('change', onSystem);
      mql = undefined;
    },
    set: (value) => {
      inner.set(value);
      syncThemeColor(value);
    },
  };
}
