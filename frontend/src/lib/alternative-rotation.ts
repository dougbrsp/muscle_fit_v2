// Rotação semanal das alternativas de uma posição (#356). Só LEITURA do espelho gerado
// (`alternative_rotation` em motor-constants.generated.json; dono: api/app/generation/alternative_rotation.py).
// Aqui não há regra: nada de módulo/ciclo, nem número de opções escrito à mão.
import motorConstants from '@/lib/motor-constants.generated.json';
import type { WorkoutPlanTemplateSlotPayload } from '@/lib/workout-plan-templates-types';

type RotationMirror = {
  max_options: number;
  option_by_week: Record<string, number[]>;
  reason_labels: Record<string, string>;
};
const ROTATION: RotationMirror = motorConstants.alternative_rotation;

/** Máximo de opções por posição (a opção 1 mais as alternativas). */
export const MAX_ALTERNATIVE_OPTIONS: number = ROTATION.max_options;

/**
 * Opção (1-based) usada na semana `week` (1-based) por uma posição com `optionsCount` opções, lida da tabela do
 * espelho. Fora da tabela devolve 1: nunca se calcula a rotação aqui.
 */
export function optionForWeek(optionsCount: number, week: number): number {
  return ROTATION.option_by_week[String(optionsCount)]?.[week - 1] ?? 1;
}

type PayloadItem = WorkoutPlanTemplateSlotPayload['items'][number];

/** Nº de opções do item (1 + alternativas). */
export function itemOptionsCount(item: Pick<PayloadItem, 'alternatives'>): number {
  return 1 + (item.alternatives?.length ?? 0);
}

/** Maior nº de opções entre os itens: o seletor de semana vai de 1 até ele. */
export function maxOptionsInSlots(slots: readonly Pick<WorkoutPlanTemplateSlotPayload, 'items'>[]): number {
  return slots.reduce((max, slot) => slot.items.reduce((m, it) => Math.max(m, itemOptionsCount(it)), max), 1);
}

/**
 * Cópia do payload de `slotsToPayload` com o par de cada item que tem alternativas trocado pela opção da semana
 * (sem a chave `alternatives`). Itens sem alternativas ficam iguais. Só para PRÉVIAS; o salvar usa o payload direto.
 */
export function slotsForRotationWeek(
  slots: readonly WorkoutPlanTemplateSlotPayload[],
  week: number,
): WorkoutPlanTemplateSlotPayload[] {
  return slots.map((slot) => ({
    ...slot,
    items: slot.items.map((item) => {
      if (!item.alternatives?.length) return item;
      const { alternatives, ...rest } = item;
      const pair = [{ mapping_id: item.mapping_id, equipment_id: item.equipment_id }, ...alternatives][
        optionForWeek(1 + alternatives.length, week) - 1
      ];
      return { ...rest, mapping_id: pair.mapping_id, equipment_id: pair.equipment_id };
    }),
  }));
}

/** Registro de `generation_audit.alternative_rotations[]` já lido para a tela. */
export type RotationAuditEntry = {
  chosenOption: number;
  optionsCount: number;
  rotationWeek: number | null;
  predictedOption: number | null;
  reason: string | null;
  /** Rótulo do espelho; motivo sem rótulo cai no próprio código. */
  reasonLabel: string | null;
  /** A opção escolhida difere da prevista pela rotação (a prevista não coube). */
  isFallback: boolean;
};

function asRecord(v: unknown): Record<string, unknown> | null {
  return v != null && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null;
}
const asInt = (v: unknown): number | null => (typeof v === 'number' && Number.isInteger(v) ? v : null);

/**
 * `mapping_id escolhido -> entrada`. Aceita o `generation_audit` na raiz, `{generation_audit}` ou
 * `{raw_payload:{generation_audit}}`. Tolera chave ausente e registro malformado (é ignorado). O casamento com a
 * linha da ficha é por `chosen.mapping_id`, não por `sequence`.
 */
export function rotationAuditByMapping(source: unknown): Map<number, RotationAuditEntry> {
  const out = new Map<number, RotationAuditEntry>();
  const root = asRecord(source);
  const audit = asRecord(asRecord(root?.raw_payload)?.generation_audit) ?? asRecord(root?.generation_audit) ?? root;
  const list = audit?.alternative_rotations;
  if (!Array.isArray(list)) return out;
  for (const raw of list) {
    const rec = asRecord(raw);
    const mappingId = asInt(asRecord(rec?.chosen)?.mapping_id);
    const chosenOption = asInt(rec?.chosen_option);
    const optionsCount = asInt(rec?.options_count);
    if (!rec || mappingId == null || chosenOption == null || optionsCount == null) continue;
    const predictedOption = asInt(rec.predicted_option);
    const reason = typeof rec.reason === 'string' ? rec.reason : null;
    out.set(mappingId, {
      chosenOption,
      optionsCount,
      rotationWeek: asInt(rec.rotation_week),
      predictedOption,
      reason,
      reasonLabel: reason == null ? null : (ROTATION.reason_labels[reason] ?? reason),
      isFallback: predictedOption != null && predictedOption !== chosenOption,
    });
  }
  return out;
}

/** Texto do selo ("Opção 2 de 3"), único para as telas. */
export function optionBadgeText(chosenOption: number, optionsCount: number): string {
  return `Opção ${chosenOption} de ${optionsCount}`;
}
