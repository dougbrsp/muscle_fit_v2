'use client';

import { Alert, Badge, Button, Group, Modal, Paper, Select, SimpleGrid, Stack, Text, TextInput, Title } from '@mantine/core';
import { IconAlertTriangle } from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { formatLocalDate } from '@/lib/exercise-briefing';
import { toLocalIsoDate } from '@/lib/muscle-activation-7d';
import { PHASE_KIND_OPTIONS } from '@/lib/nutrition-constants';
import { nutritionErrorInfo } from '@/lib/nutrition-api';
import { targetsChangedKeys } from '@/lib/nutrition-plan-form';
import {
  cancelPhasePeriod,
  createPhasePeriod,
  fetchPhasePeriods,
  phasePeriodKeys,
  type PhasePeriod,
} from '@/lib/nutrition-phase-periods';
import { BRAND } from '@/theme';

/**
 * Períodos de refeed e pausa de dieta do aluno-alvo. Tipos e tetos vêm da API (`constants.max_days`); a validação
 * (sobreposição, teto, datas) é do backend, que devolve o código com o rótulo.
 */
export function PhasePeriodsCard({ userId }: { userId: number | null }) {
  const qc = useQueryClient();
  const hoje = toLocalIsoDate(new Date());
  const [kind, setKind] = useState<string | null>(null);
  const [startsOn, setStartsOn] = useState(hoje);
  const [endsOn, setEndsOn] = useState(hoje);
  const [aEncerrar, setAEncerrar] = useState<PhasePeriod | null>(null);

  const lista = useQuery({
    queryKey: phasePeriodKeys.list(userId),
    queryFn: () => fetchPhasePeriods(userId),
    retry: false,
  });

  async function refresh() {
    await qc.invalidateQueries({ queryKey: phasePeriodKeys.all });
    await Promise.all(targetsChangedKeys().map((queryKey) => qc.invalidateQueries({ queryKey })));
  }

  const criar = useMutation({
    mutationFn: () => createPhasePeriod({ kind: kind as string, starts_on: startsOn, ends_on: endsOn, user_id: userId }),
    onSuccess: refresh,
  });
  const encerrar = useMutation({
    mutationFn: (periodo: PhasePeriod) => cancelPhasePeriod(periodo.id),
    onSuccess: async () => {
      setAEncerrar(null);
      await refresh();
    },
  });

  const tipos = Object.keys(lista.data?.constants.max_days ?? {});
  const opcoes = PHASE_KIND_OPTIONS.filter((o) => tipos.includes(o.value));
  const rotulo = (codigo: string) => PHASE_KIND_OPTIONS.find((o) => o.value === codigo)?.label ?? codigo;
  const itens = lista.data?.items ?? [];

  return (
    <Paper withBorder radius="md" p="md" bg={BRAND.bgElevated} data-testid="phase-periods-card">
      <Stack gap="sm">
        <Title order={3} c={BRAND.textPrimary}>
          Refeed e pausa de dieta
        </Title>
        {lista.isLoading && <Text c={BRAND.textMuted}>Carregando...</Text>}
        {lista.isError && (
          <Alert color="red" icon={<IconAlertTriangle size={16} />} role="alert">
            {nutritionErrorInfo(lista.error, 'Não foi possível carregar os períodos.').message}
          </Alert>
        )}
        {lista.isSuccess && itens.length === 0 && <Text c={BRAND.textMuted}>Nenhum período cadastrado.</Text>}
        {itens.map((periodo) => (
          <Group key={periodo.id} justify="space-between" wrap="wrap" data-testid="phase-period-row">
            <Text size="sm">
              {rotulo(periodo.kind)}: {formatLocalDate(periodo.starts_on)} a {formatLocalDate(periodo.ends_on)}
            </Text>
            {periodo.cancelled ? (
              <Badge color="gray">Encerrado</Badge>
            ) : (
              <Button size="xs" variant="default" onClick={() => setAEncerrar(periodo)}>
                Encerrar
              </Button>
            )}
          </Group>
        ))}

        {lista.isSuccess && (
          <form
            onSubmit={(event) => {
              event.preventDefault();
              if (kind) criar.mutate();
            }}
          >
            <Stack gap="xs">
              <SimpleGrid cols={{ base: 1, sm: 3 }}>
                <Select label="Tipo" data={opcoes} value={kind} onChange={setKind} allowDeselect={false} required />
                <TextInput label="Início" type="date" value={startsOn} onChange={(e) => setStartsOn(e.currentTarget.value)} required />
                <TextInput label="Fim" type="date" value={endsOn} onChange={(e) => setEndsOn(e.currentTarget.value)} required />
              </SimpleGrid>
              {criar.isError && (
                <Alert color="red" icon={<IconAlertTriangle size={16} />} role="alert">
                  {nutritionErrorInfo(criar.error, 'Não foi possível adicionar o período.').message}
                </Alert>
              )}
              <div>
                <Button type="submit" color="brand" loading={criar.isPending} disabled={!kind}>
                  Adicionar período
                </Button>
              </div>
            </Stack>
          </form>
        )}
      </Stack>

      <Modal opened={aEncerrar !== null} onClose={() => setAEncerrar(null)} title="Encerrar período" centered>
        <Stack gap="sm">
          <Text size="sm">
            {aEncerrar && `Encerrar ${rotulo(aEncerrar.kind)} de ${formatLocalDate(aEncerrar.starts_on)} a ${formatLocalDate(aEncerrar.ends_on)}?`}
          </Text>
          {encerrar.isError && (
            <Alert color="red" icon={<IconAlertTriangle size={16} />} role="alert">
              {nutritionErrorInfo(encerrar.error, 'Não foi possível encerrar o período.').message}
            </Alert>
          )}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setAEncerrar(null)}>
              Voltar
            </Button>
            <Button color="red" loading={encerrar.isPending} onClick={() => aEncerrar && encerrar.mutate(aEncerrar)}>
              Encerrar período
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Paper>
  );
}
