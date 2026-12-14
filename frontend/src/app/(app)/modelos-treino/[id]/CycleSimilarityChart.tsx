'use client';

import { Alert, Badge, Box, Group, Progress, Skeleton, Stack, Text, Tooltip } from '@mantine/core';
import { useMediaQuery } from '@mantine/hooks';
import { useQuery } from '@tanstack/react-query';

import {
  buildCyclesPayload,
  levelColor,
  pairSegments,
  rotatingItems,
} from '@/lib/cycle-similarity-view';
import { fetchCycleSimilarity } from '@/lib/exercise-redundancy-api';
import type { SlotState } from '@/lib/workout-plan-template-form';
import type { SlotItemAlternative } from '@/lib/workout-plan-templates-types';
import { BRAND } from '@/theme';

export type CycleSimilarityChartProps = {
  draftSlots: SlotState[];
  /** localId do dia; null = primeiro dia com itens (mesma regra do CompareWeeks). */
  day: string | null;
  rotationWeeks: number;
  exerciseName?: (pair: SlotItemAlternative) => string | null | undefined;
};

/** Gráfico de semelhança entre ciclos (#519). Só desktop; nível, rótulo e motivos vêm da API. */
export function CycleSimilarityChart({ draftSlots, day, rotationWeeks, exerciseName }: CycleSimilarityChartProps) {
  const items = rotatingItems(draftSlots, day);
  const payload = buildCyclesPayload(items, rotationWeeks);
  // Mesmo corte do visibleFrom="sm" abaixo (48em): no mobile o CSS só esconde, então a query precisa ficar desligada.
  const isDesktop = useMediaQuery('(min-width: 48em)');
  const enabled = !!isDesktop && items.length > 0 && payload.cycle_length > 1;
  const q = useQuery({
    queryKey: ['cycle-similarity', payload],
    queryFn: ({ signal }) => fetchCycleSimilarity(payload, signal),
    enabled,
    staleTime: 30_000,
  });
  const nameOf = (itemIdx: number, optIdx: number) => {
    const pair = items[itemIdx]?.options[optIdx];
    return (pair && exerciseName?.(pair)) || (pair ? `Exercício #${pair.mapping_id}` : '—');
  };

  let body;
  if (!enabled) {
    body = (
      <Text size="sm" c={BRAND.textMuted}>
        Nenhum exercício com rotação neste dia
      </Text>
    );
  } else if (q.isError) {
    body = (
      <Alert color="red" role="alert">
        Não foi possível carregar a semelhança entre ciclos. Tente de novo.
      </Alert>
    );
  } else if (q.isPending || !q.data) {
    body = <Skeleton height={120} aria-label="Carregando semelhança entre ciclos" />;
  } else {
    const data = q.data;
    body = (
      <Stack gap="md">
        <Stack gap={6} data-testid="cycle-similarity-pairs">
          <Text size="xs" fw={600} c={BRAND.textPrimary}>
            Resumo por par de ciclos
          </Text>
          {data.pairs.map((p) => {
            const segs = pairSegments(p, data.display_levels);
            const label = `C${p.cycle_a} × C${p.cycle_b}`;
            return (
              <Group key={label} gap="sm" wrap="nowrap">
                <Text size="sm" w={64} c={BRAND.textPrimary}>
                  {label}
                </Text>
                <Progress.Root size="lg" style={{ flex: 1 }} aria-label={`Semelhança ${label}`}>
                  {segs.map((s) => (
                    <Tooltip key={s.level} label={`${s.label}: ${s.count}`}>
                      <Progress.Section value={s.percent} color={s.color}>
                        <Progress.Label>{s.count}</Progress.Label>
                      </Progress.Section>
                    </Tooltip>
                  ))}
                </Progress.Root>
              </Group>
            );
          })}
          <Group gap="xs" wrap="wrap">
            {data.display_levels.map((l) => (
              <Badge key={l.level} size="xs" variant="light" color={levelColor(l.level)}>
                {l.label}
              </Badge>
            ))}
          </Group>
        </Stack>

        <Stack gap={6} data-testid="cycle-similarity-items">
          <Text size="xs" fw={600} c={BRAND.textPrimary}>
            Por exercício (cada ciclo contra o C1)
          </Text>
          {data.items.map((it) => (
            <Group key={it.item_index} gap="sm" wrap="wrap" align="center">
              <Text size="sm" c={BRAND.textPrimary} style={{ flex: '1 1 200px', minWidth: 0, overflowWrap: 'anywhere' }}>
                {nameOf(it.item_index, it.base_option_index)}
              </Text>
              {it.comparisons.map((c) => (
                <Tooltip
                  key={c.cycle}
                  multiline
                  w={280}
                  label={
                    <Stack gap={2}>
                      <Text size="xs">
                        C1: {nameOf(it.item_index, it.base_option_index)}
                      </Text>
                      <Text size="xs">
                        C{c.cycle}: {nameOf(it.item_index, c.option_index)}
                      </Text>
                      {c.reasons.map((r) => (
                        <Text key={r.code} size="xs">
                          · {r.label}
                        </Text>
                      ))}
                    </Stack>
                  }
                >
                  <Badge color={levelColor(c.display_level)} variant="filled" tabIndex={0} style={{ cursor: 'help' }}>
                    C{c.cycle} × C1: {c.display_label}
                  </Badge>
                </Tooltip>
              ))}
            </Group>
          ))}
        </Stack>
      </Stack>
    );
  }

  return (
    <Box visibleFrom="sm" data-testid="cycle-similarity">
      <Stack gap="xs">
        <Text size="sm" fw={600} c={BRAND.textPrimary}>
          Semelhança entre ciclos
        </Text>
        {body}
      </Stack>
    </Box>
  );
}
