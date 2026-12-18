'use client';

import { Alert, Badge, Box, Group, Progress, Skeleton, Stack, Table, Text, Tooltip, UnstyledButton } from '@mantine/core';
import { useMediaQuery } from '@mantine/hooks';
import { useQuery } from '@tanstack/react-query';

import {
  buildCyclesPayload,
  comparisonFor,
  cycleSummarySegments,
  levelColor,
  rotatingItems,
  rotatingRowIndexes,
} from '@/lib/cycle-similarity-view';
import { fetchCycleSimilarity } from '@/lib/exercise-redundancy-api';
import type { SlotState } from '@/lib/workout-plan-template-form';
import type { SlotItemAlternative } from '@/lib/workout-plan-templates-types';

import {
  NO_PROFILE_LABEL,
  NO_VARIATION_LABEL,
  PROFILE_UNAVAILABLE_LABEL,
  SUGGESTED_PROFILE_LABEL,
  buildWeeksCompare,
  defaultDayIndex,
  sameProfileText,
  type ResistanceInfo,
  type WeekCell,
} from './compareWeeksModel';
import { dayLabel } from './weekOverviewModel';

export type CompareWeeksProps = {
  draftSlots: SlotState[];
  /** Nº de semanas da rotação (mesmo máximo do seletor de semana). */
  weeks: number;
  exerciseName?: (pair: SlotItemAlternative) => string | null | undefined;
  movement?: (pair: SlotItemAlternative) => string | null | undefined;
  resistance?: (pair: SlotItemAlternative) => ResistanceInfo | undefined;
  muscleGroupNameById?: ReadonlyMap<number, string>;
  /** Consulta dos pares (equipment-exercises) pendente ou com falha: não afirmar "Sem perfil". */
  pairsLoading?: boolean;
  pairsError?: boolean;
  /** localId do dia escolhido; null = primeiro dia com itens. */
  day: string | null;
  onDayChange: (localId: string) => void;
};

const STICKY = { position: 'sticky', left: 0, zIndex: 1, background: 'var(--mf-card)' } as const;

function Cell({ cell }: { cell: WeekCell }) {
  const same = sameProfileText(cell.sameProfileWeeks);
  const p = cell.profile;
  return (
    <Stack gap={2}>
      <Text size="sm" c="var(--mf-ink)" style={{ overflowWrap: 'anywhere' }}>
        {cell.title}
        {cell.note && (
          <Text span size="xs" c="dimmed" fs="italic">
            {' '}
            ({cell.note})
          </Text>
        )}
      </Text>
      {cell.summary && (
        <Text size="xs" c="var(--mf-ink-2)">
          {cell.summary}
        </Text>
      )}
      {p && (
        <Group gap={4} wrap="wrap">
          <Text size="xs" c={p.kind === 'profile' ? 'var(--mf-ink)' : 'var(--mf-ink-2)'}>
            {p.kind === 'profile' ? p.label : p.kind === 'none' ? NO_PROFILE_LABEL : PROFILE_UNAVAILABLE_LABEL}
          </Text>
          {p.kind === 'profile' && p.suggested && (
            <Badge size="xs" color="gray" variant="outline">
              {SUGGESTED_PROFILE_LABEL}
            </Badge>
          )}
          {same && (
            <Badge size="xs" color="orange" variant="light" title={`Mesmo perfil que ${same.slice(2)}`}>
              mesmo perfil {same}
            </Badge>
          )}
        </Group>
      )}
    </Stack>
  );
}

export function CompareWeeks(props: CompareWeeksProps) {
  const { draftSlots } = props;
  const found = draftSlots.findIndex((s) => s.localId === props.day);
  const dayIndex = found >= 0 ? found : defaultDayIndex(draftSlots);
  const day = draftSlots[dayIndex];
  const weeks = Array.from({ length: Math.max(1, props.weeks) }, (_, i) => i + 1);

  // Semelhança entre ciclos (#519): só desktop; nível, rótulo e motivos vêm da API. Falha = tabela sem barras.
  const rowItemIdx = rotatingRowIndexes(day?.items ?? []);
  const payload = buildCyclesPayload(rotatingItems(draftSlots, day?.localId ?? null), props.weeks);
  const isDesktop = useMediaQuery('(min-width: 48em)');
  const simEnabled = !!isDesktop && !!day && payload.items.length > 0 && payload.cycle_length > 1;
  const sim = useQuery({
    queryKey: ['cycle-similarity', payload],
    queryFn: ({ signal }) => fetchCycleSimilarity(payload, signal),
    enabled: simEnabled,
    staleTime: 30_000,
  });
  const simData = simEnabled ? sim.data : undefined;

  return (
    <Group align="flex-start" wrap="wrap" gap="lg" data-testid="compare-weeks">
      <Stack gap={6} w={{ base: '100%', sm: 200 }} role="radiogroup" aria-label="Dia a comparar" data-testid="compare-weeks-day-select">
        <Text size="sm" fw={600} c="var(--mf-ink)">
          Escolha o dia
        </Text>
        {draftSlots.map((s, i) => {
          const on = i === dayIndex;
          return (
            <UnstyledButton
              key={s.localId}
              role="radio"
              aria-checked={on}
              onClick={() => props.onDayChange(s.localId)}
              p="xs"
              style={{ border: `1px solid ${on ? 'var(--mf-accent)' : 'var(--mf-border-input)'}`, borderRadius: 6 }}
            >
              <Group gap="xs" wrap="nowrap">
                <Text span aria-hidden c={'var(--mf-accent)'} w={14}>
                  {on ? '✓' : ''}
                </Text>
                <Text size="sm" c="var(--mf-ink)">
                  {dayLabel(i)} {s.name}
                </Text>
              </Group>
            </UnstyledButton>
          );
        })}
      </Stack>

      <Stack gap="sm" style={{ flex: 1, minWidth: 260 }}>
        {props.pairsError ? (
          <Alert color="red" role="alert">
            Não foi possível carregar os exercícios e perfis de resistência. Tente de novo.
          </Alert>
        ) : props.pairsLoading ? (
          <Skeleton height={140} role="status" aria-label="Carregando exercícios e perfis de resistência" />
        ) : !day || day.items.length === 0 ? (
          <Text size="sm" c="var(--mf-ink-2)">
            {draftSlots.length === 0 ? 'O Modelo ainda não tem dias.' : 'Dia sem exercícios.'}
          </Text>
        ) : (
          (() => {
            const rows = buildWeeksCompare({
              items: day.items,
              weeks: weeks.length,
              exerciseName: props.exerciseName,
              movement: props.movement,
              resistance: props.resistance,
              muscleGroupNameById: props.muscleGroupNameById,
            });
            return (
              <>
                <Table.ScrollContainer minWidth={220 + weeks.length * 220}>
                  <Table
                    withRowBorders
                    data-testid="compare-weeks-table"
                    aria-describedby="compare-weeks-legend"
                    aria-label={`${dayLabel(dayIndex)} ${day.name} por semana`}
                  >
                    <Table.Thead>
                      <Table.Tr>
                        <Table.Th scope="col" style={STICKY}>
                          Posição
                        </Table.Th>
                        {weeks.map((w) => (
                          <Table.Th key={w} scope="col">
                            Ciclo {w}
                          </Table.Th>
                        ))}
                      </Table.Tr>
                    </Table.Thead>
                    <Table.Tbody>
                      {rows.map((r, ri) => (
                        <Table.Tr key={r.key} data-testid={`compare-weeks-row-${r.position}`} data-no-variation={r.noVariation || undefined}>
                          <Table.Th scope="row" style={{ ...STICKY, fontWeight: 500, minWidth: 160 }}>
                            <Stack gap={2}>
                              <Text size="sm" fw={600} c="var(--mf-ink)">
                                Posição {r.position}
                              </Text>
                              {r.movement && (
                                <Text size="xs" c="var(--mf-ink-2)">
                                  {r.movement}
                                </Text>
                              )}
                              {r.noVariation && (
                                <Badge size="xs" color="gray" variant="light">
                                  {NO_VARIATION_LABEL}
                                </Badge>
                              )}
                            </Stack>
                          </Table.Th>
                          {r.cells.map((c) => {
                            const cmp = simData && c.week >= 2 ? comparisonFor(simData, rowItemIdx[ri] ?? null, c.week) : undefined;
                            return (
                              <Table.Td
                                key={c.week}
                                data-testid={`compare-weeks-cell-${r.position}-${c.week}`}
                                data-same-profile={c.sameProfileWeeks.length ? c.sameProfileWeeks.join(',') : undefined}
                                style={{
                                  position: 'relative',
                                  ...(c.sameProfileWeeks.length ? { background: 'color-mix(in srgb, var(--mf-accent) 12%, transparent)' } : {}),
                                }}
                              >
                                {cmp && (
                                  <Tooltip
                                    multiline
                                    w={260}
                                    label={
                                      <Stack gap={2}>
                                        <Text size="xs" fw={600}>
                                          C{c.week} × C1: {cmp.display_label}
                                        </Text>
                                        {cmp.reasons.map((x) => (
                                          <Text key={x.code} size="xs">
                                            · {x.label}
                                          </Text>
                                        ))}
                                      </Stack>
                                    }
                                  >
                                    <Box
                                      tabIndex={0}
                                      role="img"
                                      aria-label={`Semelhança com o C1: ${cmp.display_label}`}
                                      data-testid={`compare-weeks-similarity-${r.position}-${c.week}`}
                                      data-level={cmp.display_level}
                                      style={{
                                        position: 'absolute',
                                        left: 0,
                                        top: 0,
                                        bottom: 0,
                                        width: 6,
                                        cursor: 'help',
                                        background: `var(--mantine-color-${levelColor(cmp.display_level)}-6)`,
                                      }}
                                    />
                                  </Tooltip>
                                )}
                                <Cell cell={c} />
                              </Table.Td>
                            );
                          })}
                        </Table.Tr>
                      ))}
                      {simEnabled && !sim.isError && (
                        <Table.Tr data-testid="compare-weeks-similarity-summary">
                          <Table.Th scope="row" style={{ ...STICKY, fontWeight: 500 }}>
                            <Text size="sm" fw={600} c="var(--mf-ink)">
                              Similaridade × C1
                            </Text>
                          </Table.Th>
                          {weeks.map((w) => (
                            <Table.Td key={w}>
                              {w < 2 ? null : !simData ? (
                                <Skeleton height={16} aria-label="Carregando semelhança entre ciclos" />
                              ) : (
                                <Progress.Root size="lg" aria-label={`Semelhança C${w} × C1`}>
                                  {cycleSummarySegments(simData, w).map((s) => (
                                    <Tooltip key={s.level} label={`${s.label}: ${s.count}`}>
                                      <Progress.Section value={s.percent} color={s.color}>
                                        <Progress.Label>{s.count}</Progress.Label>
                                      </Progress.Section>
                                    </Tooltip>
                                  ))}
                                </Progress.Root>
                              )}
                            </Table.Td>
                          ))}
                        </Table.Tr>
                      )}
                    </Table.Tbody>
                  </Table>
                </Table.ScrollContainer>
                {simEnabled && sim.isError && (
                  <Text size="xs" c="var(--mf-ink-2)" role="status" data-testid="compare-weeks-similarity-error">
                    Semelhança entre ciclos indisponível no momento.
                  </Text>
                )}
                <Text size="xs" c="var(--mf-ink-2)" id="compare-weeks-legend" data-testid="compare-weeks-legend">
                  Exercício da opção planejada em cada ciclo da rotação, séries planejadas e perfil de resistência.
                  Laranja e selo &quot;mesmo perfil = C1&quot; = mesmo perfil de resistência que o ciclo indicado (é
                  informação, não erro). &quot;{SUGGESTED_PROFILE_LABEL}&quot; = perfil ainda não revisado.
                  &quot;{NO_VARIATION_LABEL}&quot; = mesmo exercício em todos os ciclos. &quot;{NO_PROFILE_LABEL}&quot; = par sem
                  perfil cadastrado.
                </Text>
              </>
            );
          })()
        )}
      </Stack>
    </Group>
  );
}
