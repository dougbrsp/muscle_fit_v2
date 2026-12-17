import type { BodyCompositionEntry } from '@/lib/physical-indicators-types';

// Espelha WEIGH_CONTEXTS em api/app/body_composition.py (valor fechado; o backend valida).
export const WEIGH_CONTEXT_OPTIONS = [{ value: 'post_workout', label: 'Pesagem após treino/cardio' }] as const;
export type WeighContext = (typeof WEIGH_CONTEXT_OPTIONS)[number]['value'];

export const WEIGH_CONTEXT_POST_WORKOUT: WeighContext = 'post_workout';

// shortcut: weigh_context vive aqui porque physical-indicators-types.ts é de outro dono; mover para lá depois.
export type WeighedBodyCompositionEntry = BodyCompositionEntry & { weigh_context?: string | null };

export function weighContextLabel(value: string | null | undefined): string | null {
  return WEIGH_CONTEXT_OPTIONS.find((o) => o.value === value)?.label ?? null;
}

/** "HH:MM" de um measured_at ('2026-12-17T08:30:00', '2026-12-17 08:30:00' ou só hora). */
export function timeOfMeasuredAt(measuredAt: string | null | undefined): string {
  const m = measuredAt?.match(/(\d{2}):(\d{2})/);
  return m ? `${m[1]}:${m[2]}` : '';
}

/** Hora atual do dispositivo como "HH:MM", só se a data for hoje (pesagem nova). */
export function defaultWeighTime(localDate: string | null | undefined, now: Date = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, '0');
  const today = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
  return localDate === today ? `${pad(now.getHours())}:${pad(now.getMinutes())}` : '';
}

/** Horário após trocar a data: horário editado à mão é preservado; senão segue a regra de hoje/dia passado. */
export function weighTimeOnDateChange(
  newDate: string,
  currentTime: string,
  userEditedTime: boolean,
  now: Date = new Date(),
): string {
  return userEditedTime ? currentTime : defaultWeighTime(newDate, now);
}

/** Monta o measured_at enviado; vazio vira null (o backend preenche se for hoje). */
export function buildMeasuredAt(localDate: string | null | undefined, time: string): string | null {
  return localDate && time ? `${localDate}T${time}:00` : null;
}
