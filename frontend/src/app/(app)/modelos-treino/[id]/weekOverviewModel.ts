// Lógica pura da visão Semana do editor desktop (#460). Só formata e escolhe: a rotação vem de
// `lib/alternative-rotation` (espelho do dono) e os resumos dos formatadores existentes; nenhuma regra nova.
import { cardioShortDescribe } from '@/lib/cardio-prescription';
import { itemOptionsCount, optionForWeek } from '@/lib/alternative-rotation';
import {
  itemMeasureSummary,
  itemOptions,
  type ItemState,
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

export type PlannedOption = {
  /** 1-based; 1 sem alternativas. */
  option: number;
  optionsCount: number;
  /** Par da opção planejada na semana; null sem par fixo. */
  pair: SlotItemAlternative | null;
  /** Pares das demais opções (alternativas desta semana), na ordem das opções. */
  others: SlotItemAlternative[];
};

/** Uma opção planejada por posição na semana `week` (1-based), via `optionForWeek`; as demais são alternativas. */
export function plannedOptionForWeek(
  item: Pick<ItemState, 'mapping_id' | 'equipment_id' | 'alternatives'>,
  week: number,
): PlannedOption {
  const optionsCount = itemOptionsCount(item);
  const option = optionForWeek(optionsCount, week);
  const all = itemOptions(item);
  return {
    option,
    optionsCount,
    pair: all[option - 1] ?? null,
    others: all.filter((_, i) => i !== option - 1),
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
export function rotationBadgeText(planned: PlannedOption): string | null {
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
