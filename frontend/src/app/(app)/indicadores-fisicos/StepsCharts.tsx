'use client';

// Gráfico (recharts) de passos diários, em módulo próprio para carga sob demanda (`next/dynamic`, COD-14).
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip as ReTooltip, XAxis, YAxis } from 'recharts';
import {
  CHART_AXIS_TICK,
  chartColors,
  CHART_GRID_STROKE,
  CHART_TOOLTIP_CONTENT_STYLE,
  CHART_TOOLTIP_ITEM_STYLE,
  CHART_TOOLTIP_LABEL_STYLE,
  useChartScheme,
  type ChartRows,
} from '@/components/charts/chartTheme';
import { formatNumberOrDash } from '@/lib/physical-indicators-types';

// Dia sem registro chega como `null`: o recharts não desenha barra (lacuna, nunca zero).
export function StepsDailyChart({ chartData }: { chartData: ChartRows }) {
  const colors = chartColors(useChartScheme());
  return (
    <ResponsiveContainer width="100%" height={240}>
      <BarChart data={chartData} margin={{ top: 8, right: 16, left: 0, bottom: 8 }}>
        <CartesianGrid stroke={CHART_GRID_STROKE} strokeDasharray="4 4" vertical={false} />
        <XAxis dataKey="data" tick={CHART_AXIS_TICK} tickMargin={8} minTickGap={12} />
        <YAxis tick={CHART_AXIS_TICK} width={48} />
        <ReTooltip
          filterNull={false}
          contentStyle={CHART_TOOLTIP_CONTENT_STYLE}
          labelStyle={CHART_TOOLTIP_LABEL_STYLE}
          itemStyle={CHART_TOOLTIP_ITEM_STYLE}
          formatter={(value) =>
            [value == null ? 'sem registro' : formatNumberOrDash(Number(value), 0), 'Passos'] as [string, string]
          }
        />
        <Bar dataKey="steps" name="Passos" fill={colors.primary} radius={[4, 4, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}
