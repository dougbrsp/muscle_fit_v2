'use client';

import { Center } from '@mantine/core';
import { useEffect } from 'react';
import { reloadOnceOnChunkError } from '@/mobile/screens/chunk-error';
import { RecoverableError } from '@/components/RecoverableError';
import { WM_COLOR } from './modo-treino/ui/workout-mode-css-vars';

/**
 * Error boundary das telas full-screen (ex.: `/modo-treino`), mesmo papel do
 * `(app)/error.tsx` (M56): erro de render no meio do treino não derruba o app
 * nem a sessão; "Tentar de novo" re-renderiza a tela.
 */
export default function FullscreenError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error(error);
    reloadOnceOnChunkError(error);
  }, [error]);

  return (
    <Center style={{ minHeight: '100vh', background: WM_COLOR.bg }} p="md">
      <RecoverableError
        title="Algo deu errado nesta tela"
        description="Um erro inesperado impediu esta tela de carregar. Você continua conectado — tente de novo."
        onRetry={reset}
      />
    </Center>
  );
}
