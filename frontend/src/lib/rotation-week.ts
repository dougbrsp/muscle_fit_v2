// Ciclo da rotação de alternativas escolhido na geração (#483, #510). Só formata e lê o que o backend
// devolve (`GET /workout-plan-templates/{id}/rotation-weeks` e `generation_audit.rotation`): a conta de
// ciclo e posição é do dono `api/app/generation/alternative_rotation.py`.

/** Um ciclo oferecido pela rota `rotation-weeks` (`week` é o número do ciclo, nome legado). */
export type RotationWeekOption = { week: number; cycle_position: number };

/** Resposta de `GET /workout-plan-templates/{id}/rotation-weeks`. */
export type RotationWeeksResponse = {
  has_rotation: boolean;
  default_week: number;
  cycle_length: number;
  weeks: RotationWeekOption[];
};

/** `generation_audit.rotation` do rascunho ou da ficha salva. */
export type RotationReference = { week: number; source: 'auto' | 'user' | null };

/** `templateSlotSequence`: dia escolhido (texto numérico); vazio ou automático = sem parâmetro. */
export function rotationWeeksPath(templateId: string | number, templateSlotSequence?: string | null): string {
  const slot = templateSlotSequence != null && /^\d+$/.test(templateSlotSequence) ? templateSlotSequence : null;
  const query = slot ? `?template_slot_sequence=${slot}` : '';
  return `/workout-plan-templates/${templateId}/rotation-weeks${query}`;
}

/** "Ciclo N (posição X de Y no ciclo)", só com os campos da rota. */
export function rotationWeekOptionLabel(option: RotationWeekOption, cycleLength: number): string {
  return `Ciclo ${option.week} (posição ${option.cycle_position} de ${cycleLength} no ciclo)`;
}

/**
 * Semana a enviar em `rotation_week`: só a escolha do usuário que difere do padrão e que a rota ofereceu.
 * `null` = não enviar (o backend segue o automático de hoje).
 */
export function rotationWeekToSend(choice: number | null, data: RotationWeeksResponse | null | undefined): number | null {
  if (choice == null || !data?.has_rotation || choice === data.default_week) return null;
  return data.weeks.some((w) => w.week === choice) ? choice : null;
}

function asRecord(v: unknown): Record<string, unknown> | null {
  return v != null && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null;
}

/**
 * Lê `generation_audit.rotation`. Aceita o rascunho (`{raw_payload:{generation_audit}}`) e o `raw_payload` da ficha
 * salva (`{generation_audit}`). Ausente ou malformado (ficha antiga, Modelo sem rotação) = `null`.
 */
export function rotationReference(source: unknown): RotationReference | null {
  const root = asRecord(source);
  const audit = asRecord(asRecord(root?.raw_payload)?.generation_audit) ?? asRecord(root?.generation_audit);
  const rec = asRecord(audit?.rotation);
  // Ficha nova traz `cycle`; ficha antiga só `week`.
  const week = typeof rec?.cycle === 'number' ? rec.cycle : rec?.week;
  if (!rec || typeof week !== 'number' || !Number.isInteger(week)) return null;
  return {
    week,
    source: rec.source === 'auto' || rec.source === 'user' ? rec.source : null,
  };
}

/** "Ciclo da rotação: N". */
export function rotationReferenceText(ref: RotationReference): string {
  return `Ciclo da rotação: ${ref.week}`;
}

export function rotationSourceText(source: RotationReference['source']): string | null {
  if (source === 'user') return 'escolhida';
  if (source === 'auto') return 'automática';
  return null;
}
