'use client';

import { Group, Paper, Text, Title } from '@mantine/core';
import type { ReactNode } from 'react';

export const CARD_STYLE = { background: 'var(--mf-card)', borderColor: 'var(--mf-hairline)' };
export const TILE_STYLE = { background: 'var(--mf-surface)', borderColor: 'var(--mf-hairline)' };

/** Moldura comum dos blocos de `/dashboard/treinos` (título, legenda, ação). */
export function BlocoCard({
  titulo,
  descricao,
  acao,
  children,
}: {
  titulo: string;
  descricao?: ReactNode;
  acao?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <Paper withBorder radius="lg" p="md" style={CARD_STYLE}>
      <Group justify="space-between" align="flex-start" wrap="wrap" mb="sm" gap="sm">
        <div>
          <Title order={4} c="var(--mf-ink)">
            {titulo}
          </Title>
          {descricao && (
            <Text size="sm" c="var(--mf-ink-2)">
              {descricao}
            </Text>
          )}
        </div>
        {acao}
      </Group>
      {children}
    </Paper>
  );
}
