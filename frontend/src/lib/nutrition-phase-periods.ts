// Períodos de refeed e diet break (#385, L93c2). Só transporte: tetos e rótulos vêm da API (`constants`) e do
// espelho do motor; sem regra numérica aqui.
import { apiFetch } from './api';
import type { NutritionCode } from './nutrition-constants';

export type PhasePeriod = {
  id: number;
  user_id: number;
  kind: NutritionCode;
  starts_on: string;
  ends_on: string;
  created_at?: string | null;
  cancelled_at?: string | null;
  cancelled: boolean;
  // Calculado pela API (cancelado ou fim já passou, no fuso do usuário); a home só mostra ended=false.
  ended: boolean;
  // Vai treinar nesses dias? (#695). null ou ausente (API anterior) = não informado.
  training_expected?: boolean | null;
  // Texto pronto do que o app supõe sem resposta; null com resposta, ausente na API anterior.
  training_unanswered_note?: string | null;
};

export type PhasePeriodList = {
  user_id: number;
  items: PhasePeriod[];
  constants: { max_days: Record<string, number> };
};

export type PhasePeriodInput = { kind: NutritionCode; starts_on: string; ends_on: string; training_expected?: boolean | null; user_id?: number | null };

export const phasePeriodKeys = {
  all: ['nutrition-phase-periods'] as const,
  list: (userId: number | null) => ['nutrition-phase-periods', userId] as const,
};

const userQuery = (userId?: number | null) => (userId == null ? '' : `?user_id=${encodeURIComponent(String(userId))}`);

export function fetchPhasePeriods(userId?: number | null): Promise<PhasePeriodList> {
  return apiFetch<PhasePeriodList>(`/nutrition/phase-periods${userQuery(userId)}`);
}

export function createPhasePeriod(input: PhasePeriodInput): Promise<{ status: string; item: PhasePeriod }> {
  const { user_id: userId, ...rest } = input;
  return apiFetch(`/nutrition/phase-periods`, {
    method: 'POST',
    body: JSON.stringify(userId == null ? rest : { ...rest, user_id: userId }),
  });
}

// Troca só a resposta, sem apagar o período; `null` volta a "não informado".
export function setPhasePeriodTraining(id: number, trainingExpected: boolean | null): Promise<{ status: string; item: PhasePeriod }> {
  return apiFetch(`/nutrition/phase-periods/${id}`, { method: 'PATCH', body: JSON.stringify({ training_expected: trainingExpected }) });
}

// O cancelamento é por id: o backend resolve o dono e o acesso (404 se alheio), sem `user_id`.
export function cancelPhasePeriod(id: number): Promise<{ status: string; item: PhasePeriod }> {
  return apiFetch(`/nutrition/phase-periods/${id}/cancel`, { method: 'POST' });
}
