'use client';

import { useMemo } from 'react';
import { Center, Text } from '@mantine/core';
import { IconVectorTriangle } from '@tabler/icons-react';
import { useChartScheme } from '@/components/charts/chartTheme';
import { MuscleBodyMapLazy as MuscleBodyMap } from '@/components/MuscleBodyMapLazy';
import { buildPlanMuscleMapItems } from '@/lib/plan-muscle-map';
import { muscleMapColors, muscleMapLegend } from '@/lib/workout-mode-types';
import type { WorkoutPlanExercise } from '@/lib/workout-plans-types';

type Props = {
  /** Exercícios da ficha SALVA (não os do formulário em edição). */
  exercises: WorkoutPlanExercise[] | undefined;
};

/**
 * Mapa muscular (frente + costas) de uma ficha salva: o mesmo `MuscleBodyMap`
 * do Modo Treino, com a legenda Principal/Secundário.
 */
export function PlanMuscleMap({ exercises }: Props) {
  const scheme = useChartScheme();
  const items = useMemo(() => buildPlanMuscleMapItems(exercises ?? []), [exercises]);
  const colors = useMemo(() => muscleMapColors(scheme), [scheme]);
  const legend = useMemo(() => muscleMapLegend(scheme), [scheme]);

  if (items.length === 0) {
    return (
      <Center style={{ flexDirection: 'column', gap: 8, minHeight: 160 }}>
        <IconVectorTriangle size={32} color="var(--mf-ink-2)" />
        <Text size="sm" c="var(--mf-ink-2)">
          Mapa muscular indisponível para esta ficha.
        </Text>
      </Center>
    );
  }

  return <MuscleBodyMap items={items} colors={colors} legend={legend} />;
}
