'use client';

import { ActionIcon, Tooltip } from '@mantine/core';
import { IconPlayerPlay, IconVolume, IconVolumeOff } from '@tabler/icons-react';
import { useSyncExternalStore } from 'react';
import { replayWorkoutJob, subscribeWorkoutSpeech, workoutSpeechState } from '@/lib/workout-mode-speech';
import { WM_COLOR } from './ui/workout-mode-css-vars';

const LABELS = {
  idle: 'Ouvir de novo',
  loading: 'Carregando áudio',
  playing: 'Tocando áudio',
  unavailable: 'Áudio indisponível',
} as const;

/**
 * #626: "Ouvir de novo" nos cards de IA do Modo Treino. O card só passa
 * `jobId` com a preferência "Resposta falada" ligada; sem ele, nada.
 */
export function SpeechReplayButton({ jobId }: { jobId?: string | null }) {
  // Mesmo leitor no servidor: no export estático o módulo está vazio ("idle").
  const read = () => workoutSpeechState(jobId ?? '');
  const state = useSyncExternalStore(subscribeWorkoutSpeech, read, read);
  if (!jobId) return null;
  const Icon = state === 'unavailable' ? IconVolumeOff : state === 'playing' ? IconVolume : IconPlayerPlay;
  const button = (
    <ActionIcon
      size={44}
      radius="xl"
      variant="subtle"
      color="mf"
      aria-label={LABELS[state]}
      data-state={state}
      loading={state === 'loading'}
      onClick={() => void replayWorkoutJob(jobId)}
      style={{ flexShrink: 0 }}
    >
      <Icon size={20} style={{ color: state === 'unavailable' ? WM_COLOR.textMuted : undefined }} />
    </ActionIcon>
  );
  return state === 'unavailable' ? <Tooltip label="Áudio indisponível" events={{ hover: true, focus: true, touch: true }}>{button}</Tooltip> : button;
}
