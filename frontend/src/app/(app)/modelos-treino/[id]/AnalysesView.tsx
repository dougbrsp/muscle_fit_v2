'use client';

import { SimpleGrid, Stack, Text } from '@mantine/core';
import type { ReactNode } from 'react';
import { BRAND } from '@/theme';

type Props = {
  /** Faixa "Prévia: Semana N" (mesmo `rotationWeek` da Semana). */
  weekSelector?: ReactNode;
  /** Cards compactos (ex-janelas flutuantes), montados pelo builder com as MESMAS queries. */
  cards: ReactNode;
  /** Painéis completos (metodologia, intensidade × densidade, prévias de ativação), montados pelo builder. */
  panels: ReactNode;
};

/** Aba Análises do editor desktop (#494): só organiza blocos prontos do builder; nenhuma query ou cálculo aqui. */
export function AnalysesView({ weekSelector, cards, panels }: Props) {
  return (
    <Stack gap="md" data-testid="analyses-view">
      {weekSelector}
      <Text size="sm" c={BRAND.textMuted}>
        Leituras do rascunho em tela. Cada painel tem a sua unidade: não compare números de painéis diferentes.
      </Text>
      <SimpleGrid cols={{ base: 1, md: 2, lg: 3 }} spacing="md">
        {cards}
      </SimpleGrid>
      {panels}
    </Stack>
  );
}
