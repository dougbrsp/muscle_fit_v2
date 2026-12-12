// Lógica pura da visão Semana do editor desktop (#460). Só formata e escolhe: a rotação vem de
// `lib/alternative-rotation` (espelho do dono) e os resumos dos formatadores existentes; nenhuma regra nova.
import { cardioShortDescribe } from '@/lib/cardio-prescription';
import { effectiveItem, itemOptionsCount, optionForWeek } from '@/lib/alternative-rotation';
import { itemActivationKey } from '@/lib/item-activation-summary';
import { estimateSlotTime } from '@/lib/template-time-estimate';
import {
  itemMeasureSummary,
  itemOptions,
  type ItemState,
  type SlotState,
} from '@/lib/workout-plan-template-form';
import type { SlotItemAlternative } from '@/lib/workout-plan-templates-types';

/** Rótulo do dia pela posição no ciclo (0-based): D1, D2… Nunca dia do calendário. */
export function dayLabel(slotIndex: number): string {
  return `D${slotIndex + 1}`;
}

/** Chave estável da seleção (localIds; sobrevive a reordenação e troca de aba). */
export function itemKey(slotLocalId: string, itemLocalId: string): string {
  return `${slotLocalId}:${itemLocalId}`;
}

export type PlannedOption<T = ItemState> = {
  /** 1-based; 1 sem alternativas. */
  option: number;
  optionsCount: number;
  /** Par da opção planejada na semana; null sem par fixo. */
  pair: SlotItemAlternative | null;
  /** Pares das demais opções (alternativas desta semana), na ordem das opções. */
  others: SlotItemAlternative[];
  /** Item efetivo da opção da semana (#507): par e parâmetros próprios da opção sobre o item; é o próprio item na opção 1. */
  item: T;
};

/** Uma opção planejada por posição na semana `week` (1-based), via `optionForWeek`; as demais são alternativas. */
export function plannedOptionForWeek<T extends Pick<ItemState, 'mapping_id' | 'equipment_id' | 'alternatives' | 'measure'>>(
  item: T,
  week: number,
): PlannedOption<T> {
  const optionsCount = itemOptionsCount(item);
  const option = optionForWeek(optionsCount, week);
  const all = itemOptions(item);
  return {
    option,
    optionsCount,
    pair: all[option - 1] ?? null,
    others: all.filter((_, i) => i !== option - 1),
    item: effectiveItem(item, option - 1),
  };
}

export type ResolutionState =
  | 'cardio'
  /** Par exercício+equipamento escolhido. */
  | 'resolved'
  /** Só grupo/equipamento: a ficha escolhe o exercício. */
  | 'sheet_resolves'
  /** Nada escolhido ainda: lacuna a mostrar, sem inventar nome. */
  | 'unset';

export const SHEET_RESOLVES_LABEL = 'a ficha resolve o exercício';
/** Selo da Semana (#494) para `sheet_resolves`: o exercício sai do motor de geração da ficha. */
export const ENGINE_PICKS_LABEL = 'O motor escolhe o exercício na geração da ficha';

export function resolutionState(
  item: Pick<ItemState, 'item_kind' | 'muscle_group_id' | 'mapping_id' | 'equipment_id'>,
): ResolutionState {
  if (item.item_kind === 'cardio') return 'cardio';
  if (item.mapping_id != null && item.equipment_id != null) return 'resolved';
  return item.muscle_group_id != null || item.equipment_id != null ? 'sheet_resolves' : 'unset';
}

/** "4 × 6–8", "3 × 60 s" (medida), resumo do cardio, faixa % ou null sem prescrição. */
export function prescriptionSummary(item: ItemState): string | null {
  if (item.item_kind === 'cardio') return cardioShortDescribe(item);
  if (item.item_kind === 'muscle_group') {
    return item.priority_min_pct != null || item.priority_max_pct != null
      ? `${item.priority_min_pct ?? '—'}–${item.priority_max_pct ?? '—'}% da meta`
      : null;
  }
  const measure = itemMeasureSummary(item);
  if (measure) return measure;
  const reps = item.reps_target?.trim();
  if (item.sets_count == null) return reps || null;
  return `${item.sets_count} × ${reps || '—'}`;
}

/** Selo "+N" de alternativas em rotação; null sem alternativas. */
export function rotationBadgeText(planned: Pick<PlannedOption, 'option' | 'optionsCount'>): string | null {
  return planned.optionsCount > 1 ? `Opção ${planned.option} de ${planned.optionsCount}` : null;
}

export type EquipmentThumb = { photoUrl: string | null; alt: string };

/** Thumb do equipamento da opção planejada; cardio, sem par ou par ainda não carregado = fallback do componente. */
export function equipmentThumb(
  state: ResolutionState,
  pair: SlotItemAlternative | null,
  lookup?: (pair: SlotItemAlternative) => { photo_url: string | null; equipment_name: string } | undefined,
): EquipmentThumb {
  const found = state === 'resolved' && pair ? lookup?.(pair) : undefined;
  return {
    photoUrl: found?.photo_url ?? null,
    alt: found?.equipment_name ? `Foto do equipamento ${found.equipment_name}` : 'Equipamento sem foto',
  };
}

type VolumeMode = 'percent_budget' | 'equipment_series';

/** Mesma condição de exibição do `SlotTotalTime` no `SlotEditor`: `equipment_series` com itens. */
export function showsSlotTime(volumeMode: VolumeMode, slot: Pick<SlotState, 'items'>): boolean {
  return volumeMode === 'equipment_series' && slot.items.length > 0;
}

export type DaySummary = {
  /** Itens do dia (mesma contagem do `SlotCollapsedSummary`: `items.length`, cardio incluso). */
  exercises: number;
  /** Soma de `sets_count` (séries de trabalho prescritas) dos itens não cardio; aquecimento/ajuste fora. */
  prescribedSets: number;
  /** `estimateSlotTime(...).totalSeconds` quando `showsSlotTime`; senão null. */
  totalSeconds: number | null;
};

/** Resumo do card do dia (#494): só conta e soma valores prescritos; o tempo é o do `estimateSlotTime`. */
export function daySummary(volumeMode: VolumeMode, slot: Pick<SlotState, 'items'>, week?: number): DaySummary {
  // Com `week`, séries e tempo seguem a opção planejada da semana (#507).
  const items = week == null ? slot.items : slot.items.map((it) => plannedOptionForWeek(it, week).item);
  let prescribedSets = 0;
  for (const item of items) {
    if (item.item_kind !== 'cardio') prescribedSets += item.sets_count ?? 0;
  }
  return {
    exercises: slot.items.length,
    prescribedSets,
    totalSeconds: showsSlotTime(volumeMode, slot) ? estimateSlotTime(items).totalSeconds : null,
  };
}

/** Faixa de totais da semana (#494): soma dos mesmos valores de `daySummary`; tempo null se nenhum dia o mostra. */
export function weekTotals(volumeMode: VolumeMode, slots: Pick<SlotState, 'items'>[], week?: number): DaySummary {
  const total: DaySummary = { exercises: 0, prescribedSets: 0, totalSeconds: null };
  for (const slot of slots) {
    const day = daySummary(volumeMode, slot, week);
    total.exercises += day.exercises;
    total.prescribedSets += day.prescribedSets;
    if (day.totalSeconds != null) total.totalSeconds = (total.totalSeconds ?? 0) + day.totalSeconds;
  }
  return total;
}

/** "N exercícios · M séries de trabalho prescritas". */
export function daySummaryText(summary: Pick<DaySummary, 'exercises' | 'prescribedSets'>): string {
  const exercises = `${summary.exercises} ${summary.exercises === 1 ? 'exercício' : 'exercícios'}`;
  const sets = `${summary.prescribedSets} ${summary.prescribedSets === 1 ? 'série de trabalho prescrita' : 'séries de trabalho prescritas'}`;
  return `${exercises} · ${sets}`;
}

/** Rótulo e aria-label da linha da Lista: partes nulas ou vazias saem; as demais são unidas por vírgula. */
export function itemRowLabel(parts: ReadonlyArray<string | null | undefined | false>): string {
  return parts.filter(Boolean).join(', ');
}

/** Fadiga prévia de um item: a chave de ativação é base 1 no slot e base 0 no item. */
export function priorFatigueAt<T>(byKey: ReadonlyMap<string, T>, slotIndex: number, itemIndex: number): T | undefined {
  return byKey.get(itemActivationKey(slotIndex + 1, itemIndex));
}
