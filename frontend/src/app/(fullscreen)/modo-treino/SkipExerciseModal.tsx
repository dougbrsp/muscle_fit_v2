'use client';

import { Badge, Group, Modal, Stack, Text, UnstyledButton } from '@mantine/core';
import { IconPhoto } from '@tabler/icons-react';
import { WM_COLOR, WORKOUT_MODE_SHEET_CLASS_NAMES } from './ui/workout-mode-css-vars';

export type SkipExerciseModalItem = {
  workoutPlanExerciseId: number;
  exerciseName: string;
  muscleGroup?: string | null;
  equipmentName?: string | null;
  equipmentPhotoUrl?: string | null;
};

type Props = {
  opened: boolean;
  onClose: () => void;
  items: SkipExerciseModalItem[];
  onSelect: (workoutPlanExerciseId: number) => void;
};

/**
 * Modal de escolha de próximo exercício, aberto pelos pontos de disparo de
 * "Pular" (`SetLoggerCard` e `NextExercisePreviewCard`, Parte B). Lista os
 * itens da ficha ainda pendentes (o exercício sendo pulado já vem excluído
 * por quem chama) — a escolha define a prioridade do próximo item, com
 * precedência sobre a ordem/sequence original da ficha.
 */
export function SkipExerciseModal({ opened, onClose, items, onSelect }: Props) {
  return (
    <Modal classNames={WORKOUT_MODE_SHEET_CLASS_NAMES} opened={opened} onClose={onClose} title="Fazer qual exercício agora?" radius="xl" centered>
      <Stack gap="xs">
        {items.length === 0 && (
          <Text size="sm" c={WM_COLOR.textMuted}>
            Não há outro exercício pendente nesta ficha.
          </Text>
        )}
        {items.map((item) => (
          <UnstyledButton
            key={item.workoutPlanExerciseId}
            onClick={() => onSelect(item.workoutPlanExerciseId)}
            p="sm"
            style={{ borderRadius: 'var(--mantine-radius-xl)', border: `1px solid ${WM_COLOR.border}` }}
          >
            <Group gap="sm" wrap="nowrap" align="center">
              {item.equipmentPhotoUrl ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img
                  src={item.equipmentPhotoUrl}
                  alt={item.equipmentName || item.exerciseName}
                  width={64}
                  height={64}
                  style={{ objectFit: 'cover', borderRadius: 12, flexShrink: 0 }}
                />
              ) : (
                <IconPhoto size={64} style={{ color: WM_COLOR.textMuted, flexShrink: 0 }} />
              )}
              <div>
                <Text fw={800} fz="md" lh={1.2} c={WM_COLOR.text}>
                  {item.exerciseName}
                </Text>
                <Group gap={6} mt={4}>
                  {item.muscleGroup && (
                    <Badge size="sm" variant="light" color="mf">
                      {item.muscleGroup}
                    </Badge>
                  )}
                  {item.equipmentName && (
                    <Badge size="sm" variant="light" color="grape">
                      {item.equipmentName}
                    </Badge>
                  )}
                </Group>
              </div>
            </Group>
          </UnstyledButton>
        ))}
      </Stack>
    </Modal>
  );
}
