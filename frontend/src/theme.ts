import {
  createTheme,
  virtualColor,
  type CSSVariablesResolver,
  type ListProps,
  type MantineColorsTuple,
} from '@mantine/core';
import type { ClipboardEvent } from 'react';

// Tokens de marca — ver docs/brand/brand-guide.md.
// Fundo escuro (~#0A0A0A), acento em gradiente laranja -> vermelho-alaranjado
// (#FF9500 -> #E8451C), branco para contraste. O tema claro é o padrão (ADR
// 0080, #559); o escuro segue suportado como opção do usuário e usa estes
// tokens de marca.

// #760: o react-number-format só troca o ponto digitado; "47.5" colado de uma vez viraria 475.
function colarDecimalComPonto(e: ClipboardEvent<HTMLInputElement>) {
  const input = e.currentTarget;
  const texto = e.clipboardData.getData('text');
  if (input.disabled || input.readOnly || !/^\s*-?\d*\.\d+\s*$/.test(texto)) return;
  // "10.000" é milhar pt-BR: a colagem nativa tira os pontos.
  if (/^\s*-?[1-9]\d{0,2}(\.\d{3})+\s*$/.test(texto)) return;
  e.preventDefault();
  input.setRangeText(texto.replace('.', ','), input.selectionStart ?? 0, input.selectionEnd ?? input.value.length, 'end');
  input.dispatchEvent(new Event('input', { bubbles: true }));
}

export const BRAND = {
  bg: '#0A0A0A',
  bgElevated: '#141414',
  bgSurface: '#1C1C1C',
  border: '#2A2A2A',
  orange: '#FF9500',
  red: '#E8451C',
  textPrimary: '#F5F5F5',
  textMuted: '#E0E0E0',
  gradient: { from: '#FF9500', to: '#E8451C', deg: 135 },
} as const;

// Tokens de UI do novo visual do Modo Treino (PR1/3). NÃO são cores da marca:
// ficam fora de `BRAND` porque `BRAND` é a paleta lida pelo prompt do card
// ilustrado (`api/app/exercise_card_prompt.py`, `BRAND_COLORS`, conferida por
// `test_cores_sao_os_tokens_reais_do_theme_ts`), e cores semânticas de estado
// não entram em prompt de imagem. Superfície ELEVADA (controles e cards em
// evidência, acima de `BRAND.bgSurface`), laranja secundário (destaques,
// estado pré-fatigado) e os semânticos de estado.
// Cor nunca é o único sinal: todo estado leva rótulo e ícone.
export const WORKOUT_MODE_TOKENS = {
  bgRaised: '#202124',
  orangeSoft: '#FFAB32',
  success: '#32D483',
  danger: '#F34B4B',
  warning: '#FFCA28',
} as const;

// Escala de laranja/vermelho para uso como `color="brand"` nos componentes Mantine.
const brandTuple: MantineColorsTuple = [
  '#fff2e0',
  '#ffe0b8',
  '#ffc989',
  '#ffb156',
  '#ff9d2e',
  '#ff9500',
  '#f58600',
  '#da7300',
  '#c26300',
  '#a85200',
];

const redTuple: MantineColorsTuple = [
  '#fdeae5',
  '#f9c9ba',
  '#f4a68c',
  '#ef825d',
  '#eb6538',
  '#e8541f',
  '#e8451c',
  '#c9370f',
  '#b32e0c',
  '#9c2405',
];


// ---------------------------------------------------------------------------
// Tema claro "Porcelana e Brasa" (#559, fase 2.0). Valores da proposta
// `docs/design/559-proposta-visual.md` (seções 2 a 6). O escuro continua sendo
// o padrão: tudo o que é do claro entra por `cssVariablesResolver` (bloco
// `light`) ou por CSS escopado em `[data-mantine-color-scheme='light']`
// (`globals.css`). Raios e sombras NÃO entram no `createTheme` porque valeriam
// para os dois esquemas; no claro eles sobrescrevem `--mantine-radius-*` e
// `--mantine-shadow-*`.
// ---------------------------------------------------------------------------

/** Escala laranja do claro (proposta 2.5, `orange-50` a `orange-900`). */
export const brandLight: MantineColorsTuple = [
  '#FFF4E6',
  '#FFE6C7',
  '#FFD09A',
  '#FFB55E',
  '#FF9F2E',
  '#FF9500',
  '#EE7A0A',
  '#C2410C',
  '#9A3412',
  '#6E260C',
];

export const LIGHT_TOKENS = {
  bg: '#F2F3F5',
  surface: '#FFFFFF',
  surfaceHover: '#F8F9FA',
  surfaceMuted: '#F5F6F8',
  surfaceSunken: '#E9ECEF',
  overlay: 'rgba(17, 24, 39, 0.32)',
  glass: 'rgba(255, 255, 255, 0.45)',
  glassStrong: 'rgba(255, 255, 255, 0.58)',
  glassSolid: '#F8F9FA',
  /** Cor efetiva do vidro no pior caso (sobre a mancha cinza do canto inferior), para contraste. */
  glassEffective: '#EEF0F2',
  blur: 'blur(24px) saturate(150%)',
  blurStrong: 'blur(24px) saturate(160%)',
  borderGlass: 'rgba(255, 255, 255, 0.72)',
  highlightTop: 'inset 0 1px 0 rgba(255, 255, 255, 0.95)',
  hairline: 'rgba(17, 24, 39, 0.08)',
  borderInput: '#828A92',
  ringFocus: '0 0 0 2px #FFFFFF, 0 0 0 4px #C2410C',
  ink: '#1A1D21',
  ink2: '#495057',
  ink3: '#5C636A',
  /** Rótulo sobre a ação primária: #FFFFFF (o `white` do tema, #F5F5F5, dá 4,33:1). */
  onAction: '#FFFFFF',
  accentText: '#C2410C',
  accentTextStrong: '#9A3412',
  actionFrom: '#C84A0B',
  actionTo: '#C2360F',
  gradAction: 'linear-gradient(135deg, #C84A0B 0%, #C2360F 100%)',
  blobA: 'radial-gradient(60% 45% at 12% calc(0% - 5%), rgba(51, 65, 85, 0.07), transparent 70%)',
  blobB: 'radial-gradient(50% 40% at 100% 100%, rgba(51, 65, 85, 0.09), transparent 70%)',
  success: '#167A45',
  successBg: '#E6F4EC',
  error: '#B42318',
  errorBg: '#FDECEA',
  warning: '#8A5A00',
  warningBg: '#FFF3D1',
  info: '#1D5FBF',
  infoBg: '#E8F0FC',
  radius: { xs: '6px', sm: '10px', md: '14px', lg: '20px', xl: '28px' },
  shadow: {
    xs: '0 1px 2px rgba(17, 24, 39, 0.06)',
    sm: '0 1px 2px rgba(17, 24, 39, 0.06)',
    md: '0 1px 2px rgba(17, 24, 39, 0.05), 0 8px 24px -8px rgba(17, 24, 39, 0.14)',
    lg: '0 2px 4px rgba(17, 24, 39, 0.05), 0 24px 48px -16px rgba(17, 24, 39, 0.22)',
    xl: '0 2px 4px rgba(17, 24, 39, 0.05), 0 24px 48px -16px rgba(17, 24, 39, 0.22)',
    glow: '0 8px 20px -6px rgba(232, 69, 28, 0.45)',
  },
} as const;

/** Movimento (proposta 2.11); `globals.css` zera as durações com reduced-motion. */
const MOTION = {
  durFast: '120ms',
  durBase: '200ms',
  durSlow: '320ms',
  easeStandard: 'cubic-bezier(0.2, 0.8, 0.2, 1)',
  easeEmphasized: 'cubic-bezier(0.3, 1.25, 0.5, 1)',
} as const;

const GRAD_BRAND = `linear-gradient(${BRAND.gradient.deg}deg, ${BRAND.gradient.from} 0%, ${BRAND.gradient.to} 100%)`;

/**
 * `--mf-*` por esquema. As chaves são as mesmas nos dois (o tipo obriga). No
 * escuro cada variável aponta para o valor que a UI usa hoje, para que migrar
 * um componente de `BRAND.x` para `var(--mf-x)` não mude nada no escuro.
 */
export const MF_VARS_LIGHT = {
  '--mf-bg': LIGHT_TOKENS.bg,
  '--mf-surface': LIGHT_TOKENS.surface,
  '--mf-surface-hover': LIGHT_TOKENS.surfaceHover,
  '--mf-surface-muted': LIGHT_TOKENS.surfaceMuted,
  '--mf-surface-sunken': LIGHT_TOKENS.surfaceSunken,
  '--mf-surface-raised': LIGHT_TOKENS.surface,
  '--mf-overlay': LIGHT_TOKENS.overlay,
  '--mf-glass': LIGHT_TOKENS.glass,
  '--mf-glass-strong': LIGHT_TOKENS.glassStrong,
  '--mf-glass-solid': LIGHT_TOKENS.glassSolid,
  '--mf-blur': LIGHT_TOKENS.blur,
  '--mf-blur-strong': LIGHT_TOKENS.blurStrong,
  '--mf-border-glass': LIGHT_TOKENS.borderGlass,
  '--mf-highlight-top': LIGHT_TOKENS.highlightTop,
  '--mf-hairline': LIGHT_TOKENS.hairline,
  '--mf-border-input': LIGHT_TOKENS.borderInput,
  '--mf-ring-focus': LIGHT_TOKENS.ringFocus,
  '--mf-shadow-sm': LIGHT_TOKENS.shadow.sm,
  '--mf-shadow-md': LIGHT_TOKENS.shadow.md,
  '--mf-shadow-lg': LIGHT_TOKENS.shadow.lg,
  '--mf-shadow-glow': LIGHT_TOKENS.shadow.glow,
  '--mf-grad-brand': GRAD_BRAND,
  '--mf-grad-action': LIGHT_TOKENS.gradAction,
  '--mf-blob-a': LIGHT_TOKENS.blobA,
  '--mf-blob-b': LIGHT_TOKENS.blobB,
  '--mf-accent': LIGHT_TOKENS.accentText,
  '--mf-on-action': LIGHT_TOKENS.onAction,
  '--mf-ink': LIGHT_TOKENS.ink,
  '--mf-ink-2': LIGHT_TOKENS.ink2,
  '--mf-ink-3': LIGHT_TOKENS.ink3,
  '--mf-success': LIGHT_TOKENS.success,
  '--mf-success-bg': LIGHT_TOKENS.successBg,
  '--mf-error': LIGHT_TOKENS.error,
  '--mf-error-bg': LIGHT_TOKENS.errorBg,
  '--mf-warning': LIGHT_TOKENS.warning,
  '--mf-warning-bg': LIGHT_TOKENS.warningBg,
  '--mf-info': LIGHT_TOKENS.info,
  '--mf-info-bg': LIGHT_TOKENS.infoBg,
  // #559 fase 2.1 (shell). Fundo de página transparente: as manchas do body aparecem.
  '--mf-canvas': 'transparent',
  '--mf-auth-bg': 'transparent',
  '--mf-card': LIGHT_TOKENS.surface,
  '--mf-on-accent': LIGHT_TOKENS.onAction,
  '--mf-m-glass-head': LIGHT_TOKENS.glassStrong,
  '--mf-m-glass-nav': LIGHT_TOKENS.glassStrong,
  '--mf-segment-pill': LIGHT_TOKENS.surface,
  '--mf-segment-shadow': LIGHT_TOKENS.shadow.sm,
  // Tokens combinados entre as frentes da #559 (tokens559-extra).
  '--mf-text-danger': LIGHT_TOKENS.error,
  '--mf-text-warning': LIGHT_TOKENS.warning,
  '--mf-text-success': LIGHT_TOKENS.success,
  '--mf-selected-bg': brandLight[0],
} as const;

export const MF_VARS_DARK: Record<keyof typeof MF_VARS_LIGHT, string> = {
  '--mf-bg': BRAND.bg,
  '--mf-surface': BRAND.bgSurface,
  '--mf-surface-hover': BRAND.bgElevated,
  '--mf-surface-muted': BRAND.bgElevated,
  '--mf-surface-sunken': BRAND.bgElevated,
  '--mf-surface-raised': WORKOUT_MODE_TOKENS.bgRaised,
  '--mf-overlay': 'rgba(0, 0, 0, 0.6)',
  '--mf-glass': BRAND.bgElevated,
  '--mf-glass-strong': BRAND.bgElevated,
  '--mf-glass-solid': BRAND.bgElevated,
  '--mf-blur': 'none',
  '--mf-blur-strong': 'none',
  '--mf-border-glass': BRAND.border,
  '--mf-highlight-top': '0 0 0 0 transparent',
  '--mf-hairline': BRAND.border,
  '--mf-border-input': BRAND.border,
  '--mf-ring-focus': `0 0 0 2px ${BRAND.bg}, 0 0 0 4px ${BRAND.orange}`,
  '--mf-shadow-sm': 'var(--mantine-shadow-sm)',
  '--mf-shadow-md': 'var(--mantine-shadow-md)',
  '--mf-shadow-lg': 'var(--mantine-shadow-lg)',
  '--mf-shadow-glow': '0 0 0 0 transparent',
  '--mf-grad-brand': GRAD_BRAND,
  '--mf-grad-action': 'var(--mantine-color-mf-filled)',
  '--mf-blob-a': 'none',
  '--mf-blob-b': 'none',
  '--mf-accent': BRAND.orange,
  '--mf-on-action': BRAND.textPrimary,
  '--mf-ink': BRAND.textPrimary,
  '--mf-ink-2': BRAND.textMuted,
  '--mf-ink-3': BRAND.textMuted,
  '--mf-success': WORKOUT_MODE_TOKENS.success,
  '--mf-success-bg': BRAND.bgElevated,
  '--mf-error': WORKOUT_MODE_TOKENS.danger,
  '--mf-error-bg': BRAND.bgElevated,
  '--mf-warning': WORKOUT_MODE_TOKENS.warning,
  '--mf-warning-bg': BRAND.bgElevated,
  '--mf-info': 'var(--mantine-color-blue-4)',
  '--mf-info-bg': BRAND.bgElevated,
  '--mf-canvas': BRAND.bg,
  '--mf-auth-bg': `radial-gradient(circle at 50% 0%, rgba(255,149,0,0.12), transparent 55%), ${BRAND.bg}`,
  '--mf-card': BRAND.bgElevated,
  '--mf-on-accent': BRAND.bg,
  '--mf-m-glass-head': 'rgba(10, 10, 10, 0.82)',
  '--mf-m-glass-nav': 'rgba(20, 20, 20, 0.86)',
  '--mf-segment-pill': BRAND.bg,
  '--mf-segment-shadow': '0 1px 2px rgba(0, 0, 0, 0.4)',
  '--mf-text-danger': BRAND.red,
  '--mf-text-warning': '#FFD43B', // yellow.4 do Mantine
  '--mf-text-success': '#69DB7C', // green.4 do Mantine
  '--mf-selected-bg': '#2e2e2e', // dark.6 do Mantine 7.17
};

/**
 * Texto das cores nomeadas do Mantine no claro (`c="red"`, variante `light`).
 * O padrão (shade 7) não passa AA sobre branco nem sobre `LIGHT_TOKENS.bg`.
 * Usa o primeiro shade da escala do Mantine que passa; quando nem o 9 passa,
 * o 9 escurecido com `darken` até passar. `theme.test.ts` confere o AA.
 */
export const NAMED_TEXT_LIGHT = {
  orange: '#AE3A0C', // darken(orange.9, 0.20)
  red: '#BF2828', // darken(red.9, 0.05)
  yellow: '#A15300', // darken(yellow.9, 0.30)
  green: '#257535', // darken(green.9, 0.15)
  teal: '#077252', // darken(teal.9, 0.10)
  blue: '#1864ab', // blue.9
  grape: '#862e9c', // grape.9
  cyan: '#0A6C7E', // darken(cyan.9, 0.05)
  violet: '#6741d9', // violet.8
  gray: '#495057', // gray.7
  lime: '#456F0A', // darken(lime.9, 0.25)
  indigo: '#364fc7', // indigo.9
  pink: '#a61e4d', // pink.9
} as const;

const NAMED_TEXT_VARS_LIGHT = Object.fromEntries(
  Object.entries(NAMED_TEXT_LIGHT).flatMap(([name, c]) => [
    [`--mantine-color-${name}-text`, c],
    [`--mantine-color-${name}-light-color`, c],
  ]),
);

/**
 * Aliases claros do shell mobile. Só existem no claro: `mobile/css-vars.ts`
 * lê `var(--mf-m-x, <valor escuro de MOBILE_TOKENS>)`, então o escuro segue
 * idêntico sem que o shell mude.
 */
export const MF_MOBILE_VARS_LIGHT = {
  '--mf-m-bg': LIGHT_TOKENS.bg,
  '--mf-m-surface': LIGHT_TOKENS.surface,
  '--mf-m-raised': LIGHT_TOKENS.surfaceMuted,
  '--mf-m-border': LIGHT_TOKENS.hairline,
  '--mf-m-sep': LIGHT_TOKENS.hairline,
  '--mf-m-accent': LIGHT_TOKENS.accentText,
  '--mf-m-text': LIGHT_TOKENS.ink,
  '--mf-m-text-muted': LIGHT_TOKENS.ink2,
  '--mf-m-text-2': LIGHT_TOKENS.ink2,
  '--mf-m-text-3': LIGHT_TOKENS.ink3,
  '--mf-m-danger': LIGHT_TOKENS.error,
} as const;

/** `theme-color` da barra do navegador/PWA por esquema. */
export const THEME_COLOR = { dark: BRAND.bg, light: LIGHT_TOKENS.bg } as const;

export const cssVariablesResolver: CSSVariablesResolver = () => ({
  variables: {
    '--mf-dur-fast': MOTION.durFast,
    '--mf-dur-base': MOTION.durBase,
    '--mf-dur-slow': MOTION.durSlow,
    '--mf-ease': MOTION.easeStandard,
    '--mf-ease-emph': MOTION.easeEmphasized,
  },
  dark: { ...MF_VARS_DARK },
  light: {
    ...MF_VARS_LIGHT,
    ...MF_MOBILE_VARS_LIGHT,
    ...NAMED_TEXT_VARS_LIGHT,
    // Texto da variante `light` da primária: brandLight[7] sobre a própria tinta (10%) dá 4,48:1.
    '--mantine-color-mf-light-color': brandLight[8],
    '--mantine-color-body': LIGHT_TOKENS.bg,
    '--mantine-color-text': LIGHT_TOKENS.ink,
    '--mantine-color-white': LIGHT_TOKENS.onAction,
    '--mantine-color-dimmed': LIGHT_TOKENS.ink3,
    '--mantine-color-placeholder': LIGHT_TOKENS.ink3,
    '--mantine-color-anchor': LIGHT_TOKENS.accentText,
    '--mantine-color-error': LIGHT_TOKENS.error,
    '--mantine-color-default': LIGHT_TOKENS.surface,
    '--mantine-color-default-hover': LIGHT_TOKENS.surfaceHover,
    '--mantine-color-default-color': LIGHT_TOKENS.ink,
    '--mantine-color-default-border': LIGHT_TOKENS.borderInput,
    '--mantine-radius-xs': LIGHT_TOKENS.radius.xs,
    '--mantine-radius-sm': LIGHT_TOKENS.radius.sm,
    '--mantine-radius-md': LIGHT_TOKENS.radius.md,
    '--mantine-radius-lg': LIGHT_TOKENS.radius.lg,
    '--mantine-radius-xl': LIGHT_TOKENS.radius.xl,
    '--mantine-shadow-xs': LIGHT_TOKENS.shadow.xs,
    '--mantine-shadow-sm': LIGHT_TOKENS.shadow.sm,
    '--mantine-shadow-md': LIGHT_TOKENS.shadow.md,
    '--mantine-shadow-lg': LIGHT_TOKENS.shadow.lg,
    '--mantine-shadow-xl': LIGHT_TOKENS.shadow.xl,
  },
});

// Ação primária = `filled` na cor primária (`mf`, ou `brand` explícito, que
// ainda aparece em telas não migradas). Só ela ganha o gradiente no claro.
const PRIMARY_COLORS = new Set([undefined, 'mf', 'brand']);
function isPrimaryFilled(props: { variant?: string; color?: string }): boolean {
  return (props.variant ?? 'filled') === 'filled' && PRIMARY_COLORS.has(props.color);
}

// `components`: só ganham classes `mf-*`; as regras delas vivem em
// `globals.css` escopadas ao claro, então o escuro não muda. Exceção: `List`, nos dois esquemas.
export const theme = createTheme({
  primaryColor: 'mf',
  primaryShade: { light: 7, dark: 8 },
  colors: {
    brand: brandTuple,
    brandRed: redTuple,
    brandLight,
    mf: virtualColor({ name: 'mf', light: 'brandLight', dark: 'brand' }),
  },
  fontFamily:
    "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif",
  headings: {
    fontFamily:
      "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif",
    fontWeight: '700',
  },
  defaultRadius: 'md',
  black: BRAND.bg,
  white: BRAND.textPrimary,
  other: { motion: MOTION },
  components: {
    Button: {
      defaultProps: {
        radius: 'md',
      },
      classNames: (_theme: unknown, props: { variant?: string; color?: string }) => ({
        root: isPrimaryFilled(props) ? 'mf-button mf-button-primary' : 'mf-button',
      }),
    },
    Card: { classNames: { root: 'mf-card' } },
    Paper: { classNames: { root: 'mf-paper' } },
    Input: { classNames: { wrapper: 'mf-input-wrapper', input: 'mf-input' } },
    // #760: sem isto "47,5" vira 475. Mostra vírgula e aceita ponto digitado; campo só de inteiro pede `numeric`.
    NumberInput: { defaultProps: { decimalSeparator: ',', inputMode: 'decimal', onPaste: colarDecimalComPonto } },
    SegmentedControl: { classNames: { root: 'mf-segmented', indicator: 'mf-segmented-indicator' } },
    Tabs: { classNames: { tab: 'mf-tab' } },
    Modal: { classNames: { content: 'mf-sheet', overlay: 'mf-overlay' } },
    Drawer: { classNames: { content: 'mf-sheet', overlay: 'mf-overlay' } },
    Badge: { classNames: { root: 'mf-badge' } },
    Tooltip: { classNames: { tooltip: 'mf-tooltip' } },
    Notification: { classNames: { root: 'mf-notification' } },
    // #670: o `li` é `nowrap` e o wrapper `inline-flex` chegava a 100% ao lado do marcador, cortando o texto.
    // O padding no fim do `li` reserva o marcador sem movê-lo, e a caixa do texto não passa do `li`.
    // shortcut: texto que caberia por pouco em uma linha pode passar a duas; `ol` com 1000+ itens pede mais.
    List: {
      styles: (_theme: unknown, props: ListProps) => {
        if (props.listStyleType === 'none' || props.icon) return {};
        return { item: { paddingInlineEnd: props.type === 'ordered' ? '2.75em' : '1.43em' } };
      },
    },
  },
});
