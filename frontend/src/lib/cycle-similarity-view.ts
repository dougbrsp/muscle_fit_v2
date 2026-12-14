// Visão da semelhança entre ciclos (#519). Só monta o payload e mapeia nível -> cor; nível, rótulo, ordem e motivos
// vêm da API (dono: api/app/domain/exercise_redundancy.py). Sem regra de redundância aqui.
import type { CycleSimilarityPair, CycleSimilarityResponse } from './exercise-redundancy-api';
import { itemOptions, type SlotState } from './workout-plan-template-form';
import type { SlotItemAlternative } from './workout-plan-templates-types';

export type CycleRotationItem = { options: SlotItemAlternative[] };

/** Itens do dia que rotacionam (2+ opções), na ordem do dia; `item_index` da API indexa esta lista. */
export function rotatingItems(draftSlots: SlotState[], day: string | null): CycleRotationItem[] {
  const slot = draftSlots.find((s) => s.localId === day) ?? draftSlots.find((s) => s.items.length > 0);
  return (slot?.items ?? [])
    .map((it) => ({ options: itemOptions(it) }))
    .filter((it) => it.options.length > 1);
}

export function buildCyclesPayload(items: CycleRotationItem[], rotationWeeks: number) {
  return {
    cycle_length: rotationWeeks, // limites são do backend (422)
    items: items.map((it) => it.options.map((o) => ({ mapping_id: o.mapping_id, equipment_id: o.equipment_id }))),
  };
}

/** Por linha do dia: o `item_index` da API (posição na lista de `rotatingItems`) ou null se a linha não rotaciona. */
export function rotatingRowIndexes(items: SlotState['items']): (number | null)[] {
  let n = 0;
  return items.map((it) => (itemOptions(it).length > 1 ? n++ : null));
}

/** Comparação do ciclo `cycle` contra o C1 para o item; undefined = sem dado (C1, sem rotação ou fora da resposta). */
export function comparisonFor(data: CycleSimilarityResponse, itemIndex: number | null, cycle: number) {
  if (itemIndex === null) return undefined;
  return data.items.find((i) => i.item_index === itemIndex)?.comparisons.find((c) => c.cycle === cycle);
}

/** Segmentos da barra de resumo da coluna do ciclo (par C1 × Cn da API). */
export function cycleSummarySegments(data: CycleSimilarityResponse, cycle: number) {
  const pair = data.pairs.find((p) => p.cycle_a === 1 && p.cycle_b === cycle);
  return pair ? pairSegments(pair, data.display_levels) : [];
}

const LEVEL_COLOR: Record<string, string> = {
  near_duplicate: 'red',
  high: 'red',
  moderate: 'orange',
  low: 'green',
  insufficient: 'gray',
};

/** Cor da paleta Mantine por nível de exibição; nível desconhecido = cinza. */
export function levelColor(level: string): string {
  return LEVEL_COLOR[level] ?? 'gray';
}

/** Segmentos de uma barra do resumo: valor em % do total do par, na ordem de `levels` (a da API); contagem 0 não vira segmento. */
export function pairSegments(
  pair: Pick<CycleSimilarityPair, 'counts'>,
  levels: { level: string; label: string }[],
): { level: string; label: string; count: number; percent: number; color: string }[] {
  const total = levels.reduce((s, l) => s + (pair.counts[l.level] ?? 0), 0);
  if (total === 0) return [];
  return levels
    .filter((l) => (pair.counts[l.level] ?? 0) > 0)
    .map((l) => {
      const count = pair.counts[l.level];
      return { level: l.level, label: l.label, count, percent: (count / total) * 100, color: levelColor(l.level) };
    });
}
