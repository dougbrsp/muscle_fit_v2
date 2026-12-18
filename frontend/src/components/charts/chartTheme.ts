// Tokens compartilhados para gráficos recharts (ver src/theme.ts). Mantém
// consistência visual entre as telas analíticas (hub /dashboard/*,
// volume-grupamentos, indicadores-fisicos...) sem duplicar estilo em cada
// arquivo. Estrutura (grade, eixo, tooltip, legenda) usa `var(--mf-*)`, cujo
// valor no escuro é o literal de antes; cores de série mudam por esquema via
// `chartColors(scheme)` e afins (#559), porque não há token para elas. No
// claro, a cor não é o único sinal: linhas variam o traço (`seriesDash`) e a
// segunda barra de um par lado a lado é hachurada (`pairedBarProps`).
import { useComputedColorScheme } from '@mantine/core';
import { createElement, useId, type CSSProperties, type ReactElement } from 'react';
import { BRAND, WORKOUT_MODE_TOKENS } from '@/theme';

export type ChartScheme = 'light' | 'dark';

export const CHART_GRID_STROKE = 'var(--mf-hairline)';
export const CHART_AXIS_TICK = { fill: 'var(--mf-ink-3)', fontSize: 12 };

export const CHART_TOOLTIP_CONTENT_STYLE: CSSProperties = {
  background: 'var(--mf-surface)',
  border: '1px solid var(--mf-hairline)',
  borderRadius: 12,
  color: 'var(--mf-ink)',
  fontSize: 13,
};

export const CHART_TOOLTIP_LABEL_STYLE: CSSProperties = {
  color: 'var(--mf-ink)',
  fontWeight: 600,
};

export const CHART_TOOLTIP_ITEM_STYLE: CSSProperties = {
  color: 'var(--mf-ink-2)',
};

// Ordem categórica fixa (nunca ciclada): laranja de marca primeiro, depois
// vermelho de marca, depois um terciário neutro para séries de comparação
// ("anterior"/"previous"), evitando cores genéricas do recharts. Estes são os
// valores do escuro; no claro use `chartColors('light')`.
export const CHART_COLORS = {
  primary: BRAND.orange,
  secondary: BRAND.red,
  compare: '#8B93A6', // cinza-azulado neutro, para série "anterior"/comparação
  positive: '#2f9e44',
  warning: BRAND.orange,
  negative: BRAND.red,
} as const;

// Claro: AA 4,5:1 sobre #FFFFFF e LIGHT_TOKENS.bg (positivo/negativo também viram texto,
// p. ex. no TrendBadge). Primária e secundária ficam distantes em matiz e luz.
const CHART_COLORS_LIGHT: Record<keyof typeof CHART_COLORS, string> = {
  primary: '#C2410C',
  secondary: '#9F1239',
  compare: '#5F6878',
  positive: '#167A45',
  warning: '#C2410C',
  negative: '#B42318',
};

/** Cores de série por esquema: `CHART_COLORS` (escuro) ou a variante AA do claro. */
export function chartColors(scheme: ChartScheme): Record<keyof typeof CHART_COLORS, string> {
  return scheme === 'light' ? CHART_COLORS_LIGHT : CHART_COLORS;
}

/** Esquema computado do Mantine; `light` (o padrão do app) até a hidratação. */
export function useChartScheme(): ChartScheme {
  return useComputedColorScheme('light');
}

// Paleta categórica para N séries (tendência por grupo, comparativos).
const SERIES_DARK = [
  CHART_COLORS.primary,
  CHART_COLORS.secondary,
  '#4DA3FF',
  CHART_COLORS.compare,
  CHART_COLORS.positive,
  '#B98CFF',
];
const SERIES_LIGHT = [
  CHART_COLORS_LIGHT.primary,
  CHART_COLORS_LIGHT.secondary,
  '#1D5FBF',
  CHART_COLORS_LIGHT.compare,
  CHART_COLORS_LIGHT.positive,
  '#5F3DC4',
];

export function chartSeriesColors(scheme: ChartScheme): readonly string[] {
  return scheme === 'light' ? SERIES_LIGHT : SERIES_DARK;
}

// No claro as séries também se distinguem pelo traço (proposta #559, seção 4):
// cor nunca é o único sinal. O escuro segue com linhas contínuas, como sempre.
const LIGHT_SERIES_DASHES = [undefined, '6 3', '2 3', '10 3 2 3', '4 4', '1 4'] as const;

/**
 * Traço (`strokeDasharray`) da série `index`: no claro varia por série; no
 * escuro é `undefined` (linha contínua). Use junto de `chartSeriesColors`.
 */
export function seriesDash(index: number, scheme: ChartScheme): string | undefined {
  return scheme === 'light' ? LIGHT_SERIES_DASHES[index % LIGHT_SERIES_DASHES.length] : undefined;
}

/**
 * `<defs>` com o padrão hachurado `id`; renderize dentro do `BarChart` que usa
 * `pairedBarProps` com o mesmo `id` (um por gráfico: ver `usePairHatch`). No escuro não há padrão (retorna `null`).
 */
export function hatchDefs(scheme: ChartScheme, id: string): ReactElement | null {
  if (scheme !== 'light') return null;
  const color = CHART_COLORS_LIGHT.compare;
  return createElement(
    'defs',
    null,
    createElement(
      'pattern',
      { id, width: 6, height: 6, patternUnits: 'userSpaceOnUse', patternTransform: 'rotate(45)' },
      createElement('rect', { width: 6, height: 6, style: { fill: 'var(--mf-surface)' } }),
      createElement('line', { x1: 0, y1: 0, x2: 0, y2: 6, stroke: color, strokeWidth: 3 }),
    ),
  );
}

/**
 * Props da segunda barra (cor `compare`) de um par lado a lado. No claro vira
 * hachurada com contorno, e a legenda herda o `fill`, então mostra o padrão;
 * no escuro continua só `fill` (comportamento anterior).
 */
export function pairedBarProps(scheme: ChartScheme, id: string): { fill: string; stroke?: string; strokeWidth?: number } {
  const color = chartColors(scheme).compare;
  return scheme === 'light'
    ? { fill: `url(#${id})`, stroke: color, strokeWidth: 1.5 }
    : { fill: color };
}

/**
 * `id` único por gráfico (vários na mesma página: um `url(#id)` repetido
 * resolveria para o primeiro pattern, que pode estar em SVG escondido).
 */
export function usePairHatch(scheme: ChartScheme) {
  const id = `mf-pair-hatch-${useId().replace(/[^a-zA-Z0-9_-]/g, '')}`;
  return { defs: hatchDefs(scheme, id), barProps: pairedBarProps(scheme, id) };
}

// Zonas de FC, escala fria → quente (Z1 neutra, Z5 vermelho). No claro Z4
// (laranja) e Z5 (carmim) se separam em matiz e luminosidade; a zona também
// aparece escrita na legenda e no tooltip.
export type ZoneKey = 'Z1' | 'Z2' | 'Z3' | 'Z4' | 'Z5';
const ZONES_DARK: Record<ZoneKey, string> = {
  Z1: CHART_COLORS.compare,
  Z2: CHART_COLORS.positive,
  Z3: WORKOUT_MODE_TOKENS.warning,
  Z4: BRAND.orange,
  Z5: BRAND.red,
};
const ZONES_LIGHT: Record<ZoneKey, string> = {
  Z1: CHART_COLORS_LIGHT.compare,
  Z2: CHART_COLORS_LIGHT.positive,
  Z3: '#B07A00',
  Z4: '#E8590C',
  Z5: '#9F1239',
};

export function chartZoneColors(scheme: ChartScheme): Record<ZoneKey, string> {
  return scheme === 'light' ? ZONES_LIGHT : ZONES_DARK;
}

export const CHART_LEGEND_STYLE: CSSProperties = {
  color: 'var(--mf-ink-3)',
  fontSize: 12,
};

// Linhas de dados passadas aos módulos de gráfico carregados sob demanda
// (COD-14). Só tipo: importar isto não traz o recharts para o bundle.
export type ChartRows = Array<Record<string, unknown>>;
