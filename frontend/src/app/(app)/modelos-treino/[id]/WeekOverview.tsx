'use client';

import {
  ActionIcon,
  Badge,
  Box,
  Button,
  Collapse,
  Group,
  Menu,
  Paper,
  SegmentedControl,
  Stack,
  Text,
  Tooltip,
} from '@mantine/core';
import { SortableContext, verticalListSortingStrategy } from '@dnd-kit/sortable';
import {
  IconAlertTriangle,
  IconArrowDown,
  IconArrowUp,
  IconChevronDown,
  IconChevronRight,
  IconCopy,
  IconDots,
  IconPlus,
  IconRepeat,
  IconTrash,
} from '@tabler/icons-react';
import { useId, useState, type KeyboardEvent, type ReactNode } from 'react';
import {
  safetyWarningsForItem,
  type ItemState,
  type SlotState,
} from '@/lib/workout-plan-template-form';
import { SLOT_TYPE_OPTIONS } from '@/lib/workout-plan-templates-types';
import type {
  SlotItemAlternative,
  TemplateSafetyWarning,
  WorkoutPlanTemplateItemKind,
} from '@/lib/workout-plan-templates-types';
import { EquipmentPhoto } from '@/components/EquipmentPhoto';
import { formatRestSeconds } from '@/lib/template-time-estimate';
import { priorFatigueLabel } from '@/lib/prior-fatigue';
import type { PriorFatigue } from '@/lib/workout-plan-templates-types';
import { BRAND } from '@/theme';
import { canOpenAdvanced, exerciseBadges, exerciseSummary } from './advancedEditorModel';
import { BlurCommitTextInput } from './BlurCommitInputs';
import { PriorFatigueStripe } from './ItemCollapsedSummary';
import { RedundancyWarning } from './RedundancyWarning';
import { SlotTotalTime } from './SlotTotalTime';
import { DragHandle, SortableItem, type SortableHandle } from './sortable';
import {
  ENGINE_PICKS_LABEL,
  dayLabel,
  daySummary,
  daySummaryText,
  equipmentThumb,
  itemKey,
  itemRowLabel,
  plannedOptionForWeek,
  prescriptionSummary,
  resolutionState,
  rotationBadgeText,
  showsSlotTime,
  weekTotals,
} from './weekOverviewModel';

export type WeekOverviewSelection = { key: string; slotLocalId: string; itemLocalId: string };

export type WeekOverviewProps = {
  /** Rascunho em tela, na ordem real do ciclo. */
  slots: SlotState[];
  /** Semana escolhida (1-based, já com clamp); só prévia. */
  rotationWeek: number;
  readOnly?: boolean;
  volumeMode: 'percent_budget' | 'equipment_series';
  /** Modelo de motor de força: séries, reps, RPE e descanso vêm do plano por série. */
  strength?: boolean;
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
  /** Fadiga prévia do item (0-based), a mesma da faixa do card da Grade (preview do builder). */
  priorFatigue?: (slotIndex: number, itemIndex: number) => PriorFatigue | null | undefined;
  // Mesmas assinaturas dos handlers do builder.
  canAddSlot?: boolean;
  addSlotBlockedReason?: string;
  onAddSlot?: () => void;
  onRemoveSlot?: (localId: string) => void;
  onMoveSlot?: (localId: string, direction: -1 | 1) => void;
  /** Duplicar dia: bloqueado com `canAddSlot` false (motivo em `addSlotBlockedReason`). */
  onDuplicateSlot?: (localId: string) => void;
  /** Nome e tipo do dia: o mesmo `updateSlot` da grade. */
  onChangeSlot?: (localId: string, patch: Partial<SlotState>) => void;
  /** "Detalhes do dia" (dia da semana, objetivo, % em lote, descanso): componentes da grade, montados pelo builder. */
  renderDayDetails?: (slot: SlotState) => ReactNode;
  onAddItem?: (slotLocalId: string, kind: WorkoutPlanTemplateItemKind) => void;
  onRemoveItem?: (slotLocalId: string, itemLocalId: string) => void;
  /** Reordena dentro do slot (o builder só tem drag: ligar a `arrayMove` do mesmo `setSlots`). */
  onMoveItem?: (slotLocalId: string, itemLocalId: string, direction: -1 | 1) => void;
};

const WRAP = { minWidth: 0, overflowWrap: 'anywhere' } as const;
const NO_TECHNIQUE_LABEL = () => null;

function ItemRow(props: {
  slot: SlotState;
  slotIndex: number;
  item: ItemState;
  itemIndex: number;
  p: WeekOverviewProps;
  handle?: SortableHandle;
}) {
  const { slot, slotIndex, item, itemIndex, p, handle } = props;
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
  const hasSetPlan = item.item_kind === 'equipment' && (item.set_plan?.length ?? 0) > 0;
  // sets_count é derivado pelo dono ao salvar (não conta aquecimento).
  const summary = p.strength && hasSetPlan && item.sets_count != null ? `${item.sets_count} séries (plano por série)` : prescriptionSummary(planned.item);
  const rotation = rotationBadgeText(planned);
  // #499: resumo e selos da Edição avançada (só exercício de equipamento; cardio e grupo seguem como antes).
  const techniqueLabel = p.techniqueLabel ?? NO_TECHNIQUE_LABEL;
  const advanced = canOpenAdvanced(p.volumeMode, item);
  const blockSummary = advanced ? exerciseSummary(item, techniqueLabel, p.rotationWeek) : null;
  const badges = advanced
    ? exerciseBadges(item, techniqueLabel)
    : item.advanced_technique
      ? exerciseBadges(item, techniqueLabel).filter((b) => b.key === 'technique')
      : [];
  const fatigue = p.priorFatigue?.(slotIndex, itemIndex) ?? null;
  const warnings = safetyWarningsForItem(p.safetyWarnings ?? [], slotIndex, itemIndex, item);
  const select = () => p.onSelectItem?.({ key, slotLocalId: slot.localId, itemLocalId: item.localId });
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.target !== e.currentTarget) return;
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      select();
    }
  };
  const label = itemRowLabel([
    title,
    state === 'sheet_resolves' ? ENGINE_PICKS_LABEL : null,
    summary,
    blockSummary,
    item.prioritize ? 'Priorizado' : null,
    fatigue ? priorFatigueLabel(fatigue) : null,
  ]);

  return (
    <Group gap={4} wrap="nowrap" align="stretch" data-testid="week-item-row">
      {!p.readOnly && (
        <Box style={{ display: 'flex', alignItems: 'center' }}>
          <DragHandle handle={handle} label={`Arrastar ${title} para outra posição do dia`} />
        </Box>
      )}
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
          // `relative` + recuo: âncora e espaço da faixa de fadiga prévia (`PriorFatigueStripe`).
          position: 'relative',
          padding: fatigue ? '6px 8px 6px 14px' : '6px 8px',
          border: `1px solid ${selected ? BRAND.orange : 'transparent'}`,
          background: selected ? BRAND.bgSurface : 'transparent',
        }}
      >
        <PriorFatigueStripe priorFatigue={fatigue} />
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
              <Badge size="xs" variant="outline" color="gray" maw="100%" style={{ textTransform: 'none' }}>
                {ENGINE_PICKS_LABEL}
              </Badge>
            )}
            {blockSummary && (
              <Text size="xs" c={BRAND.textMuted} style={WRAP} data-testid="week-item-block-summary">
                {blockSummary}
              </Text>
            )}
            {(rotation || badges.length > 0 || item.prioritize || warnings.length > 0) && (
              <Group gap={4} wrap="wrap">
                {rotation && (
                  <Tooltip
                    withinPortal
                    label={`Opção planejada neste ciclo. Alternativas: ${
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
                {/* Mesmos selos e cores da lista da Edição avançada. */}
                {badges.map((b) => (
                  <Badge
                    key={b.key}
                    size="xs"
                    variant="light"
                    color={b.key === 'technique' ? 'grape' : 'brand'}
                    maw="100%"
                    title={b.key === 'technique' ? `Técnica avançada: ${b.label}` : undefined}
                    data-testid="week-item-badge"
                  >
                    {b.label}
                  </Badge>
                ))}
                {item.prioritize && (
                  <Badge size="xs" variant="light" color="orange" data-testid="week-item-prioritized">
                    Priorizado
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
  const [detailsOpen, setDetailsOpen] = useState(false);
  const detailsId = useId();
  const rest = slot.slot_type === 'descanso';
  const name = slot.name.trim() || 'Sem nome';
  const day = dayLabel(slotIndex);
  const summary = daySummary(p.volumeMode, slot, p.rotationWeek);
  const canDuplicate = p.canAddSlot ?? true;
  return (
    // tabIndex -1: alvo de foco do "Editar este dia" mesmo sem controle habilitado (somente leitura).
    <Paper withBorder radius="md" p="sm" tabIndex={-1} style={{ background: BRAND.bgElevated }} data-testid="week-slot">
      <Group gap="xs" wrap="wrap" align="center" mb={4}>
        <Badge size="md" variant="filled" color="brand" style={{ flexShrink: 0 }}>
          {day}
        </Badge>
        <Box style={{ flex: '1 1 160px', minWidth: 0 }}>
          {p.readOnly ? (
            <Text fw={700} c={BRAND.textPrimary} style={WRAP}>
              {name}
            </Text>
          ) : (
            <BlurCommitTextInput
              aria-label={`Nome do dia ${day}`}
              placeholder="Nome do dia"
              size="sm"
              value={slot.name}
              onCommit={(v) => p.onChangeSlot?.(slot.localId, { name: v })}
              onKeyDown={(e) => {
                if (e.key === 'Enter') e.currentTarget.blur();
              }}
              styles={{ input: { fontWeight: 700 } }}
            />
          )}
        </Box>
        {p.readOnly ? (
          rest && <Badge size="sm" variant="light" color="gray">Descanso</Badge>
        ) : (
          <SegmentedControl
            size="xs"
            aria-label={`Tipo do dia ${day}`}
            value={slot.slot_type}
            onChange={(v) => p.onChangeSlot?.(slot.localId, { slot_type: v as SlotState['slot_type'] })}
            data={SLOT_TYPE_OPTIONS}
          />
        )}
        {showsSlotTime(p.volumeMode, slot) && <SlotTotalTime items={slot.items} week={p.rotationWeek} />}
        {!p.readOnly && (
          <Menu withinPortal position="bottom-end">
            <Menu.Target>
              <ActionIcon size="sm" variant="subtle" color="gray" aria-label={`Ações do dia ${day} ${name}`}>
                <IconDots size={16} />
              </ActionIcon>
            </Menu.Target>
            <Menu.Dropdown>
              <Menu.Item leftSection={<IconArrowUp size={14} />} disabled={slotIndex === 0}
                onClick={() => p.onMoveSlot?.(slot.localId, -1)}>
                Mover para cima
              </Menu.Item>
              <Menu.Item leftSection={<IconArrowDown size={14} />} disabled={slotIndex === p.slots.length - 1}
                onClick={() => p.onMoveSlot?.(slot.localId, 1)}>
                Mover para baixo
              </Menu.Item>
              <Menu.Item leftSection={<IconCopy size={14} />} disabled={!canDuplicate}
                onClick={() => p.onDuplicateSlot?.(slot.localId)}>
                Duplicar dia
                {!canDuplicate && p.addSlotBlockedReason && (
                  <Text size="xs" c="dimmed" maw={240} style={WRAP}>
                    {p.addSlotBlockedReason}
                  </Text>
                )}
              </Menu.Item>
              <Menu.Divider />
              <Menu.Item color="red" leftSection={<IconTrash size={14} />} onClick={() => p.onRemoveSlot?.(slot.localId)}>
                Remover dia
              </Menu.Item>
            </Menu.Dropdown>
          </Menu>
        )}
      </Group>
      {(!rest || slot.items.length > 0) && (
        <Text size="xs" c={BRAND.textMuted} mb={4} data-testid="week-slot-summary">
          {daySummaryText(summary)}
        </Text>
      )}
      {/* Em somente leitura aparece desabilitado (o conteúdo é só de edição). */}
      {p.renderDayDetails && (
        <>
          <Button
            size="compact-xs"
            variant="subtle"
            color="gray"
            disabled={p.readOnly}
            aria-expanded={detailsOpen && !p.readOnly}
            aria-controls={detailsId}
            leftSection={detailsOpen ? <IconChevronDown size={12} /> : <IconChevronRight size={12} />}
            onClick={() => setDetailsOpen((o) => !o)}
          >
            Detalhes do dia
          </Button>
          <Collapse in={detailsOpen && !p.readOnly} id={detailsId}>
            <Box pt="xs">{detailsOpen && !p.readOnly && p.renderDayDetails(slot)}</Box>
          </Collapse>
        </>
      )}
      {!rest && slot.items.length === 0 && (
        <Text size="xs" c="dimmed" mt={4}>Dia sem exercícios.</Text>
      )}
      {slot.items.length > 0 && (
        <SortableContext items={slot.items.map((it) => it.localId)} strategy={verticalListSortingStrategy}>
          <Stack gap={2} role="listbox" aria-label={`Exercícios de ${day} ${name}`}>
            {slot.items.map((item, itemIndex) => (
              <SortableItem key={item.localId} id={item.localId} slotLocalId={slot.localId}>
                {(handle) => (
                  <ItemRow slot={slot} slotIndex={slotIndex} item={item} itemIndex={itemIndex} p={p} handle={handle} />
                )}
              </SortableItem>
            ))}
          </Stack>
        </SortableContext>
      )}
      {/* Mesmo aviso de redundância da Grade (`SlotEditor`): por dia, após trocar exercício/equipamento. */}
      {p.volumeMode === 'equipment_series' && (
        <fieldset disabled={p.readOnly} style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>
          <RedundancyWarning items={slot.items} />
        </fieldset>
      )}
      {/* Descanso aceita só cardio (como o `SlotEditor`): a outra entrada fica desabilitada. */}
      {!p.readOnly && (
        <Menu withinPortal position="bottom-start">
          <Menu.Target>
            <Button size="compact-xs" variant="subtle" color="gray" mt={4} leftSection={<IconPlus size={12} />}>
              Exercício
            </Button>
          </Menu.Target>
          <Menu.Dropdown>
            {p.volumeMode === 'equipment_series' ? (
              <Menu.Item disabled={rest} onClick={() => p.onAddItem?.(slot.localId, 'equipment')}>Exercício</Menu.Item>
            ) : (
              <Menu.Item disabled={rest} onClick={() => p.onAddItem?.(slot.localId, 'muscle_group')}>
                Grupo muscular
              </Menu.Item>
            )}
            <Menu.Item onClick={() => p.onAddItem?.(slot.localId, 'cardio')}>Cardio</Menu.Item>
          </Menu.Dropdown>
        </Menu>
      )}
    </Paper>
  );
}

/** Faixa de totais (#494): soma dos mesmos valores do resumo de cada dia; sem volume ponderado nem metodologia. */
function WeekTotals({ slots, volumeMode, rotationWeek }: Pick<WeekOverviewProps, 'slots' | 'volumeMode' | 'rotationWeek'>) {
  const total = weekTotals(volumeMode, slots, rotationWeek);
  return (
    <Paper withBorder radius="md" p="sm" style={{ background: BRAND.bgSurface }} data-testid="week-totals">
      <Text size="sm" c={BRAND.textMuted} style={WRAP}>
        <Text span fw={700} c={BRAND.textPrimary}>Total da semana:</Text> {daySummaryText(total)}
        {total.totalSeconds != null && <> · tempo estimado {formatRestSeconds(total.totalSeconds)}</>}
      </Text>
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
      {slots.length > 0 && <WeekTotals slots={slots} volumeMode={props.volumeMode} rotationWeek={props.rotationWeek} />}
    </Stack>
  );
}
