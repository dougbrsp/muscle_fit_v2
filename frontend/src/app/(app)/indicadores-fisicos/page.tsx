'use client';

import { Divider, Stack, Text, Title } from '@mantine/core';
import { BioimpedanciaSection } from './BioimpedanciaSection';
import { EffortMetricsSection } from './EffortMetricsSection';
import { MedidasFitaSection } from './MedidasFitaSection';
import { RecoveryMetricsSection } from './RecoveryMetricsSection';
import { SleepMetricsSection } from './SleepMetricsSection';
import { StepsSection } from './StepsSection';

export default function IndicadoresFisicosPage() {
  return (
    <Stack gap="xl">
      <div>
        <Title order={1} c="var(--mf-ink)">
          Indicadores Físicos
        </Title>
        <Text c="var(--mf-ink-2)" size="md">
          Bioimpedância, medidas por fita, recuperação (Intervals.icu), sono, passos e esforço estimado (EPOC/PAI de 7 dias).
        </Text>
      </div>

      <BioimpedanciaSection />

      <Divider color="var(--mf-hairline)" />

      <MedidasFitaSection />

      <Divider color="var(--mf-hairline)" />

      <RecoveryMetricsSection />

      <Divider color="var(--mf-hairline)" />

      <SleepMetricsSection />

      <Divider color="var(--mf-hairline)" />

      <StepsSection />

      <Divider color="var(--mf-hairline)" />

      <EffortMetricsSection />
    </Stack>
  );
}
