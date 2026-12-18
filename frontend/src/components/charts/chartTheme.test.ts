import { describe, expect, it } from 'vitest';
import { BRAND, LIGHT_TOKENS, MF_VARS_DARK, WORKOUT_MODE_TOKENS } from '@/theme';
import {
  CHART_AXIS_TICK,
  CHART_COLORS,
  CHART_GRID_STROKE,
  CHART_LEGEND_STYLE,
  CHART_TOOLTIP_CONTENT_STYLE,
  CHART_TOOLTIP_ITEM_STYLE,
  CHART_TOOLTIP_LABEL_STYLE,
  chartColors,
  chartSeriesColors,
  chartZoneColors,
  hatchDefs,
  pairedBarProps,
  seriesDash,
} from './chartTheme';

const luminance = (hex: string) => {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const contrast = (a: string, b: string) => {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
};
const BACKGROUNDS = ['#FFFFFF', LIGHT_TOKENS.bg];

// #559: o escuro é idêntico ao de antes; o claro separa cores que colidiam.
describe('chartTheme por esquema', () => {
  it('escuro devolve exatamente os literais de antes', () => {
    expect(chartColors('dark')).toBe(CHART_COLORS);
    expect(chartSeriesColors('dark')).toEqual([BRAND.orange, BRAND.red, '#4DA3FF', '#8B93A6', '#2f9e44', '#B98CFF']);
    expect(chartZoneColors('dark')).toEqual({
      Z1: '#8B93A6',
      Z2: '#2f9e44',
      Z3: WORKOUT_MODE_TOKENS.warning,
      Z4: BRAND.orange,
      Z5: BRAND.red,
    });
  });

  it('claro: zonas, séries e primária/secundária distintas entre si', () => {
    expect(new Set(Object.values(chartZoneColors('light'))).size).toBe(5);
    expect(chartZoneColors('light').Z4).not.toBe(chartZoneColors('light').Z5);
    expect(new Set(chartSeriesColors('light')).size).toBe(chartSeriesColors('light').length);
    expect(chartColors('light').primary).not.toBe(chartColors('light').secondary);
    expect(chartSeriesColors('light')).not.toContain('#4DA3FF');
    expect(chartSeriesColors('light')).not.toContain('#B98CFF');
  });

  it('claro: positive, negative, primary e compare (usadas como texto) têm AA 4,5:1', () => {
    const light = chartColors('light');
    for (const key of ['positive', 'negative', 'primary', 'compare', 'warning', 'secondary'] as const) {
      for (const bg of BACKGROUNDS) {
        expect(contrast(light[key], bg), `${key} ${light[key]} sobre ${bg}`).toBeGreaterThanOrEqual(4.5);
      }
    }
  });

  it('claro: todas as séries e zonas têm 3:1 sobre os dois fundos', () => {
    const all = [...Object.values(chartColors('light')), ...chartSeriesColors('light'), ...Object.values(chartZoneColors('light'))];
    for (const hex of all) {
      for (const bg of BACKGROUNDS) {
        expect(contrast(hex, bg), `${hex} sobre ${bg}`).toBeGreaterThanOrEqual(3);
      }
    }
  });

  it('escuro: cada var(--mf-*) de grade, eixo, tooltip e legenda vale o literal BRAND de antes', () => {
    const dark: Record<string, string> = MF_VARS_DARK;
    const expected: Record<string, string> = {
      '--mf-ink-3': BRAND.textMuted,
      '--mf-ink-2': BRAND.textMuted,
      '--mf-ink': BRAND.textPrimary,
      '--mf-hairline': BRAND.border,
      '--mf-surface': BRAND.bgSurface,
    };
    const used = JSON.stringify([
      CHART_GRID_STROKE,
      CHART_AXIS_TICK,
      CHART_TOOLTIP_CONTENT_STYLE,
      CHART_TOOLTIP_LABEL_STYLE,
      CHART_TOOLTIP_ITEM_STYLE,
      CHART_LEGEND_STYLE,
    ]);
    const tokens = [...used.matchAll(/var\((--mf-[a-z0-9-]+)\)/g)].map((m) => m[1]);
    expect(new Set(tokens)).toEqual(new Set(Object.keys(expected)));
    for (const token of tokens) expect(dark[token], token).toBe(expected[token]);
  });
});

describe('barras em pares (segundo sinal além da cor)', () => {
  it('claro: segunda barra hachurada com contorno, apontando para o padrão de hatchDefs', () => {
    const p = pairedBarProps('light', 'h1');
    expect(p.fill).toBe(`url(#h1)`);
    expect(p.stroke).toBe(chartColors('light').compare);
    expect(p.strokeWidth).toBeGreaterThan(0);
    const defs = hatchDefs('light', 'h1')!;
    expect((defs.props as { children: { props: { id: string } } }).children.props.id).toBe('h1');
  });
  it('escuro: sem mudança (só fill, sem padrão)', () => {
    expect(pairedBarProps('dark', 'h1')).toEqual({ fill: chartColors('dark').compare });
    expect(hatchDefs('dark', 'h1')).toBeNull();
  });
  it('seriesDash varia no claro e é contínuo no escuro', () => {
    expect(seriesDash(1, 'light')).toBeDefined();
    expect(seriesDash(1, 'dark')).toBeUndefined();
  });
});
