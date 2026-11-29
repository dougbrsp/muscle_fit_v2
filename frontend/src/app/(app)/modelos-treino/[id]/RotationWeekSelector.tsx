'use client';

import { SegmentedControl, Stack, Text } from '@mantine/core';

import { BRAND } from '@/theme';

/** Semanas da rotação (1..max). Só aparece quando alguma posição tem mais de uma opção (max > 1). */
export function rotationWeekValues(maxOptions: number): number[] {
  return Array.from({ length: maxOptions > 1 ? maxOptions : 0 }, (_, i) => i + 1);
}

/** Semana válida para o máximo atual: se o máximo diminuiu, volta para a 1. */
export function clampRotationWeek(week: number, maxOptions: number): number {
  return week >= 1 && week <= maxOptions ? week : 1;
}

export function RotationWeekSelector({
  maxOptions,
  week,
  onChange,
}: {
  maxOptions: number;
  week: number;
  onChange: (week: number) => void;
}) {
  const weeks = rotationWeekValues(maxOptions);
  if (weeks.length === 0) return null;
  return (
    <Stack gap={4} data-testid="rotation-week-selector">
      <Text size="sm" fw={600} c={BRAND.textPrimary} id="rotation-week-label">
        Semana da rotação nas prévias
      </Text>
      <SegmentedControl
        size="xs"
        w="fit-content"
        aria-labelledby="rotation-week-label"
        data={weeks.map((w) => ({ value: String(w), label: `Semana ${w}` }))}
        value={String(clampRotationWeek(week, maxOptions))}
        onChange={(v) => onChange(Number(v))}
      />
      <Text size="xs" c={BRAND.textMuted}>
        As prévias abaixo e a linha de ativação dos cards mostram o cenário desta semana da rotação (contada a partir
        da primeira ficha de cada pessoa, não uma data do calendário). Cada posição usa uma opção por semana e conta
        como um exercício: as opções não são somadas.
      </Text>
    </Stack>
  );
}
