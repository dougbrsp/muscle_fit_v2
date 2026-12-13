import type { MethodologyVolumeEvaluation } from '@/lib/methodology-volume-types';
import { MOVEMENT_OPTIONS, NO_MOVEMENT_LABEL } from '@/lib/movement-patterns';
import type { ItemState } from '@/lib/workout-plan-template-form';
import type { SlotItemAlternative } from '@/lib/workout-plan-templates-types';

import {
  SHEET_RESOLVES_LABEL,
  plannedOptionForWeek,
  prescriptionSummary,
  resolutionState,
  rotationBadgeText,
} from './weekOverviewModel';

// Só consome `direct_sets` prontos de `groups[].sessions[]`; não soma nem pondera (regra dos motores).

export type CompareSlot = { sequence: number; name: string; hasItems: boolean };
export type ComparePair = [number, number];

export type CompareRow = {
  groupId: number;
  groupName: string;
  /** null = dado ausente ("—"), nunca zero presumido. */
  a: number | null;
  b: number | null;
  /** Séries diretas nos dois dias: destaque informativo, nunca erro. */
  both: boolean;
};

export type CompareState =
  | { kind: 'loading' }
  | { kind: 'error' }
  | { kind: 'unavailable'; reason: 'percent_budget' | 'no_data' | 'few_slots' }
  | { kind: 'ready'; rows: CompareRow[]; evaluatedA: boolean; evaluatedB: boolean };

/** Dois slots distintos e existentes; completa com os primeiros slots com itens. Null com menos de 2 slots. */
export function normalizePair(pair: readonly number[] | null | undefined, slots: CompareSlot[]): ComparePair | null {
  if (slots.length < 2) return null;
  const valid = new Set(slots.map((s) => s.sequence));
  const out: number[] = [];
  for (const seq of pair ?? []) if (valid.has(seq) && !out.includes(seq)) out.push(seq);
  const fill = [...slots.filter((s) => s.hasItems), ...slots.filter((s) => !s.hasItems)];
  for (const s of fill) {
    if (out.length >= 2) break;
    if (!out.includes(s.sequence)) out.push(s.sequence);
  }
  return [out[0], out[1]];
}

/** Ordem de exibição: pela posição no ciclo, não pela ordem do clique (a escolha guardada segue a do clique). */
export function orderPair(pair: ComparePair): ComparePair {
  return pair[0] <= pair[1] ? pair : [pair[1], pair[0]];
}

/** Marcar um terceiro desmarca o mais antigo (posição 0); marcar um já escolhido não muda nada; com menos de 2, soma. */
export function togglePair(pair: readonly number[], sequence: number): number[] {
  if (pair.includes(sequence)) return [...pair];
  return pair.length < 2 ? [...pair, sequence] : [pair[1], sequence];
}

/** Chip A/B removido (#494): o dia sai da escolha, sem completar com outro. */
export function removeFromPair(pair: readonly number[], sequence: number): number[] {
  return pair.filter((s) => s !== sequence);
}

/**
 * Escolha do Comparar a partir do guardado (sequências; 0 = dia que não existe mais).
 * null guardado = padrão (`normalizePair`). Dois guardados: completa se um sumiu do modelo, como antes.
 * Menos de dois = o usuário removeu pelo chip: fica parcial (0 ou 1 dia), sem completar.
 * Null com menos de 2 slots.
 */
export function compareSelection(stored: readonly number[] | null, slots: CompareSlot[]): number[] | null {
  if (slots.length < 2) return null;
  if (stored == null || stored.length >= 2) return normalizePair(stored, slots);
  const valid = new Set(slots.map((s) => s.sequence));
  return stored.filter((seq) => valid.has(seq)).slice(0, 1);
}

function directSets(ev: MethodologyVolumeEvaluation, groupId: number, seq: number, evaluated: boolean): number | null {
  const g = ev.groups.find((x) => x.muscle_group_id === groupId);
  const s = g?.sessions.find((x) => x.slot_sequence === seq);
  if (s) return s.direct_sets;
  // Grupo presente e dia avaliado: sem sessão = 0 séries diretas.
  return g && evaluated ? 0 : null;
}

export function buildCompare(input: {
  evaluation: MethodologyVolumeEvaluation | null | undefined;
  isLoading: boolean;
  isError: boolean;
  volumeMode: string;
  slots: CompareSlot[];
  pair: readonly number[] | null | undefined;
  groupNames?: Record<number, string>;
}): CompareState {
  const { evaluation: ev, slots } = input;
  if (input.volumeMode === 'percent_budget') return { kind: 'unavailable', reason: 'percent_budget' };
  if (input.isError) return { kind: 'error' };
  const p = normalizePair(input.pair, slots);
  if (!p) return { kind: 'unavailable', reason: 'few_slots' };
  if (input.isLoading) return { kind: 'loading' };
  if (!ev) return { kind: 'unavailable', reason: 'no_data' };
  const valid = new Set(slots.map((s) => s.sequence));
  const evaluated = new Set<number>();
  for (const g of ev.groups) for (const s of g.sessions) evaluated.add(s.slot_sequence);
  // Resposta de outra semana/rascunho: algum slot avaliado não existe mais nos slots atuais.
  if ([...evaluated].some((seq) => !valid.has(seq))) return { kind: 'loading' };
  const [sa, sb] = orderPair(p);
  const evA = evaluated.has(sa);
  const evB = evaluated.has(sb);
  const rows: CompareRow[] = [];
  for (const g of ev.groups) {
    const a = directSets(ev, g.muscle_group_id, sa, evA);
    const b = directSets(ev, g.muscle_group_id, sb, evB);
    if (!(a ?? 0) && !(b ?? 0)) continue;
    rows.push({
      groupId: g.muscle_group_id,
      groupName: input.groupNames?.[g.muscle_group_id] ?? g.muscle_group_name,
      a,
      b,
      both: (a ?? 0) > 0 && (b ?? 0) > 0,
    });
  }
  return { kind: 'ready', rows, evaluatedA: evA, evaluatedB: evB };
}

export type DayListRow = {
  key: string;
  /** 1-based, ordem da ficha. */
  number: number;
  title: string;
  /** "a ficha resolve o exercício" quando só há grupo/equipamento. */
  note: string | null;
  summary: string | null;
  rotation: string | null;
};

/** Linhas da lista de exercícios de um dia na semana `week`; só formata com os helpers da Semana. */
export function buildDayList(input: {
  items: ItemState[];
  week: number;
  exerciseName?: (pair: SlotItemAlternative) => string | null | undefined;
  muscleGroupNameById?: ReadonlyMap<number, string>;
}): DayListRow[] {
  return input.items.map((item, i) => {
    const state = resolutionState(item);
    const planned = plannedOptionForWeek(item, input.week);
    let title: string;
    if (state === 'cardio') title = 'Cardio';
    else if (state === 'resolved' && planned.pair)
      title = input.exerciseName?.(planned.pair) || `Exercício #${planned.pair.mapping_id}`;
    else if (state === 'sheet_resolves')
      title = (item.muscle_group_id != null && input.muscleGroupNameById?.get(item.muscle_group_id)) || 'Grupo não identificado';
    else title = 'Exercício não escolhido';
    return {
      key: item.localId,
      number: i + 1,
      title,
      note: state === 'sheet_resolves' ? SHEET_RESOLVES_LABEL : null,
      summary: prescriptionSummary(planned.item),
      rotation: rotationBadgeText(planned),
    };
  });
}

export type MovementEntry = { key: string; title: string; note: string | null; summary: string | null; rotation: string | null };

export type MovementRow = {
  /** Código do padrão (espelho); 'none' = sem classificação, 'cardio' e 'unresolved' = linhas fora dos padrões. */
  key: string;
  /** Rótulo para exibição. */
  label: string;
  a: MovementEntry[];
  b: MovementEntry[];
  /** Padrão canônico presente nos dois dias: destaque informativo, nunca erro. */
  both: boolean;
};

export const MOVEMENT_CARDIO_LABEL = 'Cardio';
export const MOVEMENT_UNRESOLVED_LABEL = 'Ainda não resolvido';

/**
 * Agrupa os itens dos dois dias pelo movimento (rótulo canônico, chaveado pelo código do espelho) pronto do exercício da opção da semana
 * (`movement`, vindo da API). Só agrupa pelo rótulo: nenhuma regra ou contagem nova.
 */
export function buildMovementCompare(input: {
  itemsA: ItemState[];
  itemsB: ItemState[];
  week: number;
  exerciseName?: (pair: SlotItemAlternative) => string | null | undefined;
  movement?: (pair: SlotItemAlternative) => string | null | undefined;
  muscleGroupNameById?: ReadonlyMap<number, string>;
}): MovementRow[] {
  const codeByLabel = new Map(MOVEMENT_OPTIONS.map((o) => [o.value, o.code]));
  const known = new Set(MOVEMENT_OPTIONS.map((o) => o.code));
  const rows = new Map<string, MovementRow>();
  const order = [...MOVEMENT_OPTIONS.map((o) => o.code), 'none', 'cardio', 'unresolved'];
  const labels: Record<string, string> = {
    ...Object.fromEntries(MOVEMENT_OPTIONS.map((o) => [o.code, o.label])),
    none: NO_MOVEMENT_LABEL,
    cardio: MOVEMENT_CARDIO_LABEL,
    unresolved: MOVEMENT_UNRESOLVED_LABEL,
  };
  const add = (items: ItemState[], side: 'a' | 'b') => {
    const list = buildDayList({ items, week: input.week, exerciseName: input.exerciseName, muscleGroupNameById: input.muscleGroupNameById });
    items.forEach((item, i) => {
      const state = resolutionState(item);
      const pair = plannedOptionForWeek(item, input.week).pair;
      let key: string;
      if (state === 'cardio') key = 'cardio';
      else if (state !== 'resolved' || !pair) key = 'unresolved';
      else {
        // Rótulo fora do espelho (ou lookup ainda sem dado) cai em "Sem classificação".
        const label = input.movement?.(pair);
        key = (label && codeByLabel.get(label)) || 'none';
      }
      const row = rows.get(key) ?? { key, label: labels[key] ?? key, a: [], b: [], both: false };
      const { key: k, title, note, summary, rotation } = list[i];
      row[side].push({ key: k, title, note, summary, rotation });
      rows.set(key, row);
    });
  };
  add(input.itemsA, 'a');
  add(input.itemsB, 'b');
  return order
    .map((k) => rows.get(k))
    .filter((r): r is MovementRow => !!r)
    .map((r) => ({ ...r, both: known.has(r.key) && r.a.length > 0 && r.b.length > 0 }));
}
