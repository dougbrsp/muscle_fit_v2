'use client';

import { Alert, Anchor, Badge, Group, Paper, SegmentedControl, Stack, Text } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import { useState } from 'react';
import { DashboardSkeleton, EmptyState, ErrorState } from '@/components/dashboard/states';
import {
  dashboardKeys,
  fetchProgressionStall,
  type ProgressionStallItem,
  type ProgressionStallResponse,
} from '@/lib/dashboard-api';
import type { TrainingGoalValue } from '@/lib/dashboard-v3-types';
import { useDashboardFilters } from '@/lib/dashboard-filters';
import { fmtDate } from '@/lib/dashboard-format';
import { exerciseProgressHref, statusReasonsText } from '@/lib/exercise-progress';
import { BRAND } from '@/theme';

export type StallMode = 'exposures' | 'days';

export const STALL_MODE_LABELS: Record<StallMode, string> = {
  exposures: 'Treinos sem progressão',
  days: 'Dias sem progressão',
};

export const STALL_STATUS_LABELS: Record<ProgressionStallItem['status'], string> = {
  with_progression: 'Com progressão',
  no_progression_in_history: 'Sem progressão identificada no histórico',
  insufficient_data: 'Dados insuficientes',
};

export const STALL_HELP_TEXT =
  'Treinos comparáveis sem avanço são as vezes em que você repetiu o exercício nas mesmas condições (equipamento e convenção de carga) sem subir carga ou repetições. Não são dias sem treinar.';

const nf = (n: number | null | undefined) => (n == null ? '—' : String(n).replace('.', ','));

function daysText(n: number | null): string {
  if (n == null) return '';
  if (n === 0) return 'hoje';
  return n === 1 ? 'há 1 dia' : `há ${n} dias`;
}

/** "carga 60 → 62,5 kg · reps 8 → 10"; `other` não tem par numérico. */
export function stallChangeText(change: ProgressionStallItem['change']): string | null {
  if (!change) return null;
  if (change.kind === 'other') return 'e1RM/esforço';
  const parts: string[] = [];
  if (change.kind !== 'reps') parts.push(`carga ${nf(change.load.previous)} → ${nf(change.load.current)} kg`);
  if (change.kind !== 'load') parts.push(`reps ${nf(change.reps.previous)} → ${nf(change.reps.current)}`);
  return parts.join(' · ');
}

/** O nome do equipamento não vem da API: só o caso "peso livre" é rotulável. */
export function stallContextText(item: ProgressionStallItem): string | null {
  return item.context?.equipment_agnostic ? 'Peso livre' : null;
}

export function stallExposuresText(item: ProgressionStallItem): string {
  const n = item.exposures_without_progress;
  if (n == null) return '—';
  return n === 1 ? '1 treino comparável sem avanço' : `${n} treinos comparáveis sem avanço`;
}

export function stallProgressionText(item: ProgressionStallItem): string {
  if (!item.last_progression_date) return 'Sem progressão identificada no histórico';
  return [fmtDate(item.last_progression_date), daysText(item.days_since_progression), stallChangeText(item.change)]
    .filter(Boolean)
    .join(' · ');
}

export function stallExecutionText(item: ProgressionStallItem): string {
  if (!item.last_execution_date) return '—';
  return [fmtDate(item.last_execution_date), daysText(item.days_since_last_execution)].filter(Boolean).join(' · ');
}

/** Só escolhe entre as duas listas prontas da API; nada é ordenado aqui. */
export function stallGroups(data: ProgressionStallResponse, mode: StallMode) {
  const byId = new Map(data.items.map((i) => [i.exercise_id, i]));
  const pick = (ids: number[]) => ids.map((id) => byId.get(id)).filter((i): i is ProgressionStallItem => !!i);
  return { ranked: pick(data.ranked_order[mode]), insufficient: pick(data.insufficient_order) };
}

/** Aviso de cobertura parcial, ou null quando o histórico foi lido por inteiro. */
export function stallCoverageNotice(data: ProgressionStallResponse): string | null {
  const parts = [...data.limitations];
  if (data.omitted.length) {
    parts.push(`Não avaliados: ${data.omitted.map((o) => o.name ?? `Exercício ${o.exercise_id}`).join(', ')}.`);
  }
  return parts.length ? parts.join(' ') : null;
}

function StallRow({ item, href }: { item: ProgressionStallItem; href: string }) {
  const context = stallContextText(item);
  const insufficient = item.status === 'insufficient_data';
  const reasons = statusReasonsText(item.reasons)
    .map((r) => r.text)
    .join(' ');
  return (
    <Paper withBorder radius="md" p="sm" style={{ background: BRAND.bgElevated, borderColor: BRAND.border }}>
      <Group justify="space-between" align="flex-start" wrap="wrap" gap="xs">
        <Anchor component={Link} href={href} fw={600}>
          {item.name ?? `Exercício ${item.exercise_id}`}
        </Anchor>
        <Group gap="xs">
          {context && <Badge variant="light">{context}</Badge>}
          <Badge variant="light" color={insufficient ? 'gray' : item.status === 'with_progression' ? 'green' : 'orange'}>
            {STALL_STATUS_LABELS[item.status]}
          </Badge>
        </Group>
      </Group>
      {insufficient ? (
        <Text size="xs" c={BRAND.textMuted} mt={4}>
          {reasons || 'Ainda não há treinos comparáveis suficientes.'}
        </Text>
      ) : (
        <Stack gap={2} mt={4}>
          <Text size="sm" c={BRAND.textPrimary}>
            <b>Última progressão:</b> {stallProgressionText(item)}
          </Text>
          <Text size="sm" c={BRAND.textPrimary}>
            <b>Sem avanço:</b> {stallExposuresText(item)}
          </Text>
        </Stack>
      )}
      <Text size="sm" c={BRAND.textPrimary} mt={2}>
        <b>Última execução:</b> {stallExecutionText(item)}
      </Text>
    </Paper>
  );
}

export function ExerciseStallPanel({ goal = null }: { goal?: TrainingGoalValue | null }) {
  const { filters } = useDashboardFilters();
  const [mode, setMode] = useState<StallMode>('exposures');
  const query = useQuery({
    queryKey: dashboardKeys.progressionStall(goal),
    queryFn: () => fetchProgressionStall(goal),
    retry: false, // painel complementar: erro não derruba a tela
  });
  const data = query.data;
  const groups = data ? stallGroups(data, mode) : null;
  const notice = data ? stallCoverageNotice(data) : null;

  return (
    <Paper withBorder radius="lg" p="md" style={{ background: BRAND.bgElevated, borderColor: BRAND.border }}>
      <Stack gap="sm">
        <div>
          <Text fw={700} c={BRAND.textPrimary}>
            Onde parei de progredir
          </Text>
          <Text size="xs" c={BRAND.textMuted}>
            {STALL_HELP_TEXT} Dias sem progressão contam o tempo desde a última progressão.
          </Text>
        </div>
        <SegmentedControl
          aria-label="Ordenar por"
          value={mode}
          onChange={(v) => setMode(v as StallMode)}
          data={(Object.keys(STALL_MODE_LABELS) as StallMode[]).map((v) => ({ value: v, label: STALL_MODE_LABELS[v] }))}
        />
        {query.isLoading && <DashboardSkeleton rows={4} withHeader={false} />}
        {query.isError && <ErrorState title="Não foi possível carregar os exercícios sem progressão." error={query.error} />}
        {notice && (
          <Alert color="yellow" variant="light">
            {notice}
          </Alert>
        )}
        {data && data.items.length === 0 && <EmptyState description="Nenhum exercício com histórico para avaliar." />}
        {groups?.ranked.map((item) => (
          <StallRow key={item.exercise_id} item={item} href={exerciseProgressHref(item.exercise_id, filters)} />
        ))}
        {groups && groups.insufficient.length > 0 && (
          <Stack gap="xs">
            <Text fw={600} c={BRAND.textPrimary} role="heading" aria-level={4}>
              Dados insuficientes
            </Text>
            {groups.insufficient.map((item) => (
              <StallRow key={item.exercise_id} item={item} href={exerciseProgressHref(item.exercise_id, filters)} />
            ))}
          </Stack>
        )}
      </Stack>
    </Paper>
  );
}
