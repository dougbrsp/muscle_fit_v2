'use client';

// Curvas de projeção (plano × ritmo real) com o peso real sobreposto. Só desenha pontos prontos do motor
// (`projection.curves`); nenhuma projeção é calculada aqui.
import { Badge, Group, Stack, Text } from '@mantine/core';
import { useMemo } from 'react';
import { CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip as ReTooltip, XAxis, YAxis } from 'recharts';
import {
  CHART_AXIS_TICK,
  CHART_COLORS,
  CHART_GRID_STROKE,
  CHART_LEGEND_STYLE,
  CHART_TOOLTIP_CONTENT_STYLE,
  CHART_TOOLTIP_ITEM_STYLE,
  CHART_TOOLTIP_LABEL_STYLE,
} from '@/components/charts/chartTheme';
import { fmtDate, fmtDecimal } from '@/lib/dashboard-format';
import {
  curveRows,
  CURVE_STATUS_LABEL,
  shortDateLabel,
  type BodyPoint,
  type ProjectionCurve,
  type ProjectionCurves,
} from '@/lib/nutrition-dashboard';

function CurveSummary({ nome, curva, testId }: { nome: string; curva: ProjectionCurve; testId: string }) {
  return (
    <Stack gap={2} data-testid={testId}>
      <Group gap="xs">
        <Text size="sm" fw={600}>
          {nome}
        </Text>
        <Badge variant="light" color={curva.status === 'unavailable' ? 'gray' : 'green'}>
          {CURVE_STATUS_LABEL[curva.status] ?? curva.status}
        </Badge>
      </Group>
      {curva.status === 'projected' && (
        <Text size="sm" c="dimmed">
          {curva.weeks == null ? '-' : `${fmtDecimal(curva.weeks, 0)} sem.`} · {curva.eta_date ? `por volta de ${fmtDate(curva.eta_date)}` : 'sem data'} ·{' '}
          {curva.weekly_rate_kg == null ? 'ritmo -' : `${fmtDecimal(curva.weekly_rate_kg, 2)} kg/semana`}
        </Text>
      )}
      {curva.status === 'unavailable' &&
        (curva.reason_items.length > 0 ? (
          curva.reason_items.map((r) => (
            <Text key={r.code} size="sm" c="dimmed" data-testid="curva-motivo">
              {r.label}
            </Text>
          ))
        ) : (
          <Text size="sm" c="dimmed">
            Sem motivo informado.
          </Text>
        ))}
    </Stack>
  );
}

export function ProjectionCurvesChart({
  curves,
  points,
  goal,
}: {
  curves: ProjectionCurves;
  points: readonly BodyPoint[];
  /** Peso-alvo (kg) como linha de referência. */
  goal: number | null;
}) {
  const rows = useMemo(() => curveRows(curves, points, shortDateLabel), [curves, points]);
  const desenha = curves.plan.points.length > 0 || curves.observed.points.length > 0;
  return (
    <Stack gap="sm">
      {desenha ? (
        <div role="img" aria-label="Peso real, curva do plano e curva no ritmo real até o peso-alvo, por data">
          <ResponsiveContainer width="100%" height={260}>
            <LineChart data={rows} margin={{ top: 8, right: 16, left: 0, bottom: 8 }}>
              <CartesianGrid stroke={CHART_GRID_STROKE} strokeDasharray="3 3" />
              <XAxis dataKey="label" tick={CHART_AXIS_TICK} interval="preserveStartEnd" minTickGap={24} />
              <YAxis domain={['auto', 'auto']} tick={CHART_AXIS_TICK} width={48} unit=" kg" />
              <ReTooltip
                contentStyle={CHART_TOOLTIP_CONTENT_STYLE}
                labelStyle={CHART_TOOLTIP_LABEL_STYLE}
                itemStyle={CHART_TOOLTIP_ITEM_STYLE}
                formatter={(value, name) => [`${fmtDecimal(Number(value), 1)} kg`, String(name)]}
              />
              <Legend wrapperStyle={CHART_LEGEND_STYLE} />
              {goal != null && (
                <ReferenceLine y={goal} stroke={CHART_COLORS.secondary} strokeDasharray="4 4" ifOverflow="extendDomain" label={{ value: 'Peso-alvo', fill: CHART_AXIS_TICK.fill, fontSize: 12, position: 'insideTopRight' }} />
              )}
              <Line type="monotone" dataKey="peso" name="Peso real" stroke={CHART_COLORS.compare} strokeWidth={1} dot={{ r: 2 }} connectNulls />
              <Line type="monotone" dataKey="plano" name="Plano" stroke={CHART_COLORS.primary} strokeWidth={2} dot={false} connectNulls />
              <Line type="monotone" dataKey="ritmo" name="Ritmo real" stroke={CHART_COLORS.secondary} strokeWidth={2} strokeDasharray="6 3" dot={false} connectNulls />
            </LineChart>
          </ResponsiveContainer>
        </div>
      ) : (
        <Text size="sm" c="dimmed" data-testid="curvas-vazio">
          Nenhuma das duas curvas pôde ser desenhada; veja os motivos abaixo.
        </Text>
      )}
      <CurveSummary nome="Plano" curva={curves.plan} testId="curva-plano" />
      <Text size="xs" c="dimmed" data-testid="curva-ritmo-origem">
        Ritmo real: o ritmo do período selecionado na tela.
      </Text>
      <CurveSummary nome="Ritmo real" curva={curves.observed} testId="curva-ritmo" />
    </Stack>
  );
}
