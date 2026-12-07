'use client';

import { ActionIcon, Box, Group, SegmentedControl, Stack, Title } from '@mantine/core';
import { IconArrowLeft } from '@tabler/icons-react';
import { forwardRef, type ReactNode } from 'react';
import { BRAND } from '@/theme';

export type DesktopEditorTab = 'semana' | 'comparar' | 'config';

type Props = {
  /** Título (nome do modelo e selo de versão), montado pelo builder. */
  title: ReactNode;
  /** Nome completo em texto, para o `title` nativo quando o título é cortado em 1 linha. */
  titleText?: string;
  onBack: () => void;
  tab: DesktopEditorTab;
  /** O builder decide se troca já ou depois de resolver edições pendentes do painel. */
  onTabChange: (tab: DesktopEditorTab) => void;
  /** Selos de aviso (segurança, cobertura) já contados pelo builder. */
  badges?: ReactNode;
  /** Ações do modelo (rascunho, publicar, atribuir, diagnósticos), com as condições do builder. */
  actions: ReactNode;
  /** `RotationWeekSelector` do builder (mesmo estado nas três abas). */
  weekSelector?: ReactNode;
};

/** Cabeçalho persistente do editor desktop (#460): só apresentação; estado e handlers são do builder. */
export const DesktopEditorHeader = forwardRef<HTMLDivElement, Props>(function DesktopEditorHeader(
  { title, titleText, onBack, tab, onTabChange, badges, actions, weekSelector },
  ref,
) {
  return (
    <Box
      ref={ref}
      data-testid="desktop-editor-header"
      style={{
        position: 'sticky',
        top: 'var(--app-shell-header-offset, 0rem)',
        zIndex: 20,
        background: BRAND.bg,
        borderBottom: `1px solid ${BRAND.border}`,
        paddingBottom: 'var(--mantine-spacing-xs)',
      }}
    >
      <Stack gap="xs">
        <Group justify="space-between" align="center" wrap="wrap" gap="sm">
          <Group gap="sm" wrap="nowrap" style={{ minWidth: 0 }}>
            <ActionIcon variant="light" color="brand" onClick={onBack} aria-label="Voltar">
              <IconArrowLeft size={18} />
            </ActionIcon>
            <Title
              order={3}
              lineClamp={1}
              title={titleText}
              c={BRAND.textPrimary}
              style={{ minWidth: 0 }}
            >
              {title}
            </Title>
            {badges}
          </Group>
          <Group gap="xs" wrap="wrap">
            {actions}
          </Group>
        </Group>
        <Group justify="space-between" align="flex-end" wrap="wrap" gap="sm">
          {/* SegmentedControl (grupo de rádios): as vistas são renderizadas pelo builder, sem Tabs.Panel. */}
          <SegmentedControl
            aria-label="Vistas do editor"
            color="brand"
            value={tab}
            onChange={(v) => onTabChange(v as DesktopEditorTab)}
            data={[
              { value: 'semana', label: 'Semana' },
              { value: 'comparar', label: 'Comparar' },
              { value: 'config', label: 'Configurações' },
            ]}
          />
          {weekSelector}
        </Group>
      </Stack>
    </Box>
  );
});
