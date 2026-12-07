'use client';

import { SegmentedControl, Stack, Text, Title } from '@mantine/core';
import type { ReactNode } from 'react';
import { BRAND } from '@/theme';

export type TemplateSettingsSubview = 'geral' | 'grade';

type Props = {
  /** Vista secundária; o estado mora no builder para sobreviver à troca de aba. */
  view: TemplateSettingsSubview;
  onViewChange: (view: TemplateSettingsSubview) => void;
  /** Blocos JSX existentes do builder, repassados sem lógica nova. */
  metadata: ReactNode;
  diagnostics?: ReactNode;
  analysis: ReactNode;
  history?: ReactNode;
  grid: ReactNode;
};

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Stack gap="xs" component="section" aria-label={title}>
      <Title order={3} c={BRAND.textPrimary}>
        {title}
      </Title>
      {children}
    </Stack>
  );
}

/** Aba Configurações do editor desktop (#460): só organiza os blocos que o builder já renderiza. */
export function TemplateSettingsView({ view, onViewChange, metadata, diagnostics, analysis, history, grid }: Props) {
  return (
    <Stack gap="lg" data-testid="template-settings-view">
      <Stack gap={4}>
        <SegmentedControl
          aria-label="Vista das configurações"
          w="fit-content"
          value={view}
          onChange={(v) => onViewChange(v as TemplateSettingsSubview)}
          data={[
            { value: 'geral', label: 'Geral' },
            { value: 'grade', label: 'Grade' },
          ]}
        />
        <Text c={BRAND.textMuted} size="sm">
          Monte os slots cíclicos (grupo muscular/cardio) que o motor de geração de ficha usará para este modelo.
        </Text>
      </Stack>
      {view === 'grade' ? (
        grid
      ) : (
        <>
          <Section title="Modelo">{metadata}</Section>
          {diagnostics && <Section title="Diagnósticos">{diagnostics}</Section>}
          {/* Os painéis de análise e o histórico já trazem os próprios títulos. */}
          {analysis}
          {history}
        </>
      )}
    </Stack>
  );
}
