import { buildMuscleMapItems } from './workout-mode-types';
import type { WorkoutPlanExercise } from './workout-plans-types';

/**
 * Agrega a ficha em itens do `MuscleBodyMap`, um por grupo: principal em
 * qualquer exercício vence secundário. Espelha a agregação por grupo de
 * `resolve_plan_muscle_slugs` (`api/app/services.py`), com o nome do grupo
 * exato (sem dividir por vírgula).
 */
export function buildPlanMuscleMapItems(
  exercises: ReadonlyArray<Pick<WorkoutPlanExercise, 'muscle_primary' | 'muscle_secondary' | 'secondary_muscles'>>,
) {
  const byGroup = new Map<string, ReturnType<typeof buildMuscleMapItems>[number]>();
  for (const ex of exercises) {
    for (const item of buildMuscleMapItems(ex.muscle_primary, null)) byGroup.set(item.muscle_group, item);
  }
  for (const ex of exercises) {
    for (const item of buildMuscleMapItems(null, ex.muscle_secondary, ex.secondary_muscles)) {
      if (!byGroup.has(item.muscle_group)) byGroup.set(item.muscle_group, item);
    }
  }
  return [...byGroup.values()];
}
