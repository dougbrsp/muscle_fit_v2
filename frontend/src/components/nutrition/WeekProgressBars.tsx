'use client';

import { Box, Button, Collapse, Group, Stack, Text, Tooltip } from '@mantine/core';
import { useState } from 'react';
import { formatKcal, formatShareAsPercent, weekdayShort } from '@/lib/nutrition-format';
import type { CurrentWeekProgress } from '@/lib/nutrition-types';
import { NutritionLimitations } from './NutritionLimitations';

type Day = CurrentWeekProgress['days'][number];

/** Texto do dia: só repete o que a API mandou. */
export function dayDetail(d: Day): string {
  const meta = d.target_kcal == null ? 'sem meta' : `meta ${formatKcal(d.target_kcal)}`;
  const comido = d.is_future ? 'previsto' : `consumido ${formatKcal(d.consumed_kcal)}${d.intake_incomplete ? ' (registro incompleto)' : ''}`;
  return `${weekdayShort(d.local_date)} ${d.local_date.slice(8, 10)}/${d.local_date.slice(5, 7)}: ${meta}, ${comido}`;
}

/** Largura visual = valor ÷ maior valor (só apresentação). */
function width(value: number | null, max: number): string {
  return max > 0 && value != null ? `${Math.min(100, (value / max) * 100)}%` : '0%';
}

function Bar({ label, kcal, share, max, color, markAt }: { label: string; kcal: number | null; share?: number | null; max: number; color: string; markAt?: number | null }) {
  return (
    <Stack gap={2}>
      <Group justify="space-between" gap="xs" wrap="wrap">
        <Text size="sm" fw={600}>{label}</Text>
        <Text size="sm" data-testid={`semana-${label}`}>
          {formatKcal(kcal)}
          {share !== undefined ? ` · ${formatShareAsPercent(share)}` : ''}
        </Text>
      </Group>
      <Box pos="relative" h={14} style={{ background: 'var(--mf-surface-sunken)', borderRadius: 7 }} role="img" aria-label={`${label}: ${formatKcal(kcal)}`}>
        <Box h="100%" data-bar={label} style={{ width: width(kcal, max), background: color, borderRadius: 7, transition: 'width var(--mf-dur-base) var(--mf-ease)' }} />
        {markAt != null && <Box pos="absolute" top={-2} bottom={-2} w={2} style={{ left: width(markAt, max), background: 'var(--mf-ink)' }} aria-hidden />}
      </Box>
    </Stack>
  );
}

/** Progresso da semana do diário (#617): meta × consumido na mesma escala. Não calcula nada: exibe o bloco da API. */
export function WeekProgressBars({ progress }: { progress: CurrentWeekProgress }) {
  const [open, setOpen] = useState(false);
  const { target_kcal: meta, consumed_kcal: consumido, remaining_kcal: falta, excess_kcal: excesso } = progress;
  const max = Math.max(meta ?? 0, consumido);
  const detalhe = (
    <Stack gap={2}>
      {progress.days.map((d) => (
        <Text size="xs" key={d.local_date}>{dayDetail(d)}</Text>
      ))}
    </Stack>
  );
  return (
    <Stack gap="xs" data-testid="week-progress">
      <Text fw={700}>Semana atual</Text>
      {meta == null ? (
        <Text size="sm" c="var(--mf-ink-2)">Sem meta definida para a semana: o consumido aparece sem comparação.</Text>
      ) : null}
      <Tooltip label={detalhe} multiline withArrow events={{ hover: true, focus: true, touch: false }}>
        <Stack gap="sm" tabIndex={0} aria-label="Barras da semana; detalhe por dia na lista abaixo">
          {meta != null && <Bar label="Meta da semana" kcal={meta} max={max} color="var(--mf-info)" />}
          <Bar
            label="Consumido"
            kcal={consumido}
            share={progress.consumed_share}
            max={max}
            color={excesso != null ? 'var(--mf-warning)' : 'var(--mf-success)'}
            markAt={excesso != null ? meta : null}
          />
        </Stack>
      </Tooltip>
      {falta != null && (
        <Text size="sm" fw={700} c="var(--mf-text-success)" data-testid="semana-faltante">Faltam {formatKcal(falta)} para a meta da semana</Text>
      )}
      {excesso != null && (
        <Text size="sm" fw={700} c="var(--mf-text-warning)" data-testid="semana-excedente">Excedente de {formatKcal(excesso)} sobre a meta da semana</Text>
      )}
      <Button variant="subtle" color="mf" size="compact-sm" onClick={() => setOpen((v) => !v)} aria-expanded={open} aria-controls="week-progress-days" style={{ alignSelf: 'flex-start' }}>
        {open ? 'Ocultar detalhe por dia' : 'Detalhe por dia'}
      </Button>
      <Collapse in={open} id="week-progress-days">
        {detalhe}
      </Collapse>
      <NutritionLimitations items={progress.limitations} title="Sobre a semana" tone="info" />
    </Stack>
  );
}
