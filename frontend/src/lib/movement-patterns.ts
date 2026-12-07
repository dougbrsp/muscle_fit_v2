// Movimento canônico do exercício (#460, ADR 0062): `exercise_catalog.movement` guarda o
// rótulo do dono (backend `domain/movement_patterns.py`); aqui só se lê o espelho gerado.
import motorConstants from '@/lib/motor-constants.generated.json';

export type MovementOption = { value: string; label: string; code: string };

// O valor gravado é o próprio rótulo; `code` é o identificador estável do dono.
export const MOVEMENT_OPTIONS: MovementOption[] = motorConstants.movement_patterns.map((p) => ({
  code: p.code,
  value: p.label,
  label: p.label,
}));

export const NO_MOVEMENT_LABEL: string = motorConstants.movement_unclassified_label;

const FORA_DO_PADRAO = ' (fora do padrão)';

/** Opções do Select: as do dono e, se `current` for um valor legado fora da lista, ele como opção extra. */
export function movementSelectData(current: string | null | undefined): Pick<MovementOption, 'value' | 'label'>[] {
  const legacy = (current ?? '').trim();
  if (!legacy || MOVEMENT_OPTIONS.some((o) => o.value === legacy)) return MOVEMENT_OPTIONS;
  return [...MOVEMENT_OPTIONS, { value: legacy, label: `${legacy}${FORA_DO_PADRAO}` }];
}
