'use client';

import { Badge, Group, Paper, Stack, Text, Title } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { expenditureCheckQuery } from '@/lib/nutrition-api';
import { formatAdjustment } from '@/lib/nutrition-checkin';
import { formatKcal } from '@/lib/nutrition-format';
import type { ExpenditureCheckData, ExpenditureCheckResponse, ExpenditureCheckWindow } from '@/lib/nutrition-types';
import { usePermissions } from '@/lib/use-permissions';

/** Só a cor do selo; o status e o texto dele vêm do motor. */
const STATUS_COLOR: Record<ExpenditureCheckWindow['status'], string> = {
  within_margin: 'green',
  estimate_above: 'orange',
  estimate_below: 'orange',
  insufficient_data: 'gray',
};

function Valor({ label, value }: { label: string; value: string }) {
  return (
    <Group justify="space-between" wrap="nowrap" gap="xs">
      <Text size="sm" c="var(--mf-ink-2)">
        {label}
      </Text>
      <Text size="sm" c="var(--mf-ink)" ta="right">
        {value}
      </Text>
    </Group>
  );
}

function Janela({ janela }: { janela: ExpenditureCheckWindow }) {
  return (
    <Stack gap={4} data-testid="gasto-balanca-janela">
      <Group justify="space-between" gap="xs">
        <Text fw={600} c="var(--mf-ink)">
          {janela.title}
        </Text>
        <Badge color={STATUS_COLOR[janela.status]} variant="light" h="auto" styles={{ label: { whiteSpace: 'normal' } }}>
          {janela.status_label}
        </Badge>
      </Group>
      {janela.estimated_kcal != null && <Valor label="Estimado" value={formatKcal(janela.estimated_kcal)} />}
      {janela.implied_kcal != null && (
        <Valor label="Pela balança" value={`${formatKcal(janela.implied_kcal)} ± ${formatKcal(janela.margin_kcal)}`} />
      )}
      {janela.divergence_kcal != null && <Valor label="Diferença" value={formatAdjustment(janela.divergence_kcal) ?? ''} />}
      <Text size="sm" c="var(--mf-ink)">
        {janela.sentence}
      </Text>
      {janela.imprecise_label && (
        <Text size="xs" c="var(--mf-ink-2)">
          {janela.imprecise_label}
        </Text>
      )}
    </Stack>
  );
}

/** Janelas e base em sombra, do cálculo de hoje ou de um retrato gravado. */
export function ExpenditureCheckDetails({ data }: { data: ExpenditureCheckData }) {
  return (
    <Stack gap="md">
      {data.windows.map((janela) => (
        <Janela key={janela.window_days} janela={janela} />
      ))}
      <Text size="xs" c="var(--mf-ink-2)">
        {data.shadow_base.sentence}
      </Text>
    </Stack>
  );
}

function Cartao({ children }: { children: ReactNode }) {
  return (
    <Paper withBorder radius="md" p="md" bg="var(--mf-card)" data-testid="gasto-balanca">
      <Stack gap="sm">
        <Title order={3} c="var(--mf-ink)">
          Gasto estimado × balança
        </Title>
        {children}
      </Stack>
    </Paper>
  );
}

function Aviso({ children }: { children: ReactNode }) {
  return (
    <Cartao>
      <Text size="sm" c="var(--mf-ink-2)" role="status">
        {children}
      </Text>
    </Cartao>
  );
}

/**
 * Estados do quadro (sem busca). Na primeira busca não mostra nada (ainda não se sabe se o quadro se aplica);
 * com dado em cache, ele fica na tela durante a atualização, mesmo que ela falhe.
 */
export function ExpenditureCheckState({ data, isError }: { data: ExpenditureCheckResponse | undefined; isError: boolean }) {
  if (!data) return isError ? <Aviso>Não foi possível carregar a comparação com a balança.</Aviso> : null;
  if (!data.applicable) return null;
  if (data.check) {
    return (
      <Cartao>
        <ExpenditureCheckDetails data={data.check} />
      </Cartao>
    );
  }
  return data.unavailable_label ? <Aviso>{data.unavailable_label}</Aviso> : null;
}

/** `userId` nulo = o próprio usuário. Sem `nutricao.plano:ver` (o que a rota exige) não monta nem busca. */
export function ExpenditureCheckCard({ userId }: { userId: number | null }) {
  return usePermissions().can('nutricao.plano') ? <Consulta userId={userId} /> : null;
}

function Consulta({ userId }: { userId: number | null }) {
  const consulta = useQuery(expenditureCheckQuery(userId));
  return <ExpenditureCheckState data={consulta.data} isError={consulta.isError} />;
}
