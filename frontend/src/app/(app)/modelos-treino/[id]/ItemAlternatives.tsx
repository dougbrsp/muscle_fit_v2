'use client';

import { ActionIcon, Badge, Group, Paper, ScrollArea, Select, Stack, Text } from '@mantine/core';
import { IconArrowLeft, IconArrowRight, IconTrash } from '@tabler/icons-react';
import type { EquipmentExerciseLink } from '@/lib/equipment-exercises-types';
import { MAX_ALTERNATIVE_OPTIONS, optionForWeek } from '@/lib/alternative-rotation';
import {
  addOptionPatch,
  canAddOption,
  itemOptions,
  moveOptionPatch,
  removeOptionPatch,
  type ItemState,
} from '@/lib/workout-plan-template-form';
import type { SlotItemAlternative } from '@/lib/workout-plan-templates-types';
import { BRAND } from '@/theme';

/** Encaixe da rolagem horizontal: vai no viewport do ScrollArea (o elemento que rola); os cartões têm `scrollSnapAlign`. */
export const OPTIONS_VIEWPORT_STYLE = { scrollSnapType: 'x proximity' } as const;

type OptionItem = Pick<ItemState, 'mapping_id' | 'equipment_id' | 'alternatives'>;

const same = (a: SlotItemAlternative, l: Pick<EquipmentExerciseLink, 'equipment_id' | 'exercise_id'>) =>
  a.equipment_id === l.equipment_id && a.mapping_id === l.exercise_id;

export function findPair(option: SlotItemAlternative, pairs: EquipmentExerciseLink[]): EquipmentExerciseLink | undefined {
  return pairs.find((p) => same(option, p));
}

export function pairExerciseName(p: EquipmentExerciseLink): string {
  return p.exercise_name || p.exercise_amazfit_name || `#${p.exercise_id}`;
}

export function pairLabel(p: EquipmentExerciseLink): string {
  return `${p.equipment_name} — ${pairExerciseName(p)}`;
}

/** Nome da opção; par fora do catálogo (inativo) vira aviso, sem quebrar. `loading`: catálogo ainda não chegou. */
export function optionLabel(
  option: SlotItemAlternative,
  pairs: EquipmentExerciseLink[],
  loading = false,
): { text: string; shortText: string; inactive: boolean } {
  const pair = findPair(option, pairs);
  if (pair) return { text: pairLabel(pair), shortText: pairExerciseName(pair), inactive: false };
  if (loading) return { text: 'Carregando…', shortText: 'Carregando…', inactive: false };
  const text = `Exercício inativo (#${option.mapping_id})`;
  return { text, shortText: text, inactive: true };
}

/** Estado dos botões da opção `option` (1-based) entre `count` opções. */
export function optionButtonsState(count: number, option: number) {
  return { canLeft: option > 1, canRight: option < count, canRemove: count > 1 };
}

/** Pares que ainda cabem como nova opção (vazio sem vaga ou sem par fixo). */
export function availablePairs(item: OptionItem, pairs: EquipmentExerciseLink[]): EquipmentExerciseLink[] {
  return pairs.filter((p) => canAddOption(item, { mapping_id: p.exercise_id, equipment_id: p.equipment_id }));
}

/** "Semana 1: A · Semana 2: B"; só com mais de uma opção. A ordem vem de `optionForWeek`. */
export function rotationSequenceText(names: string[]): string | null {
  if (names.length < 2) return null;
  return names
    .map((_, i) => `Semana ${i + 1}: ${names[optionForWeek(names.length, i + 1) - 1] ?? names[0]}`)
    .join(' · ');
}

type Props = {
  item: ItemState;
  pairs: EquipmentExerciseLink[];
  pairsLoading?: boolean;
  onUpdate: (patch: Partial<ItemState>) => void;
};

export function ItemAlternatives({ item, pairs, pairsLoading = false, onUpdate }: Props) {
  const options = itemOptions(item);
  if (options.length === 0) return null; // sem par fixo: nada a oferecer
  const labels = options.map((o) => optionLabel(o, pairs, pairsLoading));
  const available = availablePairs(item, pairs);
  const canAdd = options.length < MAX_ALTERNATIVE_OPTIONS && available.length > 0;
  const sequence = rotationSequenceText(labels.map((l) => l.shortText));
  return (
    <Stack gap={4} data-testid="item-alternatives">
      {options.length > 1 && (
        <>
          <Text size="xs" c={BRAND.textMuted}>
            Uma posição, até {MAX_ALTERNATIVE_OPTIONS} opções, uma por semana. A cada semana a ficha usa uma opção,
            nesta ordem.
          </Text>
          <ScrollArea type="auto" offsetScrollbars scrollbarSize={6} viewportProps={{ style: OPTIONS_VIEWPORT_STYLE }}>
            <Group gap="xs" wrap="nowrap" pb={6} align="stretch">
              {options.map((o, i) => {
                const n = i + 1;
                const st = optionButtonsState(options.length, n);
                const label = labels[i];
                return (
                  <Paper
                    key={`${o.equipment_id}:${o.mapping_id}`}
                    withBorder
                    p="xs"
                    radius="sm"
                    style={{ flex: '0 0 auto', width: 220, scrollSnapAlign: 'start', borderColor: BRAND.border }}
                    data-testid="item-option"
                  >
                    <Stack gap={4}>
                      {/* wrap: badge (~64 px) + 3 botões de 44 px passam dos ~200 px úteis do cartão */}
                      <Group justify="space-between" wrap="wrap" gap={4}>
                        <Badge size="sm" variant="light" color="brand">
                          Opção {n}
                        </Badge>
                        <Group gap={2} wrap="nowrap">
                          <ActionIcon
                            variant="subtle"
                            color="gray"
                            size={44}
                            disabled={!st.canLeft}
                            onClick={() => onUpdate(moveOptionPatch(item, n, -1))}
                            aria-label={`Mover opção ${n} para a esquerda`}
                          >
                            <IconArrowLeft size={16} />
                          </ActionIcon>
                          <ActionIcon
                            variant="subtle"
                            color="gray"
                            size={44}
                            disabled={!st.canRight}
                            onClick={() => onUpdate(moveOptionPatch(item, n, 1))}
                            aria-label={`Mover opção ${n} para a direita`}
                          >
                            <IconArrowRight size={16} />
                          </ActionIcon>
                          {st.canRemove && (
                            <ActionIcon
                              variant="subtle"
                              color="red"
                              size={44}
                              onClick={() => onUpdate(removeOptionPatch(item, n))}
                              aria-label={`Remover opção ${n}`}
                            >
                              <IconTrash size={16} />
                            </ActionIcon>
                          )}
                        </Group>
                      </Group>
                      <Text size="xs" c={label.inactive ? 'red' : BRAND.textPrimary} style={{ overflowWrap: 'anywhere' }}>
                        {label.text}
                      </Text>
                    </Stack>
                  </Paper>
                );
              })}
            </Group>
          </ScrollArea>
          {sequence && (
            <Text size="xs" c={BRAND.textMuted} data-testid="rotation-sequence">
              {sequence}
            </Text>
          )}
        </>
      )}
      {canAdd && (
        <Select
          size="xs"
          searchable
          clearable={false}
          placeholder="Adicionar opção (mesmo grupo muscular)"
          aria-label="Adicionar opção a esta posição"
          data={available.map((p) => ({ value: `${p.equipment_id}:${p.exercise_id}`, label: pairLabel(p) }))}
          value={null}
          onChange={(v) => {
            if (!v) return;
            const [equipment_id, mapping_id] = v.split(':').map(Number);
            onUpdate(addOptionPatch(item, { equipment_id, mapping_id }));
          }}
          w="100%"
        />
      )}
    </Stack>
  );
}
