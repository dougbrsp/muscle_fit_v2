'use client';

import { Anchor, Group, Paper, Stack, Table, Text, Tooltip } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import { ExerciseProgressionSummaryCard } from './ExerciseProgressionSummaryCard';
import { ScopeCaption, StatusBadge } from '@/components/dashboard/StatusBadge';
import { DashboardSkeleton, EmptyState, ErrorState } from '@/components/dashboard/states';
import { dashboardKeys, fetchProgressionByMuscleGroup } from '@/lib/dashboard-api';
import { useDashboardFilters, type DashboardFilters, type DashboardWindowQuery } from '@/lib/dashboard-filters';
import { fmtDate, fmtInt, fmtKgTotal, fmtSignedPercent } from '@/lib/dashboard-format';
import { exerciseProgressHref } from '@/lib/exercise-progress';
import { performanceTooltip } from '@/lib/dashboard-muscle-performance';
import type { MuscleGroupProgressionItem, MuscleGroupProgressionResponse } from '@/lib/dashboard-v2-types';
import { groupCompositionText } from '@/lib/progression-scope';

/**
 * Progressão de TODOS os grupos musculares de uma vez (M7). Dado 100% do
 * servidor (`GET /analytics/dashboard-progression-by-muscle-group`): tonelagem
 * (reps × carga) das séries de trabalho e das aplicações de técnica (sem
 * aquecimento, ajuste e séries parciais), ponderada por `stimulus_weight`, do
 * período selecionado contra o período imediatamente anterior de mesmo
 * tamanho. A fase da trilha é só informação secundária.
 *
 * M50: a janela atual termina HOJE e corta o ciclo do Modelo no meio, então
 * comparar TOTAIS acusava "regredindo" só por haver menos sessões até agora.
 * A variação exibida é a da tonelagem POR SESSÃO que treinou o grupo; o
 * servidor só classifica como progredindo/regredindo quando a variação por
 * sessão e a do total concordam, e devolve `DADOS_INSUFICIENTES` com menos de
 * `min_sessions_per_window` sessões numa das janelas.
 *
 * Volume x Desempenho (2026-10-02): reduzir séries de propósito derruba a
 * tonelagem enquanto a força sobe, e a tela dizia "regredindo" em 10 grupos
 * do doug com o e1RM subindo em quase todos. Agora são DUAS colunas:
 * "Volume" (tonelagem, `volume_status`, rótulos neutros — domínio
 * `muscleGroupVolume`) e "Desempenho" (`performance_status` — domínio `muscleGroupProgression`). O status
 * do grupo é a agregação ponderada dos status dos exercícios do grupo (mesma
 * regra da home), na janela atual; o resumo do topo
 * é a contagem de EXERCÍCIOS do backend, nada é contado aqui.
 *
 * M61: na janela personalizada a tela manda as duas datas e o período atual é
 * exatamente o escolhido (o anterior é o de mesmo tamanho logo antes dele).
 *
 * A classificação é apresentada pelo `StatusBadge`, do registro único — este
 * arquivo não tem mais tabela de rótulo/cor própria.
 */
export function MuscleGroupProgressionPanel({ window }: { window: DashboardWindowQuery }) {
  const { filters } = useDashboardFilters();
  const query = useQuery({
    queryKey: dashboardKeys.progressionByMuscleGroup(window),
    queryFn: () => fetchProgressionByMuscleGroup(window),
  });
  const items = query.data?.items ?? [];
  const data = query.data;

  return (
    <Stack gap="lg">
      <ExerciseProgressionSummaryCard summary={data?.degraded ? null : data?.exercise_progression} scope={data?.exercise_status_scope} />
      <Paper withBorder radius="lg" p="md" style={{ background: 'var(--mf-card)', borderColor: 'var(--mf-hairline)' }}>
        <Text fw={700} c="var(--mf-ink)">
          Tendência por grupo muscular
        </Text>
        <Text size="xs" c="var(--mf-ink-2)">
          <b>Status do grupo</b> = agregação ponderada dos status dos exercícios do grupo (mesma regra da home), na
          janela atual.
        </Text>
        <Text size="xs" c="var(--mf-ink-2)">
          Volume e variação de e1RM (informativos) comparam a janela atual com a anterior de mesmo tamanho
          {data
            ? ` (${fmtDate(data.current_from)}–${fmtDate(data.current_to)} × ${fmtDate(data.previous_from)}–${fmtDate(
                data.previous_to,
              )})`
            : ''}
          .
        </Text>
        <Text size="xs" c="var(--mf-ink-2)">
          <b>Volume</b> — tonelagem (carga × reps das séries de trabalho e das técnicas, sem aquecimento, ajuste e séries parciais,
          ponderada pela ativação muscular), comparada pela média por sessão. Menos volume pode ser planejado e não
          quer dizer regressão.
          {data ? ` Com menos de ${data.min_sessions_per_window} sessões numa das janelas, não há leitura.` : ''}
        </Text>
        <Text size="xs" c="var(--mf-ink-2)" mb="sm">
          <b>Desempenho</b> — o status vem dos exercícios do grupo. O percentual de e1RM ao lado é só informativo
          (melhor e1RM de cada exercício feito nas duas janelas, no mesmo equipamento) e não define o status.
        </Text>

        {query.isLoading && <DashboardSkeleton rows={5} withHeader={false} />}
        {query.isError && (
          <ErrorState title="Não foi possível carregar a progressão por grupo muscular." error={query.error} />
        )}
        {query.isSuccess && items.length === 0 && (
          <EmptyState
            description="Nenhuma série de trabalho registrada na janela escolhida nem no período anterior."
          />
        )}

        {items.length > 0 && (
          <Table.ScrollContainer minWidth={760}>
            <Table striped highlightOnHover withTableBorder verticalSpacing="xs">
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Grupo</Table.Th>
                  <Table.Th>Período atual</Table.Th>
                  <Table.Th>Período anterior</Table.Th>
                  <Table.Th>
                    Volume
                    <ScopeCaption scope={data?.volume_status_scope} />
                  </Table.Th>
                  <Table.Th>
                    Desempenho
                    <ScopeCaption scope={data?.performance_status_scope} />
                  </Table.Th>
                  <Table.Th>Fase</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {items.map((item) => (
                  <Table.Tr key={item.muscle_group_id}>
                    <Table.Td>{item.muscle_group_name ?? `Grupo ${item.muscle_group_id}`}</Table.Td>
                    <Table.Td>
                      <PeriodCell
                        tonnage={item.current_tonnage_kg}
                        sets={item.current_sets}
                        sessions={item.current_sessions}
                        perSession={item.current_tonnage_per_session_kg}
                      />
                    </Table.Td>
                    <Table.Td>
                      <PeriodCell
                        tonnage={item.previous_tonnage_kg}
                        sets={item.previous_sets}
                        sessions={item.previous_sessions}
                        perSession={item.previous_tonnage_per_session_kg}
                      />
                    </Table.Td>
                    <Table.Td>
                      <VolumeCell item={item} />
                    </Table.Td>
                    <Table.Td>
                      <PerformanceCell item={item} degraded={data?.degraded === true} scopes={data} filters={filters} />
                    </Table.Td>
                    <Table.Td>
                      <Text size="xs" c="var(--mf-ink-2)">
                        {item.phase ?? '-'}
                      </Text>
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        )}
      </Paper>
    </Stack>
  );
}

function PeriodCell({
  tonnage,
  sets,
  sessions,
  perSession,
}: {
  tonnage: number;
  sets: number;
  sessions: number | undefined;
  perSession: number | null | undefined;
}) {
  return (
    <>
      {fmtKgTotal(tonnage)}{' '}
      <Text span size="xs" c="var(--mf-ink-2)">
        ({fmtInt(sets)} séries, {fmtInt(sessions ?? 0)} sessões)
      </Text>
      {perSession != null && (
        <Text size="xs" c="var(--mf-ink-2)">
          {fmtKgTotal(perSession)} por sessão
        </Text>
      )}
    </>
  );
}

function VolumeCell({ item }: { item: MuscleGroupProgressionItem }) {
  return (
    <Stack gap={4} align="flex-start">
      {item.change_pct != null && (
        <Tooltip
          withArrow
          multiline
          w={260}
          label={`Média por sessão. Tonelagem total: ${fmtSignedPercent(item.total_change_pct)}. Maior/menor só quando a média por sessão e o total mudam no mesmo sentido.`}
        >
          <Text span size="sm" style={{ cursor: 'help' }}>
            {fmtSignedPercent(item.change_pct)}
          </Text>
        </Tooltip>
      )}
      <StatusBadge domain="muscleGroupVolume" code={item.volume_status} size="xs" />
    </Stack>
  );
}

function PerformanceCell({
  item,
  degraded,
  scopes,
  filters,
}: {
  filters: DashboardFilters;
  item: MuscleGroupProgressionItem;
  degraded: boolean;
  scopes: MuscleGroupProgressionResponse | undefined;
}) {
  const tooltip = performanceTooltip(item, degraded);
  const composicao = groupCompositionText(item.progression_counts);
  const exercicios = (item.performance_exercises ?? []).filter((ex) => ex.status);
  const badge = <StatusBadge domain="muscleGroupProgression" code={item.performance_status} size="xs" />;
  return (
    <Stack gap={4} align="flex-start">
      {item.performance_change_pct != null && tooltip && (
        <Tooltip withArrow multiline w={340} style={{ whiteSpace: 'pre-line' }} label={tooltip}>
          <Text span size="sm" c="var(--mf-ink-2)" fw={600} style={{ cursor: 'help' }}>
            {fmtSignedPercent(item.performance_change_pct)}
          </Text>
        </Tooltip>
      )}
      {item.performance_change_pct != null && (
        // Variação de e1RM: informativa, não é o status.
        <ScopeCaption scope={scopes?.performance_change_scope} />
      )}
      {item.performance_change_pct == null && tooltip ? (
        // Sem leitura: o motivo (sem exercício comparável / participação insuficiente) fica no badge.
        <Tooltip withArrow multiline w={340} style={{ whiteSpace: 'pre-line' }} label={tooltip}>
          <span style={{ cursor: 'help', display: 'inline-flex' }}>{badge}</span>
        </Tooltip>
      ) : (
        badge
      )}
      {composicao && (
        <Text size="xs" c="var(--mf-ink-2)">
          Exercícios do grupo: {composicao}
        </Text>
      )}
      {exercicios.length > 0 && (
        <Stack gap={2} align="flex-start">
          <ScopeCaption scope={scopes?.exercise_status_scope} />
          {exercicios.map((ex) => (
            <Group key={ex.exercise_id} gap={6} wrap="nowrap" align="center">
              {Number.isInteger(ex.exercise_id) && ex.exercise_id > 0 ? (
                <Anchor component={Link} size="xs" href={exerciseProgressHref(ex.exercise_id, filters)}>
                  {ex.exercise_name ?? `Exercício ${ex.exercise_id}`}
                </Anchor>
              ) : (
                <Text size="xs" c="var(--mf-ink-2)">
                  {ex.exercise_name ?? `Exercício ${ex.exercise_id}`}
                </Text>
              )}
              <StatusBadge domain="exerciseProgression" code={ex.status} size="xs" />
            </Group>
          ))}
        </Stack>
      )}
      {item.performance_exercises_excluded > 0 && item.performance_change_pct != null && (
        <Text size="xs" c="var(--mf-ink-2)">
          {fmtInt(item.performance_exercises_excluded)} atípico(s) fora do cálculo
        </Text>
      )}
    </Stack>
  );
}
