'use client';

import { SegmentedControl, Stack, Text } from '@mantine/core';
import type { ReactNode } from 'react';
import { BRAND } from '@/theme';

export type TemplateSettingsSubview = 'geral' | 'grade' | 'diagnosticos' | 'historico';

type Props = {
  /** Sub-navegação; o estado mora no builder para sobreviver à troca de aba. */
  view: TemplateSettingsSubview;
  onViewChange: (view: TemplateSettingsSubview) => void;
  /** Blocos JSX existentes do builder, repassados sem lógica nova; uma seção visível por vez. */
  metadata: ReactNode;
  grid: ReactNode;
  diagnostics: ReactNode;
  history: ReactNode;
};

/** Aba Configurações do editor desktop (#460/#494): só organiza os blocos que o builder já renderiza. */
export function TemplateSettingsView({ view, onViewChange, metadata, grid, diagnostics, history }: Props) {
  return (
    <Stack gap="lg" data-testid="template-settings-view">
      <Stack gap={4}>
        <SegmentedControl
          aria-label="Seção das configurações"
          w="fit-content"
          value={view}
          onChange={(v) => onViewChange(v as TemplateSettingsSubview)}
          data={[
            { value: 'geral', label: 'Geral' },
            { value: 'grade', label: 'Grade' },
            { value: 'diagnosticos', label: 'Diagnósticos' },
            { value: 'historico', label: 'Histórico de versões' },
          ]}
        />
        <Text c={BRAND.textMuted} size="sm">
          Monte os slots cíclicos (grupo muscular/cardio) que o motor de geração de ficha usará para este modelo.
        </Text>
      </Stack>
      <section aria-label="Seção das configurações">
        {view === 'geral' && metadata}
        {view === 'grade' && grid}
        {view === 'diagnosticos' && diagnostics}
        {view === 'historico' && history}
      </section>
    </Stack>
  );
}
