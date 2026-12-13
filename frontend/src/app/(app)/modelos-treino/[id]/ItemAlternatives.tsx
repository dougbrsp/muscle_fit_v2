'use client';

import { useId, useState } from 'react';
import { ActionIcon, Badge, Button, Collapse, Group, Paper, ScrollArea, Select, Stack, Text } from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { IconArrowLeft, IconArrowRight, IconTrash } from '@tabler/icons-react';
import type { EquipmentExerciseLink } from '@/lib/equipment-exercises-types';
import {
  MAX_ALTERNATIVE_OPTIONS,
  OPTION_PARAM_FIELDS,
  optionForWeek,
  optionParams,
  setOptionParam,
  type OptionParamField,
} from '@/lib/alternative-rotation';
import { MEASURE_LIMITS, MEASURE_VALUES, normalizeMeasure } from '@/lib/set-measures';
import {
  addOptionPatch,
  canAddOption,
  itemOptions,
  MEASURE_SELECT_DATA,
  moveOptionPatch,
  removeOptionPatch,
  type ItemState,
} from '@/lib/workout-plan-template-form';
import type { SlotItemAlternative, SlotItemOptionParams } from '@/lib/workout-plan-templates-types';
import { BRAND } from '@/theme';
import { BlurCommitNumberInput, BlurCommitTextInput } from './BlurCommitInputs';
import { ITEM_INPUT_LIMITS } from './itemEditFormModel';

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

/** "Ciclo 1: A · Ciclo 2: B"; só com mais de uma opção. A ordem vem de `optionForWeek`. */
export function rotationSequenceText(names: string[]): string | null {
  if (names.length < 2) return null;
  return names
    .map((_, i) => `Ciclo ${i + 1}: ${names[optionForWeek(names.length, i + 1) - 1] ?? names[0]}`)
    .join(' · ');
}

const NO_DURATION_MEASURES = MEASURE_SELECT_DATA.filter((m) => m.value !== MEASURE_VALUES.duration);

/**
 * Patch ao editar o parâmetro `field` da opção `option` (1-based; só >= 2 tem parâmetros). Vazio/inválido limpa e
 * volta a herdar do item. Trocar a medida limpa a janela quando a nova medida não é "máximo de repetições".
 */
export function optionParamPatch<F extends OptionParamField>(
  item: Pick<ItemState, 'alternatives' | 'measure'>,
  option: number,
  field: F,
  raw: number | string | null | undefined,
): Pick<ItemState, 'alternatives'> {
  const value = raw === '' || raw == null || (typeof raw === 'number' && Number.isNaN(raw)) ? null : raw;
  let alternatives = setOptionParam(item.alternatives, option - 1, field, value as SlotItemOptionParams[F]);
  if (field === 'measure' && value !== MEASURE_VALUES.max_reps) {
    alternatives = setOptionParam(alternatives, option - 1, 'time_window_seconds', null);
  }
  return { alternatives };
}

/** Patch do botão "Herdar do item": limpa todos os parâmetros próprios da opção `option` (1-based). */
export function inheritOptionPatch(item: Pick<ItemState, 'alternatives'>, option: number): Pick<ItemState, 'alternatives'> {
  return {
    alternatives: OPTION_PARAM_FIELDS.reduce(
      (alts, f) => setOptionParam(alts, option - 1, f, null),
      item.alternatives ?? [],
    ),
  };
}

/** Aplica o patch; `null` = a ação mudaria a prescrição de outro exercício da rotação (#507): avisa e não aplica. */
function applyOrWarn(patch: Partial<ItemState> | null, onUpdate: (p: Partial<ItemState>) => void) {
  if (patch) onUpdate(patch);
  else {
    notifications.show({
      color: 'yellow',
      message:
        'Não dá para mover/remover esta opção sem mudar a prescrição de outro exercício. Ajuste os parâmetros das opções e tente de novo.',
    });
  }
}

const inheritedText = (v: unknown) => `herda do item: ${v ?? '—'}`;

/** Bloco recolhível "Parâmetros desta opção" (#507) das opções 2 e 3; reps seguem vindo da progressão. */
function OptionParams({ item, option, onUpdate }: { item: ItemState; option: number; onUpdate: (p: Partial<ItemState>) => void }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const own = optionParams(item, option - 1);
  const effMeasure = normalizeMeasure(own.measure ?? item.measure);
  const set = (field: OptionParamField, raw: number | string | null | undefined) => onUpdate(optionParamPatch(item, option, field, raw));
  const inheritedMeasure = MEASURE_SELECT_DATA.find((m) => m.value === normalizeMeasure(item.measure))?.label;
  return (
    <Stack gap={4} data-testid="option-params">
      <Button
        size="compact-xs"
        variant="subtle"
        color="gray"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((v) => !v)}
        style={{ alignSelf: 'flex-start' }}
      >
        Parâmetros desta opção{Object.keys(own).length > 0 ? ' •' : ''}
      </Button>
      <Collapse in={open} id={id}>
        <Stack gap="xs">
          <Text size="xs" c={BRAND.textMuted}>
            O número de repetições vem da progressão.
          </Text>
          <BlurCommitNumberInput
            size="xs"
            label="Séries"
            aria-label={`Séries da opção ${option}`}
            placeholder={inheritedText(item.sets_count)}
            value={own.sets_count ?? undefined}
            onCommit={(v) => set('sets_count', typeof v === 'number' ? v : null)}
            {...ITEM_INPUT_LIMITS.workSets}
          />
          <BlurCommitTextInput
            size="xs"
            label="RPE"
            aria-label={`RPE da opção ${option}`}
            placeholder={inheritedText(item.rpe_target)}
            value={own.rpe_target ?? ''}
            onCommit={(v) => set('rpe_target', v.trim() || null)}
          />
          <BlurCommitNumberInput
            size="xs"
            label="Descanso (s)"
            aria-label={`Descanso (s) da opção ${option}`}
            placeholder={inheritedText(item.rest_seconds)}
            value={own.rest_seconds ?? undefined}
            onCommit={(v) => set('rest_seconds', typeof v === 'number' ? v : null)}
            {...ITEM_INPUT_LIMITS.restSeconds}
          />
          <Select
            size="xs"
            label="Medida"
            aria-label={`Medida da opção ${option}`}
            placeholder={inheritedText(inheritedMeasure)}
            data={normalizeMeasure(own.measure) === MEASURE_VALUES.duration ? MEASURE_SELECT_DATA : NO_DURATION_MEASURES}
            value={own.measure != null ? normalizeMeasure(own.measure) : null}
            clearable
            onChange={(v) => set('measure', v)}
          />
          {effMeasure === MEASURE_VALUES.max_reps && (
            <BlurCommitNumberInput
              size="xs"
              label="Janela (s, opcional)"
              aria-label={`Janela (s, opcional) da opção ${option}`}
              placeholder={own.measure != null ? 'livre' : inheritedText(item.time_window_seconds ?? 'livre')}
              value={own.time_window_seconds ?? undefined}
              onCommit={(v) => set('time_window_seconds', typeof v === 'number' ? v : null)}
              min={MEASURE_LIMITS.timeWindowSecondsMin}
              max={MEASURE_LIMITS.timeWindowSecondsMax}
              allowDecimal={false}
            />
          )}
          <Button
            size="compact-xs"
            variant="subtle"
            disabled={Object.keys(own).length === 0}
            onClick={() => onUpdate(inheritOptionPatch(item, option))}
            style={{ alignSelf: 'flex-start' }}
          >
            Herdar do item
          </Button>
        </Stack>
      </Collapse>
    </Stack>
  );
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
            Uma posição, até {MAX_ALTERNATIVE_OPTIONS} opções, uma opção por ciclo. A cada ciclo a ficha usa uma opção,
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
                            onClick={() => applyOrWarn(moveOptionPatch(item, n, -1), onUpdate)}
                            aria-label={`Mover opção ${n} para a esquerda`}
                          >
                            <IconArrowLeft size={16} />
                          </ActionIcon>
                          <ActionIcon
                            variant="subtle"
                            color="gray"
                            size={44}
                            disabled={!st.canRight}
                            onClick={() => applyOrWarn(moveOptionPatch(item, n, 1), onUpdate)}
                            aria-label={`Mover opção ${n} para a direita`}
                          >
                            <IconArrowRight size={16} />
                          </ActionIcon>
                          {st.canRemove && (
                            <ActionIcon
                              variant="subtle"
                              color="red"
                              size={44}
                              onClick={() => applyOrWarn(removeOptionPatch(item, n), onUpdate)}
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
                      {n >= 2 && <OptionParams item={item} option={n} onUpdate={onUpdate} />}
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
