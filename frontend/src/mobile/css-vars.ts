import type { CSSProperties } from 'react';
import { MOBILE_FONT_FAMILY, MOBILE_TOKENS } from './tokens';

/**
 * Variaveis CSS `--m-*` do iPhone, a partir de MOBILE_TOKENS. O shell as aplica
 * no `.root`; folhas (Drawer do Mantine) renderizam num portal FORA do `.root`
 * e por isso reaplicam as mesmas variaveis.
 *
 * Cores: `var(--mf-m-*, <escuro>)`. O `cssVariablesResolver` do theme.ts
 * publica `--mf-m-*` so no esquema claro (#559); no escuro vale o fallback,
 * que e o valor de MOBILE_TOKENS de hoje. Assim o shell nao muda.
 */
const themed = (name: string, dark: string) => `var(--mf-${name}, ${dark})`;

export const MOBILE_CSS_VARS = {
  '--m-bg': themed('m-bg', MOBILE_TOKENS.bg),
  '--m-surface': themed('m-surface', MOBILE_TOKENS.surface),
  '--m-raised': themed('m-raised', MOBILE_TOKENS.surfaceRaised),
  '--m-border': themed('m-border', MOBILE_TOKENS.border),
  '--m-sep': themed('m-sep', MOBILE_TOKENS.separator),
  '--m-accent': themed('m-accent', MOBILE_TOKENS.accent),
  '--m-text': themed('m-text', MOBILE_TOKENS.text),
  '--m-text-muted': themed('m-text-muted', MOBILE_TOKENS.textMuted),
  '--m-text-2': themed('m-text-2', MOBILE_TOKENS.textSecondary),
  '--m-text-3': themed('m-text-3', MOBILE_TOKENS.textTertiary),
  '--m-danger': themed('m-danger', MOBILE_TOKENS.danger),
  '--m-touch': `${MOBILE_TOKENS.touchTarget}px`,
  '--m-header-base': `${MOBILE_TOKENS.headerHeight}px`,
  '--m-header-landscape': `${MOBILE_TOKENS.headerHeightLandscape}px`,
  '--m-bottom-nav-base': `${MOBILE_TOKENS.bottomNavHeight}px`,
  '--m-bottom-nav-landscape': `${MOBILE_TOKENS.bottomNavHeightLandscape}px`,
  '--m-pad': `${MOBILE_TOKENS.contentPadding}px`,
  '--m-radius': `${MOBILE_TOKENS.radiusGroup}px`,
  '--m-group-gap': `${MOBILE_TOKENS.groupGap}px`,
  '--m-font': MOBILE_FONT_FAMILY,
} as CSSProperties;
