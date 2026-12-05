import { useMutation, useQueryClient } from '@tanstack/react-query';
import { resetExerciseProgression } from '@/lib/dashboard-api';
import { fmtDate } from '@/lib/dashboard-format';

/** #421: textos e lógica comuns do "Reiniciar progressão" (desktop e celular). O backend decide tudo. */
export const RESET_ACTION_LABEL = 'Reiniciar progressão';
export const RESET_CONFIRM_TITLE = 'Reiniciar progressão deste exercício?';
export const RESET_CONFIRM_TEXT =
  'A sugestão de carga, a progressão, os recordes e o 1RM estimado deste exercício recomeçam do zero em todos os aparelhos e academias. O diário continua com os treinos. Não é possível desfazer.';
export const RESET_CONFIRM_BUTTON = 'Reiniciar';
export const RESET_ERROR_TITLE = 'Não foi possível reiniciar';
export const RESET_ERROR_FALLBACK = 'Não foi possível reiniciar a progressão.';
export const RESET_DONE_TEXT = 'Progressão reiniciada.';
export const RESET_EMPTY_TITLE = 'Sem referência desde o reinício';
export const RESET_EMPTY_DESCRIPTION = 'A primeira execução válida vira a nova base.';

export function resetAtText(resetAt: string): string {
  return `Progressão reiniciada em ${fmtDate(resetAt)}`;
}

/** Só combina o status pronto do backend com a data do reinício; sem regra numérica. */
export function isNoReferenceAfterReset(status: string, resetAt: string | null | undefined): boolean {
  return status === 'INSUFFICIENT_DATA' && !!resetAt;
}

export function useResetProgression(exerciseId: number, onSuccess?: () => void) {
  const qc = useQueryClient();
  const mutation = useMutation({
    mutationFn: () => resetExerciseProgression(exerciseId),
    onSuccess: () => {
      onSuccess?.();
      qc.invalidateQueries({ queryKey: ['dashboard'] });
    },
  });
  const errorMessage = mutation.error instanceof Error ? mutation.error.message : RESET_ERROR_FALLBACK;
  return { mutation, errorMessage };
}
