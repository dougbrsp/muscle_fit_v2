'use client';

import { Alert, Card, Group, SimpleGrid, Stack, Text, Title } from '@mantine/core';
import { IconArrowDownRight, IconArrowUpRight, IconInfoCircle, IconMinus } from '@tabler/icons-react';
import { ComposedChart, CartesianGrid, Legend, Line, ResponsiveContainer, Scatter, Tooltip, XAxis, YAxis } from 'recharts';
import {
  CHART_AXIS_TICK,
  CHART_GRID_STROKE,
  CHART_TOOLTIP_CONTENT_STYLE,
  CHART_TOOLTIP_ITEM_STYLE,
  CHART_TOOLTIP_LABEL_STYLE,
  chartColors,
  useChartScheme,
} from '@/components/charts/chartTheme';
import {
  abruptRuleText,
  deltaDirection,
  fmtIndicator,
  fmtIndicatorDelta,
  indicatorChartRows,
  indicatorMissingText,
  indicatorTooltipValue,
  meanPreviousLabel,
  type BodyIndicatorKind,
  type IndicatorChartRow,
} from '@/lib/dashboard-body';
import type { BodyIndicators, BodyIndicatorSeries } from '@/lib/dashboard-body-types';
import { fmtDate } from '@/lib/dashboard-format';

/**
 * Indicadores derivados das medidas por fita (#572): relação cintura/quadril e
 * % de gordura pela fórmula da Marinha, em gráficos separados (escalas
 * diferentes). Tudo pronto do backend; aqui só formatação, sem interpretação.
 */

export const INDICATOR_META: Record<BodyIndicatorKind, { title: string; serie: string; unit: string; deltaUnit: string }> = {
  waist_hip: { title: 'Relação cintura/quadril', serie: 'RCQ', unit: '', deltaUnit: '' },
  navy_body_fat: { title: '% de gordura (Marinha)', serie: '% de gordura estimado', unit: '%', deltaUnit: ' p.p.' },
};

/** Faixa de erro típico vem do payload (motor), nunca escrita aqui. */
export const navyNotice = (i: BodyIndicators) =>
  `O % de gordura da Marinha é estimativa de método de campo, com erro típico de ${i.navy_typical_error_pp_min} a ${i.navy_typical_error_pp_max} pontos percentuais: útil como tendência, não como substituto da bioimpedância.`;

const ABRUPT_NAME = 'Possível erro de medição';
const CHART_HEIGHT = 220;
const DELTA_ICON = { up: IconArrowUpRight, down: IconArrowDownRight, flat: IconMinus } as const;

const tickDate = (value: number) => fmtDate(new Date(value).toISOString().slice(0, 10));

/** Seta + sinal + texto: a cor é neutra de propósito (subir/descer não é bom nem ruim aqui). */
export function IndicatorDelta({ value, decimals, unit }: { value: number | null; decimals: number; unit: string }) {
  const direction = deltaDirection(value);
  if (direction === 'none') {
    return (
      <Text size="sm" c="var(--mf-ink-2)">
        sem comparação
      </Text>
    );
  }
  const Icon = DELTA_ICON[direction];
  return (
    <Group gap={4} wrap="nowrap">
      <Icon size={16} color="var(--mf-ink)" aria-hidden />
      <Text size="sm" fw={600} c="var(--mf-ink)">
        {fmtIndicatorDelta(value, decimals)}
        {unit}
      </Text>
    </Group>
  );
}

/**
 * Gráfico de uma série, SEM contêiner: o desktop envolve em `ResponsiveContainer`
 * e o celular em `MobileChart`. Só as datas pareadas pelo motor viram ponto;
 * o ponto sinalizado ganha um triângulo por cima (forma, não só cor).
 */
export function IndicatorChart({
  rows,
  dominio,
  kind,
  decimals,
  axis,
}: {
  rows: IndicatorChartRow[];
  dominio: [number, number];
  kind: BodyIndicatorKind;
  decimals: number;
  axis?: Record<string, unknown>;
}) {
  const colors = chartColors(useChartScheme());
  const meta = INDICATOR_META[kind];
  const axisProps = axis ?? { tick: CHART_AXIS_TICK };
  return (
    <ComposedChart data={rows} margin={{ top: 8, right: 16, left: 0, bottom: 8 }}>
      <CartesianGrid stroke={CHART_GRID_STROKE} strokeDasharray="3 3" />
      <XAxis dataKey="t" type="number" domain={dominio} tickFormatter={tickDate} {...axisProps} />
      <YAxis domain={['auto', 'auto']} tickFormatter={(v) => fmtIndicator(Number(v), decimals)} width={52} {...axisProps} />
      <Tooltip
        contentStyle={CHART_TOOLTIP_CONTENT_STYLE}
        labelStyle={CHART_TOOLTIP_LABEL_STYLE}
        itemStyle={CHART_TOOLTIP_ITEM_STYLE}
        labelFormatter={(value) => tickDate(Number(value))}
        formatter={(_value, name, item) => [indicatorTooltipValue(item.payload as IndicatorChartRow, decimals, meta.unit), name]}
      />
      <Legend wrapperStyle={{ fontSize: 12, color: 'var(--mf-ink-2)' }} />
      <Line type="linear" dataKey="valor" name={meta.serie} stroke={colors.primary} strokeWidth={2} dot={{ r: 3 }} isAnimationActive={false} />
      <Scatter dataKey="brusca" name={ABRUPT_NAME} shape="triangle" fill={colors.secondary} legendType="triangle" tooltipType="none" isAnimationActive={false} />
    </ComposedChart>
  );
}

function SeriesBlock({
  kind,
  series,
  indicators,
  dominio,
}: {
  kind: BodyIndicatorKind;
  series: BodyIndicatorSeries;
  indicators: BodyIndicators;
  dominio: [number, number];
}) {
  const meta = INDICATOR_META[kind];
  const rows = indicatorChartRows(series.points);
  return (
    <Stack gap="xs">
      <Title order={4} size="h5" c="var(--mf-ink)">
        {meta.title}
      </Title>
      {series.missing_reason ? (
        <Text size="sm" c="var(--mf-ink-2)">
          {indicatorMissingText(kind, series.missing_reason)}
        </Text>
      ) : (
        <>
          <SimpleGrid cols={{ base: 1, sm: 3 }} spacing="xs">
            <div>
              <Text size="xs" c="var(--mf-ink-2)">
                Atual{series.latest ? ` (${fmtDate(series.latest.local_date)})` : ''}
              </Text>
              <Text size="lg" fw={700} c="var(--mf-ink)">
                {fmtIndicator(series.latest?.value, series.decimals)}
                {series.latest ? meta.unit : ''}
              </Text>
            </div>
            <div>
              <Text size="xs" c="var(--mf-ink-2)">
                vs leitura anterior
              </Text>
              <IndicatorDelta value={series.delta_previous} decimals={series.decimals} unit={meta.deltaUnit} />
            </div>
            <div>
              <Text size="xs" c="var(--mf-ink-2)">
                {meanPreviousLabel(series)}
              </Text>
              <IndicatorDelta value={series.delta_mean} decimals={series.decimals} unit={meta.deltaUnit} />
            </div>
          </SimpleGrid>
          <div role="img" aria-label={`${meta.title}: ${rows.length} leituras no período`}>
            <ResponsiveContainer width="100%" height={CHART_HEIGHT}>
              <IndicatorChart rows={rows} dominio={dominio} kind={kind} decimals={series.decimals} />
            </ResponsiveContainer>
          </div>
        </>
      )}
    </Stack>
  );
}

/** Cartão do painel Corpo no desktop. Sem `indicators` (backend antigo), não renderiza. */
export function BodyIndicatorsCard({
  indicators,
  dominio,
}: {
  indicators: BodyIndicators | null | undefined;
  dominio: [number, number];
}) {
  if (!indicators) return null;
  return (
    <Card withBorder radius="lg" p="md" style={{ background: 'var(--mf-card)', borderColor: 'var(--mf-hairline)' }}>
      <Stack gap="md">
        <div>
          <Title order={3} size="h4" c="var(--mf-ink)">
            Indicadores das medidas
          </Title>
          <Text size="sm" c="var(--mf-ink-2)">
            Só os dias com todas as medidas necessárias viram ponto; nada é interpolado. Triângulo = possível erro de
            medição ({abruptRuleText(indicators)}).
          </Text>
        </div>
        <SeriesBlock kind="waist_hip" series={indicators.waist_hip} indicators={indicators} dominio={dominio} />
        <SeriesBlock kind="navy_body_fat" series={indicators.navy_body_fat} indicators={indicators} dominio={dominio} />
        <Alert color="gray" variant="light" icon={<IconInfoCircle size={18} />}>
          {navyNotice(indicators)}
        </Alert>
      </Stack>
    </Card>
  );
}
