// Cliente da prévia de redundância do editor de Modelo (issue #288, fatia 2). Nível, rótulos, motivos e
// "o que muda" vêm da API (dono: api/app/domain/exercise_redundancy.py); aqui não há regra de redundância.
import { apiFetch } from './api';

export type RedundancyPreviewItem = { mapping_id: number; equipment_id?: number | null };

export type RedundancyPair = {
  a_index: number;
  b_index: number;
  a_mapping_id: number;
  b_mapping_id: number;
  version: string;
  level: string;
  level_label: string;
  confidence: string;
  reasons: { code: string; label: string }[];
  matching: string[];
  diverging: string[];
  limitations: string[];
};

/** Piso do nível dos pares devolvidos (`unknown` = o mais baixo); sem ele o piso é o do backend. */
export type RedundancyMinLevel = 'unknown' | 'low' | 'moderate' | 'high' | 'near_duplicate';

export type RedundancyOptionResistance = {
  registered: boolean;
  status: string;
  status_label: string;
  confidence: string;
  confidence_label: string;
  reliable: boolean;
  components: { key: string; label: string; code: string; value_label: string; known: boolean }[];
};

/** Uma opção enviada (na ordem dos itens): resistência e músculos do par, prontos da API. */
export type RedundancyOption = {
  index: number;
  mapping_id: number;
  equipment_id: number | null;
  in_catalog: boolean;
  resistance: RedundancyOptionResistance;
  contributions: { muscle_group_id: number; role: string }[];
};

export type RedundancyPreviewResponse = { items: RedundancyPair[]; options?: RedundancyOption[] };

export function previewRedundancy(
  items: RedundancyPreviewItem[],
  targetIndex: number | undefined,
  signal?: AbortSignal,
  minLevel?: RedundancyMinLevel,
): Promise<RedundancyPreviewResponse> {
  return apiFetch('/workout-plan-templates/redundancy-preview', {
    method: 'POST',
    body: JSON.stringify({
      items: items.map((i) => (i.equipment_id ? { mapping_id: i.mapping_id, equipment_id: i.equipment_id } : { mapping_id: i.mapping_id })),
      // Sem alvo = todos os pares (backend: target_index é opcional).
      ...(targetIndex !== undefined ? { target_index: targetIndex } : {}),
      ...(minLevel ? { min_level: minLevel } : {}),
    }),
    signal,
  });
}

export type CycleSimilarityComparison = {
  cycle: number;
  option_index: number;
  display_level: string;
  display_label: string;
  level: string;
  reasons: { code: string; label: string }[];
};

export type CycleSimilarityPair = { cycle_a: number; cycle_b: number; counts: Record<string, number> };

export type CycleSimilarityResponse = {
  version: string;
  cycle_length: number;
  display_levels: { level: string; label: string }[];
  items: { item_index: number; base_option_index: number; comparisons: CycleSimilarityComparison[] }[];
  pairs: CycleSimilarityPair[];
};

/** Somente leitura: semelhança entre os ciclos da rotação (nível, rótulo e motivos prontos da API). */
export function fetchCycleSimilarity(
  payload: { cycle_length: number; items: RedundancyPreviewItem[][] },
  signal?: AbortSignal,
): Promise<CycleSimilarityResponse> {
  return apiFetch('/workout-plan-templates/redundancy-cycles', { method: 'POST', body: JSON.stringify(payload), signal });
}

export type RedundancyDiagnosticPair = Omit<RedundancyPair, 'a_index' | 'b_index' | 'version'> & {
  a_item_id: number | null;
  b_item_id: number | null;
  a_exercise_name?: string | null;
  b_exercise_name?: string | null;
};

export type RedundancyDiagnosticSlot = {
  slot_id: number | null;
  sequence: number | null;
  name: string | null;
  weekday: number | null;
  pairs: RedundancyDiagnosticPair[];
};

export type RedundancyDiagnostic = { template_id: number; slots: RedundancyDiagnosticSlot[] };

/** Somente leitura: pares redundantes por dia da versão vigente do Modelo (o nível vem pronto da API). */
export function fetchRedundancyDiagnostic(templateId: number, signal?: AbortSignal): Promise<RedundancyDiagnostic> {
  return apiFetch(`/workout-plan-templates/${templateId}/redundancy-diagnostic`, { signal });
}
