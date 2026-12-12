// Lógica pura do Comparar "Entre semanas" (#460). Só escolhe e agrupa: a opção da semana vem de
// `plannedOptionForWeek` (espelho do dono da rotação) e o perfil de resistência chega pronto da API
// (`resistance_signature`/`resistance_label`/`resistance_reliable`). Compara só a assinatura pronta; nenhuma regra nova.
import type { ItemState } from '@/lib/workout-plan-template-form';
import type { SlotItemAlternative } from '@/lib/workout-plan-templates-types';

import { MOVEMENT_CARDIO_LABEL } from './compareDaysModel';
import { SHEET_RESOLVES_LABEL, plannedOptionForWeek, prescriptionSummary, resolutionState, type ResolutionState } from './weekOverviewModel';

/** Perfil pronto do par (GET /equipment-exercises). */
export type ResistanceInfo = {
  resistance_signature?: string | null;
  resistance_label?: string | null;
  resistance_reliable?: boolean | null;
};

export const NO_PROFILE_LABEL = 'Sem perfil';
export const SUGGESTED_PROFILE_LABEL = 'sugerido';
export const NO_VARIATION_LABEL = 'sem variação';
export const MIXED_MOVEMENT_LABEL = 'vários';
export const PROFILE_UNAVAILABLE_LABEL = 'perfil indisponível';

export type WeekProfile =
  /** Par sem perfil cadastrado (dado carregado, campos nulos). */
  | { kind: 'none' }
  /** Par fora das listas carregadas: não afirma "Sem perfil". */
  | { kind: 'unknown' }
  | { kind: 'profile'; label: string; signature: string | null; suggested: boolean };

export type WeekCell = {
  week: number;
  state: ResolutionState;
  title: string;
  note: string | null;
  summary: string | null;
  /** null fora de 'resolved' (cardio, ficha resolve, não escolhido). */
  profile: WeekProfile | null;
  /** Outras semanas da linha com a mesma assinatura de perfil ("= S1"); vazio com "sem variação". */
  sameProfileWeeks: number[];
};

export type WeekRow = {
  position: number;
  key: string;
  /** Movimento pronto (API) das opções resolvidas; "vários" se diferem; null sem dado. */
  movement: string | null;
  cells: WeekCell[];
  /** Mesmo exercício (par) em todas as semanas. */
  noVariation: boolean;
};

const pairKey = (p: SlotItemAlternative) => `${p.equipment_id}:${p.mapping_id}`;

export function buildWeeksCompare(input: {
  items: ItemState[];
  /** Nº de semanas da rotação (≥ 1). */
  weeks: number;
  exerciseName?: (pair: SlotItemAlternative) => string | null | undefined;
  movement?: (pair: SlotItemAlternative) => string | null | undefined;
  /** undefined = par fora dos dados carregados. */
  resistance?: (pair: SlotItemAlternative) => ResistanceInfo | undefined;
  muscleGroupNameById?: ReadonlyMap<number, string>;
}): WeekRow[] {
  const weeks = Array.from({ length: Math.max(1, input.weeks) }, (_, i) => i + 1);
  return input.items.map((item, i) => {
    const state = resolutionState(item);
    const pairs: (SlotItemAlternative | null)[] = [];
    const cells: WeekCell[] = weeks.map((week) => {
      const planned = plannedOptionForWeek(item, week);
      const pair = state === 'resolved' ? planned.pair : null;
      pairs.push(pair);
      let title: string;
      if (state === 'cardio') title = MOVEMENT_CARDIO_LABEL;
      else if (pair) title = input.exerciseName?.(pair) || `Exercício #${pair.mapping_id}`;
      else if (state === 'sheet_resolves')
        title = (item.muscle_group_id != null && input.muscleGroupNameById?.get(item.muscle_group_id)) || 'Grupo não identificado';
      else title = 'Exercício não escolhido';
      let profile: WeekProfile | null = null;
      if (pair) {
        const r = input.resistance?.(pair);
        if (!r) profile = { kind: 'unknown' };
        else if (!r.resistance_label) profile = { kind: 'none' };
        else
          profile = {
            kind: 'profile',
            label: r.resistance_label,
            signature: r.resistance_signature ?? null,
            suggested: r.resistance_reliable === false,
          };
      }
      return {
        week,
        state,
        title,
        note: state === 'sheet_resolves' ? SHEET_RESOLVES_LABEL : null,
        summary: prescriptionSummary(planned.item),
        profile,
        sameProfileWeeks: [],
      };
    });
    const keys = pairs.map((p) => (p ? pairKey(p) : null));
    const noVariation = keys[0] != null && keys.every((k) => k === keys[0]);
    if (!noVariation) {
      const sig = (c: WeekCell) => (c.profile?.kind === 'profile' ? c.profile.signature : null);
      for (const c of cells) {
        const s = sig(c);
        if (s) c.sameProfileWeeks = cells.filter((o) => o !== c && sig(o) === s).map((o) => o.week);
      }
    }
    const movements = new Set(pairs.filter((p): p is SlotItemAlternative => p != null).map((p) => input.movement?.(p) ?? null));
    const movement =
      state === 'cardio' ? MOVEMENT_CARDIO_LABEL : movements.size > 1 ? MIXED_MOVEMENT_LABEL : ([...movements][0] ?? null);
    return { position: i + 1, key: item.localId, movement, cells, noVariation };
  });
}

/** "= S1, S3" para a marca "mesmo perfil"; null sem semanas iguais. */
export function sameProfileText(weeks: number[]): string | null {
  return weeks.length ? `= ${weeks.map((w) => `S${w}`).join(', ')}` : null;
}

/** Primeiro dia com itens (índice); 0 se nenhum. */
export function defaultDayIndex(days: readonly { items: readonly unknown[] }[]): number {
  return Math.max(0, days.findIndex((d) => d.items.length > 0));
}
