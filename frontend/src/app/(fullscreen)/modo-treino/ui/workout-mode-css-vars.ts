import type { CSSProperties } from 'react';
import { BRAND, WORKOUT_MODE_TOKENS } from '@/theme';
import styles from '../workout-mode.module.css';

/**
 * Cores do Modo Treino por esquema (#559). Cada uma aponta para uma `--mf-*`
 * do `cssVariablesResolver` (`theme.ts`) cujo valor no ESCURO é exatamente o
 * token usado antes (`MF_VARS_DARK`), então o escuro não muda e o claro ganha
 * os valores AA do `LIGHT_TOKENS`. Os estados do treino (sucesso, perigo,
 * alerta) já existem como `--mf-success/-error/-warning`: escuro =
 * `WORKOUT_MODE_TOKENS`, claro = `LIGHT_TOKENS`.
 */
export const WM_COLOR = {
  bg: 'var(--mf-bg)', // escuro: BRAND.bg
  surface: 'var(--mf-glass-solid)', // escuro: BRAND.bgElevated
  surfaceAlt: 'var(--mf-surface)', // escuro: BRAND.bgSurface
  raised: 'var(--mf-surface-raised)', // escuro: WORKOUT_MODE_TOKENS.bgRaised
  border: 'var(--mf-hairline)', // escuro: BRAND.border
  orange: 'var(--mf-accent)', // escuro: BRAND.orange
  text: 'var(--mf-ink)', // escuro: BRAND.textPrimary
  textMuted: 'var(--mf-ink-2)', // escuro: BRAND.textMuted
  success: 'var(--mf-success)', // escuro: WORKOUT_MODE_TOKENS.success
  danger: 'var(--mf-error)', // escuro: WORKOUT_MODE_TOKENS.danger
  warning: 'var(--mf-warning)', // escuro: WORKOUT_MODE_TOKENS.warning
  /** Só dentro de um elemento com `WORKOUT_MODE_CSS_VARS`. */
  orangeSoft: 'var(--wm-orange-soft)',
} as const;

/**
 * Variáveis CSS do Modo Treino, lidas por `workout-mode.module.css` e
 * `intensive.module.css`, aplicadas inline na raiz de cada tela e de cada
 * folha em portal. As que não têm `--mf-*` equivalente (laranja suave e os
 * alfas do laranja) leem `--wmx-*`, definidas só no claro por `.root` e
 * `WORKOUT_MODE_SCOPE_CLASS`; sem elas, vale o valor do escuro.
 */
export const WORKOUT_MODE_CSS_VARS = {
  '--wm-bg': WM_COLOR.bg,
  '--wm-surface': WM_COLOR.surface,
  '--wm-raised': WM_COLOR.raised,
  '--wm-border': WM_COLOR.border,
  '--wm-orange': WM_COLOR.orange,
  '--wm-orange-soft': `var(--wmx-orange-soft, ${WORKOUT_MODE_TOKENS.orangeSoft})`,
  '--wm-orange-border': `var(--wmx-orange-border, ${BRAND.orange}99)`,
  '--wm-orange-glow': `var(--wmx-orange-glow, ${BRAND.orange}66)`,
  '--wm-orange-glow-inner': `var(--wmx-orange-glow-inner, ${BRAND.orange}26)`,
  '--wm-text': WM_COLOR.text,
  '--wm-text-muted': WM_COLOR.textMuted,
  '--wm-success': WM_COLOR.success,
  '--wm-danger': WM_COLOR.danger,
  '--wm-warning': WM_COLOR.warning,
} as CSSProperties;

/** Define as `--wmx-*` do claro em raízes que não usam `.root`. */
export const WORKOUT_MODE_SCOPE_CLASS = styles.wmScope;

/**
 * Modal/Drawer do Modo Treino: sem `backdrop-filter` no claro (proposta 559,
 * seção 6). `mf-no-blur` é a regra global da frente shell; `noBlurSheet` é a
 * garantia local (fundo opaco `--mf-glass-solid`, só no claro).
 */
export const WORKOUT_MODE_SHEET_CLASS_NAMES = {
  root: 'mf-no-blur',
  content: styles.noBlurSheet,
};
