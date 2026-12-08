// Lógica pura da duplicação de exercício (#467): estado inicial a partir do
// original e corpo do `POST /exercises/{id}/duplicate`. Só copia valores do
// original; nenhum peso, limite ou default nasce aqui.

import type {
  ExerciseDetailResponse,
  ExerciseDuplicateLinkSafety,
  ExerciseDuplicatePayload,
  ExerciseEquipmentLink,
  ExerciseMuscleContribution,
} from '@/lib/exercise-catalog-admin-types';
import type { LoadConvention } from '@/lib/equipment-exercises-types';
import { MOVEMENT_OPTIONS } from '@/lib/movement-patterns';
import { parseMeasure } from '@/lib/set-measures';
import type { EquipmentExerciseSafety } from '@/lib/training-safety';

export function numberOrBlank(value: unknown): number | '' {
  if (value === null || value === undefined || value === '') return '';
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : '';
}

export function numberOrNull(value: number | string | ''): number | null {
  if (value === '' || value === null || value === undefined) return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

export type DuplicateContributionRow = {
  muscle_group_id: number;
  muscle_group_name: string;
  role: ExerciseMuscleContribution['role'];
  stimulus_weight: number;
  fatigue_weight: number;
};

export type DuplicateLinkRow = {
  equipment_id: number;
  equipment_name: string;
  notes: string | null;
  /** Ausente/`null` = não envia (o vínculo novo nasce `total`). */
  load_convention?: LoadConvention | null;
  /** Ausente = vínculo vai sem `safety` (sem permissão, par sem override ou vínculo novo). */
  safety?: ExerciseDuplicateLinkSafety;
};

export type DuplicateState = {
  originalName: string;
  name: string;
  body_position: string;
  movement: string;
  trajectory: string;
  biomechanical_pattern: string;
  primary_joint: string;
  resistance_vector: string;
  keywords: string;
  description: string;
  is_unilateral: boolean;
  /** `null` = não informado no original; fica `null` até o admin mexer no Switch. */
  is_compound: boolean | null;
  /** Valor do Select ('' = sem padrão). */
  default_measure: string;
  /** Valor bruto do original: vai como veio se o Select não mudou (valor desconhecido do bundle não se perde). */
  loaded_default_measure: string | null;
  is_laboral: boolean;
  laboral_default_sets: number | '';
  laboral_default_reps: number | '';
  laboral_default_load_kg: number | '';
  contributions: DuplicateContributionRow[];
  links: DuplicateLinkRow[];
};

function pairSafety(safety: EquipmentExerciseSafety | undefined): ExerciseDuplicateLinkSafety | undefined {
  if (!safety) return undefined;
  const techniques = safety.techniques ?? {};
  // Par sem override não tem o que copiar; omitir evita gravar linha vazia.
  if (safety.max_safe_rpe_override == null && !safety.safety_notes && Object.keys(techniques).length === 0) return undefined;
  return { max_safe_rpe_override: safety.max_safe_rpe_override, safety_notes: safety.safety_notes, techniques };
}

export function initialDuplicateState(
  detail: ExerciseDetailResponse['exercise'],
  contributions: ExerciseMuscleContribution[],
  links: ExerciseEquipmentLink[],
  safetyByLink: Record<number, EquipmentExerciseSafety | undefined>,
  canSafety: boolean,
): DuplicateState {
  return {
    originalName: detail.name || '',
    name: `${detail.name || ''} (cópia)`,
    body_position: detail.body_position || '',
    // Valor legado fora do espelho vira '' (o POST /duplicate recusa com 422).
    movement: MOVEMENT_OPTIONS.some((o) => o.value === detail.movement) ? (detail.movement as string) : '',
    trajectory: detail.trajectory || '',
    biomechanical_pattern: detail.biomechanical_pattern || '',
    primary_joint: detail.primary_joint || '',
    resistance_vector: detail.resistance_vector || '',
    keywords: detail.keywords || '',
    description: detail.description || '',
    is_unilateral: Boolean(Number(detail.is_unilateral ?? 0)),
    is_compound: detail.is_compound == null ? null : Boolean(Number(detail.is_compound)),
    default_measure: parseMeasure(detail.default_measure)?.value ?? '',
    loaded_default_measure: detail.default_measure ?? null,
    is_laboral: Boolean(Number(detail.is_laboral ?? 0)),
    laboral_default_sets: numberOrBlank(detail.laboral_default_sets),
    laboral_default_reps: numberOrBlank(detail.laboral_default_reps),
    laboral_default_load_kg: numberOrBlank(detail.laboral_default_load_kg),
    contributions: contributions.map((c) => ({
      muscle_group_id: c.muscle_group_id,
      muscle_group_name: c.muscle_group_name,
      role: c.role,
      stimulus_weight: Number(c.stimulus_weight),
      fatigue_weight: Number(c.fatigue_weight),
    })),
    links: links.map((link) => {
      const safety = canSafety ? pairSafety(safetyByLink[link.id]) : undefined;
      return {
        equipment_id: link.equipment_id,
        equipment_name: link.equipment_name,
        notes: link.notes ?? null,
        load_convention: link.load_convention ?? null,
        ...(safety ? { safety } : {}),
      };
    }),
  };
}

/** Mensagem do campo nome, ou `null` se o nome serve. */
export function validateDuplicateName(state: Pick<DuplicateState, 'name' | 'originalName'>): string | null {
  const name = state.name.trim();
  if (!name) return 'Informe o nome do novo exercício.';
  if (name.toLocaleLowerCase('pt-BR') === state.originalName.trim().toLocaleLowerCase('pt-BR')) {
    return 'Use um nome diferente do original.';
  }
  return null;
}

export function buildDuplicatePayload(state: DuplicateState): ExerciseDuplicatePayload {
  const measureUnchanged = state.default_measure === (parseMeasure(state.loaded_default_measure)?.value ?? '');
  return {
    name: state.name.trim(),
    body_position: state.body_position.trim() || null,
    movement: state.movement.trim() || null,
    trajectory: state.trajectory.trim() || null,
    biomechanical_pattern: state.biomechanical_pattern.trim() || null,
    primary_joint: state.primary_joint.trim() || null,
    resistance_vector: state.resistance_vector.trim() || null,
    keywords: state.keywords.trim() || null,
    description: state.description.trim() || null,
    is_unilateral: state.is_unilateral,
    is_compound: state.is_compound,
    default_measure: measureUnchanged ? state.loaded_default_measure : state.default_measure || null,
    is_laboral: state.is_laboral,
    laboral_default_sets: numberOrNull(state.laboral_default_sets),
    laboral_default_reps: numberOrNull(state.laboral_default_reps),
    laboral_default_load_kg: numberOrNull(state.laboral_default_load_kg),
    muscle_contributions: state.contributions.map((c) => ({
      muscle_group_id: c.muscle_group_id,
      role: c.role,
      stimulus_weight: c.stimulus_weight,
      fatigue_weight: c.fatigue_weight,
    })),
    equipment_links: state.links.map((link) => ({
      equipment_id: link.equipment_id,
      ...(link.notes ? { notes: link.notes } : {}),
      ...(link.load_convention ? { load_convention: link.load_convention } : {}),
      ...(link.safety ? { safety: link.safety } : {}),
    })),
  };
}
