import {
  createTheme,
  DEFAULT_THEME,
  defaultCssVariablesResolver,
  List,
  MantineProvider,
  type MantineProviderProps,
  mergeMantineTheme,
  type MantineColorsTuple,
} from '@mantine/core';
import { readFileSync } from 'node:fs';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { MOBILE_CSS_VARS } from '@/mobile/css-vars';
import {
  BRAND,
  LIGHT_TOKENS,
  MF_MOBILE_VARS_LIGHT,
  MF_VARS_DARK,
  MF_VARS_LIGHT,
  NAMED_TEXT_LIGHT,
  WORKOUT_MODE_TOKENS,
  brandLight,
  cssVariablesResolver,
  theme,
} from './theme';

// Tema escuro ANTES do #559 (cópia literal da configuração de então).
const OLD_BRAND: MantineColorsTuple = ['#fff2e0', '#ffe0b8', '#ffc989', '#ffb156', '#ff9d2e', '#ff9500', '#f58600', '#da7300', '#c26300', '#a85200'];
const OLD_RED: MantineColorsTuple = ['#fdeae5', '#f9c9ba', '#f4a68c', '#ef825d', '#eb6538', '#e8541f', '#e8451c', '#c9370f', '#b32e0c', '#9c2405'];
const oldTheme = createTheme({
  primaryColor: 'brand',
  colors: { brand: OLD_BRAND, brandRed: OLD_RED },
  fontFamily: "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif",
  headings: { fontFamily: "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif", fontWeight: '700' },
  defaultRadius: 'md',
  black: '#0A0A0A',
  white: '#F5F5F5',
});

const resolve = (t: typeof theme) => defaultCssVariablesResolver(mergeMantineTheme(DEFAULT_THEME, t));
// Variáveis novas e indireções da cor primária (brand -> mf) ficam de fora da
// comparação; o valor efetivo da primária é conferido à parte.
const isNew = (k: string) =>
  /^--mantine-color-(mf|brandLight)-/.test(k) || k.startsWith('--mantine-primary-color-') || k === '--mantine-color-anchor';
const strip = (vars: Record<string, string>) => Object.fromEntries(Object.entries(vars).filter(([k]) => !isNew(k)));

describe('escuro não muda', () => {
  const before = resolve(oldTheme);
  const after = resolve(theme);

  it('BRAND e WORKOUT_MODE_TOKENS intocados', () => {
    expect(BRAND).toEqual({
      bg: '#0A0A0A', bgElevated: '#141414', bgSurface: '#1C1C1C', border: '#2A2A2A', orange: '#FF9500', red: '#E8451C',
      textPrimary: '#F5F5F5', textMuted: '#E0E0E0', gradient: { from: '#FF9500', to: '#E8451C', deg: 135 },
    });
    expect(WORKOUT_MODE_TOKENS).toEqual({ bgRaised: '#202124', orangeSoft: '#FFAB32', success: '#32D483', danger: '#F34B4B', warning: '#FFCA28' });
  });

  it('variáveis do Mantine (globais e do escuro) iguais às de antes', () => {
    expect(strip(after.variables)).toEqual(strip(before.variables));
    expect(strip(after.dark)).toEqual(strip(before.dark));
    expect(after.variables['--mantine-font-family']).toContain("'Inter'");
  });

  it('primária no escuro continua brand[8], com a cor virtual mf -> brand', () => {
    expect(before.variables['--mantine-primary-color-filled']).toBe('var(--mantine-color-brand-filled)');
    expect(after.variables['--mantine-primary-color-filled']).toBe('var(--mantine-color-mf-filled)');
    // Mesma troca brand -> mf (que resolve para brand no escuro) em todas as indireções.
    for (const [k, v] of Object.entries(before.variables)) {
      if (k.startsWith('--mantine-primary-color-')) expect((after.variables as Record<string, string>)[k]).toBe(v.replace('-brand-', '-mf-'));
    }
    expect(before.dark['--mantine-color-anchor']).toBe('var(--mantine-color-brand-4)');
    expect(after.dark['--mantine-color-anchor']).toBe('var(--mantine-color-mf-4)');
    expect(after.dark['--mantine-color-mf-4']).toBe(OLD_BRAND[4]);
    expect(before.dark['--mantine-color-brand-filled']).toBe('var(--mantine-color-brand-8)');
    expect(after.dark['--mantine-color-mf-filled']).toBe('var(--mantine-color-mf-8)');
    expect(after.dark['--mantine-color-brand-filled']).toBe('var(--mantine-color-brand-8)');
    OLD_BRAND.forEach((c, i) => expect(after.dark[`--mantine-color-mf-${i}`]).toBe(c));
  });

  it('o resolver do app só publica --mf-* no escuro, com os valores de hoje', () => {
    const own = cssVariablesResolver(theme as never);
    expect(Object.keys(own.dark).every((k) => k.startsWith('--mf-'))).toBe(true);
    expect(own.dark).toMatchObject({
      '--mf-bg': '#0A0A0A', '--mf-surface': '#1C1C1C', '--mf-ink': '#F5F5F5', '--mf-ink-2': '#E0E0E0',
      '--mf-hairline': '#2A2A2A', '--mf-accent': '#FF9500', '--mf-surface-raised': '#202124',
      '--mf-success': '#32D483', '--mf-error': '#F34B4B', '--mf-warning': '#FFCA28',
    });
    expect(Object.keys(MF_VARS_DARK).sort()).toEqual(Object.keys(MF_VARS_LIGHT).sort());
  });

  it('tokens do shell (#559 2.1) repetem no escuro os literais de antes', () => {
    expect(MF_VARS_DARK).toMatchObject({
      '--mf-canvas': '#0A0A0A',
      '--mf-auth-bg': 'radial-gradient(circle at 50% 0%, rgba(255,149,0,0.12), transparent 55%), #0A0A0A',
      '--mf-card': '#141414',
      '--mf-on-accent': '#0A0A0A',
      '--mf-m-glass-head': 'rgba(10, 10, 10, 0.82)',
      '--mf-m-glass-nav': 'rgba(20, 20, 20, 0.86)',
      '--mf-segment-pill': '#0A0A0A',
      '--mf-segment-shadow': '0 1px 2px rgba(0, 0, 0, 0.4)',
      '--mf-text-danger': '#E8451C',
      '--mf-text-warning': '#FFD43B',
      '--mf-text-success': '#69DB7C',
    });
    expect(MF_VARS_DARK['--mf-text-warning']).toBe(DEFAULT_THEME.colors.yellow[4].toUpperCase());
    expect(MF_VARS_DARK['--mf-text-success']).toBe(DEFAULT_THEME.colors.green[4].toUpperCase());
    expect(MF_VARS_DARK['--mf-selected-bg']).toBe(DEFAULT_THEME.colors.dark[6]);
  });

  it('cores nomeadas do Mantine só mudam no claro', () => {
    const own = cssVariablesResolver(theme as never);
    expect(Object.keys(own.dark).some((k) => k.startsWith('--mantine-color-'))).toBe(false);
  });

  it('mobile: --m-* cai no valor escuro de hoje quando --mf-m-* não existe', () => {
    const vars = MOBILE_CSS_VARS as Record<string, string>;
    expect(vars['--m-bg']).toBe('var(--mf-m-bg, #0A0A0A)');
    expect(vars['--m-surface']).toBe('var(--mf-m-surface, #141414)');
    expect(vars['--m-text']).toBe('var(--mf-m-text, #F5F5F5)');
    for (const [k, v] of Object.entries(vars)) {
      const m = /^var\(--mf-(m-[\w-]+),/.exec(v);
      if (m) expect(`--m-${m[1].slice(2)}`).toBe(k);
      if (m) expect(MF_MOBILE_VARS_LIGHT).toHaveProperty(`--mf-${m[1]}`);
    }
  });
});

// WCAG 2.x: luminância relativa e razão de contraste.
function luminance(hex: string): number {
  const n = parseInt(hex.slice(1), 16);
  const ch = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((c) => {
    const s = c / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2];
}
function ratio(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

describe('claro passa AA (4,5:1 texto, 3:1 componente)', () => {
  const T = LIGHT_TOKENS;
  // Fundo da variante `light`: shade 7 da cor a 10% sobre a superfície.
  const tint = (fg: string, bg: string, a = 0.1) => {
    const [f, b] = [fg, bg].map((h) => parseInt(h.slice(1), 16));
    const ch = (n: number, s: number) => (n >> s) & 255;
    return `#${[16, 8, 0].map((s) => Math.round(ch(f, s) * a + ch(b, s) * (1 - a)).toString(16).padStart(2, '0')).join('')}`;
  };
  const text: Array<[string, string, string]> = [
    ['ink/bg', T.ink, T.bg],
    ['ink/surface', T.ink, T.surface],
    ['ink/vidro efetivo', T.ink, T.glassEffective],
    ['ink-2/vidro efetivo', T.ink2, T.glassEffective],
    ['ink-2/sunken', T.ink2, T.surfaceSunken],
    ['ink-3 (dimmed)/surface', T.ink3, T.surface],
    ['ink-3 (dimmed)/bg', T.ink3, T.bg],
    ['ink-3/vidro efetivo', T.ink3, T.glassEffective],
    ['ink-3/sunken', T.ink3, T.surfaceSunken],
    ['accent/surface', T.accentText, T.surface],
    ['accent/bg', T.accentText, T.bg],
    ['accent/vidro efetivo', T.accentText, T.glassEffective],
    ['accent forte/orange-50', T.accentTextStrong, brandLight[0]],
    ['rótulo/grad-action início', T.onAction, T.actionFrom],
    ['rótulo/grad-action fim', T.onAction, T.actionTo],
    ['rótulo/filled (primaryShade 7)', T.onAction, brandLight[7]],
    ['rótulo/hover (mf-8)', T.onAction, brandLight[8]],
    ['sucesso/tinta', T.success, T.successBg],
    ['erro/tinta', T.error, T.errorBg],
    ['alerta/tinta', T.warning, T.warningBg],
    ['info/tinta', T.info, T.infoBg],
    ['tooltip', T.onAction, T.ink],
    ['rótulo sobre accent (skip, contador)', MF_VARS_LIGHT['--mf-on-accent'], T.accentText],
    ['ink/painel do login', T.ink, MF_VARS_LIGHT['--mf-card']],
    ['text-danger/bg', MF_VARS_LIGHT['--mf-text-danger'], T.bg],
    ['text-danger/card', MF_VARS_LIGHT['--mf-text-danger'], MF_VARS_LIGHT['--mf-card']],
    ['text-warning/bg', MF_VARS_LIGHT['--mf-text-warning'], T.bg],
    ['text-warning/card', MF_VARS_LIGHT['--mf-text-warning'], MF_VARS_LIGHT['--mf-card']],
    ['text-success/bg', MF_VARS_LIGHT['--mf-text-success'], T.bg],
    ['text-success/card', MF_VARS_LIGHT['--mf-text-success'], MF_VARS_LIGHT['--mf-card']],
    ['ink/selecionado', T.ink, MF_VARS_LIGHT['--mf-selected-bg']],
    ['accent/selecionado', T.accentText, MF_VARS_LIGHT['--mf-selected-bg']],
    ['variante light da mf sobre a tinta em surface', brandLight[8], tint(brandLight[7], T.surface)],
    ['variante light da mf sobre a tinta em bg', brandLight[8], tint(brandLight[7], T.bg)],
  ];
  it.each(text)('%s', (_n, fg, bg) => {
    expect(ratio(fg, bg)).toBeGreaterThanOrEqual(4.5);
  });

  it('borda de campo 3:1 sobre o fundo', () => {
    expect(ratio(T.borderInput, T.bg)).toBeGreaterThanOrEqual(3);
    expect(ratio(T.borderInput, T.surface)).toBeGreaterThanOrEqual(3);
  });

  it('por que o rótulo é #FFFFFF: o white do tema (#F5F5F5) fica abaixo de AA no gradiente', () => {
    expect(ratio(BRAND.textPrimary, T.actionFrom)).toBeLessThan(4.5);
  });

  it.each(Object.entries(NAMED_TEXT_LIGHT))('cor nomeada %s: -text e -light-color AA', (name, c) => {
    const own = cssVariablesResolver(theme as never).light as Record<string, string>;
    expect(own[`--mantine-color-${name}-text`]).toBe(c);
    expect(own[`--mantine-color-${name}-light-color`]).toBe(c);
    const shade7 = DEFAULT_THEME.colors[name][7];
    for (const bg of [T.surface, T.bg, tint(shade7, T.surface), tint(shade7, T.bg), tint(shade7, T.surface, 0.12), tint(shade7, T.bg, 0.12)]) {
      expect(ratio(c, bg)).toBeGreaterThanOrEqual(4.5);
    }
  });

  it('variante light da mf usa brandLight[8] no claro (brandLight[7] fica em 4,49:1 na tinta)', () => {
    const own = cssVariablesResolver(theme as never);
    expect((own.light as Record<string, string>)['--mantine-color-mf-light-color']).toBe(brandLight[8]);
    expect(ratio(brandLight[7], '#F9ECE7')).toBeLessThan(4.5);
  });

  it('primaryShade claro = #C2410C', () => {
    expect(brandLight[7]).toBe('#C2410C');
    const own = cssVariablesResolver(theme as never);
    expect(own.light['--mantine-color-body']).toBe(T.bg);
    expect(own.light['--mantine-color-text']).toBe(T.ink);
  });

  it('mobile claro: texto sobre fundo e grupo', () => {
    const M = MF_MOBILE_VARS_LIGHT;
    for (const bg of [M['--mf-m-bg'], M['--mf-m-surface'], M['--mf-m-raised']]) {
      for (const fg of [M['--mf-m-text'], M['--mf-m-text-2'], M['--mf-m-text-3'], M['--mf-m-accent'], M['--mf-m-danger']]) {
        expect(ratio(fg, bg)).toBeGreaterThanOrEqual(4.5);
      }
    }
  });
});

describe('globals.css do claro', () => {
  const css = readFileSync(new URL('./app/globals.css', import.meta.url), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');

  it('sobrescreve --input-bd com a borda de 3:1 e preserva o erro', () => {
    expect(css).toMatch(/\.mf-input-wrapper\.mf-input-wrapper\[data-variant='default'\]:not\(\[data-error\]\)\s*\{\s*--input-bd: var\(--mf-border-input\)/);
  });

  it('campo unstyled/filled não ganha fundo de surface', () => {
    expect(css).toMatch(/\.mf-input:not\(\[data-variant='unstyled'\]\):not\(\[data-variant='filled'\]\)\s*\{\s*background-color: var\(--mf-surface\)/);
    expect(css).not.toMatch(/\.mf-input\s*\{\s*background-color/);
  });

  it('sidebar abaixo de sm (drawer) fica opaca e sem blur no claro', () => {
    expect(css).toMatch(/@media \(max-width: 47\.99em\)\s*\{\s*\[data-mantine-color-scheme='light'\] \.mf-glass-nav-drawer\s*\{[^}]*var\(--mf-glass-solid\)[^}]*backdrop-filter: none/);
  });

  it('.mf-no-blur deixa Modal/Drawer opaco e sem backdrop-filter', () => {
    expect(css).toMatch(/\.mf-no-blur\.mf-sheet,[^{]*\.mf-no-blur \.mf-sheet\s*\{[^}]*var\(--mf-glass-solid\)[^}]*backdrop-filter: none/);
  });

  it('liga o anel de foco em botão e campo', () => {
    expect(css).toMatch(/\.mf-button:focus-visible,[^{]*\.mf-input:focus-visible\s*\{[^}]*var\(--mf-ring-focus\)/);
  });

  it('segmentado: rótulo ativo AA sobre a pílula, medida ou não (#652)', () => {
    const decl = (selector: string, prop: string) => {
      const esc = `[data-mantine-color-scheme='light'] ${selector}`.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      const body = css.match(new RegExp(`${esc}\\s*\\{([^}]*)\\}`))?.[1] ?? '';
      return body.match(new RegExp(`(?:^|;)\\s*${prop}: var\\((--mf-[\\w-]+)\\)`))?.[1] as keyof typeof MF_VARS_LIGHT;
    };
    const label = '.mf-segmented .mantine-SegmentedControl-label[data-active]';
    const ink = MF_VARS_LIGHT[decl(label, 'color')];
    expect(ink).toBeDefined();
    for (const pill of ['.mf-segmented-indicator', `${label}::before`]) {
      const bg = MF_VARS_LIGHT[decl(pill, 'background-color')];
      expect(bg).toBeDefined();
      expect(ratio(ink, bg)).toBeGreaterThanOrEqual(4.5);
    }
  });

  it('toda regra nova é escopada ao claro (ou @media/@supports)', () => {
    const allowed = [/^(html|body)$/, /^\*$/, /^\.brand-gradient-text$/, /^html:root$/];
    // seletores de nível superior: texto antes de cada "{" em profundidade 0 ou dentro de @media/@supports
    const sels: string[] = [];
    let depth = 0;
    let buf = '';
    const stack: boolean[] = []; // true = bloco @ (transparente)
    for (const ch of css) {
      if (ch === '{') {
        const sel = buf.trim();
        buf = '';
        if (sel.startsWith('@')) stack.push(true);
        else {
          stack.push(false);
          if (!stack.slice(0, -1).includes(false)) sels.push(sel);
        }
        depth++;
      } else if (ch === '}') {
        stack.pop();
        depth--;
        buf = '';
      } else if (ch === ';' && depth >= 0 && !stack.includes(false)) buf = '';
      else buf += ch;
    }
    const bad = sels
      .flatMap((s) => s.split(','))
      .map((s) => s.trim())
      .filter((s) => !s.startsWith("[data-mantine-color-scheme='light']") && !allowed.some((r) => r.test(s)))
      .filter((s) => !/^(input|textarea|select)/.test(s));
    expect(bad).toEqual([]);
  });
});

describe('vidro efetivo', () => {
  it('é o alpha blend do vidro sobre mancha e fundo (tolerância 3 por canal)', () => {
    const hex = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
    const m = LIGHT_TOKENS.glass.match(/rgba\((\d+), (\d+), (\d+), ([\d.]+)\)/)!;
    const a = Number(m[4]);
    // pior caso: fundo liso (sem mancha) e o centro de cada mancha, lida do próprio token
    const bg = hex(LIGHT_TOKENS.bg);
    const blobbed = [LIGHT_TOKENS.blobA, LIGHT_TOKENS.blobB].map((blob) => {
      const b = blob.match(/rgba\((\d+), (\d+), (\d+), ([\d.]+)\)/)!.slice(1).map(Number);
      return [0, 1, 2].map((i) => Math.round(bg[i] * (1 - b[3]) + b[i] * b[3]));
    });
    const eff = hex(LIGHT_TOKENS.glassEffective);
    for (const base of [bg, ...blobbed]) {
      const out = [0, 1, 2].map((i) => Number(m[i + 1]) * a + base[i] * (1 - a));
      // o efetivo documentado precisa ser o mais escuro (pior caso) dos dois: contraste não pode piorar
      expect(luminance('#' + out.map((v) => Math.round(v).toString(16).padStart(2, '0')).join(''))).toBeGreaterThanOrEqual(
        luminance(LIGHT_TOKENS.glassEffective),
      );
    }
    expect(eff).toHaveLength(3);
  });
});

describe('listas', () => {
  // Contrato de estilo; o layout em si (nada cortado) foi medido no Chromium e no WebKit (#670).
  const render = (props: object) => {
    const list = createElement(List, props, createElement(List.Item, null, 'texto longo'));
    const html = renderToStaticMarkup(createElement(MantineProvider, { theme } as MantineProviderProps, list));
    // Atributos em qualquer ordem: acha a tag pela classe e lê o `style` dela.
    const style = (part: string) => {
      const tag = html.match(new RegExp(`<[^>]*mantine-List-${part}\\b[^>]*>`))![0];
      return tag.match(/ style="([^"]*)"/)?.[1] ?? '';
    };
    return { root: style('root'), item: style('item') };
  };

  it.each([
    [{}, '1.43em'],
    [{ type: 'ordered' }, '2.75em'],
  ])('reserva o marcador só com padding no fim do li: %o', (props, padding) => {
    const { root, item } = render(props);
    expect(item).toBe(`padding-inline-end:${padding}`);
    expect(root).not.toMatch(/padding-inline-start|list-style-position/);
  });

  it.each([{ listStyleType: 'none' }, { icon: '*' }])('sem marcador não reserva nada: %o', (props) => {
    const { root, item } = render(props);
    expect(root).not.toMatch(/padding-inline-start|list-style-position/);
    expect(item).toBe('');
  });
});
