'use client';

import { Alert, Button, Group, Input, Loader, Modal, Paper, SegmentedControl, Select, SimpleGrid, Stack, Text, TextInput, Title } from '@mantine/core';
import { IconAlertTriangle, IconHelpCircle } from '@tabler/icons-react';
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
  setPhasePeriodTraining,
  type PhasePeriod,
} from '@/lib/nutrition-phase-periods';

const OPCOES_TREINO = [
  { value: 'sim', label: 'Vou treinar' },
  { value: 'nao', label: 'Não vou treinar' },
];
// '' = nenhuma opção marcada (não informado).
const opcaoTreino = (resposta: boolean | null | undefined) => (resposta == null ? '' : resposta ? 'sim' : 'nao');
// Alvo de toque de 44px. Sem marcação, o indicador do Mantine ficaria parado na opção anterior: esconde.
const estiloTreino = (valor: string) => ({
  label: { minHeight: 44, display: 'flex', alignItems: 'center', justifyContent: 'center' },
  indicator: valor ? {} : { display: 'none' },
});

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
  const [treino, setTreino] = useState('');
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
    mutationFn: () =>
      createPhasePeriod({ kind: kind as string, starts_on: startsOn, ends_on: endsOn, training_expected: treino === 'sim', user_id: userId }),
    onSuccess: async () => {
      setTreino('');
      await refresh();
    },
  });
  const trocar = useMutation({
    mutationFn: ({ id, resposta }: { id: number; resposta: boolean }) => setPhasePeriodTraining(id, resposta),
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
  const itens = (lista.data?.items ?? []).filter((p) => !p.ended);

  return (
    <Paper withBorder radius="md" p="md" bg="var(--mf-card)" data-testid="phase-periods-card">
      <Stack gap="sm">
        <Title order={3} c="var(--mf-ink)">
          Refeed e pausa de dieta
        </Title>
        {lista.isLoading && <Text c="var(--mf-ink-2)">Carregando...</Text>}
        {lista.isError && (
          <Alert color="red" icon={<IconAlertTriangle size={16} />} role="alert">
            {nutritionErrorInfo(lista.error, 'Não foi possível carregar os períodos.').message}
          </Alert>
        )}
        {lista.isSuccess && itens.length === 0 && <Text c="var(--mf-ink-2)">Nenhum período cadastrado.</Text>}
        {itens.map((periodo) => {
          const intervalo = `${formatLocalDate(periodo.starts_on)} a ${formatLocalDate(periodo.ends_on)}`;
          const desta = trocar.variables?.id === periodo.id;
          const salvando = desta && trocar.isPending;
          const resposta = periodo.training_expected;
          const marcada = opcaoTreino(salvando ? trocar.variables?.resposta : resposta);
          return (
            <Stack key={periodo.id} gap={6} data-testid="phase-period-row">
              <Group justify="space-between" wrap="wrap">
                <Text size="sm">
                  {rotulo(periodo.kind)}: {intervalo}
                </Text>
                <Button size="xs" variant="default" onClick={() => setAEncerrar(periodo)}>
                  Encerrar
                </Button>
              </Group>
              <Group gap={6} c="var(--mf-ink-2)">
                {resposta == null && <IconHelpCircle size={16} aria-hidden />}
                <Text size="sm">
                  {resposta == null ? 'treino não informado' : resposta ? 'com treino' : 'sem treino'}
                </Text>
                {salvando && <Loader size="xs" role="status" aria-label="Salvando resposta" />}
              </Group>
              {periodo.training_unanswered_note && (
                <Text size="xs" c="var(--mf-ink-2)">
                  {periodo.training_unanswered_note}
                </Text>
              )}
              <SegmentedControl
                fullWidth
                maw={360}
                styles={estiloTreino(marcada)}
                data={OPCOES_TREINO}
                value={marcada}
                // readOnly em vez de disabled: não tira o foco de quem usa teclado.
                readOnly={trocar.isPending}
                onChange={(v) => trocar.mutate({ id: periodo.id, resposta: v === 'sim' })}
                aria-label={`Vai treinar em ${rotulo(periodo.kind)} de ${intervalo}?`}
              />
              {desta && trocar.isError && (
                <Alert color="red" icon={<IconAlertTriangle size={16} />} role="alert">
                  {nutritionErrorInfo(trocar.error, 'Não foi possível salvar a resposta.').message}
                </Alert>
              )}
            </Stack>
          );
        })}

        {lista.isSuccess && (
          <form
            onSubmit={(event) => {
              event.preventDefault();
              if (kind && treino) criar.mutate();
            }}
          >
            <Stack gap="xs">
              <SimpleGrid cols={{ base: 1, sm: 3 }}>
                <Select label="Tipo" data={opcoes} value={kind} onChange={setKind} allowDeselect={false} required />
                <TextInput label="Início" type="date" value={startsOn} onChange={(e) => setStartsOn(e.currentTarget.value)} required />
                <TextInput label="Fim" type="date" value={endsOn} onChange={(e) => setEndsOn(e.currentTarget.value)} required />
              </SimpleGrid>
              <div>
                <Input.Label required labelElement="div" id="phase-training-label">
                  Vai treinar nesses dias?
                </Input.Label>
                <SegmentedControl
                  fullWidth
                  maw={360}
                  styles={estiloTreino(treino)}
                  data={OPCOES_TREINO}
                  value={treino}
                  onChange={setTreino}
                  aria-required
                  aria-labelledby="phase-training-label"
                  aria-describedby="phase-training-help"
                />
                <Text size="xs" c="var(--mf-ink-2)" mt={4} id="phase-training-help">
                  Se você for treinar, a meta já conta com o treino, como num dia comum. Se cada dia for diferente, cadastre um
                  período para cada um.
                </Text>
              </div>
              {criar.isError && (
                <Alert color="red" icon={<IconAlertTriangle size={16} />} role="alert">
                  {nutritionErrorInfo(criar.error, 'Não foi possível adicionar o período.').message}
                </Alert>
              )}
              <div>
                <Button type="submit" color="mf" loading={criar.isPending} disabled={!kind || !treino}>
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
