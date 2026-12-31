'use client';

import { Box, Group, SimpleGrid, Stack, Text } from '@mantine/core';
import { chartColors, useChartScheme } from '@/components/charts/chartTheme';
import { ITEM_NUTRIENT_FIELDS, nutrientField } from '@/lib/nutrition-constants';
import { formatShareAsPercent, formatTotal, formatWithUnit } from '@/lib/nutrition-format';
import type { MealShareRow, MealTargetShareData, NutritionDay } from '@/lib/nutrition-types';

const TITULO = 'Meta do dia com esta refeição';
const TITULO_SEM_REFEICAO = 'Meta do dia';
/** Código do balanço do dia sem meta (`weekly_budget.LIMIT_NO_DAY_TARGET`). */
const SEM_META = 'no_day_target';
const FIM_ARREDONDADO = '0 6px 6px 0';
const TRANSICAO = 'width var(--mf-dur-base) var(--mf-ease)';

/** Linhas vazias do primeiro cálculo: renderizadas invisíveis, reservam a altura exata em qualquer largura. */
const RESERVA: MealTargetShareData = {
  rows: ITEM_NUTRIENT_FIELDS.map(({ code }) => ({
    field: code,
    target: 0,
    before: 0,
    meal: 0,
    after: 0,
    meal_share: null,
    after_share: null,
    remaining: 0,
    excess: 0,
    before_complete: true,
    meal_complete: true,
  })),
  limitations: [],
};

/** Estado do dia antes de a refeição entrar nas contas: só remapeia `balance.rows` do Diário. */
export function dayShare(day: NutritionDay): MealTargetShareData {
  const semMeta = day.balance.limitations.filter((l) => l.code === SEM_META);
  if (semMeta.length > 0) return { rows: [], limitations: semMeta };
  return {
    rows: day.balance.rows
      .filter((r) => ITEM_NUTRIENT_FIELDS.some((f) => f.code === r.field))
      .map((r) => ({
        field: r.field,
        target: r.target,
        before: r.intake ?? 0,
        meal: 0,
        after: r.intake ?? 0,
        meal_share: r.target == null ? null : 0,
        // `??`: API anterior não manda os campos `consumed_*`.
        after_share: r.consumed_share ?? r.share,
        remaining: r.to_consume,
        excess: r.excess,
        before_complete: r.consumed_complete ?? r.intake_complete,
        meal_complete: true,
      })),
    limitations: [],
  };
}

/** Largura visual = valor ÷ escala (só apresentação). */
function width(value: number, scale: number): string {
  return scale > 0 ? `${Math.min(100, (value / scale) * 100)}%` : '0%';
}

/** Fração em destaque; o "≥" é menor para o conjunto ocupar pouco a mais que o número. */
function Fracao({ prefixo, valor, testid, fantasma = false }: { prefixo: string; valor: string; testid?: string; fantasma?: boolean }) {
  return (
    <Text size="lg" fw={700} c="var(--mf-ink)" lh={1.2} style={{ gridArea: '1 / 1', visibility: fantasma ? 'hidden' : undefined }} data-testid={testid} aria-hidden={fantasma || undefined}>
      {prefixo && (
        <Text span size="sm" fw={700} lh={1}>
          {prefixo}
        </Text>
      )}
      {valor}
    </Text>
  );
}

function Meter({ row, empty, stale }: { row: MealShareRow; empty: boolean; stale: boolean }) {
  const colors = chartColors(useChartScheme());
  const field = nutrientField(row.field);
  const nome = field?.label ?? row.field;
  const unit = field?.unit ?? '';
  const completo = row.before_complete && row.meal_complete;
  const passou = row.excess != null && row.excess > 0;
  const escala = passou ? row.after : (row.target ?? 0);

  // Sem a refeição, a fração em destaque é a do dia.
  const fracao = empty ? row.after_share : row.meal_share;
  const minimo = empty ? !row.before_complete : !row.meal_complete;
  const prefixo = fracao != null && minimo ? '≥ ' : '';
  const percentual = fracao == null ? '—' : formatShareAsPercent(fracao, 0);
  const daMeta = fracao == null ? '' : ` (${prefixo}${percentual} da meta)`;
  const desta = formatTotal(row.meal, unit, row.meal_complete);
  const consumido = formatTotal(row.before, unit, row.before_complete);
  const diferenca = passou ? row.excess : row.remaining;
  const resta =
    diferenca == null
      ? null
      : formatWithUnit(diferenca, unit, 0) === formatWithUnit(0, unit, 0)
        ? 'Meta atingida'
        : passou
          ? `${formatTotal(row.excess, unit, completo)} acima da meta`
          : `${completo ? 'Faltam' : 'Faltam até'} ${formatWithUnit(row.remaining, unit, 0)}`;
  const leitura = [
    ...(empty
      ? [`${nome}: consumido no dia ${consumido}${daMeta}`]
      : [`${nome}: já consumido no dia ${consumido}`, `esta refeição ${desta}${daMeta}`]),
    row.target == null ? 'sem meta' : `meta ${formatWithUnit(row.target, unit, 0)}`,
    resta && resta.charAt(0).toLowerCase() + resta.slice(1),
  ]
    .filter(Boolean)
    .join(', ');

  return (
    <Stack gap={4} miw={0} justify="flex-end" role="img" aria-label={leitura} data-testid={`medidor-${row.field}`}>
      <Group justify="space-between" align="flex-end" gap={4} wrap="nowrap">
        <Text size="sm" c="var(--mf-ink)" style={{ minWidth: 0 }}>
          {nome}
        </Text>
        {/* O fantasma invisível reserva a largura na fonte real: até "≥ 99%" o nome quebra igual em todos os estados. */}
        <Box display="grid" ta="right" style={{ flexShrink: 0, whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums' }}>
          <Fracao prefixo={prefixo} valor={percentual} testid="medidor-fracao" />
          <Fracao prefixo="≥ " valor="99%" fantasma />
        </Box>
      </Group>
      {/* Só as barras esmaecem: o texto pequeno perderia o contraste AA. */}
      <Box pos="relative" opacity={stale ? 0.7 : undefined} data-testid="medidor-barras">
        {/* A borda mantém o trilho visível no escuro, onde o poço tem a cor do cartão. */}
        <Box
          h={12}
          display="flex"
          style={{
            overflow: 'hidden',
            borderRadius: FIM_ARREDONDADO,
            background: 'var(--mf-surface-sunken)',
            boxShadow: 'inset 0 0 0 1px var(--mf-hairline)',
          }}
        >
          <Box
            h="100%"
            data-bar="before"
            style={{
              width: width(row.before, escala),
              background: colors.compare,
              borderRadius: row.meal > 0 ? 0 : FIM_ARREDONDADO,
              transition: TRANSICAO,
            }}
          />
          <Box
            h="100%"
            data-bar="meal"
            style={{
              width: width(row.meal, escala),
              minWidth: row.meal > 0 && escala > 0 ? 4 : 0,
              background: colors.primary,
              borderRadius: FIM_ARREDONDADO,
              // Intervalo de 2 px entre os trechos, na cor da superfície.
              borderLeft: row.before > 0 && row.meal > 0 ? '2px solid var(--mf-card)' : undefined,
              transition: TRANSICAO,
            }}
          />
        </Box>
        {passou && row.target != null && (
          <Box
            pos="absolute"
            top={-3}
            bottom={-3}
            w={2}
            data-testid="medidor-marca-meta"
            aria-hidden
            style={{ left: width(row.target, escala), background: 'var(--mf-ink)', transition: 'left var(--mf-dur-base) var(--mf-ease)' }}
          />
        )}
      </Box>
      <Box>
        <Text size="xs" c="var(--mf-ink-2)">
          {empty ? `Consumido: ${consumido}` : `Esta refeição: ${desta}`}
        </Text>
        {/* A linha existe mesmo vazia: a altura não muda do dia para a prévia e o que vem abaixo não sai do lugar. */}
        <Text size="xs" c="var(--mf-ink-2)">
          {resta ?? '\u00a0'}
        </Text>
      </Box>
    </Stack>
  );
}

function LegendItem({ color, label, hidden = false }: { color: string; label: string; hidden?: boolean }) {
  return (
    <Group gap={6} wrap="nowrap" aria-hidden={hidden || undefined} style={hidden ? { visibility: 'hidden' } : undefined}>
      <Box w={10} h={10} style={{ background: color, borderRadius: 2 }} aria-hidden />
      <Text size="xs" c="var(--mf-ink-2)">
        {label}
      </Text>
    </Group>
  );
}

/**
 * Quanto a refeição em edição consome da meta do dia (#730). Não calcula nada: exibe o `target_share` da prévia
 * ou, com `empty`, o estado do dia (`dayShare`).
 * `loading` reserva a altura do primeiro cálculo; `stale` esmaece as barras do último valor durante o recálculo.
 */
export function MealTargetShare({
  share,
  stale = false,
  loading = false,
  empty = false,
}: {
  share: MealTargetShareData | null | undefined;
  stale?: boolean;
  loading?: boolean;
  empty?: boolean;
}) {
  const colors = chartColors(useChartScheme());
  const data = loading ? RESERVA : share;
  if (!data) return null;
  if (data.rows.length === 0) {
    if (data.limitations.length === 0) return null;
    return (
      <Text size="sm" c="var(--mf-ink-2)" data-testid="meal-target-share" aria-busy={stale}>
        {data.limitations.map((l) => l.label).join(' ')}
      </Text>
    );
  }
  return (
    <Stack
      gap="xs"
      data-testid="meal-target-share"
      aria-busy={loading || stale}
      aria-hidden={loading || undefined}
      style={loading ? { visibility: 'hidden' } : undefined}
    >
      <Group justify="space-between" gap="xs">
        {/* O título longo, invisível, reserva a largura: a legenda quebra igual nos dois estados. */}
        <Box display="grid">
          <Text size="sm" fw={600} c="var(--mf-ink)" style={{ gridArea: '1 / 1' }} data-testid="medidores-titulo">
            {empty ? TITULO_SEM_REFEICAO : TITULO}
          </Text>
          {empty && (
            <Text size="sm" fw={600} style={{ gridArea: '1 / 1', visibility: 'hidden' }} aria-hidden>
              {TITULO}
            </Text>
          )}
        </Box>
        <Group gap="sm">
          <LegendItem color={colors.compare} label="Já consumido no dia" />
          <LegendItem color={colors.primary} label="Esta refeição" hidden={empty} />
        </Group>
      </Group>
      <SimpleGrid cols={{ base: 2, md: 4 }} spacing="md" verticalSpacing="sm">
        {data.rows.map((row) => (
          <Meter key={row.field} row={row} empty={empty} stale={stale} />
        ))}
      </SimpleGrid>
    </Stack>
  );
}
