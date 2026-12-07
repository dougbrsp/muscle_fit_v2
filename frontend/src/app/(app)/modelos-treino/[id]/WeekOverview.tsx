'use client';

import { ActionIcon, Badge, Box, Button, Group, Menu, Paper, Stack, Text, Tooltip } from '@mantine/core';
import {
  IconAlertTriangle,
  IconArrowDown,
  IconArrowUp,
  IconPlus,
  IconRepeat,
  IconTrash,
} from '@tabler/icons-react';
import type { KeyboardEvent, ReactNode } from 'react';
import {
  safetyWarningsForItem,
  type ItemState,
  type SlotState,
} from '@/lib/workout-plan-template-form';
import type {
  SlotItemAlternative,
  TemplateSafetyWarning,
  WorkoutPlanTemplateItemKind,
} from '@/lib/workout-plan-templates-types';
import { EquipmentPhoto } from '@/components/EquipmentPhoto';
import { BRAND } from '@/theme';
import { SlotTotalTime } from './SlotTotalTime';
import {
  SHEET_RESOLVES_LABEL,
  dayLabel,
  equipmentThumb,
  itemKey,
  plannedOptionForWeek,
  prescriptionSummary,
  resolutionState,
  rotationBadgeText,
} from './weekOverviewModel';

export type WeekOverviewSelection = { key: string; slotLocalId: string; itemLocalId: string };

export type WeekOverviewProps = {
  /** Rascunho em tela, na ordem real do ciclo. */
  slots: SlotState[];
  /** Semana escolhida (1-based, já com clamp); só prévia. */
  rotationWeek: number;
  readOnly?: boolean;
  volumeMode: 'percent_budget' | 'equipment_series';
  /** `itemKey(slot.localId, item.localId)` do item selecionado, ou null. */
  selectedItemKey?: string | null;
  onSelectItem?: (selection: WeekOverviewSelection) => void;
  /** Nome do exercício do par; null/undefined = ainda carregando ou desconhecido (mostra "Exercício #id"). */
  exerciseName?: (pair: SlotItemAlternative) => string | null | undefined;
  /** Equipamento do par (foto e nome) vindo da query já carregada pelo builder; undefined = fallback. */
  equipmentInfo?: (pair: SlotItemAlternative) => { photo_url: string | null; equipment_name: string } | undefined;
  muscleGroupNameById?: ReadonlyMap<number, string>;
  /** Rótulo da técnica avançada (ex.: `getAdvancedTechniqueLabel`). */
  techniqueLabel?: (code: string) => string | null;
  safetyWarnings?: TemplateSafetyWarning[];
  /** Linha extra por item (avisos de fallback/redundância já existentes, quando houver fonte). */
  renderItemExtra?: (slot: SlotState, item: ItemState) => ReactNode;
  // Mesmas assinaturas dos handlers do builder.
  canAddSlot?: boolean;
  addSlotBlockedReason?: string;
  onAddSlot?: () => void;
  onRemoveSlot?: (localId: string) => void;
  onMoveSlot?: (localId: string, direction: -1 | 1) => void;
  onAddItem?: (slotLocalId: string, kind: WorkoutPlanTemplateItemKind) => void;
  onRemoveItem?: (slotLocalId: string, itemLocalId: string) => void;
  /** Reordena dentro do slot (o builder só tem drag: ligar a `arrayMove` do mesmo `setSlots`). */
  onMoveItem?: (slotLocalId: string, itemLocalId: string, direction: -1 | 1) => void;
};

const WRAP = { minWidth: 0, overflowWrap: 'anywhere' } as const;

function ItemRow(props: {
  slot: SlotState;
  slotIndex: number;
  item: ItemState;
  itemIndex: number;
  p: WeekOverviewProps;
}) {
  const { slot, slotIndex, item, itemIndex, p } = props;
  const planned = plannedOptionForWeek(item, p.rotationWeek);
  const state = resolutionState(item);
  const key = itemKey(slot.localId, item.localId);
  const selected = p.selectedItemKey === key;
  const groupName = item.muscle_group_id != null ? p.muscleGroupNameById?.get(item.muscle_group_id) : undefined;
  const pairName = (pair: SlotItemAlternative) => p.exerciseName?.(pair) || `Exercício #${pair.mapping_id}`;

  let title: string;
  if (state === 'cardio') title = 'Cardio';
  else if (state === 'resolved' && planned.pair) title = pairName(planned.pair);
  else if (state === 'sheet_resolves') title = groupName || 'Grupo não identificado';
  else title = 'Exercício não escolhido';

  const thumb = equipmentThumb(state, planned.pair, p.equipmentInfo);
  const summary = prescriptionSummary(item);
  const rotation = rotationBadgeText(planned);
  const technique = item.advanced_technique ? (p.techniqueLabel?.(item.advanced_technique) ?? item.advanced_technique) : null;
  const warnings = safetyWarningsForItem(p.safetyWarnings ?? [], slotIndex, itemIndex, item);
  const select = () => p.onSelectItem?.({ key, slotLocalId: slot.localId, itemLocalId: item.localId });
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.target !== e.currentTarget) return;
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      select();
    }
  };
  const label = [title, state === 'sheet_resolves' ? SHEET_RESOLVES_LABEL : null, summary].filter(Boolean).join(', ');

  return (
    <Group gap={4} wrap="nowrap" align="stretch" data-testid="week-item-row">
      <Box
        role="option"
        tabIndex={0}
        aria-selected={selected}
        aria-label={label}
        className="mantine-focus-auto"
        onClick={select}
        onKeyDown={onKeyDown}
        style={{
          flex: 1,
          minWidth: 0,
          cursor: 'pointer',
          borderRadius: 6,
          padding: '6px 8px',
          border: `1px solid ${selected ? BRAND.orange : 'transparent'}`,
          background: selected ? BRAND.bgSurface : 'transparent',
        }}
      >
        <Group gap="xs" wrap="nowrap" align="flex-start" justify="space-between">
          <Box
            data-testid="week-item-thumb"
            style={{ width: 40, height: 40, flexShrink: 0, display: 'flex', alignItems: 'center', justifyContent: 'center' }}
          >
            <EquipmentPhoto photoUrl={thumb.photoUrl} alt={thumb.alt} size={40} />
          </Box>
          <Stack gap={2} style={{ flex: 1, minWidth: 0 }}>
            <Text size="sm" fw={600} c={state === 'unset' ? 'dimmed' : BRAND.textPrimary} style={WRAP}>
              {title}
            </Text>
            {state === 'sheet_resolves' && (
              <Text size="xs" c="dimmed" fs="italic" style={WRAP}>
                {SHEET_RESOLVES_LABEL}
              </Text>
            )}
            {(rotation || technique || warnings.length > 0) && (
              <Group gap={4} wrap="wrap">
                {rotation && (
                  <Tooltip
                    withinPortal
                    label={`Opção planejada nesta semana. Alternativas: ${
                      planned.others.map(pairName).join(' · ') || '—'
                    }`}
                    multiline
                    maw={320}
                  >
                    <Badge size="xs" variant="light" color="brand" maw="100%" leftSection={<IconRepeat size={10} />}>
                      {rotation}
                    </Badge>
                  </Tooltip>
                )}
                {technique && (
                  <Badge size="xs" variant="light" color="grape" maw="100%" title={`Técnica avançada: ${technique}`}>
                    {technique}
                  </Badge>
                )}
                {warnings.length > 0 && (
                  <Badge
                    size="xs"
                    variant="light"
                    color="orange"
                    leftSection={<IconAlertTriangle size={10} />}
                    title={warnings.map((w) => w.message).join('\n')}
                  >
                    {warnings.length === 1 ? 'Aviso' : `${warnings.length} avisos`}
                  </Badge>
                )}
              </Group>
            )}
            {p.renderItemExtra?.(slot, item)}
          </Stack>
          <Text size="sm" c={BRAND.textMuted} style={{ flexShrink: 0, whiteSpace: 'nowrap' }}>
            {summary ?? '—'}
          </Text>
        </Group>
      </Box>
      {!p.readOnly && (
        <Group gap={0} wrap="nowrap" align="center">
          <ActionIcon size="sm" variant="subtle" color="gray" aria-label={`Subir ${title}`}
            disabled={itemIndex === 0} onClick={() => p.onMoveItem?.(slot.localId, item.localId, -1)}>
            <IconArrowUp size={14} />
          </ActionIcon>
          <ActionIcon size="sm" variant="subtle" color="gray" aria-label={`Descer ${title}`}
            disabled={itemIndex === slot.items.length - 1} onClick={() => p.onMoveItem?.(slot.localId, item.localId, 1)}>
            <IconArrowDown size={14} />
          </ActionIcon>
          <ActionIcon size="sm" variant="subtle" color="red" aria-label={`Remover ${title}`}
            onClick={() => p.onRemoveItem?.(slot.localId, item.localId)}>
            <IconTrash size={14} />
          </ActionIcon>
        </Group>
      )}
    </Group>
  );
}

function SlotBand({ slot, slotIndex, p }: { slot: SlotState; slotIndex: number; p: WeekOverviewProps }) {
  const rest = slot.slot_type === 'descanso';
  const name = slot.name.trim() || 'Sem nome';
  return (
    <Paper withBorder radius="md" p="sm" style={{ background: BRAND.bgElevated }} data-testid="week-slot">
      <Group gap="xs" wrap="nowrap" align="center" mb={rest || slot.items.length === 0 ? 0 : 4}>
        <Badge size="md" variant="filled" color="brand" style={{ flexShrink: 0 }}>
          {dayLabel(slotIndex)}
        </Badge>
        <Text fw={700} c={BRAND.textPrimary} style={{ flex: 1, ...WRAP }}>
          {name}
        </Text>
        {rest && <Badge size="sm" variant="light" color="gray">Descanso</Badge>}
        {p.volumeMode === 'equipment_series' && !rest && slot.items.length > 0 && <SlotTotalTime items={slot.items} />}
        {!p.readOnly && (
          <Group gap={0} wrap="nowrap">
            <ActionIcon size="sm" variant="subtle" color="gray" aria-label={`Mover ${dayLabel(slotIndex)} para cima`}
              disabled={slotIndex === 0} onClick={() => p.onMoveSlot?.(slot.localId, -1)}>
              <IconArrowUp size={14} />
            </ActionIcon>
            <ActionIcon size="sm" variant="subtle" color="gray" aria-label={`Mover ${dayLabel(slotIndex)} para baixo`}
              disabled={slotIndex === p.slots.length - 1} onClick={() => p.onMoveSlot?.(slot.localId, 1)}>
              <IconArrowDown size={14} />
            </ActionIcon>
            <ActionIcon size="sm" variant="subtle" color="red" aria-label={`Remover ${dayLabel(slotIndex)} ${name}`}
              onClick={() => p.onRemoveSlot?.(slot.localId)}>
              <IconTrash size={14} />
            </ActionIcon>
          </Group>
        )}
      </Group>
      {!rest && slot.items.length === 0 && (
        <Text size="xs" c="dimmed" mt={4}>Dia sem exercícios.</Text>
      )}
      {!rest && slot.items.length > 0 && (
        <Stack gap={2} role="listbox" aria-label={`Exercícios de ${dayLabel(slotIndex)} ${name}`}>
          {slot.items.map((item, itemIndex) => (
            <ItemRow key={item.localId} slot={slot} slotIndex={slotIndex} item={item} itemIndex={itemIndex} p={p} />
          ))}
        </Stack>
      )}
      {!rest && !p.readOnly && (
        <Menu withinPortal position="bottom-start">
          <Menu.Target>
            <Button size="compact-xs" variant="subtle" color="gray" mt={4} leftSection={<IconPlus size={12} />}>
              Exercício
            </Button>
          </Menu.Target>
          <Menu.Dropdown>
            {p.volumeMode === 'equipment_series' ? (
              <Menu.Item onClick={() => p.onAddItem?.(slot.localId, 'equipment')}>Exercício</Menu.Item>
            ) : (
              <Menu.Item onClick={() => p.onAddItem?.(slot.localId, 'muscle_group')}>Grupo muscular</Menu.Item>
            )}
            <Menu.Item onClick={() => p.onAddItem?.(slot.localId, 'cardio')}>Cardio</Menu.Item>
          </Menu.Dropdown>
        </Menu>
      )}
    </Paper>
  );
}

/** Visão Semana do editor desktop (#460): apresentacional; estado e handlers são do builder. */
export function WeekOverview(props: WeekOverviewProps) {
  const { slots, readOnly, canAddSlot = true, addSlotBlockedReason, onAddSlot } = props;
  return (
    <Stack gap="xs" data-testid="week-overview">
      {slots.length === 0 && (
        <Text size="sm" c="dimmed">Nenhum dia no ciclo ainda.</Text>
      )}
      {slots.map((slot, i) => (
        <SlotBand key={slot.localId} slot={slot} slotIndex={i} p={props} />
      ))}
      {!readOnly && (
        <Tooltip label={addSlotBlockedReason} disabled={canAddSlot || !addSlotBlockedReason} withinPortal>
          <span style={{ alignSelf: 'flex-start' }}>
            <Button size="xs" variant="light" leftSection={<IconPlus size={14} />} disabled={!canAddSlot} onClick={onAddSlot}>
              Adicionar dia
            </Button>
          </span>
        </Tooltip>
      )}
    </Stack>
  );
}
