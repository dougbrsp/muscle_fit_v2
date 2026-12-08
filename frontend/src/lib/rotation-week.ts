// Semana da rotação de alternativas escolhida na geração (#483). Só formata e lê o que o backend
// devolve (`GET /workout-plan-templates/{id}/rotation-weeks` e `generation_audit.rotation`): a conta de
// semana, ciclo e posição é do dono `api/app/generation/alternative_rotation.py`.

/** Uma semana oferecida pela rota `rotation-weeks`. */
export type RotationWeekOption = { week: number; monday: string; sunday: string; cycle_position: number };

/** Resposta de `GET /workout-plan-templates/{id}/rotation-weeks`. */
export type RotationWeeksResponse = {
  has_rotation: boolean;
  default_week: number;
  cycle_length: number;
  weeks: RotationWeekOption[];
};

/** `generation_audit.rotation` do rascunho ou da ficha salva. */
export type RotationReference = { week: number; monday: string | null; source: 'auto' | 'user' | null };

export function rotationWeeksPath(templateId: string | number, planDate?: string | null): string {
  const query = planDate ? `?plan_date=${encodeURIComponent(planDate)}` : '';
  return `/workout-plan-templates/${templateId}/rotation-weeks${query}`;
}

/** `AAAA-MM-DD` -> `dd/mm` fatiando o texto (sem `Date`, que leria UTC e mostraria o dia anterior). */
export function dayMonth(iso: string): string {
  const m = /^\d{4}-(\d{2})-(\d{2})/.exec(iso);
  return m ? `${m[2]}/${m[1]}` : iso;
}

/** "Semana N · seg dd/mm (posição X de Y no ciclo)", só com os campos da rota. */
export function rotationWeekOptionLabel(option: RotationWeekOption, cycleLength: number): string {
  return `Semana ${option.week} · seg ${dayMonth(option.monday)} (posição ${option.cycle_position} de ${cycleLength} no ciclo)`;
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
  const week = rec?.week;
  if (!rec || typeof week !== 'number' || !Number.isInteger(week)) return null;
  return {
    week,
    monday: typeof rec.monday === 'string' ? rec.monday : null,
    source: rec.source === 'auto' || rec.source === 'user' ? rec.source : null,
  };
}

/** "Semana da rotação: N (seg dd/mm)". */
export function rotationReferenceText(ref: RotationReference): string {
  return `Semana da rotação: ${ref.week}${ref.monday ? ` (seg ${dayMonth(ref.monday)})` : ''}`;
}

export function rotationSourceText(source: RotationReference['source']): string | null {
  if (source === 'user') return 'escolhida';
  if (source === 'auto') return 'automática';
  return null;
}
