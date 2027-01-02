'use client';

import { Alert, Badge, Button, Group, Loader, NumberInput, Paper, SimpleGrid, Stack, Text, TextInput, Title } from '@mantine/core';
import { IconAlertTriangle } from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import dynamic from 'next/dynamic';
import { useState } from 'react';
import { ChartPlaceholder } from '@/components/charts/ChartPlaceholder';
import { ApiError } from '@/lib/api';
import { formatNumberOrDash } from '@/lib/physical-indicators-types';
import {
  fetchSteps,
  logSteps,
  STEPS_MANUAL_SOURCE,
  STEPS_QUERY_KEY,
  stepsChartRows,
  stepsDefaultDate,
  stepsLatestLabel,
} from '@/lib/steps-api';

// COD-14: recharts sob demanda; o placeholder tem a altura do gráfico.
const StepsDailyChart = dynamic(() => import('./StepsCharts').then((m) => m.StepsDailyChart), {
  ssr: false,
  loading: () => <ChartPlaceholder height={240} />,
});

const PAPER_STYLE = { background: 'var(--mf-card)', borderColor: 'var(--mf-hairline)' } as const;

/** Passos diários (#590): último registro, média de 7 dias e gráfico prontos da API (`GET /steps`). */
export function StepsSection() {
  const qc = useQueryClient();
  const [pickedDate, setDate] = useState<string | null>(null);
  const [steps, setSteps] = useState<number | string>('');

  const query = useQuery({ queryKey: STEPS_QUERY_KEY, queryFn: fetchSteps });
  const date = pickedDate ?? stepsDefaultDate(query.data?.today);

  const saveMutation = useMutation({
    mutationFn: logSteps,
    onSuccess: () => {
      setSteps('');
      void qc.invalidateQueries({ queryKey: STEPS_QUERY_KEY });
    },
  });

  const data = query.data;
  const latest = data?.latest ?? null;
  const avg = data?.avg_7d;

  return (
    <Stack gap="md">
      <div>
        <Title order={2} c="var(--mf-ink)">
          Passos
        </Title>
        <Text c="var(--mf-ink-2)" size="sm">
          Passos diários: registro manual ou envio automático pelo celular. Dia sem registro fica em branco.
        </Text>
      </div>

      {query.isLoading && (
        <Group>
          <Loader size="sm" color="mf" />
          <Text c="var(--mf-ink-2)">Carregando passos...</Text>
        </Group>
      )}

      {query.isError && (
        <Alert color="red" icon={<IconAlertTriangle />} title="Erro ao carregar dados">
          {query.error instanceof ApiError ? query.error.message : 'Não foi possível consultar a Fitness API.'}
        </Alert>
      )}

      {data && (
        <>
          <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="md">
            <Paper withBorder radius="lg" p="lg" style={PAPER_STYLE}>
              <Text size="sm" c="var(--mf-ink-2)">
                {latest?.is_today ? 'Passos de hoje' : 'Passos'}
              </Text>
              <Text size="xl" fw={700} c="var(--mf-ink)">
                {latest ? formatNumberOrDash(latest.steps, 0) : '-'}
              </Text>
              {latest && !latest.is_today ? (
                // Valor antigo nunca passa por atual: data destacada em texto e peso, não só cor.
                <Badge mt={4} color="mf" variant="light" style={{ textTransform: 'none' }}>
                  {stepsLatestLabel(latest)}
                </Badge>
              ) : (
                <Text size="sm" c="var(--mf-ink-2)">
                  {stepsLatestLabel(latest)}
                </Text>
              )}
            </Paper>
            <Paper withBorder radius="lg" p="lg" style={PAPER_STYLE}>
              <Text size="sm" c="var(--mf-ink-2)">
                Média de {avg?.window_days} dias
              </Text>
              <Text size="xl" fw={700} c="var(--mf-ink)">
                {formatNumberOrDash(avg?.value, 0)}
              </Text>
              <Text size="sm" c="var(--mf-ink-2)">
                {avg?.days_count
                  ? `${avg.days_count} de ${avg.window_days} dias com registro`
                  : `Sem registros nos últimos ${avg?.window_days} dias`}
              </Text>
            </Paper>
          </SimpleGrid>

          <Paper withBorder radius="lg" p="lg" style={PAPER_STYLE}>
            <Text size="sm" fw={600} c="var(--mf-ink)" mb="xs">
              Passos por dia
            </Text>
            {data.days.some((day) => day.registered) ? (
              <StepsDailyChart chartData={stepsChartRows(data.days)} />
            ) : (
              <Text size="sm" c="var(--mf-ink-2)">
                Nenhum registro no período.
              </Text>
            )}
          </Paper>

          <Paper withBorder radius="lg" p="lg" style={PAPER_STYLE}>
            <Text size="sm" fw={600} c="var(--mf-ink)" mb="xs">
              Registrar manualmente
            </Text>
            <Group align="flex-end" grow preventGrowOverflow={false}>
              <TextInput label="Data" type="date" value={date} onChange={(e) => setDate(e.currentTarget.value)} />
              <NumberInput
                label="Passos"
                value={steps}
                onChange={setSteps}
                max={data.max_steps_per_day}
                allowDecimal={false}
                inputMode="numeric"
                allowNegative={false}
                thousandSeparator="."
                decimalSeparator=","
              />
              <Button
                color="mf"
                loading={saveMutation.isPending}
                disabled={!date || typeof steps !== 'number'}
                onClick={() =>
                  typeof steps === 'number' && saveMutation.mutate({ date, steps, source: STEPS_MANUAL_SOURCE })
                }
              >
                Salvar
              </Button>
            </Group>
            {saveMutation.isError && (
              <Alert mt="sm" color="red" icon={<IconAlertTriangle />}>
                {saveMutation.error instanceof ApiError ? saveMutation.error.message : 'Não foi possível salvar.'}
              </Alert>
            )}
          </Paper>
        </>
      )}

      <Text size="xs" c="var(--mf-ink-2)">
        O registro automático é feito pelo agente via MCP (ferramenta registrar_passos).
      </Text>
    </Stack>
  );
}
