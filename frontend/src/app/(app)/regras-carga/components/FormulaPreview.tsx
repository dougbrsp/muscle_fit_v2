'use client';

import { Text } from '@mantine/core';

/** Texto da fórmula da regra, escrito só pelo servidor (`text` / `POST /describe`); sem ele, "gerando". */
export function FormulaPreview({ text }: { text: string | null | undefined }) {
  return (
    <Text size="xs" c={text ? undefined : 'var(--mf-ink-2)'} data-rule-text style={{ overflowWrap: 'anywhere' }}>
      {text ?? 'Gerando o texto da regra…'}
    </Text>
  );
}
