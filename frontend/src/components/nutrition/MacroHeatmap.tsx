import { Box, Card, Group, Stack, Text, Title, VisuallyHidden } from '@mantine/core';
import { Fragment, type CSSProperties } from 'react';
import { shortDay, type MacroDirection, type MacroHeatmapData, type MacroHeatmapNutrient, type MacroStatus } from '@/lib/nutrition-checkin';
import { formatShareAsPercent, percentToShare, weekdayShort } from '@/lib/nutrition-format';

// Mapa de calor dos macros (#669). Só apresentação: faixa, direção, média, extremos e textos vêm da API.

/** Peso da cor sobre a superfície no fundo tingido (o contraste AA é conferido no teste). */
export const TINT_PERCENT = 26;

const tint = (token: string) => `color-mix(in srgb, var(${token}) ${TINT_PERCENT}%, var(--mf-surface))`;

// A borda separa "perto" de "longe" sem depender da cor.
const VISUAL: Record<MacroStatus, { token: string; border: string }> = {
  on_target: { token: '--mf-success', border: '2px solid transparent' },
  near: { token: '--mf-warning', border: '2px dashed var(--mf-warning)' },
  off: { token: '--mf-error', border: '2px solid var(--mf-error)' },
};

const NO_DATA: CSSProperties = { background: 'var(--mf-surface-sunken)', border: '2px solid transparent', color: 'var(--mf-ink-2)' };

function bandStyle(status: MacroStatus | null): CSSProperties {
  const visual = status ? VISUAL[status] : undefined;
  return visual ? { background: tint(visual.token), border: visual.border, color: 'var(--mf-ink)' } : NO_DATA;
}

const ARROW: Record<MacroDirection, { glyph: string; text: string }> = {
  below: { glyph: '▼', text: 'abaixo' },
  above: { glyph: '▲', text: 'acima' },
};

// Sempre o `percent` da API: arredondar `share` aqui poderia contradizer a faixa.
const percentText = (percent: number | null | undefined) => (percent == null ? null : formatShareAsPercent(percentToShare(percent)));

// Valor mínimo (há alimento sem o dado): mesma convenção do `formatTotal`. Campo ausente = completo.
const isMinimum = (v: { percent?: number | null; intake_complete?: boolean | null } | undefined) =>
  v?.percent != null && v.intake_complete === false;

type ValueProps = {
  name: string;
  percent: number | null | undefined;
  status: MacroStatus | null;
  direction: MacroDirection | null;
  emptyLabel: string | null;
  minimum: boolean;
  tight?: boolean;
  legend: MacroHeatmapData['legend'];
};

function Value({ name, percent, status, direction, emptyLabel, minimum, tight, legend }: ValueProps) {
  const seta = direction ? ARROW[direction] : null;
  const faixa = legend.find((l) => l.status === status)?.label.toLocaleLowerCase('pt-BR');
  const texto = percentText(percent);
  const meta = minimum ? `no mínimo ${texto} da meta, incompleto` : `${texto} da meta`;
  const falado = [name, texto == null ? (emptyLabel ?? 'sem dado') : meta, faixa, seta?.text].filter(Boolean).join(', ');
  return (
    <Box data-status={status ?? 'none'} style={{ ...bandStyle(status), borderRadius: 'var(--mantine-radius-xs)', whiteSpace: 'nowrap', textAlign: 'center', padding: '2px 0' }}>
      <span aria-hidden>
        {/* Sem espaço na célula: a coluna não tem folga em 360 px. */}
        {minimum && (tight ? '≥' : '≥ ')}
        {texto ?? '–'}
        {seta && <span style={{ fontSize: '0.75em', marginLeft: 2 }}>{seta.glyph}</span>}
      </span>
      <VisuallyHidden>{falado}</VisuallyHidden>
    </Box>
  );
}

// Escala das barras: só desenho (100% fica em 2/3 da largura); o que passar do teto para na borda.
const BAR_CEILING = 1.5;
const barPosition = (share: number) => `${Math.max(0, Math.min(1, share / BAR_CEILING)) * 100}%`;

function NutrientSummary({ nutrient, legend }: { nutrient: MacroHeatmapNutrient; legend: MacroHeatmapData['legend'] }) {
  const { average, min, max } = nutrient;
  const visual = average.status ? VISUAL[average.status] : undefined;
  const fora = (nutrient.excluded ?? []).map((e) => e.label);
  const extremo = (rotulo: string, e: MacroHeatmapNutrient['min']) =>
    e && (
      <>
        {rotulo}{' '}
        {isMinimum(e) && (
          <>
            <span aria-hidden>≥ </span>
            <VisuallyHidden component="span">no mínimo </VisuallyHidden>
          </>
        )}
        {percentText(e.percent) ?? '–'} ({shortDay(e.local_date)})
      </>
    );
  const resumo = (
    average.share == null
      ? fora
      : [
          extremo('Menor', min),
          extremo('Maior', max),
          `média de ${average.days} ${average.days === 1 ? 'dia' : 'dias'}`,
          ...fora,
        ]
  ).filter(Boolean);
  return (
    <Stack gap={4} data-testid={`macro-${nutrient.field}`}>
      <Group justify="space-between" gap="xs">
        <Text size="sm" fw={600} c="var(--mf-ink)">
          {nutrient.label}
        </Text>
        {average.share != null && (
          <Box fz="sm" fw={700} miw={72} style={{ fontVariantNumeric: 'tabular-nums' }}>
            <Value name={`Média de ${nutrient.label}`} percent={average.percent} status={average.status} direction={average.direction} emptyLabel={null} minimum={isMinimum(average)} legend={legend} />
          </Box>
        )}
      </Group>
      {average.share != null && (
        <Box pos="relative" h={10} aria-hidden style={{ background: 'var(--mf-surface-sunken)', borderRadius: 5 }}>
          <Box h="100%" data-bar={nutrient.field} style={{ width: barPosition(average.share), background: visual ? `var(${visual.token})` : 'var(--mf-ink-3)', borderRadius: 5 }} />
          <Box pos="absolute" top={-3} bottom={-3} w={2} style={{ left: barPosition(1), background: 'var(--mf-ink)' }} />
        </Box>
      )}
      {resumo.length > 0 && (
        <Text size="xs" c="var(--mf-ink-2)">
          {resumo.map((parte, i) => (
            <Fragment key={i}>
              {i > 0 && ' · '}
              {parte}
            </Fragment>
          ))}
        </Text>
      )}
      {nutrient.incomplete_text && (
        <Text size="xs" c="var(--mf-ink-2)">
          {nutrient.incomplete_text}
        </Text>
      )}
      <Text size="xs" c="var(--mf-ink-2)">
        {nutrient.rule_text}
      </Text>
    </Stack>
  );
}

const HEAD: CSSProperties = { fontWeight: 600, padding: '0 0 2px', textAlign: 'center' };

export function MacroHeatmap({ heatmap }: { heatmap: MacroHeatmapData | null | undefined }) {
  if (!heatmap) return null;
  const { nutrients, days, legend } = heatmap;
  const periodo = `${shortDay(heatmap.date_from)} a ${shortDay(heatmap.date_to)}`;
  return (
    <Card withBorder radius="md" p="xs" bg="var(--mf-surface)" data-testid="macro-heatmap">
      <Stack gap="sm">
        <Group gap="xs" align="baseline">
          <Title order={3} c="var(--mf-ink)">
            Macros da semana
          </Title>
          <Text size="sm" c="var(--mf-ink-2)">
            {periodo}
          </Text>
        </Group>
        <table style={{ width: '100%', maxWidth: 440, tableLayout: 'fixed', borderCollapse: 'separate', borderSpacing: 2, fontSize: 'var(--mantine-font-size-xs)', fontVariantNumeric: 'tabular-nums', color: 'var(--mf-ink)' }}>
          <caption>
            <VisuallyHidden>Percentual da meta de cada macro por dia, de {periodo}</VisuallyHidden>
          </caption>
          <thead>
            <tr>
              <th scope="col" style={{ ...HEAD, width: 36 }}>
                <VisuallyHidden>Dia</VisuallyHidden>
              </th>
              {nutrients.map((n) => (
                <th scope="col" key={n.field} style={HEAD}>
                  <span aria-hidden>{n.short_label}</span>
                  <VisuallyHidden>{n.label}</VisuallyHidden>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {days.map((day) => (
              <tr key={day.local_date}>
                <th scope="row" style={{ fontWeight: 400, textAlign: 'left', lineHeight: 1.2, padding: 0 }}>
                  <div>{weekdayShort(day.local_date)}</div>
                  <div style={{ color: 'var(--mf-ink-2)' }}>{shortDay(day.local_date)}</div>
                </th>
                {day.state !== 'logged' ? (
                  <td colSpan={nutrients.length} data-status="none" style={{ ...NO_DATA, borderRadius: 'var(--mantine-radius-xs)', textAlign: 'center' }}>
                    <span aria-hidden>– </span>
                    {day.state_label ?? 'Sem dado'}
                  </td>
                ) : (
                  nutrients.map((n) => {
                    const cell = day.cells.find((c) => c.field === n.field);
                    return (
                      <td key={n.field} style={{ padding: 0 }}>
                        <Value name={n.label} percent={cell?.percent} status={cell?.status ?? null} direction={cell?.direction ?? null} emptyLabel={cell?.state_label ?? null} minimum={isMinimum(cell)} tight legend={legend} />
                      </td>
                    );
                  })
                )}
              </tr>
            ))}
          </tbody>
        </table>
        <Stack gap={4}>
          <Group gap="sm" data-testid="macro-legend">
            {[...legend, { status: null, label: 'sem dado' }].map((item) => (
              <Group gap={4} key={item.label} wrap="nowrap">
                <Box w={16} h={16} aria-hidden style={{ ...bandStyle(item.status), borderRadius: 'var(--mantine-radius-xs)', fontSize: 10, lineHeight: '12px', textAlign: 'center' }}>
                  {item.status ? null : '–'}
                </Box>
                <Text size="xs" c="var(--mf-ink)">
                  {item.label}
                </Text>
              </Group>
            ))}
          </Group>
          <Text size="xs" c="var(--mf-ink-2)">
            ▼ faltou · ▲ passou
          </Text>
          {days.some((d) => d.cells.some(isMinimum)) && (
            <Text size="xs" c="var(--mf-ink-2)">
              ≥ valor mínimo: há alimento sem o dado
            </Text>
          )}
        </Stack>
        <Stack gap="md">
          {nutrients.map((n) => (
            <NutrientSummary key={n.field} nutrient={n} legend={legend} />
          ))}
        </Stack>
      </Stack>
    </Card>
  );
}
