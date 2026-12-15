'use client';

import { Badge, Button, Group, Stack, Text } from '@mantine/core';
import {
  strengthSetStatus,
  strengthTypeLabel,
  strengthWeightKg,
  type StrengthSeries,
} from '@/lib/workout-mode-strength';
import { formatWeight, type WeightUnit } from '@/lib/weight-units';

type Props = {
  series: readonly StrengthSeries[];
  /** Índice da série atual (posição do servidor); `series.length` = plano concluído. */
  currentIndex: number;
  /** Carga que o servidor devolveu para a série atual (`next_set_load.load_kg`). */
  currentLoadKg?: number | null;
  weightUnit: WeightUnit;
  /** Presente só quando a série atual é aquecimento: avança sem registrar. */
  onSkipWarmup?: () => void;
};

const STATUS_LABEL = { done: 'Feita', current: 'Atual', upcoming: '' } as const;

/** Plano por série do motor de força: tipo, reps, RPE, descanso e carga prevista. */
export function StrengthPlanSets({ series, currentIndex, currentLoadKg, weightUnit, onSkipWarmup }: Props) {
  return (
    <Stack gap={4} component="ol" aria-label="Plano por série" style={{ listStyle: 'none', margin: 0, padding: 0 }}>
      {series.map((item, index) => {
        const status = strengthSetStatus(index, currentIndex);
        const loadKg = strengthWeightKg(item, status === 'current' ? currentLoadKg : null);
        const reps = item.reps_min === item.reps_max ? `${item.reps_max}` : `${item.reps_min}-${item.reps_max}`;
        return (
          <li key={index} aria-current={status === 'current' ? 'step' : undefined} data-status={status}>
            <Group gap="xs" wrap="wrap" justify="space-between">
              <Text size="sm" fw={status === 'current' ? 700 : 400} c={status === 'done' ? 'dimmed' : undefined}>
                {index + 1}. {strengthTypeLabel(item.type)}
              </Text>
              <Group gap="xs" wrap="wrap">
                <Text size="sm">{reps} reps</Text>
                {item.rpe != null && <Text size="sm">RPE {item.rpe}</Text>}
                {item.rest_seconds != null && <Text size="sm">{item.rest_seconds}s</Text>}
                <Text size="sm">{loadKg != null ? formatWeight(loadKg, weightUnit) : 'carga livre'}</Text>
                {status === 'current' && onSkipWarmup && (
                  <Button size="compact-xs" variant="subtle" onClick={onSkipWarmup} aria-label="Pular aquecimento">
                    Pular aquecimento
                  </Button>
                )}
                {status !== 'upcoming' && (
                  <Badge size="xs" variant="light" color={status === 'done' ? 'gray' : 'blue'}>
                    {STATUS_LABEL[status]}
                  </Badge>
                )}
              </Group>
            </Group>
          </li>
        );
      })}
    </Stack>
  );
}
