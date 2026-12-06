'use client';

import { Alert, Badge, Group, Skeleton, Stack, Table, Text, Title, UnstyledButton } from '@mantine/core';

import type { MethodologyVolumeEvaluation } from '@/lib/methodology-volume-types';
import type { SlotState } from '@/lib/workout-plan-template-form';
import type { SlotItemAlternative } from '@/lib/workout-plan-templates-types';
import { BRAND } from '@/theme';

import { buildCompare, buildDayList, normalizePair, orderPair, togglePair, type CompareSlot, type ComparePair } from './compareDaysModel';

export type CompareDaysProps = {
  evaluation: MethodologyVolumeEvaluation | null | undefined;
  isLoading: boolean;
  isError: boolean;
  volumeMode: string;
  slots: CompareSlot[];
  groupNames?: Record<number, string>;
  /** Rascunho em tela (mesmo da Semana); a lista de exercícios não depende do volume. */
  draftSlots: SlotState[];
  rotationWeek: number;
  exerciseName?: (pair: SlotItemAlternative) => string | null | undefined;
  muscleGroupNameById?: ReadonlyMap<number, string>;
  selectedPair: ComparePair | null;
  onSelectedPairChange: (pair: ComparePair) => void;
};

export function CompareDays(props: CompareDaysProps) {
  const { slots, selectedPair, onSelectedPairChange } = props;
  const pair = normalizePair(selectedPair, slots);
  const state = buildCompare({ ...props, pair });
  const shown = pair ? orderPair(pair) : null;
  const nameOf = (seq: number) => {
    const i = slots.findIndex((s) => s.sequence === seq);
    return i >= 0 ? `D${i + 1} ${slots[i].name}` : `Dia ${seq}`;
  };

  return (
    <Group align="flex-start" wrap="wrap" gap="lg" data-testid="compare-days">
      <Stack gap={6} w={{ base: '100%', sm: 200 }} role="group" aria-label="Dias a comparar">
        <Text size="sm" fw={600} c={BRAND.textPrimary}>
          Escolha 2 dias
        </Text>
        {slots.map((s, i) => {
          const idx = shown ? shown.indexOf(s.sequence) : -1;
          const on = idx >= 0;
          return (
            <UnstyledButton
              key={s.sequence}
              role="checkbox"
              aria-checked={on}
              disabled={!pair}
              onClick={() => pair && onSelectedPairChange(togglePair(pair, s.sequence))}
              p="xs"
              style={{ border: `1px solid ${on ? BRAND.orange : BRAND.border}`, borderRadius: 6 }}
            >
              <Group gap="xs" wrap="nowrap">
                <Text span aria-hidden c={BRAND.orange} w={14}>
                  {on ? '✓' : ''}
                </Text>
                <Text size="sm" c={BRAND.textPrimary}>
                  D{i + 1} {s.name}
                </Text>
                {on && (
                  <Badge size="xs" variant="outline" color="orange" ml="auto">
                    {idx === 0 ? 'A' : 'B'}
                  </Badge>
                )}
              </Group>
            </UnstyledButton>
          );
        })}
      </Stack>

      <Stack gap="sm" style={{ flex: 1, minWidth: 260 }}>
        {shown && (
          <Title order={4} c={BRAND.textPrimary}>
            {nameOf(shown[0])} × {nameOf(shown[1])}
          </Title>
        )}
        {shown && (
          <Group align="flex-start" wrap="wrap" gap="lg" data-testid="compare-exercise-lists">
            {shown.map((seq) => {
              const rows = buildDayList({
                items: props.draftSlots[seq - 1]?.items ?? [],
                week: props.rotationWeek,
                exerciseName: props.exerciseName,
                muscleGroupNameById: props.muscleGroupNameById,
              });
              return (
                <Stack key={seq} gap={4} style={{ flex: '1 1 260px', minWidth: 0 }}>
                  <Text size="sm" fw={600} c={BRAND.textPrimary} id={`compare-list-${seq}`}>
                    {nameOf(seq)}
                  </Text>
                  {rows.length === 0 ? (
                    <Text size="sm" c={BRAND.textMuted}>
                      Dia sem exercícios.
                    </Text>
                  ) : (
                    <ol
                      aria-labelledby={`compare-list-${seq}`}
                      style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 6 }}
                    >
                      {rows.map((r) => (
                        <li key={r.key} style={{ display: 'flex', gap: 8, minWidth: 0 }}>
                          <Text size="sm" c={BRAND.textMuted} w={18} style={{ flexShrink: 0 }}>
                            {r.number}
                          </Text>
                          <Text size="sm" c={BRAND.textPrimary} style={{ flex: 1, minWidth: 0, overflowWrap: 'anywhere' }}>
                            {r.title}
                            {r.note && (
                              <Text span size="xs" c="dimmed" fs="italic">
                                {' '}
                                ({r.note})
                              </Text>
                            )}
                            {r.rotation && (
                              <Text span size="xs" c="dimmed">
                                {' '}
                                · {r.rotation}
                              </Text>
                            )}
                          </Text>
                          {r.summary && (
                            <Text size="sm" c={BRAND.textMuted} style={{ flexShrink: 0, whiteSpace: 'nowrap' }}>
                              {r.summary}
                            </Text>
                          )}
                        </li>
                      ))}
                    </ol>
                  )}
                </Stack>
              );
            })}
          </Group>
        )}
        {state.kind === 'loading' && <Skeleton height={140} aria-label="Carregando comparação" />}
        {state.kind === 'error' && (
          <Alert color="red" role="alert">
            Não foi possível carregar o volume por dia. Tente de novo.
          </Alert>
        )}
        {state.kind === 'unavailable' && (
          <Alert color="gray">
            {state.reason === 'percent_budget'
              ? 'Indisponível: o Modelo por % de orçamento não tem séries diretas por dia.'
              : state.reason === 'few_slots'
                ? 'Indisponível: o Modelo precisa de pelo menos 2 dias.'
                : 'Indisponível: sem dados de volume para este rascunho.'}
          </Alert>
        )}
        {state.kind === 'ready' && shown && (
          <>
            {state.rows.length === 0 ? (
              <Text size="sm" c={BRAND.textMuted}>
                Nenhum grupo com séries diretas nestes dois dias.
              </Text>
            ) : (
              <Table.ScrollContainer minWidth={300}>
                <Table withRowBorders>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Grupo muscular</Table.Th>
                      <Table.Th>{nameOf(shown[0])}</Table.Th>
                      <Table.Th>{nameOf(shown[1])}</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {state.rows.map((r) => (
                      <Table.Tr key={r.groupId} style={r.both ? { background: 'rgba(255,149,0,0.12)' } : undefined}>
                        <Table.Td>
                          <Group gap="xs">
                            {r.groupName}
                            {r.both && (
                              <Badge size="xs" color="orange" variant="light">
                                nos dois dias
                              </Badge>
                            )}
                          </Group>
                        </Table.Td>
                        <Table.Td>{r.a ?? '—'}</Table.Td>
                        <Table.Td>{r.b ?? '—'}</Table.Td>
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              </Table.ScrollContainer>
            )}
            <Text size="xs" c={BRAND.textMuted}>
              Séries diretas por dia, como calculadas pela metodologia. Laranja = grupo trabalhado nos dois dias (é
              informação, não erro).
              {(!state.evaluatedA || !state.evaluatedB) &&
                ' "—" = dia fora do ciclo avaliado pela metodologia (sem dado).'}
            </Text>
            <Text size="xs" c={BRAND.textMuted}>
              Séries indiretas por dia não fornecidas pela metodologia.
            </Text>
          </>
        )}
      </Stack>
    </Group>
  );
}
