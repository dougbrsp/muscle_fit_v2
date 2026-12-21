'use client';

import { Badge, Group, Stack, Table, Text } from '@mantine/core';
import { formatNumberOrDash } from '@/lib/format';
import type { NutritionWeeklyBalance } from '@/lib/nutrition-types';
import { formatDateBR } from '@/lib/physical-indicators-types';
import { WeeklyDeficitSummary } from './WeeklyDeficitSummary';

const kcal = (v: number | null | undefined, vazio = '-') => (v == null ? vazio : `${formatNumberOrDash(v, 0)} kcal`);

/** Equilíbrio semanal (#598): resumo e alvo por dia, tudo pronto da API (a tela não calcula). */
export function WeeklyBalanceTable({ balance }: { balance: NutritionWeeklyBalance }) {
  return (
    <Stack gap="xs" data-testid="weekly-balance">
      <Text fw={600}>Equilíbrio da semana</Text>
      <Group gap="lg" data-testid="weekly-balance-summary">
        <Text size="sm">{balance.mean_expenditure_label ?? 'Gasto'}: <b>{kcal(balance.mean_expenditure_kcal)}</b></Text>
        <Text size="sm">Alvo médio: <b>{kcal(balance.mean_target_kcal)}</b></Text>
        <Text size="sm">Piso: <b>{kcal(balance.floor_kcal)}</b></Text>
        <Text size="sm">Teto: <b>{kcal(balance.cap_kcal, 'sem teto')}</b></Text>
      </Group>
      <WeeklyDeficitSummary balance={balance} />
      {balance.limitations.map((l) => (
        <Text key={l.code} size="xs" c="var(--mf-ink-2)" data-testid="weekly-balance-limitation">
          {l.label}
        </Text>
      ))}
      <Table.ScrollContainer minWidth={320}>
        <Table verticalSpacing={4} data-testid="weekly-balance-days">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Dia</Table.Th>
              <Table.Th ta="right">Gasto</Table.Th>
              <Table.Th ta="right">Alvo após o equilíbrio, antes do ciclo de carboidratos</Table.Th>
              <Table.Th>Obs.</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {balance.days.map((d) => (
              <Table.Tr key={d.local_date} data-testid={`weekly-balance-day-${d.local_date}`}>
                <Table.Td>{formatDateBR(d.local_date)}</Table.Td>
                <Table.Td ta="right">{kcal(d.tdee_kcal)}</Table.Td>
                <Table.Td ta="right">{kcal(d.kcal)}</Table.Td>
                <Table.Td>
                  <Group gap={4}>
                    {d.phase_fixed && <Badge variant="light" color="mf" size="sm">Fase de manutenção (fixo)</Badge>}
                    {d.fixed && <Badge variant="light" color="gray" size="sm">Já fechado</Badge>}
                    {d.floor_applied && <Badge variant="light" color="mf" size="sm">Piso aplicado</Badge>}
                    {d.cap_applied && <Badge variant="light" color="mf" size="sm">Teto aplicado</Badge>}
                  </Group>
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
    </Stack>
  );
}
