'use client';

import {
  Alert,
  Badge,
  Button,
  Group,
  Pill,
  SegmentedControl,
  Skeleton,
  Stack,
  Table,
  Text,
  Title,
  UnstyledButton,
} from '@mantine/core';
import { IconPencil } from '@tabler/icons-react';

import type { MethodologyVolumeEvaluation } from '@/lib/methodology-volume-types';
import type { SlotState } from '@/lib/workout-plan-template-form';
import type { SlotItemAlternative } from '@/lib/workout-plan-templates-types';
import { BRAND } from '@/theme';

import {
  buildCompare,
  buildDayList,
  buildMovementCompare,
  orderPair,
  removeFromPair,
  togglePair,
  type CompareSlot,
  type ComparePair,
  type MovementEntry,
} from './compareDaysModel';
import type { ResistanceInfo } from './compareWeeksModel';
import { CompareWeeks } from './CompareWeeks';
import { CycleSimilarityChart } from './CycleSimilarityChart';

export type CompareView = 'movimento' | 'musculo';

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
  /** Escolha já resolvida pelo builder (`compareSelection`): 0 a 2 dias; null com menos de 2 slots. */
  selectedPair: number[] | null;
  onSelectedPairChange: (pair: number[]) => void;
  /** "Editar este dia" (#494): o builder troca para a Semana e leva até o dia. */
  onEditDay?: (sequence: number) => void;
  /** Padrão de movimento pronto (API) do par da opção da semana; null = sem classificação. */
  movement?: (pair: SlotItemAlternative) => string | null | undefined;
  /** Consulta dos padrões (equipment-exercises) pendente ou com falha: não afirmar "Sem classificação". */
  movementLoading?: boolean;
  movementError?: boolean;
  view: CompareView;
  onViewChange: (view: CompareView) => void;
  /** Nº de semanas da rotação (Entre semanas). */
  rotationWeeks: number;
  /** Perfil de resistência pronto (API) do par; undefined = par fora dos dados carregados. */
  resistance?: (pair: SlotItemAlternative) => ResistanceInfo | undefined;
  mode: CompareMode;
  onModeChange: (mode: CompareMode) => void;
  /** localId do dia escolhido em Entre semanas; null = primeiro dia com itens. */
  weeksDay: string | null;
  onWeeksDayChange: (localId: string) => void;
};

export type CompareMode = 'semanas' | 'dias';

export function CompareDays(props: CompareDaysProps) {
  const { mode } = props;
  return (
    <Stack gap="md">
      <SegmentedControl
        aria-label="Modo do Comparar"
        data-testid="compare-mode-toggle"
        value={mode}
        onChange={(v) => props.onModeChange(v as CompareMode)}
        data={[
          { value: 'semanas', label: 'Entre ciclos' },
          { value: 'dias', label: 'Entre dias' },
        ]}
        style={{ alignSelf: 'flex-start' }}
      />
      {mode === 'semanas' ? (
        <>
          <CompareWeeks
            draftSlots={props.draftSlots}
            weeks={props.rotationWeeks}
            exerciseName={props.exerciseName}
            movement={props.movement}
            resistance={props.resistance}
            muscleGroupNameById={props.muscleGroupNameById}
            pairsLoading={props.movementLoading}
            pairsError={props.movementError}
            day={props.weeksDay}
            onDayChange={props.onWeeksDayChange}
          />
          <CycleSimilarityChart
            draftSlots={props.draftSlots}
            day={props.weeksDay}
            rotationWeeks={props.rotationWeeks}
            exerciseName={props.exerciseName}
          />
        </>
      ) : (
        <CompareBetweenDays {...props} />
      )}
    </Stack>
  );
}

function MovementCell({ entries }: { entries: MovementEntry[] }) {
  if (entries.length === 0) return <>—</>;
  return (
    <Stack gap={2}>
      {entries.map((e) => (
        <Text key={e.key} size="sm" c={BRAND.textPrimary} style={{ overflowWrap: 'anywhere' }}>
          {e.title}
          {e.note && (
            <Text span size="xs" c="dimmed" fs="italic">
              {' '}
              ({e.note})
            </Text>
          )}
          {e.summary && (
            <Text span size="sm" c={BRAND.textMuted}>
              {' '}
              · {e.summary}
            </Text>
          )}
          {e.rotation && (
            <Text span size="xs" c="dimmed">
              {' '}
              · {e.rotation}
            </Text>
          )}
        </Text>
      ))}
    </Stack>
  );
}

function EditDayButton({ sequence, name, onEditDay }: { sequence: number; name: string; onEditDay?: (sequence: number) => void }) {
  if (!onEditDay) return null;
  return (
    <Button
      size="compact-xs"
      variant="subtle"
      color="brand"
      leftSection={<IconPencil size={12} />}
      aria-label={`Editar este dia: ${name}`}
      onClick={() => onEditDay(sequence)}
    >
      Editar este dia
    </Button>
  );
}

function CompareBetweenDays(props: CompareDaysProps) {
  const { slots, selectedPair, onSelectedPairChange, onEditDay } = props;
  const selected = selectedPair ?? [];
  const pair: ComparePair | null = selected.length === 2 ? [selected[0], selected[1]] : null;
  const shown = pair ? orderPair(pair) : null;
  // Escolha parcial (chip removido): nada de números até haver 2 dias; com menos de 2 slots, o aviso de sempre.
  const state = shown || slots.length < 2 ? buildCompare({ ...props, pair }) : null;
  const chips = shown ?? selected;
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
          const idx = chips.indexOf(s.sequence);
          const on = idx >= 0;
          return (
            <UnstyledButton
              key={s.sequence}
              role="checkbox"
              aria-checked={on}
              disabled={slots.length < 2}
              onClick={() => onSelectedPairChange(togglePair(selected, s.sequence))}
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
        {slots.length >= 2 && (
          <Group gap="xs" wrap="wrap" data-testid="compare-chips">
            {chips.map((seq, i) => (
              <Pill
                key={seq}
                size="md"
                withRemoveButton
                onRemove={() => onSelectedPairChange(removeFromPair(selected, seq))}
                removeButtonProps={{ 'aria-label': `Tirar ${nameOf(seq)} da comparação` }}
              >
                {i === 0 ? 'A' : 'B'}: {nameOf(seq)}
              </Pill>
            ))}
            {chips.length < 2 && (
              <Text size="sm" c={BRAND.textMuted}>
                {chips.length === 0 ? 'Escolha 2 dias na lista para comparar.' : 'Escolha mais um dia na lista para comparar.'}
              </Text>
            )}
          </Group>
        )}
        <Group justify="space-between" wrap="wrap" gap="sm">
          {shown && (
            <Title order={4} c={BRAND.textPrimary}>
              {nameOf(shown[0])} × {nameOf(shown[1])}
            </Title>
          )}
          <SegmentedControl
            size="xs"
            aria-label="Vista do Comparar"
            data-testid="compare-view-toggle"
            value={props.view}
            onChange={(v) => props.onViewChange(v as CompareView)}
            data={[
              { value: 'movimento', label: 'Por movimento' },
              { value: 'musculo', label: 'Por músculo' },
            ]}
          />
        </Group>
        <Text size="xs" c={BRAND.textMuted} data-testid="compare-view-help">
          Por movimento: os exercícios dos dois dias lado a lado, agrupados pelo padrão de movimento. Por músculo: a
          lista de exercícios de cada dia e as séries diretas por grupo muscular, como a metodologia calcula.
        </Text>
        {shown && props.view === 'movimento' && props.movementError && (
          <Alert color="red" role="alert">
            Não foi possível carregar os padrões de movimento dos exercícios. Tente de novo.
          </Alert>
        )}
        {shown && props.view === 'movimento' && !props.movementError && props.movementLoading && (
          <Skeleton height={140} aria-label="Carregando padrões de movimento" />
        )}
        {shown && props.view === 'movimento' && !props.movementError && !props.movementLoading && (() => {
          const rows = buildMovementCompare({
            itemsA: props.draftSlots[shown[0] - 1]?.items ?? [],
            itemsB: props.draftSlots[shown[1] - 1]?.items ?? [],
            week: props.rotationWeek,
            exerciseName: props.exerciseName,
            movement: props.movement,
            muscleGroupNameById: props.muscleGroupNameById,
          });
          if (rows.length === 0)
            return (
              <Text size="sm" c={BRAND.textMuted}>
                Os dois dias estão sem exercícios.
              </Text>
            );
          return (
            <>
              <Table.ScrollContainer minWidth={420}>
                <Table withRowBorders data-testid="compare-movement-table" aria-describedby="compare-movement-legend">
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th scope="col">Padrão de movimento</Table.Th>
                      {shown.map((seq) => (
                        <Table.Th key={seq} scope="col">
                          <Group gap={4} wrap="wrap">
                            {nameOf(seq)}
                            <EditDayButton sequence={seq} name={nameOf(seq)} onEditDay={onEditDay} />
                          </Group>
                        </Table.Th>
                      ))}
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {rows.map((r) => (
                      <Table.Tr
                        key={r.key}
                        data-testid={`compare-movement-row-${r.key}`}
                        data-both={r.both || undefined}
                        style={r.both ? { background: 'rgba(255,149,0,0.12)' } : undefined}
                      >
                        <Table.Th scope="row" style={{ fontWeight: 500 }}>
                          <Group gap="xs">
                            {r.label}
                            {r.both && (
                              <Badge size="xs" color="orange" variant="light">
                                nos dois dias
                              </Badge>
                            )}
                          </Group>
                        </Table.Th>
                        <Table.Td>
                          <MovementCell entries={r.a} />
                        </Table.Td>
                        <Table.Td>
                          <MovementCell entries={r.b} />
                        </Table.Td>
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              </Table.ScrollContainer>
              <Text size="xs" c={BRAND.textMuted} id="compare-movement-legend" data-testid="compare-movement-legend">
                Exercício da opção deste ciclo e séries planejadas. Laranja e selo &quot;nos dois dias&quot; = padrão
                presente nos dois dias (é informação, não erro nem redundância). &quot;—&quot; = padrão ausente no dia.
              </Text>
            </>
          );
        })()}
        {shown && props.view === 'musculo' && (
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
                  <Group gap={4} wrap="wrap">
                    <Text size="sm" fw={600} c={BRAND.textPrimary} id={`compare-list-${seq}`}>
                      {nameOf(seq)}
                    </Text>
                    <EditDayButton sequence={seq} name={nameOf(seq)} onEditDay={onEditDay} />
                  </Group>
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
        {state?.kind === 'loading' && <Skeleton height={140} aria-label="Carregando comparação" />}
        {state?.kind === 'error' && (
          <Alert color="red" role="alert">
            Não foi possível carregar o volume por dia. Tente de novo.
          </Alert>
        )}
        {state?.kind === 'unavailable' && (
          <Alert color="gray">
            {state.reason === 'percent_budget'
              ? 'Indisponível: o Modelo por % de orçamento não tem séries diretas por dia.'
              : state.reason === 'few_slots'
                ? 'Indisponível: o Modelo precisa de pelo menos 2 dias.'
                : 'Indisponível: sem dados de volume para este rascunho.'}
          </Alert>
        )}
        {state?.kind === 'ready' && shown && props.view === 'movimento' && (
          <Stack gap={2} data-testid="compare-muscle-summary">
            <Text size="xs" fw={600} c={BRAND.textPrimary}>
              Séries diretas por músculo ({nameOf(shown[0])} | {nameOf(shown[1])})
            </Text>
            {state.rows.length === 0 ? (
              <Text size="xs" c={BRAND.textMuted}>
                Nenhum grupo com séries diretas nestes dois dias.
              </Text>
            ) : (
              <Text size="xs" c={BRAND.textMuted}>
                {state.rows.map((r) => `${r.groupName} ${r.a ?? '—'} | ${r.b ?? '—'}`).join(' · ')}
                {(!state.evaluatedA || !state.evaluatedB) && ' ("—" = dia fora do ciclo avaliado, sem dado)'}
              </Text>
            )}
          </Stack>
        )}
        {state?.kind === 'ready' && shown && props.view === 'musculo' && (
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
