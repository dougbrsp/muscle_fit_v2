/**
 * Aprimoramento de técnica (issue #196, ADR 0017). PURO: o frontend só guarda a
 * marcação pendente (antes da 1ª série) e lê o que a API devolve. Toda regra de
 * progressão mora no backend (`api/app/domain/form_practice.py`).
 */

import type { MidExerciseExtra, StoredWorkoutModeSession } from './workout-mode-types';

export const FORM_PRACTICE_LABEL = 'Aprimoramento de técnica';

export const FORM_PRACTICE_HELP = 'A execução fica no histórico e não conta para a progressão.';

/** Ajuda do campo no Registro de exercícios (treino já encerrado). */
export const FORM_PRACTICE_REGISTRO_HELP =
  'Fica no histórico e não conta para a progressão. Ao mudar, a progressão é reavaliada.';

type PendingSession = Pick<StoredWorkoutModeSession, 'form_practice_plan_exercise_ids'> | null | undefined;

/** Id do item da ficha: continuação (id sintético) resolve para o id ORIGINAL. */
export function resolveFormPracticePlanExerciseId(
  planExerciseId: number,
  midExerciseExtras: readonly MidExerciseExtra[] | null | undefined,
): number | null {
  const extra = midExerciseExtras?.find((item) => item.localId === planExerciseId);
  return extra ? extra.originalWorkoutPlanExerciseId : planExerciseId;
}

export function isFormPracticePending(session: PendingSession, planExerciseId: number | null | undefined): boolean {
  return planExerciseId != null && (session?.form_practice_plan_exercise_ids ?? []).includes(planExerciseId);
}

/** Devolve a sessão nova (imutável) com a marcação alternada. */
export function toggleFormPracticePending<T extends NonNullable<PendingSession>>(session: T, planExerciseId: number): T {
  const current = session.form_practice_plan_exercise_ids ?? [];
  const next = current.includes(planExerciseId)
    ? current.filter((id) => id !== planExerciseId)
    : [...current, planExerciseId];
  return { ...session, form_practice_plan_exercise_ids: next };
}

/** Remove o id das marcações pendentes (exercício criado no servidor, pulado ou treino encerrado). */
export function removeFormPracticePending(ids: readonly number[], planExerciseId: number | null | undefined): number[] {
  return ids.filter((id) => id !== planExerciseId);
}

/** Estado da marca devolvido pelo servidor na resposta de série (quem decide o travamento é ele). */
export type FormPracticeMark = { marked: boolean; locked: boolean };

/** Marca + id do EXERCÍCIO a que o estado se refere (continuação/2ª execução do item não herdam o travamento). */
export type FormPracticeServerState = FormPracticeMark & { exerciseId: number };

/** Lê `form_practice`/`form_practice_locked` da resposta de série; sem os campos (resposta antiga) = null. */
export function formPracticeStateFromSetResponse(
  saved: { form_practice?: boolean | null; form_practice_locked?: boolean | null } | null | undefined,
): FormPracticeMark | null {
  if (!saved || typeof saved.form_practice_locked !== 'boolean') return null;
  return { marked: isFormPracticeRow(saved), locked: saved.form_practice_locked };
}

/** Exercício criado/enfileirado: mantém o estado já conhecido do MESMO exercício (não reabre um travado). */
export function nextServerStateOnCreated(
  prev: FormPracticeServerState | undefined,
  exerciseId: number,
  marked: boolean,
): FormPracticeServerState {
  return prev && prev.exerciseId === exerciseId ? prev : { exerciseId, marked, locked: false };
}

/** #429: o botão Técnica aparece se marcado (mostra o estado) ou ainda alternável; travado e desmarcado some. */
export function showFormPracticeAction(marked: boolean, locked: boolean): boolean {
  return marked || !locked;
}

/** Corpo da criação do exercício: marca sempre explícita (vale também `false`). */
export function formPracticeCreateField(marked: boolean): { form_practice: boolean } {
  return { form_practice: marked };
}

/** Corpo do POST de série: leva a marca vigente enquanto não travada; o servidor ignora se já travou. */
export function exerciseFormPracticeField(state: FormPracticeMark): { exercise_form_practice?: boolean } {
  return state.locked ? {} : { exercise_form_practice: state.marked };
}

/** Linha da API (atividade/exercício): ausente ou null = false. */
export function isFormPracticeRow(row: { form_practice?: boolean | null } | null | undefined): boolean {
  return row?.form_practice === true;
}

/**
 * Resposta de série em voo: se o usuário mexeu na marca depois de o POST partir e o servidor ainda não
 * travou, vale a escolha mais recente (vai no próximo POST); travado, vale o servidor.
 */
export function reconcileMarkAfterResponse(
  sent: FormPracticeMark,
  latest: FormPracticeMark,
  fromServer: FormPracticeMark,
): FormPracticeMark {
  if (fromServer.locked || latest.locked || latest.marked === sent.marked) return fromServer;
  return { marked: latest.marked, locked: false };
}
