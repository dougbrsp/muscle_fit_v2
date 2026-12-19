import { apiFetch } from './api';
import { getApiBaseUrl } from './config';
import { formatDateBR } from './physical-indicators-types';

// Passos diários (#590). Média, último registro e teto vêm prontos do dono
// `api/app/domain/steps.py` (via `GET /steps`): a tela só exibe.

export type StepsDay = { local_date: string; steps: number | null; source: string | null; registered: boolean };

export type StepsLatest = { local_date: string; steps: number; source: string; is_today: boolean; days_ago: number };

export type StepsPeriodResponse = {
  date_from: string;
  date_to: string;
  days: StepsDay[];
  latest: StepsLatest | null;
  avg_7d: { value: number | null; days_count: number; window_days: number; window_start: string; window_end: string };
  max_steps_per_day: number;
  /** Hoje (AAAA-MM-DD) no fuso do usuário, vindo da API. */
  today: string;
};

/** Data padrão do registro manual: `today` da API; antes dos dados, a data local do navegador (nunca UTC). */
export function stepsDefaultDate(today: string | undefined, now: Date = new Date()): string {
  if (today) return today;
  const p = (n: number) => String(n).padStart(2, '0');
  return `${now.getFullYear()}-${p(now.getMonth() + 1)}-${p(now.getDate())}`;
}

export type StepsIngestToken = {
  id: number;
  prefix: string;
  created_at: string | null;
  last_used_at: string | null;
  revoked_at: string | null;
  revoked: boolean;
};

/** Resposta de `POST /steps/ingest-tokens`: o token cru só vem aqui, uma vez. */
export type CreatedStepsIngestToken = { status: string; id: number; prefix: string; token: string };

export const STEPS_QUERY_KEY = ['steps'] as const;
export const STEPS_TOKENS_QUERY_KEY = ['steps', 'ingest-tokens'] as const;
// Fonte gravada pelo registro manual da tela.
export const STEPS_MANUAL_SOURCE = 'manual';

export function fetchSteps() {
  return apiFetch<StepsPeriodResponse>('/steps');
}

export function logSteps(body: { date: string; steps: number; source: string }) {
  return apiFetch('/steps', { method: 'POST', body: JSON.stringify(body) });
}

export function fetchStepsIngestTokens() {
  return apiFetch<{ items: StepsIngestToken[] }>('/steps/ingest-tokens');
}

export function createStepsIngestToken() {
  return apiFetch<CreatedStepsIngestToken>('/steps/ingest-tokens', { method: 'POST' });
}

export function revokeStepsIngestToken(id: number) {
  return apiFetch(`/steps/ingest-tokens/${id}`, { method: 'DELETE' });
}

/** URL da ingestão externa a partir da base da API, sem barra dupla. */
export function stepsIngestUrl(apiBaseUrl: string = getApiBaseUrl()): string {
  return `${apiBaseUrl.replace(/\/+$/, '')}/ingest/steps`;
}

/** Linhas do gráfico: dia sem registro fica `null` (lacuna), nunca 0. */
export function stepsChartRows(days: StepsDay[]): { data: string; steps: number | null }[] {
  return days.map((day) => ({ data: formatDateBR(day.local_date).slice(0, 5), steps: day.registered ? day.steps : null }));
}

/** Rótulo do último registro; "hoje" e N dias vêm prontos da API. */
export function stepsLatestLabel(latest: StepsLatest | null): string {
  if (!latest) return 'Nenhum registro de passos';
  if (latest.is_today) return `Hoje (${formatDateBR(latest.local_date)})`;
  const dias = latest.days_ago === 1 ? '1 dia' : `${latest.days_ago} dias`;
  return `Último registro há ${dias} (${formatDateBR(latest.local_date)})`;
}
