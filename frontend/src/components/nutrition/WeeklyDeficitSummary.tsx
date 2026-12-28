'use client';

import { Group, Stack, Text } from '@mantine/core';
import { formatNumberOrDash } from '@/lib/format';
import { formatShareAsPercent } from '@/lib/nutrition-format';
import type { NutritionWeeklyBalance } from '@/lib/nutrition-types';

const kcalSem = (v: number | null | undefined) => (v == null ? '—' : `${formatNumberOrDash(v, 0)} kcal/sem`);
const taxa = (v: number | null | undefined) => (v == null ? '—' : `${formatShareAsPercent(v, 2)} do peso/sem`);

/** Déficit da semana (#623): decomposição pronta da API (prescrito, fase, ciclo, metas, taxa); a tela não calcula. */
export function WeeklyDeficitSummary({ balance }: { balance: NutritionWeeklyBalance }) {
  const desconto = balance.phase_discount_kcal ?? 0;
  const ciclo = balance.cycle_delta_kcal ?? 0;
  if (balance.prescribed_weekly_deficit_kcal == null && balance.target_weekly_deficit_kcal == null) return null;
  const linhas: Array<[string, string, string]> = [
    ['prescrito', 'Déficit prescrito', kcalSem(balance.prescribed_weekly_deficit_kcal)],
  ];
  if (desconto !== 0) linhas.push(['fase', 'Desconto do refeed ou diet break', kcalSem(desconto)]);
  if (ciclo !== 0) linhas.push(['ciclo', 'Ajuste do ciclo de carboidratos', kcalSem(ciclo)]);
  linhas.push(['metas', 'Déficit das metas', kcalSem(balance.target_weekly_deficit_kcal)]);
  return (
    <Stack gap={2} data-testid="weekly-deficit-summary">
      <Text fw={600} size="sm">Déficit da semana</Text>
      {linhas.map(([chave, rotulo, valor]) => (
        <Group key={chave} justify="space-between" gap="xs" data-testid={`weekly-deficit-${chave}`}>
          <Text size="sm">{rotulo}</Text>
          <Text size="sm" fw={600}>{valor}</Text>
        </Group>
      ))}
      <Group justify="space-between" gap="xs" data-testid="weekly-deficit-rate">
        <Text size="sm">Taxa efetiva (configurada)</Text>
        <Text size="sm" fw={600}>{taxa(balance.effective_weekly_rate)} ({taxa(balance.configured_rate)})</Text>
      </Group>
      {balance.energy_density_kcal_per_kg != null && (
        <Text size="xs" c="var(--mf-ink-2)" data-testid="weekly-deficit-density">
          Densidade usada: {formatNumberOrDash(balance.energy_density_kcal_per_kg, 0)} kcal/kg
        </Text>
      )}
    </Stack>
  );
}
